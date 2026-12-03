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
  python3 tools/exam_subjects.py propose
      特別会員二種タグを付ける候補の下書き一覧（docs/audit/tokubetsu-tier2s-candidates.csv）を作る。
      問題データは変更しない。
  python3 tools/exam_subjects.py groups
      範囲の確定後に決める問題のまとまり（reviewGroups）と、確認すること・今の判断を表示する。
  python3 tools/exam_subjects.py decide <まとまり> <yes|no|unknown>
      確認の答え（ある／ない／わからない）を入れると、まとまりの問題の判断をまとめて書き換える。
      例: python3 tools/exam_subjects.py decide shinyo no
      範囲を確認しないまま運営者の判断で決めるときは include（出す）／exclude（出さない）を入れる
      （記録には「範囲は未確認」と残る）。

特別会員二種の安全装置（validate で常に確認。範囲の定義は data/tokubetsu_scope.json）:
  - 範囲が未確定（status が confirmed でない）うちは、問題に「特別会員二種」タグを付けられない。
    site-config.json に特別会員二種の区分を足すこともできない。
  - タグを付けた問題は、範囲外の科目・区分で正解が変わる問題（excludedQuestions）であってはならない。
  - 外務員の区分や試験範囲に触れている問題・要確認の問題（reviewQuestions）は、
    人が確認した記録（reviewed: 問題文と解説のハッシュ・判断・メモ）で判断が ok でないとタグを付けられない。
    判断（decision）は ok（特別会員でも出せる）／exclude（出さない）／scope（範囲の確定後に決める）。
    確認後に文章を直した場合はハッシュが変わるので、もう一度確認が必要になる。
  - 範囲を確定（confirmed）にするときは、判断が scope（範囲の確定後に決める）の問題が残っていてはならない。

注意:
  - tools/import_orig_questions_to_practice_csv.py は決まった列だけを書き出すため、
    実行すると exam_subject 列が消える。消えた場合は validate がエラーで止める。
  - 科目名は日本証券業協会（JSDA）公式の出題科目名をそのまま使う（略称は使わない）。
    出典: https://www.jsda.or.jp/gaimuin/shiken.html 「試験の概要」
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PRACTICE_CSV = ROOT / "data" / "practice_questions.csv"
COLUMN = "exam_subject"
SCOPE_JSON = ROOT / "data" / "tokubetsu_scope.json"
SITE_CONFIG_JSON = ROOT / "site-config.json"
SUBJECT_REVIEW_CSV = ROOT / "docs" / "audit" / "tokubetsu-subject-review.csv"
CANDIDATES_CSV = ROOT / "docs" / "audit" / "tokubetsu-tier2s-candidates.csv"

# 人が確認した結果（data/tokubetsu_scope.json の reviewed の decision）
DECISIONS: dict[str, str] = {
    "ok": "特別会員でも出せる",
    "exclude": "特別会員には出さない",
    "scope": "範囲の確定後に決める",
}

# 確認の対象にする文章の列（問題文・選択肢・解説）
TEXT_FIELDS: tuple[str, ...] = (
    "stem", "preamble",
    "statement_a", "statement_b", "statement_c", "statement_d",
    "choice_1", "choice_2", "choice_3", "choice_4", "choice_5",
    "explanation", "explanation_summary", "explanation_correct",
    "explanation_choices", "explanation_point",
)
# 外務員の区分（一種・二種・特別会員）や試験範囲に触れている記述。
# 「第一種金融商品取引業」（業者の区分）や「〜の一種」（種類の意味）は対象外。
TIER_TEXT_RE = re.compile(
    r"(?<!第)(?:一種|二種)(?:外務員|・二種|・一種|の試験|試験|の範囲)"
    r"|特別会員|正会員|試験範囲|出題範囲|外務員資格|外務員の(?:種類|資格)"
)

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


def allowed_subjects(row: dict[str, str], scope: dict | None = None) -> tuple[str, ...]:
    tags = _tags(row)
    if "一種" in tags:
        return SUBJECTS_TIER1
    if scope and str(scope.get("tierTag") or "") in tags:
        return SUBJECTS_TIER2 + tuple(scope.get("additionalSubjects") or ())
    return SUBJECTS_TIER2


def load_scope(path: Path = SCOPE_JSON) -> dict | None:
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def text_hash(row: dict[str, str]) -> str:
    """問題文・選択肢・解説のハッシュ（確認した後に文章が変わったかを見分ける）。"""
    blob = "\x1f".join(str(row.get(f) or "") for f in TEXT_FIELDS)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:12]


def tier_text_hits(row: dict[str, str]) -> list[str]:
    hits: list[str] = []
    for f in TEXT_FIELDS:
        s = str(row.get(f) or "")
        for m in TIER_TEXT_RE.finditer(s):
            a = max(0, m.start() - 20)
            hits.append(f"[{f}]…{s[a:m.end() + 20]}…".replace("\n", " "))
    return hits


def review_reasons(row: dict[str, str], scope: dict) -> list[str]:
    """タグを付ける前に人の確認が必要な理由。"""
    qno = str(row.get("question_no") or "").strip()
    reasons: list[str] = []
    if tier_text_hits(row):
        reasons.append("問題文か解説が外務員の区分・試験範囲に触れている")
    note = (scope.get("reviewQuestions") or {}).get(qno)
    if note:
        reasons.append(str(note))
    return reasons


def _practice_tiers_from_config(path: Path = SITE_CONFIG_JSON) -> list[dict]:
    if not path.is_file():
        return []
    cfg = json.loads(path.read_text(encoding="utf-8"))
    return list(((cfg.get("questionModes") or {}).get("practiceTiers")) or [])


def validate_scope(
    rows: list[dict[str, str]],
    scope: dict | None,
    tiers: list[dict],
    rel: object = "data/practice_questions.csv",
) -> list[str]:
    """特別会員二種の安全装置。"""
    if scope is None:
        # 範囲の定義が無いのに、タグや区分があるのは誤り
        if any("特別会員二種" in _tags(r) for r in rows):
            return [f"{rel}: 「特別会員二種」タグがありますが、data/tokubetsu_scope.json がありません"]
        return []
    errors: list[str] = []
    srel = "data/tokubetsu_scope.json"
    tier_tag = str(scope.get("tierTag") or "").strip()
    base_tag = str(scope.get("baseTag") or "").strip()
    status = str(scope.get("status") or "").strip()
    if not tier_tag or not base_tag:
        return [f"{srel}: tierTag と baseTag は必須です"]
    if status not in ("unconfirmed", "confirmed"):
        errors.append(f"{srel}: status は unconfirmed か confirmed にしてください（今: {status!r}）")
    confirmed = status == "confirmed"
    if confirmed:
        c = scope.get("confirmed") or {}
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(c.get("date") or "")):
            errors.append(f"{srel}: confirmed にするには confirmed.date（YYYY-MM-DD）が必要です")
        if not [s for s in (c.get("sources") or []) if str(s).strip()]:
            errors.append(f"{srel}: confirmed にするには confirmed.sources（出典）が必要です")

    for subj in scope.get("excludedSubjects") or {}:
        if subj not in SUBJECTS_TIER2:
            errors.append(f"{srel}: excludedSubjects の「{subj}」は公式の出題科目名ではありません")
    for subj in scope.get("additionalSubjects") or []:
        if subj in SUBJECTS_TIER1:
            errors.append(f"{srel}: additionalSubjects の「{subj}」は既存の科目名です")

    by_qno = {str(r.get("question_no") or "").strip(): r for r in rows}
    for key in ("excludedQuestions", "reviewQuestions", "reviewed"):
        for qno in scope.get(key) or {}:
            r = by_qno.get(str(qno))
            if r is None:
                errors.append(f"{srel}: {key} の問{qno} は practice_questions.csv にありません")
            elif not ({base_tag, tier_tag} & _tags(r)):
                errors.append(f"{srel}: {key} の問{qno} は{base_tag}の問題ではありません")
    for qno, rec in (scope.get("reviewed") or {}).items():
        if not isinstance(rec, dict) or not str(rec.get("hash") or "").strip() or not str(rec.get("note") or "").strip():
            errors.append(f"{srel}: reviewed の問{qno} には hash と note（確認結果）が必要です")
        elif rec.get("decision") not in DECISIONS:
            errors.append(f"{srel}: reviewed の問{qno} の decision は {' / '.join(DECISIONS)} のどれかにしてください")

    reviewed_all = scope.get("reviewed") or {}
    for gid, g in (scope.get("reviewGroups") or {}).items():
        for k in ("ifYes", "ifNo", "ifUnknown"):
            if g.get(k) not in DECISIONS or g.get(k) == "scope":
                errors.append(f"{srel}: reviewGroups の {gid} の {k} は ok か exclude にしてください")
        decs = set()
        for qno in g.get("questions") or []:
            rec = reviewed_all.get(str(qno))
            if not isinstance(rec, dict):
                errors.append(f"{srel}: reviewGroups の {gid} の問{qno} に reviewed の記録がありません")
            else:
                decs.add(rec.get("decision"))
        if len(decs) > 1:
            errors.append(f"{srel}: reviewGroups の {gid} の問題の判断がそろっていません（{'・'.join(sorted(map(str, decs)))}）")
    if confirmed:
        pending = sorted((q for q, rec in reviewed_all.items() if isinstance(rec, dict) and rec.get("decision") == "scope"), key=int)
        if pending:
            errors.append(
                f"{srel}: 範囲を確定にするなら、判断が「範囲の確定後に決める」の問題を先に決めてください"
                f"（{len(pending)} 問。python3 tools/exam_subjects.py groups で確認）"
            )

    # 学習アプリの区分の設定
    for i, t in enumerate(tiers):
        if str(t.get("tag") or "").strip() != tier_tag:
            continue
        if not confirmed:
            errors.append(
                f"site-config.json: 区分「{tier_tag}」がありますが、試験範囲が未確定です"
                f"（{srel} の status が confirmed ではありません）"
            )
        if not t.get("secondary"):
            errors.append(f"site-config.json: 区分「{tier_tag}」には \"secondary\": true が必要です")
        if any(not u.get("secondary") for u in tiers[i + 1:]):
            # 問題ページの試験名（tools/q_page_seo.py）は設定の並び順で最初に一致した区分を使うため
            errors.append(f"site-config.json: 区分「{tier_tag}」は、一種・二種などの区分より後ろに置いてください")

    # タグを付けた問題
    tagged = [r for r in rows if tier_tag in _tags(r)]
    if tagged and not confirmed:
        errors.append(
            f"{rel}: 「{tier_tag}」タグの問題が {len(tagged)} 問ありますが、試験範囲が未確定です"
            f"（{srel} の status が confirmed ではありません）"
        )
    excluded_subjects = scope.get("excludedSubjects") or {}
    excluded_q = scope.get("excludedQuestions") or {}
    reviewed = scope.get("reviewed") or {}
    for r in tagged:
        qno = str(r.get("question_no") or "").strip()
        subj = str(r.get(COLUMN) or "").strip()
        if "一種" in _tags(r):
            errors.append(f"{rel} 問{qno}: 一種の問題に「{tier_tag}」タグは付けられません")
        if subj in excluded_subjects:
            errors.append(f"{rel} 問{qno}: 科目「{subj}」は特別会員二種の範囲外です（{excluded_subjects[subj]}）")
        if qno in excluded_q:
            errors.append(f"{rel} 問{qno}: 特別会員二種には出せない問題です（{excluded_q[qno]}）")
        reasons = review_reasons(r, scope)
        if reasons:
            rec = reviewed.get(qno)
            if not isinstance(rec, dict):
                errors.append(f"{rel} 問{qno}: 確認の記録がありません（{' / '.join(reasons)}）。{srel} の reviewed に追加してください")
            elif str(rec.get("hash") or "") != text_hash(r):
                errors.append(
                    f"{rel} 問{qno}: 確認した後に問題文か解説が変わっています。もう一度確認して"
                    f" reviewed の hash を {text_hash(r)} にしてください"
                )
            elif rec.get("decision") != "ok":
                errors.append(f"{rel} 問{qno}: 確認の結果は「{DECISIONS.get(rec.get('decision'), '?')}」です（{rec.get('note')}）")
    return errors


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


def validate(
    path: Path = PRACTICE_CSV,
    scope_path: Path = SCOPE_JSON,
    config_path: Path = SITE_CONFIG_JSON,
) -> list[str]:
    fieldnames, rows = read_practice(path)
    scope = load_scope(scope_path)
    required_tags = REQUIRED_TAGS + ((str(scope.get("tierTag")),) if scope and scope.get("tierTag") else ())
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
            if any(t in tags for t in required_tags):
                errors.append(f"{rel} 問{qno}（{i}行目）: {COLUMN} が空です")
            continue
        if subj not in allowed_subjects(row, scope):
            errors.append(f"{rel} 問{qno}（{i}行目）: {COLUMN}「{subj}」は公式の出題科目名ではありません")
    errors.extend(validate_scope(rows, scope, _practice_tiers_from_config(config_path), rel))
    return errors


def propose(out_path: Path = CANDIDATES_CSV) -> int:
    """特別会員二種タグを付ける候補の下書き一覧を作る（問題データは変更しない）。"""
    scope = load_scope()
    if scope is None:
        raise SystemExit("data/tokubetsu_scope.json がありません")
    _, rows = read_practice()
    confidence: dict[str, str] = {}
    if SUBJECT_REVIEW_CSV.is_file():
        for r in csv.DictReader(io.StringIO(SUBJECT_REVIEW_CSV.read_text(encoding="utf-8-sig"), newline="")):
            confidence[str(r.get("question_no") or "").strip()] = str(r.get("confidence") or "").strip()
    base_tag = str(scope["baseTag"])
    excluded_subjects = scope.get("excludedSubjects") or {}
    excluded_q = scope.get("excludedQuestions") or {}
    reviewed = scope.get("reviewed") or {}
    out_rows: list[dict[str, str]] = []
    for r in rows:
        tags = _tags(r)
        if base_tag not in tags or "一種" in tags:
            continue
        if str(r.get("is_invalidated") or "").strip().upper() == "TRUE":
            continue
        qno = str(r.get("question_no") or "").strip()
        subj = str(r.get(COLUMN) or "").strip()
        notes: list[str] = []
        if subj in excluded_subjects:
            proposal = "対象外"
            notes.append(f"科目が範囲外: {excluded_subjects[subj]}")
        elif qno in excluded_q:
            proposal = "対象外"
            notes.append(str(excluded_q[qno]))
        else:
            reasons = review_reasons(r, scope)
            if confidence.get(qno) == "L":
                reasons.append("科目の判定の確信度が低い")
            rec = reviewed.get(qno)
            fresh = isinstance(rec, dict) and rec.get("hash") == text_hash(r)
            if isinstance(rec, dict) and not fresh:
                proposal = "要確認"
                notes.append("確認した後に問題文か解説が変わった")
                notes.extend(reasons)
            elif fresh and rec.get("decision") == "exclude":
                proposal = "対象外"
                notes.append(f"確認済み（出さない）: {rec.get('note')}")
            elif fresh and rec.get("decision") == "scope":
                proposal = "範囲待ち"
                notes.append(f"確認済み（範囲の確定後に決める）: {rec.get('note')}")
            elif fresh:
                proposal = "候補"
                notes.append(f"確認済み: {rec.get('note')}")
            elif reasons:
                proposal = "要確認"
                notes.extend(reasons)
            else:
                proposal = "候補"
        hits = tier_text_hits(r)
        out_rows.append({
            "question_no": qno,
            "exam_subject": subj,
            "subject_confidence": confidence.get(qno, ""),
            "proposal": proposal,
            "notes": " / ".join(notes),
            "text_hash": text_hash(r),
            "tier_text": " ／ ".join(hits[:3]) + (f" ほか{len(hits) - 3}件" if len(hits) > 3 else ""),
            "stem": str(r.get("stem") or "").replace("\n", " ")[:80],
        })
    out = io.StringIO(newline="")
    w = csv.DictWriter(out, fieldnames=list(out_rows[0].keys()) if out_rows else ["question_no"], lineterminator="\n")
    w.writeheader()
    w.writerows(out_rows)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(("\ufeff" + out.getvalue()).encode("utf-8"))
    from collections import Counter
    c = Counter(x["proposal"] for x in out_rows)
    print(
        f"{out_path.relative_to(ROOT)}: {len(out_rows)} 問"
        f"（候補 {c.get('候補', 0)}／範囲待ち {c.get('範囲待ち', 0)}／要確認 {c.get('要確認', 0)}／対象外 {c.get('対象外', 0)}）"
        f" ※範囲は {scope.get('status')}"
    )
    return 0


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


ANSWERS = {"yes": ("ifYes", "ある"), "no": ("ifNo", "ない"), "unknown": ("ifUnknown", "わからない")}
# 範囲を確認しないまま、運営者の判断で決める場合（記録には「範囲は未確認」と残す）
OWNER_ANSWERS = {"include": "ok", "exclude": "exclude"}


def show_groups(scope_path: Path = SCOPE_JSON) -> int:
    scope = load_scope(scope_path) or {}
    reviewed = scope.get("reviewed") or {}
    for gid, g in (scope.get("reviewGroups") or {}).items():
        qs = [str(q) for q in g.get("questions") or []]
        decs = {str((reviewed.get(q) or {}).get("decision")) for q in qs}
        now = "・".join(DECISIONS.get(d, d) for d in sorted(decs))
        print(f"■ {gid}：{g.get('label')}（{len(qs)} 問）")
        print(f"   確認すること: {g.get('check')}")
        print(f"   今の判断: {now}")
        print(
            f"   答えごとの判断: ある→{DECISIONS[g['ifYes']]}／ない→{DECISIONS[g['ifNo']]}"
            f"／わからない→{DECISIONS[g['ifUnknown']]}（{g.get('unknownReason', '')}）"
        )
        notes = sorted({str((reviewed.get(q) or {}).get("note") or "") for q in qs})
        if len(notes) == 1 and notes[0]:
            print(f"   記録: {notes[0]}")
        print(f"   入れ方: python3 tools/exam_subjects.py decide {gid} yes|no|unknown（運営者の判断なら include|exclude）")
    return 0


def decide(gid: str, answer: str, scope_path: Path = SCOPE_JSON, practice_path: Path = PRACTICE_CSV, date: str | None = None) -> int:
    """確認の答えを入れて、まとまりの問題の判断をまとめて書き換える。"""
    import datetime

    if answer not in ANSWERS and answer not in OWNER_ANSWERS:
        raise SystemExit(f"答えは {' / '.join([*ANSWERS, *OWNER_ANSWERS])} のどれかにしてください")
    raw = scope_path.read_text(encoding="utf-8")
    scope = json.loads(raw)
    g = (scope.get("reviewGroups") or {}).get(gid)
    if not g:
        raise SystemExit(f"まとまり「{gid}」がありません（{' / '.join(scope.get('reviewGroups') or {})}）")
    if answer in OWNER_ANSWERS:
        decision, ja = OWNER_ANSWERS[answer], ""
    else:
        key, ja = ANSWERS[answer]
        decision = g[key]
    _, rows = read_practice(practice_path)
    by = {str(r.get("question_no") or "").strip(): r for r in rows}
    reviewed = scope.setdefault("reviewed", {})
    stale = [q for q in g["questions"] if q in reviewed and reviewed[q].get("hash") != text_hash(by[str(q)])]
    if stale:
        raise SystemExit(
            f"確認した後に問題文か解説が変わった問題があります（問{'・'.join(stale)}）。"
            "先に1問ずつ確認し直してください"
        )
    day = date or datetime.date.today().isoformat()
    if answer in OWNER_ANSWERS:
        why = f"運営者の判断（「{g['check']}」は未確認）"
    else:
        why = f"「{g['check']}」の答えが「{ja}」"
        if answer == "unknown":
            why += f"。{g.get('unknownReason', '')}"
    for q in g["questions"]:
        rec = reviewed.get(str(q)) or {"hash": text_hash(by[str(q)])}
        rec.update(decision=decision, date=day, note=f"{why}のため、{DECISIONS[decision]}（{g['label']}）")
        reviewed[str(q)] = rec
    scope_path.write_text(json.dumps(scope, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"{g['label']}（{len(g['questions'])} 問）の判断を「{DECISIONS[decision]}」にしました")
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
    if len(argv) >= 2 and argv[1] == "propose":
        return propose()
    if len(argv) >= 2 and argv[1] == "groups":
        return show_groups()
    if len(argv) >= 4 and argv[1] == "decide":
        rc = decide(argv[2], argv[3])
        if rc == 0:
            errors = validate()
            for e in errors:
                print("ERROR:", e, file=sys.stderr)
            propose()
            return 1 if errors else 0
        return rc
    if len(argv) >= 3 and argv[1] == "apply":
        return apply(Path(argv[2]).resolve())
    print(__doc__)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
