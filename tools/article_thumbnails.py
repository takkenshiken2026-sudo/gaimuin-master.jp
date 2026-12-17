#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""試験ガイド記事のサムネイル（SNS 共有画像・一覧カード画像）を生成する。

- 元写真: images/images-web/（公開しない素材置き場）
- 対応表: data/article_thumbnails.csv（slug, photo, kicker, main, sub）
  - kicker 空欄 = 「証券外務員試験」
  - main / sub の「|」は改行位置
- 対応表に無い記事は自動で決める
  - 写真: data/article_thumbnail_photo_pool.csv の分類ごとの候補から、同じ分類で未使用のものを選ぶ
  - 見出し: 記事タイトルの「｜」より前（先頭の「証券外務員試験の」などは省く）。補足は「｜」より後
  - 手元で実行したときは、決めた内容を対応表に追記する（CI では追記しない）
- 出力: images/thumbnails/{slug}.jpg（1200×630・og:image 用）
        images/thumbnails/{slug}-card.webp（640×336・一覧カード用）

既存の出力があれば作り直さない（--force で作り直す）。日本語フォント（ヒラギノ / Noto Sans CJK）が
無い環境では、文字化けを避けるため生成を省く（その記事は共通画像になる）。
tools/build_all.py から毎回呼ばれ、GitHub Actions でもフォントを入れて生成する。

  python3 tools/article_thumbnails.py            # 足りない分だけ生成
  python3 tools/article_thumbnails.py --force    # 全件作り直し
  python3 tools/article_thumbnails.py --slug pass-score --force
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

PHOTO_DIR = ROOT / "images" / "images-web"
THUMB_DIR_REL = "images/thumbnails"
THUMB_DIR = ROOT / THUMB_DIR_REL
MAP_CSV = ROOT / "data" / "article_thumbnails.csv"
POOL_CSV = ROOT / "data" / "article_thumbnail_photo_pool.csv"
MAP_FIELDS = ["slug", "photo", "kicker", "main", "sub"]

OG_W, OG_H = 1200, 630
PHOTO_X = 300  # 写真はここから右端まで（人物が暗い部分に入らないよう少し右に寄せる）
TEXT_X = 70
TEXT_W = 540  # 文字は暗い部分（左およそ半分）に収める
CARD_W, CARD_H = 640, 336
DEFAULT_KICKER = "証券外務員試験"

# 行頭に来てはいけない文字（禁則）
_NO_LINE_START = set("、。，．・：；？！ー－）〕］｝〉》」』】ぁぃぅぇぉっゃゅょゎァィゥェォッャュョヮヵヶ々")
_NO_LINE_END = set("（〔［｛〈《「『【")
# 自動改行で区切りやすい位置（この文字の直後で改行する）
_BREAK_AFTER = set("のとはをで・、？！")
# 見出しから省く先頭の語（小さい文字の「証券外務員試験」と重なるため）
_STRIP_PREFIXES = ("証券外務員試験の", "証券外務員試験・", "証券外務員試験で", "証券外務員試験に", "証券外務員試験")

# 日本語フォント（ラテン文字だけのフォントに落ちて文字化けしないよう、日本語対応のものに限る）
_CJK_FONTS = {
    True: [
        "/System/Library/Fonts/ヒラギノ角ゴシック W6.ttc",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
        "/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc",
        "/usr/share/fonts/noto-cjk/NotoSansCJK-Bold.ttc",
    ],
    False: [
        "/System/Library/Fonts/ヒラギノ角ゴシック W3.ttc",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc",
    ],
}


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


def append_map_rows(rows: list[dict[str, str]]) -> None:
    """自動で決めた行を対応表の末尾に追記する（既存の行と列の並びはそのまま）。"""
    if not rows:
        return
    new_file = not MAP_CSV.is_file()
    if not new_file:
        with MAP_CSV.open(encoding="utf-8-sig", newline="") as f:
            fields = csv.DictReader(f).fieldnames or MAP_FIELDS
        text = MAP_CSV.read_text(encoding="utf-8-sig")
        if text and not text.endswith("\n"):
            MAP_CSV.write_text(text + "\n", encoding="utf-8")
    else:
        fields = MAP_FIELDS
    with MAP_CSV.open("a", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore", lineterminator="\n")
        if new_file:
            writer.writeheader()
        for row in rows:
            writer.writerow({k: row.get(k, "") for k in fields})


def load_photo_pool() -> dict[str, list[str]]:
    if not POOL_CSV.is_file():
        return {}
    pool: dict[str, list[str]] = {}
    with POOL_CSV.open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            photos = [p.strip() for p in (row.get("photos") or "").split(";") if p.strip()]
            pool[(row.get("genre") or "").strip()] = [p for p in photos if (PHOTO_DIR / p).is_file()]
    return pool


def headline_from_title(title: str) -> tuple[str, str]:
    """記事タイトルから（見出し, 補足）を作る。例: 「証券外務員試験の合格点｜二種210点…」→（合格点, 二種210点…）"""
    head, _, tail = title.partition("｜")
    head, tail = head.strip(), tail.strip()
    if not tail:
        # 「｜」が無ければ「？」の後ろを補足にする（例: 「免除制度はある？受験料の返還措置…」）
        q = max(head.find("？"), head.find("?"))
        if 0 < q < len(head) - 1:
            head, tail = head[: q + 1], head[q + 1 :].strip()
    for prefix in _STRIP_PREFIXES:
        rest = head[len(prefix) :]
        # 「証券外務員試験とは？」のように、省くと助詞で始まってしまう場合は省かない
        if head.startswith(prefix) and len(rest) >= 2 and rest[0] not in "とはをがにでのへや":
            head = rest
            break
    return head, tail


def pick_photo(slug: str, genre: str, used_in_genre: set[str], usage: dict[str, int], pool: dict[str, list[str]]) -> str:
    """分類ごとの候補から、同じ分類でまだ使っていない写真を選ぶ。全部使っていれば使用回数の少ないもの。"""
    candidates = pool.get(genre) or sorted({p for photos in pool.values() for p in photos})
    if not candidates:
        candidates = sorted(p.name for p in PHOTO_DIR.iterdir() if p.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"})
    if not candidates:
        raise FileNotFoundError(f"写真がありません: {PHOTO_DIR}")
    # 同点のときの順番を slug から決める（実行するたびに変わらないように）
    offset = int(hashlib.sha256(slug.encode("utf-8")).hexdigest(), 16) % len(candidates)
    ordered = candidates[offset:] + candidates[:offset]
    unused = [p for p in ordered if p not in used_in_genre]
    return min(unused or ordered, key=lambda p: usage.get(p, 0))


def auto_row(slug: str, title: str, genre: str, used_in_genre: set[str], usage: dict[str, int], pool: dict[str, list[str]]) -> dict[str, str]:
    from PIL import Image, ImageDraw

    main, sub = headline_from_title(title)
    draw = ImageDraw.Draw(Image.new("RGB", (8, 8)))
    return {
        "slug": slug,
        "photo": pick_photo(slug, genre, used_in_genre, usage, pool),
        "kicker": "",
        "main": auto_break(draw, main, TEXT_W),
        "sub": sub,
    }


# ---------------------------------------------------------------- 描画


def cjk_font_path(*, bold: bool) -> str | None:
    for path in _CJK_FONTS[bold]:
        if Path(path).is_file():
            return path
    return None


def fonts_ready() -> bool:
    return bool(cjk_font_path(bold=True) and cjk_font_path(bold=False))


def _font(size: int, *, bold: bool):
    from PIL import ImageFont

    path = cjk_font_path(bold=bold)
    if not path:
        raise FileNotFoundError("日本語フォント（ヒラギノ / Noto Sans CJK）が見つかりません")
    return ImageFont.truetype(path, size, index=0)


def auto_break(draw, text: str, max_w: int) -> str:
    """見出しの改行位置（「|」）を決める。1行に大きく収まればそのまま、無理なら語の切れ目で2行に分ける。"""
    if "|" in text:
        return text
    if draw.textlength(text, font=_font(64, bold=True)) <= max_w:
        return text
    font = _font(76, bold=True)
    best: tuple[float, int] | None = None
    for i in range(2, len(text) - 1):
        a, b = text[:i], text[i:]
        if b[0] in _NO_LINE_START or a[-1] in _NO_LINE_END:
            continue
        # 助詞などの後ろで切るのが最優先。文字の種類が変わる所（例: 漢字→カタカナ）は次点。
        # 次の行がひらがなで始まる切り方（「…分野|の勉強法」「混同しや|すい」）はしない。
        if b[0] in "のとはをでにがへやも" or _kind(b[0]) == "hira" and a[-1] not in _BREAK_AFTER:
            continue
        if a[-1] in _BREAK_AFTER or a[-1] in "）」』":
            penalty = 0
        elif _kind(a[-1]) != _kind(b[0]):
            penalty = 60
        else:
            continue
        score = max(draw.textlength(a, font=font), draw.textlength(b, font=font)) + penalty
        if best is None or score < best[0]:
            best = (score, i)
    if best is None:
        return text  # 区切れる位置が無ければ、描画時の禁則つき折り返しに任せる
    return text[: best[1]] + "|" + text[best[1] :]


def _kind(ch: str) -> str:
    """文字の種類（漢字・ひらがな・カタカナ・英数字）。種類が変わる所は改行してもよい。"""
    code = ord(ch)
    if 0x3040 <= code <= 0x309F:
        return "hira"
    if 0x30A0 <= code <= 0x30FF:
        return "kata"
    if 0x4E00 <= code <= 0x9FFF or ch in "々〆":
        return "kanji"
    if ch.isascii() and ch.isalnum():
        return "latin"
    return "other"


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
    lines = _wrap(draw, text, font, max_w)
    if len(lines) > max_lines:
        # 収まらない分は切り捨て、末尾に「…」を付ける
        last = lines[max_lines - 1]
        while last and draw.textlength(last + "…", font=font) > max_w:
            last = last[:-1]
        lines = lines[: max_lines - 1] + [last + "…"]
    return font, sizes[-1], lines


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


def _smooth(t: float) -> float:
    t = min(1.0, max(0.0, t))
    return t * t * (3 - 2 * t)


def render(row: dict[str, str], *, genre: str):
    """写真を全面に敷き、左側を暗くして白文字を置く（デザイン B）。"""
    from PIL import Image, ImageDraw

    from tools.brand_assets import _draw_logo_mark, theme_ink

    from tools.site_config import brand_logo_lines, brand_name

    navy = _hex(theme_ink())
    shade = (10, 24, 52)  # 写真に重ねる暗い紺
    w, h = OG_W, OG_H
    white = (255, 255, 255)
    soft = (225, 232, 244)
    accent = (255, 214, 102)  # 小見出し（試験名）の黄色

    from PIL import ImageFilter

    photo = Image.open(PHOTO_DIR / row["photo"]).convert("RGB")
    fx = float(row.get("focus_x") or 0.5)
    fy = float(row.get("focus_y") or 0.5)
    # 下地: 同じ写真を全面にぼかして敷く（左の空き部分と写真の境目を目立たせないため）
    img = _cover(photo, w, h, fx, fy).filter(ImageFilter.GaussianBlur(24))
    # 写真本体は右に寄せて置き、左端はぼかしの下地になじませる
    sharp = _cover(photo, w - PHOTO_X, h, fx, fy)
    feather = 160
    mask = Image.new("L", sharp.size, 255)
    mdraw = ImageDraw.Draw(mask)
    for x in range(feather):
        mdraw.line([(x, 0), (x, h)], fill=round(255 * _smooth(x / feather)))
    img.paste(sharp, (PHOTO_X, 0), mask)

    # 左から暗いグラデーション: 文字の範囲はしっかり暗く、右へ向かって写真を見せる
    overlay = Image.new("RGBA", (w, h))
    odraw = ImageDraw.Draw(overlay)
    full_until, clear_from = 0.46 * w, 0.74 * w
    for x in range(w):
        t = (x - full_until) / (clear_from - full_until)
        a = round(238 - (238 - 28) * _smooth(t))
        odraw.line([(x, 0), (x, h)], fill=(*shade, a))
    img = Image.alpha_composite(img.convert("RGBA"), overlay)

    # 文字は影つきで描く（明るい写真の上でも読めるように）
    text_layer = Image.new("RGBA", (w, h))
    shadow_layer = Image.new("RGBA", (w, h))
    draw = ImageDraw.Draw(text_layer)
    sdraw = ImageDraw.Draw(shadow_layer)

    def text(xy, value, *, fill, font, anchor=None):
        sdraw.text((xy[0] + 2, xy[1] + 3), value, fill=(0, 0, 0, 150), font=font, anchor=anchor)
        draw.text(xy, value, fill=fill, font=font, anchor=anchor)

    x0, text_w = TEXT_X, TEXT_W

    # 上: 分類ラベル（白枠）
    chip_font = _font(24, bold=True)
    chip_pad_x, chip_h = 16, 44
    chip_w = round(draw.textlength(genre, font=chip_font)) + chip_pad_x * 2
    chip_y = 56
    draw.rounded_rectangle([x0, chip_y, x0 + chip_w, chip_y + chip_h], radius=8, outline=white, width=2)
    text((x0 + chip_pad_x, chip_y + chip_h / 2), genre, fill=white, font=chip_font, anchor="lm")

    # 中央: 試験名 → 見出し → 補足
    kicker = (row.get("kicker") or "").strip() or DEFAULT_KICKER
    kicker_font = _font(32, bold=True)
    # 改行位置「|」の指定が無い見出しは、語の途中で折り返さないよう文字を小さくしてでも1行に収める
    main_text = row["main"]
    main_font, main_size, main_lines = _fit_lines(
        draw, main_text, text_w, range(76, 39, -2), 2, bold=True, prefer_fewer="|" not in main_text
    )
    sub_font, sub_size, sub_lines = _fit_lines(
        draw, row.get("sub") or "", text_w, range(30, 21, -1), 2, bold=False, prefer_fewer=True
    )
    main_lh = round(main_size * 1.25)
    sub_lh = round(sub_size * 1.5)
    gap_kicker, gap_sub = 16, 24
    block_h = 34 + gap_kicker + main_lh * len(main_lines) + gap_sub + sub_lh * len(sub_lines)
    area_top, area_bottom = chip_y + chip_h + 20, h - 124
    y = area_top + max(0, (area_bottom - area_top - block_h) // 2)

    text((x0, y), kicker, fill=accent, font=kicker_font)
    y += 34 + gap_kicker
    for line in main_lines:
        text((x0, y), line, fill=white, font=main_font)
        y += main_lh
    y += gap_sub
    for line in sub_lines:
        text((x0, y), line, fill=soft, font=sub_font)
        y += sub_lh

    img = Image.alpha_composite(img, shadow_layer.filter(ImageFilter.GaussianBlur(3)))
    img = Image.alpha_composite(img, text_layer).convert("RGB")

    # 下: サイト名
    draw = ImageDraw.Draw(img)
    top, bottom = brand_logo_lines()
    mark = 52
    my = h - 54 - mark
    _draw_logo_mark(draw, x=x0, y=my, width=mark, height=mark, top=top, bottom=bottom, bg="#ffffff", fg=theme_ink(), radius=8)
    draw.text((x0 + mark + 14, my + mark / 2), brand_name(), fill=white, font=_font(27, bold=True), anchor="lm")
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
    parser.add_argument(
        "--no-write-map",
        action="store_true",
        help="自動で決めた写真・見出しを対応表に追記しない（CI では常に追記しない）",
    )
    args = parser.parse_args()

    if not fonts_ready():
        print(
            "サムネイル: 日本語フォント（ヒラギノ / Noto Sans CJK）が無いため生成を省きます。"
            "画像が無い記事は共通画像を使います（Linux: sudo apt-get install -y fonts-noto-cjk）。"
        )
        return 0

    write_map = not args.no_write_map and os.environ.get("CI", "").lower() != "true"
    mapping = load_map()
    pool = load_photo_pool()
    articles = [a for a in load_articles() if is_published_guide(a) and affiliate_article_is_buildable(a, site_root=ROOT)]
    genre_of = {(a.get("slug") or "").strip(): apply_vars(a.get("genre") or "試験ガイド") for a in articles}

    # 写真の使用状況（同じ分類での重複を避けるため）
    used_by_genre: dict[str, set[str]] = {}
    usage: dict[str, int] = {}
    for slug, row in mapping.items():
        photo = (row.get("photo") or "").strip()
        if slug in genre_of and photo:
            used_by_genre.setdefault(genre_of[slug], set()).add(photo)
            usage[photo] = usage.get(photo, 0) + 1

    made = skipped = 0
    added: list[dict[str, str]] = []
    for article in articles:
        slug = (article.get("slug") or "").strip()
        genre = genre_of[slug]
        row = mapping.get(slug)
        if not row or not (row.get("photo") or "").strip() or not (row.get("main") or "").strip():
            row = auto_row(slug, apply_vars(article.get("title") or slug), genre, used_by_genre.get(genre, set()), usage, pool)
            used_by_genre.setdefault(genre, set()).add(row["photo"])
            usage[row["photo"]] = usage.get(row["photo"], 0) + 1
            added.append(row)
        if args.slug and slug not in args.slug:
            continue
        if not (PHOTO_DIR / row["photo"]).is_file():
            print(f"写真がありません: {slug} → {PHOTO_DIR / row['photo']}", file=sys.stderr)
            return 1
        if has_thumbnail(slug) and not args.force:
            skipped += 1
            continue
        write_thumbnail(slug, row, genre=genre)
        made += 1
    print(f"サムネイル: 生成 {made} 件 / 既存のため省略 {skipped} 件 → {THUMB_DIR_REL}/")
    for row in added:
        print(f"  自動で決めた記事: {row['slug']}（写真 {row['photo']} / 見出し「{row['main']}」）")
    if added and write_map:
        append_map_rows(added)
        print(f"  → {MAP_CSV.relative_to(ROOT)} に {len(added)} 行を追記しました。見出しや写真はこの表で直せます。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
