#!/usr/bin/env python3
"""og-image.png (1200x630) — 티어메이커 공유 카드 대표 이미지."""
import pathlib
from PIL import Image, ImageDraw, ImageFont

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "public" / "og-image.png"
FONT = "/usr/share/fonts/pickle-hwp/NotoSansCJKkr-Regular.ttf"

W, H = 1200, 630
BG = "#FFF7E8"
INK = "#1B1A17"
YELLOW = "#FFD84D"
MUTED = "#6D6457"
CARD = "#FFFDF8"

TIERS = [
    ("S", "#FF5A5F", ["컵라면", "치킨 가라아게", "흑백요리사"]),
    ("A", "#FF9F43", ["삼각김밥", "교촌치킨", "티빙"]),
    ("B", "#FFD84D", ["핫바", "버거킹", "쿠팡플레이"]),
    ("C", "#3EC27A", ["컵우동", "계란찜", "KFC"]),
    ("D", "#5B8DEF", ["닭가슴살", "롯데리아"]),
]


def f(size):
    return ImageFont.truetype(FONT, size)


img = Image.new("RGB", (W, H), BG)
d = ImageDraw.Draw(img)

# 도트 배경
for y in range(20, H, 30):
    for x in range(20, W, 30):
        d.ellipse([x, y, x + 3, y + 3], fill="#EADFC9")

# 장식 원
d.ellipse([-120, 430, 240, 790], fill="#FFEAA7")
d.ellipse([1010, -130, 1330, 190], fill="#FFD9D2")

# 브랜드
d.rounded_rectangle([52, 36, 104, 88], radius=15, fill=INK)
d.text((78, 62), "T", font=f(34), fill=YELLOW, anchor="mm")
d.text((118, 38), "티어메이커", font=f(30), fill=INK, stroke_width=1, stroke_fill=INK)
d.text((120, 76), "한국형 실시간 티어 메이커", font=f(17), fill=MUTED)

# 헤드라인
d.text((56, 112), "네 취향을 S부터 D까지,", font=f(58), fill=INK, stroke_width=3, stroke_fill=INK)
d.rounded_rectangle([54, 232, 508, 270], radius=10, fill=YELLOW)
d.text((56, 186), "한 장으로 정리!", font=f(58), fill=INK, stroke_width=3, stroke_fill=INK)
d.text((58, 286), "드래그 · 탭 한 번 → PNG 저장 → 전체 평균 비교", font=f(23), fill=MUTED)

# 오른쪽 미니 티어보드
bx, by, bw = 690, 120, 460
d.rounded_rectangle([bx + 8, by + 8, bx + bw + 8, by + 478], radius=24, fill=INK)
d.rounded_rectangle([bx, by, bx + bw, by + 470], radius=24, fill=CARD, outline=INK, width=4)
row_h = 78
for i, (letter, color, chips) in enumerate(TIERS):
    ry = by + 20 + i * (row_h + 10)
    d.rounded_rectangle([bx + 14, ry, bx + 114, ry + row_h], radius=14, fill=color, outline=INK, width=3)
    lc = INK if letter == "B" else "#FFFFFF"
    d.text((bx + 64, ry + row_h / 2 + 2), letter, font=f(42), fill=lc, anchor="mm", stroke_width=1, stroke_fill=lc)
    cx = bx + 128
    for chip in chips:
        tw = d.textlength(chip, font=f(21)) + 28
        d.rounded_rectangle([cx, ry + 19, cx + tw, ry + row_h - 19], radius=12, fill="#FFFFFF", outline=INK, width=2)
        d.text((cx + tw / 2, ry + row_h / 2 + 1), chip, font=f(21), fill=INK, anchor="mm")
        cx += tw + 8
    if i < len(TIERS) - 1:
        d.line([bx + 14, ry + row_h + 5, bx + bw - 14, ry + row_h + 5], fill="#E5D9C2", width=2)

# 워터마크
wm = "rank.1yeol.com"
wmw = d.textlength(wm, font=f(30))
d.rounded_rectangle([W - 60 - wmw - 32, 548, W - 56, 600], radius=14, fill=YELLOW, outline=INK, width=3)
d.text((W - 60 - wmw - 16, 574), wm, font=f(30), fill=INK, anchor="lm")
d.text((58, 560), "나도 내 티어표 만들기 →", font=f(26), fill=INK, stroke_width=1, stroke_fill=INK)

img.save(OUT, "PNG", optimize=True)
print(f"wrote {OUT} ({OUT.stat().st_size / 1024:.1f} KB)")
