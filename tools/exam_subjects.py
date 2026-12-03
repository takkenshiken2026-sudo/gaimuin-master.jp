#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""実践演習の「公式の出題科目（exam_subject 列）」の検証と一括反映（証外マスター固有）。

背景: 特別会員二種（銀行・保険など経由の試験）対応の段階1。
      計画書: docs/tokubetsu-kaiin-plan.md

使い方:
  python3 tools/exam_subjects.py validate
      data/practice_questions.csv の exam_subject 列を検証する（build_all.py から呼ばれる）。
  python3 tools/exam_subjects.py apply docs/audit/tokubetsu-subject-review.csv
      確認用一覧の exam_subject を practice_questions.csv に反映する（他の列・書式は変えない）。

注意:
  - tools/import_orig_questions_to_practice_csv.py は決まった列だけを書き出すため、
    実行すると exam_subject 列が消える。消えた場合は validate がエラーで止める。
  - 科目名は日本証券業協会（JSDA）公式の出題科目名をそのまま使う（略称は使わない）。
    出典: https://www.jsda.or.jp/gaimuin/shiken.html 「試験の概要」
"""

from __future__ import annotations

import csv
import io
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PRACTICE_CSV = ROOT / "data" / "practice_questions.csv"
COLUMN = "exam_subject"

# JSDA 公式：二種外務員資格試験の出題科目（14科目）
SUBJECTS_TIER2: tuple[str, ...] = (
    # 法令・諸規則
    "金融商品取引法及び関係法令",
    "金融商品の勧誘・販売に関係する法律",
    "協会定款・諸規則",
    "取引所定款・諸規則",
    # 商品業務
    "株式業務",
    "債券業務",
    "投資信託及び投資法人に関する業務",
    "付随業務",
    # 関連科目
    "証券市場の基礎知識",
    "株式会社法概論",
    "経済・金融・財政の常識",
    "財務諸表と企業分析",
    "証券税制",
    "セールス業務",
)
# 一種は二種の科目＋デリバティブ取引
SUBJECTS_TIER1: tuple[str, ...] = SUBJECTS_TIER2 + ("デリバティブ取引",)

# 科目が必須の区分（タグ）。一種は将来（特別会員一種に対応する場合）に追加する
REQUIRED_TAGS: tuple[str, ...] = ("二種",)


def _tags(row: dict[str, str]) -> set[str]:
    return {t.strip() for t in str(row.get("tags") or "").split(";") if t.strip()}


def allowed_subjects(row: dict[str, str]) -> tuple[str, ...]:
    return SUBJECTS_TIER1 if "一種" in _tags(row) else SUBJECTS_TIER2


def read_practice(path: Path = PRACTICE_CSV) -> tuple[list[str], list[dict[str, str]]]:
    text = path.read_text(encoding="utf-8-sig")
    reader = csv.DictReader(io.StringIO(text, newline=""))
    rows = list(reader)
    return list(reader.fieldnames or []), rows


def write_practice(fieldnames: list[str], rows: list[dict[str, str]], path: Path = PRACTICE_CSV) -> None:
    # 既存ファイルと同じ書式（BOM付き UTF-8・LF・最小限のクォート）で書き出す
    out = io.StringIO(newline="")
    writer = csv.DictWriter(out, fieldnames=fieldnames, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    path.write_bytes(("﻿" + out.getvalue()).encode("utf-8"))


def validate(path: Path = PRACTICE_CSV) -> list[str]:
    fieldnames, rows = read_practice(path)
    rel = path.relative_to(ROOT) if path.is_relative_to(ROOT) else path
    if COLUMN not in fieldnames:
        return [
            f"{rel}: {COLUMN} 列がありません。"
            "tools/import_orig_questions_to_practice_csv.py の実行で消えた可能性があります"
            "（git で直前の版に戻してください）"
        ]
    errors: list[str] = []
    for i, row in enumerate(rows, start=2):
        qno = str(row.get("question_no") or "").strip()
        subj = str(row.get(COLUMN) or "").strip()
        tags = _tags(row)
        if not subj:
            if any(t in tags for t in REQUIRED_TAGS):
                errors.append(f"{rel} 問{qno}（{i}行目）: {COLUMN} が空です")
            continue
        if subj not in allowed_subjects(row):
            errors.append(f"{rel} 問{qno}（{i}行目）: {COLUMN}「{subj}」は公式の出題科目名ではありません")
    return errors


def apply(review_path: Path, path: Path = PRACTICE_CSV) -> int:
    review_rows = list(csv.DictReader(io.StringIO(review_path.read_text(encoding="utf-8-sig"), newline="")))
    mapping: dict[str, str] = {}
    for r in review_rows:
        qno = str(r.get("question_no") or "").strip()
        subj = str(r.get(COLUMN) or "").strip()
        if not qno or not subj:
            continue
        if qno in mapping:
            raise SystemExit(f"{review_path}: 問{qno} が重複しています")
        mapping[qno] = subj

    fieldnames, rows = read_practice(path)
    if COLUMN not in fieldnames:
        fieldnames.append(COLUMN)
    known = {str(r.get("question_no") or "").strip() for r in rows}
    missing = sorted(set(mapping) - known, key=lambda s: int(s) if s.isdigit() else 0)
    if missing:
        raise SystemExit(f"{review_path}: practice_questions.csv に無い問題番号があります: {', '.join(missing)}")
    changed = 0
    for row in rows:
        qno = str(row.get("question_no") or "").strip()
        new = mapping.get(qno, row.get(COLUMN) or "")
        if (row.get(COLUMN) or "") != new:
            changed += 1
        row[COLUMN] = new
    write_practice(fieldnames, rows, path)
    print(f"{path.relative_to(ROOT)}: {COLUMN} を {changed} 問更新しました（確認用一覧 {len(mapping)} 問）")
    return 0


def main(argv: list[str]) -> int:
    if len(argv) >= 2 and argv[1] == "validate":
        errors = validate()
        if errors:
            for e in errors[:50]:
                print("ERROR:", e, file=sys.stderr)
            if len(errors) > 50:
                print(f"ERROR: ほか {len(errors) - 50} 件", file=sys.stderr)
            return 1
        _, rows = read_practice()
        n = sum(1 for r in rows if str(r.get(COLUMN) or "").strip())
        print(f"exam_subjects: OK（科目あり {n} 問）")
        return 0
    if len(argv) >= 3 and argv[1] == "apply":
        return apply(Path(argv[2]).resolve())
    print(__doc__)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
