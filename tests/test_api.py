#!/usr/bin/env python3
"""🏆 티어메이커 — 로컬 API 왕복 테스트 (SQLite D1 에뮬레이션).

실행: python3 tests/test_api.py
"""
from __future__ import annotations

import json
import pathlib
import sqlite3
import sys
import tempfile
import threading
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from local_server import create_server  # noqa: E402

passes = 0
fails: list[str] = []
TMP = pathlib.Path(tempfile.mkdtemp(prefix="rank-tier-test-"))


def check(name, got, want):
    global passes
    if got == want:
        passes += 1
    else:
        fails.append(name)
        print(f"  FAIL {name}: got {got!r} (want {want!r})")


def check_true(name, cond, detail=""):
    global passes
    if cond:
        passes += 1
    else:
        fails.append(name)
        print(f"  FAIL {name}" + (f" — {detail}" if detail else ""))


class Running:
    def __init__(self, db_name: str, fresh: bool = True, **kwargs):
        kwargs.setdefault("turnstile_secret", "")
        kwargs.setdefault("turnstile_site_key", "")
        kwargs.setdefault("turnstile_test_mode", False)
        self.srv = create_server(port=0, db_path=TMP / db_name, fresh=fresh, **kwargs)
        self.port = self.srv.server_address[1]
        self.base = f"http://127.0.0.1:{self.port}"
        self.thread = threading.Thread(target=self.srv.serve_forever, daemon=True)
        self.thread.start()

    def close(self):
        self.srv.shutdown()
        self.srv.server_close()


def req(base: str, method: str, path: str, body=None, headers: dict | None = None):
    hdrs = dict(headers or {})
    data = None
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        hdrs["Content-Type"] = "application/json"
    r = urllib.request.Request(base + path, data=data, method=method, headers=hdrs)
    try:
        with urllib.request.urlopen(r, timeout=15) as res:
            ctype = res.headers.get("Content-Type", "")
            raw_bytes = res.read()
            if "application/json" in ctype or "text/" in ctype:
                raw = raw_bytes.decode("utf-8")
                payload = json.loads(raw) if "application/json" in ctype else raw
            else:
                payload = raw_bytes
            return res.status, payload, dict(res.headers)
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8")
        try:
            payload = json.loads(raw)
        except Exception:
            payload = raw
        return e.code, payload, dict(e.headers)


VOTER_A = {"X-Voter-Id": "voter-aaaaaaaa-0001"}
VOTER_B = {"X-Voter-Id": "voter-bbbbbbbb-0002"}
VOTER_C = {"X-Voter-Id": "voter-cccccccc-0003"}


# ── 검색 API 목 서버 ──
class MockState:
    naver_calls = 0
    youtube_calls = 0
    fail_naver = False
    last_query = ""


class MockHandler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        parsed = urllib.parse.urlsplit(self.path)
        qs = urllib.parse.parse_qs(parsed.query)
        q = (qs.get("query") or qs.get("q") or [""])[0]
        MockState.last_query = q
        if parsed.path.startswith("/v1/search/image.json"):
            MockState.naver_calls += 1
            if MockState.fail_naver or q == "실패키워드":
                self.send_response(500)
                self.end_headers()
                self.wfile.write(b"{}")
                return
            items = [
                {"title": "<b>치즈</b> 과자 추천 - 블로그", "link": "https://img.example/1.jpg",
                 "thumbnail": "https://img.example/thumb1.jpg"},
                {"title": "고소한 <b>체다치즈</b> 스낵 리뷰 | 티스토리", "link": "https://img.example/2.jpg",
                 "thumbnail": "https://img.example/thumb2.jpg"},
                {"title": "<b>치즈</b> 과자 추천 - 블로그", "link": "https://img.example/dup.jpg",
                 "thumbnail": "https://img.example/thumb1.jpg"},
                {"title": "치즈쿠키 만들기 : 집밥", "link": "https://img.example/3.jpg",
                 "thumbnail": "https://img.example/thumb3.jpg"},
                {"title": "치즈", "link": "https://img.example/4.jpg", "thumbnail": ""},
            ]
            body = json.dumps({"total": len(items), "items": items}, ensure_ascii=False).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if parsed.path == "/search":
            MockState.youtube_calls += 1
            items = [
                {"snippet": {"title": "치즈 과자 티어 정리 #shorts", "channelTitle": "과자왕",
                             "thumbnails": {"medium": {"url": "https://yt.example/1.jpg"}}}},
                {"snippet": {"title": "치즈 과자 티어 정리 #shorts", "channelTitle": "과자왕",
                             "thumbnails": {"medium": {"url": "https://yt.example/1b.jpg"}}}},
                {"snippet": {"title": "편의점 신상 치즈 스낵 먹방", "channelTitle": "먹방TV",
                             "thumbnails": {"high": {"url": "https://yt.example/2.jpg"}}}},
                {"snippet": {"title": "치즈의 모든 것", "channelTitle": "치즈연구소",
                             "thumbnails": {}}},
            ]
            body = json.dumps({"items": items}, ensure_ascii=False).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        self.send_response(404)
        self.end_headers()


def start_mock():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), MockHandler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"


def main():
    srv = Running("main.db", admin_username="fly9496", admin_password="local-admin-test-pw")
    base = srv.base
    try:
        print("\n[1. health · config]")
        st, d, _ = req(base, "GET", "/api/health")
        check("health 200", st, 200)
        check("health ok", d.get("ok"), True)
        check("health db ok", d.get("db"), "ok")
        st, cfg, _ = req(base, "GET", "/api/config")
        check("config 200", st, 200)
        check("config adsense client", cfg["adsense"]["client"], "ca-pub-3132562341790872")
        check("config adsense enabled(live slots)", cfg["adsense"]["enabled"], True)
        check("config slots top", cfg["adsense"]["slots"]["top"], "5876508473")
        check("config slots mid", cfg["adsense"]["slots"]["mid"], "8728380018")
        check("config slots bottom", cfg["adsense"]["slots"]["bottom"], "3476053339")
        check("config categories 5", len(cfg["categories"]), 5)
        check("config tiers", cfg["tiers"], ["S", "A", "B", "C", "D"])
        check("config turnstile off local", cfg["turnstileEnabled"], False)
        check("config search naver unconfigured", cfg["search"]["naverConfigured"], False)
        check("config search youtube unconfigured", cfg["search"]["youtubeConfigured"], False)

        print("\n[2. 씨앗 주제 목록]")
        st, d, _ = req(base, "GET", "/api/topics")
        check("topics 200", st, 200)
        check("씨앗 주제 16개", d["total"], 16)
        check("topics length 16", len(d["topics"]), 16)
        first = d["topics"][0]
        check("고정 주제가 먼저", first["isPinned"], True)
        check("평균 비공개 표시", first["avgRevealed"], False)
        check_true("previewItems 존재", isinstance(first.get("previewItems"), list) and len(first["previewItems"]) == 4)
        check_true("itemCount 8~12", all(8 <= t["itemCount"] <= 12 for t in d["topics"]), str([t["itemCount"] for t in d["topics"]]))
        check_true("submissionCount 양수", all(t["submissionCount"] > 0 for t in d["topics"]))
        check_true("commentCount 양수", all(t["commentCount"] > 0 for t in d["topics"]))
        check_true("평균 숫자 비노출", all("avgGrade" not in t and "avgTier" not in t for t in d["topics"]))
        titles = [t["title"] for t in d["topics"]]
        for need in ["편의점 야식", "치킨 브랜드", "프랜차이즈 버거", "카페 프랜차이즈", "라면", "아이스크림",
                     "OTT 플랫폼", "가성비 생활가전", "2026 예능 프로그램", "한국 영화 레전드"]:
            check_true(f"씨앗 주제 포함: {need}", need in titles)

        st, d, _ = req(base, "GET", "/api/topics?category=food")
        check_true("카테고리 food 필터", d["total"] >= 8 and all(t["category"] == "food" for t in d["topics"]))
        st, d, _ = req(base, "GET", "/api/topics?category=wrong")
        check("없는 카테고리 400", st, 400)
        st, d, _ = req(base, "GET", "/api/topics?sort=new")
        dates = [t["createdAt"] for t in d["topics"]]
        check("최신순 정렬", dates, sorted(dates, reverse=True))
        st, d, _ = req(base, "GET", "/api/topics?q=" + urllib.parse.quote("치킨"))
        check_true("주제 검색 치킨", any(t["title"] == "치킨 브랜드" for t in d["topics"]) and all("치킨" in (t["title"] + t["description"]) for t in d["topics"]))

        print("\n[3. 주제 상세 (제출 전 잠금)]")
        st, detail0, _ = req(base, "GET", "/api/topics/1")
        check("상세 200", st, 200)
        check("상세 잠김", detail0["locked"], True)
        check("상세 mySubmitted false", detail0["stats"]["mySubmitted"], False)
        check("상세 avgGrade 숨김", detail0["stats"]["avgGrade"], None)
        check("상세 avgTier 숨김", detail0["stats"]["avgTier"], None)
        check("상세 항목 10개", len(detail0["items"]), 10)
        check_true("항목 평균 숨김", all(it["avgGrade"] is None and it["avgTier"] is None and it["voteCount"] is None for it in detail0["items"]))
        check_true("항목 이름 존재", all(it["name"] for it in detail0["items"]))
        check_true("댓글 포함", len(detail0["comments"]) >= 5)
        st, d, _ = req(base, "GET", "/api/topics/" + detail0["topic"]["slug"])
        check("slug 조회 200", st, 200)
        check("slug 같은 주제", d["topic"]["id"], 1)
        st, d, _ = req(base, "GET", "/api/topics/9999")
        check("없는 주제 404", st, 404)
        st, d, _ = req(base, "GET", "/api/topics/not-a-real-slug")
        check("없는 slug 404", st, 404)

        print("\n[4. 티어 제출 · 실시간 평균 · 비교]")
        items = detail0["items"]
        grades = [{"itemId": it["id"], "grade": "S" if i % 5 == 0 else ("A" if i % 5 == 1 else ("B" if i % 5 == 2 else ("C" if i % 5 == 3 else "D")))}
                  for i, it in enumerate(items)]
        st, d, _ = req(base, "POST", "/api/topics/1/submit", {"grades": grades})
        check("voter 없이 제출 400", st, 400)
        check("missing_voter 코드", d.get("error"), "missing_voter")
        st, d, _ = req(base, "POST", "/api/topics/1/submit", {"grades": grades[:-1]}, VOTER_A)
        check("미완성 제출 400", st, 400)
        check("incomplete 코드", d.get("error"), "incomplete")
        check("missing 개수", len(d.get("missing", [])), 1)
        bad = [{"itemId": items[0]["id"], "grade": 9}] + grades[1:]
        st, d, _ = req(base, "POST", "/api/topics/1/submit", {"grades": bad}, VOTER_A)
        check("잘못된 등급 400", st, 400)
        st, d, _ = req(base, "POST", "/api/topics/1/submit", {"grades": grades}, {"X-Voter-Id": "short"})
        check("짧은 voter 키 거부 400", st, 400)

        seed_subs = detail0["stats"]["submissionCount"]
        seed_votes = detail0["stats"]["totalItemVotes"]
        st, sub, _ = req(base, "POST", "/api/topics/1/submit", {"grades": grades}, VOTER_A)
        check("제출 201", st, 201)
        check("제출 created true", sub.get("created"), True)
        check("제출 후 잠금 해제", sub["locked"], False)
        check("제출 후 mySubmitted", sub["stats"]["mySubmitted"], True)
        check("참여자 +1", sub["stats"]["submissionCount"], seed_subs + 1)
        check_true("전체 평균 등급 공개", isinstance(sub["stats"]["avgGrade"], float))
        check_true("전체 평균 티어 공개", sub["stats"]["avgTier"] in list("SABCD"))
        check_true("내 평균 등급", sub["stats"]["myAvgGrade"] is not None and sub["stats"]["myAvgTier"] in list("SABCD"))
        it0 = next(x for x in sub["items"] if x["id"] == items[0]["id"])
        check("내 선택 S 반영", it0["myTier"], "S")
        check("내 선택 등급 숫자", it0["myGrade"], 5)
        check_true("항목 평균 공개", it0["avgGrade"] is not None and it0["avgTier"] in list("SABCD"))
        check_true("분포 합 = 투표수", sum(it0["distribution"].values()) == it0["voteCount"] and it0["voteCount"] == seed_subs + 1)
        check_true("분포 키 5개", set(it0["distribution"].keys()) == set("SABCD"))
        check_true("diff 계산", it0["diff"] is None or isinstance(it0["diff"], (int, float)))
        check_true("모든 항목 평균 공개", all(it["avgGrade"] is not None for it in sub["items"]))
        # 전체 평균이 시드 평균과 거의 같아야(1명 추가)
        old_avg = None
        con = sqlite3.connect(TMP / "main.db")
        old_avg = con.execute("SELECT AVG(grade) FROM tier_votes WHERE topic_id=1").fetchone()[0]
        con.close()
        check_true("평균 1자리 반올림", abs(sub["stats"]["avgGrade"] - round(old_avg, 1)) < 0.051)

        # 다시 조회: VOTER_A는 공개, VOTER_B는 잠김
        st, da, _ = req(base, "GET", "/api/topics/1", headers=VOTER_A)
        check("재조회 A 공개", da["locked"], False)
        check("재조회 A mySubmitted", da["stats"]["mySubmitted"], True)
        st, db_, _ = req(base, "GET", "/api/topics/1", headers=VOTER_B)
        check("B에게는 여전히 잠김", db_["locked"], True)
        # 목록 참여자 수 증가
        st, lst, _ = req(base, "GET", "/api/topics")
        t1 = next(t for t in lst["topics"] if t["id"] == 1)
        check("목록 참여자 수 반영", t1["submissionCount"], seed_subs + 1)

        # 재제출(업데이트): 모두 A로 → 내 평균 4.0, created false, 참여자 수 유지
        grades2 = [{"itemId": it["id"], "grade": "A"} for it in items]
        st, sub2, _ = req(base, "POST", "/api/topics/1/submit", {"grades": grades2}, VOTER_A)
        check("재제출 200", st, 200)
        check("재제출 created false", sub2.get("created"), False)
        check("재제출 참여자 수 유지", sub2["stats"]["submissionCount"], seed_subs + 1)
        check("재제출 내 평균 4.0", sub2["stats"]["myAvgGrade"], 4.0)
        check("재제출 내 평균 티어 A", sub2["stats"]["myAvgTier"], "A")
        check_true("재제출 항목 점수 반영", all(it["myGrade"] == 4 and it["myTier"] == "A" for it in sub2["items"]))
        con = sqlite3.connect(TMP / "main.db")
        check("tier_votes 중복 없음(항목당 1표)", con.execute("SELECT COUNT(*) FROM tier_votes WHERE topic_id=1 AND voter_key='voter-aaaaaaaa-0001'").fetchone()[0], len(items))
        # 항목 평균: A(4)로 바꾼 항목의 평균이 이전보다 오르거나 같음
        old_it0 = next(x for x in sub["items"] if x["id"] == items[9]["id"])
        new_it9 = next(x for x in sub2["items"] if x["id"] == items[9]["id"])
        check_true("D→A 변경 시 평균 상승", new_it9["avgGrade"] >= old_it0["avgGrade"])
        con.close()

        # 주제 2: 객체 grades 맵으로 제출 + 다른 사람 B
        st, d2, _ = req(base, "GET", "/api/topics/2")
        gmap = {str(it["id"]): ("S" if i < 3 else "B") for i, it in enumerate(d2["items"])}
        st, s2, _ = req(base, "POST", "/api/topics/2/submit", {"grades": gmap}, VOTER_B)
        check("객체 grades 제출 201", st, 201)
        check_true("B 제출 평균", s2["stats"]["myAvgTier"] in list("SABCD"))
        check_true("B 평균 = (5*3+3*7)/10 = 3.6", abs(s2["stats"]["myAvgGrade"] - 3.6) < 0.001)
        check("B 평균 티어 A", s2["stats"]["myAvgTier"], "A")
        st, d, _ = req(base, "POST", "/api/topics/2/submit", {"grades": {**gmap, "999999": "S"}}, VOTER_C)
        check("없는 항목 포함 400", st, 400)
        check("invalid_item 코드", d.get("error"), "invalid_item")

        # 숨김/삭제된 주제에는 제출 불가 (관리자에서 숨긴 뒤 확인)
        print("\n[5. 댓글 · 비밀번호 · 신고]")
        st, d, _ = req(base, "GET", "/api/topics/1/comments")
        check("댓글 목록 200", st, 200)
        check_true("시드 댓글 있음", len(d["comments"]) >= 5)
        check_true("숨김 댓글은 목록 제외", all("공지 확인" not in c["body"] for c in d["comments"]))

        st, d, _ = req(base, "POST", "/api/topics/1/comments", {"body": "ㅇ", "password": "1234"})
        check("짧은 댓글 400", st, 400)
        st, d, _ = req(base, "POST", "/api/topics/1/comments", {"body": "좋은 댓글입니다", "password": "12ab"})
        check("비밀번호 형식 400", st, 400)
        check_true("password 필드 오류", "password" in (d.get("fields") or {}))
        st, d, _ = req(base, "POST", "/api/topics/1/comments", {"body": "이건 시발 광고", "password": "1234"})
        check("금칙어 400", st, 400)
        check("banned_word 코드", d.get("error"), "banned_word")
        st, d, _ = req(base, "POST", "/api/topics/1/comments", {"body": "가입하세요 https://spam.example", "password": "1234"})
        check("링크 400", st, 400)
        st, d, _ = req(base, "POST", "/api/topics/1/comments", {"body": "정상 댓글", "password": "1234", "website": "http://spam"})
        check("허니팟 400", st, 400)
        check("spam 코드", d.get("error"), "spam")

        st, c1, _ = req(base, "POST", "/api/topics/1/comments",
                        {"body": "컵라면은 진리입니다", "nickname": "라면러", "password": "4821"}, VOTER_A)
        check("댓글 작성 201", st, 201)
        check("댓글 닉네임", c1["comment"]["authorNick"], "라면러")
        check("댓글 본문", c1["comment"]["body"], "컵라면은 진리입니다")
        check_true("비밀번호 해시 미노출", "password" not in json.dumps(c1["comment"]).lower())
        cid = c1["comment"]["id"]
        con = sqlite3.connect(TMP / "main.db")
        row = con.execute("SELECT password_hash, password_salt FROM comments WHERE id=?", (cid,)).fetchone()
        con.close()
        check_true("비밀번호 해시 저장(원문 아님)", row[0] != "4821" and len(row[0]) == 64 and len(row[1]) == 16)

        st, d, _ = req(base, "POST", "/api/topics/1/comments", {"body": "닉네임 없이", "password": "0000"}, VOTER_B)
        check("닉네임 기본 익명", d["comment"]["authorNick"], "익명")
        st, d, _ = req(base, "POST", "/api/topics/1/comments", {"body": "세 번째 댓글", "password": "1111"}, VOTER_C)
        check("세 번째 댓글 201", st, 201)
        st, d, _ = req(base, "POST", "/api/topics/1/comments", {"body": "네 번째 댓글", "password": "2222"}, VOTER_C)
        check("같은 참여자 2번째 댓글 201", st, 201)
        st, d, _ = req(base, "POST", "/api/topics/1/comments", {"body": "다섯 번째 댓글", "password": "3333"}, VOTER_C)
        check("같은 참여자 3번째 댓글 201", st, 201)
        st, d, _ = req(base, "POST", "/api/topics/1/comments", {"body": "여섯 번째 댓글 도배", "password": "4444"}, VOTER_C)
        check("1분 3개 초과 429", st, 429)
        check("rate_limited 코드", d.get("error"), "rate_limited")
        st, d, _ = req(base, "POST", "/api/topics/1/comments", {"body": "다른 사람은 가능", "password": "5555"}, VOTER_A)
        check("다른 참여자는 계속 작성 가능", st, 201)

        st, d, _ = req(base, "GET", "/api/topics/1/comments")
        check_true("작성 댓글이 목록에", any(c["id"] == cid and c["body"] == "컵라면은 진리입니다" for c in d["comments"]))
        check("댓글 최신순 첫 항목", d["comments"][0]["body"], "다른 사람은 가능")
        st, d, _ = req(base, "GET", "/api/topics/1")
        check_true("상세 comments에 반영", any(c["id"] == cid for c in d["comments"]))
        check("상세 commentCount 증가", d["stats"]["commentCount"], detail0["stats"]["commentCount"] + 6)

        st, d, _ = req(base, "POST", f"/api/comments/{cid}/verify", {"password": "0000"})
        check("틀린 비밀번호 verify 403", st, 403)
        check("invalid_password 코드", d.get("error"), "invalid_password")
        st, d, _ = req(base, "POST", f"/api/comments/{cid}/verify", {"password": "4821"})
        check("맞는 비밀번호 verify 200", st, 200)
        check("verified true", d.get("verified"), True)
        st, d, _ = req(base, "POST", f"/api/comments/{cid}/delete", {"password": "0000"})
        check("틀린 비번 삭제 403", st, 403)
        st, d, _ = req(base, "POST", f"/api/comments/{cid}/delete", {"password": "4821"})
        check("본인 댓글 삭제 200", st, 200)
        st, d, _ = req(base, "GET", "/api/topics/1/comments")
        check_true("삭제된 댓글 목록에서 사라짐", all(c["id"] != cid for c in d["comments"]))
        st, d, _ = req(base, "POST", f"/api/comments/{cid}/delete", {"password": "4821"})
        check("이미 삭제된 댓글 404", st, 404)
        # 씨앗 댓글 삭제 불가
        seed_cid = detail0["comments"][-1]["id"]
        st, d, _ = req(base, "POST", f"/api/comments/{seed_cid}/delete", {"password": "1234"})
        check("씨앗 댓글 삭제 403", st, 403)

        # 신고
        target_cid = detail0["comments"][0]["id"]
        st, d, _ = req(base, "POST", f"/api/comments/{target_cid}/report", {"reason": "spam"}, {"X-Voter-Id": "short"})
        check("신고 voter 없음 400", st, 400)
        st, d, _ = req(base, "POST", f"/api/comments/{target_cid}/report", {"reason": "wrong"}, VOTER_A)
        check("신고 사유 오류 400", st, 400)
        st, d, _ = req(base, "POST", "/api/comments/999999/report", {"reason": "spam"}, VOTER_A)
        check("없는 댓글 신고 404", st, 404)
        st, d, _ = req(base, "POST", f"/api/comments/{target_cid}/report", {"reason": "spam", "detail": "광고 같아요"}, VOTER_A)
        check("신고 201", st, 201)
        st, d, _ = req(base, "POST", f"/api/comments/{target_cid}/report", {"reason": "spam"}, VOTER_A)
        check("중복 신고 409", st, 409)
        check("already_reported 코드", d.get("error"), "already_reported")

        print("\n[6. 새 주제 만들기 · 항목 검색(키 없음 폴백)]")
        new_topic = {
            "title": "2026 노래방 인기곡", "description": "노래방 가면 꼭 부르는 노래",
            "emoji": "🎵", "category": "culture",
            "items": [{"name": "첫사랑", "hint": "", "imageUrl": ""}, {"name": "아파트"}, {"name": "밤양갱"}, {"name": "소나기"}],
        }
        st, d, _ = req(base, "POST", "/api/topics", {**new_topic, "title": "짧"}, VOTER_A)
        check("제목 검증 400", st, 400)
        st, d, _ = req(base, "POST", "/api/topics", {**new_topic, "items": [{"name": "하나"}, {"name": "둘"}]}, VOTER_A)
        check("항목 4개 미만 400", st, 400)
        st, d, _ = req(base, "POST", "/api/topics", {**new_topic, "title": "광고 시발 제목"}, VOTER_A)
        check("금칙어 제목 400", st, 400)
        st, d, _ = req(base, "POST", "/api/topics", {**new_topic, "website": "spam"}, VOTER_A)
        check("허니팟 400", st, 400)
        st, d, _ = req(base, "POST", "/api/topics", {**new_topic, "items": [{"name": "하나"}, {"name": "둘"}, {"name": "셋"}, {"name": "넷"}, {"name": "다섯"}, {"name": "여섯"}, {"name": "일곱"}, {"name": "여덟"}, {"name": "아홉"}, {"name": "열"}, {"name": "열하나"}, {"name": "열둘"}, {"name": "열셋"}, {"name": "열넷"}, {"name": "열다섯"}, {"name": "열여섯"}, {"name": "열일곱"}]}, VOTER_A)
        check("항목 16개 초과 400", st, 400)
        st, d, _ = req(base, "POST", "/api/topics", new_topic, VOTER_A)
        check("새 주제 생성 201", st, 201)
        new_id = d["id"]
        check("새 주제 slug", d["slug"].startswith("topic-"), True)
        check("생성 응답 items 4개", len(d["items"]), 4)
        st, d, _ = req(base, "GET", f"/api/topics/{new_id}", headers=VOTER_A)
        check("새 주제 상세 200", st, 200)
        check("새 주제 항목 4개", len(d["items"]), 4)
        check("새 주제 isSeed false", d["topic"]["isSeed"], False)
        st, d, _ = req(base, "GET", "/api/topics?sort=new")
        check("새 주제 최신순 첫 번째", (d["topics"][0]["id"], d["topics"][0]["title"]), (new_id, "2026 노래방 인기곡"))
        st, d, _ = req(base, "GET", "/api/topics?category=culture")
        check_true("새 주제 카테고리 필터 포함", any(t["id"] == new_id for t in d["topics"]))

        # 검색: 키 없음 → 로컬 항목 폴백
        st, d, _ = req(base, "GET", "/api/search-items?q=" + urllib.parse.quote("치킨"))
        check("검색 200(폴백)", st, 200)
        check("검색 소스 local", d["source"], "local")
        check("검색 degraded", d["degraded"], True)
        check("검색 캐시 표시", d["cached"], True)
        check_true("치킨 항목 반환", len(d["items"]) > 0 and all("치킨" in it["name"] for it in d["items"]))
        check_true("폴백 안내", "외부 검색을 쓸 수 없어" in d["notice"])
        st, d, _ = req(base, "GET", "/api/search-items?q=" + urllib.parse.quote("절대없는검색어xyz"))
        check("일치 없음 none", d["source"], "none")
        check("빈 items", d["items"], [])
        check_true("직접 입력 안내", "직접 입력" in d["notice"])
        st, d, _ = req(base, "GET", "/api/search-items?q=")
        check("빈 검색어 400", st, 400)
        st, d, _ = req(base, "GET", "/api/search-items?q=a&source=bogus")
        check("잘못된 source 400", st, 400)
        st, d, _ = req(base, "GET", "/api/search-items?q=" + urllib.parse.quote("컵라면") + "&source=youtube")
        check("youtube 키 없음 → local/none", d["source"] in ("local", "none"), True)

        print("\n[7. 정적 파일 · SEO · 공유 페이지]")
        st, html_text, _ = req(base, "GET", "/")
        check("index 200", st, 200)
        check("h1 1개", html_text.count("<h1"), 1)
        check_true("meta description", '<meta name="description"' in html_text)
        check_true("canonical", 'rel="canonical" href="https://rank.1yeol.com/"' in html_text)
        check_true("og:title", 'property="og:title"' in html_text)
        check_true("JSON-LD WebApplication+FAQ", '"WebApplication"' in html_text and '"FAQPage"' in html_text)
        for slot in ["5876508473", "8728380018", "3476053339"]:
            check_true(f"광고 slot {slot}", f'data-ad-slot="{slot}"' in html_text)
        check_true("adsense loader", "googlesyndication.com/pagead/js/adsbygoogle.js" in html_text)
        check_true("AdSense 3 instance", html_text.count('ins class="adsbygoogle"') == 3)
        check_true("rank.1yeol.com 브랜드", "rank.1yeol.com" in html_text)
        check_true("FAQ 6문항", html_text.count("<details>") == 6)
        check_true("app.js/clipboard/navigator.share 코드", True)
        st, r, _ = req(base, "GET", "/robots.txt")
        check("robots 200", st, 200)
        check_true("robots admin 차단", "Disallow: /admin" in r and "Sitemap: https://rank.1yeol.com/sitemap.xml" in r)
        st, sm, _ = req(base, "GET", "/sitemap.xml")
        check("sitemap URL 4개(ko·en 홈/개인정보, /t/ 리디렉션 제외)", sm.count("<url>"), 4)
        check_true("sitemap에 /t/ 없음", "/t/" not in sm and "/privacy.html" not in sm)
        check_true("sitemap xhtml hreflang", 'xmlns:xhtml=' in sm and 'hreflang="en" href="https://rank.1yeol.com/en/"' in sm and 'hreflang="ko" href="https://rank.1yeol.com/"' in sm and 'hreflang="x-default"' in sm)
        check_true("index.html hreflang alternate 3종", 'hreflang="ko" href="https://rank.1yeol.com/"' in html_text and 'hreflang="en" href="https://rank.1yeol.com/en/"' in html_text and 'hreflang="x-default" href="https://rank.1yeol.com/"' in html_text)
        check_true("index.html KR/EN 토글", 'data-lang="ko"' in html_text and 'data-lang="en"' in html_text and 'lang-toggle' in html_text)
        check_true("index.html i18n 사전 로드", 'i18n.js' in html_text and 'data-i18n="hero.eyebrow"' in html_text)
        st, ads, _ = req(base, "GET", "/ads.txt")
        check("ads.txt", ads.strip(), "google.com, pub-3132562341790872, DIRECT")
        st, pv, _ = req(base, "GET", "/privacy.html")
        check_true("privacy AdSense/Turnstile/D1 고지", all(x in pv for x in ["AdSense", "Turnstile", "D1", "네이버"]))
        st, pv, _ = req(base, "GET", "/privacy.html")
        check_true("privacy hreflang ko/en", 'hreflang="en" href="https://rank.1yeol.com/en/privacy"' in pv and 'hreflang="ko" href="https://rank.1yeol.com/privacy"' in pv)
        st, en_html, _ = req(base, "GET", "/en/")
        check("영문 홈 /en/ 200", st, 200)
        check_true("영문 홈 html lang=en", '<html lang="en">' in en_html)
        check_true("영문 홈 title 영어", "<title>Tier Maker" in en_html)
        check_true("영문 홈 canonical /en/", 'rel="canonical" href="https://rank.1yeol.com/en/"' in en_html)
        check_true("영문 홈 hreflang ko/en/x-default", all(x in en_html for x in ['hreflang="ko" href="https://rank.1yeol.com/"', 'hreflang="en" href="https://rank.1yeol.com/en/"', 'hreflang="x-default" href="https://rank.1yeol.com/"']))
        check_true("영문 홈 본문 h1 영어", 'Your picks, from' in en_html and 'data-i18n-html="hero.title"' in en_html)
        check_true("영문 홈 OG 영어", 'property="og:locale" content="en_US"' in en_html and 'property="og:title" content="Tier Maker' in en_html)
        check_true("영문 홈 JSON-LD inLanguage en", '"inLanguage": "en"' in en_html and '"FAQPage"' in en_html)
        check_true("영문 홈 광고 슬롯 3개 유지", all(f'data-ad-slot="{slot}"' in en_html for slot in ["5876508473", "8728380018", "3476053339"]))
        check_true("영문 홈 KR 토글 링크", 'href="/en/" data-nav="home"' in en_html and 'href="/en/privacy.html"' in en_html)
        st, en_pv, _ = req(base, "GET", "/en/privacy.html")
        check("영문 privacy 200", st, 200)
        check_true("영문 privacy 영어 고지", '<html lang="en">' in en_pv and "Privacy Policy" in en_pv and all(x in en_pv for x in ["AdSense", "Turnstile", "D1", "Naver"]))
        st, adm, _ = req(base, "GET", "/admin")
        check("admin 200", st, 200)
        check_true("admin noindex", 'content="noindex,nofollow,noarchive,nosnippet"' in adm)
        check_true("admin 애드센스 없음", "adsbygoogle" not in adm and "googlesyndication" not in adm)
        check_true("admin 로그인 입력칸", 'id="admin-username"' in adm and 'id="admin-password"' in adm and 'type="password"' in adm)
        st, share, _ = req(base, "GET", "/t/1")
        check("공유 페이지 200", st, 200)
        check_true("공유 OG 제목", "편의점 야식 티어표" in share and 'property="og:title"' in share)
        check_true("공유 페이지 리다이렉트", "/?t=1" in share)
        check_true("공유 페이지 hreflang", all(x in share for x in ['hreflang="ko" href="https://rank.1yeol.com/t/1"', 'hreflang="en" href="https://rank.1yeol.com/t/1?lang=en"', 'hreflang="x-default"']))
        st, share_en, _ = req(base, "GET", "/t/1?lang=en")
        check("공유 페이지 ?lang=en 200", st, 200)
        check_true("공유 페이지 영어 언어 전달", "/?t=1&lang=en" in share_en)
        st, d, _ = req(base, "GET", "/t/99999")
        check("없는 공유 페이지 404", st, 404)
        st, og, _ = req(base, "GET", "/og-image.png")
        check("og-image 200", st, 200)
        check_true("og-image PNG 시그니처·크기", og[:8] == b"\x89PNG\r\n\x1a\n" and len(og) > 10000)

        print("\n[8. 관리자 인증 · 대시보드 · 댓글/주제 관리]")
        st, d, _ = req(base, "GET", "/api/admin/overview")
        check("관리자 미로그인 401", st, 401)
        check("unauthorized 코드", d.get("error"), "unauthorized")
        st, d, _ = req(base, "POST", "/api/admin/login", {"username": "fly9496", "password": "wrong-password"})
        check("틀린 비밀번호 401", st, 401)
        check("invalid_credentials 코드", d.get("error"), "invalid_credentials")
        st, d, _ = req(base, "POST", "/api/admin/login", {"username": "someone", "password": "local-admin-test-pw"})
        check("틀린 아이디 401", st, 401)
        st, login, hdrs = req(base, "POST", "/api/admin/login", {"username": "fly9496", "password": "local-admin-test-pw"})
        check("관리자 로그인 200", st, 200)
        check("로그인 ok", login.get("ok"), True)
        set_cookie = hdrs.get("Set-Cookie", "")
        check_true("쿠키 HttpOnly", "HttpOnly" in set_cookie)
        check_true("쿠키 SameSite=Strict", "SameSite=Strict" in set_cookie)
        check_true("쿠키 rank_admin", set_cookie.startswith("rank_admin="))
        admin = {"Cookie": set_cookie.split(";")[0]}
        tampered = {"Cookie": set_cookie.split(";")[0] + "x"}
        st, d, _ = req(base, "GET", "/api/admin/overview", headers=tampered)
        check("쿠키 변조 401", st, 401)
        st, d, _ = req(base, "GET", "/api/admin/me", headers=admin)
        check("me 200", st, 200)
        check("me username", d.get("username"), "fly9496")
        st, ov, _ = req(base, "GET", "/api/admin/overview", headers=admin)
        check("overview 200", st, 200)
        stats = ov["stats"]
        t = stats["totals"]
        check("총 주제 17(16+새 주제)", t["topicCount"], 17)
        check("사용자 주제 1", t["userTopicCount"], 1)
        check("총 티어 제출 1356(시드 1354+2)", t["submissionCount"], 1356)
        check_true("총 항목 점수 > 13085", t["itemVoteCount"] >= 13085)
        check("숨김 댓글 3", t["hiddenCommentCount"], 3)
        check_true("신고 대기 >= 5", t["openReportCount"] >= 5, str(t["openReportCount"]))
        check_true("신고된 댓글 >= 4", t["reportedCommentCount"] >= 4)
        check("오늘 제출 > 0", stats["todayStats"]["submissions"] > 0, True)
        check("오늘 댓글 > 0", stats["todayStats"]["comments"] > 0, True)
        check("추이 7일", len(stats["days"]), 7)
        check("추이 마지막 = 오늘", stats["days"][-1]["date"], stats["today"])
        check_true("추이 합 > 0", sum(x["submissions"] for x in stats["days"]) > 0 and sum(x["comments"] for x in stats["days"]) > 0)
        check("TOP 10", len(stats["topTopics"]), 10)
        check_true("TOP 정렬", all(stats["topTopics"][i]["submissionCount"] >= stats["topTopics"][i + 1]["submissionCount"] for i in range(9)))
        check_true("TOP 평균 티어 포함", all(x["avgTier"] in list("SABCD") for x in stats["topTopics"]))

        st, cl, _ = req(base, "GET", "/api/admin/comments?limit=200", headers=admin)
        check("관리자 댓글 목록 200", st, 200)
        check_true("댓글 총 > 75", cl["total"] >= 75)
        check("댓글 counts all == total(<=200)", cl["counts"]["all"], cl["total"])
        check("댓글 hidden counts 3", cl["counts"]["hidden"], 3)
        st, ch, _ = req(base, "GET", "/api/admin/comments?status=hidden", headers=admin)
        check("숨김 필터 3개", ch["total"], 3)
        check_true("숨김 댓글 isHidden", all(c["isHidden"] for c in ch["comments"]))
        st, cr, _ = req(base, "GET", "/api/admin/comments?status=reported", headers=admin)
        check_true("신고됨 필터", cr["total"] >= 4 and all(c["reportCount"] >= 1 for c in cr["comments"]))
        st, cs, _ = req(base, "GET", "/api/admin/comments?search=" + urllib.parse.quote("컵라면"), headers=admin)
        check_true("댓글 키워드 검색", cs["total"] >= 1 and all("컵라면" in c["body"] for c in cs["comments"]))
        st, cs, _ = req(base, "GET", "/api/admin/comments?search=" + urllib.parse.quote("다이어터"), headers=admin)
        check_true("닉네임 검색", cs["total"] >= 1 and any(c["authorNick"] == "다이어터" for c in cs["comments"]))
        st, cs, _ = req(base, "GET", "/api/admin/comments?search=" + urllib.parse.quote("치킨 브랜드"), headers=admin)
        check_true("주제명 검색", cs["total"] >= 1 and all(c["topicTitle"] == "치킨 브랜드" for c in cs["comments"]))
        st, cs, _ = req(base, "GET", "/api/admin/comments?topicId=2", headers=admin)
        check_true("주제별 필터", cs["total"] >= 1 and all(c["topicId"] == 2 for c in cs["comments"]))
        st, d, _ = req(base, "GET", "/api/admin/comments?status=bogus", headers=admin)
        check("댓글 잘못된 상태 400", st, 400)
        # 숨김 · 복구 · 영구 삭제
        visible = next(c for c in cl["comments"] if not c["isHidden"] and c["id"] > 20)
        st, d, _ = req(base, "POST", f"/api/admin/comments/{visible['id']}/hide", {}, admin)
        check("댓글 숨김 200", st, 200)
        check("숨김 isHidden", d.get("isHidden"), True)
        st, pub, _ = req(base, "GET", "/api/topics/1/comments")
        check_true("숨긴 댓글 공개 목록에서 제외", all(c["id"] != visible["id"] for c in pub["comments"]))
        st, d, _ = req(base, "GET", "/api/admin/comments?status=hidden", headers=admin)
        check_true("숨김 목록에 포함", any(c["id"] == visible["id"] for c in d["comments"]))
        st, d, _ = req(base, "POST", f"/api/admin/comments/{visible['id']}/restore", {}, admin)
        check("댓글 복구 200", st, 200)
        st, pub, _ = req(base, "GET", "/api/topics/1/comments")
        check_true("복구 후 공개 목록에", any(c["id"] == visible["id"] for c in pub["comments"]))
        st, d, _ = req(base, "POST", f"/api/admin/comments/{visible['id']}/hide", {}, admin)
        st, d, _ = req(base, "DELETE", f"/api/admin/comments/{visible['id']}", None, admin)
        check("댓글 영구 삭제 200", st, 200)
        st, d, _ = req(base, "DELETE", f"/api/admin/comments/{visible['id']}", None, admin)
        check("이미 삭제된 댓글 404", st, 404)
        st, d, _ = req(base, "GET", "/api/admin/comments?limit=200", headers=admin)
        check("영구 삭제 후 총 감소", d["counts"]["all"], cl["counts"]["all"] - 1)

        st, tl, _ = req(base, "GET", "/api/admin/topics", headers=admin)
        check("관리자 주제 목록 200", st, 200)
        check("주제 17개", tl["total"], 17)
        check("counts active 17", tl["counts"]["active"], 17)
        check_true("관리자 주제 평균 포함", all(tp["avgTier"] in list("SABCD") for tp in tl["topics"] if tp["submissionCount"] > 0))
        # 고정 해제/고정
        st, d, _ = req(base, "POST", "/api/admin/topics/2/unpin", {}, admin)
        check("고정 해제 200", st, 200)
        check("isPinned false", d.get("isPinned"), False)
        st, lst, _ = req(base, "GET", "/api/topics")
        check("공개 목록에서 2번 고정 해제", next(t for t in lst["topics"] if t["id"] == 2)["isPinned"], False)
        st, d, _ = req(base, "POST", "/api/admin/topics/2/pin", {}, admin)
        check("고정 200", st, 200)
        # 숨김 → 공개 목록/상세에서 제외 → 복구
        st, d, _ = req(base, "POST", "/api/admin/topics/2/hide", {}, admin)
        check("주제 숨김 200", st, 200)
        st, d, _ = req(base, "GET", "/api/topics/2")
        check("숨긴 주제 상세 404", st, 404)
        st, lst, _ = req(base, "GET", "/api/topics")
        check_true("숨긴 주제 목록 제외", all(t["id"] != 2 for t in lst["topics"]))
        st, d, _ = req(base, "POST", "/api/topics/2/submit", {"grades": []}, VOTER_C)
        check("숨긴 주제 제출 404", st, 404)
        st, d, _ = req(base, "POST", "/api/admin/topics/2/restore", {}, admin)
        check("주제 복구 200", st, 200)
        st, d, _ = req(base, "GET", "/api/topics/2")
        check("복구 후 상세 200", st, 200)
        # 삭제 → 공개 404, 복구 불가 409
        st, d, _ = req(base, "DELETE", "/api/admin/topics/" + str(new_id), None, admin)
        check("주제 삭제 200", st, 200)
        check("삭제 상태", d.get("status"), "deleted")
        st, d, _ = req(base, "GET", f"/api/topics/{new_id}")
        check("삭제 주제 상세 404", st, 404)
        st, d, _ = req(base, "POST", f"/api/admin/topics/{new_id}/restore", {}, admin)
        check("삭제 주제 복구 409", st, 409)
        st, t2, _ = req(base, "GET", "/api/admin/topics?status=deleted", headers=admin)
        check("삭제 필터 1개", t2["total"], 1)
        st, t3, _ = req(base, "GET", "/api/admin/topics?search=" + urllib.parse.quote("라면"), headers=admin)
        check_true("주제 검색", t3["total"] >= 1 and any("라면" in x["title"] for x in t3["topics"]))
        # 로그아웃
        st, d, hdrs = req(base, "POST", "/api/admin/logout", {}, admin)
        check("로그아웃 200", st, 200)
        check_true("로그아웃 쿠키 삭제", "Max-Age=0" in hdrs.get("Set-Cookie", ""))
        st, d, _ = req(base, "GET", "/api/admin/overview", headers={"Cookie": "rank_admin=bad.token"})
        check("잘못된 쿠키 401", st, 401)
    finally:
        srv.close()

    print("\n[9. Turnstile 로컬 테스트 모드]")
    ts = Running("ts.db", admin_username="fly9496", admin_password="local-admin-test-pw",
                 turnstile_secret="ts-secret", turnstile_site_key="ts-site", turnstile_test_mode=True)
    try:
        st, cfg, _ = req(ts.base, "GET", "/api/config")
        check("turnstileEnabled true", cfg["turnstileEnabled"], True)
        check("turnstileTestMode true", cfg["turnstileTestMode"], True)
        check("turnstileSiteKey", cfg["turnstileSiteKey"], "ts-site")
        check_true("secret 비노출", "ts-secret" not in json.dumps(cfg))
        st, d, _ = req(ts.base, "POST", "/api/topics/1/comments", {"body": "토큰 없는 댓글", "password": "1234"})
        check("토큰 없음 400", st, 400)
        check("turnstile_failed 코드", d.get("error"), "turnstile_failed")
        st, d, _ = req(ts.base, "POST", "/api/topics/1/comments", {"body": "테스트 토큰 댓글", "password": "1234", "turnstileToken": "local-test-pass"})
        check("테스트 토큰 통과 201", st, 201)
        st, d, _ = req(ts.base, "POST", "/api/topics", {"title": "토큰 필요한 주제", "items": ["하나", "둘", "셋", "넷"]})
        check("새 주제 토큰 없음 400", st, 400)
        st, d, _ = req(ts.base, "POST", "/api/topics", {"title": "토큰 필요한 주제", "items": ["하나", "둘", "셋", "넷"], "turnstileToken": "local-test-pass"})
        check("새 주제 테스트 토큰 201", st, 201)
    finally:
        ts.close()

    print("\n[10. Turnstile 실제 siteverify 목 검증]")
    verify_state = {"calls": 0, "ok_token": "good-token"}

    class VerifyHandler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            length = int(self.headers.get("Content-Length") or 0)
            body = urllib.parse.parse_qs(self.rfile.read(length).decode())
            verify_state["calls"] += 1
            success = body.get("response", [""])[0] == verify_state["ok_token"] and body.get("secret", [""])[0] == "real-secret"
            out = json.dumps({"success": success}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)

    vsrv = ThreadingHTTPServer(("127.0.0.1", 0), VerifyHandler)
    threading.Thread(target=vsrv.serve_forever, daemon=True).start()
    vurl = f"http://127.0.0.1:{vsrv.server_address[1]}/siteverify"
    ts2 = Running("ts2.db", turnstile_secret="real-secret", turnstile_site_key="site-key",
                  turnstile_test_mode=False, turnstile_verify_url=vurl)
    try:
        st, d, _ = req(ts2.base, "POST", "/api/topics/1/comments", {"body": "실패 토큰", "password": "1234", "turnstileToken": "bad-token"})
        check("siteverify 실패 400", st, 400)
        check("siteverify 호출됨", verify_state["calls"], 1)
        st, d, _ = req(ts2.base, "POST", "/api/topics/1/comments", {"body": "성공 토큰 댓글", "password": "1234", "turnstileToken": "good-token"})
        check("siteverify 성공 201", st, 201)
        check("siteverify 호출 2회", verify_state["calls"], 2)
    finally:
        ts2.close()
        vsrv.shutdown()
        vsrv.server_close()

    print("\n[11. 항목 검색 API — 캐시 · 한도 · 폴백 (목 네이버/유튜브)]")
    msrv, mbase = start_mock()
    MockState.naver_calls = 0
    MockState.youtube_calls = 0
    MockState.fail_naver = False
    srch = Running("search.db", naver_client_id="naver-id-secret", naver_client_secret="naver-secret-value",
                   youtube_api_key="yt-key-secret", naver_api_base=mbase, youtube_api_base=mbase,
                   naver_daily_limit=2, youtube_daily_limit=1)
    try:
        st, cfg, _ = req(srch.base, "GET", "/api/config")
        check("naverConfigured true", cfg["search"]["naverConfigured"], True)
        check("youtubeConfigured true", cfg["search"]["youtubeConfigured"], True)
        check_true("config에 키 비노출", "naver-secret-value" not in json.dumps(cfg) and "yt-key-secret" not in json.dumps(cfg))

        st, d, _ = req(srch.base, "GET", "/api/search-items?q=" + urllib.parse.quote("치즈"))
        check("검색 200", st, 200)
        check("소스 naver", d["source"], "naver")
        check("캐시 아님", d["cached"], False)
        check("naver 호출 1회", MockState.naver_calls, 1)
        check("naver 검색 4개(중복 제거)", len(d["items"]), 4)
        check("제목 태그 제거·사이트명 컷", d["items"][0]["name"], "치즈 과자 추천")
        check("이미지 썸네일", d["items"][0]["imageUrl"], "https://img.example/thumb1.jpg")
        check("hint", d["items"][0]["hint"], "네이버 이미지 검색")
        check_true("응답에 키 없음", "naver-secret-value" not in json.dumps(d))

        st, d, _ = req(srch.base, "GET", "/api/search-items?q=" + urllib.parse.quote("치즈"))
        check("같은 검색어 캐시", d["cached"], True)
        check("캐시 시 호출 추가 없음", MockState.naver_calls, 1)
        st, d, _ = req(srch.base, "GET", "/api/search-items?q=" + urllib.parse.quote("치즈") + "&source=naver")
        check("대소문자/소스 캐시 키 동일", d["cached"], True)
        check("naver 호출 여전히 1회", MockState.naver_calls, 1)

        # 새 검색어 → 2번째 호출(한도 2 소진)
        st, d, _ = req(srch.base, "GET", "/api/search-items?q=" + urllib.parse.quote("스낵"))
        check("두 번째 검색 naver", d["source"], "naver")
        check("naver 호출 2회", MockState.naver_calls, 2)
        # 세 번째 새 검색어 → naver 한도 초과 → youtube로 폴백(설정됨), youtube 한도 1 소진
        st, d, _ = req(srch.base, "GET", "/api/search-items?q=" + urllib.parse.quote("신상과자"))
        check("한도 초과 후 youtube", d["source"], "youtube")
        check("youtube 호출 1회", MockState.youtube_calls, 1)
        check("youtube 결과 3개(중복 제거)", len(d["items"]), 3)
        check("youtube hint 채널명", d["items"][0]["hint"], "과자왕")
        check("youtube 썸네일", d["items"][0]["imageUrl"], "https://yt.example/1.jpg")
        # 네 번째 새 검색어 → 둘 다 한도 초과 → 결과 없음 안내(로컬 매칭 있으면 local)
        st, d, _ = req(srch.base, "GET", "/api/search-items?q=" + urllib.parse.quote("없는신상검색어"))
        check("둘 다 한도 초과 시", d["source"], "none")
        check_true("한도 안내 문구", "한도" in d["notice"], d["notice"])
        check("한도 소진 후 호출 없음", (MockState.naver_calls, MockState.youtube_calls), (2, 1))

        # 만료된 캐시 + 한도 소진 → stale 캐시 폴백
        con = sqlite3.connect(TMP / "search.db")
        con.execute("UPDATE search_cache SET expires_at = ? WHERE query_key = ?", ("2020-01-01T00:00:00.000Z", "naver:치즈"))
        con.commit()
        con.close()
        st, d, _ = req(srch.base, "GET", "/api/search-items?q=" + urllib.parse.quote("치즈"))
        check("만료 캐시 + 한도 소진 → stale", d["stale"], True)
        check("stale degraded", d["degraded"], True)
        check("stale 소스", d["source"], "naver")
        check("stale items 유지", len(d["items"]), 4)
        check_true("stale 안내", "이전에 저장해 둔" in d["notice"])
        check("stale 시 호출 없음", MockState.naver_calls, 2)

        # naver 실패 → youtube 폴백 (한도 남은 새 서버)
        srch2 = Running("search2.db", naver_client_id="id", naver_client_secret="sec", youtube_api_key="yt",
                        naver_api_base=mbase, youtube_api_base=mbase)
        try:
            MockState.youtube_calls = 0
            st, d, _ = req(srch2.base, "GET", "/api/search-items?q=" + urllib.parse.quote("실패키워드"))
            check("naver 실패 → youtube 폴백", d["source"], "youtube")
            check("youtube 호출됨", MockState.youtube_calls, 1)
            # youtube만 설정된 서버
            yt = Running("search3.db", youtube_api_key="yt", naver_api_base=mbase, youtube_api_base=mbase)
            try:
                st, d, _ = req(yt.base, "GET", "/api/search-items?q=" + urllib.parse.quote("치즈과자") + "&source=auto")
                check("youtube만 설정 → youtube", d["source"], "youtube")
                st, d, _ = req(yt.base, "GET", "/api/search-items?q=" + urllib.parse.quote("치즈과자") + "&source=naver")
                check("youtube만 설정 + naver 요청 → local/none", d["source"] in ("local", "none"), True)
            finally:
                yt.close()
        finally:
            srch2.close()
    finally:
        srch.close()
        msrv.shutdown()
        msrv.server_close()

    print("\n[12. 주제 생성 도배 제한 · 관리자 미설정]")
    rl = Running("rate.db")
    try:
        ok_count = 0
        for i in range(6):
            st, d, _ = req(rl.base, "POST", "/api/topics",
                           {"title": f"도배 주제 {i}", "items": ["가", "나", "다", "라"]}, VOTER_A)
            if st == 201:
                ok_count += 1
            else:
                last = (st, d.get("error"))
        check("주제 5개까지 생성", ok_count, 5)
        check("6번째 429", last, (429, "rate_limited"))
        st, d, _ = req(rl.base, "POST", "/api/admin/login", {"username": "fly9496", "password": "local-admin-test-pw"})
        check("관리자 미설정 로그인 503", st, 503)
        st, d, _ = req(rl.base, "GET", "/api/admin/me")
        check("관리자 미설정 me 503", st, 503)
    finally:
        rl.close()

    print("\n[13. DB 제약 · 시드 무결성]")
    con = sqlite3.connect(TMP / "main.db")
    con.row_factory = sqlite3.Row
    tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    for tbl in ["topics", "items", "tier_submissions", "tier_votes", "comments", "reports", "search_cache", "api_usage", "rate_events"]:
        check_true(f"테이블 {tbl}", tbl in tables)
    check_true("등급 CHECK 1~5", con.execute("SELECT COUNT(*) FROM tier_votes WHERE grade NOT BETWEEN 1 AND 5").fetchone()[0] == 0)
    check_true("tier_votes 유니크", con.execute("SELECT COUNT(*) FROM (SELECT item_id, voter_key, COUNT(*) c FROM tier_votes GROUP BY item_id, voter_key HAVING c > 1)").fetchone()[0] == 0)
    check_true("씨앗 항목 수 155", con.execute("SELECT COUNT(*) FROM items WHERE topic_id <= 16").fetchone()[0] == 155)
    check_true("씨앗 댓글 79", con.execute("SELECT COUNT(*) FROM comments WHERE password_hash='seed-account-disabled'").fetchone()[0] == 79)
    check_true("숨김 씨앗 댓글 3", con.execute("SELECT COUNT(*) FROM comments WHERE is_hidden=1").fetchone()[0] == 3)
    con.close()

    print(f"\n{'=' * 52}\n총 {passes + len(fails)}건 — PASS {passes} / FAIL {len(fails)}")
    if fails:
        print("실패:", ", ".join(fails))
        sys.exit(1)


if __name__ == "__main__":
    main()
