#!/usr/bin/env python3
"""🏆 한국형 실시간 티어 메이커 — 로컬 D1/SQLite 에뮬레이션 + API 서버.

Cloudflare Pages Functions(`functions/api/[[path]].js`)와 같은 엔드포인트·응답 계약을
로컬 SQLite에서 그대로 구현한다. 실제 API 왕복·브라우저 UI 테스트에 사용한다.

실행:
    python3 local_server.py --port 8789 --fresh
    python3 local_server.py --db /tmp/rank-test.db --fresh --admin-password local-admin-pw
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import hmac
import html
import json
import mimetypes
import os
import pathlib
import re
import secrets
import sqlite3
import sys
import threading
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

ROOT = pathlib.Path(__file__).resolve().parent
PUBLIC = ROOT / "public"
DEFAULT_DB = ROOT / "local.db"
SITE_URL = "https://rank.1yeol.com"
SITE_NAME = "티어메이커"
ADSENSE_CLIENT = "ca-pub-3132562341790872"
ADSENSE_ENABLED = True
ADSENSE_SLOTS = {"top": "5876508473", "mid": "8728380018", "bottom": "3476053339"}

CATEGORY_LABELS = {
    "food": "🍽 음식·간식",
    "culture": "🎬 문화·콘텐츠",
    "living": "🏠 생활·가전",
    "travel": "🧳 여행·나들이",
    "etc": "✨ 기타",
}
CATEGORY_KEYS = tuple(CATEGORY_LABELS)
TIERS = ("S", "A", "B", "C", "D")
GRADE_TO_TIER = {5: "S", 4: "A", 3: "B", 2: "C", 1: "D"}
TIER_TO_GRADE = {"S": 5, "A": 4, "B": 3, "C": 2, "D": 1}
REPORT_REASONS = {"spam": "광고·스팸", "abuse": "욕설·비방", "sexual": "음란·성적", "other": "기타"}
BAD_WORDS = (
    "시발", "씨발", "병신", "개새끼", "꺼져", "좆", "미친년", "미친놈",
    "fuck", "shit", "bitch", "카지노", "바카라", "토토사이트", "도박사이트",
    "불법대출", "성인광고", "비아그라",
)
BAD_PATTERNS = (
    re.compile(r"https?://", re.I),
    re.compile(r"www\.", re.I),
    re.compile(r"t\.me/", re.I),
    re.compile(r"open\.kakao\.com", re.I),
    re.compile(r"(카톡|텔레그램|오픈채팅)\s*(문의|주소|아이디)", re.I),
)
VOTER_RE = re.compile(r"^[A-Za-z0-9_-]{8,64}$")
PASSWORD_RE = re.compile(r"^\d{4}$")
SLUG_RE = re.compile(r"^[a-z0-9-]{3,48}$")

ADMIN_COOKIE = "rank_admin"
ADMIN_SESSION_TTL = 60 * 60 * 12  # 12시간

SEARCH_CACHE_TTL_SEC = 7 * 24 * 3600
SEARCH_DISPLAY = 12

TOPIC_SELECT = """
SELECT t.*,
  (SELECT COUNT(*) FROM items i WHERE i.topic_id = t.id) AS item_count,
  (SELECT COUNT(*) FROM tier_submissions s WHERE s.topic_id = t.id) AS submission_count,
  (SELECT COUNT(*) FROM comments c WHERE c.topic_id = t.id AND c.is_hidden = 0) AS comment_count,
  (SELECT AVG(v.grade) FROM tier_votes v WHERE v.topic_id = t.id) AS avg_grade
FROM topics t
"""


# ───────────────────────────── 공통 헬퍼 ─────────────────────────────

def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def utc_iso_before(seconds: int) -> str:
    dt = datetime.now(timezone.utc) - timedelta(seconds=seconds)
    return dt.strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def future_iso(seconds: int) -> str:
    dt = datetime.now(timezone.utc) + timedelta(seconds=seconds)
    return dt.strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def kst_day(dt: datetime | None = None) -> str:
    dt = dt or datetime.now(timezone.utc)
    return (dt + timedelta(hours=9)).strftime("%Y-%m-%d")


def kst_day_start_iso(day: str) -> str:
    # day = YYYY-MM-DD (KST) → UTC ISO
    dt = datetime.strptime(day, "%Y-%m-%d").replace(tzinfo=timezone(timedelta(hours=9)))
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def round1(value) -> float | None:
    if value is None or value == "":
        return None
    try:
        n = float(value)
    except (TypeError, ValueError):
        return None
    return round(n + 1e-9, 1) if n >= 0 else round(n - 1e-9, 1)


def tier_from_avg(avg) -> str | None:
    if avg is None or avg == "":
        return None
    try:
        a = float(avg)
    except (TypeError, ValueError):
        return None
    if a >= 4.5:
        return "S"
    if a >= 3.5:
        return "A"
    if a >= 2.5:
        return "B"
    if a >= 1.5:
        return "C"
    return "D"


def parse_grade(value) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int) and 1 <= value <= 5:
        return value
    if isinstance(value, str):
        key = value.strip().upper()
        if key in TIER_TO_GRADE:
            return TIER_TO_GRADE[key]
        if re.fullmatch(r"[1-5]", key):
            return int(key)
    return None


def category_label(key: str) -> str:
    return CATEGORY_LABELS.get(key, key)


def hash_password(password: str, salt: str) -> str:
    return hashlib.sha256(f"{salt}:{password}".encode("utf-8")).hexdigest()


def new_password(password: str) -> tuple[str, str]:
    salt = secrets.token_hex(8)
    return hash_password(password, salt), salt


def clean_line(value, max_len: int, min_len: int = 0) -> str | None:
    if not isinstance(value, str):
        return None
    text = re.sub(r"\s+", " ", value).strip()
    if len(text) < min_len or len(text) > max_len:
        return None
    return text


def text_is_banned(*values) -> bool:
    joined = "\n".join(v for v in values if v).lower()
    if any(word.lower() in joined for word in BAD_WORDS):
        return True
    return any(p.search(joined) for p in BAD_PATTERNS)


def valid_voter(value) -> str | None:
    if isinstance(value, str) and VOTER_RE.fullmatch(value.strip()):
        return value.strip()
    return None


def like_term(value: str) -> str:
    return "%" + re.sub(r"([\\%_])", r"\\\1", str(value)) + "%"


def decode_entities(text: str) -> str:
    return (
        str(text)
        .replace("&quot;", '"')
        .replace("&#39;", "'").replace("&apos;", "'")
        .replace("&lt;", "<").replace("&gt;", ">")
        .replace("&nbsp;", " ")
        .replace("&amp;", "&")
    )


def clean_search_title(raw) -> str:
    s = re.sub(r"<[^>]*>", " ", str(raw or ""))
    s = re.sub(r"\s+", " ", decode_entities(s)).strip()
    parts = re.split(r"\s+[-–|:]\s+", s)
    if parts and len(parts[0].strip()) >= 2:
        s = parts[0].strip()
    if len(s) > 40:
        s = s[:40].strip()
    return s


def parse_cookies(header: str | None) -> dict[str, str]:
    out: dict[str, str] = {}
    if not header:
        return out
    for part in header.split(";"):
        if "=" not in part:
            continue
        key, _, val = part.partition("=")
        key = key.strip()
        if key and key not in out:
            out[key] = val.strip()
    return out


# ───────────────────────────── 관리자 세션 ─────────────────────────────

def admin_configured(username: str, password: str) -> bool:
    return len((username or "").strip()) >= 3 and len(password or "") >= 8


def admin_password_matches(username: str, password: str, given_user, given_pass) -> bool:
    if not admin_configured(username, password):
        return False
    if not isinstance(given_user, str) or not isinstance(given_pass, str):
        return False
    user_ok = hmac.compare_digest(
        hashlib.sha256(f"admin-user:{given_user.strip()}".encode()).digest(),
        hashlib.sha256(f"admin-user:{username.strip()}".encode()).digest(),
    )
    pass_ok = hmac.compare_digest(
        hashlib.sha256(f"admin-pass:{given_pass}".encode()).digest(),
        hashlib.sha256(f"admin-pass:{password}".encode()).digest(),
    )
    return user_ok and pass_ok


def b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def b64url_decode(text: str) -> bytes:
    pad = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + pad)


def admin_session_key(username: str, password: str) -> bytes:
    return f"{username}|{password}|rank-admin-session-v1".encode("utf-8")


def create_admin_token(username: str, password: str) -> str:
    now = int(datetime.now(timezone.utc).timestamp())
    payload = b64url_encode(json.dumps({"v": 1, "sub": "admin", "iat": now, "exp": now + ADMIN_SESSION_TTL}, separators=(",", ":")).encode())
    sig = hmac.new(admin_session_key(username, password), payload.encode(), hashlib.sha256).digest()
    return f"{payload}.{b64url_encode(sig)}"


def verify_admin_token(username: str, password: str, token) -> dict | None:
    if not isinstance(token, str) or not token or token.count(".") != 1:
        return None
    payload, sig = token.split(".")
    try:
        given = b64url_decode(sig)
    except Exception:
        return None
    expected = hmac.new(admin_session_key(username, password), payload.encode(), hashlib.sha256).digest()
    if not hmac.compare_digest(expected, given):
        return None
    try:
        data = json.loads(b64url_decode(payload).decode("utf-8"))
    except Exception:
        return None
    if not isinstance(data, dict) or data.get("sub") != "admin":
        return None
    exp = data.get("exp")
    if not isinstance(exp, (int, float)) or exp * 1000 <= datetime.now(timezone.utc).timestamp() * 1000:
        return None
    return data


# ───────────────────────────── DB 초기화 ─────────────────────────────

def init_db(db_path: pathlib.Path, fresh: bool = False) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    if fresh and db_path.exists():
        db_path.unlink()
    conn = sqlite3.connect(db_path)
    try:
        conn.executescript((ROOT / "schema.sql").read_text(encoding="utf-8"))
        count = conn.execute("SELECT COUNT(*) FROM topics").fetchone()[0]
        if count == 0:
            conn.executescript((ROOT / "seed.sql").read_text(encoding="utf-8"))
        conn.commit()
    finally:
        conn.close()


# ───────────────────────────── 직렬화 ─────────────────────────────

def comment_json(row) -> dict:
    return {
        "id": int(row["id"]),
        "topicId": int(row["topic_id"]),
        "body": row["body"],
        "authorNick": row["author_nick"] or "익명",
        "createdAt": row["created_at"],
        "updatedAt": row["updated_at"] or row["created_at"],
    }


def topic_card_obj(row) -> dict:
    return {
        "id": int(row["id"]),
        "slug": row["slug"],
        "title": row["title"],
        "description": row["description"] or "",
        "category": row["category"],
        "categoryLabel": category_label(row["category"]),
        "emoji": row["emoji"] or "🏆",
        "isPinned": int(row["is_pinned"] or 0) == 1,
        "isSeed": int(row["is_seed"] or 0) == 1,
        "createdAt": row["created_at"],
        "itemCount": int(row["item_count"] or 0),
        "submissionCount": int(row["submission_count"] or 0),
        "commentCount": int(row["comment_count"] or 0),
        "avgRevealed": False,
    }


def grade_row_json(row) -> dict:
    c5 = int(row["c5"] or 0)
    c4 = int(row["c4"] or 0)
    c3 = int(row["c3"] or 0)
    c2 = int(row["c2"] or 0)
    c1 = int(row["c1"] or 0)
    count = c5 + c4 + c3 + c2 + c1
    avg_raw = (c5 * 5 + c4 * 4 + c3 * 3 + c2 * 2 + c1) / count if count > 0 else None
    return {
        "count": count,
        "avgRaw": avg_raw,
        "avgGrade": None if avg_raw is None else round1(avg_raw),
        "avgTier": tier_from_avg(avg_raw),
        "distribution": {"S": c5, "A": c4, "B": c3, "C": c2, "D": c1},
    }


def fetch_preview_items(conn: sqlite3.Connection, topic_ids: list[int]) -> dict[int, list[dict]]:
    out: dict[int, list[dict]] = {tid: [] for tid in topic_ids}
    if not topic_ids:
        return out
    ph = ",".join("?" for _ in topic_ids)
    rows = conn.execute(
        f"SELECT topic_id, name, hint FROM items WHERE topic_id IN ({ph}) ORDER BY topic_id ASC, sort_order ASC, id ASC",
        topic_ids,
    ).fetchall()
    for row in rows:
        bucket = out.setdefault(row["topic_id"], [])
        if len(bucket) < 4:
            bucket.append({"name": row["name"], "hint": row["hint"] or ""})
    return out


def find_topic(conn: sqlite3.Connection, key: str, include_hidden: bool = False):
    status_clause = "t.status IN ('active', 'hidden')" if include_hidden else "t.status = 'active'"
    if re.fullmatch(r"\d+", str(key)):
        return conn.execute(f"{TOPIC_SELECT} WHERE t.id = ? AND {status_clause}", (int(key),)).fetchone()
    slug = str(key or "").strip()
    if not SLUG_RE.fullmatch(slug):
        return None
    return conn.execute(f"{TOPIC_SELECT} WHERE t.slug = ? AND {status_clause}", (slug,)).fetchone()


def build_topic_detail(conn: sqlite3.Connection, row, voter_id: str | None) -> dict:
    topic_id = int(row["id"])
    item_rows = conn.execute(
        """SELECT i.*,
             SUM(CASE WHEN v.grade = 5 THEN 1 ELSE 0 END) AS c5,
             SUM(CASE WHEN v.grade = 4 THEN 1 ELSE 0 END) AS c4,
             SUM(CASE WHEN v.grade = 3 THEN 1 ELSE 0 END) AS c3,
             SUM(CASE WHEN v.grade = 2 THEN 1 ELSE 0 END) AS c2,
             SUM(CASE WHEN v.grade = 1 THEN 1 ELSE 0 END) AS c1
           FROM items i LEFT JOIN tier_votes v ON v.item_id = i.id
           WHERE i.topic_id = ?
           GROUP BY i.id
           ORDER BY i.sort_order ASC, i.id ASC""",
        (topic_id,),
    ).fetchall()
    my_grades: dict[int, int] = {}
    if voter_id:
        mine = conn.execute(
            "SELECT item_id, grade FROM tier_votes WHERE topic_id = ? AND voter_key = ?",
            (topic_id, voter_id),
        ).fetchall()
        for r in mine:
            my_grades[int(r["item_id"])] = int(r["grade"])
    my_submitted = bool(voter_id and my_grades)
    reveal = my_submitted

    total_count = 0
    total_sum = 0.0
    items = []
    for r in item_rows:
        agg = grade_row_json(r)
        total_count += agg["count"]
        if agg["avgRaw"] is not None:
            total_sum += agg["avgRaw"] * agg["count"]
        my_grade = my_grades.get(int(r["id"])) if my_submitted else None
        base = {
            "id": int(r["id"]),
            "topicId": topic_id,
            "name": r["name"],
            "hint": r["hint"] or "",
            "imageUrl": r["image_url"] or "",
            "sortOrder": int(r["sort_order"] or 0),
        }
        if not reveal:
            items.append({
                **base,
                "avgGrade": None, "avgTier": None, "voteCount": None, "distribution": None,
                "myGrade": my_grade,
                "myTier": GRADE_TO_TIER.get(my_grade) if my_grade else None,
                "diff": None,
            })
        else:
            diff = round1(my_grade - agg["avgRaw"]) if (my_grade is not None and agg["avgRaw"] is not None) else None
            items.append({
                **base,
                "avgGrade": agg["avgGrade"], "avgTier": agg["avgTier"],
                "voteCount": agg["count"], "distribution": agg["distribution"],
                "myGrade": my_grade,
                "myTier": GRADE_TO_TIER.get(my_grade) if my_grade else None,
                "diff": diff,
            })

    my_avg_grade = None
    my_avg_tier = None
    if my_submitted:
        graded = [it["myGrade"] for it in items if it["myGrade"] is not None]
        if graded:
            raw = sum(graded) / len(graded)
            my_avg_grade = round1(raw)
            my_avg_tier = tier_from_avg(raw)
    overall_raw = total_sum / total_count if total_count > 0 else None
    comments = conn.execute(
        "SELECT * FROM comments WHERE topic_id = ? AND is_hidden = 0 ORDER BY created_at DESC, id DESC LIMIT 100",
        (topic_id,),
    ).fetchall()
    return {
        "topic": topic_card_obj(row),
        "items": items,
        "locked": not reveal,
        "stats": {
            "topicId": topic_id,
            "itemCount": len(items),
            "submissionCount": int(row["submission_count"] or 0),
            "commentCount": int(row["comment_count"] or 0),
            "totalItemVotes": total_count,
            "avgGrade": round1(overall_raw) if (reveal and overall_raw is not None) else None,
            "avgTier": tier_from_avg(overall_raw) if reveal else None,
            "mySubmitted": my_submitted,
            "myAvgGrade": my_avg_grade,
            "myAvgTier": my_avg_tier,
            "revealed": reveal,
        },
        "comments": [comment_json(c) for c in comments],
    }


# ───────────────────────────── 요청 검증 ─────────────────────────────

def validate_topic_payload(body: dict) -> tuple[str, dict | None, str]:
    errors: dict[str, str] = {}
    title = clean_line(body.get("title"), 30, 2)
    if title is None:
        errors["title"] = "주제 제목은 2~30자로 적어 주세요."
    raw_desc = body.get("description")
    description = "" if raw_desc is None else clean_line(raw_desc, 80, 0)
    if description is None:
        errors["description"] = "설명은 80자 이하로 적어 주세요."
    emoji = body.get("emoji").strip() if isinstance(body.get("emoji"), str) else ""
    if not emoji:
        emoji = "🏆"
    if len(emoji) > 8:
        errors["emoji"] = "이모지는 한 글자만 넣어 주세요."
    category = body.get("category").strip() if isinstance(body.get("category"), str) else "etc"
    if category not in CATEGORY_KEYS:
        category = "etc"
    raw_items = body.get("items") if isinstance(body.get("items"), list) else []
    if len(raw_items) < 4:
        errors["items"] = "항목은 4개 이상 넣어 주세요."
    if len(raw_items) > 16:
        errors["items"] = "항목은 16개까지 넣을 수 있어요."
    items: list[dict] = []
    seen: set[str] = set()
    for raw in raw_items:
        if isinstance(raw, str):
            name = clean_line(raw, 24, 1)
            if name is None:
                errors["items"] = "항목 이름은 1~24자로 적어 주세요."
                break
            if name in seen:
                continue
            seen.add(name)
            items.append({"name": name, "hint": "", "imageUrl": ""})
            continue
        if not isinstance(raw, dict):
            errors["items"] = "항목 형식이 올바르지 않아요."
            break
        name = clean_line(raw.get("name"), 24, 1)
        if name is None:
            errors["items"] = "항목 이름은 1~24자로 적어 주세요."
            break
        hint_raw = raw.get("hint")
        hint = "" if hint_raw is None else clean_line(hint_raw, 40, 0)
        if hint is None:
            errors["items"] = "항목 설명은 40자 이하로 적어 주세요."
            break
        image_url = raw.get("imageUrl").strip() if isinstance(raw.get("imageUrl"), str) else ""
        if image_url and not re.match(r"^https?://\S+$", image_url, re.I):
            image_url = ""
        image_url = image_url[:400]
        if name in seen:
            continue
        seen.add(name)
        items.append({"name": name, "hint": hint, "imageUrl": image_url})
    if "items" not in errors and len(items) < 4:
        errors["items"] = "항목은 4개 이상 넣어 주세요."
    if "items" not in errors and len(items) > 16:
        errors["items"] = "항목은 16개까지 넣을 수 있어요."
    if not errors and text_is_banned(title, description, *[f"{it['name']} {it['hint']}" for it in items]):
        return "banned_word", {"content": "광고·비속어·링크는 등록할 수 없어요."}, "광고·비속어·링크는 등록할 수 없어요."
    if errors:
        return "validation", errors, next(iter(errors.values()))
    return "ok", {"title": title, "description": description, "emoji": emoji, "category": category, "items": items}, ""


def validate_comment(body: dict) -> tuple[str, dict | str, str, str]:
    """→ (code, data|message, message, field)"""
    text = clean_line(body.get("body"), 150, 2)
    if text is None:
        return "validation", "댓글은 2~150자로 적어 주세요.", "댓글은 2~150자로 적어 주세요.", "body"
    raw_nick = body.get("nickname")
    if raw_nick is None or raw_nick == "":
        nick = "익명"
    else:
        nick = clean_line(raw_nick, 16, 1)
    if nick is None:
        return "validation", "닉네임은 1~16자로 적어 주세요.", "닉네임은 1~16자로 적어 주세요.", "nickname"
    password = body.get("password").strip() if isinstance(body.get("password"), str) else ""
    if not PASSWORD_RE.fullmatch(password):
        return "validation", "숫자 4자리 비밀번호를 입력해 주세요.", "숫자 4자리 비밀번호를 입력해 주세요.", "password"
    if text_is_banned(text, nick):
        return "banned_word", "광고·비속어·링크는 등록할 수 없어요.", "광고·비속어·링크는 등록할 수 없어요.", "body"
    return "ok", {"body": text, "nick": nick, "password": password}, "", ""


# ───────────────────────────── HTTP 서버 ─────────────────────────────

class RankServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, addr, handler, db_path: pathlib.Path, public_dir: pathlib.Path,
                 turnstile_secret: str | None = None, turnstile_site_key: str | None = None,
                 turnstile_test_mode: bool | None = None,
                 admin_username: str | None = None, admin_password: str | None = None,
                 naver_client_id: str | None = None, naver_client_secret: str | None = None,
                 youtube_api_key: str | None = None,
                 naver_api_base: str | None = None, youtube_api_base: str | None = None,
                 naver_daily_limit: int | None = None, youtube_daily_limit: int | None = None,
                 turnstile_verify_url: str | None = None,
                 quiet: bool = True):
        super().__init__(addr, handler)
        self.db_path = db_path
        self.public_dir = public_dir
        self.turnstile_secret = os.environ.get("TURNSTILE_SECRET_KEY", "") if turnstile_secret is None else turnstile_secret
        self.turnstile_site_key = os.environ.get("TURNSTILE_SITE_KEY", "") if turnstile_site_key is None else turnstile_site_key
        self.turnstile_test_mode = (os.environ.get("TURNSTILE_TEST_MODE", "") == "1") if turnstile_test_mode is None else turnstile_test_mode
        self.turnstile_verify_url = os.environ.get("TURNSTILE_VERIFY_URL", "https://challenges.cloudflare.com/turnstile/v0/siteverify") if turnstile_verify_url is None else turnstile_verify_url
        self.admin_username = os.environ.get("ADMIN_USERNAME", "") if admin_username is None else admin_username
        self.admin_password = os.environ.get("ADMIN_PASSWORD", "") if admin_password is None else admin_password
        self.naver_client_id = os.environ.get("NAVER_CLIENT_ID", "") if naver_client_id is None else naver_client_id
        self.naver_client_secret = os.environ.get("NAVER_CLIENT_SECRET", "") if naver_client_secret is None else naver_client_secret
        self.youtube_api_key = os.environ.get("YOUTUBE_API_KEY", "") if youtube_api_key is None else youtube_api_key
        self.naver_api_base = (os.environ.get("NAVER_API_BASE", "https://openapi.naver.com") if naver_api_base is None else naver_api_base).rstrip("/")
        self.youtube_api_base = (os.environ.get("YOUTUBE_API_BASE", "https://www.googleapis.com/youtube/v3") if youtube_api_base is None else youtube_api_base).rstrip("/")
        self.naver_daily_limit = int(os.environ.get("NAVER_DAILY_LIMIT", "800")) if naver_daily_limit is None else naver_daily_limit
        self.youtube_daily_limit = int(os.environ.get("YOUTUBE_DAILY_LIMIT", "50")) if youtube_daily_limit is None else youtube_daily_limit
        self.quiet = quiet


class Handler(SimpleHTTPRequestHandler):
    server: RankServer
    protocol_version = "HTTP/1.1"

    def __init__(self, *args, public_dir: str | None = None, **kwargs):
        super().__init__(*args, directory=public_dir or str(PUBLIC), **kwargs)

    def translate_path(self, path):
        # /admin → admin.html
        clean = urllib.parse.urlsplit(path).path
        if clean in ("/admin", "/admin/"):
            path = "/admin.html"
        return super().translate_path(path)

    def log_message(self, fmt, *args):
        if not self.server.quiet:
            super().log_message(fmt, *args)

    # ── 응답 헬퍼 ──
    def conn(self) -> sqlite3.Connection:
        c = sqlite3.connect(self.server.db_path)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA foreign_keys = ON")
        return c

    def send_json(self, status: int, payload: dict, headers: dict | None = None):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "strict-origin-when-cross-origin")
        self.send_header("Content-Length", str(len(body)))
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def error_json(self, status: int, code: str, message: str, **extra):
        self.send_json(status, {"ok": False, "error": code, "message": message, **extra})

    def _read_raw_body(self) -> bytes:
        """요청 본문을 한 번만 읽어 보관한다(keep-alive 연결에서 본문이 남지 않도록)."""
        if getattr(self, "_raw_body", None) is None:
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                length = 0
            self._raw_body = self.rfile.read(length) if length > 0 else b""
        return self._raw_body

    def read_json(self) -> dict | None:
        raw = self._read_raw_body()
        if len(raw) > 30000:
            self.error_json(413, "too_large", "요청이 너무 커요.")
            return None
        if not raw:
            return {}
        try:
            data = json.loads(raw.decode("utf-8"))
        except Exception:
            self.error_json(400, "invalid_json", "요청 형식이 올바르지 않아요.")
            return None
        if not isinstance(data, dict):
            self.error_json(400, "invalid_json", "요청 형식이 올바르지 않아요.")
            return None
        return data

    def voter_header(self) -> str | None:
        return valid_voter(self.headers.get("X-Voter-Id"))

    def voter_from_query(self) -> str | None:
        qs = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
        vals = qs.get("vid") or []
        return valid_voter(vals[0]) if vals else None

    def get_voter(self, body: dict | None = None) -> str | None:
        return self.voter_header() or self.voter_from_query() or (valid_voter((body or {}).get("voterId")) if body else None)

    def client_key(self, voter: str | None) -> str:
        ip = self.headers.get("CF-Connecting-IP") or self.client_address[0] or "local"
        return hashlib.sha256(f"{ip}|{voter or '-'}".encode()).hexdigest()[:32]

    def check_rate(self, conn, key: str, action: str, limit: int, window_sec: int) -> bool:
        row = conn.execute(
            "SELECT COUNT(*) FROM rate_events WHERE client_key = ? AND action = ? AND created_at >= ?",
            (key, action, utc_iso_before(window_sec)),
        ).fetchone()
        return int(row[0]) < limit

    def record_rate(self, conn, key: str, action: str):
        conn.execute("INSERT INTO rate_events (client_key, action, created_at) VALUES (?, ?, ?)", (key, action, utc_now()))

    # ── Turnstile ──
    def verify_turnstile(self, body: dict) -> bool:
        """True=통과, False=이미 오류 응답을 보냄."""
        secret = self.server.turnstile_secret
        if not secret:
            return True
        token = body.get("turnstileToken")
        token = token.strip() if isinstance(token, str) else ""
        if self.server.turnstile_test_mode and token == "local-test-pass":
            return True
        if not token:
            self.error_json(400, "turnstile_failed", "자동 등록 방지 인증을 완료해 주세요.")
            return False
        try:
            form = urllib.parse.urlencode({
                "secret": secret,
                "response": token,
                "remoteip": self.headers.get("CF-Connecting-IP") or "",
            }).encode()
            req = urllib.request.Request(self.server.turnstile_verify_url, data=form, method="POST",
                                         headers={"Content-Type": "application/x-www-form-urlencoded"})
            with urllib.request.urlopen(req, timeout=8) as res:
                data = json.loads(res.read().decode("utf-8"))
            if not data or not data.get("success"):
                self.error_json(400, "turnstile_failed", "자동 등록 방지 인증에 실패했어요. 다시 시도해 주세요.")
                return False
        except Exception:
            self.error_json(503, "turnstile_unavailable", "자동 등록 방지 확인에 실패했어요. 잠시 후 다시 시도해 주세요.")
            return False
        return True

    def check_password(self, row, password) -> bool:
        if not isinstance(password, str) or not PASSWORD_RE.fullmatch(password):
            return False
        if row["password_hash"] == "seed-account-disabled":
            return False
        return hash_password(password, row["password_salt"]) == row["password_hash"]

    # ── 관리자 쿠키 · 세션 ──
    def admin_cookie_header(self, token: str, max_age: int) -> str:
        parts = [f"{ADMIN_COOKIE}={token}", "Path=/", "HttpOnly", "SameSite=Strict", f"Max-Age={max_age}"]
        if self.headers.get("X-Forwarded-Proto") == "https":
            parts.append("Secure")
        return "; ".join(parts)

    def admin_session(self) -> dict | None:
        token = parse_cookies(self.headers.get("Cookie")).get(ADMIN_COOKIE)
        if not admin_configured(self.server.admin_username, self.server.admin_password):
            return None
        return verify_admin_token(self.server.admin_username, self.server.admin_password, token)

    # ── 라우팅 ──
    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        parsed = urllib.parse.urlsplit(self.path)
        path = parsed.path
        if path.startswith("/api/"):
            self.handle_api_get(path.rstrip("/") or "/")
            return
        m = re.fullmatch(r"/t/([A-Za-z0-9_-]+)/?", path)
        if m:
            self.serve_share_page(m.group(1), parsed.query)
            return
        super().do_GET()

    def do_POST(self):
        self.handle_write("POST")

    def do_PUT(self):
        self.handle_write("PUT")

    def do_DELETE(self):
        self.handle_write("DELETE")

    def send_html(self, status: int, page: str, headers: dict | None = None):
        body = page.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Cache-Control", "public, max-age=60")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Length", str(len(body)))
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def serve_share_page(self, key: str, query: str = ""):
        conn = self.conn()
        try:
            row = find_topic(conn, key)
        finally:
            conn.close()
        if not row:
            self.send_html(404, "<!doctype html><html lang='ko'><meta charset='utf-8'><title>주제를 찾을 수 없어요 | 티어메이커</title><body style='font-family:sans-serif;padding:40px;text-align:center'><h1>주제를 찾을 수 없어요</h1><p><a href='/'>티어메이커 홈으로</a></p></body></html>")
            return
        tid = int(row["id"])
        title = f"{row['title']} 티어표 — 한국형 실시간 티어 메이커"
        desc = f"{(row['description'] or (row['title'] + ' 항목을 S부터 D까지 골라 배치하세요.'))} 지금 {int(row['submission_count'] or 0)}명이 참여했어요. 내 티어표를 저장·공유하고 전체 평균 티어와 비교해 보세요!"
        canonical = f"{SITE_URL}/t/{tid}"
        lang_raw = ((urllib.parse.parse_qs(query).get("lang") or [""])[0] or "").strip().lower()
        lang = lang_raw if lang_raw in ("en", "ko") else ""
        target = f"/?t={tid}" + (f"&lang={lang}" if lang else "")
        e = html.escape
        page = f"""<!doctype html>
<html lang="ko"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{e(title)} | 티어메이커</title>
<meta name="description" content="{e(desc)}">
<link rel="canonical" href="{e(canonical)}">
<link rel="alternate" hreflang="ko" href="{e(canonical)}">
<link rel="alternate" hreflang="en" href="{e(canonical)}?lang=en">
<link rel="alternate" hreflang="x-default" href="{e(canonical)}">
<meta property="og:type" content="website">
<meta property="og:site_name" content="티어메이커">
<meta property="og:locale" content="ko_KR">
<meta property="og:title" content="{e(title)}">
<meta property="og:description" content="{e(desc)}">
<meta property="og:url" content="{e(canonical)}">
<meta property="og:image" content="{SITE_URL}/og-image.png">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:title" content="{e(title)}">
<meta name="twitter:description" content="{e(desc)}">
<meta name="twitter:image" content="{SITE_URL}/og-image.png">
<meta http-equiv="refresh" content="0;url={e(target)}">
<script>location.replace({json.dumps(target)});</script>
</head><body style="font-family:sans-serif;padding:40px;text-align:center">
<h1>{e(row['title'])} 티어표</h1>
<p><a href="{e(target)}">티어메이커에서 내 티어표 만들기 →</a></p>
</body></html>"""
        self.send_html(200, page)

    # ── GET API ──
    def handle_api_get(self, path: str):
        parsed = urllib.parse.urlsplit(self.path)
        qs = urllib.parse.parse_qs(parsed.query)
        if path == "/api/health":
            conn = self.conn()
            try:
                ok = conn.execute("SELECT 1").fetchone()[0] == 1
            finally:
                conn.close()
            self.send_json(200, {"ok": True, "db": "ok" if ok else "error", "runtime": "local-sqlite"})
            return
        if path == "/api/config":
            self.send_json(200, {
                "ok": True,
                "siteUrl": SITE_URL,
                "siteName": SITE_NAME,
                "adsense": {
                    "client": ADSENSE_CLIENT,
                    "enabled": ADSENSE_ENABLED,
                    "slots": dict(ADSENSE_SLOTS),
                },
                "turnstileEnabled": bool(self.server.turnstile_secret),
                "turnstileSiteKey": self.server.turnstile_site_key,
                "turnstileTestMode": bool(self.server.turnstile_test_mode),
                "categories": [{"key": k, "label": category_label(k)} for k in CATEGORY_KEYS],
                "tiers": list(TIERS),
                "search": {
                    "naverConfigured": bool(self.server.naver_client_id and self.server.naver_client_secret),
                    "youtubeConfigured": bool(self.server.youtube_api_key),
                    "dailyLimit": {"naver": self.server.naver_daily_limit, "youtube": self.server.youtube_daily_limit},
                    "cacheTtlSeconds": SEARCH_CACHE_TTL_SEC,
                },
            })
            return
        if path == "/api/admin/me" or path.startswith("/api/admin/"):
            self.handle_admin_get(path, qs)
            return
        if path == "/api/topics":
            self.list_topics(qs)
            return
        if path == "/api/search-items":
            self.search_items(qs)
            return
        m = re.fullmatch(r"/api/topics/([A-Za-z0-9_-]+)/comments", path)
        if m:
            conn = self.conn()
            try:
                row = find_topic(conn, m.group(1))
                if not row:
                    self.error_json(404, "not_found", "주제를 찾을 수 없어요.")
                    return
                rows = conn.execute(
                    "SELECT * FROM comments WHERE topic_id = ? AND is_hidden = 0 ORDER BY created_at DESC, id DESC LIMIT 100",
                    (int(row["id"]),),
                ).fetchall()
                self.send_json(200, {"ok": True, "topicId": int(row["id"]), "comments": [comment_json(c) for c in rows]})
            finally:
                conn.close()
            return
        m = re.fullmatch(r"/api/topics/([A-Za-z0-9_-]+)", path)
        if m:
            self.get_topic_detail(m.group(1))
            return
        self.error_json(404, "not_found", "없는 API 주소예요.")

    def list_topics(self, qs):
        category = (qs.get("category") or ["all"])[0]
        sort = "new" if (qs.get("sort") or ["popular"])[0] == "new" else "popular"
        search = clean_line((qs.get("q") or [""])[0], 40) or ""
        try:
            limit = max(1, min(int((qs.get("limit") or ["60"])[0]) or 60, 60))
        except ValueError:
            limit = 60
        where = "t.status = 'active'"
        params: list = []
        if category != "all":
            if category not in CATEGORY_KEYS:
                self.error_json(400, "invalid_category", "없는 카테고리예요.")
                return
            where += " AND t.category = ?"
            params.append(category)
        if search:
            where += " AND (t.title LIKE ? ESCAPE '\\' OR t.description LIKE ? ESCAPE '\\')"
            term = like_term(search)
            params.extend([term, term])
        if sort == "new":
            order = "t.created_at DESC, t.id DESC"
        else:
            order = "t.is_pinned DESC, (submission_count * 3 + comment_count) DESC, t.created_at DESC, t.id DESC"
        conn = self.conn()
        try:
            rows = conn.execute(f"{TOPIC_SELECT} WHERE {where} ORDER BY {order} LIMIT ?", (*params, limit)).fetchall()
            previews = fetch_preview_items(conn, [int(r["id"]) for r in rows])
            total = conn.execute(f"SELECT COUNT(*) FROM topics t WHERE {where}", params).fetchone()[0]
        finally:
            conn.close()
        topics = []
        for row in rows:
            obj = topic_card_obj(row)
            obj["previewItems"] = [it["name"] for it in previews.get(int(row["id"]), [])]
            topics.append(obj)
        self.send_json(200, {"ok": True, "topics": topics, "total": int(total), "category": category, "sort": sort, "search": search})

    def get_topic_detail(self, key: str):
        voter = self.get_voter()
        conn = self.conn()
        try:
            row = find_topic(conn, key)
            if not row:
                self.error_json(404, "not_found", "주제를 찾을 수 없어요.")
                return
            detail = build_topic_detail(conn, row, voter)
        finally:
            conn.close()
        self.send_json(200, {"ok": True, **detail})

    # ── 검색 API (캐시 · 일일 한도 · 폴백) ──
    def search_source_configured(self, source: str) -> bool:
        if source == "naver":
            return bool(self.server.naver_client_id and self.server.naver_client_secret)
        if source == "youtube":
            return bool(self.server.youtube_api_key)
        return False

    def search_daily_limit(self, source: str) -> int:
        return self.server.naver_daily_limit if source == "naver" else self.server.youtube_daily_limit

    def fetch_json(self, url: str, headers: dict | None = None):
        req = urllib.request.Request(url, headers=headers or {})
        with urllib.request.urlopen(req, timeout=8) as res:
            return json.loads(res.read().decode("utf-8"))

    def fetch_naver_items(self, query: str) -> list[dict]:
        url = f"{self.server.naver_api_base}/v1/search/image.json?query={urllib.parse.quote(query)}&display={SEARCH_DISPLAY}&sort=sim"
        data = self.fetch_json(url, {
            "X-Naver-Client-Id": self.server.naver_client_id,
            "X-Naver-Client-Secret": self.server.naver_client_secret,
        })
        out: list[dict] = []
        seen: set[str] = set()
        for it in (data.get("items") if isinstance(data, dict) else None) or []:
            name = clean_search_title(it.get("title"))
            if not name or len(name) < 2 or name in seen:
                continue
            seen.add(name)
            image_url = str(it.get("thumbnail") or it.get("link") or "").strip()
            out.append({
                "name": name,
                "hint": "네이버 이미지 검색",
                "imageUrl": image_url if re.match(r"^https?://", image_url, re.I) else "",
            })
            if len(out) >= SEARCH_DISPLAY:
                break
        return out

    def fetch_youtube_items(self, query: str) -> list[dict]:
        params = urllib.parse.urlencode({
            "part": "snippet", "type": "video", "q": query, "maxResults": str(SEARCH_DISPLAY),
            "regionCode": "KR", "relevanceLanguage": "ko", "key": self.server.youtube_api_key,
        })
        data = self.fetch_json(f"{self.server.youtube_api_base}/search?{params}")
        out: list[dict] = []
        seen: set[str] = set()
        for it in (data.get("items") if isinstance(data, dict) else None) or []:
            sn = (it or {}).get("snippet") or {}
            name = clean_search_title(sn.get("title"))
            if not name or len(name) < 2 or name in seen:
                continue
            seen.add(name)
            thumbs = sn.get("thumbnails") or {}
            image_url = ((thumbs.get("medium") or {}).get("url") or (thumbs.get("high") or {}).get("url")
                         or (thumbs.get("default") or {}).get("url") or "")
            out.append({
                "name": name,
                "hint": clean_search_title(sn.get("channelTitle") or "") or "유튜브",
                "imageUrl": image_url,
            })
            if len(out) >= SEARCH_DISPLAY:
                break
        return out

    def cached_search(self, conn, query_key: str):
        row = conn.execute("SELECT * FROM search_cache WHERE query_key = ?", (query_key,)).fetchone()
        if not row:
            return None
        try:
            items = json.loads(row["payload"])
        except Exception:
            items = []
        if not isinstance(items, list):
            items = []
        return {
            "source": row["source"],
            "items": items,
            "fresh": row["expires_at"] > utc_now(),
            "createdAt": row["created_at"],
            "expiresAt": row["expires_at"],
        }

    def save_search_cache(self, conn, query_key: str, source: str, items: list[dict]):
        now = utc_now()
        conn.execute(
            """INSERT INTO search_cache (query_key, source, payload, created_at, expires_at) VALUES (?, ?, ?, ?, ?)
               ON CONFLICT(query_key) DO UPDATE SET source = excluded.source, payload = excluded.payload,
                 created_at = excluded.created_at, expires_at = excluded.expires_at""",
            (query_key, source, json.dumps(items, ensure_ascii=False), now, future_iso(SEARCH_CACHE_TTL_SEC)),
        )

    def local_item_matches(self, conn, query: str) -> list[dict]:
        rows = conn.execute(
            """SELECT name, hint, image_url, COUNT(*) AS n FROM items
               WHERE name LIKE ? ESCAPE '\\' GROUP BY name ORDER BY n DESC, name ASC LIMIT ?""",
            (like_term(query), SEARCH_DISPLAY),
        ).fetchall()
        seen: set[str] = set()
        out = []
        for r in rows:
            if r["name"] in seen:
                continue
            seen.add(r["name"])
            out.append({"name": r["name"], "hint": r["hint"] or "이 사이트 기존 항목", "imageUrl": r["image_url"] or ""})
        return out

    def search_items(self, qs):
        q = clean_line((qs.get("q") or [""])[0], 40, 1)
        if q is None:
            self.error_json(400, "validation", "검색어를 1~40자로 입력해 주세요.", fields={"q": "검색어를 1~40자로 입력해 주세요."})
            return
        requested = ((qs.get("source") or ["auto"])[0]).strip().lower()
        if requested not in ("auto", "naver", "youtube"):
            self.error_json(400, "validation", "검색 소스는 auto, naver, youtube 중 하나예요.")
            return
        day = kst_day()
        order = ["naver", "youtube"] if requested == "auto" else [requested]
        notices: list[str] = []
        stale_fallback = None

        conn = self.conn()
        try:
            for source in order:
                query_key = f"{source}:{q.lower()}"
                cached = self.cached_search(conn, query_key)
                if cached and cached["fresh"] and cached["items"]:
                    self.send_json(200, {
                        "ok": True, "query": q, "source": cached["source"], "cached": True, "stale": False,
                        "degraded": False, "items": cached["items"], "notice": "",
                    })
                    return
                if cached and cached["items"] and not stale_fallback:
                    stale_fallback = cached
                if not self.search_source_configured(source):
                    notices.append(f"{'네이버' if source == 'naver' else '유튜브'} 검색 키가 설정되지 않았어요")
                    continue
                used = conn.execute("SELECT count FROM api_usage WHERE day = ? AND source = ?", (day, source)).fetchone()
                used_n = int(used["count"]) if used else 0
                limit = self.search_daily_limit(source)
                if used_n >= limit:
                    notices.append(f"{'네이버' if source == 'naver' else '유튜브'} 검색 일일 한도({limit}회)를 다 썼어요")
                    continue
                conn.execute(
                    "INSERT INTO api_usage (day, source, count) VALUES (?, ?, 1) ON CONFLICT(day, source) DO UPDATE SET count = count + 1",
                    (day, source),
                )
                conn.commit()
                try:
                    items = self.fetch_naver_items(q) if source == "naver" else self.fetch_youtube_items(q)
                except Exception:
                    notices.append(f"{'네이버' if source == 'naver' else '유튜브'} 검색 호출에 실패했어요")
                    continue
                if items:
                    self.save_search_cache(conn, query_key, source, items)
                    conn.commit()
                    self.send_json(200, {
                        "ok": True, "query": q, "source": source, "cached": False, "stale": False,
                        "degraded": False, "items": items, "notice": "",
                    })
                    return
                notices.append(f"{'네이버' if source == 'naver' else '유튜브'} 검색 결과가 비어 있어요")

            if stale_fallback:
                self.send_json(200, {
                    "ok": True, "query": q, "source": stale_fallback["source"], "cached": True, "stale": True,
                    "degraded": True, "items": stale_fallback["items"],
                    "notice": "지금은 새로 검색할 수 없어 이전에 저장해 둔 검색 결과를 보여드려요.",
                })
                return
            local = self.local_item_matches(conn, q)
        finally:
            conn.close()
        if local:
            self.send_json(200, {
                "ok": True, "query": q, "source": "local", "cached": True, "stale": False, "degraded": True,
                "items": local, "notice": "외부 검색을 쓸 수 없어 이 사이트에 이미 있는 항목에서 찾았어요.",
            })
            return
        notice = (f"자동 검색을 쓸 수 없어요({notices[0]}). 항목을 직접 입력해 주세요." if notices
                  else "검색 결과가 없어요. 다른 검색어를 넣거나 항목을 직접 입력해 주세요.")
        self.send_json(200, {"ok": True, "query": q, "source": "none", "cached": False, "stale": False, "degraded": True, "items": [], "notice": notice})

    # ── 쓰기 API ──
    def handle_write(self, method: str):
        self._raw_body = None
        self._read_raw_body()  # keep-alive 연결에서 본문을 비운다
        parsed = urllib.parse.urlsplit(self.path)
        path = parsed.path.rstrip("/") or "/"
        qs = urllib.parse.parse_qs(parsed.query)
        try:
            if path.startswith("/api/admin/"):
                self.handle_admin_write(method, path)
                return
            if method == "POST" and path == "/api/topics":
                self.create_topic()
                return
            m = re.fullmatch(r"/api/topics/([A-Za-z0-9_-]+)/submit", path)
            if m and method == "POST":
                self.submit_tier(m.group(1))
                return
            m = re.fullmatch(r"/api/topics/([A-Za-z0-9_-]+)/comments", path)
            if m and method == "POST":
                self.create_comment(m.group(1))
                return
            m = re.fullmatch(r"/api/comments/(\d+)/(verify|delete|report)", path)
            if m and method == "POST":
                cid = int(m.group(1))
                if m.group(2) == "verify":
                    self.verify_comment_password(cid)
                elif m.group(2) == "delete":
                    self.delete_own_comment(cid)
                else:
                    self.report_comment(cid)
                return
            self.error_json(404, "not_found", "없는 API 주소예요.")
        except Exception as exc:  # pragma: no cover
            self.error_json(500, "server_error", f"서버에서 문제가 생겼어요: {exc}")

    def create_topic(self):
        body = self.read_json()
        if body is None:
            return
        if isinstance(body.get("website"), str) and body["website"].strip():
            self.error_json(400, "spam", "광고·비속어·링크는 등록할 수 없어요.")
            return
        if not self.verify_turnstile(body):
            return
        voter = self.get_voter(body)
        key = self.client_key(voter)
        conn = self.conn()
        try:
            if not self.check_rate(conn, key, "topic", 5, 3600):
                self.error_json(429, "rate_limited", "주제는 1시간에 5개까지 만들 수 있어요. 잠시 후 다시 시도해 주세요.")
                return
            code, data_or_errors, message = validate_topic_payload(body)
            if code != "ok":
                self.error_json(400, code, message, fields=data_or_errors)
                return
            data = data_or_errors
            now = utc_now()
            slug = body.get("slug").strip() if isinstance(body.get("slug"), str) and SLUG_RE.fullmatch(body.get("slug").strip()) else ""
            if not slug:
                slug = f"topic-{int(datetime.now(timezone.utc).timestamp() * 1000):x}-{secrets.token_hex(3)}"
            if conn.execute("SELECT id FROM topics WHERE slug = ?", (slug,)).fetchone():
                self.error_json(409, "slug_taken", "이미 있는 주제 주소예요.")
                return
            cur = conn.execute(
                """INSERT INTO topics (slug, title, description, category, emoji, status, is_pinned, is_seed, created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, 'active', 0, 0, ?, ?)""",
                (slug, data["title"], data["description"], data["category"], data["emoji"], now, now),
            )
            topic_id = int(cur.lastrowid)
            for idx, it in enumerate(data["items"]):
                conn.execute(
                    "INSERT INTO items (topic_id, name, hint, image_url, sort_order, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                    (topic_id, it["name"], it["hint"], it["imageUrl"], idx, now),
                )
            self.record_rate(conn, key, "topic")
            conn.commit()
            row = find_topic(conn, str(topic_id))
            detail = build_topic_detail(conn, row, voter)
        finally:
            conn.close()
        self.send_json(201, {
            "ok": True, "id": topic_id, "slug": slug, "topic": detail["topic"], "items": detail["items"],
            "message": "새 티어 주제를 만들었어요. 이제 등급을 매겨 보세요!",
        })

    def submit_tier(self, key: str):
        conn = self.conn()
        try:
            row = find_topic(conn, key)
            if not row:
                self.error_json(404, "not_found", "주제를 찾을 수 없어요.")
                return
            topic_id = int(row["id"])
            body = self.read_json()
            if body is None:
                return
            voter = self.get_voter(body)
            if not voter:
                self.error_json(400, "missing_voter", "익명 참여 키가 필요해요. 페이지를 새로고침해 주세요.")
                return
            item_ids = [int(r["id"]) for r in conn.execute("SELECT id FROM items WHERE topic_id = ?", (topic_id,)).fetchall()]
            if not item_ids:
                self.error_json(400, "no_items", "이 주제에는 항목이 없어요.")
                return
            raw_grades = body.get("grades")
            grade_map: dict[int, int] = {}
            if isinstance(raw_grades, list):
                for entry in raw_grades:
                    if not isinstance(entry, dict):
                        continue
                    try:
                        iid = int(entry.get("itemId", entry.get("id")))
                    except (TypeError, ValueError):
                        continue
                    g = parse_grade(entry.get("grade"))
                    if iid > 0 and g:
                        grade_map[iid] = g
            elif isinstance(raw_grades, dict):
                for k, v in raw_grades.items():
                    try:
                        iid = int(k)
                    except (TypeError, ValueError):
                        continue
                    g = parse_grade(v)
                    if iid > 0 and g:
                        grade_map[iid] = g
            missing = [i for i in item_ids if i not in grade_map]
            extra = [i for i in grade_map if i not in item_ids]
            if extra:
                self.error_json(400, "invalid_item", "이 주제에 없는 항목이 들어 있어요.")
                return
            if missing:
                self.error_json(400, "incomplete", f"아직 등급을 정하지 않은 항목이 {len(missing)}개 있어요. 모든 항목을 배치해 주세요.", missing=missing)
                return
            ckey = self.client_key(voter)
            if not self.check_rate(conn, ckey, "submit", 30, 600):
                self.error_json(429, "rate_limited", "잠시 후 다시 제출해 주세요.")
                return
            now = utc_now()
            prev = conn.execute("SELECT id FROM tier_submissions WHERE topic_id = ? AND voter_key = ?", (topic_id, voter)).fetchone()
            if prev:
                conn.execute("UPDATE tier_submissions SET updated_at = ? WHERE id = ?", (now, int(prev["id"])))
            else:
                conn.execute(
                    "INSERT INTO tier_submissions (topic_id, voter_key, created_at, updated_at) VALUES (?, ?, ?, ?)",
                    (topic_id, voter, now, now),
                )
            for iid in item_ids:
                conn.execute(
                    """INSERT INTO tier_votes (topic_id, item_id, voter_key, grade, created_at, updated_at)
                       VALUES (?, ?, ?, ?, ?, ?)
                       ON CONFLICT(item_id, voter_key) DO UPDATE SET grade = excluded.grade, updated_at = excluded.updated_at""",
                    (topic_id, iid, voter, grade_map[iid], now, now),
                )
            self.record_rate(conn, ckey, "submit")
            conn.commit()
            fresh = find_topic(conn, str(topic_id))
            detail = build_topic_detail(conn, fresh, voter)
        finally:
            conn.close()
        self.send_json(200 if prev else 201, {
            "ok": True,
            "created": not bool(prev),
            "message": "티어표를 업데이트했어요. 전체 평균 티어를 확인하세요!" if prev else "티어표를 제출했어요! 전체 평균 티어가 공개됐어요.",
            **detail,
        })

    def create_comment(self, key: str):
        conn = self.conn()
        try:
            row = find_topic(conn, key)
            if not row:
                self.error_json(404, "not_found", "주제를 찾을 수 없어요.")
                return
            topic_id = int(row["id"])
            body = self.read_json()
            if body is None:
                return
            if isinstance(body.get("website"), str) and body["website"].strip():
                self.error_json(400, "spam", "광고·비속어·링크는 등록할 수 없어요.")
                return
            if not self.verify_turnstile(body):
                return
            code, data_or_msg, message, field = validate_comment(body)
            if code != "ok":
                self.error_json(400, code, message, fields={field or "body": message})
                return
            data = data_or_msg
            voter = self.get_voter(body)
            ckey = self.client_key(voter)
            if not self.check_rate(conn, ckey, "comment", 3, 60):
                self.error_json(429, "rate_limited", "댓글은 1분에 3개까지 쓸 수 있어요. 잠시 후 다시 시도해 주세요.")
                return
            pw_hash, salt = new_password(data["password"])
            now = utc_now()
            cur = conn.execute(
                "INSERT INTO comments (topic_id, body, author_nick, password_hash, password_salt, is_hidden, created_at, updated_at) VALUES (?, ?, ?, ?, ?, 0, ?, ?)",
                (topic_id, data["body"], data["nick"], pw_hash, salt, now, now),
            )
            cid = int(cur.lastrowid)
            self.record_rate(conn, ckey, "comment")
            conn.commit()
            inserted = conn.execute("SELECT * FROM comments WHERE id = ?", (cid,)).fetchone()
        finally:
            conn.close()
        self.send_json(201, {"ok": True, "comment": comment_json(inserted), "message": "댓글을 등록했어요."})

    def verify_comment_password(self, cid: int):
        conn = self.conn()
        try:
            row = conn.execute("SELECT * FROM comments WHERE id = ?", (cid,)).fetchone()
            if not row:
                self.error_json(404, "not_found", "댓글을 찾을 수 없어요.")
                return
            body = self.read_json()
            if body is None:
                return
            if not self.check_password(row, body.get("password")):
                self.error_json(403, "invalid_password", "비밀번호가 일치하지 않아요.")
                return
        finally:
            conn.close()
        self.send_json(200, {"ok": True, "verified": True})

    def delete_own_comment(self, cid: int):
        conn = self.conn()
        try:
            row = conn.execute("SELECT * FROM comments WHERE id = ?", (cid,)).fetchone()
            if not row:
                self.error_json(404, "not_found", "댓글을 찾을 수 없어요.")
                return
            body = self.read_json()
            if body is None:
                return
            if not self.check_password(row, body.get("password")):
                self.error_json(403, "invalid_password", "비밀번호가 일치하지 않아요.")
                return
            conn.execute("DELETE FROM comments WHERE id = ?", (cid,))
            conn.commit()
        finally:
            conn.close()
        self.send_json(200, {"ok": True, "id": cid, "deleted": True, "message": "댓글을 삭제했어요."})

    def report_comment(self, cid: int):
        conn = self.conn()
        try:
            row = conn.execute("SELECT * FROM comments WHERE id = ?", (cid,)).fetchone()
            if not row:
                self.error_json(404, "not_found", "댓글을 찾을 수 없어요.")
                return
            body = self.read_json()
            if body is None:
                return
            voter = self.get_voter(body)
            if not voter:
                self.error_json(400, "missing_voter", "익명 참여 키가 필요해요. 페이지를 새로고침해 주세요.")
                return
            reason = body.get("reason").strip() if isinstance(body.get("reason"), str) else ""
            if reason not in REPORT_REASONS:
                self.error_json(400, "validation", "신고 사유를 골라 주세요.")
                return
            detail_raw = body.get("detail")
            detail = "" if detail_raw is None else clean_line(detail_raw, 200, 0)
            if detail is None:
                self.error_json(400, "validation", "신고 설명은 200자 이하로 적어 주세요.")
                return
            if detail and text_is_banned(detail):
                self.error_json(400, "banned_word", "광고·비속어·링크는 등록할 수 없어요.")
                return
            ckey = self.client_key(voter)
            if not self.check_rate(conn, ckey, "report", 5, 600):
                self.error_json(429, "rate_limited", "신고는 10분에 5건까지 할 수 있어요.")
                return
            dup = conn.execute("SELECT id FROM reports WHERE comment_id = ? AND reporter_key = ?", (cid, voter)).fetchone()
            if dup:
                self.error_json(409, "already_reported", "이미 신고한 댓글이에요.")
                return
            conn.execute(
                "INSERT INTO reports (comment_id, reporter_key, reason, detail, status, created_at) VALUES (?, ?, ?, ?, 'open', ?)",
                (cid, voter, reason, detail, utc_now()),
            )
            self.record_rate(conn, ckey, "report")
            conn.commit()
        finally:
            conn.close()
        self.send_json(201, {"ok": True, "message": "신고가 접수됐어요. 검토 후 조치할게요."})

    # ── 관리자 ──
    def handle_admin_get(self, path: str, qs):
        if path == "/api/admin/me":
            if not admin_configured(self.server.admin_username, self.server.admin_password):
                self.error_json(503, "admin_not_configured", "관리자 계정이 아직 설정되지 않았어요.")
                return
            session = self.admin_session()
            if not session:
                self.error_json(401, "unauthorized", "관리자 로그인이 필요해요.")
                return
            exp = datetime.fromtimestamp(session["exp"], tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
            self.send_json(200, {"ok": True, "authenticated": True, "username": self.server.admin_username.strip(), "expiresAt": exp})
            return
        if not admin_configured(self.server.admin_username, self.server.admin_password):
            self.error_json(503, "admin_not_configured", "관리자 계정이 아직 설정되지 않았어요.")
            return
        if not self.admin_session():
            self.error_json(401, "unauthorized", "관리자 로그인이 필요해요.")
            return
        if path == "/api/admin/overview":
            self.admin_overview()
            return
        if path == "/api/admin/comments":
            self.admin_comments(qs)
            return
        if path == "/api/admin/topics":
            self.admin_topics(qs)
            return
        self.error_json(404, "not_found", "없는 관리자 API 주소예요.")

    def handle_admin_write(self, method: str, path: str):
        if method == "POST" and path == "/api/admin/login":
            self.admin_login()
            return
        if method == "POST" and path == "/api/admin/logout":
            self.send_json(200, {"ok": True, "message": "로그아웃했어요."}, headers={"Set-Cookie": self.admin_cookie_header("", 0)})
            return
        if not admin_configured(self.server.admin_username, self.server.admin_password):
            self.error_json(503, "admin_not_configured", "관리자 계정이 아직 설정되지 않았어요.")
            return
        if not self.admin_session():
            self.error_json(401, "unauthorized", "관리자 로그인이 필요해요.")
            return
        m = re.fullmatch(r"/api/admin/comments/(\d+)/(hide|restore)", path)
        if m and method == "POST":
            self.admin_set_comment_hidden(int(m.group(1)), m.group(2) == "hide")
            return
        m = re.fullmatch(r"/api/admin/comments/(\d+)", path)
        if m and method == "DELETE":
            self.admin_delete_comment(int(m.group(1)))
            return
        m = re.fullmatch(r"/api/admin/topics/(\d+)/(pin|unpin|hide|restore)", path)
        if m and method == "POST":
            self.admin_set_topic_flag(int(m.group(1)), m.group(2))
            return
        m = re.fullmatch(r"/api/admin/topics/(\d+)", path)
        if m and method == "DELETE":
            self.admin_set_topic_flag(int(m.group(1)), "delete")
            return
        self.error_json(404, "not_found", "없는 관리자 API 주소예요.")

    def admin_login(self):
        if not admin_configured(self.server.admin_username, self.server.admin_password):
            self.error_json(503, "admin_not_configured", "관리자 계정이 아직 설정되지 않았어요. ADMIN_USERNAME·ADMIN_PASSWORD를 설정해 주세요.")
            return
        body = self.read_json()
        if body is None:
            return
        if not admin_password_matches(self.server.admin_username, self.server.admin_password, body.get("username"), body.get("password")):
            self.error_json(401, "invalid_credentials", "아이디 또는 비밀번호가 올바르지 않아요.")
            return
        token = create_admin_token(self.server.admin_username, self.server.admin_password)
        self.send_json(
            200,
            {"ok": True, "authenticated": True, "username": self.server.admin_username.strip(), "expiresIn": ADMIN_SESSION_TTL},
            headers={"Set-Cookie": self.admin_cookie_header(token, ADMIN_SESSION_TTL)},
        )

    def admin_overview(self):
        today = kst_day()
        today_start = kst_day_start_iso(today)
        seven_start = kst_day_start_iso(kst_day(datetime.now(timezone.utc) - timedelta(days=6)))
        conn = self.conn()
        try:
            t = conn.execute(
                """SELECT
                  (SELECT COUNT(*) FROM topics WHERE status = 'active') AS topic_count,
                  (SELECT COUNT(*) FROM topics WHERE status = 'hidden') AS hidden_topic_count,
                  (SELECT COUNT(*) FROM topics WHERE is_seed = 0 AND status != 'deleted') AS user_topic_count,
                  (SELECT COUNT(*) FROM tier_submissions s JOIN topics t ON t.id = s.topic_id WHERE t.status = 'active') AS submission_count,
                  (SELECT COUNT(*) FROM tier_votes v JOIN topics t ON t.id = v.topic_id WHERE t.status = 'active') AS item_vote_count,
                  (SELECT COUNT(*) FROM comments c JOIN topics t ON t.id = c.topic_id WHERE t.status = 'active' AND c.is_hidden = 0) AS comment_count,
                  (SELECT COUNT(*) FROM comments WHERE is_hidden = 1) AS hidden_comment_count,
                  (SELECT COUNT(*) FROM reports WHERE status = 'open') AS open_report_count,
                  (SELECT COUNT(DISTINCT comment_id) FROM reports WHERE status = 'open') AS reported_comment_count"""
            ).fetchone()
            today_row = conn.execute(
                """SELECT
                  (SELECT COUNT(*) FROM tier_submissions WHERE created_at >= ?) AS submissions,
                  (SELECT COUNT(*) FROM tier_votes WHERE created_at >= ?) AS item_votes,
                  (SELECT COUNT(*) FROM comments WHERE created_at >= ?) AS comments""",
                (today_start, today_start, today_start),
            ).fetchone()
            def daily(table: str) -> dict[str, int]:
                rows = conn.execute(
                    f"SELECT substr(datetime(created_at, '+9 hours'), 1, 10) AS day, COUNT(*) AS n FROM {table} WHERE created_at >= ? GROUP BY day",
                    (seven_start,),
                ).fetchall()
                return {r["day"]: int(r["n"]) for r in rows}
            sub_m, com_m, vote_m = daily("tier_submissions"), daily("comments"), daily("tier_votes")
            days = []
            for i in range(6, -1, -1):
                d = kst_day(datetime.now(timezone.utc) - timedelta(days=i))
                days.append({
                    "date": d,
                    "label": f"{int(d[5:7])}/{int(d[8:10])}",
                    "submissions": sub_m.get(d, 0),
                    "comments": com_m.get(d, 0),
                    "itemVotes": vote_m.get(d, 0),
                })
            top_rows = conn.execute(
                f"""{TOPIC_SELECT} WHERE t.status = 'active'
                    ORDER BY submission_count DESC, comment_count DESC, t.id ASC LIMIT 10"""
            ).fetchall()
        finally:
            conn.close()
        self.send_json(200, {"ok": True, "stats": {
            "generatedAt": utc_now(),
            "today": today,
            "totals": {
                "topicCount": int(t["topic_count"]),
                "hiddenTopicCount": int(t["hidden_topic_count"]),
                "userTopicCount": int(t["user_topic_count"]),
                "submissionCount": int(t["submission_count"]),
                "itemVoteCount": int(t["item_vote_count"]),
                "commentCount": int(t["comment_count"]),
                "hiddenCommentCount": int(t["hidden_comment_count"]),
                "openReportCount": int(t["open_report_count"]),
                "reportedCommentCount": int(t["reported_comment_count"]),
            },
            "todayStats": {
                "submissions": int(today_row["submissions"]),
                "itemVotes": int(today_row["item_votes"]),
                "comments": int(today_row["comments"]),
            },
            "days": days,
            "topTopics": [{
                "id": int(r["id"]), "title": r["title"], "emoji": r["emoji"] or "🏆",
                "categoryLabel": category_label(r["category"]),
                "isPinned": int(r["is_pinned"] or 0) == 1,
                "itemCount": int(r["item_count"] or 0),
                "submissionCount": int(r["submission_count"] or 0),
                "commentCount": int(r["comment_count"] or 0),
                "avgGrade": round1(r["avg_grade"]),
                "avgTier": tier_from_avg(r["avg_grade"]),
            } for r in top_rows],
        }})

    def admin_comments(self, qs):
        status = (qs.get("status") or ["all"])[0]
        if status not in ("all", "visible", "hidden", "reported"):
            self.error_json(400, "invalid_status", "댓글 상태 필터가 올바르지 않아요.")
            return
        search = clean_line((qs.get("search") or [""])[0], 60) or ""
        params: list = []
        where = "1 = 1"
        if status == "visible":
            where += " AND c.is_hidden = 0"
        if status == "hidden":
            where += " AND c.is_hidden = 1"
        if status == "reported":
            where += " AND EXISTS (SELECT 1 FROM reports r WHERE r.comment_id = c.id AND r.status = 'open')"
        if search:
            where += " AND (c.body LIKE ? ESCAPE '\\' OR c.author_nick LIKE ? ESCAPE '\\' OR t.title LIKE ? ESCAPE '\\')"
            term = like_term(search)
            params.extend([term, term, term])
        try:
            tid = int((qs.get("topicId") or ["0"])[0] or 0)
        except ValueError:
            tid = 0
        if tid > 0:
            where += " AND c.topic_id = ?"
            params.append(tid)
        try:
            limit = max(1, min(int((qs.get("limit") or ["60"])[0]) or 60, 200))
        except ValueError:
            limit = 60
        conn = self.conn()
        try:
            rows = conn.execute(
                f"""SELECT c.*, t.title AS topic_title, t.status AS topic_status,
                      (SELECT COUNT(*) FROM reports r WHERE r.comment_id = c.id AND r.status = 'open') AS open_report_count
                    FROM comments c JOIN topics t ON t.id = c.topic_id
                    WHERE {where} ORDER BY c.created_at DESC, c.id DESC LIMIT ?""",
                (*params, limit),
            ).fetchall()
            total = conn.execute(
                f"SELECT COUNT(*) FROM comments c JOIN topics t ON t.id = c.topic_id WHERE {where}", params
            ).fetchone()[0]
            counts = conn.execute(
                """SELECT
                  (SELECT COUNT(*) FROM comments) AS all_count,
                  (SELECT COUNT(*) FROM comments WHERE is_hidden = 0) AS visible_count,
                  (SELECT COUNT(*) FROM comments WHERE is_hidden = 1) AS hidden_count,
                  (SELECT COUNT(DISTINCT comment_id) FROM reports WHERE status = 'open') AS reported_count"""
            ).fetchone()
        finally:
            conn.close()
        self.send_json(200, {
            "ok": True, "status": status, "search": search, "topicId": tid or None,
            "comments": [{
                "id": int(r["id"]), "topicId": int(r["topic_id"]),
                "topicTitle": r["topic_title"] or "", "topicStatus": r["topic_status"] or "active",
                "body": r["body"], "authorNick": r["author_nick"] or "익명",
                "isHidden": int(r["is_hidden"]) == 1,
                "reportCount": int(r["open_report_count"] or 0),
                "createdAt": r["created_at"],
            } for r in rows],
            "total": int(total),
            "counts": {
                "all": int(counts["all_count"]), "visible": int(counts["visible_count"]),
                "hidden": int(counts["hidden_count"]), "reported": int(counts["reported_count"]),
            },
            "limit": limit,
        })

    def admin_topics(self, qs):
        status = (qs.get("status") or ["all"])[0]
        if status not in ("all", "active", "hidden", "deleted"):
            self.error_json(400, "invalid_status", "주제 상태 필터가 올바르지 않아요.")
            return
        search = clean_line((qs.get("search") or [""])[0], 60) or ""
        params: list = []
        where = "1 = 1"
        if status != "all":
            where += " AND t.status = ?"
            params.append(status)
        if search:
            where += " AND (t.title LIKE ? ESCAPE '\\' OR t.description LIKE ? ESCAPE '\\')"
            term = like_term(search)
            params.extend([term, term])
        try:
            limit = max(1, min(int((qs.get("limit") or ["100"])[0]) or 100, 200))
        except ValueError:
            limit = 100
        conn = self.conn()
        try:
            rows = conn.execute(
                f"""SELECT t.*,
                      (SELECT COUNT(*) FROM items i WHERE i.topic_id = t.id) AS item_count,
                      (SELECT COUNT(*) FROM tier_submissions s WHERE s.topic_id = t.id) AS submission_count,
                      (SELECT COUNT(*) FROM comments c WHERE c.topic_id = t.id AND c.is_hidden = 0) AS comment_count,
                      (SELECT COUNT(*) FROM comments c WHERE c.topic_id = t.id AND c.is_hidden = 1) AS hidden_comment_count,
                      (SELECT AVG(v.grade) FROM tier_votes v WHERE v.topic_id = t.id) AS avg_grade
                    FROM topics t WHERE {where}
                    ORDER BY (t.status = 'deleted') ASC, t.is_pinned DESC, t.created_at DESC, t.id DESC LIMIT ?""",
                (*params, limit),
            ).fetchall()
            total = conn.execute(f"SELECT COUNT(*) FROM topics t WHERE {where}", params).fetchone()[0]
            counts = conn.execute(
                """SELECT
                  (SELECT COUNT(*) FROM topics) AS all_count,
                  (SELECT COUNT(*) FROM topics WHERE status = 'active') AS active_count,
                  (SELECT COUNT(*) FROM topics WHERE status = 'hidden') AS hidden_count,
                  (SELECT COUNT(*) FROM topics WHERE status = 'deleted') AS deleted_count"""
            ).fetchone()
        finally:
            conn.close()
        self.send_json(200, {
            "ok": True, "status": status, "search": search,
            "topics": [{
                "id": int(r["id"]), "slug": r["slug"], "title": r["title"], "emoji": r["emoji"] or "🏆",
                "category": r["category"], "categoryLabel": category_label(r["category"]),
                "description": r["description"] or "", "status": r["status"],
                "isPinned": int(r["is_pinned"] or 0) == 1, "isSeed": int(r["is_seed"] or 0) == 1,
                "itemCount": int(r["item_count"] or 0), "submissionCount": int(r["submission_count"] or 0),
                "commentCount": int(r["comment_count"] or 0), "hiddenCommentCount": int(r["hidden_comment_count"] or 0),
                "avgGrade": round1(r["avg_grade"]), "avgTier": tier_from_avg(r["avg_grade"]),
                "createdAt": r["created_at"], "updatedAt": r["updated_at"],
            } for r in rows],
            "total": int(total),
            "counts": {
                "all": int(counts["all_count"]), "active": int(counts["active_count"]),
                "hidden": int(counts["hidden_count"]), "deleted": int(counts["deleted_count"]),
            },
            "limit": limit,
        })

    def admin_set_comment_hidden(self, cid: int, hidden: bool):
        conn = self.conn()
        try:
            row = conn.execute("SELECT id FROM comments WHERE id = ?", (cid,)).fetchone()
            if not row:
                self.error_json(404, "not_found", "댓글을 찾을 수 없어요.")
                return
            conn.execute("UPDATE comments SET is_hidden = ?, updated_at = ? WHERE id = ?", (1 if hidden else 0, utc_now(), cid))
            conn.commit()
        finally:
            conn.close()
        self.send_json(200, {"ok": True, "id": cid, "isHidden": hidden, "message": "댓글을 숨겼어요." if hidden else "댓글을 다시 공개했어요."})

    def admin_delete_comment(self, cid: int):
        conn = self.conn()
        try:
            row = conn.execute("SELECT id FROM comments WHERE id = ?", (cid,)).fetchone()
            if not row:
                self.error_json(404, "not_found", "댓글을 찾을 수 없어요.")
                return
            conn.execute("DELETE FROM comments WHERE id = ?", (cid,))
            conn.commit()
        finally:
            conn.close()
        self.send_json(200, {"ok": True, "id": cid, "deleted": True, "message": "댓글을 영구 삭제했어요."})

    def admin_set_topic_flag(self, tid: int, action: str):
        conn = self.conn()
        try:
            row = conn.execute("SELECT id, status FROM topics WHERE id = ?", (tid,)).fetchone()
            if not row:
                self.error_json(404, "not_found", "주제를 찾을 수 없어요.")
                return
            now = utc_now()
            if action in ("pin", "unpin"):
                if row["status"] == "deleted":
                    self.error_json(409, "already_deleted", "삭제된 주제는 되살릴 수 없어요.")
                    return
                pin = 1 if action == "pin" else 0
                conn.execute("UPDATE topics SET is_pinned = ?, updated_at = ? WHERE id = ?", (pin, now, tid))
                conn.commit()
                self.send_json(200, {"ok": True, "id": tid, "isPinned": pin == 1,
                                     "message": "주제를 추천(고정)으로 올렸어요." if pin else "주제 고정을 풀었어요."})
                return
            if action in ("hide", "restore"):
                if row["status"] == "deleted":
                    self.error_json(409, "already_deleted", "삭제된 주제는 되살릴 수 없어요.")
                    return
                nxt = "hidden" if action == "hide" else "active"
                conn.execute("UPDATE topics SET status = ?, updated_at = ? WHERE id = ?", (nxt, now, tid))
                conn.commit()
                self.send_json(200, {"ok": True, "id": tid, "status": nxt,
                                     "message": "주제를 숨겼어요." if nxt == "hidden" else "주제를 다시 공개했어요."})
                return
            if action == "delete":
                conn.execute("UPDATE topics SET status = 'deleted', is_pinned = 0, updated_at = ? WHERE id = ?", (now, tid))
                conn.commit()
                self.send_json(200, {"ok": True, "id": tid, "status": "deleted", "message": "주제를 삭제했어요."})
                return
            self.error_json(400, "invalid_action", "알 수 없는 동작이에요.")
        finally:
            conn.close()


def create_server(port: int = 8789, db_path: pathlib.Path = DEFAULT_DB, fresh: bool = False,
                  public_dir: pathlib.Path = PUBLIC, quiet: bool = True, **kwargs):
    init_db(db_path, fresh=fresh)
    srv = RankServer(("127.0.0.1", port), Handler, db_path, public_dir, quiet=quiet, **kwargs)
    srv.public_dir = public_dir
    return srv


def main():
    parser = argparse.ArgumentParser(description="티어메이커 로컬 서버 (SQLite)")
    parser.add_argument("--port", type=int, default=8789)
    parser.add_argument("--db", default=str(DEFAULT_DB))
    parser.add_argument("--fresh", action="store_true", help="DB 초기화 후 씨앗 재적용")
    parser.add_argument("--admin-username", default="")
    parser.add_argument("--admin-password", default="")
    parser.add_argument("--turnstile-site-key", default="")
    parser.add_argument("--turnstile-secret", default="")
    parser.add_argument("--turnstile-test-mode", action="store_true")
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args()
    kw = {}
    if args.admin_username:
        kw["admin_username"] = args.admin_username
    if args.admin_password:
        kw["admin_password"] = args.admin_password
    if args.turnstile_site_key:
        kw["turnstile_site_key"] = args.turnstile_site_key
    if args.turnstile_secret:
        kw["turnstile_secret"] = args.turnstile_secret
    if args.turnstile_test_mode:
        kw["turnstile_test_mode"] = True
    srv = create_server(port=args.port, db_path=pathlib.Path(args.db), fresh=args.fresh,
                        quiet=not args.verbose, **kw)
    print(f"티어메이커 로컬 서버: http://127.0.0.1:{args.port}  (DB: {args.db})")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()


if __name__ == "__main__":
    main()
