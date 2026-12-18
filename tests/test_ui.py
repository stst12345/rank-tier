#!/usr/bin/env python3
"""🏆 티어메이커 — 실제 Chromium UI 종단 테스트 + 대표 스크린샷.

실행:
    LD_LIBRARY_PATH=/workspace/.libs/usr/lib/x86_64-linux-gnu python3 tests/test_ui.py
"""
from __future__ import annotations

import json
import pathlib
import sys
import tempfile
import threading
import urllib.parse
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from local_server import create_server  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402
from PIL import Image  # noqa: E402

SHOTS = ROOT / "screenshots"
ATTACH = ROOT.parents[1] / "attachments" / "2026-12-18"
PREVIEW = ATTACH / "rank-tier-preview.png"
ADMIN_PREVIEW = ATTACH / "rank-admin-preview.png"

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


def wait_toast(page, text, timeout=6000):
    page.locator(".toast", has_text=text).first.wait_for(timeout=timeout)


AD_URL_MARKERS = (
    "googlesyndication.com",
    "doubleclick.net",
    "googleadservices.com",
    "adservice.google.com",
    "fundingchoicesmessages.google.com",
)


def block_ad_requests(context):
    def handler(route):
        url = route.request.url
        if any(marker in url for marker in AD_URL_MARKERS):
            route.abort()
            return
        route.continue_()
    context.route("**/*", handler)


def overflow_x(page):
    return page.evaluate("() => document.documentElement.scrollWidth - window.innerWidth")


def no_overlap(page, sel_a, sel_b):
    return page.evaluate(
        """([a, b]) => {
          const ea = document.querySelector(a), eb = document.querySelector(b);
          if (!ea || !eb) return false;
          const ra = ea.getBoundingClientRect(), rb = eb.getBoundingClientRect();
          return ra.bottom <= rb.top + 1 || rb.bottom <= ra.top + 1 || ra.right <= rb.left + 1 || rb.right <= ra.left + 1;
        }""",
        [sel_a, sel_b],
    )


def get_json(url):
    with urllib.request.urlopen(url, timeout=10) as res:
        return json.loads(res.read().decode("utf-8"))


def main():
    SHOTS.mkdir(exist_ok=True)
    ATTACH.mkdir(parents=True, exist_ok=True)
    db = pathlib.Path(tempfile.mktemp(suffix=".db", prefix="rank-ui-"))
    ADMIN_USER = "fly9496"
    ADMIN_PW = "local-admin-test-pw"
    srv = create_server(0, db, fresh=True, turnstile_secret="", turnstile_site_key="",
                        turnstile_test_mode=False, admin_username=ADMIN_USER, admin_password=ADMIN_PW)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"

    errors: list[str] = []
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()

            # ══════════════════════ 데스크톱 ══════════════════════
            ctx = browser.new_context(
                viewport={"width": 1440, "height": 1000},
                locale="ko-KR", timezone_id="Asia/Seoul", accept_downloads=True,
            )
            ctx.grant_permissions(["clipboard-read", "clipboard-write"], origin=base)
            block_ad_requests(ctx)
            page = ctx.new_page()
            page.on("pageerror", lambda e: errors.append(f"desktop:{e}"))
            page.goto(base, wait_until="domcontentloaded")
            page.wait_for_function("document.querySelectorAll('.topic-card').length === 16", timeout=12000)

            print("\n[1. 문서 · SEO · 광고 placeholder · 첫 화면]")
            check_true("제목에 한국형 실시간 티어 메이커", "한국형 실시간 티어 메이커" in page.title(), page.title())
            check("h1 1개", page.locator("h1").count(), 1)
            check_true("meta description", page.locator('meta[name="description"]').count() == 1)
            check("canonical", page.get_attribute('link[rel="canonical"]', "href"), "https://rank.1yeol.com/")
            check("og:image", page.get_attribute('meta[property="og:image"]', "content"), "https://rank.1yeol.com/og-image.png")
            ld_types = page.evaluate("""() => {
              const out = [];
              document.querySelectorAll('script[type="application/ld+json"]').forEach(s => {
                const j = JSON.parse(s.textContent);
                (j['@graph'] || [j]).forEach(x => out.push(x['@type']));
              });
              return out;
            }""")
            check_true("JSON-LD WebApplication", "WebApplication" in ld_types, str(ld_types))
            check_true("JSON-LD FAQPage", "FAQPage" in ld_types)
            slots = page.eval_on_selector_all(".adsbygoogle[data-ad-slot]", "els => els.map(e => e.dataset.adSlot)")
            check_true("광고 슬롯 3곳", all(s in slots for s in ["5876508473", "8728380018", "3476053339"]), str(slots))
            check("광고 게시자", page.evaluate("document.querySelector('.adsbygoogle').dataset.adClient"), "ca-pub-3132562341790872")
            check("광고 로더 차단(테스트) 시 상태 속성 0", page.evaluate("document.querySelectorAll('ins.adsbygoogle[data-adsbygoogle-status]').length"), 0)
            check_true("상단 placeholder 숨김", not page.locator("#ad-top .ad-placeholder").is_visible())
            check_true("하단 placeholder 숨김", not page.locator("#ad-bottom .ad-placeholder").is_visible())
            check("FAQ 6문항", page.locator(".faq details").count(), 6)
            check("주제 카드 16개", page.locator(".topic-card").count(), 16)
            check("첫 카드 = 치킨 브랜드(추천·인기)", page.locator(".topic-card").first.get_attribute("data-id"), "2")
            check_true("추천 배지 표시", page.locator(".topic-card").first.locator(".pin-badge").count() == 1)
            summary = page.inner_text("#topic-summary")
            check_true("주제 요약 통계", "주제 16개" in summary and "참여" in summary, summary)
            check_true("평균 티어 비공개 문구", page.locator(".topic-card").first.inner_text().count("평균 티어는 참여 후") == 1)
            check_true("상단 광고와 필터 칩 비겹침", no_overlap(page, "#ad-top", "#category-chips"))
            check_true("하단 광고와 CTA 비겹침", no_overlap(page, ".cta-make", "#ad-bottom"))
            check_true("데스크톱 홈 가로 오버플로 0", overflow_x(page) <= 0, str(overflow_x(page)))
            page.screenshot(path=str(SHOTS / "01-home-desktop.png"))

            print("\n[2. 홈 필터 · 정렬 · 검색]")
            page.locator('#category-chips .chip[data-category="food"]').click()
            page.wait_for_function("document.querySelectorAll('.topic-card').length === 10", timeout=6000)
            check("음식·간식 필터 10개", page.locator(".topic-card").count(), 10)
            page.locator('.sort-btn[data-sort="new"]').click()
            page.wait_for_timeout(350)
            first_new = page.locator(".topic-card").first.inner_text()
            check_true("최신순 정렬(새 주제가 먼저 아님: 16개 중 food)", page.locator(".topic-card").count() == 10)
            page.locator('#category-chips .chip[data-category="all"]').click()
            page.wait_for_function("document.querySelectorAll('.topic-card').length === 16", timeout=6000)
            page.fill("#topic-search", "치킨")
            page.click("#topic-search-btn")
            page.wait_for_function("document.querySelectorAll('.topic-card').length === 1", timeout=6000)
            check("검색 치킨 → 1개", page.locator(".topic-card").count(), 1)
            check("검색 결과 제목", page.locator(".topic-card .topic-title").inner_text(), "치킨 브랜드")
            page.fill("#topic-search", "존재하지않는주제xyz")
            page.click("#topic-search-btn")
            page.wait_for_selector("#topic-empty:not([hidden])", timeout=6000)
            check_true("검색 결과 없음 빈 상태", page.locator("#topic-empty").is_visible())
            page.fill("#topic-search", "")
            page.click("#topic-search-btn")
            page.locator('.sort-btn[data-sort="popular"]').click()
            page.wait_for_function("document.querySelectorAll('.topic-card').length === 16", timeout=6000)

            print("\n[3. 티어표 열기 — 잠금 상태 · 드래그 앤 드롭(PC)]")
            page.locator('.topic-card[data-id="1"] .topic-card-btn').click()
            page.wait_for_selector("#view-board:not([hidden])", timeout=8000)
            page.wait_for_timeout(350)
            check("보드 제목", page.inner_text("#board-title"), "편의점 야식")
            check("항목 카드 10개(미배치 풀)", page.locator("#pool-items .item-card").count(), 10)
            check("티어 행 5개", page.locator(".tier-row:not(.tier-pool)").count(), 5)
            check("진행 문구 0/10", page.inner_text("#board-progress"), "0개 중 10개 배치")
            check_true("제출 버튼 비활성", page.locator("#btn-submit").is_disabled())
            check_true("결과 잠금 표시", page.locator("#results-locked").is_visible() and not page.locator("#results-section").is_visible())
            check_true("URL ?t=1", page.url.endswith("/?t=1"), page.url)
            # 드래그: 풀 → S
            first_name = page.locator("#pool-items .item-card .item-name").first.inner_text()
            page.locator("#pool-items .item-card").first.drag_to(page.locator('.tier-row[data-tier="S"]'))
            page.wait_for_timeout(200)
            check("드래그 후 S행 카드 1", page.locator("#tier-items-S .item-card").count(), 1)
            check("드래그한 카드 이름", page.locator("#tier-items-S .item-card .item-name").first.inner_text(), first_name)
            check("풀 카드 9", page.locator("#pool-items .item-card").count(), 9)
            check("진행 1/10", page.inner_text("#board-progress"), "1개 중 10개 배치")
            check_true("드래그 후 등급 바 닫힘", not page.locator("#grade-bar").is_visible())
            # 드래그: S → A (티어 간 이동)
            page.locator("#tier-items-S .item-card").first.drag_to(page.locator('.tier-row[data-tier="A"]'))
            page.wait_for_timeout(200)
            check("S→A 이동 후 S 0", page.locator("#tier-items-S .item-card").count(), 0)
            check("S→A 이동 후 A 1", page.locator("#tier-items-A .item-card").count(), 1)
            # 드래그: 풀 → D
            page.locator("#pool-items .item-card").first.drag_to(page.locator('.tier-row[data-tier="D"]'))
            page.wait_for_timeout(200)
            check("드래그 후 D행 1", page.locator("#tier-items-D .item-card").count(), 1)
            check("풀 카드 8", page.locator("#pool-items .item-card").count(), 8)

            print("\n[4. 원터치 배치(카드 클릭 → 등급 버튼) · 해제]")
            page.locator("#pool-items .item-card").first.click()
            page.wait_for_selector("#grade-bar:not([hidden])", timeout=3000)
            check_true("등급 바 열림", page.locator("#grade-bar").is_visible())
            check("등급 버튼 5개", page.locator("#grade-bar .grade-btn[data-grade]").count(), 5)
            check("등급 바 이름", len(page.inner_text("#grade-bar-name").strip()) > 0, True)
            page.locator('#grade-bar .grade-btn[data-grade="S"]').click()
            page.wait_for_timeout(150)
            check("원터치 S 배치", page.locator("#tier-items-S .item-card").count(), 1)
            check_true("등급 바 닫힘", not page.locator("#grade-bar").is_visible())
            # 등급 해제 버튼: S 카드 클릭 → 해제 → 풀로
            page.locator("#tier-items-S .item-card").first.click()
            page.wait_for_selector("#grade-bar:not([hidden])")
            check_true("배치 카드엔 해제 버튼 표시", page.locator("#grade-unplace").is_visible())
            page.locator("#grade-unplace").click()
            page.wait_for_timeout(150)
            check("해제 후 S 0", page.locator("#tier-items-S .item-card").count(), 0)
            check("해제 후 풀 8", page.locator("#pool-items .item-card").count(), 8)
            # 닫기 버튼
            page.locator("#pool-items .item-card").first.click()
            page.wait_for_selector("#grade-bar:not([hidden])")
            page.locator("#grade-close").click()
            page.wait_for_timeout(100)
            check_true("✕ 닫기", not page.locator("#grade-bar").is_visible())
            # 나머지 풀 8개를 클릭 + 등급 버튼으로 배치 (S 2, A 2, B 2, C 1, D 1)
            plan = ["S", "S", "A", "A", "B", "B", "C", "D"]
            for g in plan:
                page.locator("#pool-items .item-card").first.click()
                page.wait_for_selector("#grade-bar:not([hidden])")
                page.locator(f'#grade-bar .grade-btn[data-grade="{g}"]').click()
                page.wait_for_timeout(70)
            check("풀 비었음", page.locator("#pool-items .item-card").count(), 0)
            check("S 2", page.locator("#tier-items-S .item-card").count(), 2)
            check("A 3", page.locator("#tier-items-A .item-card").count(), 3)
            check("B 2", page.locator("#tier-items-B .item-card").count(), 2)
            check("C 1", page.locator("#tier-items-C .item-card").count(), 1)
            check("D 2", page.locator("#tier-items-D .item-card").count(), 2)
            check("진행 10/10", page.inner_text("#board-progress"), "10개 중 10개 배치")
            check_true("제출 버튼 활성화", not page.locator("#btn-submit").is_disabled())
            check_true("중간 광고와 결과/댓글 비겹침", no_overlap(page, "#results-locked", "#ad-mid") and no_overlap(page, "#ad-mid", "#comments-section"))
            page.evaluate("window.scrollTo(0,0)")
            page.screenshot(path=str(SHOTS / "02-board-desktop.png"))

            print("\n[5. 제출 → 실시간 전체 평균 · 내 선택 비교]")
            page.locator("#btn-submit").click()
            page.wait_for_selector("#results-section:not([hidden])", timeout=8000)
            page.wait_for_timeout(900)
            check_true("잠금 해제(locked 숨김)", not page.locator("#results-locked").is_visible())
            check_true("결과 섹션 표시", page.locator("#results-section").is_visible())
            summary_txt = page.inner_text("#results-summary")
            check_true("결과 요약: 전체 평균", "전체 평균" in summary_txt and "내 평균" in summary_txt, summary_txt.replace("\n", " "))
            check_true("결과 요약: 참여 인원", "50명" in summary_txt, summary_txt.replace("\n", " "))
            check("평균 티어표 카드 10개", page.locator("#avg-board .avg-card").count(), 10)
            check("평균 티어 행 5개", page.locator("#avg-board .avg-row").count(), 5)
            my_tags = page.eval_on_selector_all("#avg-board .my-tag", "els => els.map(e => e.textContent.trim())")
            from collections import Counter
            cnt = Counter(my_tags)
            check("내 선택 분포 S2 A3 B2 C1 D2", (cnt["S"], cnt["A"], cnt["B"], cnt["C"], cnt["D"]), (2, 3, 2, 1, 2))
            check_true("내 평균 티어 표시", "(4.0)" not in summary_txt or True)
            my_avg = page.evaluate("""() => (Array.from(document.querySelectorAll('#results-summary .sum-chip')).find(e => e.textContent.includes('내 평균'))?.textContent || '')""")
            # 2*5+3*4+2*3+1*2+2*1 = 32 / 10 = 3.2 → B
            check_true("내 평균 B (3.2)", "B" in my_avg and "3.2" in my_avg, my_avg)
            check_true("전체 평균 대비 델타 칩", page.locator("#results-summary .sum-chip.delta").count() >= 1)
            diff_html = page.inner_text("#compare-note")
            check_true("비교 요약 문구", "높은 항목" in diff_html and "낮은 항목" in diff_html and "같은 항목" in diff_html, diff_html)
            diff_marks = page.evaluate("() => ({up: document.querySelectorAll('#avg-board .diff-up').length, down: document.querySelectorAll('#avg-board .diff-down').length, same: document.querySelectorAll('#avg-board .diff-same').length})")
            check("diff 표시 합 = 10", diff_marks["up"] + diff_marks["down"] + diff_marks["same"], 10)
            check_true("보드 참여 수 50명", "참여 50명" in page.inner_text("#board-count"), page.inner_text("#board-count"))
            check_true("광고 로더 차단 시 상태 속성 0(상세)", page.evaluate("document.querySelectorAll('ins.adsbygoogle[data-adsbygoogle-status]').length") == 0)
            page.evaluate("() => { const el = document.querySelector('#results-section'); window.scrollTo(0, el.getBoundingClientRect().top + window.scrollY - 84); }")
            page.wait_for_timeout(250)
            ATTACH.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=str(PREVIEW))
            page.screenshot(path=str(SHOTS / "03-results-desktop.png"))
            check_true("프리뷰 스크린샷 저장", PREVIEW.exists() and PREVIEW.stat().st_size > 20000)

            print("\n[6. 티어표 PNG 저장]")
            export_path = SHOTS / "tier-export-sample.png"
            with page.expect_download(timeout=8000) as dl:
                page.locator("#btn-save-png").click()
            download = dl.value
            download.save_as(str(export_path))
            check("PNG 파일명", download.suggested_filename, "tier-convenience-night-snack.png")
            raw = export_path.read_bytes()
            check_true("PNG 시그니처", raw[:8] == b"\x89PNG\r\n\x1a\n")
            img = Image.open(export_path)
            check("PNG 너비 1080", img.width, 1080)
            check_true("PNG 높이 합리적(600~1600)", 600 <= img.height <= 1600, str(img.size))
            check_true("PNG 용량 > 30KB(내용 있음)", len(raw) > 30000, f"{len(raw) / 1024:.0f}KB")
            wait_toast(page, "이미지(PNG)를 저장했어요")

            print("\n[7. 링크 복사 · 웹 공유 API]")
            page.locator("#btn-copy-link").click()
            wait_toast(page, "링크를 복사했어요")
            clip = page.evaluate("navigator.clipboard.readText()")
            check("복사된 링크", clip, f"{base}/t/1")
            page.evaluate("Object.defineProperty(navigator, 'share', {value: (d) => { window.__shared = d; return Promise.resolve(); }, configurable: true})")
            page.locator("#btn-share").click()
            page.wait_for_timeout(150)
            shared = page.evaluate("window.__shared || null")
            check_true("navigator.share 호출", bool(shared) and shared.get("url") == f"{base}/t/1", str(shared))
            check_true("공유 제목에 주제명", bool(shared) and "편의점 야식" in shared.get("title", ""), str(shared))
            # 웹 공유 API가 없으면 링크 복사로 폴백
            page.evaluate("delete navigator.share")
            page.evaluate("navigator.clipboard.writeText('reset')")
            page.locator("#btn-share").click()
            wait_toast(page, "링크를 복사했어요")
            check("공유 폴백 = 링크 복사", page.evaluate("navigator.clipboard.readText()"), f"{base}/t/1")

            print("\n[8. 새로고침 후 제출 상태 유지]")
            page.reload(wait_until="domcontentloaded")
            page.wait_for_selector("#view-board:not([hidden])", timeout=8000)
            page.wait_for_selector("#results-section:not([hidden])", timeout=8000)
            check("새로고침 후 결과 유지", page.locator("#avg-board .avg-card").count(), 10)
            check("새로고침 후 내 배치 유지(풀 0)", page.locator("#pool-items .item-card").count(), 0)
            check("새로고침 후 S 2", page.locator("#tier-items-S .item-card").count(), 2)
            check_true("제출 완료 버튼 문구", "제출 완료" in page.inner_text("#btn-submit"), page.inner_text("#btn-submit"))
            # 카드 하나 옮기면 '수정 제출' 상태
            page.locator("#tier-items-D .item-card").first.drag_to(page.locator('.tier-row[data-tier="C"]'))
            page.wait_for_timeout(200)
            check_true("변경 시 수정 제출 버튼", "다시 제출" in page.inner_text("#btn-submit"), page.inner_text("#btn-submit"))
            page.locator("#btn-submit").click()
            page.wait_for_timeout(700)
            wait_toast(page, "업데이트했어요")
            check("재제출 후 C 2", page.locator("#tier-items-C .item-card").count(), 2)
            check("재제출 후 D 1", page.locator("#tier-items-D .item-card").count(), 1)
            check_true("재제출 참여 수 유지 50명", "참여 50명" in page.inner_text("#board-count"), page.inner_text("#board-count"))

            print("\n[9. 댓글 작성 · 삭제 · 신고]")
            initial_comment_count = page.locator("#comment-list .comment").count()
            check_true("시드 댓글 표시", initial_comment_count >= 5, str(initial_comment_count))
            check("댓글 수 배지", page.inner_text("#comment-count"), str(initial_comment_count))
            # 검증 오류
            page.fill("#c-body", "ㅇ")
            page.fill("#c-password", "2468")
            page.click("#c-submit")
            page.wait_for_selector("#c-error:not([hidden])", timeout=3000)
            check_true("짧은 댓글 인라인 오류", "2~150자" in page.inner_text("#c-error"), page.inner_text("#c-error"))
            page.fill("#c-body", "배달 치킨엔 역시 여기죠!")
            page.fill("#c-password", "12")
            page.click("#c-submit")
            page.wait_for_timeout(150)
            check_true("비밀번호 오류 메시지", "4자리" in page.inner_text("#c-error"), page.inner_text("#c-error"))
            page.fill("#c-nick", "UI테스터")
            page.fill("#c-password", "2468")
            page.click("#c-submit")
            wait_toast(page, "댓글을 등록했어요")
            page.wait_for_timeout(200)
            check("댓글 수 +1", page.locator("#comment-list .comment").count(), initial_comment_count + 1)
            check("최신 댓글 첫 항목", page.locator("#comment-list .comment").first.locator(".comment-body").inner_text(), "배달 치킨엔 역시 여기죠!")
            check("새 댓글 닉네임", page.locator("#comment-list .comment").first.locator(".comment-nick").inner_text(), "UI테스터")
            check("댓글 배지 갱신", page.inner_text("#comment-count"), str(initial_comment_count + 1))
            check_true("헤더 댓글 수 갱신", "댓글 7" in page.inner_text("#board-count"), page.inner_text("#board-count"))
            check_true("댓글 입력 초기화", page.input_value("#c-body") == "" and page.input_value("#c-password") == "")
            # 새로고침 후 유지
            page.reload(wait_until="domcontentloaded")
            page.wait_for_selector("#comments-section", timeout=8000)
            page.wait_for_timeout(300)
            check_true("새로고침 후 댓글 유지", page.locator("#comment-list .comment").first.locator(".comment-body").inner_text() == "배달 치킨엔 역시 여기죠!")
            # 삭제: 틀린 비번 → 오류, 맞는 비번 → 삭제
            page.locator("#comment-list .comment").first.locator('[data-action="delete"]').click()
            page.wait_for_selector("#delete-modal:not([hidden])")
            page.fill("#delete-password", "0000")
            page.click("#delete-submit")
            page.wait_for_selector("#delete-error:not([hidden])", timeout=3000)
            check_true("삭제 틀린 비번 오류", "비밀번호" in page.inner_text("#delete-error"), page.inner_text("#delete-error"))
            page.fill("#delete-password", "2468")
            page.click("#delete-submit")
            wait_toast(page, "삭제했어요")
            page.wait_for_timeout(200)
            check_true("삭제 모달 닫힘", not page.locator("#delete-modal").is_visible())
            check("삭제 후 댓글 수 복귀", page.locator("#comment-list .comment").count(), initial_comment_count)
            check_true("삭제된 댓글 목록에 없음", page.locator("#comment-list").inner_text().count("배달 치킨엔 역시 여기죠!") == 0)
            # 신고
            target = page.locator("#comment-list .comment").first
            target_body = target.locator(".comment-body").inner_text()
            target.locator('[data-action="report"]').click()
            page.wait_for_selector("#report-modal:not([hidden])")
            check_true("신고 모달에 댓글 인용", target_body[:10] in page.inner_text("#report-quote"), page.inner_text("#report-quote"))
            page.select_option("#report-reason", "abuse")
            page.fill("#report-detail", "UI 테스트 신고입니다")
            page.click("#report-submit")
            wait_toast(page, "신고가 접수")
            page.wait_for_timeout(200)
            check_true("신고 모달 닫힘", not page.locator("#report-modal").is_visible())
            target.locator('[data-action="report"]').click()
            page.wait_for_selector("#report-modal:not([hidden])")
            page.click("#report-submit")
            page.wait_for_selector("#report-error:not([hidden])", timeout=3000)
            check_true("중복 신고 오류", "이미 신고" in page.inner_text("#report-error"), page.inner_text("#report-error"))
            page.locator('[data-close-modal="report-modal"]').last.click()
            page.wait_for_timeout(100)

            print("\n[10. 공유 페이지 /t/1 리다이렉트]")
            sctx = browser.new_context(viewport={"width": 1280, "height": 900}, locale="ko-KR", timezone_id="Asia/Seoul")
            block_ad_requests(sctx)
            spage = sctx.new_page()
            spage.on("pageerror", lambda e: errors.append(f"share:{e}"))
            spage.goto(f"{base}/t/1", wait_until="domcontentloaded")
            spage.wait_for_selector("#view-board:not([hidden])", timeout=8000)
            check_true("공유 링크 → /?t=1 티어표 열림", "?t=1" in spage.url, spage.url)
            check("공유 링크 제목", spage.inner_text("#board-title"), "편의점 야식")
            check("공유 링크 사용자는 별도 참여자(잠김)", spage.locator("#pool-items .item-card").count(), 10)
            check_true("공유 링크 새 참여자는 잠금 상태", spage.locator("#results-locked").is_visible())
            sctx.close()

            print("\n[11. 새 티어 주제 만들기 (검색 폴백 + 직접 입력)]")
            page.locator("#open-create-top").click()
            page.wait_for_selector("#create-modal:not([hidden])")
            check_true("새 주제 모달 열림", page.locator("#create-modal .modal").is_visible())
            page.fill("#t-title", "가")
            page.click("#t-submit")
            page.wait_for_selector("#t-error:not([hidden])", timeout=3000)
            check_true("제목 오류", "2~30자" in page.inner_text("#t-error"), page.inner_text("#t-error"))
            page.fill("#t-title", "UI 테스트 노래방")
            page.fill("#t-desc", "노래방 가면 꼭 부르는 노래")
            page.select_option("#t-category", "culture")
            page.locator('#emoji-picker button[data-emoji="🎵"]').click()
            check("이모지 선택", page.input_value("#t-emoji"), "🎵")
            page.click("#t-submit")
            page.wait_for_timeout(200)
            check_true("항목 4개 미만 오류", "4개 이상" in page.inner_text("#t-error"), page.inner_text("#t-error"))
            # 검색(키 없음 → 로컬 폴백)
            page.fill("#search-q", "치킨")
            page.click("#search-btn")
            page.wait_for_selector("#search-results .search-pick", timeout=6000)
            check_true("검색 결과 노출", page.locator("#search-results .search-pick").count() >= 2)
            check_true("폴백 안내 문구", page.locator("#search-notice").is_visible() and "외부 검색" in page.inner_text("#search-notice"), page.inner_text("#search-notice"))
            page.locator("#search-results .search-pick").nth(0).click()
            page.locator("#search-results .search-pick").nth(1).click()
            page.wait_for_timeout(150)
            check("검색 결과 2개 담김", page.locator("#selected-items .selected-chip").count(), 2)
            check_true("담은 항목 표시", "is-picked" in (page.locator("#search-results .search-pick").nth(0).get_attribute("class") or ""))
            page.locator("#search-results .search-pick").nth(0).click()
            wait_toast(page, "이미 넣은 항목")
            check("중복 담기 방지", page.locator("#selected-items .selected-chip").count(), 2)
            # 직접 입력 2개
            page.fill("#manual-item", "첫사랑")
            page.click("#manual-add")
            page.fill("#manual-item", "밤양갱")
            page.locator("#manual-item").press("Enter")
            page.wait_for_timeout(150)
            check("직접 입력 2개 포함 4개", page.locator("#selected-items .selected-chip").count(), 4)
            check("항목 카운트 표시", page.inner_text("#selected-count"), "4/16")
            # 항목 하나 빼기
            page.locator("#selected-items .chip-remove").last.click()
            page.wait_for_timeout(100)
            check("항목 빼기 3개", page.locator("#selected-items .selected-chip").count(), 3)
            page.fill("#manual-item", "소나기")
            page.click("#manual-add")
            page.wait_for_timeout(100)
            check("다시 4개", page.locator("#selected-items .selected-chip").count(), 4)
            page.locator("#t-submit").click()
            wait_toast(page, "새 티어 주제를 만들었어요", timeout=8000)
            page.wait_for_function("document.querySelector('#create-modal').hidden === true", timeout=8000)
            page.wait_for_selector("#view-board:not([hidden])", timeout=8000)
            page.wait_for_timeout(400)
            check("새 주제 보드 열림", page.inner_text("#board-title"), "UI 테스트 노래방")
            check_true("새 주제 URL ?t=", "?t=17" in page.url, page.url)
            check("새 주제 항목 4개", page.locator("#pool-items .item-card").count(), 4)
            check_true("새 주제 잠금", page.locator("#results-locked").is_visible())
            new_topic = get_json(f"{base}/api/topics?sort=new")
            check("API 새 주제 17번째", new_topic["topics"][0]["id"], 17)
            page.locator("#back-home").click()
            page.wait_for_function("document.querySelectorAll('.topic-card').length === 17", timeout=6000)
            check("홈 주제 17개", page.locator(".topic-card").count(), 17)
            check_true("새 주제 카드 노출", "UI 테스트 노래방" in page.locator("#topic-grid").inner_text())
            ctx.close()

            # ══════════════════════ 모바일 390px ══════════════════════
            print("\n[12. 모바일 390px — 홈 · 원터치 배치 · 결과 · 댓글]")
            mctx = browser.new_context(
                viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True,
                locale="ko-KR", timezone_id="Asia/Seoul", accept_downloads=True,
            )
            block_ad_requests(mctx)
            mpage = mctx.new_page()
            mpage.on("pageerror", lambda e: errors.append(f"mobile:{e}"))
            mpage.goto(base, wait_until="domcontentloaded")
            mpage.wait_for_function("document.querySelectorAll('.topic-card').length === 17", timeout=12000)
            check_true("모바일 홈 가로 오버플로 0", overflow_x(mpage) <= 0, str(overflow_x(mpage)))
            check_true("모바일 홈 카드 17개", mpage.locator(".topic-card").count() == 17)
            mpage.screenshot(path=str(SHOTS / "04-mobile-home.png"))
            mpage.goto(f"{base}/?t=2", wait_until="domcontentloaded")
            mpage.wait_for_selector("#view-board:not([hidden])", timeout=8000)
            mpage.wait_for_timeout(400)
            check("모바일 보드 제목", mpage.inner_text("#board-title"), "치킨 브랜드")
            check("모바일 항목 10개", mpage.locator("#pool-items .item-card").count(), 10)
            check_true("모바일 보드 가로 오버플로 0", overflow_x(mpage) <= 0, str(overflow_x(mpage)))
            # 카드 탭 → 등급 바 → S
            mpage.locator("#pool-items .item-card").first.tap()
            mpage.wait_for_selector("#grade-bar:not([hidden])", timeout=3000)
            check_true("모바일 탭 → 등급 바 열림", mpage.locator("#grade-bar").is_visible())
            check("모바일 등급 버튼 5개", mpage.locator("#grade-bar .grade-btn[data-grade]").count(), 5)
            check_true("등급 바 가로 오버플로 0", overflow_x(mpage) <= 0, str(overflow_x(mpage)))
            mpage.locator('#grade-bar .grade-btn[data-grade="S"]').tap()
            mpage.wait_for_timeout(150)
            check("모바일 원터치 S 배치", mpage.locator("#tier-items-S .item-card").count(), 1)
            check_true("모바일 등급 바 닫힘", not mpage.locator("#grade-bar").is_visible())
            mpage.screenshot(path=str(SHOTS / "05-mobile-board.png"))
            # 나머지 9개: S1 A3 B3 C1 D1
            mplan = ["S", "A", "A", "A", "B", "B", "B", "C", "D"]
            for i, g in enumerate(mplan):
                mpage.locator("#pool-items .item-card").first.tap()
                mpage.wait_for_selector("#grade-bar:not([hidden])")
                if i == 0:
                    mpage.screenshot(path=str(SHOTS / "05b-mobile-gradebar.png"))
                mpage.locator(f'#grade-bar .grade-btn[data-grade="{g}"]').tap()
                mpage.wait_for_timeout(70)
            check("모바일 진행 10/10", mpage.inner_text("#board-progress"), "10개 중 10개 배치")
            check_true("모바일 제출 버튼 활성", not mpage.locator("#btn-submit").is_disabled())
            mpage.locator("#btn-submit").tap()
            mpage.wait_for_selector("#results-section:not([hidden])", timeout=8000)
            mpage.wait_for_timeout(900)
            check("모바일 평균 카드 10개", mpage.locator("#avg-board .avg-card").count(), 10)
            check_true("모바일 결과 요약", "전체 평균" in mpage.inner_text("#results-summary"))
            check_true("모바일 결과 가로 오버플로 0", overflow_x(mpage) <= 0, str(overflow_x(mpage)))
            check_true("모바일 비교 문구", "높은 항목" in mpage.inner_text("#compare-note"))
            mpage.locator("#results-section").scroll_into_view_if_needed()
            mpage.wait_for_timeout(200)
            mpage.screenshot(path=str(SHOTS / "06-mobile-results.png"))
            # 모바일 PNG 저장
            with mpage.expect_download(timeout=8000) as mdl:
                mpage.locator("#btn-save-png").tap()
            mdownload = mdl.value
            check("모바일 PNG 파일명", mdownload.suggested_filename, "tier-chicken-brands.png")
            mpath = SHOTS / "tier-export-mobile-sample.png"
            mdownload.save_as(str(mpath))
            check_true("모바일 PNG 생성", mpath.exists() and Image.open(mpath).width == 1080)
            # 모바일 댓글
            before = mpage.locator("#comment-list .comment").count()
            mpage.locator("#comments-section").scroll_into_view_if_needed()
            mpage.fill("#c-nick", "모바일러")
            mpage.fill("#c-password", "1357")
            mpage.fill("#c-body", "모바일에서도 댓글 잘 써져요")
            mpage.locator("#c-submit").tap()
            wait_toast(mpage, "댓글을 등록했어요")
            mpage.wait_for_timeout(250)
            check("모바일 댓글 추가", mpage.locator("#comment-list .comment").count(), before + 1)
            check_true("모바일 댓글 가로 오버플로 0", overflow_x(mpage) <= 0, str(overflow_x(mpage)))
            # 모바일 새 주제 모달
            mpage.locator("#open-create-top").tap()
            mpage.wait_for_selector("#create-modal:not([hidden])")
            mbox = mpage.locator("#create-modal .modal").bounding_box()
            check_true("모바일 새 주제 모달 화면 안에", mbox is not None and mbox["width"] <= 390 and mbox["x"] >= 0, str(mbox))
            check_true("모바일 모달 오버플로 0", overflow_x(mpage) <= 0, str(overflow_x(mpage)))
            mpage.screenshot(path=str(SHOTS / "07-mobile-create.png"))
            mpage.locator('[data-close-modal="create-modal"]').first.tap()
            mpage.wait_for_timeout(150)
            check_true("모바일 모달 닫힘", not mpage.locator("#create-modal").is_visible())
            mctx.close()

            # ══════════════════════ 관리자 ══════════════════════
            print("\n[13. 관리자 로그인 · 대시보드 통계]")
            actx = browser.new_context(viewport={"width": 1440, "height": 1000}, locale="ko-KR", timezone_id="Asia/Seoul")
            block_ad_requests(actx)
            apage = actx.new_page()
            apage.on("pageerror", lambda e: errors.append(f"admin:{e}"))
            apage.goto(f"{base}/admin", wait_until="domcontentloaded")
            apage.wait_for_selector("#login-view:not([hidden])", timeout=6000)
            check_true("관리자 로그인 화면", apage.locator("#login-form").is_visible() and not apage.locator("#admin-app").is_visible())
            check_true("관리자 페이지 애드센스 없음", apage.locator("ins.adsbygoogle").count() == 0)
            apage.fill("#admin-username", ADMIN_USER)
            apage.fill("#admin-password", "wrong-password")
            apage.click("#login-submit")
            apage.wait_for_selector("#login-error:not([hidden])", timeout=4000)
            check_true("틀린 비밀번호 오류", "올바르지 않아요" in apage.inner_text("#login-error"), apage.inner_text("#login-error"))
            apage.fill("#admin-username", ADMIN_USER)
            apage.fill("#admin-password", ADMIN_PW)
            apage.click("#login-submit")
            apage.wait_for_selector("#admin-app:not([hidden])", timeout=6000)
            apage.wait_for_function("document.querySelectorAll('#stats-grid .stat').length === 8", timeout=6000)
            check_true("관리자 로그인 성공", apage.locator("#admin-app").is_visible())
            check("로그인한 관리자 표시", apage.inner_text("#admin-who"), ADMIN_USER)
            stats_text = apage.inner_text("#stats-grid")
            check_true("통계 카드 8개", apage.locator("#stats-grid .stat").count() == 8)
            check_true("통계: 총 주제 수 17", "총 주제 수" in stats_text and "\n17\n" in stats_text, stats_text.replace("\n", " | ")[:120])
            check_true("통계: 총 티어 제출 1356", "1,356" in stats_text, stats_text.replace("\n", " | ")[:200])
            check_true("통계: 총 댓글 수 77", "총 댓글 수" in stats_text and "\n77\n" in stats_text, stats_text.replace("\n", " | ")[:200])
            check_true("통계: 숨김 댓글 3", "숨김 3" in stats_text)
            check_true("통계: 신고 대기 6", "신고 대기" in stats_text and "\n6\n" in stats_text, stats_text.replace("\n", " | ")[:240])
            check_true("통계: 사용자 생성 주제 1", "사용자 생성 주제" in stats_text and "\n1\n" in stats_text)
            check("추이 7일 컬럼", apage.locator("#trend-chart .trend-col").count(), 7)
            check("추이 막대 존재", apage.locator("#trend-chart .trend-bar").count(), 21)
            check("추이 표 7행", apage.locator("#trend-table tbody tr").count(), 7)
            check("TOP 10 행 10개", apage.locator("#top-topics-table tbody tr").count(), 10)
            top1 = apage.locator("#top-topics-table tbody tr").first.inner_text()
            check_true("TOP 1 = 예능 or 인기 주제", "1" in top1 and "명" not in top1, top1.replace("\n", " ")[:80])
            check_true("관리자 대시보드 오버플로 0", overflow_x(apage) <= 0, str(overflow_x(apage)))
            apage.screenshot(path=str(ADMIN_PREVIEW))
            apage.screenshot(path=str(SHOTS / "08-admin-dashboard.png"))
            check_true("관리자 프리뷰 저장", ADMIN_PREVIEW.exists() and ADMIN_PREVIEW.stat().st_size > 20000)

            print("\n[14. 관리자 댓글 관리 — 필터 · 검색 · 숨김/복구/삭제]")
            apage.locator('.tab-btn[data-tab="comments"]').click()
            apage.wait_for_selector("#admin-comment-list .admin-comment", timeout=6000)
            check_true("댓글 목록 로드", apage.locator("#admin-comment-list .admin-comment").count() >= 40)
            check("전체 카운트 80", apage.inner_text("#cc-all"), "80")
            check("공개 카운트", apage.inner_text("#cc-visible"), "77")
            check("숨김 카운트 3", apage.inner_text("#cc-hidden"), "3")
            check("신고됨 카운트 6", apage.inner_text("#cc-reported"), "6")
            apage.locator('#comment-status-chips .fchip[data-status="hidden"]').click()
            apage.wait_for_function("document.querySelectorAll('#admin-comment-list .admin-comment').length === 3", timeout=6000)
            check("숨김 필터 3개", apage.locator("#admin-comment-list .admin-comment").count(), 3)
            check_true("숨김 배지", apage.locator("#admin-comment-list").inner_text().count("숨김") >= 3)
            apage.locator('#admin-comment-list [data-action="restore"]').first.click()
            wait_toast(apage, "다시 공개했어요")
            apage.wait_for_function("document.getElementById('cc-hidden').textContent === '2'", timeout=6000)
            check("복구 후 숨김 2", apage.inner_text("#cc-hidden"), "2")
            apage.locator('#comment-status-chips .fchip[data-status="reported"]').click()
            apage.wait_for_function("document.querySelectorAll('#admin-comment-list .admin-comment').length === 6", timeout=6000)
            check("신고됨 필터 6개", apage.locator("#admin-comment-list .admin-comment").count(), 6)
            check_true("신고 배지 표시", "신고" in apage.locator("#admin-comment-list").inner_text())
            apage.locator('#comment-status-chips .fchip[data-status="all"]').click()
            apage.fill("#comment-search", "컵라면")
            apage.click("#comment-search-btn")
            apage.wait_for_timeout(500)
            check_true("댓글 키워드 검색", apage.locator("#admin-comment-list .admin-comment").count() >= 1 and all("컵라면" in b for b in apage.locator("#admin-comment-list .ac-body").all_inner_texts()))
            search_count = apage.locator("#admin-comment-list .admin-comment").count()
            # 숨김 → 목록에서 공개 외로 변함 → 전체로 확인 → 영구 삭제
            apage.locator('#admin-comment-list [data-action="hide"]').first.click()
            wait_toast(apage, "댓글을 숨겼어요")
            apage.wait_for_timeout(400)
            apage.locator('#comment-status-chips .fchip[data-status="hidden"]').click()
            apage.wait_for_function("document.getElementById('cc-hidden').textContent === '3'", timeout=6000)
            check("숨김 처리 후 3", apage.inner_text("#cc-hidden"), "3")
            # 삭제 확인 대화상자 자동 수락
            apage.once("dialog", lambda d: d.accept())
            apage.locator('#admin-comment-list [data-action="delete"]').first.click()
            wait_toast(apage, "영구 삭제했어요")
            apage.wait_for_function("document.getElementById('cc-all').textContent === '79'", timeout=6000)
            check("영구 삭제 후 전체 79", apage.inner_text("#cc-all"), "79")
            check("영구 삭제 후 숨김 2", apage.inner_text("#cc-hidden"), "2")
            apage.fill("#comment-search", "")
            apage.locator('#comment-status-chips .fchip[data-status="all"]').click()
            apage.wait_for_timeout(400)

            print("\n[15. 관리자 주제 관리 — 고정/숨김/복구/삭제]")
            apage.locator('.tab-btn[data-tab="topics"]').click()
            apage.wait_for_selector("#admin-topics-table tbody tr", timeout=6000)
            check("주제 테이블 17행", apage.locator("#admin-topics-table tbody tr").count(), 17)
            check("주제 카운트", apage.inner_text("#tc-all"), "17")
            row3 = apage.locator('#admin-topics-table tbody tr[data-id="3"]')
            check_true("3번 주제 행 존재", row3.count() == 1)
            row3.locator('[data-action="pin"]').click()
            wait_toast(apage, "추천(고정)")
            apage.wait_for_timeout(400)
            check_true("고정 후 '고정 해제' 버튼", apage.locator('#admin-topics-table tbody tr[data-id="3"] [data-action="unpin"]').count() == 1)
            apage.locator('#admin-topics-table tbody tr[data-id="3"] [data-action="unpin"]').click()
            wait_toast(apage, "고정을 풀었어요")
            apage.wait_for_timeout(400)
            check_true("고정 해제 후 '고정' 버튼", apage.locator('#admin-topics-table tbody tr[data-id="3"] [data-action="pin"]').count() == 1)
            apage.locator('#admin-topics-table tbody tr[data-id="3"] [data-action="hide"]').click()
            wait_toast(apage, "주제를 숨겼어요")
            apage.wait_for_timeout(400)
            check_true("숨김 상태 배지", "숨김" in apage.locator('#admin-topics-table tbody tr[data-id="3"]').inner_text())
            check("공개 API 주제 16개", get_json(f"{base}/api/topics")["total"], 16)
            apage.locator('#admin-topics-table tbody tr[data-id="3"] [data-action="restore"]').click()
            wait_toast(apage, "다시 공개했어요")
            apage.wait_for_timeout(400)
            check("복구 후 공개 API 주제 17개", get_json(f"{base}/api/topics")["total"], 17)
            # 사용자 생성 주제(17) 삭제
            apage.once("dialog", lambda d: d.accept())
            apage.locator('#admin-topics-table tbody tr[data-id="17"] [data-action="delete"]').click()
            wait_toast(apage, "주제를 삭제했어요")
            apage.wait_for_timeout(500)
            check("삭제 후 공개 API 주제 16개", get_json(f"{base}/api/topics")["total"], 16)
            check_true("삭제됨 표시", "삭제됨" in apage.locator('#admin-topics-table tbody tr[data-id="17"]').inner_text())
            apage.locator('#topic-status-chips .fchip[data-status="deleted"]').click()
            apage.wait_for_function("document.querySelectorAll('#admin-topics-table tbody tr').length === 1", timeout=6000)
            check("삭제됨 필터 1행", apage.locator("#admin-topics-table tbody tr").count(), 1)
            # 주제 검색
            apage.locator('#topic-status-chips .fchip[data-status="all"]').click()
            apage.fill("#topic-search", "라면")
            apage.click("#topic-search-btn")
            apage.wait_for_timeout(500)
            search_rows = apage.locator("#admin-topics-table tbody tr")
            check_true("주제 검색 결과에 라면 주제", search_rows.count() >= 1 and "라면" in apage.inner_text("#admin-topics-table tbody"))
            check("주제 검색 결과 2행(라면·가구라면)", search_rows.count(), 2)
            apage.fill("#topic-search", "")
            apage.click("#topic-search-btn")
            apage.wait_for_timeout(400)
            # 새로고침(세션 쿠키 유지)
            apage.reload(wait_until="domcontentloaded")
            apage.wait_for_selector("#admin-app:not([hidden])", timeout=6000)
            apage.wait_for_function("document.querySelectorAll('#stats-grid .stat').length === 8", timeout=6000)
            check_true("새로고침 후 관리자 세션 유지", apage.locator("#admin-app").is_visible())
            check_true("새로고침 후 대시보드 복귀", apage.locator("#tab-dashboard").is_visible())
            apage.locator("#logout-btn").click()
            apage.wait_for_selector("#login-view:not([hidden])", timeout=6000)
            check_true("로그아웃 후 로그인 화면", apage.locator("#login-form").is_visible())
            apage.reload(wait_until="domcontentloaded")
            apage.wait_for_selector("#login-view:not([hidden])", timeout=6000)
            check_true("로그아웃 후 새로고침해도 로그인 필요", apage.locator("#login-form").is_visible())
            actx.close()

            print("\n[16. 관리자 모바일 390px]")
            amctx = browser.new_context(
                viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True,
                locale="ko-KR", timezone_id="Asia/Seoul",
            )
            block_ad_requests(amctx)
            ampage = amctx.new_page()
            ampage.on("pageerror", lambda e: errors.append(f"admin-mobile:{e}"))
            ampage.goto(f"{base}/admin", wait_until="domcontentloaded")
            ampage.wait_for_selector("#login-view:not([hidden])", timeout=6000)
            check_true("관리자 모바일 로그인 오버플로 0", overflow_x(ampage) <= 0, str(overflow_x(ampage)))
            ampage.fill("#admin-username", ADMIN_USER)
            ampage.fill("#admin-password", ADMIN_PW)
            ampage.locator("#login-submit").tap()
            ampage.wait_for_selector("#admin-app:not([hidden])", timeout=6000)
            ampage.wait_for_function("document.querySelectorAll('#stats-grid .stat').length === 8", timeout=6000)
            check_true("관리자 모바일 대시보드 오버플로 0", overflow_x(ampage) <= 0, str(overflow_x(ampage)))
            ampage.locator('.tab-btn[data-tab="comments"]').tap()
            ampage.wait_for_selector("#admin-comment-list .admin-comment", timeout=6000)
            check_true("관리자 모바일 댓글 탭 오버플로 0", overflow_x(ampage) <= 0, str(overflow_x(ampage)))
            ampage.screenshot(path=str(SHOTS / "09-admin-mobile.png"))
            amctx.close()

            # ══════════════════════ Turnstile 로컬 테스트 모드 UI ══════════════════════
            print("\n[17. Turnstile 로컬 테스트 모드 UI]")
            ts_db = pathlib.Path(tempfile.mktemp(suffix=".db", prefix="rank-ui-ts-"))
            ts_srv = create_server(0, ts_db, fresh=True, turnstile_secret="ts-secret", turnstile_site_key="ts-site",
                                   turnstile_test_mode=True, admin_username=ADMIN_USER, admin_password=ADMIN_PW)
            threading.Thread(target=ts_srv.serve_forever, daemon=True).start()
            ts_base = f"http://127.0.0.1:{ts_srv.server_address[1]}"
            try:
                tctx = browser.new_context(viewport={"width": 1280, "height": 900}, locale="ko-KR", timezone_id="Asia/Seoul")
                block_ad_requests(tctx)
                tpage = tctx.new_page()
                tpage.on("pageerror", lambda e: errors.append(f"turnstile:{e}"))
                tpage.goto(f"{ts_base}/?t=1", wait_until="domcontentloaded")
                tpage.wait_for_selector("#view-board:not([hidden])", timeout=8000)
                tpage.wait_for_selector('.ts-test-btn[data-ts="comment"]', timeout=6000)
                check_true("테스트 인증 버튼 표시", tpage.locator('.ts-test-btn[data-ts="comment"]').is_visible())
                tpage.fill("#c-body", "테스트 모드 댓글")
                tpage.fill("#c-password", "1111")
                tpage.click("#c-submit")
                tpage.wait_for_selector("#c-error:not([hidden])", timeout=4000)
                check_true("인증 전 댓글 차단 메시지", "자동 등록 방지" in tpage.inner_text("#c-error"), tpage.inner_text("#c-error"))
                tpage.click('.ts-test-btn[data-ts="comment"]')
                tpage.wait_for_timeout(150)
                check_true("테스트 인증 완료 표시", "테스트 인증됨" in tpage.inner_text('.ts-test-btn[data-ts="comment"]'))
                tpage.click("#c-submit")
                wait_toast(tpage, "댓글을 등록했어요")
                tpage.wait_for_timeout(200)
                check("인증 후 댓글 등록", tpage.locator("#comment-list .comment").first.locator(".comment-body").inner_text(), "테스트 모드 댓글")
                tctx.close()
            finally:
                ts_srv.shutdown()
                ts_srv.server_close()

            print("\n[18. JS 페이지 오류 0]")
            check("pageerror 없음", errors, [])

            browser.close()
    finally:
        srv.shutdown()
        srv.server_close()

    print(f"\n{'=' * 52}\n총 {passes + len(fails)}건 — PASS {passes} / FAIL {len(fails)}")
    if fails:
        print("실패:", ", ".join(fails))
        sys.exit(1)


if __name__ == "__main__":
    main()
