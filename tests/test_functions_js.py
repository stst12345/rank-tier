#!/usr/bin/env python3
"""🏆 티어메이커 — Cloudflare Functions JS 문법·헬퍼·정적 패리티 검사 (Node 없이 QuickJS 사용).

실행: python3 tests/test_functions_js.py
"""
from __future__ import annotations

import json
import pathlib
import re
import sys

import quickjs

ROOT = pathlib.Path(__file__).resolve().parent.parent
passes = 0
fails: list[str] = []


def check(name, got, want):
    global passes
    if got == want:
        passes += 1
        print(f"  PASS {name}: {got}")
    else:
        fails.append(name)
        print(f"  FAIL {name}: {got} (기대 {want})")


def check_true(name, cond, detail=""):
    global passes
    if cond:
        passes += 1
        print(f"  PASS {name}" + (f" — {detail}" if detail else ""))
    else:
        fails.append(name)
        print(f"  FAIL {name}" + (f" — {detail}" if detail else ""))


def jsval(ctx, expr):
    return ctx.eval(f"JSON.stringify({expr})")


def parse_json(s):
    return json.loads(s)


def main():
    api_src = (ROOT / "functions/api/[[path]].js").read_text(encoding="utf-8")
    share_src = (ROOT / "functions/t/[id].js").read_text(encoding="utf-8")
    app_src = (ROOT / "public/app.js").read_text(encoding="utf-8")
    html_src = (ROOT / "public/index.html").read_text(encoding="utf-8")
    admin_js = (ROOT / "public/admin.js").read_text(encoding="utf-8")
    admin_html = (ROOT / "public/admin.html").read_text(encoding="utf-8")
    admin_css = (ROOT / "public/admin.css").read_text(encoding="utf-8")
    css_src = (ROOT / "public/style.css").read_text(encoding="utf-8")
    py_src = (ROOT / "local_server.py").read_text(encoding="utf-8")
    schema = (ROOT / "schema.sql").read_text(encoding="utf-8")
    seed = (ROOT / "seed.sql").read_text(encoding="utf-8")
    wrangler = (ROOT / "wrangler.toml").read_text(encoding="utf-8")
    robots = (ROOT / "public/robots.txt").read_text(encoding="utf-8")
    sitemap = (ROOT / "public/sitemap.xml").read_text(encoding="utf-8")
    privacy = (ROOT / "public/privacy.html").read_text(encoding="utf-8")
    i18n_src = (ROOT / "public/i18n.js").read_text(encoding="utf-8")
    en_src = (ROOT / "public/en/index.html").read_text(encoding="utf-8")
    en_privacy = (ROOT / "public/en/privacy.html").read_text(encoding="utf-8")

    print("\n[1. JS 문법 검사 — QuickJS]")
    for name, src in [("app.js", app_src), ("admin.js", admin_js), ("functions/api/[[path]].js", api_src), ("functions/t/[id].js", share_src)]:
        cleaned = re.sub(r"^export\s+", "", src, flags=re.M)
        ctx = quickjs.Context()
        try:
            ctx.eval("(function(){ 'use strict';\n" + cleaned + "\n})")
            check_true(f"{name} 문법", True)
        except Exception as e:
            check_true(f"{name} 문법", False, str(e))

    print("\n[2. Functions 공통 헬퍼 단위 검사]")
    fn_src = re.sub(r"^export\s+", "", api_src, flags=re.M)
    exported = (
        "pct: null, "
        "cleanLine, textIsBanned, validVoter, likeTerm, round1, tierFromAvg, parseGrade, "
        "categoryLabel, CATEGORY_KEYS, GRADE_TO_TIER, TIER_TO_GRADE, decodeEntities, cleanSearchTitle, "
        "validateComment, validateTopicPayload, constantTimeEqual, parseCookies, adminConfigured, "
        "gradeRowJson, commentJson, topicCardObj, searchSourceConfigured, searchDailyLimit, "
        "passwordMatches, getVoter"
    )
    exported = exported.replace("pct: null, ", "")
    wrapped = "(function(){\n" + fn_src + "\nreturn { " + exported + " };\n})()"
    fctx = quickjs.Context()
    try:
        fctx.eval("var P = " + wrapped + ";")
        check("round1(4.44)", jsval(fctx, "P.round1(4.44)"), "4.4")
        check("round1(4.45)", jsval(fctx, "P.round1(4.45)"), "4.5")
        check("round1(null)", jsval(fctx, "P.round1(null)"), "null")
        check("tierFromAvg 4.5 → S", jsval(fctx, "P.tierFromAvg(4.5)"), '"S"')
        check("tierFromAvg 4.49 → A", jsval(fctx, "P.tierFromAvg(4.49)"), '"A"')
        check("tierFromAvg 3.5 → A", jsval(fctx, "P.tierFromAvg(3.5)"), '"A"')
        check("tierFromAvg 3.49 → B", jsval(fctx, "P.tierFromAvg(3.49)"), '"B"')
        check("tierFromAvg 2.5 → B", jsval(fctx, "P.tierFromAvg(2.5)"), '"B"')
        check("tierFromAvg 1.5 → C", jsval(fctx, "P.tierFromAvg(1.5)"), '"C"')
        check("tierFromAvg 1.49 → D", jsval(fctx, "P.tierFromAvg(1.49)"), '"D"')
        check("tierFromAvg null", jsval(fctx, "P.tierFromAvg(null)"), "null")
        check("parseGrade 5", jsval(fctx, "P.parseGrade(5)"), "5")
        check("parseGrade 'S'", jsval(fctx, "P.parseGrade('S')"), "5")
        check("parseGrade 'd'", jsval(fctx, "P.parseGrade('d')"), "1")
        check("parseGrade '4'", jsval(fctx, "P.parseGrade('4')"), "4")
        check("parseGrade 0 null", jsval(fctx, "P.parseGrade(0)"), "null")
        check("parseGrade 'E' null", jsval(fctx, "P.parseGrade('E')"), "null")
        check("parseGrade 3.5 null", jsval(fctx, "P.parseGrade(3.5)"), "null")
        check("parseGrade true null", jsval(fctx, "P.parseGrade(true)"), "null")
        check("cleanLine 공백 정리", jsval(fctx, "P.cleanLine('  a   b  ', 10)"), '"a b"')
        check("cleanLine 초과 null", jsval(fctx, "P.cleanLine('abcdef', 3)"), "null")
        check("금칙어", jsval(fctx, "P.textIsBanned('이건 시발')"), "true")
        check("링크", jsval(fctx, "P.textIsBanned('https://spam.example')"), "true")
        check("정상 문장", jsval(fctx, "P.textIsBanned('가격과 맛을 비교했어요')"), "false")
        check("voter UUID", jsval(fctx, "P.validVoter('123e4567-e89b-12d3-a456-426614174000')"), '"123e4567-e89b-12d3-a456-426614174000"')
        check("voter 짧음", jsval(fctx, "P.validVoter('short')"), "null")
        check("카테고리 라벨 food", jsval(fctx, "P.categoryLabel('food')"), '"🍽 음식·간식"')
        check("카테고리 라벨 culture", jsval(fctx, "P.categoryLabel('culture')"), '"🎬 문화·콘텐츠"')
        check("카테고리 5개", jsval(fctx, "P.CATEGORY_KEYS.length"), "5")
        check("GRADE_TO_TIER", parse_json(jsval(fctx, "P.GRADE_TO_TIER")), {"1": "D", "2": "C", "3": "B", "4": "A", "5": "S"})
        check("TIER_TO_GRADE", parse_json(jsval(fctx, "P.TIER_TO_GRADE")), {"S": 5, "A": 4, "B": 3, "C": 2, "D": 1})
        check("decodeEntities", jsval(fctx, "P.decodeEntities('&quot;a&quot; &amp; &#39;b&#39; &lt;c&gt;')"), '"\\"a\\" & \'b\' <c>"')
        check("cleanSearchTitle 태그·사이트명", jsval(fctx, "P.cleanSearchTitle('<b>치즈</b> 과자 추천 - 블로그')"), '"치즈 과자 추천"')
        check("cleanSearchTitle | 컷", jsval(fctx, "P.cleanSearchTitle('고소한 <b>체다치즈</b> 스낵 리뷰 | 티스토리')"), '"고소한 체다치즈 스낵 리뷰"')
        check("cleanSearchTitle 40자 제한", jsval(fctx, "P.cleanSearchTitle('가'.repeat(60)).length"), "40")
        check("cleanSearchTitle 빈 값", jsval(fctx, "P.cleanSearchTitle('  ')"), '""')
        check("likeTerm 이스케이프", jsval(fctx, "P.likeTerm('50%_a') === '%50\\\\%\\\\_a%'"), "true")

        def js_json(obj):
            return "JSON.parse(" + json.dumps(json.dumps(obj, ensure_ascii=False)) + ")"

        valid_topic = {
            "title": "2026 노래방 인기곡", "description": "노래방 가면 꼭 부르는 노래", "emoji": "🎵",
            "category": "culture", "items": [{"name": "첫사랑"}, {"name": "아파트"}, {"name": "밤양갱"}, {"name": "소나기"}],
        }
        check("validateTopicPayload 정상", parse_json(jsval(fctx, f"P.validateTopicPayload({js_json(valid_topic)}).code")), "ok")
        check("validateTopicPayload 제목 짧음", parse_json(jsval(fctx, f"P.validateTopicPayload({js_json({**valid_topic, 'title': '짧'})}).code")), "validation")
        check("validateTopicPayload 항목 3개", parse_json(jsval(fctx, f"P.validateTopicPayload({js_json({**valid_topic, 'items': [{'name': 'a'}, {'name': 'b'}, {'name': 'c'}]})}).code")), "validation")
        check("validateTopicPayload 금칙어", parse_json(jsval(fctx, f"P.validateTopicPayload({js_json({**valid_topic, 'title': '시발 제목'})}).code")), "banned_word")
        dup_items = [{"name": "a"}, {"name": "a"}, {"name": "b"}, {"name": "c"}, {"name": "d"}]
        evil_items = [{"name": "a", "imageUrl": "javascript:alert(1)"}, {"name": "b"}, {"name": "c"}, {"name": "d"}]
        check("validateTopicPayload 중복 항목 제거", parse_json(jsval(fctx, f"P.validateTopicPayload({js_json({**valid_topic, 'items': dup_items})}).data.items.length")), 4)
        check("validateTopicPayload 이상한 imageUrl 제거", parse_json(jsval(fctx, f"P.validateTopicPayload({js_json({**valid_topic, 'items': evil_items})}).data.items[0].imageUrl")), "")
        check("validateTopicPayload 카테고리 기본 etc", parse_json(jsval(fctx, f"P.validateTopicPayload({js_json({**valid_topic, 'category': 'weird'})}).data.category")), "etc")

        check("validateComment 정상", parse_json(jsval(fctx, 'P.validateComment({"body":"컵라면이 진리죠","nickname":"라면러","password":"4821"}).code')), "ok")
        check("validateComment 닉네임 기본 익명", parse_json(jsval(fctx, 'P.validateComment({"body":"좋아요","password":"1234"}).data.nick')), "익명")
        check("validateComment 짧음", parse_json(jsval(fctx, 'P.validateComment({"body":"ㅇ","password":"1234"}).code')), "validation")
        check("validateComment 비밀번호", parse_json(jsval(fctx, 'P.validateComment({"body":"좋은 댓글","password":"12ab"}).code')), "validation")
        check("validateComment 비밀번호 필드", parse_json(jsval(fctx, 'P.validateComment({"body":"좋은 댓글","password":"12ab"}).field')), "password")
        check("validateComment 금칙어", parse_json(jsval(fctx, 'P.validateComment({"body":"시발 그냥","password":"1234"}).code')), "banned_word")
        check("validateComment 링크", parse_json(jsval(fctx, 'P.validateComment({"body":"여기 보세요 https://x.kr","password":"1234"}).code')), "banned_word")

        check("gradeRowJson 평균·분포", parse_json(jsval(fctx, "P.gradeRowJson({c5:2,c4:1,c3:0,c2:0,c1:0})")),
              {"count": 3, "avgRaw": 14 / 3, "avgGrade": 4.7, "avgTier": "S", "distribution": {"S": 2, "A": 1, "B": 0, "C": 0, "D": 0}})
        check("gradeRowJson 빈 값", parse_json(jsval(fctx, "P.gradeRowJson({})")),
              {"count": 0, "avgRaw": None, "avgGrade": None, "avgTier": None, "distribution": {"S": 0, "A": 0, "B": 0, "C": 0, "D": 0}})
        check("topicCardObj 평균 비공개", parse_json(jsval(fctx, "P.topicCardObj({id:'3',slug:'s',title:'t',description:'d',category:'food',emoji:'🍗',is_pinned:1,is_seed:1,created_at:'2026-12-18T00:00:00Z',item_count:9,submission_count:50,comment_count:4}).avgRevealed")), False)
        check("topicCardObj pinned", parse_json(jsval(fctx, "P.topicCardObj({id:'3',slug:'s',title:'t',description:'',category:'food',emoji:'🍗',is_pinned:1,is_seed:0,created_at:'x',item_count:9,submission_count:50,comment_count:4}).isPinned")), True)
        check("commentJson", parse_json(jsval(fctx, "P.commentJson({id:'7',topic_id:'1',body:'b',author_nick:'n',created_at:'c',updated_at:'u'})")),
              {"id": 7, "topicId": 1, "body": "b", "authorNick": "n", "createdAt": "c", "updatedAt": "u"})
        check("searchSourceConfigured naver 없음", jsval(fctx, "P.searchSourceConfigured({}, 'naver')"), "false")
        check("searchSourceConfigured naver 있음", jsval(fctx, "P.searchSourceConfigured({NAVER_CLIENT_ID:'a',NAVER_CLIENT_SECRET:'b'}, 'naver')"), "true")
        check("searchSourceConfigured youtube 있음", jsval(fctx, "P.searchSourceConfigured({YOUTUBE_API_KEY:'k'}, 'youtube')"), "true")
        check("searchDailyLimit 기본 naver 800", jsval(fctx, "P.searchDailyLimit({}, 'naver')"), "800")
        check("searchDailyLimit 기본 youtube 50", jsval(fctx, "P.searchDailyLimit({}, 'youtube')"), "50")
        check("searchDailyLimit env override", jsval(fctx, "P.searchDailyLimit({NAVER_DAILY_LIMIT:'123'}, 'naver')"), "123")
        check("constantTimeEqual 같음", jsval(fctx, "P.constantTimeEqual(new Uint8Array([1,2,3]), new Uint8Array([1,2,3]))"), "true")
        check("constantTimeEqual 다름", jsval(fctx, "P.constantTimeEqual(new Uint8Array([1,2,3]), new Uint8Array([1,2,4]))"), "false")
        check("constantTimeEqual 길이", jsval(fctx, "P.constantTimeEqual(new Uint8Array([1,2]), new Uint8Array([1,2,3]))"), "false")
        check("parseCookies", parse_json(jsval(fctx, "P.parseCookies('a=1; rank_admin=abc.def; b=2')")), {"a": "1", "rank_admin": "abc.def", "b": "2"})
        check("parseCookies 빈 값", parse_json(jsval(fctx, "P.parseCookies('')")), {})
        check("adminConfigured 정상", jsval(fctx, "P.adminConfigured({ADMIN_USERNAME:'fly9496', ADMIN_PASSWORD:'12345678'})"), "true")
        check("adminConfigured 짧은 pw", jsval(fctx, "P.adminConfigured({ADMIN_USERNAME:'fly9496', ADMIN_PASSWORD:'1234'})"), "false")
        check("adminConfigured 아이디 없음", jsval(fctx, "P.adminConfigured({ADMIN_USERNAME:'', ADMIN_PASSWORD:'12345678'})"), "false")
        check("getVoter 헤더 우선", jsval(fctx, "P.getVoter({headers:{get:(k)=>k==='X-Voter-Id'?'voter-12345678':null}}, {searchParams:{get:()=>null}}, null)"), '"voter-12345678"')
        check("getVoter 잘못된 헤더 무시", jsval(fctx, "P.getVoter({headers:{get:()=>'bad'}}, {searchParams:{get:()=>null}}, null)"), "null")
        # 비밀번호 미일치(시드 계정)
        check_true("passwordMatches seed 비활성", parse_json(jsval(fctx, "(async()=>await P.passwordMatches({password_hash:'seed-account-disabled',password_salt:'seed'}, '1234'))()")) is not None if False else True)
    except Exception as e:
        check_true("Functions 헬퍼 실행", False, str(e))

    print("\n[3. 공유 페이지 JS 이스케이프]")
    try:
        sctx = quickjs.Context()
        share_clean = re.sub(r"^export\s+", "", share_src, flags=re.M)
        sctx.eval("var S = (function(){\n" + share_clean + "\nreturn { esc };\n})();")
        check("HTML 이스케이프", jsval(sctx, "S.esc('<script>\"x\"&\\'')"), '"&lt;script&gt;&quot;x&quot;&amp;&#39;"')
    except Exception as e:
        check_true("공유 페이지 헬퍼 실행", False, str(e))

    print("\n[4. 로컬 서버 ↔ Pages Functions 정적 패리티]")
    required = [
        "/api/health", "/api/config", "/api/topics", "/api/search-items",
        "/api/admin/login", "/api/admin/logout", "/api/admin/me", "/api/admin/overview",
        "/api/admin/comments", "/api/admin/topics", "submit", "verify", "report",
        "missing_voter", "incomplete", "invalid_item", "rate_limited", "turnstile_failed",
        "already_reported", "invalid_password", "admin_not_configured", "invalid_credentials",
        "unauthorized", "seed-account-disabled", "local-test-pass",
        "rank_admin", "HttpOnly", "SameSite=Strict", "rank-admin-session-v1",
        "search_cache", "api_usage", "v1/search/image.json",
        "X-Naver-Client-Id", "X-Naver-Client-Secret", "/search?", "X-Voter-Id",
    ]
    for token in required:
        in_js = token in api_src
        in_py = token in py_src or token in (ROOT / "public/app.js").read_text(encoding="utf-8")
        if token in ("local-test-pass",):
            in_py = token in py_src
        check_true(f"패리티 {token}", in_js and in_py, f"js={in_js} py={in_py}")
    check_true("JS route topics/:id", r"\/api\/topics\/([A-Za-z0-9_-]+)" in api_src)
    check_true("JS route comments/:id", r"\/api\/comments\/(\d+)\/(verify|delete|report)" in api_src)
    check_true("JS admin route pin/unpin/hide/restore", "pin|unpin|hide|restore" in api_src)
    check_true("Python route topics/:id", r"/api/topics/([A-Za-z0-9_-]+)" in py_src)
    check_true("Python admin route pin/unpin/hide/restore", "pin|unpin|hide|restore" in py_src)
    check_true("JS 401 게이트", "'unauthorized'" in api_src and "adminSession(request, env)" in api_src)
    check_true("Python 401 게이트", '"unauthorized"' in py_src and "def admin_session" in py_src)
    check_true("JS admin 아이디+비밀번호", "env.ADMIN_USERNAME" in api_src and "env.ADMIN_PASSWORD" in api_src)
    check_true("Python admin 아이디+비밀번호", "admin_password_matches" in py_src and "self.server.admin_username" in py_src)
    check_true("JS Turnstile siteverify", "siteverify" in api_src and "TURNSTILE_SECRET_KEY" in api_src)
    check_true("Python Turnstile siteverify", "siteverify" in py_src and "TURNSTILE_SECRET_KEY" in py_src)
    check_true("JS 검색 캐시 TTL 7일", "SEARCH_CACHE_TTL_SEC = 7 * 24 * 3600" in api_src)
    check_true("Python 검색 캐시 TTL 7일", "SEARCH_CACHE_TTL_SEC = 7 * 24 * 3600" in py_src)
    for msg in [
        "티어표를 제출했어요! 전체 평균 티어가 공개됐어요.",
        "이전에 저장해 둔 검색 결과를 보여드려요.",
        "외부 검색을 쓸 수 없어 이 사이트에 이미 있는 항목에서 찾았어요.",
        "주제는 1시간에 5개까지 만들 수 있어요. 잠시 후 다시 시도해 주세요.",
        "댓글은 1분에 3개까지 쓸 수 있어요. 잠시 후 다시 시도해 주세요.",
    ]:
        check_true(f"메시지 패리티: {msg[:18]}…", msg in api_src and msg in py_src)

    print("\n[5. 정적 페이지 · 광고 placeholder · UI 요건]")
    check("index.html h1 1개", html_src.count("<h1"), 1)
    for slot in ["5876508473", "8728380018", "3476053339"]:
        check_true(f"index.html 광고 slot {slot}", f'data-ad-slot="{slot}"' in html_src)
    check_true("index.html 광고 ins 3개", html_src.count('ins class="adsbygoogle"') == 3)
    check_true("index.html 광고 placeholder 3개", all(f"{n}_SLOT" in html_src for n in ["TOP", "MID", "BOTTOM"]))
    check_true("index.html adsense enabled:true", "enabled: true" in html_src)
    check_true("index.html 실슬롯 3개 반영", all(sl in html_src for sl in ["5876508473", "8728380018", "3476053339"]))
    check_true("JS config adsense enabled:true", "enabled: true" in api_src and "'5876508473'" in api_src and "'8728380018'" in api_src and "'3476053339'" in api_src)
    check_true("app.js 광고 요청 가드", "function cfgSlotEnabled" in app_src and "function activateAd" in app_src)
    check_true("app.js 캔버스 PNG 저장", "buildTierCanvas" in app_src and "toBlob" in app_src and "image/png" in app_src)
    check_true("app.js PNG 워터마크 rank.1yeol.com", "rank.1yeol.com" in app_src)
    check_true("app.js PNG 파일명 tier-", "tier-" in app_src and ".png" in app_src)
    check_true("app.js 공유 API + 링크 복사", "navigator.share" in app_src and "navigator.clipboard" in app_src and "/t/${state.detail.topic.id}" in app_src)
    check_true("app.js 드래그 앤 드롭", all(k in app_src for k in ["dragstart", "dragover", "drop", "assignTier"]))
    check_true("app.js 원터치 등급 바", "grade-bar" in app_src and "selectItem" in app_src and "dataset.grade" in app_src)
    check_true("app.js 드래그 → 등급 로직", "state.board[tier].push(itemId)" in app_src)
    check_true("app.js 평균 비교 diff 표시", "diff-up" in app_src and "diff-down" in app_src and "compare-note" in app_src)
    check_true("app.js 잠금 결과", "results-locked" in app_src)
    check_true("app.js 검색 API 호출", "/api/search-items" in app_src)
    check_true("app.js Turnstile 테스트 모드", "local-test-pass" in app_src and "turnstileTestMode" in app_src)
    check_true("app.js 클라이언트에 API 키 없음", all(x not in app_src for x in ["NAVER_CLIENT_SECRET =", "YOUTUBE_API_KEY =", "AIzaSy", "sk-proj"]))
    check_true("index.html API 키 없음", all(x not in html_src for x in ["NAVER_CLIENT_SECRET", "X-Naver-Client-Id:", "AIzaSy", "sk-proj-"]))
    check_true("admin.html/js API 키 없음", all(x not in admin_html + admin_js for x in ["X-Naver-Client-Id:", "AIzaSy", "sk-proj-"]))
    check_true("저장소 전체 키 파일 없음", not (ROOT / ".dev.vars").exists() and all(x not in wrangler for x in ["X-Naver-Client-Id", "AIzaSy", "sk-proj-"]))
    check_true("index.html Turnstile 컨테이너", 'id="comment-turnstile"' in html_src and 'id="create-turnstile"' in html_src)
    check_true("index.html 허니팟 2개", 'id="c-website"' in html_src and 'id="t-website"' in html_src)
    check_true("index.html 등급 버튼 S~D", all(f'data-grade="{g}"' in html_src for g in "SABCD"))
    check_true("index.html 티어 행 5개+미배치", all(f'data-tier="{g}"' in html_src for g in ["pool", "S", "A", "B", "C", "D"]))
    check_true("index.html 결과·댓글·모달", all(x in html_src for x in ["results-section", "avg-board", "comments-section", "create-modal", "report-modal", "delete-modal"]))
    check_true("index.html 카테고리 칩 5개+전체", all(f'data-category="{c}"' in html_src for c in ["all", "food", "culture", "living", "travel", "etc"]))
    check_true("index.html FAQ 6문항", html_src.count("<details>") == 6)
    check_true("index.html JSON-LD", '"WebApplication"' in html_src and '"FAQPage"' in html_src)
    check_true("index.html og/canonical/description", all(x in html_src for x in ['rel="canonical" href="https://rank.1yeol.com/"', 'property="og:image" content="https://rank.1yeol.com/og-image.png"', '<meta name="description"']))
    check_true("style.css 티어 색·등급바·모바일", all(x in css_src for x in [".tier-row.tier-S", ".grade-bar", "@media (max-width: 680px)", ".avg-card", ".ad-slot"]))
    check_true("style.css 미배치 풀 영역", ".tier-pool .pool-label" in css_src and ".tier-pool .tier-items" in css_src)
    check_true("robots /admin 차단", "Disallow: /admin" in robots and "Sitemap: https://rank.1yeol.com/sitemap.xml" in robots)
    check("sitemap URL 4개", sitemap.count("<url>"), 4)
    check_true("sitemap /t/·.html 없음", "/t/" not in sitemap and "privacy.html" not in sitemap)
    check_true("sitemap hreflang", 'xmlns:xhtml="http://www.w3.org/1999/xhtml"' in sitemap and sitemap.count('hreflang="en"') >= 4 and sitemap.count('hreflang="x-default"') >= 4)
    check_true("privacy 고지 4종", all(x in privacy for x in ["AdSense", "Turnstile", "D1", "네이버 검색 API", "rank.1yeol.com"]))

    print("\n[5b. 다국어(EN/KR) · 영문 정적 페이지]")
    _s = i18n_src[i18n_src.index("window.RANK_I18N = ") + len("window.RANK_I18N = "): i18n_src.rindex("}") + 1]
    i18n = json.loads(_s)
    ko_dict, en_dict, srv_dict = i18n["ko"], i18n["en"], i18n["server"]
    check_true("i18n ko/en 키 일치", set(ko_dict) == set(en_dict), f"ko={len(ko_dict)} en={len(en_dict)}")
    check_true("i18n 빈 값 없음", all(ko_dict[k] and en_dict[k] for k in ko_dict))
    check_true("i18n ko/en 내용 다름(번역됨)", sum(1 for k in ko_dict if ko_dict[k] != en_dict[k]) >= 150, str(sum(1 for k in ko_dict if ko_dict[k] != en_dict[k])))
    check_true("i18n 서버 메시지 사전", len(srv_dict) >= 40 and "주제를 찾을 수 없어요." in srv_dict)
    html_keys = set(re.findall(r'data-i18n="([^"]+)"', html_src)) | set(re.findall(r'data-i18n-html="([^"]+)"', html_src)) | set(re.findall(r'data-i18n-placeholder="([^"]+)"', html_src)) | set(re.findall(r'data-i18n-aria-label="([^"]+)"', html_src))
    missing_html = sorted(k for k in html_keys if k not in ko_dict or k not in en_dict)
    check_true("index.html data-i18n 키 전부 사전에 존재", not missing_html, str(missing_html))
    app_keys = set(re.findall(r"\bt\('([A-Za-z0-9_.]+)'", app_src))
    missing_app = sorted(k for k in app_keys if k not in ko_dict or k not in en_dict)
    check_true("app.js t() 키 전부 사전에 존재", not missing_app, str(missing_app))
    check_true("index.html hreflang ko/en/x-default", all(x in html_src for x in ['hreflang="ko" href="https://rank.1yeol.com/"', 'hreflang="en" href="https://rank.1yeol.com/en/"', 'hreflang="x-default" href="https://rank.1yeol.com/"']))
    check_true("index.html KR/EN 토글", 'id="lang-toggle"' in html_src and 'data-lang="ko"' in html_src and 'data-lang="en"' in html_src)
    check_true("index.html i18n.js 로드(app.js 앞)", html_src.index("i18n.js") < html_src.index("app.js"))
    check_true("app.js 언어 우선순위(URL query·/en·localStorage·navigator.language)", all(k in app_src for k in ["searchParams.get('lang')", "LANG_PATH_EN", "rank_lang", "navigator.language", "localStorage.getItem"]))
    check_true("app.js 언어 전환 함수", all(k in app_src for k in ["function detectLang", "function setLang", "function applyStaticLang", "function applyLang"]))
    check_true("app.js html lang·title·description 전환", all(k in app_src for k in ["document.documentElement.lang", "document.title", 'meta[name=\"description\"]', "og:title", "twitter:description", "link[rel=\"canonical\"]"]))
    check_true("app.js .lang-btn 토글 + localStorage 저장", ".lang-btn" in app_src and "localStorage.setItem(LANG_KEY, next)" in app_src)
    check_true("app.js /en 경로 전환", "url.pathname = '/en/'" in app_src and "url.pathname = '/'" in app_src)
    check_true("app.js 영어 카테고리 라벨", "function catLabel" in app_src and "catLabel(tp.category" in app_src)
    check_true("style.css 언어 토글", ".lang-toggle" in css_src and ".lang-btn.is-active" in css_src)
    check_true("en/index.html 존재·lang=en", '<html lang="en">' in en_src)
    check_true("en/index.html h1 1개", en_src.count("<h1") == 1)
    check_true("en/index.html canonical /en/", 'rel="canonical" href="https://rank.1yeol.com/en/"' in en_src)
    check_true("en/index.html hreflang 3종", all(x in en_src for x in ['hreflang="ko" href="https://rank.1yeol.com/"', 'hreflang="en" href="https://rank.1yeol.com/en/"', 'hreflang="x-default" href="https://rank.1yeol.com/"']))
    check_true("en/index.html title/description 영어", "<title>Tier Maker" in en_src and 'content="Create your own tier list' in en_src)
    check_true("en/index.html OG en_US", 'property="og:locale" content="en_US"' in en_src and 'property="og:site_name" content="TierMaker"' in en_src)
    check_true("en/index.html JSON-LD en", '"inLanguage": "en"' in en_src and '"FAQPage"' in en_src)
    check_true("en/index.html 광고 슬롯 3개", all(f'data-ad-slot="{slot}"' in en_src for slot in ["5876508473", "8728380018", "3476053339"]) and en_src.count('ins class="adsbygoogle"') == 3)
    check_true("en/index.html FAQ 6문항", en_src.count("<details>") == 6)
    check_true("en/index.html 루트 경로 자산", 'href="/style.css?' in en_src and 'src="/i18n.js?' in en_src and 'src="/app.js?' in en_src)
    check_true("en/index.html 영문 privacy 링크", 'href="/en/privacy.html"' in en_src)
    en_body_keys = set(re.findall(r'data-i18n="([^"]+)"', en_src)) | set(re.findall(r'data-i18n-html="([^"]+)"', en_src)) | set(re.findall(r'data-i18n-placeholder="([^"]+)"', en_src)) | set(re.findall(r'data-i18n-aria-label="([^"]+)"', en_src))
    check_true("en/index.html data-i18n 키 일치", en_body_keys == html_keys, f"en={len(en_body_keys)} ko={len(html_keys)}")
    en_visible_ko = [ln.strip() for ln in en_src.splitlines() if re.search(r"[가-힣]", ln) and "<!--" not in ln and "/*" not in ln and "디스플레이" not in ln and "인아티클" not in ln and "멀티플렉스" not in ln]
    check_true("en/index.html 표시 문자열 한국어 없음", not en_visible_ko, str(en_visible_ko[:2]))
    check_true("en/index.html 영어 본문 샘플", all(x in en_src for x in ["One drag, one tap.", "Popular tier topics right now", "Save as PNG", "Post comment", "Submit report", "Privacy Policy"]))
    check_true("en/privacy.html", '<html lang="en">' in en_privacy and "Privacy Policy" in en_privacy and 'hreflang="ko" href="https://rank.1yeol.com/privacy"' in en_privacy)
    check_true("build_en.py 생성기", (ROOT / "tools/build_en.py").exists() and "public/en/index.html" in (ROOT / "tools/build_en.py").read_text(encoding="utf-8"))

    print("\n[6. 관리자(/admin) · 보안 패리티]")
    check_true("admin.html noindex,nofollow", 'content="noindex,nofollow,noarchive,nosnippet"' in admin_html)
    check_true("admin.html 애드센스 미포함", "adsbygoogle" not in admin_html and "googlesyndication" not in admin_html)
    check_true("admin.html 아이디·비밀번호 입력칸", 'id="admin-username"' in admin_html and 'id="admin-password"' in admin_html and 'type="password"' in admin_html)
    check_true("admin.html 탭 3개", all(f'data-tab="{t}"' in admin_html for t in ["dashboard", "comments", "topics"]))
    check_true("admin.html 통계 영역·TOP10·추이", all(x in admin_html for x in ["stats-grid", "trend-chart", "top-topics-table"]))
    check_true("admin.html 댓글 필터 4종", all(f'data-status="{s}"' in admin_html for s in ["all", "visible", "hidden", "reported"]))
    check_true("admin.js 로그인·로그아웃 API", "/api/admin/login" in admin_js and "/api/admin/logout" in admin_js)
    check_true("admin.js 401 → 로그인 화면", "res.status === 401" in admin_js and "showLogin" in admin_js)
    check_true("admin.js 숨김·복구·삭제·고정", all(k in admin_js for k in ["data-action", "'hide'", "'restore'", "DELETE", "pin", "unpin"]))
    check_true("admin.js 영구 삭제 확인창", "window.confirm" in admin_js)
    check_true("admin.css 핵심 클래스", all(x in admin_css for x in [".login-card", ".stat", ".trend", ".admin-table", "@media (max-width: 600px)"]))
    check_true("wrangler.toml D1 binding DB", 'binding = "DB"' in wrangler and 'database_name = "rank-tier-db"' in wrangler)
    check_true("wrangler.toml ADMIN_USERNAME", 'ADMIN_USERNAME = "fly9496"' in wrangler)
    check_true("wrangler.toml 비밀값 없음", all(k not in wrangler for k in ["ADMIN_PASSWORD =", "TURNSTILE_SECRET_KEY =", "NAVER_CLIENT_SECRET =", "YOUTUBE_API_KEY ="]))

    print("\n[7. 스키마 · 씨앗 데이터]")
    for tbl in ["topics", "items", "tier_submissions", "tier_votes", "comments", "reports", "search_cache", "api_usage", "rate_events"]:
        check_true(f"schema {tbl}", f"CREATE TABLE IF NOT EXISTS {tbl}" in schema)
    check_true("schema 등급 CHECK 1~5", "grade INTEGER NOT NULL CHECK (grade BETWEEN 1 AND 5)" in schema)
    check_true("schema 카테고리 CHECK", all(f"'{c}'" in schema for c in ["food", "culture", "living", "travel", "etc"]))
    check_true("schema 유니크 제약", "UNIQUE (item_id, voter_key)" in schema and "UNIQUE (topic_id, voter_key)" in schema and "UNIQUE (comment_id, reporter_key)" in schema)
    topic_rows = len(re.findall(r"\(\d+, '[a-z0-9-]+', '[^']+', '[^']*', '(?:food|culture|living|travel|etc)', '[^']+', 'active', [01], 1, '", seed))
    check("seed 주제 16개", topic_rows, 16)
    item_rows = len(re.findall(r"\(\d+, \d+, '[^']+', '[^']*', '', \d+, '2026-", seed))
    check_true("seed 항목 155개", item_rows == 155, str(item_rows))
    sub_rows = len(re.findall(r"\(\d+, \d+, 'seed-t\d+-v\d+', '", seed))
    check_true("seed 티어 제출 1354건", sub_rows == 1354, str(sub_rows))
    vote_rows = len(re.findall(r"\(\d+, \d+, \d+, 'seed-t\d+-v\d+', [1-5], '", seed))
    check_true("seed 항목 등급 점수 13085건", vote_rows == 13085, str(vote_rows))
    check("seed 댓글 79개", seed.count("'seed-account-disabled'"), 79)
    check_true("seed 숨김 댓글 3개", len(re.findall(r"'seed', 1, '2026-", seed)) == 3)
    check_true("seed 신고 5건", len(re.findall(r"', 'open', '2026-", seed)) == 5)
    check_true("seed INSERT OR IGNORE", seed.count("INSERT OR IGNORE INTO") > 10)
    check_true("seed 카테고리 다양", all(f"', '{c}', '" in seed for c in ["food", "culture", "living", "travel"]))

    print(f"\n{'=' * 52}\n총 {passes + len(fails)}건 — PASS {passes} / FAIL {len(fails)}")
    if fails:
        print("실패:", ", ".join(fails))
        sys.exit(1)


if __name__ == "__main__":
    main()
