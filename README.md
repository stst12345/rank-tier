# 🏆 한국형 실시간 티어 메이커 (`rank.1yeol.com`)

> 드래그 한 번, 탭 한 번. 내 취향을 S부터 D까지.
> 한국인 취향 주제로 티어표를 만들고, 제출하면 **전체 사용자 평균 티어**와 항목별로 비교되고, **PNG 이미지로 저장·공유**까지 되는 무료 티어 메이커.

- 작업 위치: `work/rank-tier/`
- 예정 주소: **https://rank.1yeol.com**
- 스택: 정적 프론트엔드 + **Cloudflare Pages Functions(Workers API)** + **Cloudflare D1(SQLite)** + **Cloudflare Turnstile** + Google AdSense(placeholder 3슬롯) + 무료 검색 API(네이버 이미지·YouTube 캐시)
- 서버비: **0원** (Cloudflare 무료 티어 전제)
- **현재 상태: 라이브 배포 완료 (2026-12-18) · 다국어 EN/KR 적용 라이브 (2026-12-20)** — https://rank.1yeol.com · https://rank.1yeol.com/en/ (Cloudflare Pages `rank-tier`·D1 `rank-tier-db`·Turnstile·애드센스 3슬롯·서치콘솔 등록). 운영 기록은 `work/deploy-log-2026-12-18-rank-tier.md`, 다국어 배포 커밋 `57e98a2`.

---

## 1. 핵심 기능

| 요구사항 | 구현 내용 |
|---|---|
| 한국형 티어 메이커 (PC 드래그 + 모바일 원터치) | S/A/B/C/D 등급 행 + 미배치 풀. PC는 HTML5 드래그 앤 드롭(카드→행, 행→행 이동), 모바일은 카드 탭 → 하단 고정 등급 바의 S/A/B/C/D 원터치 배치·미배치로 해제. 클릭/키보드(Enter·Space)로도 같은 등급 바 동작 |
| 티어표 PNG 저장 | `buildTierCanvas()`가 브라우저 `<canvas>`에 제목·S~D 행·항목 칩·워터마크 `rank.1yeol.com`을 그려 `toBlob` → `tier-<slug>.png` 즉시 다운로드. 서버 비용 0원, 이미지가 서버로 전송되지 않음 |
| 제출 시 실시간 전체 평균 공개 | `POST /api/topics/:id/submit` → D1 `tier_votes`에 항목별 S=5/A=4/B=3/C=2/D=1 누적(항목·참여자 UNIQUE, 재제출 시 upsert). 응답으로 항목별 평균 등급·평균 티어·분포·내 선택·차이(▲▼)와 내 평균/전체 평균 비교를 바로 표시. 제출 전에는 평균이 잠겨 있음(`locked:true`) |
| 공유 | `링크 복사`(navigator.clipboard + execCommand 폴백) + `공유`(navigator.share 웹 공유 API, 미지원/실패 시 링크 복사 폴백). 공유 링크 `/t/:id`는 주제별 OG 메타를 담은 페이지로 리다이렉트(`functions/t/[id].js`) |
| 무료 검색 API + 트래픽 방어 | `/api/search-items?q=&source=auto\|naver\|youtube` — 키는 Functions 환경변수에만. `search_cache`에 7일 캐시(동일 검색어 재호출 차단), `api_usage`로 일일 호출 한도(기본 네이버 800·유튜브 50, env 조정) 초과 시 캐시(stale)→사이트 기존 항목→직접 입력 안내 순으로 안전 폴백. 실패해도 200 `ok:true` + 안내 |
| 초기 씨앗 주제 16개 | 편의점 야식·치킨 브랜드·프랜차이즈 버거·카페 프랜차이즈·라면·아이스크림·OTT 플랫폼·가성비 생활가전·2026 예능 프로그램·한국 영화 레전드·과자·배달 음식·찌개·겨울 간식·K-드라마 명작·국내 여행지. 항목 155개, 티어 제출 1,354건, 항목 점수 13,085개, 댓글 79개(숨김 3), 신고 5건 |
| 댓글 & 스팸 방어 | 한줄 댓글 + 닉네임(선택) + 4자리 숫자 비밀번호(salt+SHA-256 해시 저장, 원문 미저장) 본인 삭제·신고. Turnstile(로컬 테스트 모드 `local-test-pass` 지원), 금칙어·링크 필터, 허니팟 2개, 1분 3개 제한, 신고 중복 409 |
| `/admin` 관리자 | `ADMIN_USERNAME`+`ADMIN_PASSWORD` + HMAC 서명 HttpOnly·SameSite=Strict 쿠키(12시간). 통계(총 주제·총 제출·총 항목 점수·총 댓글·오늘 제출/댓글·최근 7일 추이·인기 주제 TOP 10·숨김/신고 대기), 댓글 관리(최신 목록·키워드/주제/상태 검색·숨김/복구/영구 삭제), 주제 관리(고정/숨김/복구/삭제) |
| 수익화 3슬롯 placeholder | 상단 디스플레이 `TOP_SLOT=0000000001`(홈 히어로 아래), 중간 인아티클 `MID_SLOT=0000000002`(결과와 댓글 사이), 하단 멀티플렉스 `BOTTOM_SLOT=0000000003`(홈 하단). `adsense.enabled:false`이며 `app.js` `cfgSlotEnabled()` 가드로 광고 요청을 보내지 않고 점선 placeholder만 표시. DOM 흐름상 버튼·필터·드래그 영역과 겹치지 않음(테스트 검증) |
| SEO | `<h1>` 1개, title/description/keywords/canonical/OG/Twitter, JSON-LD `WebApplication`+`FAQPage`(FAQ 6문항), `robots.txt`(`/admin`·`/api/` 차단), `sitemap.xml` 4 URL(hreflang 포함, `/t/` 리디렉션 제외), `ads.txt`, `privacy.html`, `og-image.png`(1200×630) |
| 다국어(EN/KR) · 글로벌 SEO | 헤더 우측 상단 `KR / EN` 토글. 언어 우선순위: ① URL `?lang=en|ko` 또는 `/en`·`/en/` 경로 ② `localStorage`(`rank_lang`) ③ `navigator.language`(ko* → ko, 그 외 en). 토글 클릭 시 전체 UI·`<html lang>`·`document.title`·`<meta description>`·OG/Twitter·canonical(`/` ↔ `/en/`)이 즉시 전환되고 주소도 `/?…` ↔ `/en/?…`(replaceState)로 바뀌며 `localStorage`에 저장. 모든 UI 크롬(내비·칩·보드 안내·PNG 저장·결과 비교·댓글·신고/삭제 모달·빈/오류/완료 메시지·푸터) 번역 + API 서버 메시지·검색 안내도 영어 대응(`i18n.js` `server` 사전). `public/en/index.html`은 `tools/build_en.py`가 `index.html`+`i18n.js`로 생성하는 정적 영어 페이지(`lang=en`, 영어 메타·JSON-LD·본문, canonical `/en/`), `public/en/privacy.html` 영어 개인정보처리방침. `index.html`/`en/index.html`·`privacy.html`에 `<link rel="alternate" hreflang="ko|en|x-default">`, `sitemap.xml`에 `xhtml:link` hreflang 반영. 공유 페이지 `/t/:id?lang=en`은 `/?t=id&lang=en`으로 언어를 전달 |

---

## 2. 파일 구성

```
work/rank-tier/
├─ public/                       # Cloudflare Pages 정적 출력
│  ├─ index.html                 # 홈·티어표·결과·댓글·모달·FAQ·JSON-LD·애드센스 3슬롯 placeholder (한국어 기본 + data-i18n)
│  ├─ i18n.js                    # ko/en UI 문자열 사전 + API 서버 메시지 영어 대응표
│  ├─ en/index.html              # 영어 정적 페이지(tools/build_en.py 생성, /en/ 경로)
│  ├─ en/privacy.html            # 영어 개인정보처리방침
│  ├─ style.css                  # 반응형 디자인(데스크톱 1440 / 모바일 390) + KR/EN 토글
│  ├─ app.js                     # 의존성 0 프론트엔드(드래그·원터치·캔버스 PNG·공유·댓글·새 주제·다국어 전환)
│  ├─ privacy.html               # 개인정보처리방침(AdSense·Turnstile·D1·네이버 API 고지)
│  ├─ admin.html / admin.css / admin.js   # /admin (noindex, 애드센스 없음)
│  ├─ robots.txt / sitemap.xml / ads.txt / _headers / og-image.png
├─ functions/
│  ├─ api/[[path]].js            # Pages Functions API 전체(D1·Turnstile·검색 캐시·관리자)
│  └─ t/[id].js                  # /t/:id 주제별 공유 카드 OG 메타 + /?t=id 이동
├─ schema.sql                    # D1/SQLite 스키마(9개 테이블)
├─ seed.sql                      # 씨앗 16주제·155항목·1354제출·13085점수·79댓글·5신고
├─ local_server.py               # 로컬 SQLite D1 에뮬레이션 + 동일 API 계약 서버
├─ tools/build_seed.py           # seed.sql 생성기(결정적 난수)
├─ tools/make_og.py              # og-image.png 생성기
├─ tools/build_en.py             # public/en/index.html 영어 정적 페이지 생성기
├─ tests/test_api.py             # 로컬 API 왕복 테스트 348건
├─ tests/test_functions_js.py    # Functions JS 문법·헬퍼·패리티·다국어 정적 검사 239건 (QuickJS)
├─ tests/test_ui.py              # Playwright Chromium UI 종단 테스트 307건 + 스크린샷(EN 포함)
├─ docs/seed-research.md         # 씨앗 구성·무료 API 키 동작 확인 메모
├─ screenshots/                  # UI 테스트 스크린샷(01~09, PNG 내보내기 샘플)
├─ wrangler.toml                 # Pages + D1 바인딩(database_id 교체 필요)
└─ README.md
```

대표 스크린샷:
- `attachments/2026-12-18/rank-tier-preview.png` — 제출 직후 전체 평균 티어표 + 내 선택 비교(데스크톱 1440)
- `attachments/2026-12-18/rank-admin-preview.png` — 관리자 통계 대시보드
- 보조: `work/rank-tier/screenshots/01-home-desktop.png`, `02-board-desktop.png`, `03-results-desktop.png`, `04-mobile-home.png`, `05-mobile-board.png`, `05b-mobile-gradebar.png`, `06-mobile-results.png`, `07-mobile-create.png`, `08-admin-dashboard.png`, `09-admin-mobile.png`, `tier-export-sample.png`(PNG 내보내기 실물 1080×882), `tier-export-mobile-sample.png`

---

## 3. 로컬 실행 · 테스트

```bash
cd work/rank-tier

# 1) 로컬 서버(관리자 계정 포함, SQLite D1 에뮬레이션) → http://127.0.0.1:8789
ADMIN_USERNAME=fly9496 ADMIN_PASSWORD=local-admin-test-pw python3 local_server.py --port 8789 --fresh

# 2) API 왕복 테스트
python3 tests/test_api.py

# 3) Functions JS 정적·헬퍼 테스트
python3 tests/test_functions_js.py

# 4) 실제 Chromium UI 테스트 + 프리뷰 스크린샷
LD_LIBRARY_PATH=/workspace/.libs/usr/lib/x86_64-linux-gnu python3 tests/test_ui.py
```

### 검증 결과 (2026-12-20 — 다국어 EN/KR 적용 후)

> 영어 정적 페이지를 고친 경우 `python3 tools/build_en.py`로 `public/en/index.html`을 다시 생성한다.

| 테스트 | 결과 | 범위 |
|---|---:|---|
| `tests/test_api.py` | **348 / 348 PASS** | health/config, 씨앗 16주제·필터·정렬·검색, 상세 잠금, 제출·재제출(upsert)·평균·분포·비교, 댓글 검증·금칙어·링크·허니팟·1분 3개 제한, 비밀번호 해시·본인 삭제, 신고·중복, 새 주제 생성 검증·rate 5/시간, 항목 검색 캐시·일일 한도·stale·폴백(목 네이버/유튜브), 정적/SEO/공유 페이지(hreflang·`/en/`·`/en/privacy.html`·`/t/1?lang=en`), 관리자 인증(쿠키 변조·미설정 503)·대시보드·댓글/주제 관리, Turnstile 테스트 모드·siteverify 목, DB 제약 |
| `tests/test_functions_js.py` | **239 / 239 PASS** | QuickJS JS 문법 4파일, 헬퍼, JS↔Python 라우트·메시지·상수 패리티, HTML/CSS 요건, 관리자 보안 패리티, 스키마·씨앗 수량, 클라이언트 API 키 부재, **다국어 사전 ko/en 키 일치·`t()`/`data-i18n` 키 전부 존재·영문 정적 페이지 표시문 한국어 0·hreflang/토글 요건** |
| `tests/test_ui.py` | **307 / 307 PASS** | 데스크톱 1440: SEO·광고 placeholder·광고 요청 0·필터/정렬/검색·드래그·클릭 등급 바·제출·평균 비교·PNG 다운로드·공유·새로고침 유지·댓글/삭제/신고·새 주제·모바일 390px·관리자·Turnstile·**다국어 EN/KR(자동 감지, 토글 즉시 전환, `html lang`/제목/설명/OG/canonical, localStorage, URL `/en/`↔`/`, 새로고침 유지, `?lang=`·`/en/` 우선순위, 서버 메시지 영어, EN 모바일 390px)**·pageerror 0 |

> 검증 범위: 위 테스트는 `local_server.py`(SQLite D1 에뮬레이션, 응답 계약 동일) + QuickJS 정적 검사 + 실제 Chromium에서 수행했다. Pages Functions JS 자체는 Cloudflare에서 실행되지 않았으므로(D1·Turnstile 실연동은 배포 시) JS↔Python 패리티 검사로 계약 일치를 확인했다. 무료 검색 API는 로컬 서버로 **실제 네이버 이미지 검색 호출 1회 + 캐시 확인**을 수행했다(아래 5절).

---

## 4. DB 스키마 (`schema.sql`)

| 테이블 | 역할 | 주요 제약 |
|---|---|---|
| `topics` | 주제 | `status IN (active, hidden, deleted)`, `category IN (food, culture, living, travel, etc)`, `is_pinned`, `is_seed`, `slug UNIQUE` |
| `items` | 주제 항목 | `UNIQUE(topic_id, name)`, `sort_order` |
| `tier_submissions` | 참여자 1회 제출 | `UNIQUE(topic_id, voter_key)` — 재제출 시 `updated_at` 갱신 |
| `tier_votes` | 항목별 등급 점수 | `grade INTEGER CHECK (grade BETWEEN 1 AND 5)`, `UNIQUE(item_id, voter_key)` — upsert |
| `comments` | 한줄 댓글 | `is_hidden`, `password_hash`/`password_salt`(SHA-256+salt) |
| `reports` | 댓글 신고 | `reason IN (spam, abuse, sexual, other)`, `status IN (open, resolved)`, `UNIQUE(comment_id, reporter_key)` |
| `search_cache` | 외부 검색 캐시 | `query_key PK` (`<source>:<소문자 검색어>`), `expires_at` 7일 |
| `api_usage` | 외부 API 일일 호출 수 | `PK(day, source)`, `day`=KST YYYY-MM-DD |
| `rate_events` | 연속 등록 제한 | `(client_key, action, created_at)` — `client_key`=SHA-256(IP+참여키) 앞 32자 |

- 주제 생성 5회/시간, 제출 30회/10분, 댓글 3회/1분, 신고 5회/10분.
- 씨앗 댓글은 `password_hash='seed-account-disabled'`라 공개 삭제 불가(관리자만 숨김/삭제).

### API 계약 (`/api/*`)

| METHOD | PATH | 설명 |
|---|---|---|
| GET | `/api/health` · `/api/config` | 상태, 카테고리/티어/광고 placeholder/Turnstile 공개키/검색 설정(키 노출 없음) |
| GET | `/api/topics?category=&sort=popular\|new&q=&limit=` | 공개 주제 목록(평균 티어는 목록에서 비공개, 참여·댓글·미리보기 항목 포함) |
| GET | `/api/topics/:id\|:slug` | 상세 + 항목. `X-Voter-Id`가 제출한 적 있으면 평균·분포·내 선택·차이 공개, 아니면 `locked:true` |
| POST | `/api/topics` | 새 주제 생성(Turnstile·허니팟·rate·금칙어·항목 4~16) → 201 |
| POST | `/api/topics/:id/submit` | 티어 제출/재제출 `{grades:[{itemId,grade}]}` 또는 `{grades:{"1":"S"}}`. 모든 항목 필수 |
| GET/POST | `/api/topics/:id/comments` | 댓글 목록 / 작성 `{body, nickname?, password, turnstileToken?, website?}` |
| POST | `/api/comments/:id/verify\|delete\|report` | 비밀번호 확인(200/403) / 본인 삭제 / 신고 |
| GET | `/api/search-items?q=&source=auto\|naver\|youtube` | 항목·이미지 자동 검색(캐시·한도·폴백, 항상 200 `ok:true`) |
| POST | `/api/admin/login` · `/api/admin/logout` | 로그인(쿠키 `rank_admin`) / 로그아웃 |
| GET | `/api/admin/me` · `/overview` · `/comments` · `/topics` | 세션 확인 · 통계 · 댓글 관리 · 주제 관리 |
| POST/DELETE | `/api/admin/comments/:id/hide\|restore`, `DELETE /api/admin/comments/:id` | 댓글 숨김/복구/영구 삭제 |
| POST/DELETE | `/api/admin/topics/:id/pin\|unpin\|hide\|restore`, `DELETE /api/admin/topics/:id` | 주제 고정/해제·숨김/복구·소프트 삭제 |

공통: JSON, `X-Voter-Id`(익명 참여 키 `[A-Za-z0-9_-]{8,64}`), 오류 `{ok:false, error, message, fields?}`.
HTTP 400 검증/금칙어/Turnstile, 401 미로그인·자격 오류, 403 비밀번호 불일치, 404 없음, 409 중복/삭제됨, 429 rate, 503 관리자 미설정.

---

## 5. 무료 API · 트래픽 방어 상세

- **키 위치**: `NAVER_CLIENT_ID`, `NAVER_CLIENT_SECRET`, `YOUTUBE_API_KEY`는 Cloudflare Pages production secret(로컬은 env/인자)으로만. `/api/config`는 `naverConfigured`·`youtubeConfigured` 불리언만 노출. 정적 파일·저장소에 키 없음(테스트 검증).
- **네이버**: `/v1/search/image.json?query=&display=12&sort=sim` (쇼핑 검색은 2026-07-31 종료 → 미사용). 제목의 `<b>` 태그·엔티티 정리, ` - 사이트명` 컷, 40자 제한, 중복 제거. 2026-12-18 실호출로 12건 수신·2번째 호출 캐시 확인.
- **유튜브**: `youtube/v3/search?part=snippet&type=video&q=&maxResults=12&regionCode=KR&relevanceLanguage=ko`. 현재 문서의 키는 403 `PERMISSION_DENIED`(프로젝트에서 YouTube Data API v3 미허용) → 실패 시 네이버/캐시/사이트 항목으로 자동 폴백.
- **캐시**: `search_cache` 7일 TTL. 같은 검색어(대소문자 무시)는 API 호출 0회.
- **일일 한도**: `api_usage(day, source)` — 기본 네이버 800회/일, 유튜브 50회/일(`NAVER_DAILY_LIMIT`, `YOUTUBE_DAILY_LIMIT`). 초과 시 같은 검색어의 만료 캐시(stale) → 사이트 기존 항목 LIKE → "직접 입력해 주세요" 안내.
- **Turnstile**: `TURNSTILE_SECRET_KEY`가 있으면 댓글·새 주제 작성에 필수(없으면 자동 비활성). `TURNSTILE_TEST_MODE=1`이면 `local-test-pass` 토큰으로 로컬 UI 테스트 가능.

---

## 6. 배포 체크리스트 (2026-12-18 완료 — `work/deploy-log-2026-12-18-rank-tier.md`)

1. GitHub `stst12345/rank-tier` 공개 저장소 생성·푸시 → Cloudflare Pages 프로젝트 `rank-tier` 연결(빌드 없음, 출력 `public`, D1 바인딩 `DB`).
2. `wrangler d1 create rank-tier-db` → `wrangler.toml`의 `database_id` 교체 → `schema.sql` → `seed.sql` 원격 적용.
3. `rank.1yeol.com` 전용 Turnstile 위젯 발급 → `[vars] TURNSTILE_SITE_KEY` + secret `TURNSTILE_SECRET_KEY`.
4. Pages production secrets: `ADMIN_PASSWORD`(8자 이상), `NAVER_CLIENT_ID`, `NAVER_CLIENT_SECRET`, `YOUTUBE_API_KEY`. (`ADMIN_USERNAME=fly9496`은 `wrangler.toml [vars]`)
5. 커스텀 도메인 `rank.1yeol.com` 연결 → 애드센스 슬롯 3개 발급 → `public/index.html`의 `window.RANK_CONFIG.adsense`와 `functions/api/[[path]].js` `/api/config`의 placeholder 슬롯을 실슬롯으로 교체하고 `enabled:true` → 라이브 HTTP 200·SSL·광고 송출 확인.
6. Search Console `sc-domain:1yeol.com`에 `https://rank.1yeol.com/sitemap.xml` 제출·핵심 URL 색인 요청. 사이트 소개 글(1포스팅 1웹사이트)은 라이브 뒤 작성.
7. (선택) `YOUTUBE_API_KEY`가 403이면 Google Cloud에서 YouTube Data API v3 사용 설정 또는 키 제한 해제 확인. / 새 사용자 주제의 `/t/:id`는 동적이므로 sitemap을 Functions로 동적 생성하면 색인이 빨라진다.
