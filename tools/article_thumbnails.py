#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""試験ガイド記事のサムネイル（SNS 共有画像・一覧カード画像）を生成する。

- 元写真: images/images-web/（公開しない素材置き場）
- 対応表: data/article_thumbnails.csv（slug, photo, kicker, main, sub）
  - kicker 空欄 = 「証券外務員試験」などの試験名（site-config の exam_name を短くしたもの）
  - main / sub の「|」は改行位置
- 出力: images/thumbnails/{slug}.jpg（1200×630・og:image 用）
        images/thumbnails/{slug}-card.webp（640×336・一覧カード用）

既存の出力があれば作り直さない（--force で作り直す）。日本語フォントが必要なため、
CI では生成せず、生成済みの画像をコミットして使う。

  python3 tools/article_thumbnails.py            # 足りない分だけ生成
  python3 tools/article_thumbnails.py --force    # 全件作り直し
  python3 tools/article_thumbnails.py --slug pass-score --force
"""

from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

PHOTO_DIR = ROOT / "images" / "images-web"
THUMB_DIR_REL = "images/thumbnails"
THUMB_DIR = ROOT / THUMB_DIR_REL
MAP_CSV = ROOT / "data" / "article_thumbnails.csv"

OG_W, OG_H = 1200, 630
CARD_W, CARD_H = 640, 336
DEFAULT_KICKER = "証券外務員試験"

# 行頭に来てはいけない文字（禁則）
_NO_LINE_START = set("、。，．・：；？！ー－）〕］｝〉》」』】ぁぃぅぇぉっゃゅょゎァィゥェォッャュョヮヵヶ々")
_NO_LINE_END = set("（〔［｛〈《「『【")


def og_rel(slug: str) -> str:
    return f"{THUMB_DIR_REL}/{slug}.jpg"


def card_rel(slug: str) -> str:
    return f"{THUMB_DIR_REL}/{slug}-card.webp"


def has_thumbnail(slug: str) -> bool:
    return (ROOT / og_rel(slug)).is_file() and (ROOT / card_rel(slug)).is_file()


def load_map() -> dict[str, dict[str, str]]:
    if not MAP_CSV.is_file():
        return {}
    with MAP_CSV.open(encoding="utf-8-sig", newline="") as f:
        return {(row.get("slug") or "").strip(): row for row in csv.DictReader(f) if (row.get("slug") or "").strip()}


# ---------------------------------------------------------------- 描画


def _font(size: int, *, bold: bool):
    from PIL import ImageFont

    from tools.brand_assets import _resolve_font_path

    return ImageFont.truetype(_resolve_font_path(bold=bold), size, index=0)


def _wrap(draw, text: str, font, max_w: int) -> list[str]:
    """「|」の位置で改行し、収まらない行は禁則を守って折り返す。"""
    lines: list[str] = []
    for part in text.split("|"):
        cur = ""
        for ch in part:
            if draw.textlength(cur + ch, font=font) <= max_w or not cur:
                cur += ch
                continue
            # 禁則: 次の行頭に来てはいけない文字は前の行に入れる
            if ch in _NO_LINE_START:
                cur += ch
                continue
            if cur[-1] in _NO_LINE_END:
                lines.append(cur[:-1])
                cur = cur[-1] + ch
                continue
            lines.append(cur)
            cur = ch
        if cur:
            lines.append(cur)
    return lines


def _fit_lines(draw, text: str, max_w: int, sizes: range, max_lines: int, *, bold: bool, prefer_fewer: bool = False):
    """収まる最大の文字サイズを選ぶ。prefer_fewer=True なら、文字を小さくしてでも行数を減らす。"""
    limits = range(1, max_lines + 1) if prefer_fewer else [max_lines]
    for limit in limits:
        for size in sizes:
            font = _font(size, bold=bold)
            lines = _wrap(draw, text, font, max_w)
            if len(lines) <= limit and all(draw.textlength(l, font=font) <= max_w for l in lines):
                return font, size, lines
    font = _font(sizes[-1], bold=bold)
    return font, sizes[-1], _wrap(draw, text, font, max_w)[:max_lines]


def _hex(color: str) -> tuple[int, int, int]:
    c = color.lstrip("#")
    return tuple(int(c[i : i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]


def _cover(photo, w: int, h: int, focus_x: float = 0.5, focus_y: float = 0.5):
    from PIL import Image

    scale = max(w / photo.width, h / photo.height)
    nw, nh = round(photo.width * scale), round(photo.height * scale)
    img = photo.resize((nw, nh), Image.LANCZOS)
    left = min(max(0, round((nw - w) * focus_x)), nw - w)
    top = min(max(0, round((nh - h) * focus_y)), nh - h)
    return img.crop((left, top, left + w, top + h))


def render(row: dict[str, str], *, genre: str):
    from PIL import Image, ImageDraw

    from tools.brand_assets import _draw_logo_mark, theme_ink
    from tools.site_config import brand_logo_lines, brand_name

    navy = _hex(theme_ink())
    w, h = OG_W, OG_H
    photo_x = 600  # ここから右が写真（左は文字を置く紺の帯）
    fade_w = 130  # 写真の左端を紺になじませる幅

    img = Image.new("RGB", (w, h), navy)

    # 右側: 写真
    photo = Image.open(PHOTO_DIR / row["photo"]).convert("RGB")
    fx = float(row.get("focus_x") or 0.5)
    fy = float(row.get("focus_y") or 0.5)
    img.paste(_cover(photo, w - photo_x, h, fx, fy), (photo_x, 0))

    # 境目: 紺 → 透明 のグラデーション
    grad = Image.new("RGBA", (fade_w, h))
    gdraw = ImageDraw.Draw(grad)
    for i in range(fade_w):
        a = round(255 * (1 - i / (fade_w - 1)) ** 1.6)
        gdraw.line([(i, 0), (i, h)], fill=(*navy, a))
    img.paste(grad, (photo_x, 0), grad)

    draw = ImageDraw.Draw(img)
    x0 = 64
    text_w = photo_x - x0 - 20  # 文字は写真にかけない
    white = (255, 255, 255)
    soft = (205, 217, 238)

    # 上: 分類ラベル（白枠）
    chip_font = _font(24, bold=True)
    chip_pad_x, chip_h = 16, 44
    chip_w = round(draw.textlength(genre, font=chip_font)) + chip_pad_x * 2
    chip_y = 56
    draw.rounded_rectangle([x0, chip_y, x0 + chip_w, chip_y + chip_h], radius=8, outline=white, width=2)
    draw.text((x0 + chip_pad_x, chip_y + chip_h / 2), genre, fill=white, font=chip_font, anchor="lm")

    # 中央: 試験名 → 見出し → 補足
    kicker = (row.get("kicker") or "").strip() or DEFAULT_KICKER
    kicker_font = _font(30, bold=True)
    main_font, main_size, main_lines = _fit_lines(draw, row["main"], text_w, range(76, 47, -2), 2, bold=True)
    sub_font, sub_size, sub_lines = _fit_lines(
        draw, row.get("sub") or "", text_w, range(30, 21, -1), 2, bold=False, prefer_fewer=True
    )

    main_lh = round(main_size * 1.28)
    sub_lh = round(sub_size * 1.5)
    gap_kicker, gap_bar, gap_sub = 18, 30, 22
    bar_h = 6
    block_h = 30 + gap_kicker + main_lh * len(main_lines) + gap_bar - 12 + bar_h + gap_sub + sub_lh * len(sub_lines)
    area_top, area_bottom = chip_y + chip_h + 24, h - 120
    y = area_top + max(0, (area_bottom - area_top - block_h) // 2)

    draw.text((x0, y), kicker, fill=soft, font=kicker_font)
    y += 30 + gap_kicker
    for line in main_lines:
        draw.text((x0, y), line, fill=white, font=main_font)
        y += main_lh
    y += gap_bar - 12
    draw.rectangle([x0, y, x0 + 72, y + bar_h], fill=white)
    y += bar_h + gap_sub
    for line in sub_lines:
        draw.text((x0, y), line, fill=soft, font=sub_font)
        y += sub_lh

    # 下: サイト名
    top, bottom = brand_logo_lines()
    mark = 56
    my = h - 56 - mark
    _draw_logo_mark(draw, x=x0, y=my, width=mark, height=mark, top=top, bottom=bottom, bg="#ffffff", fg=theme_ink(), radius=8)
    draw.text((x0 + mark + 16, my + mark / 2), brand_name(), fill=white, font=_font(28, bold=True), anchor="lm")
    return img


def write_thumbnail(slug: str, row: dict[str, str], *, genre: str) -> None:
    from PIL import Image

    THUMB_DIR.mkdir(parents=True, exist_ok=True)
    img = render(row, genre=genre)
    img.save(ROOT / og_rel(slug), "JPEG", quality=86, optimize=True, progressive=True)
    img.resize((CARD_W, CARD_H), Image.LANCZOS).save(ROOT / card_rel(slug), "WEBP", quality=82, method=6)


def main() -> int:
    from tools.build_article_pages import affiliate_article_is_buildable, apply_vars, is_published_guide, load_articles

    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--force", action="store_true", help="既存の画像があっても作り直す")
    parser.add_argument("--slug", action="append", help="この記事だけ作る（複数指定可）")
    args = parser.parse_args()

    mapping = load_map()
    articles = [a for a in load_articles() if is_published_guide(a) and affiliate_article_is_buildable(a, site_root=ROOT)]
    made = skipped = 0
    missing: list[str] = []
    for article in articles:
        slug = (article.get("slug") or "").strip()
        if args.slug and slug not in args.slug:
            continue
        row = mapping.get(slug)
        if not row or not (row.get("photo") or "").strip() or not (row.get("main") or "").strip():
            missing.append(slug)
            continue
        if not (PHOTO_DIR / row["photo"]).is_file():
            print(f"写真がありません: {slug} → {PHOTO_DIR / row['photo']}", file=sys.stderr)
            return 1
        if has_thumbnail(slug) and not args.force:
            skipped += 1
            continue
        write_thumbnail(slug, row, genre=apply_vars(article.get("genre") or "試験ガイド"))
        made += 1
    print(f"サムネイル: 生成 {made} 件 / 既存のため省略 {skipped} 件 → {THUMB_DIR_REL}/")
    if missing:
        print(f"対応表（{MAP_CSV.relative_to(ROOT)}）に未登録のため共通画像を使う記事: {', '.join(missing)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
