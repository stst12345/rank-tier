// 🏆 한국형 실시간 티어 메이커 (rank.1yeol.com) — Cloudflare Pages Functions API (D1)
// 라우트: /api/*  (functions/api/[[path]].js)
// 로컬 검증은 local_server.py(SQLite)의 동일 계약 구현으로 수행한다.

const SITE_URL = 'https://rank.1yeol.com';
const SITE_NAME = '티어메이커';
const ADSENSE_CLIENT = 'ca-pub-3132562341790872';
const CATEGORY_LABELS = {
  food: '🍽 음식·간식',
  culture: '🎬 문화·콘텐츠',
  living: '🏠 생활·가전',
  travel: '🧳 여행·나들이',
  etc: '✨ 기타',
};
const CATEGORY_KEYS = Object.keys(CATEGORY_LABELS);
const GRADE_TO_TIER = { 5: 'S', 4: 'A', 3: 'B', 2: 'C', 1: 'D' };
const TIER_TO_GRADE = { S: 5, A: 4, B: 3, C: 2, D: 1 };
const TIERS = ['S', 'A', 'B', 'C', 'D'];
const REPORT_REASONS = { spam: '광고·스팸', abuse: '욕설·비방', sexual: '음란·성적', other: '기타' };
const BAD_WORDS = [
  '시발', '씨발', '병신', '개새끼', '꺼져', '좆', '미친년', '미친놈',
  'fuck', 'shit', 'bitch', '카지노', '바카라', '토토사이트', '도박사이트',
  '불법대출', '성인광고', '비아그라',
];
const BAD_PATTERNS = [
  /https?:\/\//i,
  /www\./i,
  /t\.me\//i,
  /open\.kakao\.com/i,
  /(카톡|텔레그램|오픈채팅)\s*(문의|주소|아이디)/i,
];
const VOTER_RE = /^[A-Za-z0-9_-]{8,64}$/;
const PASSWORD_RE = /^\d{4}$/;
const SLUG_RE = /^[a-z0-9-]{3,48}$/;

const JSON_HEADERS = {
  'Content-Type': 'application/json; charset=utf-8',
  'Cache-Control': 'no-store',
  'X-Content-Type-Options': 'nosniff',
  'Referrer-Policy': 'strict-origin-when-cross-origin',
};

const ADMIN_COOKIE = 'rank_admin';
const ADMIN_SESSION_TTL = 60 * 60 * 12; // 12시간

const SEARCH_CACHE_TTL_SEC = 7 * 24 * 3600;
const SEARCH_DISPLAY = 12;

const TOPIC_SELECT = `
SELECT t.*,
  (SELECT COUNT(*) FROM items i WHERE i.topic_id = t.id) AS item_count,
  (SELECT COUNT(*) FROM tier_submissions s WHERE s.topic_id = t.id) AS submission_count,
  (SELECT COUNT(*) FROM comments c WHERE c.topic_id = t.id AND c.is_hidden = 0) AS comment_count,
  (SELECT AVG(v.grade) FROM tier_votes v WHERE v.topic_id = t.id) AS avg_grade
FROM topics t
`;

// ───────────────────────────── 공통 헬퍼 ─────────────────────────────

function json(data, status = 200) {
  return new Response(JSON.stringify(data), { status, headers: JSON_HEADERS });
}

function jsonError(status, code, message, extra = {}) {
  return json({ ok: false, error: code, message, ...extra }, status);
}

function utcNow() {
  return new Date().toISOString();
}

function utcIsoBefore(seconds) {
  return new Date(Date.now() - seconds * 1000).toISOString();
}

function futureIso(seconds) {
  return new Date(Date.now() + seconds * 1000).toISOString();
}

function kstDay(date = new Date()) {
  return new Date(date.getTime() + 9 * 3600 * 1000).toISOString().slice(0, 10);
}

function kstDayStartIso(day) {
  return new Date(`${day}T00:00:00+09:00`).toISOString();
}

function round1(value) {
  if (value === null || value === undefined || value === '') return null;
  const n = Number(value);
  if (!Number.isFinite(n)) return null;
  return Math.round(n * 10) / 10;
}

function tierFromAvg(avg) {
  if (avg === null || avg === undefined || avg === '') return null;
  const a = Number(avg);
  if (!Number.isFinite(a)) return null;
  if (a >= 4.5) return 'S';
  if (a >= 3.5) return 'A';
  if (a >= 2.5) return 'B';
  if (a >= 1.5) return 'C';
  return 'D';
}

function parseGrade(value) {
  if (typeof value === 'number' && Number.isInteger(value) && value >= 1 && value <= 5) return value;
  if (typeof value === 'string') {
    const key = value.trim().toUpperCase();
    if (Object.prototype.hasOwnProperty.call(TIER_TO_GRADE, key)) return TIER_TO_GRADE[key];
    if (/^[1-5]$/.test(key)) return Number(key);
  }
  return null;
}

function categoryLabel(key) {
  return CATEGORY_LABELS[key] || key;
}

function cleanLine(value, maxLen, minLen = 0) {
  if (typeof value !== 'string') return null;
  const text = value.replace(/\s+/g, ' ').trim();
  if (text.length < minLen || text.length > maxLen) return null;
  return text;
}

function textIsBanned(...values) {
  const joined = values.filter(Boolean).join('\n').toLowerCase();
  if (BAD_WORDS.some((word) => joined.includes(word.toLowerCase()))) return true;
  return BAD_PATTERNS.some((re) => re.test(joined));
}

function validVoter(value) {
  if (typeof value === 'string' && VOTER_RE.test(value.trim())) return value.trim();
  return null;
}

function getVoter(request, url, body) {
  return validVoter(request.headers.get('X-Voter-Id'))
    || validVoter(url.searchParams.get('vid'))
    || (body ? validVoter(body.voterId) : null);
}

function likeTerm(value) {
  return `%${String(value).replace(/[\\%_]/g, (m) => `\\${m}`)}%`;
}

function placeholders(n) {
  return Array.from({ length: n }, () => '?').join(',');
}

async function dbAll(env, sql, params = []) {
  const stmt = env.DB.prepare(sql);
  const bound = params.length ? stmt.bind(...params) : stmt;
  const result = await bound.all();
  return result.results || [];
}

async function dbFirst(env, sql, params = []) {
  const stmt = env.DB.prepare(sql);
  const bound = params.length ? stmt.bind(...params) : stmt;
  return await bound.first();
}

async function dbRun(env, sql, params = []) {
  const stmt = env.DB.prepare(sql);
  const bound = params.length ? stmt.bind(...params) : stmt;
  return await bound.run();
}

async function hashPassword(password, salt) {
  const bytes = new TextEncoder().encode(`${salt}:${password}`);
  const digest = await crypto.subtle.digest('SHA-256', bytes);
  return Array.from(new Uint8Array(digest), (b) => b.toString(16).padStart(2, '0')).join('');
}

function randomSalt() {
  const bytes = crypto.getRandomValues(new Uint8Array(8));
  return Array.from(bytes, (b) => b.toString(16).padStart(2, '0')).join('');
}

async function passwordMatches(row, password) {
  if (typeof password !== 'string' || !PASSWORD_RE.test(password)) return false;
  if (!row || row.password_hash === 'seed-account-disabled') return false;
  const hash = await hashPassword(password, row.password_salt);
  return hash === row.password_hash;
}

async function clientKey(request, voter) {
  const ip = request.headers.get('CF-Connecting-IP') || 'local';
  const raw = `${ip}|${voter || '-'}`;
  const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(raw));
  return Array.from(new Uint8Array(digest), (b) => b.toString(16).padStart(2, '0')).join('').slice(0, 32);
}

async function checkRate(env, key, action, limit, windowSec) {
  const row = await dbFirst(
    env,
    'SELECT COUNT(*) AS n FROM rate_events WHERE client_key = ? AND action = ? AND created_at >= ?',
    [key, action, utcIsoBefore(windowSec)],
  );
  return Number(row ? row.n : 0) < limit;
}

async function recordRate(env, key, action) {
  await dbRun(env, 'INSERT INTO rate_events (client_key, action, created_at) VALUES (?, ?, ?)', [key, action, utcNow()]);
}

async function readBody(request) {
  try {
    const text = await request.text();
    if (!text) return { ok: true, data: {} };
    if (text.length > 30000) return { ok: false, response: jsonError(413, 'too_large', '요청이 너무 커요.') };
    const data = JSON.parse(text);
    if (!data || typeof data !== 'object' || Array.isArray(data)) {
      return { ok: false, response: jsonError(400, 'invalid_json', '요청 형식이 올바르지 않아요.') };
    }
    return { ok: true, data };
  } catch (err) {
    return { ok: false, response: jsonError(400, 'invalid_json', '요청 형식이 올바르지 않아요.') };
  }
}

async function checkTurnstile(request, env, body) {
  if (!env.TURNSTILE_SECRET_KEY) return null;
  const token = typeof body.turnstileToken === 'string' ? body.turnstileToken.trim() : '';
  const testMode = Boolean(env.TURNSTILE_TEST_MODE) && env.TURNSTILE_TEST_MODE !== '0' && env.TURNSTILE_TEST_MODE !== 'false';
  if (testMode && token === 'local-test-pass') return null;
  if (!token) return jsonError(400, 'turnstile_failed', '자동 등록 방지 인증을 완료해 주세요.');
  const verifyUrl = env.TURNSTILE_VERIFY_URL || 'https://challenges.cloudflare.com/turnstile/v0/siteverify';
  try {
    const form = new URLSearchParams();
    form.set('secret', env.TURNSTILE_SECRET_KEY);
    form.set('response', token);
    form.set('remoteip', request.headers.get('CF-Connecting-IP') || '');
    const res = await fetch(verifyUrl, { method: 'POST', body: form });
    const data = await res.json();
    if (!data || !data.success) {
      return jsonError(400, 'turnstile_failed', '자동 등록 방지 인증에 실패했어요. 다시 시도해 주세요.');
    }
  } catch (err) {
    return jsonError(503, 'turnstile_unavailable', '자동 등록 방지 확인에 실패했어요. 잠시 후 다시 시도해 주세요.');
  }
  return null;
}

// ───────────────────────────── 직렬화 ─────────────────────────────

function commentJson(row) {
  return {
    id: Number(row.id),
    topicId: Number(row.topic_id),
    body: row.body,
    authorNick: row.author_nick || '익명',
    createdAt: row.created_at,
    updatedAt: row.updated_at || row.created_at,
  };
}

function topicCardObj(row) {
  return {
    id: Number(row.id),
    slug: row.slug,
    title: row.title,
    description: row.description || '',
    category: row.category,
    categoryLabel: categoryLabel(row.category),
    emoji: row.emoji || '🏆',
    isPinned: Number(row.is_pinned) === 1,
    isSeed: Number(row.is_seed) === 1,
    createdAt: row.created_at,
    itemCount: Number(row.item_count || 0),
    submissionCount: Number(row.submission_count || 0),
    commentCount: Number(row.comment_count || 0),
    // 평균 티어는 내 티어표를 제출한 사람에게만 공개한다.
    avgRevealed: false,
  };
}

function gradeRowJson(row) {
  const c5 = Number(row.c5 || 0);
  const c4 = Number(row.c4 || 0);
  const c3 = Number(row.c3 || 0);
  const c2 = Number(row.c2 || 0);
  const c1 = Number(row.c1 || 0);
  const count = c5 + c4 + c3 + c2 + c1;
  const avgRaw = count > 0 ? (c5 * 5 + c4 * 4 + c3 * 3 + c2 * 2 + c1 * 1) / count : null;
  return {
    count,
    avgRaw,
    avgGrade: avgRaw === null ? null : round1(avgRaw),
    avgTier: tierFromAvg(avgRaw),
    distribution: { S: c5, A: c4, B: c3, C: c2, D: c1 },
  };
}

// ───────────────────────────── 주제 · 결과 ─────────────────────────────

async function findTopic(env, key, includeHidden = false) {
  const statusClause = includeHidden ? "t.status IN ('active', 'hidden')" : "t.status = 'active'";
  if (/^\d+$/.test(String(key))) {
    return await dbFirst(env, `${TOPIC_SELECT} WHERE t.id = ? AND ${statusClause}`, [Number(key)]);
  }
  const slug = String(key || '').trim();
  if (!SLUG_RE.test(slug)) return null;
  return await dbFirst(env, `${TOPIC_SELECT} WHERE t.slug = ? AND ${statusClause}`, [slug]);
}

async function fetchPreviewItems(env, topicIds) {
  const map = {};
  topicIds.forEach((id) => { map[id] = []; });
  if (!topicIds.length) return map;
  const rows = await dbAll(
    env,
    `SELECT topic_id, name, hint FROM items WHERE topic_id IN (${placeholders(topicIds.length)}) ORDER BY topic_id ASC, sort_order ASC, id ASC`,
    topicIds,
  );
  rows.forEach((row) => {
    const bucket = map[row.topic_id] || (map[row.topic_id] = []);
    if (bucket.length < 4) bucket.push({ name: row.name, hint: row.hint || '' });
  });
  return map;
}

async function listTopics(env, url) {
  const category = url.searchParams.get('category') || 'all';
  const sort = url.searchParams.get('sort') === 'new' ? 'new' : 'popular';
  const search = cleanLine(url.searchParams.get('q') || '', 40) || '';
  const limit = Math.max(1, Math.min(Number(url.searchParams.get('limit')) || 60, 60));

  let where = "t.status = 'active'";
  const params = [];
  if (category !== 'all') {
    if (!CATEGORY_KEYS.includes(category)) {
      return jsonError(400, 'invalid_category', '없는 카테고리예요.');
    }
    where += ' AND t.category = ?';
    params.push(category);
  }
  if (search) {
    where += " AND (t.title LIKE ? ESCAPE '\\' OR t.description LIKE ? ESCAPE '\\')";
    const term = likeTerm(search);
    params.push(term, term);
  }
  const order = sort === 'new'
    ? 't.created_at DESC, t.id DESC'
    : "t.is_pinned DESC, (submission_count * 3 + comment_count) DESC, t.created_at DESC, t.id DESC";
  const rows = await dbAll(
    env,
    `${TOPIC_SELECT} WHERE ${where} ORDER BY ${order} LIMIT ?`,
    [...params, limit],
  );
  const ids = rows.map((r) => Number(r.id));
  const previews = await fetchPreviewItems(env, ids);
  const totalRow = await dbFirst(env, `SELECT COUNT(*) AS n FROM topics t WHERE ${where}`, params);
  const topics = rows.map((row) => {
    const obj = topicCardObj(row);
    const preview = previews[row.id] || [];
    obj.previewItems = preview.map((it) => it.name);
    return obj;
  });
  return json({ ok: true, topics, total: Number(totalRow ? totalRow.n : topics.length), category, sort, search });
}

async function buildTopicDetail(env, row, voterId) {
  const topicId = Number(row.id);
  const itemRows = await dbAll(
    env,
    `SELECT i.*,
       SUM(CASE WHEN v.grade = 5 THEN 1 ELSE 0 END) AS c5,
       SUM(CASE WHEN v.grade = 4 THEN 1 ELSE 0 END) AS c4,
       SUM(CASE WHEN v.grade = 3 THEN 1 ELSE 0 END) AS c3,
       SUM(CASE WHEN v.grade = 2 THEN 1 ELSE 0 END) AS c2,
       SUM(CASE WHEN v.grade = 1 THEN 1 ELSE 0 END) AS c1
     FROM items i LEFT JOIN tier_votes v ON v.item_id = i.id
     WHERE i.topic_id = ?
     GROUP BY i.id
     ORDER BY i.sort_order ASC, i.id ASC`,
    [topicId],
  );
  let myGrades = {};
  if (voterId) {
    const mine = await dbAll(
      env,
      'SELECT item_id, grade FROM tier_votes WHERE topic_id = ? AND voter_key = ?',
      [topicId, voterId],
    );
    mine.forEach((r) => { myGrades[r.item_id] = Number(r.grade); });
  }
  const mySubmitted = voterId ? Object.keys(myGrades).length > 0 : false;
  const reveal = mySubmitted;

  let totalCount = 0;
  let totalSum = 0;
  const items = itemRows.map((r) => {
    const agg = gradeRowJson(r);
    totalCount += agg.count;
    totalSum += agg.avgRaw !== null ? agg.avgRaw * agg.count : 0;
    const myGrade = mySubmitted && myGrades[r.id] ? myGrades[r.id] : null;
    const base = {
      id: Number(r.id),
      topicId,
      name: r.name,
      hint: r.hint || '',
      imageUrl: r.image_url || '',
      sortOrder: Number(r.sort_order || 0),
    };
    if (!reveal) {
      return { ...base, avgGrade: null, avgTier: null, voteCount: null, distribution: null, myGrade, myTier: myGrade ? GRADE_TO_TIER[myGrade] : null, diff: null };
    }
    const diff = myGrade !== null && agg.avgGrade !== null ? round1(myGrade - agg.avgRaw) : null;
    return {
      ...base,
      avgGrade: agg.avgGrade,
      avgTier: agg.avgTier,
      voteCount: agg.count,
      distribution: agg.distribution,
      myGrade,
      myTier: myGrade ? GRADE_TO_TIER[myGrade] : null,
      diff,
    };
  });

  let myAvgGrade = null;
  let myAvgTier = null;
  if (mySubmitted) {
    const graded = items.filter((it) => it.myGrade !== null);
    if (graded.length) {
      const myAvgRaw = graded.reduce((s, it) => s + it.myGrade, 0) / graded.length;
      myAvgGrade = round1(myAvgRaw);
      myAvgTier = tierFromAvg(myAvgRaw);
    }
  }
  const overallAvgRaw = totalCount > 0 ? totalSum / totalCount : null;
  const commentsRows = await dbAll(
    env,
    'SELECT * FROM comments WHERE topic_id = ? AND is_hidden = 0 ORDER BY created_at DESC, id DESC LIMIT 100',
    [topicId],
  );
  return {
    topic: topicCardObj(row),
    items,
    locked: !reveal,
    stats: {
      topicId,
      itemCount: items.length,
      submissionCount: Number(row.submission_count || 0),
      commentCount: Number(row.comment_count || 0),
      totalItemVotes: totalCount,
      avgGrade: reveal && overallAvgRaw !== null ? round1(overallAvgRaw) : null,
      avgTier: reveal ? tierFromAvg(overallAvgRaw) : null,
      mySubmitted,
      myAvgGrade,
      myAvgTier,
      revealed: reveal,
    },
    comments: commentsRows.map(commentJson),
  };
}

async function getTopicDetail(request, env, url, key) {
  const voterId = getVoter(request, url, null);
  const row = await findTopic(env, key);
  if (!row) return jsonError(404, 'not_found', '주제를 찾을 수 없어요.');
  return json({ ok: true, ...(await buildTopicDetail(env, row, voterId)) });
}

function validateTopicPayload(body) {
  const errors = {};
  const title = cleanLine(body.title, 30, 2);
  if (title === null) errors.title = '주제 제목은 2~30자로 적어 주세요.';
  const description = body.description === undefined || body.description === null
    ? ''
    : cleanLine(body.description, 80, 0);
  if (description === null) errors.description = '설명은 80자 이하로 적어 주세요.';
  let emoji = typeof body.emoji === 'string' ? body.emoji.trim() : '';
  if (!emoji) emoji = '🏆';
  if (emoji.length > 8) errors.emoji = '이모지는 한 글자만 넣어 주세요.';
  let category = typeof body.category === 'string' ? body.category.trim() : 'etc';
  if (!CATEGORY_KEYS.includes(category)) category = 'etc';
  const rawItems = Array.isArray(body.items) ? body.items : [];
  if (rawItems.length < 4) errors.items = '항목은 4개 이상 넣어 주세요.';
  if (rawItems.length > 16) errors.items = '항목은 16개까지 넣을 수 있어요.';
  const items = [];
  const seen = new Set();
  for (const raw of rawItems) {
    if (typeof raw === 'string') {
      const name = cleanLine(raw, 24, 1);
      if (name === null) { errors.items = '항목 이름은 1~24자로 적어 주세요.'; break; }
      if (seen.has(name)) continue;
      seen.add(name);
      items.push({ name, hint: '', imageUrl: '' });
      continue;
    }
    if (!raw || typeof raw !== 'object') { errors.items = '항목 형식이 올바르지 않아요.'; break; }
    const name = cleanLine(raw.name, 24, 1);
    if (name === null) { errors.items = '항목 이름은 1~24자로 적어 주세요.'; break; }
    const hint = raw.hint === undefined || raw.hint === null ? '' : cleanLine(raw.hint, 40, 0);
    if (hint === null) { errors.items = '항목 설명은 40자 이하로 적어 주세요.'; break; }
    let imageUrl = typeof raw.imageUrl === 'string' ? raw.imageUrl.trim() : '';
    if (imageUrl && !/^https?:\/\/[^\s]+$/i.test(imageUrl)) imageUrl = '';
    if (imageUrl.length > 400) imageUrl = imageUrl.slice(0, 400);
    if (seen.has(name)) continue;
    seen.add(name);
    items.push({ name, hint, imageUrl });
  }
  if (!errors.items && items.length < 4) errors.items = '항목은 4개 이상 넣어 주세요.';
  if (!errors.items && items.length > 16) errors.items = '항목은 16개까지 넣을 수 있어요.';
  if (!Object.keys(errors).length && textIsBanned(title, description, ...items.map((it) => `${it.name} ${it.hint}`))) {
    return { code: 'banned_word', errors: { content: '광고·비속어·링크는 등록할 수 없어요.' }, data: null, message: '광고·비속어·링크는 등록할 수 없어요.' };
  }
  if (Object.keys(errors).length) {
    return { code: 'validation', errors, data: null, message: Object.values(errors)[0] };
  }
  return { code: 'ok', errors: null, message: '', data: { title, description, emoji, category, items } };
}

async function createTopic(request, env, url) {
  const parsed = await readBody(request);
  if (!parsed.ok) return parsed.response;
  const body = parsed.data;
  if (typeof body.website === 'string' && body.website.trim()) {
    return jsonError(400, 'spam', '광고·비속어·링크는 등록할 수 없어요.');
  }
  const turnstileError = await checkTurnstile(request, env, body);
  if (turnstileError) return turnstileError;

  const voter = getVoter(request, url, body);
  const key = await clientKey(request, voter);
  if (!(await checkRate(env, key, 'topic', 5, 3600))) {
    return jsonError(429, 'rate_limited', '주제는 1시간에 5개까지 만들 수 있어요. 잠시 후 다시 시도해 주세요.');
  }
  const validated = validateTopicPayload(body);
  if (validated.code !== 'ok') {
    return jsonError(400, validated.code, validated.message, { fields: validated.errors });
  }
  const data = validated.data;
  const now = utcNow();
  let slug = typeof body.slug === 'string' && SLUG_RE.test(body.slug.trim()) ? body.slug.trim() : '';
  if (!slug) {
    const rand = Array.from(crypto.getRandomValues(new Uint8Array(3)), (b) => b.toString(16).padStart(2, '0')).join('');
    slug = `topic-${Date.now().toString(36)}-${rand}`;
  }
  const existing = await dbFirst(env, 'SELECT id FROM topics WHERE slug = ?', [slug]);
  if (existing) return jsonError(409, 'slug_taken', '이미 있는 주제 주소예요.');

  const result = await dbRun(
    env,
    `INSERT INTO topics (slug, title, description, category, emoji, status, is_pinned, is_seed, created_at, updated_at)
     VALUES (?, ?, ?, ?, ?, 'active', 0, 0, ?, ?)`,
    [slug, data.title, data.description, data.category, data.emoji, now, now],
  );
  const topicId = Number(result.meta && result.meta.last_row_id ? result.meta.last_row_id : result.last_row_id);
  const stmts = data.items.map((it, idx) => env.DB.prepare(
    'INSERT INTO items (topic_id, name, hint, image_url, sort_order, created_at) VALUES (?, ?, ?, ?, ?, ?)',
  ).bind(topicId, it.name, it.hint, it.imageUrl, idx, now));
  if (stmts.length) await env.DB.batch(stmts);
  await recordRate(env, key, 'topic');

  const row = await findTopic(env, String(topicId));
  const detail = await buildTopicDetail(env, row, voter);
  return json({ ok: true, id: topicId, slug, topic: detail.topic, items: detail.items, message: '새 티어 주제를 만들었어요. 이제 등급을 매겨 보세요!' }, 201);
}

async function submitTier(request, env, url, key) {
  const row = await findTopic(env, key);
  if (!row) return jsonError(404, 'not_found', '주제를 찾을 수 없어요.');
  const topicId = Number(row.id);
  const parsed = await readBody(request);
  if (!parsed.ok) return parsed.response;
  const body = parsed.data;
  const voter = getVoter(request, url, body);
  if (!voter) return jsonError(400, 'missing_voter', '익명 참여 키가 필요해요. 페이지를 새로고침해 주세요.');

  const itemRows = await dbAll(env, 'SELECT id FROM items WHERE topic_id = ?', [topicId]);
  const itemIds = itemRows.map((r) => Number(r.id));
  if (!itemIds.length) return jsonError(400, 'no_items', '이 주제에는 항목이 없어요.');

  const rawGrades = body.grades;
  const gradeMap = {};
  if (Array.isArray(rawGrades)) {
    rawGrades.forEach((entry) => {
      if (!entry || typeof entry !== 'object') return;
      const id = Number(entry.itemId ?? entry.id);
      const g = parseGrade(entry.grade);
      if (Number.isInteger(id) && id > 0 && g) gradeMap[id] = g;
    });
  } else if (rawGrades && typeof rawGrades === 'object') {
    Object.keys(rawGrades).forEach((k) => {
      const id = Number(k);
      const g = parseGrade(rawGrades[k]);
      if (Number.isInteger(id) && id > 0 && g) gradeMap[id] = g;
    });
  }

  const missing = itemIds.filter((id) => !gradeMap[id]);
  const extra = Object.keys(gradeMap).map(Number).filter((id) => !itemIds.includes(id));
  if (extra.length) {
    return jsonError(400, 'invalid_item', '이 주제에 없는 항목이 들어 있어요.');
  }
  if (missing.length) {
    return jsonError(400, 'incomplete', `아직 등급을 정하지 않은 항목이 ${missing.length}개 있어요. 모든 항목을 배치해 주세요.`, { missing });
  }

  const ckey = await clientKey(request, voter);
  if (!(await checkRate(env, ckey, 'submit', 30, 600))) {
    return jsonError(429, 'rate_limited', '잠시 후 다시 제출해 주세요.');
  }

  const now = utcNow();
  const prev = await dbFirst(env, 'SELECT id FROM tier_submissions WHERE topic_id = ? AND voter_key = ?', [topicId, voter]);
  if (prev) {
    await dbRun(env, 'UPDATE tier_submissions SET updated_at = ? WHERE id = ?', [now, Number(prev.id)]);
  } else {
    await dbRun(env, 'INSERT INTO tier_submissions (topic_id, voter_key, created_at, updated_at) VALUES (?, ?, ?, ?)', [topicId, voter, now, now]);
  }
  const stmts = itemIds.map((itemId) => env.DB.prepare(
    `INSERT INTO tier_votes (topic_id, item_id, voter_key, grade, created_at, updated_at)
     VALUES (?, ?, ?, ?, ?, ?)
     ON CONFLICT(item_id, voter_key) DO UPDATE SET grade = excluded.grade, updated_at = excluded.updated_at`,
  ).bind(topicId, itemId, voter, gradeMap[itemId], now, now));
  await env.DB.batch(stmts);
  await recordRate(env, ckey, 'submit');

  const fresh = await findTopic(env, String(topicId));
  const detail = await buildTopicDetail(env, fresh, voter);
  return json({
    ok: true,
    created: !prev,
    message: prev ? '티어표를 업데이트했어요. 전체 평균 티어를 확인하세요!' : '티어표를 제출했어요! 전체 평균 티어가 공개됐어요.',
    ...detail,
  }, prev ? 200 : 201);
}

// ───────────────────────────── 댓글 ─────────────────────────────

function validateComment(body) {
  const text = cleanLine(body.body, 150, 2);
  if (text === null) return { code: 'validation', message: '댓글은 2~150자로 적어 주세요.', field: 'body' };
  let nick = body.nickname === undefined || body.nickname === null || body.nickname === '' ? '익명' : cleanLine(body.nickname, 16, 1);
  if (nick === null) return { code: 'validation', message: '닉네임은 1~16자로 적어 주세요.', field: 'nickname' };
  const password = typeof body.password === 'string' ? body.password.trim() : '';
  if (!PASSWORD_RE.test(password)) return { code: 'validation', message: '숫자 4자리 비밀번호를 입력해 주세요.', field: 'password' };
  if (textIsBanned(text, nick)) return { code: 'banned_word', message: '광고·비속어·링크는 등록할 수 없어요.', field: 'body' };
  return { code: 'ok', data: { body: text, nick, password } };
}

async function createComment(request, env, url, key) {
  const row = await findTopic(env, key);
  if (!row) return jsonError(404, 'not_found', '주제를 찾을 수 없어요.');
  const topicId = Number(row.id);
  const parsed = await readBody(request);
  if (!parsed.ok) return parsed.response;
  const body = parsed.data;
  if (typeof body.website === 'string' && body.website.trim()) {
    return jsonError(400, 'spam', '광고·비속어·링크는 등록할 수 없어요.');
  }
  const turnstileError = await checkTurnstile(request, env, body);
  if (turnstileError) return turnstileError;

  const validated = validateComment(body);
  if (validated.code !== 'ok') {
    return jsonError(400, validated.code, validated.message, { fields: { [validated.field || 'body']: validated.message } });
  }
  const voter = getVoter(request, url, body);
  const ckey = await clientKey(request, voter);
  if (!(await checkRate(env, ckey, 'comment', 3, 60))) {
    return jsonError(429, 'rate_limited', '댓글은 1분에 3개까지 쓸 수 있어요. 잠시 후 다시 시도해 주세요.');
  }
  const salt = randomSalt();
  const hash = await hashPassword(validated.data.password, salt);
  const now = utcNow();
  const result = await dbRun(
    env,
    'INSERT INTO comments (topic_id, body, author_nick, password_hash, password_salt, is_hidden, created_at, updated_at) VALUES (?, ?, ?, ?, ?, 0, ?, ?)',
    [topicId, validated.data.body, validated.data.nick, hash, salt, now, now],
  );
  const cid = Number(result.meta && result.meta.last_row_id ? result.meta.last_row_id : result.last_row_id);
  await recordRate(env, ckey, 'comment');
  const inserted = await dbFirst(env, 'SELECT * FROM comments WHERE id = ?', [cid]);
  return json({ ok: true, comment: commentJson(inserted), message: '댓글을 등록했어요.' }, 201);
}

async function listComments(env, url, key) {
  const row = await findTopic(env, key);
  if (!row) return jsonError(404, 'not_found', '주제를 찾을 수 없어요.');
  const rows = await dbAll(
    env,
    'SELECT * FROM comments WHERE topic_id = ? AND is_hidden = 0 ORDER BY created_at DESC, id DESC LIMIT 100',
    [Number(row.id)],
  );
  return json({ ok: true, topicId: Number(row.id), comments: rows.map(commentJson) });
}

async function verifyCommentPassword(request, env, cid) {
  const row = await dbFirst(env, 'SELECT * FROM comments WHERE id = ?', [cid]);
  if (!row) return jsonError(404, 'not_found', '댓글을 찾을 수 없어요.');
  const parsed = await readBody(request);
  if (!parsed.ok) return parsed.response;
  if (!(await passwordMatches(row, parsed.data.password))) {
    return jsonError(403, 'invalid_password', '비밀번호가 일치하지 않아요.');
  }
  return json({ ok: true, verified: true });
}

async function deleteOwnComment(request, env, cid) {
  const row = await dbFirst(env, 'SELECT * FROM comments WHERE id = ?', [cid]);
  if (!row) return jsonError(404, 'not_found', '댓글을 찾을 수 없어요.');
  const parsed = await readBody(request);
  if (!parsed.ok) return parsed.response;
  if (!(await passwordMatches(row, parsed.data.password))) {
    return jsonError(403, 'invalid_password', '비밀번호가 일치하지 않아요.');
  }
  await dbRun(env, 'DELETE FROM comments WHERE id = ?', [cid]);
  return json({ ok: true, id: cid, deleted: true, message: '댓글을 삭제했어요.' });
}

async function reportComment(request, env, url, cid) {
  const row = await dbFirst(env, 'SELECT * FROM comments WHERE id = ?', [cid]);
  if (!row) return jsonError(404, 'not_found', '댓글을 찾을 수 없어요.');
  const parsed = await readBody(request);
  if (!parsed.ok) return parsed.response;
  const body = parsed.data;
  const voter = getVoter(request, url, body);
  if (!voter) return jsonError(400, 'missing_voter', '익명 참여 키가 필요해요. 페이지를 새로고침해 주세요.');
  const reason = typeof body.reason === 'string' ? body.reason.trim() : '';
  if (!Object.prototype.hasOwnProperty.call(REPORT_REASONS, reason)) {
    return jsonError(400, 'validation', '신고 사유를 골라 주세요.');
  }
  const detail = body.detail === undefined || body.detail === null ? '' : cleanLine(body.detail, 200, 0);
  if (detail === null) return jsonError(400, 'validation', '신고 설명은 200자 이하로 적어 주세요.');
  if (detail && textIsBanned(detail)) return jsonError(400, 'banned_word', '광고·비속어·링크는 등록할 수 없어요.');
  const ckey = await clientKey(request, voter);
  if (!(await checkRate(env, ckey, 'report', 5, 600))) {
    return jsonError(429, 'rate_limited', '신고는 10분에 5건까지 할 수 있어요.');
  }
  const dup = await dbFirst(env, 'SELECT id FROM reports WHERE comment_id = ? AND reporter_key = ?', [cid, voter]);
  if (dup) return jsonError(409, 'already_reported', '이미 신고한 댓글이에요.');
  await dbRun(
    env,
    "INSERT INTO reports (comment_id, reporter_key, reason, detail, status, created_at) VALUES (?, ?, ?, ?, 'open', ?)",
    [cid, voter, reason, detail, utcNow()],
  );
  await recordRate(env, ckey, 'report');
  return json({ ok: true, message: '신고가 접수됐어요. 검토 후 조치할게요.' }, 201);
}

// ───────────────────────────── 항목 검색 (무료 API + 캐시 + 한도 방어) ─────────────────────────────

function decodeEntities(text) {
  return String(text)
    .replace(/&quot;/g, '"')
    .replace(/&#39;|&apos;/g, "'")
    .replace(/&lt;/g, '<')
    .replace(/&gt;/g, '>')
    .replace(/&nbsp;/g, ' ')
    .replace(/&amp;/g, '&');
}

function cleanSearchTitle(raw) {
  let s = String(raw || '').replace(/<[^>]*>/g, ' ');
  s = decodeEntities(s).replace(/\s+/g, ' ').trim();
  // "제목 - 사이트명" 꼴이면 앞의 제목만 남긴다.
  const cut = s.split(/\s+[-–|:]\s+/)[0].trim();
  if (cut.length >= 2) s = cut;
  if (s.length > 40) s = s.slice(0, 40).trim();
  return s;
}

function searchSourceConfigured(env, source) {
  if (source === 'naver') return Boolean(env.NAVER_CLIENT_ID && env.NAVER_CLIENT_SECRET);
  if (source === 'youtube') return Boolean(env.YOUTUBE_API_KEY);
  return false;
}

function searchDailyLimit(env, source) {
  const fallback = source === 'naver' ? 800 : 50;
  const n = Number(env[source === 'naver' ? 'NAVER_DAILY_LIMIT' : 'YOUTUBE_DAILY_LIMIT']);
  return Number.isFinite(n) && n > 0 ? n : fallback;
}

async function searchUsageToday(env, source, day) {
  const row = await dbFirst(env, 'SELECT count FROM api_usage WHERE day = ? AND source = ?', [day, source]);
  return Number(row ? row.count : 0);
}

async function bumpSearchUsage(env, source, day) {
  await dbRun(
    env,
    'INSERT INTO api_usage (day, source, count) VALUES (?, ?, 1) ON CONFLICT(day, source) DO UPDATE SET count = count + 1',
    [day, source],
  );
}

async function fetchNaverItems(env, query) {
  const base = (env.NAVER_API_BASE || 'https://openapi.naver.com').replace(/\/+$/, '');
  const target = `${base}/v1/search/image.json?query=${encodeURIComponent(query)}&display=${SEARCH_DISPLAY}&sort=sim`;
  const res = await fetch(target, {
    headers: {
      'X-Naver-Client-Id': env.NAVER_CLIENT_ID,
      'X-Naver-Client-Secret': env.NAVER_CLIENT_SECRET,
    },
  });
  if (!res.ok) throw new Error(`naver_http_${res.status}`);
  const data = await res.json();
  const list = Array.isArray(data && data.items) ? data.items : [];
  const out = [];
  const seen = new Set();
  for (const it of list) {
    const name = cleanSearchTitle(it.title);
    if (!name || name.length < 2 || seen.has(name)) continue;
    seen.add(name);
    const imageUrl = String(it.thumbnail || it.link || '').trim();
    out.push({
      name,
      hint: '네이버 이미지 검색',
      imageUrl: /^https?:\/\//i.test(imageUrl) ? imageUrl : '',
    });
    if (out.length >= SEARCH_DISPLAY) break;
  }
  return out;
}

async function fetchYoutubeItems(env, query) {
  const base = (env.YOUTUBE_API_BASE || 'https://www.googleapis.com/youtube/v3').replace(/\/+$/, '');
  const params = new URLSearchParams({
    part: 'snippet',
    type: 'video',
    q: query,
    maxResults: String(SEARCH_DISPLAY),
    regionCode: 'KR',
    relevanceLanguage: 'ko',
    key: env.YOUTUBE_API_KEY,
  });
  const res = await fetch(`${base}/search?${params.toString()}`);
  if (!res.ok) throw new Error(`youtube_http_${res.status}`);
  const data = await res.json();
  const list = Array.isArray(data && data.items) ? data.items : [];
  const out = [];
  const seen = new Set();
  for (const it of list) {
    const sn = it && it.snippet ? it.snippet : {};
    const name = cleanSearchTitle(sn.title);
    if (!name || name.length < 2 || seen.has(name)) continue;
    seen.add(name);
    const thumbs = sn.thumbnails || {};
    const imageUrl = (thumbs.medium && thumbs.medium.url) || (thumbs.high && thumbs.high.url) || (thumbs.default && thumbs.default.url) || '';
    out.push({ name, hint: cleanSearchTitle(sn.channelTitle || '') || '유튜브', imageUrl });
    if (out.length >= SEARCH_DISPLAY) break;
  }
  return out;
}

async function cachedSearch(env, queryKey) {
  const row = await dbFirst(env, 'SELECT * FROM search_cache WHERE query_key = ?', [queryKey]);
  if (!row) return null;
  let items = [];
  try { items = JSON.parse(row.payload); } catch (err) { items = []; }
  return {
    source: row.source,
    items: Array.isArray(items) ? items : [],
    fresh: row.expires_at > utcNow(),
    createdAt: row.created_at,
    expiresAt: row.expires_at,
  };
}

async function saveSearchCache(env, queryKey, source, items) {
  const now = utcNow();
  const expires = futureIso(SEARCH_CACHE_TTL_SEC);
  await dbRun(
    env,
    `INSERT INTO search_cache (query_key, source, payload, created_at, expires_at) VALUES (?, ?, ?, ?, ?)
     ON CONFLICT(query_key) DO UPDATE SET source = excluded.source, payload = excluded.payload, created_at = excluded.created_at, expires_at = excluded.expires_at`,
    [queryKey, source, JSON.stringify(items), now, expires],
  );
}

async function localItemMatches(env, query) {
  const rows = await dbAll(
    env,
    `SELECT name, hint, image_url, COUNT(*) AS n FROM items WHERE name LIKE ? ESCAPE '\\' GROUP BY name ORDER BY n DESC, name ASC LIMIT ?`,
    [likeTerm(query), SEARCH_DISPLAY],
  );
  const seen = new Set();
  const out = [];
  for (const r of rows) {
    if (seen.has(r.name)) continue;
    seen.add(r.name);
    out.push({ name: r.name, hint: r.hint || '이 사이트 기존 항목', imageUrl: r.image_url || '' });
  }
  return out;
}

async function searchItems(request, env, url) {
  const q = cleanLine(url.searchParams.get('q') || '', 40, 1);
  if (q === null) return jsonError(400, 'validation', '검색어를 1~40자로 입력해 주세요.', { fields: { q: '검색어를 1~40자로 입력해 주세요.' } });
  const requested = (url.searchParams.get('source') || 'auto').trim().toLowerCase();
  if (!['auto', 'naver', 'youtube'].includes(requested)) {
    return jsonError(400, 'validation', '검색 소스는 auto, naver, youtube 중 하나예요.');
  }
  const day = kstDay();
  const order = requested === 'auto' ? ['naver', 'youtube'] : [requested];
  const notices = [];
  let staleFallback = null;

  for (const source of order) {
    const queryKey = `${source}:${q.toLowerCase()}`;
    const cached = await cachedSearch(env, queryKey);
    if (cached && cached.fresh && cached.items.length) {
      return json({
        ok: true, query: q, source: cached.source, cached: true, stale: false, degraded: false,
        items: cached.items, notice: '',
      });
    }
    if (cached && cached.items.length && !staleFallback) staleFallback = cached;

    if (!searchSourceConfigured(env, source)) {
      notices.push(`${source === 'naver' ? '네이버' : '유튜브'} 검색 키가 설정되지 않았어요`);
      continue;
    }
    const used = await searchUsageToday(env, source, day);
    const limit = searchDailyLimit(env, source);
    if (used >= limit) {
      notices.push(`${source === 'naver' ? '네이버' : '유튜브'} 검색 일일 한도(${limit}회)를 다 썼어요`);
      continue;
    }
    let items = [];
    try {
      await bumpSearchUsage(env, source, day);
      items = source === 'naver' ? await fetchNaverItems(env, q) : await fetchYoutubeItems(env, q);
    } catch (err) {
      notices.push(`${source === 'naver' ? '네이버' : '유튜브'} 검색 호출에 실패했어요`);
      continue;
    }
    if (items.length) {
      await saveSearchCache(env, queryKey, source, items);
      return json({
        ok: true, query: q, source, cached: false, stale: false, degraded: false,
        items, notice: '',
      });
    }
    notices.push(`${source === 'naver' ? '네이버' : '유튜브'} 검색 결과가 비어 있어요`);
  }

  if (staleFallback) {
    return json({
      ok: true, query: q, source: staleFallback.source, cached: true, stale: true, degraded: true,
      items: staleFallback.items,
      notice: '지금은 새로 검색할 수 없어 이전에 저장해 둔 검색 결과를 보여드려요.',
    });
  }
  const local = await localItemMatches(env, q);
  if (local.length) {
    return json({
      ok: true, query: q, source: 'local', cached: true, stale: false, degraded: true,
      items: local,
      notice: '외부 검색을 쓸 수 없어 이 사이트에 이미 있는 항목에서 찾았어요.',
    });
  }
  return json({
    ok: true, query: q, source: 'none', cached: false, stale: false, degraded: true,
    items: [],
    notice: notices.length
      ? `자동 검색을 쓸 수 없어요(${notices[0]}). 항목을 직접 입력해 주세요.`
      : '검색 결과가 없어요. 다른 검색어를 넣거나 항목을 직접 입력해 주세요.',
  });
}

// ───────────────────────────── 관리자 인증 ─────────────────────────────

function b64urlEncodeBytes(bytes) {
  let binary = '';
  bytes.forEach((b) => { binary += String.fromCharCode(b); });
  return btoa(binary).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/g, '');
}

function b64urlDecodeBytes(text) {
  const pad = text.length % 4 ? '='.repeat(4 - (text.length % 4)) : '';
  const binary = atob(text.replace(/-/g, '+').replace(/_/g, '/') + pad);
  const out = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i += 1) out[i] = binary.charCodeAt(i);
  return out;
}

function constantTimeEqual(a, b) {
  if (!a || !b || a.length !== b.length) return false;
  let diff = 0;
  for (let i = 0; i < a.length; i += 1) diff |= a[i] ^ b[i];
  return diff === 0;
}

async function adminSessionKey(env) {
  const raw = new TextEncoder().encode(`${env.ADMIN_USERNAME}|${env.ADMIN_PASSWORD}|rank-admin-session-v1`);
  return crypto.subtle.importKey('raw', raw, { name: 'HMAC', hash: 'SHA-256' }, false, ['sign']);
}

async function createAdminToken(env) {
  const now = Math.floor(Date.now() / 1000);
  const payload = b64urlEncodeBytes(new TextEncoder().encode(JSON.stringify({
    v: 1, sub: 'admin', iat: now, exp: now + ADMIN_SESSION_TTL,
  })));
  const sig = await crypto.subtle.sign('HMAC', await adminSessionKey(env), new TextEncoder().encode(payload));
  return `${payload}.${b64urlEncodeBytes(new Uint8Array(sig))}`;
}

async function verifyAdminToken(env, token) {
  if (typeof token !== 'string' || !token) return null;
  const parts = token.split('.');
  if (parts.length !== 2) return null;
  const [payload, sig] = parts;
  let given;
  try {
    given = b64urlDecodeBytes(sig);
  } catch (err) {
    return null;
  }
  const expected = new Uint8Array(
    await crypto.subtle.sign('HMAC', await adminSessionKey(env), new TextEncoder().encode(payload)),
  );
  if (!constantTimeEqual(expected, given)) return null;
  try {
    const data = JSON.parse(new TextDecoder().decode(b64urlDecodeBytes(payload)));
    if (!data || data.sub !== 'admin') return null;
    if (!Number.isFinite(data.exp) || data.exp * 1000 <= Date.now()) return null;
    return data;
  } catch (err) {
    return null;
  }
}

function adminConfigured(env) {
  return typeof env.ADMIN_USERNAME === 'string' && env.ADMIN_USERNAME.trim().length >= 3
    && typeof env.ADMIN_PASSWORD === 'string' && env.ADMIN_PASSWORD.length >= 8;
}

async function adminCredentialsMatch(env, username, password) {
  if (!adminConfigured(env)) return false;
  if (typeof username !== 'string' || typeof password !== 'string') return false;
  const user = username.trim();
  if (!user || !password) return false;
  const enc = new TextEncoder();
  const [u1, u2, p1, p2] = await Promise.all([
    crypto.subtle.digest('SHA-256', enc.encode(`admin-user:${user}`)),
    crypto.subtle.digest('SHA-256', enc.encode(`admin-user:${env.ADMIN_USERNAME.trim()}`)),
    crypto.subtle.digest('SHA-256', enc.encode(`admin-pass:${password}`)),
    crypto.subtle.digest('SHA-256', enc.encode(`admin-pass:${env.ADMIN_PASSWORD}`)),
  ]);
  const userOk = constantTimeEqual(new Uint8Array(u1), new Uint8Array(u2));
  const passOk = constantTimeEqual(new Uint8Array(p1), new Uint8Array(p2));
  return userOk && passOk;
}

function parseCookies(header) {
  const out = {};
  if (!header) return out;
  header.split(';').forEach((part) => {
    const idx = part.indexOf('=');
    if (idx < 0) return;
    const key = part.slice(0, idx).trim();
    if (!key || key in out) return;
    out[key] = part.slice(idx + 1).trim();
  });
  return out;
}

function adminSetCookie(request, token, maxAge) {
  const url = new URL(request.url);
  const secure = url.protocol === 'https:' || request.headers.get('X-Forwarded-Proto') === 'https';
  const parts = [
    `${ADMIN_COOKIE}=${token}`, 'Path=/', 'HttpOnly', 'SameSite=Strict', `Max-Age=${maxAge}`,
  ];
  if (secure) parts.push('Secure');
  return parts.join('; ');
}

async function adminSession(request, env) {
  const token = parseCookies(request.headers.get('Cookie'))[ADMIN_COOKIE];
  return await verifyAdminToken(env, token);
}

async function adminLogin(request, env, url) {
  if (!adminConfigured(env)) {
    return jsonError(503, 'admin_not_configured', '관리자 계정이 아직 설정되지 않았어요. ADMIN_USERNAME·ADMIN_PASSWORD를 설정해 주세요.');
  }
  const parsed = await readBody(request);
  if (!parsed.ok) return parsed.response;
  const { username, password } = parsed.data;
  if (!(await adminCredentialsMatch(env, username, password))) {
    return jsonError(401, 'invalid_credentials', '아이디 또는 비밀번호가 올바르지 않아요.');
  }
  const token = await createAdminToken(env);
  return new Response(JSON.stringify({ ok: true, authenticated: true, username: env.ADMIN_USERNAME.trim(), expiresIn: ADMIN_SESSION_TTL }), {
    status: 200,
    headers: { ...JSON_HEADERS, 'Set-Cookie': adminSetCookie(request, token, ADMIN_SESSION_TTL) },
  });
}

function adminLogout(request) {
  return new Response(JSON.stringify({ ok: true, message: '로그아웃했어요.' }), {
    status: 200,
    headers: { ...JSON_HEADERS, 'Set-Cookie': adminSetCookie(request, '', 0) },
  });
}

// ───────────────────────────── 관리자 데이터 ─────────────────────────────

function adminCommentObj(row) {
  return {
    id: Number(row.id),
    topicId: Number(row.topic_id),
    topicTitle: row.topic_title || '',
    topicStatus: row.topic_status || 'active',
    body: row.body,
    authorNick: row.author_nick || '익명',
    isHidden: Number(row.is_hidden) === 1,
    reportCount: Number(row.open_report_count || 0),
    createdAt: row.created_at,
  };
}

function adminTopicObj(row) {
  return {
    id: Number(row.id),
    slug: row.slug,
    title: row.title,
    emoji: row.emoji || '🏆',
    category: row.category,
    categoryLabel: categoryLabel(row.category),
    description: row.description || '',
    status: row.status,
    isPinned: Number(row.is_pinned) === 1,
    isSeed: Number(row.is_seed) === 1,
    itemCount: Number(row.item_count || 0),
    submissionCount: Number(row.submission_count || 0),
    commentCount: Number(row.comment_count || 0),
    hiddenCommentCount: Number(row.hidden_comment_count || 0),
    avgGrade: round1(row.avg_grade),
    avgTier: tierFromAvg(row.avg_grade),
    createdAt: row.created_at,
    updatedAt: row.updated_at,
  };
}

async function adminOverview(env) {
  const today = kstDay();
  const todayStart = kstDayStartIso(today);
  const sevenDayStart = kstDayStartIso(kstDay(new Date(Date.now() - 6 * 86400 * 1000)));

  const totals = await dbFirst(
    env,
    `SELECT
      (SELECT COUNT(*) FROM topics WHERE status = 'active') AS topic_count,
      (SELECT COUNT(*) FROM topics WHERE status = 'hidden') AS hidden_topic_count,
      (SELECT COUNT(*) FROM topics WHERE is_seed = 0 AND status != 'deleted') AS user_topic_count,
      (SELECT COUNT(*) FROM tier_submissions s JOIN topics t ON t.id = s.topic_id WHERE t.status = 'active') AS submission_count,
      (SELECT COUNT(*) FROM tier_votes v JOIN topics t ON t.id = v.topic_id WHERE t.status = 'active') AS item_vote_count,
      (SELECT COUNT(*) FROM comments c JOIN topics t ON t.id = c.topic_id WHERE t.status = 'active' AND c.is_hidden = 0) AS comment_count,
      (SELECT COUNT(*) FROM comments WHERE is_hidden = 1) AS hidden_comment_count,
      (SELECT COUNT(*) FROM reports WHERE status = 'open') AS open_report_count,
      (SELECT COUNT(DISTINCT comment_id) FROM reports WHERE status = 'open') AS reported_comment_count`,
  );

  const todayRow = await dbFirst(
    env,
    `SELECT
      (SELECT COUNT(*) FROM tier_submissions WHERE created_at >= ?) AS submissions,
      (SELECT COUNT(*) FROM tier_votes WHERE created_at >= ?) AS item_votes,
      (SELECT COUNT(*) FROM comments WHERE created_at >= ?) AS comments`,
    [todayStart, todayStart, todayStart],
  );

  const subDaily = await dbAll(
    env,
    "SELECT substr(datetime(created_at, '+9 hours'), 1, 10) AS day, COUNT(*) AS n FROM tier_submissions WHERE created_at >= ? GROUP BY day",
    [sevenDayStart],
  );
  const comDaily = await dbAll(
    env,
    "SELECT substr(datetime(created_at, '+9 hours'), 1, 10) AS day, COUNT(*) AS n FROM comments WHERE created_at >= ? GROUP BY day",
    [sevenDayStart],
  );
  const voteDaily = await dbAll(
    env,
    "SELECT substr(datetime(created_at, '+9 hours'), 1, 10) AS day, COUNT(*) AS n FROM tier_votes WHERE created_at >= ? GROUP BY day",
    [sevenDayStart],
  );
  const maps = { sub: {}, com: {}, vote: {} };
  subDaily.forEach((r) => { maps.sub[r.day] = Number(r.n); });
  comDaily.forEach((r) => { maps.com[r.day] = Number(r.n); });
  voteDaily.forEach((r) => { maps.vote[r.day] = Number(r.n); });
  const days = [];
  for (let i = 6; i >= 0; i -= 1) {
    const d = kstDay(new Date(Date.now() - i * 86400 * 1000));
    days.push({
      date: d,
      label: `${Number(d.slice(5, 7))}/${Number(d.slice(8, 10))}`,
      submissions: maps.sub[d] || 0,
      comments: maps.com[d] || 0,
      itemVotes: maps.vote[d] || 0,
    });
  }

  const topRows = await dbAll(
    env,
    `SELECT t.*,
       (SELECT COUNT(*) FROM items i WHERE i.topic_id = t.id) AS item_count,
       (SELECT COUNT(*) FROM tier_submissions s WHERE s.topic_id = t.id) AS submission_count,
       (SELECT COUNT(*) FROM comments c WHERE c.topic_id = t.id AND c.is_hidden = 0) AS comment_count,
       (SELECT AVG(v.grade) FROM tier_votes v WHERE v.topic_id = t.id) AS avg_grade
     FROM topics t
     WHERE t.status = 'active'
     ORDER BY submission_count DESC, comment_count DESC, t.id ASC
     LIMIT 10`,
  );

  return {
    generatedAt: utcNow(),
    today,
    totals: {
      topicCount: Number(totals.topic_count),
      hiddenTopicCount: Number(totals.hidden_topic_count),
      userTopicCount: Number(totals.user_topic_count),
      submissionCount: Number(totals.submission_count),
      itemVoteCount: Number(totals.item_vote_count),
      commentCount: Number(totals.comment_count),
      hiddenCommentCount: Number(totals.hidden_comment_count),
      openReportCount: Number(totals.open_report_count),
      reportedCommentCount: Number(totals.reported_comment_count),
    },
    todayStats: {
      submissions: Number(todayRow.submissions),
      itemVotes: Number(todayRow.item_votes),
      comments: Number(todayRow.comments),
    },
    days,
    topTopics: topRows.map((row) => ({
      id: Number(row.id),
      title: row.title,
      emoji: row.emoji || '🏆',
      categoryLabel: categoryLabel(row.category),
      isPinned: Number(row.is_pinned) === 1,
      itemCount: Number(row.item_count || 0),
      submissionCount: Number(row.submission_count || 0),
      commentCount: Number(row.comment_count || 0),
      avgGrade: round1(row.avg_grade),
      avgTier: tierFromAvg(row.avg_grade),
    })),
  };
}

async function adminComments(env, url) {
  const status = url.searchParams.get('status') || 'all';
  if (!['all', 'visible', 'hidden', 'reported'].includes(status)) {
    return jsonError(400, 'invalid_status', '댓글 상태 필터가 올바르지 않아요.');
  }
  const search = cleanLine(url.searchParams.get('search') || '', 60) || '';
  const params = [];
  let where = '1 = 1';
  if (status === 'visible') where += ' AND c.is_hidden = 0';
  if (status === 'hidden') where += ' AND c.is_hidden = 1';
  if (status === 'reported') where += ' AND EXISTS (SELECT 1 FROM reports r WHERE r.comment_id = c.id AND r.status = \'open\')';
  if (search) {
    where += " AND (c.body LIKE ? ESCAPE '\\' OR c.author_nick LIKE ? ESCAPE '\\' OR t.title LIKE ? ESCAPE '\\')";
    const term = likeTerm(search);
    params.push(term, term, term);
  }
  const tid = Number(url.searchParams.get('topicId') || 0);
  if (tid > 0) {
    where += ' AND c.topic_id = ?';
    params.push(tid);
  }
  const limit = Math.max(1, Math.min(Number(url.searchParams.get('limit')) || 60, 200));
  const rows = await dbAll(
    env,
    `SELECT c.*, t.title AS topic_title, t.status AS topic_status,
       (SELECT COUNT(*) FROM reports r WHERE r.comment_id = c.id AND r.status = 'open') AS open_report_count
     FROM comments c JOIN topics t ON t.id = c.topic_id
     WHERE ${where}
     ORDER BY c.created_at DESC, c.id DESC
     LIMIT ?`,
    [...params, limit],
  );
  const totalRow = await dbFirst(
    env,
    `SELECT COUNT(*) AS n FROM comments c JOIN topics t ON t.id = c.topic_id WHERE ${where}`,
    params,
  );
  const counts = await dbFirst(
    env,
    `SELECT
      (SELECT COUNT(*) FROM comments) AS all_count,
      (SELECT COUNT(*) FROM comments WHERE is_hidden = 0) AS visible_count,
      (SELECT COUNT(*) FROM comments WHERE is_hidden = 1) AS hidden_count,
      (SELECT COUNT(DISTINCT comment_id) FROM reports WHERE status = 'open') AS reported_count`,
  );
  return json({
    ok: true, status, search, topicId: tid || null,
    comments: rows.map(adminCommentObj),
    total: Number(totalRow.n),
    counts: {
      all: Number(counts.all_count),
      visible: Number(counts.visible_count),
      hidden: Number(counts.hidden_count),
      reported: Number(counts.reported_count),
    },
    limit,
  });
}

async function adminTopics(env, url) {
  const status = url.searchParams.get('status') || 'all';
  if (!['all', 'active', 'hidden', 'deleted'].includes(status)) {
    return jsonError(400, 'invalid_status', '주제 상태 필터가 올바르지 않아요.');
  }
  const search = cleanLine(url.searchParams.get('search') || '', 60) || '';
  const params = [];
  let where = '1 = 1';
  if (status !== 'all') {
    where += ' AND t.status = ?';
    params.push(status);
  }
  if (search) {
    where += " AND (t.title LIKE ? ESCAPE '\\' OR t.description LIKE ? ESCAPE '\\')";
    const term = likeTerm(search);
    params.push(term, term);
  }
  const limit = Math.max(1, Math.min(Number(url.searchParams.get('limit')) || 100, 200));
  const rows = await dbAll(
    env,
    `SELECT t.*,
       (SELECT COUNT(*) FROM items i WHERE i.topic_id = t.id) AS item_count,
       (SELECT COUNT(*) FROM tier_submissions s WHERE s.topic_id = t.id) AS submission_count,
       (SELECT COUNT(*) FROM comments c WHERE c.topic_id = t.id AND c.is_hidden = 0) AS comment_count,
       (SELECT COUNT(*) FROM comments c WHERE c.topic_id = t.id AND c.is_hidden = 1) AS hidden_comment_count,
       (SELECT AVG(v.grade) FROM tier_votes v WHERE v.topic_id = t.id) AS avg_grade
     FROM topics t
     WHERE ${where}
     ORDER BY (t.status = 'deleted') ASC, t.is_pinned DESC, t.created_at DESC, t.id DESC
     LIMIT ?`,
    [...params, limit],
  );
  const totalRow = await dbFirst(env, `SELECT COUNT(*) AS n FROM topics t WHERE ${where}`, params);
  const counts = await dbFirst(
    env,
    `SELECT
      (SELECT COUNT(*) FROM topics) AS all_count,
      (SELECT COUNT(*) FROM topics WHERE status = 'active') AS active_count,
      (SELECT COUNT(*) FROM topics WHERE status = 'hidden') AS hidden_count,
      (SELECT COUNT(*) FROM topics WHERE status = 'deleted') AS deleted_count`,
  );
  return json({
    ok: true, status, search,
    topics: rows.map(adminTopicObj),
    total: Number(totalRow.n),
    counts: {
      all: Number(counts.all_count),
      active: Number(counts.active_count),
      hidden: Number(counts.hidden_count),
      deleted: Number(counts.deleted_count),
    },
    limit,
  });
}

async function setCommentHidden(env, cid, hidden) {
  const row = await dbFirst(env, 'SELECT id FROM comments WHERE id = ?', [cid]);
  if (!row) return jsonError(404, 'not_found', '댓글을 찾을 수 없어요.');
  await dbRun(env, 'UPDATE comments SET is_hidden = ?, updated_at = ? WHERE id = ?', [hidden ? 1 : 0, utcNow(), cid]);
  return json({ ok: true, id: cid, isHidden: hidden, message: hidden ? '댓글을 숨겼어요.' : '댓글을 다시 공개했어요.' });
}

async function deleteAdminComment(env, cid) {
  const row = await dbFirst(env, 'SELECT id FROM comments WHERE id = ?', [cid]);
  if (!row) return jsonError(404, 'not_found', '댓글을 찾을 수 없어요.');
  await dbRun(env, 'DELETE FROM comments WHERE id = ?', [cid]);
  return json({ ok: true, id: cid, deleted: true, message: '댓글을 영구 삭제했어요.' });
}

async function setTopicFlag(env, tid, action) {
  const row = await dbFirst(env, 'SELECT id, status FROM topics WHERE id = ?', [tid]);
  if (!row) return jsonError(404, 'not_found', '주제를 찾을 수 없어요.');
  const now = utcNow();
  if (action === 'pin' || action === 'unpin') {
    if (row.status === 'deleted') return jsonError(409, 'already_deleted', '삭제된 주제는 되살릴 수 없어요.');
    const pin = action === 'pin' ? 1 : 0;
    await dbRun(env, 'UPDATE topics SET is_pinned = ?, updated_at = ? WHERE id = ?', [pin, now, tid]);
    return json({ ok: true, id: tid, isPinned: pin === 1, message: pin ? '주제를 추천(고정)으로 올렸어요.' : '주제 고정을 풀었어요.' });
  }
  if (action === 'hide' || action === 'restore') {
    if (row.status === 'deleted') return jsonError(409, 'already_deleted', '삭제된 주제는 되살릴 수 없어요.');
    const next = action === 'hide' ? 'hidden' : 'active';
    await dbRun(env, 'UPDATE topics SET status = ?, updated_at = ? WHERE id = ?', [next, now, tid]);
    return json({ ok: true, id: tid, status: next, message: next === 'hidden' ? '주제를 숨겼어요.' : '주제를 다시 공개했어요.' });
  }
  if (action === 'delete') {
    await dbRun(env, "UPDATE topics SET status = 'deleted', is_pinned = 0, updated_at = ? WHERE id = ?", [now, tid]);
    return json({ ok: true, id: tid, status: 'deleted', message: '주제를 삭제했어요.' });
  }
  return jsonError(400, 'invalid_action', '알 수 없는 동작이에요.');
}

async function handleAdmin(request, env, url, path, method) {
  if (method === 'POST' && path === '/api/admin/login') return await adminLogin(request, env, url);
  if (method === 'POST' && path === '/api/admin/logout') return adminLogout(request);

  if (!adminConfigured(env)) {
    return jsonError(503, 'admin_not_configured', '관리자 계정이 아직 설정되지 않았어요.');
  }
  const session = await adminSession(request, env);
  if (!session) return jsonError(401, 'unauthorized', '관리자 로그인이 필요해요.');

  if (method === 'GET' && path === '/api/admin/me') {
    return json({ ok: true, authenticated: true, username: env.ADMIN_USERNAME.trim(), expiresAt: new Date(session.exp * 1000).toISOString() });
  }
  if (method === 'GET' && path === '/api/admin/overview') {
    return json({ ok: true, stats: await adminOverview(env) });
  }
  if (method === 'GET' && path === '/api/admin/comments') {
    return await adminComments(env, url);
  }
  let m = path.match(/^\/api\/admin\/comments\/(\d+)\/(hide|restore)$/);
  if (m && method === 'POST') return await setCommentHidden(env, Number(m[1]), m[2] === 'hide');
  m = path.match(/^\/api\/admin\/comments\/(\d+)$/);
  if (m && method === 'DELETE') return await deleteAdminComment(env, Number(m[1]));

  if (method === 'GET' && path === '/api/admin/topics') {
    return await adminTopics(env, url);
  }
  m = path.match(/^\/api\/admin\/topics\/(\d+)\/(pin|unpin|hide|restore)$/);
  if (m && method === 'POST') return await setTopicFlag(env, Number(m[1]), m[2]);
  m = path.match(/^\/api\/admin\/topics\/(\d+)$/);
  if (m && method === 'DELETE') return await setTopicFlag(env, Number(m[1]), 'delete');

  return jsonError(404, 'not_found', '없는 관리자 API 주소예요.');
}

// ───────────────────────────── GET 라우터 ─────────────────────────────

async function handleGet(request, env, url, path) {
  if (path === '/api/health') {
    const row = await dbFirst(env, 'SELECT 1 AS ok');
    return json({ ok: true, db: row && Number(row.ok) === 1 ? 'ok' : 'error', runtime: 'cloudflare-pages-functions' });
  }
  if (path === '/api/config') {
    return json({
      ok: true,
      siteUrl: SITE_URL,
      siteName: SITE_NAME,
      adsense: {
        client: ADSENSE_CLIENT,
        enabled: true,
        slots: { top: '5876508473', mid: '8728380018', bottom: '3476053339' },
      },
      turnstileEnabled: Boolean(env.TURNSTILE_SECRET_KEY),
      turnstileSiteKey: env.TURNSTILE_SITE_KEY || '',
      turnstileTestMode: Boolean(env.TURNSTILE_TEST_MODE) && env.TURNSTILE_TEST_MODE !== '0' && env.TURNSTILE_TEST_MODE !== 'false',
      categories: CATEGORY_KEYS.map((key) => ({ key, label: categoryLabel(key) })),
      tiers: TIERS,
      search: {
        naverConfigured: searchSourceConfigured(env, 'naver'),
        youtubeConfigured: searchSourceConfigured(env, 'youtube'),
        dailyLimit: { naver: searchDailyLimit(env, 'naver'), youtube: searchDailyLimit(env, 'youtube') },
        cacheTtlSeconds: SEARCH_CACHE_TTL_SEC,
      },
    });
  }
  if (path === '/api/topics') return await listTopics(env, url);
  if (path === '/api/search-items') return await searchItems(request, env, url);

  let m = path.match(/^\/api\/topics\/([A-Za-z0-9_-]+)\/comments$/);
  if (m) return await listComments(env, url, m[1]);

  m = path.match(/^\/api\/topics\/([A-Za-z0-9_-]+)$/);
  if (m) return await getTopicDetail(request, env, url, m[1]);

  return jsonError(404, 'not_found', '없는 API 주소예요.');
}

// ───────────────────────────── 엔트리 ─────────────────────────────

export async function onRequest(context) {
  const { request, env } = context;
  const url = new URL(request.url);
  const path = url.pathname.replace(/\/+$/, '') || '/';
  const method = request.method.toUpperCase();

  if (!env.DB) {
    return jsonError(500, 'db_not_configured', 'D1 데이터베이스 연결이 아직 설정되지 않았어요.');
  }
  try {
    if (method === 'OPTIONS') {
      return new Response(null, {
        status: 204,
        headers: { 'Access-Control-Allow-Methods': 'GET,POST,DELETE,OPTIONS', 'Access-Control-Allow-Headers': 'Content-Type,X-Voter-Id' },
      });
    }
    if (path === '/api/admin' || path.startsWith('/api/admin/')) {
      return await handleAdmin(request, env, url, path, method);
    }
    if (method === 'GET') return await handleGet(request, env, url, path);
    if (method === 'POST' && path === '/api/topics') return await createTopic(request, env, url);

    let m = path.match(/^\/api\/topics\/([A-Za-z0-9_-]+)\/submit$/);
    if (m && method === 'POST') return await submitTier(request, env, url, m[1]);

    m = path.match(/^\/api\/topics\/([A-Za-z0-9_-]+)\/comments$/);
    if (m && method === 'POST') return await createComment(request, env, url, m[1]);

    m = path.match(/^\/api\/comments\/(\d+)\/(verify|delete|report)$/);
    if (m && method === 'POST') {
      const cid = Number(m[1]);
      if (m[2] === 'verify') return await verifyCommentPassword(request, env, cid);
      if (m[2] === 'delete') return await deleteOwnComment(request, env, cid);
      return await reportComment(request, env, url, cid);
    }

    return jsonError(404, 'not_found', '없는 API 주소예요.');
  } catch (err) {
    console.error('rank-tier api error', err && err.stack ? err.stack : err);
    return jsonError(500, 'server_error', '서버에서 문제가 생겼어요. 잠시 후 다시 시도해 주세요.');
  }
}
