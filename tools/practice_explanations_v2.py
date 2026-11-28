#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""実践演習の解説 v2（全面書き直し版）の正本ローダー・CSV 反映・品質監査。

正本: data/practice_explanations_v2/*.json（1 ファイル = 1 バッチ。問ごとに手書き）

各要素のスキーマ:
    {
      "no": "1",                       # question_no
      "summary": "ひとことで（10〜40字）",
      "explanation": "結論（40〜160字）",
      "correct": ["正解の理由 段落1", "段落2", ...],   # 合計 200 字以上
      "choices": {"2": "誤肢の理由", ...},             # 五肢のみ・正答以外の全肢
      "point": "覚え方・ひっかけ注意（40字以上）",
      "fix": {"stem": "...", "choice_3": "...", "correct": "2"},  # 任意: 問題側の修正
      "fix_note": "修正理由"                             # fix がある場合は必須
    }

使い方:
    python3 tools/practice_explanations_v2.py apply   # 正本 → data/practice_questions.csv
    python3 tools/practice_explanations_v2.py audit   # 品質チェック（ERROR 0 必須）
    python3 tools/practice_explanations_v2.py status  # 進捗
"""

from __future__ import annotations

import csv
import json
import re
import sys
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
V2_DIR = ROOT / "data" / "practice_explanations_v2"
CSV_PATH = ROOT / "data" / "practice_questions.csv"

FIX_FIELDS = {
    "stem",
    "choice_1",
    "choice_2",
    "choice_3",
    "choice_4",
    "choice_5",
    "correct",
    "tags",
}

BANNED_PATTERNS = [
    (re.compile(r"第\d+問"), "他の問題番号への参照（第N問）"),
    (re.compile(r"設問の求め方と照らすと"), "自動補完の定型句"),
    (re.compile(r"の正答とは別で"), "旧定型句「(N)の正答とは別で」"),
    (re.compile(r"記述は正しいです|記述は誤りです"), "禁止定型句"),
    (re.compile(r"定番の誤答"), "禁止定型句"),
    (re.compile(r"接続します"), "旧定型句「〜と接続します」"),
]

MIN_CORRECT_TOTAL = 200  # 〇×（五肢は「他の選択肢」があるため 150）
MIN_CORRECT_TOTAL_SINGLE = 150
MIN_CHOICE = 50
MIN_POINT = 40


def _iter_files() -> list[Path]:
    if not V2_DIR.is_dir():
        return []
    return sorted(V2_DIR.glob("*.json"))


def load_entries() -> dict[str, dict]:
    out: dict[str, dict] = {}
    for path in _iter_files():
        data = json.loads(path.read_text(encoding="utf-8"))
        for ent in data:
            no = str(ent["no"]).strip()
            if no in out:
                raise ValueError(f"{path.name}: 問 {no} が重複しています")
            ent = dict(ent)
            ent["_file"] = path.name
            out[no] = ent
    return out


def _norm(s: object) -> str:
    return re.sub(r"\s+", " ", str(s or "")).strip()


def encode_choices(choices: dict[str, str]) -> str:
    parts = []
    for k in sorted(choices, key=lambda x: int(x)):
        parts.append(f"{int(k)}:{_norm(choices[k])}")
    return ";".join(parts)


def decode_choices(text: str) -> dict[int, str]:
    out: dict[int, str] = {}
    for part in (text or "").split(";"):
        m = re.match(r"\s*(\d+)\s*:(.*)$", part, re.S)
        if m:
            out[int(m.group(1))] = m.group(2).strip()
    return out


def entry_to_row_fields(ent: dict) -> dict[str, str]:
    return {
        "explanation": _norm(ent["explanation"]),
        "explanation_summary": _norm(ent["summary"]),
        "explanation_correct": "\n\n".join(_norm(p) for p in ent["correct"] if _norm(p)),
        "explanation_choices": encode_choices(ent.get("choices") or {}),
        "explanation_point": _norm(ent["point"]),
    }


@lru_cache(maxsize=1)
def v2_explanation_keys() -> frozenset[str]:
    """v2 で書き直し済みの行を判定するキー（explanation 本文）。"""
    try:
        ents = load_entries()
    except Exception:  # noqa: BLE001 - 表示側は壊さない
        return frozenset()
    return frozenset(_norm(e.get("explanation")) for e in ents.values())


def is_v2_row(row: dict) -> bool:
    exp = _norm(row.get("explanation"))
    return bool(exp) and exp in v2_explanation_keys()


# ---------------------------------------------------------------- 表示


def _esc(s: str) -> str:
    import html

    return html.escape(s, quote=False)


def build_v2_explanation_html(row: dict) -> str:
    """v2 行の解説 HTML（静的ページ・SPA 共通）。"""
    summary = _norm(row.get("explanation_summary"))
    lead = _norm(row.get("explanation"))
    paras = [p.strip() for p in re.split(r"\n\s*\n", row.get("explanation_correct") or "") if p.strip()]
    point = _norm(row.get("explanation_point"))
    is_single = _norm(row.get("type")) != "marubatsu"
    notes = decode_choices(row.get("explanation_choices") or "") if is_single else {}

    parts: list[str] = ['<div class="q-exp q-exp-v2">']
    lead_bits = []
    if summary:
        lead_bits.append(f"<strong>{_esc(summary)}</strong>")
    if lead:
        lead_bits.append(_esc(lead))
    if lead_bits:
        parts.append(f'<p class="q-exp-lead">{"<br>".join(lead_bits)}</p>')
    if paras:
        parts.append(
            '<section class="q-exp-section" aria-labelledby="q-exp-correct-h">'
            '<h3 id="q-exp-correct-h" class="q-exp-h3">正解の理由</h3>'
            + "".join(f"<p>{_esc(p)}</p>" for p in paras)
            + "</section>"
        )
    if notes:
        items = []
        for idx in sorted(notes):
            opt = _norm(row.get(f"choice_{idx}"))
            head = f'<span class="q-exp-choice-num">（{idx}）</span>'
            if opt:
                head += f'<span class="q-exp-choice-text">{_esc(opt)}</span>'
            items.append(
                '<li class="q-exp-choice-item">'
                f'<p class="q-exp-choice-head">{head}</p>'
                f'<p class="q-exp-choice-note">{_esc(notes[idx])}</p></li>'
            )
        parts.append(
            '<section class="q-exp-section" aria-labelledby="q-exp-wrong-h">'
            '<h3 id="q-exp-wrong-h" class="q-exp-h3">他の選択肢</h3>'
            f'<ul class="q-exp-choice-list">{"".join(items)}</ul></section>'
        )
    if point:
        parts.append(
            '<section class="q-exp-section" aria-labelledby="q-exp-point-h">'
            '<h3 id="q-exp-point-h" class="q-exp-h3">覚え方・ひっかけ注意</h3>'
            f"<p>{_esc(point)}</p></section>"
        )
    parts.append("</div>")
    return "\n    ".join(parts)


# ---------------------------------------------------------------- CSV


def _read_csv() -> tuple[list[str], list[dict]]:
    with CSV_PATH.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        return list(reader.fieldnames or []), list(reader)


def _write_csv(fields: list[str], rows: list[dict]) -> None:
    with CSV_PATH.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def cmd_apply() -> int:
    ents = load_entries()
    fields, rows = _read_csv()
    by_no = {r["question_no"]: r for r in rows}
    changed = 0
    for no, ent in ents.items():
        row = by_no.get(no)
        if row is None:
            print(f"[ERROR] 問 {no} が CSV にありません（{ent['_file']}）")
            return 1
        new = entry_to_row_fields(ent)
        for k, v in (ent.get("fix") or {}).items():
            if k not in FIX_FIELDS:
                print(f"[ERROR] 問 {no}: fix に未対応の列 {k}")
                return 1
            new[k] = str(v)
        if any(row.get(k, "") != v for k, v in new.items()):
            row.update(new)
            changed += 1
    _write_csv(fields, rows)
    print(f"practice v2 apply: {len(ents)} 問の正本、{changed} 行を更新しました")
    return 0


def audit_entry(ent: dict, row: dict | None) -> list[tuple[str, str]]:
    issues: list[tuple[str, str]] = []
    no = str(ent.get("no"))

    def err(msg: str) -> None:
        issues.append(("ERROR", f"問 {no}: {msg}"))

    def warn(msg: str) -> None:
        issues.append(("WARN", f"問 {no}: {msg}"))

    for key in ("summary", "explanation", "correct", "point"):
        if not ent.get(key):
            err(f"{key} が空です")
    if issues:
        return issues
    if row is None:
        err("CSV に該当する問がありません")
        return issues

    qtype = _norm(row.get("type"))
    fix = ent.get("fix") or {}
    if fix and not _norm(ent.get("fix_note")):
        err("fix があるのに fix_note がありません")
    correct_no = _norm(fix.get("correct", row.get("correct")))
    n_opts = sum(1 for i in range(1, 6) if _norm(fix.get(f"choice_{i}", row.get(f"choice_{i}"))))

    summary = _norm(ent["summary"])
    if not 6 <= len(summary) <= 45:
        warn(f"summary の長さ {len(summary)} 字（推奨 10〜40 字）")
    exp = _norm(ent["explanation"])
    if len(exp) < 30:
        err(f"explanation が短すぎます（{len(exp)} 字）")
    correct_total = sum(len(_norm(p)) for p in ent["correct"])
    min_total = MIN_CORRECT_TOTAL if qtype == "marubatsu" else MIN_CORRECT_TOTAL_SINGLE
    if correct_total < min_total:
        err(f"正解の理由が短すぎます（{correct_total} 字 < {min_total}）")
    if len(_norm(ent["point"])) < MIN_POINT:
        err(f"point が短すぎます（{len(_norm(ent['point']))} 字）")

    head = _norm(ent["correct"][0])
    if qtype == "marubatsu":
        want = "正しい" if correct_no == "1" else "誤っている"
        if not head.startswith(f"正答は「{want}」"):
            err(f"正解の理由の書き出しが正答と一致しません（正答={want}）")
        if ent.get("choices"):
            err("〇×問題に choices は不要です")
    else:
        if not head.startswith(f"正答は（{correct_no}）"):
            err(f"正解の理由の書き出しが正答（{correct_no}）と一致しません")
        choices = {int(k): v for k, v in (ent.get("choices") or {}).items()}
        want_keys = {i for i in range(1, n_opts + 1) if str(i) != correct_no}
        if set(choices) != want_keys:
            err(f"choices の肢番号 {sorted(choices)} が誤肢 {sorted(want_keys)} と一致しません")
        for k, v in choices.items():
            if len(_norm(v)) < MIN_CHOICE:
                err(f"choices {k} が短すぎます（{len(_norm(v))} 字 < {MIN_CHOICE}）")
            if ";" in v:
                err(f"choices {k} に半角セミコロンは使えません")

    blob = " ".join(
        [summary, exp, " ".join(ent["correct"]), " ".join((ent.get("choices") or {}).values()), ent["point"]]
    )
    for pat, label in BANNED_PATTERNS:
        if pat.search(blob):
            err(f"使用禁止: {label}")
    for p in ent["correct"]:
        p = _norm(p)
        if p and not p.endswith(("。", "）", "」")):
            warn("正解の理由の段落が句点で終わっていません")
    return issues


def cmd_audit() -> int:
    ents = load_entries()
    _, rows = _read_csv()
    by_no = {r["question_no"]: r for r in rows}
    errors = warns = 0
    seen_exp: dict[str, str] = {}
    for no, ent in ents.items():
        for level, msg in audit_entry(ent, by_no.get(no)):
            print(f"[{level}] {ent['_file']}: {msg}")
            if level == "ERROR":
                errors += 1
            else:
                warns += 1
        key = _norm(ent.get("explanation"))
        if key in seen_exp:
            print(f"[ERROR] 問 {no}: explanation が問 {seen_exp[key]} と同一です")
            errors += 1
        seen_exp[key] = no
        row = by_no.get(no)
        if row is not None:
            fields = entry_to_row_fields(ent)
            if any(_norm(row.get(k)) != _norm(v) for k, v in fields.items()):
                print(f"[WARN] 問 {no}: CSV に未反映です（apply を実行してください）")
                warns += 1
    print(f"practice v2 audit: {len(ents)} 問, {errors} error(s), {warns} warning(s)")
    return 1 if errors else 0


def cmd_status() -> int:
    ents = load_entries()
    _, rows = _read_csv()
    total = len(rows)
    done = sum(1 for r in rows if r["question_no"] in ents)
    print(f"v2 書き直し済み: {done} / {total} 問")
    for tier, lo, hi in (("二種", 1, 999), ("一種", 1000, 9999)):
        t = [r for r in rows if lo <= int(r["question_no"]) <= hi]
        d = sum(1 for r in t if r["question_no"] in ents)
        print(f"  {tier}: {d} / {len(t)}")
    return 0


def main(argv: list[str]) -> int:
    cmd = argv[1] if len(argv) > 1 else "status"
    if cmd == "apply":
        return cmd_apply()
    if cmd == "audit":
        return cmd_audit()
    if cmd == "status":
        return cmd_status()
    print(__doc__)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
