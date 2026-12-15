#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成済み HTML の内部リンクを、リンク先ページの正規 URL（canonical）の形にそろえる。

- トップ（canonical は https://…/ ）へのリンク: index.html → フォルダ形（"./" や "../../"）
- 試験ガイド記事（canonical は /articles/{slug}/ ）へのリンク: …/index.html → …/{slug}/

同じページへの内部リンクが2種類の URL に分かれると、評価が分散し、
Google が正規 URL 以外の URL を巡回する無駄が生じるため。

使い方: python3 tools/normalize_internal_links.py [--check]
（build_all.py から、全ページ生成後・検証前に実行する）
"""

from __future__ import annotations

import argparse
import posixpath
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

SKIP_DIRS = {".git", "public_site", "docs", "sites", "tools", "reports", "node_modules", "data"}
HREF_RE = re.compile(r'(\bhref=")([^"]*)(")')
# 転送用ページ（meta refresh / location.replace）の転送先も同じ形にそろえる
REFRESH_RE = re.compile(r'(http-equiv="refresh" content="\d+;\s*url=)([^"]*)(")')
REPLACE_JS_RE = re.compile(r"(location\.replace\(')([^']*)('\))")
ARTICLE_DETAIL = re.compile(r"^articles/([^/]+)/index\.html$")


def iter_html() -> list[Path]:
    out: list[Path] = []
    for path in ROOT.rglob("*.html"):
        rel = path.relative_to(ROOT)
        if rel.parts and rel.parts[0] in SKIP_DIRS:
            continue
        out.append(path)
    return out


def _rel_dir(from_dir: str, target_dir: str) -> str:
    """from_dir（ページのあるフォルダ）から target_dir（フォルダ）への相対パス（末尾 /）。"""
    rel = posixpath.relpath(target_dir or ".", from_dir or ".")
    if rel == ".":
        return "./"
    return rel.rstrip("/") + "/"


def normalize_href(href: str, page_rel: str) -> str:
    if not href or href.startswith(("http:", "https:", "mailto:", "tel:", "javascript:", "#", "data:")):
        return href
    path, sep, frag = href.partition("#")
    if "?" in path:
        return href
    page_dir = posixpath.dirname(page_rel)
    if path.startswith("/"):
        resolved = posixpath.normpath(path.lstrip("/")) if path != "/" else "."
        absolute = True
    else:
        resolved = posixpath.normpath(posixpath.join(page_dir, path))
        absolute = False
    if resolved == "index.html":
        new = "/" if absolute else _rel_dir(page_dir, "")
    else:
        m = ARTICLE_DETAIL.match(resolved)
        if not m:
            return href
        target_dir = f"articles/{m.group(1)}"
        new = f"/{target_dir}/" if absolute else _rel_dir(page_dir, target_dir)
    return new + (sep + frag if sep else "")


def normalize_text(text: str, page_rel: str) -> str:
    def repl(m: re.Match[str]) -> str:
        return m.group(1) + normalize_href(m.group(2), page_rel) + m.group(3)

    for rx in (HREF_RE, REFRESH_RE, REPLACE_JS_RE):
        text = rx.sub(repl, text)
    return text


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="書き換えが必要なファイルがあれば失敗する")
    args = ap.parse_args()
    changed = 0
    for path in iter_html():
        rel = path.relative_to(ROOT).as_posix()
        text = path.read_text(encoding="utf-8")
        new = normalize_text(text, rel)
        if new != text:
            changed += 1
            if not args.check:
                path.write_text(new, encoding="utf-8")
    if args.check and changed:
        print(f"normalize_internal_links: {changed} file(s) need normalization", file=sys.stderr)
        return 1
    print(f"normalize_internal_links: {changed} file(s) updated")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
