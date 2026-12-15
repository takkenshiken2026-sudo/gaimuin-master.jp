#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""表示速度の改善（検索評価の「ページの表示速度」対策）。

1. fonts（build_all.py から。リポジトリ内の生成済み HTML が対象）
   Google Fonts の CSS（Noto Sans JP は日本語の分割定義で約120KB）は、読み込みが終わるまで
   画面の描画を止めてしまう。media="print" で読み込み、完了後に all へ切り替えて描画を止めない
   形にする。あわせて display=swap を display=optional にする。swap だと読み込み後に書体が
   差し替わって行の折り返しが変わり、画面のずれ（CLS）が 0.1 を超えるページがあったため。
   optional では初回は端末の標準書体のまま表示し、2ページ目以降は保存済みの Web フォントを使う。

2. spa（prepare_public_site.sh から。public_site/index.html だけが対象）
   トップ（学習アプリ）の本文末尾にある大きな JavaScript（データ約1MB＋埋め込み約250KB）は、
   読み込みと実行が終わるまで画面を描画できない。順序を保ったまま defer に切り替え、
   埋め込みの JavaScript は内容のハッシュ付きの別ファイルにする。
   - defer の外部スクリプトは文書の順に、DOM の解析完了後・DOMContentLoaded の前に実行されるため、
     現在の「本文末尾で順に実行」と実行順・DOM の状態は変わらない。
   - ファイル名・クエリに内容のハッシュを入れ、配信の一時保存（GitHub Pages は10分）で
     HTML と JavaScript の版がずれないようにする。
   元の index.html（リポジトリ）は埋め込みのまま残すため、既存の生成ツールの書き換えには影響しない。

使い方:
  python3 tools/optimize_page_assets.py fonts [--check]
  python3 tools/optimize_page_assets.py spa public_site
"""

from __future__ import annotations

import argparse
import hashlib
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKIP_DIRS = {".git", "public_site", "docs", "sites", "tools", "reports", "node_modules", "data"}

FONT_LINK_RE = re.compile(
    r'<link href="(https://fonts\.googleapis\.com/css2[^"]+)" rel="stylesheet">'
)


FONT_DISPLAY_RE = re.compile(r'(https://fonts\.googleapis\.com/css2[^"]*?)display=swap')


def font_link_nonblocking(text: str) -> str:
    text = FONT_DISPLAY_RE.sub(r"\1display=optional", text)
    return FONT_LINK_RE.sub(
        lambda m: (
            f'<link rel="stylesheet" href="{m.group(1)}" media="print" onload="this.media=\'all\'">'
            f'<noscript><link rel="stylesheet" href="{m.group(1)}"></noscript>'
        ),
        text,
    )


def run_fonts(check: bool) -> int:
    changed = 0
    for path in ROOT.rglob("*.html"):
        rel = path.relative_to(ROOT)
        if rel.parts and rel.parts[0] in SKIP_DIRS:
            continue
        text = path.read_text(encoding="utf-8")
        new = font_link_nonblocking(text)
        if new != text:
            changed += 1
            if not check:
                path.write_text(new, encoding="utf-8")
    if check and changed:
        print(f"optimize_page_assets fonts: {changed} file(s) need update", file=sys.stderr)
        return 1
    print(f"optimize_page_assets fonts: {changed} file(s) updated")
    return 0


SCRIPT_RE = re.compile(r"<script(?P<attrs>[^>]*)>(?P<body>.*?)</script>", re.S)
# この長さ未満の埋め込み（GA の測定 ID の代入など）は、そのまま即時実行させる
INLINE_KEEP_MAX = 200


def _hash(data: bytes) -> str:
    return hashlib.sha1(data).hexdigest()[:10]


def run_spa(out_dir: Path) -> int:
    index = out_dir / "index.html"
    html = index.read_text(encoding="utf-8")
    body_at = html.find("<body")
    if body_at < 0:
        print("optimize_page_assets spa: <body> がありません", file=sys.stderr)
        return 1
    head, body = html[:body_at], html[body_at:]
    assets = out_dir / "assets" / "app"
    assets.mkdir(parents=True, exist_ok=True)
    n_ext = n_inline = 0

    def repl(m: re.Match[str]) -> str:
        nonlocal n_ext, n_inline
        attrs, code = m.group("attrs"), m.group("body")
        if "type=" in attrs and "javascript" not in attrs:
            return m.group(0)  # JSON-LD など
        if "async" in attrs or "defer" in attrs:
            return m.group(0)
        src = re.search(r'\bsrc="([^"]+)"', attrs)
        if src:
            url = src.group(1)
            if url.startswith(("http:", "https:", "//")) or "?" in url:
                return f'<script defer{attrs}></script>'
            local = out_dir / url
            ver = _hash(local.read_bytes()) if local.is_file() else ""
            n_ext += 1
            return f'<script defer src="{url}{"?v=" + ver if ver else ""}"></script>'
        if len(code.strip()) < INLINE_KEEP_MAX:
            return m.group(0)
        data = code.encode("utf-8")
        name = f"app-{_hash(data)}.js"
        (assets / name).write_bytes(data)
        n_inline += 1
        return f'<script defer src="assets/app/{name}"></script>'

    new_body = SCRIPT_RE.sub(repl, body)
    index.write_text(head + new_body, encoding="utf-8")
    print(f"optimize_page_assets spa: defer 化 {n_ext} 件・埋め込みを外部化 {n_inline} 件")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["fonts", "spa"])
    ap.add_argument("out_dir", nargs="?", default="public_site")
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    if args.mode == "fonts":
        return run_fonts(args.check)
    return run_spa((ROOT / args.out_dir).resolve())


if __name__ == "__main__":
    raise SystemExit(main())
