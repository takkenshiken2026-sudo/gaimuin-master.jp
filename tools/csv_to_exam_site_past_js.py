#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""data/past_questions.csv と data/practice_questions.csv（任意）→ exam-site-data-past.js（CSV_IMPORTED_*）。"""

from __future__ import annotations

import csv
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.correct_answer_format import collect_choice_texts, is_valid_correct, parse_correct_js_index
from tools.site_config import category_to_field_map, extended_correct_answers
from tools.build_past_question_pages import page_dict as past_page_dict
from tools.build_practice_ichimon_pages import practice_page_dict
from tools.q_explanation import _o4_explanation_lead, build_explanation_html

DATA_CSV = ROOT / "data" / "past_questions.csv"
PRACTICE_CSV = ROOT / "data" / "practice_questions.csv"
OUT_JS = ROOT / "exam-site-data-past.js"
OUT_PRACTICE_JS = ROOT / "exam-site-data-practice.js"
# 解説 HTML（expHtml）は全体の約7割を占めるため別ファイルにし、トップの表示後に読み込む（SEO 2026-12: 表示速度）
OUT_PRACTICE_EXP_JS = ROOT / "exam-site-data-practice-exp.js"

# 実践演習プール（index.html の isCsvPracticePoolQuestion / applyCsvImportedQuestions と対応）
PRACTICE_POOL_YEAR = "orig"
PRACTICE_ID_BASE = 900_000

LABELS = [("ア", "statement_a"), ("イ", "statement_b"), ("ウ", "statement_c"), ("エ", "statement_d")]

# site-config.json の fields[].aliases / name に対応
CATEGORY_TO_FIELD: dict[str, str] = category_to_field_map()


def norm(s: str | None) -> str:
    return (s or "").strip()


def build_plain_text(row: dict) -> str:
    parts: list[str] = []
    stem = norm(row.get("stem"))
    preamble = norm(row.get("preamble"))
    if stem:
        parts.append(stem)
    if preamble:
        parts.append(preamble)
    for lab, key in LABELS:
        t = norm(row.get(key))
        if t:
            parts.append(f"{lab}　{t}")
    return "\n\n".join(parts) if parts else "（問題文なし）"


def parse_correct(raw: str, *, max_choice: int) -> int | None:
    return parse_correct_js_index(
        raw, extended=extended_correct_answers(), max_choice=max_choice
    )


def row_to_obj(row: dict, line_no: int) -> dict | None:
    if norm(row.get("is_invalidated", "")).upper() == "TRUE":
        return None
    year = int(row["exam_year"])
    qno = int(row["question_no"])
    cat = norm(row.get("category"))
    field = CATEGORY_TO_FIELD.get(cat)
    if not field:
        raise ValueError(f"line {line_no}: 未対応の category={cat!r}")

    opts = collect_choice_texts(row)
    min_choices = 2 if extended_correct_answers() else 4
    if len(opts) < min_choices:
        raise ValueError(f"line {line_no}: 選択肢欠け year={year} no={qno}")
    max_choice = len(opts)

    inv = norm(row.get("is_invalidated", "")).upper() == "TRUE"
    cor_raw = norm(row.get("correct"))
    cor = parse_correct(cor_raw, max_choice=max_choice)
    if cor is None and not inv:
        if extended_correct_answers() and is_valid_correct(cor_raw, max_choice=max_choice):
            return None
        raise ValueError(f"line {line_no}: 正答なし year={year} no={qno}")

    text = build_plain_text(row)
    exp = norm(row.get("explanation")) or "（解説は未入力です。）"
    page = past_page_dict(row, line_no)
    exp_html = build_explanation_html(page, row)

    qid = year * 100 + qno
    return {
        "id": qid,
        "year": year,
        "num": qno,
        "field": field,
        "text": text,
        "opts": opts,
        "ans": 0 if cor is None else cor,
        "exp": exp,
        "expHtml": exp_html,
    }


def level_from_tags(tags: str) -> int:
    m = re.search(r"level(\d)", norm(tags))
    if m:
        lv = int(m.group(1))
        if lv in (1, 2, 3):
            return lv
    return 1


def practice_exp_fields(row: dict, line_no: int) -> tuple[str, str]:
    """SPA 用: プレーンテキスト（短い要約）と構造化 HTML 解説。"""
    page = practice_page_dict(row, line_no)
    page_ext = {**page, "year": 0, "is_invalidated": False, "is_exempt": False}
    exp_html = build_explanation_html(page_ext, row)
    summary = norm(row.get("explanation_summary"))
    lead = norm(row.get("explanation"))
    if summary and lead and lead != summary:
        # ○×一問一答など、プレーンテキストしか出せない画面でも要点が伝わるよう「要約＋一言説明」にする
        exp_plain = summary + lead
    else:
        exp_plain = summary or _o4_explanation_lead(lead) or "（解説は未入力です。）"
    return exp_plain, exp_html


def practice_row_to_obj(row: dict, line_no: int) -> dict | None:
    """実践演習 CSV（exam_year なし）。year は常に PRACTICE_POOL_YEAR。"""
    if norm(row.get("is_invalidated", "")).upper() == "TRUE":
        return None
    qno = int(row["question_no"])
    cat = norm(row.get("category"))
    field = CATEGORY_TO_FIELD.get(cat)
    if not field:
        raise ValueError(f"practice_questions.csv line {line_no}: 未対応の category={cat!r}")

    opts = collect_choice_texts(row)
    min_choices = 2 if extended_correct_answers() else 4
    if len(opts) < min_choices:
        raise ValueError(f"practice_questions.csv line {line_no}: 選択肢欠け no={qno}")
    max_choice = len(opts)

    cor_raw = norm(row.get("correct"))
    cor = parse_correct(cor_raw, max_choice=max_choice)
    if cor is None:
        if extended_correct_answers() and is_valid_correct(cor_raw, max_choice=max_choice):
            return None
        raise ValueError(f"practice_questions.csv line {line_no}: 正答なし no={qno}")

    text = build_plain_text(row)
    exp, exp_html = practice_exp_fields(row, line_no)
    qid = PRACTICE_ID_BASE + qno
    qtype = norm(row.get("type", "")).lower()
    if qtype not in ("marubatsu", "single"):
        qtype = "marubatsu" if len(opts) == 2 else "single"
    return {
        "id": qid,
        "year": PRACTICE_POOL_YEAR,
        "num": qno,
        "field": field,
        "text": text,
        "opts": opts,
        "ans": 0 if cor is None else cor,
        "exp": exp,
        "expHtml": exp_html,
        "level": level_from_tags(row.get("tags", "")),
        "tags": norm(row.get("tags", "")),
        "qtype": "marubatsu" if qtype == "marubatsu" else "choice",
        "publicPath": f"q/practice/p{qno:03d}/index.html",
    }


def load_practice_questions() -> list[dict]:
    if not PRACTICE_CSV.is_file():
        return []
    text = PRACTICE_CSV.read_text(encoding="utf-8-sig")
    rows = list(csv.DictReader(text.splitlines()))
    out: list[dict] = []
    for i, row in enumerate(rows, start=2):
        o = practice_row_to_obj(row, i)
        if o is None:
            continue
        out.append(o)
    return out


def write_practice_js(practice_objs: list[dict]) -> None:
    """index.html の実践演習 UI 用データを出力する。

    解説 HTML（expHtml）は exam-site-data-practice-exp.js（window.PRACTICE_EXP_HTML = {id: html}）に分け、
    index.html が表示後に遅延読み込みする。問題文・選択肢・正答・短い解説（exp）は本体に残す。
    """
    import hashlib

    by_level: dict[int, list[dict]] = {1: [], 2: [], 3: []}
    exp_map: dict[str, str] = {}
    for obj in practice_objs:
        q = dict(obj)
        lv = int(q.pop("level", 1))
        exp_html = q.pop("expHtml", "") or ""
        if exp_html:
            exp_map[str(q["id"])] = exp_html
        if lv not in by_level:
            lv = 1
        by_level[lv].append(q)
    compact = {"ensure_ascii": False, "separators": (",", ":")}
    exp_body = json.dumps(exp_map, **compact)
    exp_version = hashlib.sha1(exp_body.encode("utf-8")).hexdigest()[:10]
    OUT_PRACTICE_EXP_JS.write_text(
        "/* AUTO-GENERATED by tools/csv_to_exam_site_past_js.py — 実践演習の解説 HTML（index.html が遅延読み込み） */\n"
        f"window.PRACTICE_EXP_HTML={exp_body};\n",
        encoding="utf-8",
    )
    lines = [
        "/* AUTO-GENERATED by tools/csv_to_exam_site_past_js.py — data/practice_questions.csv を編集し再生成 */",
        f"const CSV_IMPORTED_PRACTICE_QUESTION_COUNT = {len(practice_objs)};",
        f'const PRACTICE_EXP_VERSION = "{exp_version}";',
        "const PRACTICE_QUESTIONS = " + json.dumps(by_level, **compact) + ";",
    ]
    payload = "\n".join(lines) + "\n"
    OUT_PRACTICE_JS.write_text(payload, encoding="utf-8")


def main() -> int:
    if not DATA_CSV.is_file():
        print(f"入力がありません: {DATA_CSV}", file=sys.stderr)
        return 1
    text = DATA_CSV.read_text(encoding="utf-8-sig")
    rows = list(csv.DictReader(text.splitlines()))
    objs: list[dict] = []
    year_labels: dict[int, str] = {}
    for i, row in enumerate(rows, start=2):
        o = row_to_obj(row, i)
        if o is None:
            continue
        objs.append(o)
        y = o["year"]
        wl = norm(row.get("exam_wareki"))
        if y not in year_labels:
            year_labels[y] = f"{y}年"

    practice_objs = load_practice_questions()
    write_practice_js(practice_objs)
    practice_years = [PRACTICE_POOL_YEAR] if practice_objs else []

    lines = [
        "// AUTO-GENERATED by tools/csv_to_exam_site_past_js.py — "
        "data/past_questions.csv を編集し再生成（実践演習は exam-site-data-practice.js）",
        f"const CSV_IMPORTED_PAST_YEAR_COUNT = {len(year_labels)};",
        "const CSV_IMPORTED_YEAR_LABELS = " + json.dumps(year_labels, ensure_ascii=False) + ";",
        "const CSV_IMPORTED_PRACTICE_POOL_YEARS = " + json.dumps(practice_years, ensure_ascii=False) + ";",
        "const CSV_IMPORTED_QUESTIONS = [",
    ]
    for o in objs:
        lines.append("  " + json.dumps(o, ensure_ascii=False) + ",")
    lines.append("];")
    lines.append("")
    lines.append("if (typeof applyCsvImportedQuestions === 'function') {")
    lines.append("  applyCsvImportedQuestions();")
    lines.append("}")
    lines.append("")

    payload = "\n".join(lines)
    OUT_JS.write_text(payload, encoding="utf-8")
    print(
        f"Wrote {OUT_JS} (過去問 {len(objs)} 問, 実践演習 {len(practice_objs)} 問, 年度ラベル {len(year_labels)})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
