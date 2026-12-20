#!/usr/bin/env python3
"""🏆 티어메이커 — 영어 정적 페이지(public/en/index.html) 생성기.

public/index.html(한국어 기본 마크업 + data-i18n 속성)과 public/i18n.js(ko/en/server 사전)를 읽어
public/en/index.html 을 만든다. Cloudflare Pages의 /en/ 경로가 JS 없이도 영어 메타·본문을 제공하고,
app.js는 /en 경로를 감지해 영어로 동작한다.

실행:
    python3 tools/build_en.py
"""
from __future__ import annotations

import html
import json
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parent.parent
PUBLIC = ROOT / "public"
INDEX = PUBLIC / "index.html"
I18N = PUBLIC / "i18n.js"
OUT = PUBLIC / "en" / "index.html"


def load_i18n():
    src = I18N.read_text(encoding="utf-8")
    start = src.index("window.RANK_I18N = ") + len("window.RANK_I18N = ")
    end = src.rindex("}")
    return json.loads(src[start:end + 1])


def en_ld_json(en):
    def q(k):
        return en[k]

    return {
        "@context": "https://schema.org",
        "@graph": [
            {
                "@type": "WebApplication",
                "@id": "https://rank.1yeol.com/en/#app",
                "name": "TierMaker — Live tier list maker",
                "url": "https://rank.1yeol.com/en/",
                "applicationCategory": "EntertainmentApplication",
                "applicationSubCategory": "Tier list maker & voting community",
                "operatingSystem": "Web",
                "inLanguage": "en",
                "browserRequirements": "JavaScript-enabled browser",
                "description": "A free tier list maker: arrange items from S to D for topics like chicken brands, convenience-store snacks, ramen, cafes, OTT services, and 2026 variety shows, then submit to compare with the community average tier item by item. Save your tier list as a PNG image or share it by link.",
                "offers": {"@type": "Offer", "price": "0", "priceCurrency": "USD"},
                "featureList": [
                    "Drag and drop on desktop; tap a card on mobile to place it in S/A/B/C/D in one touch",
                    "Instant tier list image (PNG) download and link sharing",
                    "Community average tier and your pick comparison revealed right after submitting",
                    "16 seed topics plus create your own topic (auto-fetch items from Naver/YouTube search)",
                    "One-line comments, self-delete with a 4-digit password, reports, Turnstile spam protection",
                    "Three AdSense slots (top, in-article, bottom) and mobile optimization",
                ],
            },
            {
                "@type": "FAQPage",
                "@id": "https://rank.1yeol.com/en/#faq",
                "mainEntity": [
                    {
                        "@type": "Question",
                        "name": q("faq.q1"),
                        "acceptedAnswer": {"@type": "Answer", "text": q("faq.a1")},
                    },
                    {
                        "@type": "Question",
                        "name": q("faq.q2"),
                        "acceptedAnswer": {"@type": "Answer", "text": q("faq.a2")},
                    },
                    {
                        "@type": "Question",
                        "name": q("faq.q3"),
                        "acceptedAnswer": {"@type": "Answer", "text": q("faq.a3")},
                    },
                    {
                        "@type": "Question",
                        "name": q("faq.q4"),
                        "acceptedAnswer": {"@type": "Answer", "text": q("faq.a4")},
                    },
                    {
                        "@type": "Question",
                        "name": q("faq.q5"),
                        "acceptedAnswer": {"@type": "Answer", "text": q("faq.a5")},
                    },
                    {
                        "@type": "Question",
                        "name": q("faq.q6"),
                        "acceptedAnswer": {"@type": "Answer", "text": q("faq.a6")},
                    },
                ],
            },
        ],
    }


def attr_escape(value: str) -> str:
    return html.escape(value, quote=True).replace("&#x27;", "&#39;")


def replace_attr(tag: str, attr: str, value: str) -> str:
    pattern = re.compile(r'(\b' + re.escape(attr) + r'=")[^"]*(")')
    if not pattern.search(tag):
        raise SystemExit(f"속성 {attr} 없음: {tag[:140]}")
    return pattern.sub(lambda m: m.group(1) + attr_escape(value) + m.group(2), tag, count=1)


def translate_body(src: str, en: dict) -> str:
    # 1) data-i18n-html 요소 (내부 마크업 유지, 통째로 교체)
    def html_repl(m):
        tag, attrs, key, _inner = m.group(1), m.group(2), m.group(3), m.group(4)
        if key not in en:
            raise SystemExit(f"i18n 키 없음: {key}")
        return f"<{tag}{attrs}>{en[key]}</{tag}>"

    src = re.sub(r'<([a-zA-Z0-9]+)([^>]*\bdata-i18n-html="([^"]+)"[^>]*)>(.*?)</\1>', html_repl, src, flags=re.S)

    # 2) data-i18n 요소 (텍스트 전용)
    def text_repl(m):
        tag, attrs, key, inner = m.group(1), m.group(2), m.group(3), m.group(4)
        if "<" in inner:
            raise SystemExit(f"data-i18n 요소 안에 중첩 태그: {tag} {key}")
        if key not in en:
            raise SystemExit(f"i18n 키 없음: {key}")
        return f"<{tag}{attrs}>{html.escape(en[key], quote=False)}</{tag}>"

    src = re.sub(r'<([a-zA-Z0-9]+)([^>]*\bdata-i18n="([^"]+)"[^>]*)>(.*?)</\1>', text_repl, src, flags=re.S)

    # 3) data-i18n-placeholder / data-i18n-aria-label 속성
    def attr_repl(attr_name: str, data_name: str):
        def repl(m):
            tag = m.group(0)
            key = m.group(1)
            if key not in en:
                raise SystemExit(f"i18n 키 없음: {key}")
            return replace_attr(tag, attr_name, en[key])

        return re.sub(r'<[a-zA-Z0-9]+[^>]*\b' + data_name + r'="([^"]+)"[^>]*>', repl, src)

    src = attr_repl("placeholder", "data-i18n-placeholder")
    src = attr_repl("aria-label", "data-i18n-aria-label")
    return src


def main():
    data = load_i18n()
    en = data["en"]
    src = INDEX.read_text(encoding="utf-8")

    # ── head ──
    src = src.replace('<html lang="ko">', '<html lang="en">', 1)
    src = re.sub(r"<title>.*?</title>", lambda m: f"<title>{en['doc.titleHome']}</title>", src, count=1, flags=re.S)
    src = re.sub(
        r'<meta name="description" content="[^"]*">',
        f'<meta name="description" content="{attr_escape(en["meta.desc"])}">',
        src, count=1,
    )
    src = re.sub(
        r'<meta name="keywords" content="[^"]*">',
        f'<meta name="keywords" content="{attr_escape(en["meta.keywords"])}">',
        src, count=1,
    )
    src = src.replace('<link rel="canonical" href="https://rank.1yeol.com/">', '<link rel="canonical" href="https://rank.1yeol.com/en/">', 1)
    src = src.replace('<meta property="og:locale" content="ko_KR">', f'<meta property="og:locale" content="{en["meta.ogLocale"]}">', 1)
    src = src.replace('<meta property="og:site_name" content="티어메이커">', f'<meta property="og:site_name" content="{attr_escape(en["meta.siteName"])}">', 1)
    src = re.sub(
        r'<meta property="og:title" content="[^"]*">',
        f'<meta property="og:title" content="{attr_escape(en["meta.ogTitle"])}">',
        src, count=1,
    )
    src = re.sub(
        r'<meta property="og:description" content="[^"]*">',
        f'<meta property="og:description" content="{attr_escape(en["meta.ogDescription"])}">',
        src, count=1,
    )
    src = src.replace('<meta property="og:url" content="https://rank.1yeol.com/">', '<meta property="og:url" content="https://rank.1yeol.com/en/">', 1)
    src = re.sub(
        r'<meta property="og:image:alt" content="[^"]*">',
        f'<meta property="og:image:alt" content="{attr_escape(en["meta.ogImageAlt"])}">',
        src, count=1,
    )
    src = re.sub(
        r'<meta name="twitter:title" content="[^"]*">',
        f'<meta name="twitter:title" content="{attr_escape(en["meta.ogTitle"])}">',
        src, count=1,
    )
    src = re.sub(
        r'<meta name="twitter:description" content="[^"]*">',
        f'<meta name="twitter:description" content="{attr_escape(en["meta.twitterDesc"])}">',
        src, count=1,
    )
    ld = en_ld_json(en)
    ld_text = json.dumps(ld, ensure_ascii=False, indent=2)
    src = re.sub(
        r'<script type="application/ld\+json">.*?</script>',
        lambda m: '<script type="application/ld+json">\n' + ld_text + '\n</script>',
        src, count=1, flags=re.S,
    )

    # ── 경로/링크 ──
    src = src.replace('href="style.css?v=20261220a"', 'href="/style.css?v=20261220a"', 1)
    src = src.replace('<script src="i18n.js?v=20261220a" defer></script>', '<script src="/i18n.js?v=20261220a" defer></script>', 1)
    src = src.replace('<script src="app.js?v=20261220a" defer></script>', '<script src="/app.js?v=20261220a" defer></script>', 1)
    src = src.replace('<a class="brand" href="/" data-nav="home"', '<a class="brand" href="/en/" data-nav="home"', 1)
    src = src.replace('<a href="/privacy.html" id="footer-privacy"', '<a href="/en/privacy.html" id="footer-privacy"', 1)
    src = src.replace(
        '<button type="button" class="lang-btn is-active" data-lang="ko" aria-pressed="true" lang="ko">KR</button>',
        '<button type="button" class="lang-btn" data-lang="ko" aria-pressed="false" lang="ko">KR</button>',
        1,
    )
    src = src.replace(
        '<button type="button" class="lang-btn" data-lang="en" aria-pressed="false" lang="en">EN</button>',
        '<button type="button" class="lang-btn is-active" data-lang="en" aria-pressed="true" lang="en">EN</button>',
        1,
    )

    # ── 본문 번역 ──
    src = translate_body(src, en)

    src = src.replace(
        "<!doctype html>\n",
        "<!doctype html>\n<!-- 영어 정적 페이지 — tools/build_en.py 가 public/index.html + public/i18n.js 로 생성 -->\n",
        1,
    )

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(src, encoding="utf-8")
    # 남은 한국어 표시 문자열 점검(데이터 예시/코드 주석 제외)
    leftovers = [
        line.strip() for line in src.splitlines()
        if re.search(r"[가-힣]", line) and "<!--" not in line and "애드센스" not in line and "디스플레이" not in line
    ]
    print(f"wrote {OUT} ({len(src):,} chars)")
    if leftovers:
        print("한국어가 남은 줄:")
        for line in leftovers:
            print("  -", line[:160])


if __name__ == "__main__":
    main()
