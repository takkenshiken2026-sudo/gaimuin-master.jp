#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""特別会員二種向けの新しい問題・解説の下書き（data/tokubetsu_draft/questions.json）の検証と書き出し。

下書きは非公開で、ビルドには読み込まれない。計画書: docs/tokubetsu-kaiin-plan.md の Phase 5。

使い方:
  python3 tools/tokubetsu_draft.py check
      下書きを、実践演習と同じ基準で検証する（解説の長さ・書き出し・禁止表現、選択肢と正答、
      問題番号、タグ、科目名、根拠の条文、既存の問題との重複）。
  python3 tools/tokubetsu_draft.py export OUT.csv
      下書きを practice_questions.csv と同じ列の CSV に書き出す（公開作業やテスト用。
      data/ の正本は変更しない）。
"""

from __future__ import annotations

import csv
import difflib
import io
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.correct_answer_format import is_valid_correct  # noqa: E402
from tools.csv_to_exam_site_past_js import CATEGORY_TO_FIELD  # noqa: E402
from tools.exam_subjects import SUBJECTS_TIER2, load_scope, read_practice, review_reasons  # noqa: E402
from tools.practice_explanations_v2 import (  # noqa: E402
    audit_entry,
    entry_to_row_fields,
    load_entries,
)

DRAFT_JSON = ROOT / "data" / "tokubetsu_draft" / "questions.json"
FIRST_NO = 2001  # 特別会員だけの問題の番号帯（2000 番以降はタグで区分を決める）
MB_CHOICES = ("正しい", "誤っている")


def load_draft(path: Path = DRAFT_JSON) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def draft_row(item: dict, fieldnames: list[str]) -> dict[str, str]:
    """下書き1問を practice_questions.csv の1行にする。"""
    row = {k: "" for k in fieldnames}
    row.update({k: str(v) for k, v in item["row"].items()})
    row["question_no"] = str(item["no"])
    row.update(entry_to_row_fields({**item["v2"], "no": str(item["no"])}))
    row["is_invalidated"] = ""
    return row


def check(path: Path = DRAFT_JSON) -> tuple[list[str], list[str]]:
    doc = load_draft(path)
    fieldnames, rows = read_practice()
    existing_nos = {str(r.get("question_no") or "").strip() for r in rows}
    existing_stems = [(r["question_no"], str(r.get("stem") or "")) for r in rows]
    existing_exp = {str(e.get("explanation") or "").strip(): no for no, e in load_entries().items()}
    scope = load_scope() or {}
    tier_tag = str(scope.get("tierTag") or "特別会員二種")
    base_tag = str(scope.get("baseTag") or "二種")
    subjects = set(SUBJECTS_TIER2) | set(doc.get("draftSubjects") or []) | set(scope.get("additionalSubjects") or [])
    excluded_subjects = set((scope.get("excludedSubjects") or {}).keys())
    syllabus_subjects = {
        str(s) for ch in ((scope.get("syllabus") or {}).get("chapters") or []) for s in (ch.get("subjects") or [])
    }

    errors: list[str] = []
    warns: list[str] = []
    seen: set[str] = set()
    seen_exp: dict[str, str] = {}
    for item in doc.get("items") or []:
        no = str(item.get("no") or "")
        where = f"下書き 問{no}"
        if not no.isdigit() or int(no) < FIRST_NO:
            errors.append(f"{where}: 問題番号は {FIRST_NO} 以上にしてください")
        if no in seen:
            errors.append(f"{where}: 問題番号が重複しています")
        if no in existing_nos:
            errors.append(f"{where}: 問題番号が実践演習の問題と重複しています")
        seen.add(no)
        if not [s for s in (item.get("sources") or []) if str(s).strip()]:
            errors.append(f"{where}: 根拠の条文（sources）がありません")

        r = item.get("row") or {}
        qtype = str(r.get("type") or "")
        tags = {t.strip() for t in str(r.get("tags") or "").split(";") if t.strip()}
        if tier_tag not in tags:
            errors.append(f"{where}: タグに「{tier_tag}」がありません")
        if base_tag in tags or "一種" in tags:
            errors.append(f"{where}: 特別会員だけの問題に「{base_tag}」「一種」タグは付けられません")
        if str(r.get("category") or "") not in CATEGORY_TO_FIELD:
            errors.append(f"{where}: category「{r.get('category')}」は使えません（{'・'.join(CATEGORY_TO_FIELD)}）")
        subj = str(r.get("exam_subject") or "")
        if subj not in subjects:
            errors.append(f"{where}: 科目「{subj}」は公式の出題科目名でも draftSubjects でもありません")
        if subj in excluded_subjects:
            warns.append(f"{where}: 科目「{subj}」は data/tokubetsu_scope.json で範囲外（未確定）とされています")
        elif syllabus_subjects and subj not in syllabus_subjects:
            warns.append(f"{where}: 科目「{subj}」は範囲の章立て（syllabus）のどの章にも当たりません")
        if not str(r.get("stem") or "").strip():
            errors.append(f"{where}: 問題文が空です")
        correct = str(r.get("correct") or "")
        if qtype == "marubatsu":
            if (r.get("choice_1"), r.get("choice_2")) != MB_CHOICES or any(r.get(f"choice_{i}") for i in (3, 4, 5)):
                errors.append(f"{where}: 〇×問題の選択肢は「正しい」「誤っている」の2つにしてください")
            if correct not in ("1", "2"):
                errors.append(f"{where}: 〇×問題の正答は 1（正しい）か 2（誤っている）にしてください")
        elif qtype == "single":
            opts = [str(r.get(f"choice_{i}") or "").strip() for i in range(1, 6)]
            if not all(opts):
                errors.append(f"{where}: 五肢選択の選択肢が5つそろっていません")
            if len(set(opts)) != len(opts):
                errors.append(f"{where}: 選択肢に同じ文があります")
            if correct not in ("1", "2", "3", "4", "5"):
                errors.append(f"{where}: 五肢選択の正答は 1〜5 にしてください")
        else:
            errors.append(f"{where}: type は marubatsu か single にしてください")
        if not is_valid_correct(correct):
            errors.append(f"{where}: 正答の書き方が正しくありません")

        full = draft_row(item, fieldnames)
        for level, msg in audit_entry({**item["v2"], "no": no}, full):
            (errors if level == "ERROR" else warns).append(f"{where}: {msg.split(': ', 1)[-1]}")
        exp = str(item["v2"].get("explanation") or "").strip()
        if exp in existing_exp:
            errors.append(f"{where}: 解説の結論が実践演習 問{existing_exp[exp]} と同じです")
        if exp in seen_exp:
            errors.append(f"{where}: 解説の結論が下書き 問{seen_exp[exp]} と同じです")
        seen_exp[exp] = no

        if scope and review_reasons(full, scope):
            warns.append(
                f"{where}: 外務員の区分や試験範囲に触れているため、公開するときは"
                " data/tokubetsu_scope.json の reviewed に確認の記録が必要です（安全装置で止まります）"
            )

        stem = str(r.get("stem") or "")
        for pno, ptext in existing_stems:
            if ptext and difflib.SequenceMatcher(None, stem, ptext).quick_ratio() >= 0.85:
                ratio = difflib.SequenceMatcher(None, stem, ptext).ratio()
                if ratio >= 0.85:
                    warns.append(f"{where}: 問題文が実践演習 問{pno} と似ています（一致率 {ratio:.0%}）")
    return errors, warns


def export(out_path: Path, path: Path = DRAFT_JSON) -> int:
    doc = load_draft(path)
    fieldnames, _ = read_practice()
    out = io.StringIO(newline="")
    w = csv.DictWriter(out, fieldnames=fieldnames, lineterminator="\n")
    w.writeheader()
    for item in doc.get("items") or []:
        w.writerow(draft_row(item, fieldnames))
    out_path.write_bytes(("﻿" + out.getvalue()).encode("utf-8"))
    print(f"{out_path}: {len(doc.get('items') or [])} 問を書き出しました")
    return 0


def main(argv: list[str]) -> int:
    if len(argv) >= 2 and argv[1] == "check":
        errors, warns = check()
        for w in warns:
            print("WARN:", w)
        for e in errors:
            print("ERROR:", e, file=sys.stderr)
        doc = load_draft()
        items = doc.get("items") or []
        n_m = sum(1 for i in items if i["row"].get("type") == "marubatsu")
        print(f"tokubetsu_draft: {len(items)} 問（〇× {n_m}・五肢 {len(items) - n_m}）, {len(errors)} error(s), {len(warns)} warning(s)")
        return 1 if errors else 0
    if len(argv) >= 3 and argv[1] == "export":
        return export(Path(argv[2]).resolve())
    print(__doc__)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
