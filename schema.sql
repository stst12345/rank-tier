-- 🏆 한국형 실시간 티어 메이커 (rank.1yeol.com) — Cloudflare D1 / SQLite schema
-- 적용: wrangler d1 execute rank-tier-db --remote --file schema.sql
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS topics (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  slug TEXT NOT NULL UNIQUE,
  title TEXT NOT NULL,
  description TEXT NOT NULL DEFAULT '',
  category TEXT NOT NULL DEFAULT 'food' CHECK (category IN ('food', 'culture', 'living', 'travel', 'etc')),
  emoji TEXT NOT NULL DEFAULT '🏆',
  status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'hidden', 'deleted')),
  is_pinned INTEGER NOT NULL DEFAULT 0,
  is_seed INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
  updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);
CREATE INDEX IF NOT EXISTS idx_topics_feed ON topics (status, is_pinned DESC, created_at DESC);

CREATE TABLE IF NOT EXISTS items (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  topic_id INTEGER NOT NULL REFERENCES topics (id) ON DELETE CASCADE,
  name TEXT NOT NULL,
  hint TEXT NOT NULL DEFAULT '',
  image_url TEXT NOT NULL DEFAULT '',
  sort_order INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
  UNIQUE (topic_id, name)
);
CREATE INDEX IF NOT EXISTS idx_items_topic ON items (topic_id, sort_order, id);

-- 한 사람(익명 참여 키)이 한 주제에 제출한 티어표 1회. 다시 제출하면 갱신된다.
CREATE TABLE IF NOT EXISTS tier_submissions (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  topic_id INTEGER NOT NULL REFERENCES topics (id) ON DELETE CASCADE,
  voter_key TEXT NOT NULL,
  created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
  updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
  UNIQUE (topic_id, voter_key)
);
CREATE INDEX IF NOT EXISTS idx_submissions_topic ON tier_submissions (topic_id, created_at);

-- 항목별 등급 점수 (S=5, A=4, B=3, C=2, D=1). 항목당 참여자 1인 1점.
CREATE TABLE IF NOT EXISTS tier_votes (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  topic_id INTEGER NOT NULL REFERENCES topics (id) ON DELETE CASCADE,
  item_id INTEGER NOT NULL REFERENCES items (id) ON DELETE CASCADE,
  voter_key TEXT NOT NULL,
  grade INTEGER NOT NULL CHECK (grade BETWEEN 1 AND 5),
  created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
  updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
  UNIQUE (item_id, voter_key)
);
CREATE INDEX IF NOT EXISTS idx_tier_votes_topic ON tier_votes (topic_id, item_id);
CREATE INDEX IF NOT EXISTS idx_tier_votes_voter ON tier_votes (voter_key);
CREATE INDEX IF NOT EXISTS idx_tier_votes_created ON tier_votes (created_at);

CREATE TABLE IF NOT EXISTS comments (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  topic_id INTEGER NOT NULL REFERENCES topics (id) ON DELETE CASCADE,
  body TEXT NOT NULL,
  author_nick TEXT NOT NULL DEFAULT '익명',
  password_hash TEXT NOT NULL,
  password_salt TEXT NOT NULL,
  is_hidden INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
  updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);
CREATE INDEX IF NOT EXISTS idx_comments_topic ON comments (topic_id, is_hidden, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_comments_created ON comments (created_at);

CREATE TABLE IF NOT EXISTS reports (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  comment_id INTEGER NOT NULL REFERENCES comments (id) ON DELETE CASCADE,
  reporter_key TEXT NOT NULL,
  reason TEXT NOT NULL CHECK (reason IN ('spam', 'abuse', 'sexual', 'other')),
  detail TEXT NOT NULL DEFAULT '',
  status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'resolved')),
  created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
  UNIQUE (comment_id, reporter_key)
);
CREATE INDEX IF NOT EXISTS idx_reports_comment ON reports (comment_id, status);

-- 외부 검색 API 결과 캐시 (같은 검색어 반복 호출 방지)
CREATE TABLE IF NOT EXISTS search_cache (
  query_key TEXT PRIMARY KEY,
  source TEXT NOT NULL,
  payload TEXT NOT NULL,
  created_at TEXT NOT NULL,
  expires_at TEXT NOT NULL
);

-- 외부 API 일일 호출 수 (한도 초과 방어). day = KST YYYY-MM-DD
CREATE TABLE IF NOT EXISTS api_usage (
  day TEXT NOT NULL,
  source TEXT NOT NULL,
  count INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (day, source)
);

CREATE TABLE IF NOT EXISTS rate_events (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  client_key TEXT NOT NULL,
  action TEXT NOT NULL,
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_rate_events ON rate_events (client_key, action, created_at);
