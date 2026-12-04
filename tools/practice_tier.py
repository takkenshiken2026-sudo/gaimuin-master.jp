# -*- coding: utf-8 -*-
"""practiceTiers（一種・二種など）向けの振り分け・パスヘルパ。"""

from __future__ import annotations

from tools.build_past_question_pages import norm, parse_tags
from tools.q_content_quality import is_demo_practice_question_row
from tools.site_config import practice_tiers


def tier_index_rel_path(tier_id: str) -> str:
    return f"q/practice/{tier_id}/index.html"


def tier_display_label(tier: dict) -> str:
    return str(
        tier.get("label") or tier.get("shortLabel") or tier.get("tag") or tier.get("id") or ""
    ).strip()


def tier_list_breadcrumb_label(tier: dict) -> str:
    label = tier_display_label(tier)
    return f"{label}一覧" if label else "実践演習一覧"


def tier_tag(tier: dict) -> str:
    return str(tier.get("tag") or tier.get("shortLabel") or "").strip()


def is_secondary_tier(tier: dict) -> bool:
    """他の区分の問題を共有する区分（例：特別会員二種）。

    secondary=true の区分は、問題ページの「本来の区分」（パンくず・前後リンク・URL の基準）にならない。
    本来の区分になるのは、タグが一致した区分のうち secondary でないものが優先。
    """
    return bool(tier.get("secondary"))


def _legacy_tier_id_from_qno(qno: int) -> str:
    """タグで区分が決まらない古い行のための番号判定（二種=1〜999、一種=1000〜1999）。"""
    if qno < 1000:
        return "tier2"
    if 1000 <= qno < 2000:
        return "tier1"
    raise ValueError(
        f"問{qno}: タグで区分（例：二種・一種）を指定してください（2000番以降は番号で区分を判定しません）"
    )


def tier_ids_from_tags_and_qno(*, tags: list[str], qno: int, tiers: list[dict]) -> list[str]:
    """問題が属する区分の一覧。先頭が本来の区分（secondary でない区分が優先、同順位は設定の並び順）。"""
    tag_set = {str(t).strip() for t in tags if str(t).strip()}
    matched = [t for t in tiers if tier_tag(t) and tier_tag(t) in tag_set]
    if matched:
        primary = [str(t["id"]) for t in matched if not is_secondary_tier(t)]
        secondary = [str(t["id"]) for t in matched if is_secondary_tier(t)]
        return primary + secondary
    return [_legacy_tier_id_from_qno(qno)]


def tier_id_from_tags_and_qno(*, tags: list[str], qno: int, tiers: list[dict]) -> str:
    """問題の本来の区分（1つ）。"""
    return tier_ids_from_tags_and_qno(tags=tags, qno=qno, tiers=tiers)[0]


def page_tier_ids(page: dict, tiers: list[dict] | None = None) -> list[str]:
    tiers = tiers if tiers is not None else practice_tiers()
    return tier_ids_from_tags_and_qno(
        tags=list(page.get("tags") or []),
        qno=int(page["qno"]),
        tiers=tiers,
    )


def page_tier_id(page: dict, tiers: list[dict] | None = None) -> str:
    return page_tier_ids(page, tiers)[0]


def row_tier_ids(row: dict, tiers: list[dict] | None = None) -> list[str]:
    tiers = tiers if tiers is not None else practice_tiers()
    qno_raw = norm(row.get("question_no"))
    qno = int(qno_raw) if qno_raw.isdigit() else 0
    return tier_ids_from_tags_and_qno(
        tags=parse_tags(row.get("tags") or ""),
        qno=qno,
        tiers=tiers,
    )


def row_tier_id(row: dict, tiers: list[dict] | None = None) -> str:
    return row_tier_ids(row, tiers)[0]


def filter_pages_by_tier(
    pages: list[dict],
    tier_id: str,
    tiers: list[dict] | None = None,
) -> list[dict]:
    """区分の一覧に載せる問題（その区分に属するすべての問題。共有している問題を含む）。"""
    tiers = tiers if tiers is not None else practice_tiers()
    return [p for p in pages if tier_id in page_tier_ids(p, tiers)]


def multi_tier_practice_enabled() -> bool:
    return len(practice_tiers()) >= 2


def csv_practice_count_by_tier(
    csv_path,
    tier_id: str,
    tiers: list[dict] | None = None,
) -> int:
    import csv
    from pathlib import Path

    tiers = tiers if tiers is not None else practice_tiers()
    path = Path(csv_path)
    if not path.is_file():
        return 0
    text = path.read_text(encoding="utf-8-sig")
    n = 0
    for row in csv.DictReader(text.splitlines()):
        if norm(row.get("is_invalidated", "")).upper() == "TRUE":
            continue
        if is_demo_practice_question_row(row):
            continue
        if tier_id in row_tier_ids(row, tiers):
            n += 1
    return n
