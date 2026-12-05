#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""特別会員一種（銀行・保険会社などの社員が会社経由で受ける試験）の範囲の安全装置（証外マスター固有）。

範囲の定義: data/tokubetsu1_scope.json（計画書: docs/tokubetsu-kaiin-plan.md の 4-2）
特別会員一種の範囲は「特別会員二種の範囲（data/tokubetsu_scope.json）＋デリバティブ取引など」。

使い方:
  python3 tools/tokubetsu1_scope.py coverage
      章ごと・論点ごとの問題数を表示する（足りないものに ✗）。
  python3 tools/tokubetsu1_scope.py review
      区分（一種・二種など）や試験範囲に触れている問題のうち、確認の記録が無い／古いものを表示する。
      確認したら data/tokubetsu1_scope.json の reviewed に hash・decision（ok/exclude）・note を書く。

検証（tools/exam_subjects.py validate から呼ばれ、ビルドで止まる）:
  - 「特別会員二種」タグの問題は、excludedInherited に挙げたもの以外、すべて「特別会員一種」タグも持つ
    （特別会員二種の範囲は特別会員一種にすべて含まれるため。新しく作った特別会員二種の問題の付け忘れを防ぐ）。
  - 一種の問題に「特別会員一種」タグを付けられるのは fromTier1 に挙げたものだけ。
    二種の問題は「特別会員二種」経由でしか付けられない（範囲外の株式業務などが入るのを防ぐ）。
  - 特別会員一種用に作った新しい問題（2101番以降）を一種にも出すときは sharedWithTier1 に挙げる。
    挙げた問題は「一種」と「特別会員一種」の両方のタグを持つこと（どちらかの付け忘れを防ぐ）。
  - 科目（exam_subject）は必須で、特別会員二種の範囲外の科目（株式業務など）は付けられない。
  - 章立て（特別会員二種の10章＋このファイルの章）のどの章にも minQuestions 問以上あること。
  - 論点（topics）ごとに minQuestions 問以上あり、特別会員一種で増える問題（2101番以降と fromTier1）は
    どれか1つの論点に入っていること（網羅を確かめるため）。
  - 区分や試験範囲に触れている問題は、人が確認した記録（reviewed）の hash が今の文章と一致し、
    decision が ok であること。
  - site-config.json に特別会員一種の区分を置くなら、範囲が確定（status: confirmed）で、secondary であること。
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

SCOPE1_JSON = ROOT / "data" / "tokubetsu1_scope.json"
SREL = "data/tokubetsu1_scope.json"
NEW_FROM = 2101  # 特別会員一種だけの新しい問題の番号帯
DECISIONS = ("ok", "exclude")


def load_scope1(path: Path = SCOPE1_JSON) -> dict | None:
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def _tags(row: dict) -> set[str]:
    return {t.strip() for t in str(row.get("tags") or "").split(";") if t.strip()}


def _qno(row: dict) -> str:
    return str(row.get("question_no") or "").strip()


def chapters(scope1: dict, scope2: dict | None) -> list[dict]:
    """章立て＝特別会員二種の章＋特別会員一種で増える章。"""
    base = list(((scope2 or {}).get("syllabus") or {}).get("chapters") or [])
    return base + list((scope1.get("syllabus") or {}).get("chapters") or [])


def allowed_extra_subjects(scope2: dict | None) -> tuple[str, ...]:
    return tuple((scope2 or {}).get("additionalSubjects") or ())


def validate_tier1s(rows: list[dict], scope1: dict | None, scope2: dict | None, tiers: list[dict], rel: object) -> list[str]:
    from tools.exam_subjects import COLUMN, text_hash, tier_text_hits

    if scope1 is None:
        if any("特別会員一種" in _tags(r) for r in rows):
            return [f"{rel}: 「特別会員一種」タグがありますが、{SREL} がありません"]
        return []
    errors: list[str] = []
    tag = str(scope1.get("tierTag") or "").strip()
    inherit = str(scope1.get("inheritTag") or "").strip()
    if not tag or not inherit:
        return [f"{SREL}: tierTag と inheritTag は必須です"]
    status = str(scope1.get("status") or "")
    if status not in ("unconfirmed", "confirmed"):
        errors.append(f"{SREL}: status は unconfirmed か confirmed にしてください（今: {status!r}）")
    confirmed = status == "confirmed"
    if confirmed:
        c = scope1.get("confirmed") or {}
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(c.get("date") or "")):
            errors.append(f"{SREL}: confirmed にするには confirmed.date（YYYY-MM-DD）が必要です")
        if not [s for s in (c.get("sources") or []) if str(s).strip()]:
            errors.append(f"{SREL}: confirmed にするには confirmed.sources（出典）が必要です")

    by_no = {_qno(r): r for r in rows}
    excluded_inh = scope1.get("excludedInherited") or {}
    from_t1 = scope1.get("fromTier1") or {}
    shared = scope1.get("sharedWithTier1") or {}
    for qno in shared:
        r = by_no.get(str(qno))
        if r is None:
            errors.append(f"{SREL}: sharedWithTier1 の問{qno} がありません")
            continue
        if not (str(qno).isdigit() and int(qno) >= NEW_FROM):
            errors.append(f"{SREL}: sharedWithTier1 に挙げられるのは {NEW_FROM} 番以降の新しい問題だけです（問{qno}）")
        if str(qno) in from_t1:
            errors.append(f"{SREL}: 問{qno} が fromTier1 と sharedWithTier1 の両方にあります")
        for t in ("一種", tag):
            if t not in _tags(r):
                errors.append(f"{rel} 問{qno}: sharedWithTier1 に挙げた問題に「{t}」タグがありません")
    for qno in excluded_inh:
        r = by_no.get(str(qno))
        if r is None or inherit not in _tags(r):
            errors.append(f"{SREL}: excludedInherited の問{qno} は「{inherit}」の問題ではありません")
    for qno in from_t1:
        r = by_no.get(str(qno))
        if r is None or "一種" not in _tags(r):
            errors.append(f"{SREL}: fromTier1 の問{qno} は一種の問題ではありません")
        elif tag not in _tags(r):
            errors.append(f"{rel} 問{qno}: fromTier1 に挙げた問題に「{tag}」タグがありません")

    excluded_subjects = (scope2 or {}).get("excludedSubjects") or {}
    chs = chapters(scope1, scope2)
    subj_ch = {str(s): int(ch.get("no") or 0) for ch in chs for s in (ch.get("subjects") or [])}
    reviewed = scope1.get("reviewed") or {}
    tagged = [r for r in rows if tag in _tags(r)]
    if tagged and not confirmed:
        errors.append(f"{rel}: 「{tag}」タグの問題が {len(tagged)} 問ありますが、範囲が未確定です（{SREL} の status）")

    # 特別会員二種の問題は、除外したもの以外すべて特別会員一種にも出す
    for r in rows:
        qno = _qno(r)
        if inherit in _tags(r) and tag not in _tags(r) and qno not in excluded_inh:
            errors.append(
                f"{rel} 問{qno}: 「{inherit}」の問題には「{tag}」タグも付けてください"
                f"（出さないなら {SREL} の excludedInherited に理由を書く）"
            )
        if inherit in _tags(r) and tag in _tags(r) and qno in excluded_inh:
            errors.append(f"{rel} 問{qno}: excludedInherited に挙げた問題に「{tag}」タグが付いています")

    for r in tagged:
        qno = _qno(r)
        tags = _tags(r)
        subj = str(r.get(COLUMN) or "").strip()
        if "一種" in tags and qno not in from_t1 and qno not in shared:
            errors.append(f"{rel} 問{qno}: 一種の問題に「{tag}」タグを付けるなら {SREL} の fromTier1 に挙げてください")
        if "二種" in tags and inherit not in tags:
            errors.append(f"{rel} 問{qno}: 二種の問題は「{inherit}」タグ経由でしか「{tag}」に出せません")
        if not ({"一種", "二種", inherit} & tags) and not (qno.isdigit() and int(qno) >= NEW_FROM):
            errors.append(f"{rel} 問{qno}: 特別会員一種だけの問題の番号は {NEW_FROM} 以上にしてください")
        if not subj:
            errors.append(f"{rel} 問{qno}: 「{tag}」の問題には exam_subject（科目）が必要です")
        elif subj in excluded_subjects:
            errors.append(f"{rel} 問{qno}: 科目「{subj}」は特別会員の範囲外です（{excluded_subjects[subj]}）")
        elif subj not in subj_ch:
            errors.append(f"{rel} 問{qno}: 科目「{subj}」は章立てのどの章にも当たりません")
        if tier_text_hits(r):
            rec = reviewed.get(qno)
            if not isinstance(rec, dict):
                errors.append(
                    f"{rel} 問{qno}: 外務員の区分・試験範囲に触れているため、確認の記録が必要です"
                    f"（python3 tools/tokubetsu1_scope.py review で確認し、{SREL} の reviewed に追加）"
                )
            elif str(rec.get("hash") or "") != text_hash(r):
                errors.append(f"{rel} 問{qno}: 確認した後に問題文か解説が変わっています。もう一度確認して reviewed の hash を {text_hash(r)} にしてください")
            elif rec.get("decision") != "ok":
                errors.append(f"{rel} 問{qno}: 確認の結果は「出さない」です（{rec.get('note')}）")
    for qno, rec in reviewed.items():
        if not isinstance(rec, dict) or rec.get("decision") not in DECISIONS or not str(rec.get("note") or "").strip():
            errors.append(f"{SREL}: reviewed の問{qno} には hash・decision（ok/exclude）・note が必要です")

    # 章ごとの網羅
    syl = scope1.get("syllabus") or {}
    min_q = int(syl.get("minQuestions") or 1)
    counts = {int(ch.get("no") or 0): 0 for ch in chs}
    for r in tagged:
        no = subj_ch.get(str(r.get(COLUMN) or "").strip())
        if no is not None:
            counts[no] += 1
    for ch in chs:
        n = counts.get(int(ch.get("no") or 0), 0)
        if n < min_q:
            errors.append(f"{SREL}: 第{ch.get('no')}章「{ch.get('title')}」の問題が {n} 問しかありません（{min_q} 問以上必要）")

    # 論点ごとの網羅
    topics = scope1.get("topics") or {}
    t_min = int(topics.get("minQuestions") or 1)
    in_topic: dict[str, str] = {}
    for t in topics.get("list") or []:
        qs = [str(q) for q in (t.get("questions") or [])]
        for q in qs:
            if q in in_topic:
                errors.append(f"{SREL}: 問{q} が論点「{in_topic[q]}」と「{t.get('title')}」の両方にあります")
            in_topic[q] = str(t.get("title"))
            r = by_no.get(q)
            if r is None or tag not in _tags(r):
                errors.append(f"{SREL}: 論点「{t.get('title')}」の問{q} に「{tag}」タグがありません")
        if len(qs) < t_min:
            errors.append(f"{SREL}: 論点「{t.get('title')}」の問題が {len(qs)} 問しかありません（{t_min} 問以上必要）")
    for r in tagged:
        qno = _qno(r)
        if (qno in from_t1 or (qno.isdigit() and int(qno) >= NEW_FROM)) and qno not in in_topic:
            errors.append(f"{SREL}: 問{qno} がどの論点（topics）にも入っていません")

    # 学習アプリの区分の設定
    for i, t in enumerate(tiers):
        if str(t.get("tag") or "").strip() != tag:
            continue
        if not confirmed:
            errors.append(f"site-config.json: 区分「{tag}」がありますが、範囲が未確定です（{SREL} の status）")
        if not t.get("secondary"):
            errors.append(f"site-config.json: 区分「{tag}」には \"secondary\": true が必要です")
        if any(not u.get("secondary") for u in tiers[i + 1:]):
            errors.append(f"site-config.json: 区分「{tag}」は、一種・二種などの区分より後ろに置いてください")
    return errors


def coverage() -> int:
    from tools.exam_subjects import COLUMN, load_scope, read_practice

    scope1 = load_scope1()
    if scope1 is None:
        raise SystemExit(f"{SREL} がありません")
    scope2 = load_scope()
    _, rows = read_practice()
    tag = scope1["tierTag"]
    tagged = [r for r in rows if tag in _tags(r)]
    min_q = int((scope1.get("syllabus") or {}).get("minQuestions") or 1)
    print(f"「{tag}」の問題: {len(tagged)} 問")
    for ch in chapters(scope1, scope2):
        subs = set(ch.get("subjects") or [])
        n = sum(1 for r in tagged if str(r.get(COLUMN) or "") in subs)
        print(f"  {'✓' if n >= min_q else '✗'} 第{ch['no']:>2}章 {ch['title']}: {n} 問")
    topics = scope1.get("topics") or {}
    t_min = int(topics.get("minQuestions") or 1)
    print("論点（特別会員一種で増える範囲）:")
    for t in topics.get("list") or []:
        n = len(t.get("questions") or [])
        print(f"  {'✓' if n >= t_min else '✗'} {t['title']}: {n} 問")
    return 0


def review() -> int:
    from tools.exam_subjects import read_practice, text_hash, tier_text_hits

    scope1 = load_scope1() or {}
    _, rows = read_practice()
    tag = scope1.get("tierTag") or "特別会員一種"
    reviewed = scope1.get("reviewed") or {}
    n = 0
    for r in rows:
        if tag not in _tags(r):
            continue
        hits = tier_text_hits(r)
        rec = reviewed.get(_qno(r))
        if hits and (not isinstance(rec, dict) or rec.get("hash") != text_hash(r)):
            n += 1
            print(f"問{_qno(r)}（hash {text_hash(r)}）")
            for h in hits:
                print("   ", h)
    print(f"確認が必要な問題: {n} 問")
    return 0


def main(argv: list[str]) -> int:
    if len(argv) >= 2 and argv[1] == "coverage":
        return coverage()
    if len(argv) >= 2 and argv[1] == "review":
        return review()
    print(__doc__)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
