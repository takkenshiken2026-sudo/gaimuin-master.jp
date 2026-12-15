#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""サイトマップの lastmod を「本文が実際に変わった日」にするための記録。

ファイルの更新時刻はビルドや git checkout のたびに変わるため、lastmod に使うと
全ページが毎回「今日更新」になり、Google が lastmod を信用しなくなる。
ここでは各ページの本文（<main> 内のテキスト）のハッシュを data/sitemap_lastmod.json に記録し、
ハッシュが変わったときだけ日付を今日に更新する。

- ビルドでは build_sitemap.py が content_lastmod() を呼ぶ（記録ファイルも更新される）
- 記録ファイルは git に含める（CI のビルドでも同じ日付になる）
- 初回: python3 tools/build_sitemap.py --seed-from-git で、記録のないページに最終コミット日を入れる
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STORE = ROOT / "data" / "sitemap_lastmod.json"

_MAIN_RE = re.compile(r"<main\b[^>]*>(.*?)</main>", re.S | re.I)
_BODY_RE = re.compile(r"<body\b[^>]*>(.*?)</body>", re.S | re.I)
_DROP_RE = re.compile(r"<script\b.*?</script>|<style\b.*?</style>|<!--.*?-->", re.S | re.I)
_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")

_store: dict[str, dict[str, str]] | None = None
_dirty = False


def content_hash(path: Path) -> str:
    text = path.read_text(encoding="utf-8", errors="ignore")
    m = _MAIN_RE.search(text) or _BODY_RE.search(text)
    body = m.group(1) if m else text
    body = _DROP_RE.sub(" ", body)
    body = _TAG_RE.sub(" ", body)
    body = _WS_RE.sub(" ", body).strip()
    return hashlib.sha1(body.encode("utf-8")).hexdigest()[:16]


def _load() -> dict[str, dict[str, str]]:
    global _store
    if _store is None:
        _store = json.loads(STORE.read_text(encoding="utf-8")) if STORE.is_file() else {}
    return _store


def _git_date(rel: str) -> str | None:
    try:
        out = subprocess.check_output(
            ["git", "log", "-1", "--format=%cs", "--", rel], cwd=ROOT, stderr=subprocess.DEVNULL
        )
    except (OSError, subprocess.CalledProcessError):
        return None
    return out.decode().strip() or None


def content_lastmod(rel: str, *, today: str | None = None, seed_from_git: bool = False) -> str | None:
    """rel（ROOT からの相対パス）の本文が最後に変わった日（YYYY-MM-DD）。"""
    global _dirty
    path = ROOT / rel
    if not path.is_file():
        return None
    store = _load()
    h = content_hash(path)
    rec = store.get(rel)
    if rec and rec.get("hash") == h and rec.get("date"):
        return rec["date"]
    d = (_git_date(rel) if (seed_from_git and not rec) else None) or today or date.today().isoformat()
    store[rel] = {"hash": h, "date": d}
    _dirty = True
    return d


def save(keep: set[str] | None = None) -> None:
    """記録を保存。keep を渡すと、そこに無いページ（削除・noindex 化）の記録を消す。"""
    global _dirty
    store = _load()
    if keep is not None:
        for rel in list(store):
            if rel not in keep:
                del store[rel]
                _dirty = True
    if not _dirty:
        return
    STORE.write_text(
        json.dumps(dict(sorted(store.items())), ensure_ascii=False, indent=0) + "\n",
        encoding="utf-8",
    )
    _dirty = False
