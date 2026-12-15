#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""過去問形式（本試験と同じ問題数・配点で解くオリジナル問題）のビルド。

正本: data/kakomon/{tier}-r{NN}-*.json（1回分を複数ファイルに分けてよい。問番号順に結合する）
      {tier} は TIER_EXAM にある区分 ID（tier2・tier1 など）。新しい区分（例: 特別会員二種 tier2s）は、
      本試験の形式が公式に確定してから TIER_EXAM に1件足す（docs/tokubetsu-kaiin-plan.md の Phase 6）。

出力:
  - q/kakomon/kakomon-data.js … SPA（index.html）用 KAKOMON_SETS
  - q/kakomon/kakomon.css … 静的ページ用 CSS（正本はルートの site-kakomon.css）
  - q/kakomon/index.html … まとめページ（「過去問」検索の入口）
  - q/kakomon/{tier}/r{NN}/index.html … 回ごとの一覧
  - q/kakomon/{tier}/r{NN}/q{NNN}/index.html … 1問ごとの解説ページ

各問のスキーマ（JSON の1要素）:
    {
      "no": 1, "type": "marubatsu" | "single", "category": "金融商品取引法", "tags": ["論点", ...],
      "stem": "問題文（〇×は記述そのもの）",
      "statements": {"a": "...", "b": "..."},   # 任意（組合せ問題）
      "choices": ["...", ...],                  # 五肢のみ（5つ）
      "correct": "1",                           # 〇×は 1=正しい / 2=誤っている
      "summary": "ひとこと", "explanation": "結論",
      "reason": ["正解の理由 段落1", ...],
      "notes": {"2": "誤肢の理由", ...},          # 五肢のみ・正答以外の全肢
      "point": "覚え方・ひっかけ注意"
    }

使い方:
    python3 tools/kakomon.py          # 検証 → JS・静的ページを生成
    python3 tools/kakomon.py check    # 検証のみ
"""

from __future__ import annotations

import difflib
import html
import json
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.build_past_question_pages import (  # noqa: E402
    HEAD_FONTS,
    ROBOTS_INDEX_FOLLOW,
    build_stem_html,
    norm,
    public_url,
    rel_css,
    rel_href,
    rel_theme_css,
)
from tools.correct_answer_format import collect_choice_texts  # noqa: E402
from tools.csv_to_exam_site_past_js import (  # noqa: E402
    CATEGORY_TO_FIELD,
    build_plain_text,
    parse_correct,
)
from tools.html_footer import (  # noqa: E402
    breadcrumb_html,
    shell_body_class,
    site_page_footer,
    site_page_header,
    site_page_wrap_close,
    site_page_wrap_open,
)
from tools.practice_explanations_v2 import (  # noqa: E402
    BANNED_PATTERNS,
    MIN_CHOICE,
    MIN_CORRECT_TOTAL,
    MIN_CORRECT_TOTAL_SINGLE,
    MIN_POINT,
    build_v2_explanation_html,
    encode_choices,
)
from tools.seo_editorial_chrome import seo_brand_asset_tags  # noqa: E402
from tools.site_config import brand_name, clean_origin  # noqa: E402

DATA_DIR = ROOT / "data" / "kakomon"
Q_DIR = ROOT / "q" / "kakomon"
OUT_JS = Q_DIR / "kakomon-data.js"
CSS_SRC = ROOT / "site-kakomon.css"
CSS_REL = "q/kakomon/kakomon.css"
CSS_VER = "20261130"
BASE = clean_origin()

# 本試験の形式（日本証券業協会「外務員資格試験」・sites/gaimuin-master/SITE.md）
#   num: 問題 ID の計算に使う区分の番号（区分ごとに重複しない 1〜9。一度公開したら変えない）
#   secondary: True の区分は、回が1つもないあいだ、まとめページに枠も形式の表も出さない
TIER_EXAM: dict[str, dict] = {
    "tier2": {
        "num": 2,
        "label": "二種", "full": "二種外務員", "exam_label": "証券外務員二種",
        "marubatsu": 50, "choice": 20, "pt_m": 2, "pt_c": 10,
        "total": 300, "pass": 210, "minutes": 120, "time_label": "2時間",
    },
    "tier1": {
        "num": 1,
        "label": "一種", "full": "一種外務員", "exam_label": "証券外務員一種",
        "marubatsu": 70, "choice": 30, "pt_m": 2, "pt_c": 10,
        "total": 440, "pass": 308, "minutes": 160, "time_label": "2時間40分",
    },
}
TIER_ORDER = list(TIER_EXAM)
TIER_NUM = {tier: int(exam["num"]) for tier, exam in TIER_EXAM.items()}
KAKOMON_ID_BASE = 700_000

# 過去問の使い方を扱う既存ガイド（相互リンク）
GUIDE_LINKS = [
    ("articles/past-question-strategy/index.html", "過去問・模試の使い方【通し演習】"),
    ("articles/past-questions-by-year/index.html", "年度別過去問の進め方【公式非公開・版数】"),
    ("articles/past-questions-wrong-reasons/index.html", "過去問の誤答分析と復習のしかた"),
]

DISCLAIMER = (
    "証券外務員資格試験の問題は、日本証券業協会から公開されていません。"
    "ここに掲載している「過去問形式」の問題は、本試験の過去問を再現したものではなく、"
    "本試験と同じ問題数・出題形式・配点で、出題傾向にそって作成したオリジナル問題です。"
)


# ------------------------------------------------------------------ 読み込み・検証


class KakomonError(Exception):
    pass


def set_id(tier: str, rnd: int) -> str:
    return f"{tier}-r{rnd:02d}"


def load_sets() -> list[dict]:
    groups: dict[tuple[str, int], list[dict]] = {}
    for path in sorted(DATA_DIR.glob("*.json")):
        m = re.match(r"^(tier[0-9a-z]+)-r(\d{2})(?:-[a-z0-9]+)?\.json$", path.name)
        if not m:
            raise KakomonError(f"{path.name}: ファイル名は tier2-r01-a.json の形式にしてください")
        tier, rnd = m.group(1), int(m.group(2))
        if tier not in TIER_EXAM:
            raise KakomonError(
                f"{path.name}: 区分「{tier}」の本試験の形式（問題数・配点・合格点・時間）が"
                " tools/kakomon.py の TIER_EXAM にありません"
            )
        items = json.loads(path.read_text(encoding="utf-8"))
        groups.setdefault((tier, rnd), []).extend(items)
    sets: list[dict] = []
    for (tier, rnd), items in sorted(groups.items(), key=lambda kv: (TIER_ORDER.index(kv[0][0]), kv[0][1])):
        items.sort(key=lambda q: int(q["no"]))
        sets.append({"tier": tier, "round": rnd, "id": set_id(tier, rnd), "items": items})
    return sets


def question_issues(q: dict, exam: dict) -> list[str]:
    errs: list[str] = []
    no = q.get("no")

    def err(msg: str) -> None:
        errs.append(f"問{no}: {msg}")

    for key in ("no", "type", "category", "stem", "correct", "summary", "explanation", "reason", "point"):
        if not q.get(key):
            err(f"{key} が空です")
    if errs:
        return errs
    if q["category"] not in CATEGORY_TO_FIELD:
        err(f"未対応の category={q['category']!r}")
    qtype = q["type"]
    correct = str(q["correct"])
    head = norm(q["reason"][0])
    total = sum(len(norm(p)) for p in q["reason"])
    if qtype == "marubatsu":
        if correct not in ("1", "2"):
            err("〇×の correct は 1（正しい）か 2（誤っている）")
        want = "正しい" if correct == "1" else "誤っている"
        if not head.startswith(f"正答は「{want}」"):
            err(f"正解の理由の書き出しが正答（{want}）と一致しません")
        if q.get("choices") or q.get("notes"):
            err("〇×に choices / notes は不要です")
        if total < MIN_CORRECT_TOTAL:
            err(f"正解の理由が短すぎます（{total}字）")
    elif qtype == "single":
        choices = q.get("choices") or []
        if len(choices) != 5:
            err(f"五肢選択は選択肢5つ（現在 {len(choices)}）")
        if correct not in {str(i) for i in range(1, 6)}:
            err("correct は 1〜5")
        if not head.startswith(f"正答は（{correct}）"):
            err(f"正解の理由の書き出しが正答（{correct}）と一致しません")
        notes = {str(k): v for k, v in (q.get("notes") or {}).items()}
        want_keys = {str(i) for i in range(1, 6)} - {correct}
        if set(notes) != want_keys:
            err(f"notes の肢番号 {sorted(notes)} が誤肢 {sorted(want_keys)} と一致しません")
        for k, v in notes.items():
            if len(norm(v)) < MIN_CHOICE:
                err(f"notes {k} が短すぎます（{len(norm(v))}字）")
            if ";" in v:
                err(f"notes {k} に半角セミコロンは使えません")
        if total < MIN_CORRECT_TOTAL_SINGLE:
            err(f"正解の理由が短すぎます（{total}字）")
    else:
        err(f"type={qtype!r} は marubatsu / single のみ")
    if len(norm(q["point"])) < MIN_POINT:
        err("point が短すぎます")
    blob = " ".join(
        [q["summary"], q["explanation"], " ".join(q["reason"]), " ".join((q.get("notes") or {}).values()), q["point"]]
    )
    for pat, label in BANNED_PATTERNS:
        if pat.search(blob):
            err(f"使用禁止: {label}")
    return errs


def kakomon_question_id(s: dict, no: int) -> int:
    return KAKOMON_ID_BASE + TIER_NUM[s["tier"]] * 10_000 + s["round"] * 100 + int(no)


def validate(sets: list[dict]) -> list[str]:
    errs: list[str] = []
    nums = list(TIER_NUM.values())
    if len(set(nums)) != len(nums) or not all(1 <= n <= 9 for n in nums):
        errs.append("TIER_EXAM の num は区分ごとに重複しない 1〜9 にしてください")
    seen_ids: dict[int, str] = {}
    for s in sets:
        for q in s["items"]:
            qid = kakomon_question_id(s, q["no"])
            where = f"{s['id']} 問{q['no']}"
            if qid in seen_ids:
                errs.append(f"{where}: 問題 ID {qid} が {seen_ids[qid]} と重複しています")
            seen_ids[qid] = where
    for s in sets:
        exam = TIER_EXAM[s["tier"]]
        nos = [int(q["no"]) for q in s["items"]]
        want = list(range(1, exam["marubatsu"] + exam["choice"] + 1))
        if nos != want:
            errs.append(f"{s['id']}: 問番号が 1〜{len(want)} の連番になっていません")
        n_m = sum(1 for q in s["items"] if q.get("type") == "marubatsu")
        n_c = sum(1 for q in s["items"] if q.get("type") == "single")
        if (n_m, n_c) != (exam["marubatsu"], exam["choice"]):
            errs.append(
                f"{s['id']}: 〇×{n_m}問・五肢{n_c}問（本試験は〇×{exam['marubatsu']}問・五肢{exam['choice']}問）"
            )
        for q in s["items"]:
            errs.extend(f"{s['id']} {e}" for e in question_issues(q, exam))
    return errs


def similarity_warnings(sets: list[dict]) -> list[str]:
    """実践演習の問題文と酷似していないか（静的ページの重複コンテンツ対策）。"""
    import csv

    path = ROOT / "data" / "practice_questions.csv"
    if not path.is_file():
        return []
    texts = []
    for row in csv.DictReader(path.read_text(encoding="utf-8-sig").splitlines()):
        texts.append((row.get("question_no"), norm(row.get("stem"))))
    out: list[str] = []
    for s in sets:
        for q in s["items"]:
            if q["type"] != "marubatsu":
                continue
            stem = norm(q["stem"])
            for pno, ptext in texts:
                if ptext and difflib.SequenceMatcher(None, stem, ptext).quick_ratio() >= 0.9:
                    if difflib.SequenceMatcher(None, stem, ptext).ratio() >= 0.9:
                        out.append(f"{s['id']} 問{q['no']}: 実践演習 第{pno}問と酷似しています")
    return out


# ------------------------------------------------------------------ 変換


def to_row(q: dict, s: dict) -> dict:
    exam = TIER_EXAM[s["tier"]]
    fmt = "〇×" if q["type"] == "marubatsu" else "五肢"
    row = {
        "question_no": str(q["no"]),
        "type": q["type"],
        "category": q["category"],
        "tags": ";".join([exam["label"], fmt, "過去問形式", f"第{s['round']}回", *q.get("tags", [])]),
        "stem": q["stem"],
        "preamble": "",
        "correct": str(q["correct"]),
        "explanation": q["explanation"],
        "explanation_summary": q["summary"],
        "explanation_correct": "\n\n".join(norm(p) for p in q["reason"] if norm(p)),
        "explanation_choices": encode_choices(q.get("notes") or {}),
        "explanation_point": q["point"],
    }
    for k in ("a", "b", "c", "d"):
        row[f"statement_{k}"] = (q.get("statements") or {}).get(k, "")
    choices = ["正しい", "誤っている"] if q["type"] == "marubatsu" else q["choices"]
    for i in range(1, 6):
        row[f"choice_{i}"] = choices[i - 1] if i <= len(choices) else ""
    return row


def q_rel(s: dict, no: int) -> str:
    return f"q/kakomon/{s['tier']}/r{s['round']:02d}/q{no:03d}/index.html"


def set_rel(s: dict) -> str:
    return f"q/kakomon/{s['tier']}/r{s['round']:02d}/index.html"


HUB_REL = "q/kakomon/index.html"


def set_title(s: dict) -> str:
    return f"{TIER_EXAM[s['tier']]['exam_label']} 過去問形式 第{s['round']}回"


def to_spa_obj(q: dict, s: dict) -> dict:
    row = to_row(q, s)
    opts = collect_choice_texts(row)
    ans = parse_correct(row["correct"], max_choice=len(opts))
    summary, lead = norm(q["summary"]), norm(q["explanation"])
    return {
        "id": kakomon_question_id(s, q["no"]),
        "year": "orig",
        "num": int(q["no"]),
        "field": CATEGORY_TO_FIELD[q["category"]],
        "text": build_plain_text(row),
        "opts": opts,
        "ans": ans,
        "exp": summary + lead if lead != summary else summary,
        "expHtml": build_v2_explanation_html(row),
        "tags": row["tags"],
        "qtype": "marubatsu" if q["type"] == "marubatsu" else "choice",
        "publicPath": q_rel(s, int(q["no"])),
        "kakomonSet": s["id"],
    }


def write_js(sets: list[dict]) -> None:
    payload = []
    for s in sets:
        exam = TIER_EXAM[s["tier"]]
        payload.append(
            {
                "id": s["id"],
                "tier": s["tier"],
                "round": s["round"],
                "title": set_title(s),
                "label": f"{exam['label']} 第{s['round']}回",
                "exam": {k: exam[k] for k in ("marubatsu", "choice", "pt_m", "pt_c", "total", "pass", "minutes", "time_label")},
                "publicPath": set_rel(s),
                "questions": [to_spa_obj(q, s) for q in s["items"]],
            }
        )
    # SEO（2026-12: 表示速度）: 解説 HTML は q/kakomon/kakomon-exp.js に分け、index.html が表示後に遅延読み込みする
    exp_map: dict[str, str] = {}
    for st in payload:
        for qo in st["questions"]:
            h = qo.pop("expHtml", "") or ""
            if h:
                exp_map[str(qo["id"])] = h
    compact = {"ensure_ascii": False, "separators": (",", ":")}
    import hashlib

    exp_body = json.dumps(exp_map, **compact)
    exp_version = hashlib.sha1(exp_body.encode("utf-8")).hexdigest()[:10]
    (Q_DIR / "kakomon-exp.js").write_text(
        "/* AUTO-GENERATED by tools/kakomon.py — 過去問形式の解説 HTML（index.html が遅延読み込み） */\n"
        "window.KAKOMON_EXP_HTML=" + exp_body + ";\n",
        encoding="utf-8",
    )
    OUT_JS.write_text(
        "/* AUTO-GENERATED by tools/kakomon.py — data/kakomon/*.json を編集し再生成 */\n"
        f'const KAKOMON_EXP_VERSION = "{exp_version}";\n'
        "const KAKOMON_SETS = " + json.dumps(payload, **compact) + ";\n",
        encoding="utf-8",
    )


# ------------------------------------------------------------------ HTML 共通


def esc(s: object) -> str:
    return html.escape(str(s))


def page_html(
    rel_path: str,
    *,
    title: str,
    desc: str,
    crumbs: list[tuple[str, str | None]],
    body: str,
    json_ld: list[dict],
    tier: str | None = None,
) -> str:
    rel = Path(rel_path)
    canonical = public_url(BASE, rel_path)
    graph = [
        {"@type": "WebPage", "@id": canonical + "#webpage", "url": canonical, "name": title,
         "description": desc, "inLanguage": "ja-JP"},
        {
            "@type": "BreadcrumbList",
            "itemListElement": [
                {"@type": "ListItem", "position": i + 1, "name": name,
                 "item": public_url(BASE, href) if href else canonical}
                for i, (name, href) in enumerate(crumbs)
            ],
        },
        *json_ld,
    ]
    css_href = rel_href(rel, CSS_REL) + f"?v={CSS_VER}"
    tier_attr = f' data-tier="{esc(tier)}"' if tier else ""
    return f"""<!DOCTYPE html>
<html lang="ja"{tier_attr}>
<head>
<meta charset="UTF-8">
{seo_brand_asset_tags(rel)}
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{esc(title)}</title>
<meta name="description" content="{esc(desc)}">
{ROBOTS_INDEX_FOLLOW}
<link rel="canonical" href="{esc(canonical)}">
<meta property="og:type" content="article">
<meta property="og:title" content="{esc(title)}">
<meta property="og:description" content="{esc(desc)}">
<meta property="og:url" content="{esc(canonical)}">
<meta name="twitter:card" content="summary_large_image">
{HEAD_FONTS}
<link rel="stylesheet" href="{esc(rel_css(rel))}">
<link rel="stylesheet" href="{esc(rel_theme_css(rel))}">
<link rel="stylesheet" href="{esc(css_href)}">
<script type="application/ld+json">
{json.dumps({"@context": "https://schema.org", "@graph": graph}, ensure_ascii=False, indent=2)}
</script>
</head>
<body class="{shell_body_class('q-static-page')}">
{site_page_wrap_open()}
{site_page_header(rel, current="kakomon")}
<main class="q-static-main kk-main">
  {breadcrumb_html(rel, crumbs)}
  {mode_tabs(rel)}
{body}
</main>
{site_page_footer(rel, practice_tier_id=tier)}
{site_page_wrap_close()}
</body>
</html>
"""


def mode_tabs(rel: Path) -> str:
    items = [("kakomon", "過去問形式", HUB_REL), ("practice", "実践演習", "q/practice/index.html")]
    lis = []
    for key, label, target in items:
        if key == "kakomon":
            lis.append(
                f'<li class="q-hub-tab is-current"><a class="q-hub-tab-label" href="{esc(rel_href(rel, target))}"'
                f' aria-current="true">{esc(label)}</a></li>'
            )
        else:
            lis.append(f'<li class="q-hub-tab"><a class="q-hub-tab-label" href="{esc(rel_href(rel, target))}">{esc(label)}</a></li>')
    return f'<nav class="q-hub-links q-hub-links--tabs" aria-label="問題タイプ"><ul class="q-hub-tabs-list">{"".join(lis)}</ul></nav>'


def app_href(rel: Path, s: dict) -> str:
    return rel_href(rel, f"index.html#kakomon-{s['id']}")


def exam_table(s: dict) -> str:
    e = TIER_EXAM[s["tier"]]
    n = e["marubatsu"] + e["choice"]
    return f"""<table class="kk-spec">
    <tbody>
      <tr><th scope="row">問題数</th><td>{n}問（〇×方式{e['marubatsu']}問・五肢選択方式{e['choice']}問）</td></tr>
      <tr><th scope="row">配点</th><td>〇×方式 各{e['pt_m']}点・五肢選択方式 各{e['pt_c']}点（{e['total']}点満点）</td></tr>
      <tr><th scope="row">合格ライン</th><td>{e['pass']}点以上（満点の7割）</td></tr>
      <tr><th scope="row">試験時間（本試験）</th><td>{e['time_label']}</td></tr>
    </tbody>
  </table>"""


def guide_links(rel: Path) -> str:
    lis = "".join(f'<li><a href="{esc(rel_href(rel, href))}">{esc(label)}</a></li>' for href, label in GUIDE_LINKS)
    return f"""<section class="q-block" aria-labelledby="kk-guides-h">
    <h2 id="kk-guides-h" class="q-h2">過去問の使い方を詳しく</h2>
    <ul class="kk-links">{lis}</ul>
  </section>"""


def preview(text: str, n: int = 46) -> str:
    t = re.sub(r"\s+", "", text)
    return t if len(t) <= n else t[:n] + "…"


# ------------------------------------------------------------------ 各ページ


def build_question_page(s: dict, q: dict, prev_q: dict | None, next_q: dict | None) -> str:
    exam = TIER_EXAM[s["tier"]]
    no = int(q["no"])
    rel_path = q_rel(s, no)
    rel = Path(rel_path)
    row = to_row(q, s)
    is_m = q["type"] == "marubatsu"
    fmt = f"〇×方式（{exam['pt_m']}点）" if is_m else f"五肢選択方式（{exam['pt_c']}点）"
    title = f"{set_title(s)} 問{no}（{'〇×' if is_m else '五肢選択'}・{q['category']}）｜{brand_name()}"
    # SEO（2026-12）: 要点（summary）を先頭に入れ、論点で検索した人に内容が伝わるタイトルにする
    point = str(q.get("summary") or "").strip().rstrip("。")
    if point and len(point) <= 36:
        title = f"{point}｜{set_title(s)} 問{no}（{'〇×' if is_m else '五肢選択'}）｜{brand_name()}"
    h1 = f"{set_title(s)} 問{no}"
    stem_plain = preview(q["stem"], 70)
    desc = (
        f"{exam['exam_label']}の過去問形式の問題（第{s['round']}回 問{no}・{q['category']}）。"
        f"{stem_plain} 正答と、正解の理由・覚え方の解説付き。"
    )
    if is_m:
        opts_html = '<li class="q-opt"><span class="q-opt-num">（1）</span> 正しい（〇）</li>' \
                    '<li class="q-opt"><span class="q-opt-num">（2）</span> 誤っている（×）</li>'
        ans_text = "〇（正しい）" if str(q["correct"]) == "1" else "×（誤っている）"
    else:
        opts_html = "".join(
            f'<li class="q-opt"><span class="q-opt-num">（{i}）</span> {esc(o)}</li>'
            for i, o in enumerate(q["choices"], start=1)
        )
        ans_text = f"（{q['correct']}）"
    nav = []
    if prev_q:
        nav.append(f'<a class="kk-nav-prev" href="{esc(rel_href(rel, q_rel(s, int(prev_q["no"]))))}">← 問{prev_q["no"]}</a>')
    else:
        nav.append("<span></span>")
    nav.append(f'<a class="kk-nav-list" href="{esc(rel_href(rel, set_rel(s)))}">第{s["round"]}回の問題一覧</a>')
    if next_q:
        nav.append(f'<a class="kk-nav-next" href="{esc(rel_href(rel, q_rel(s, int(next_q["no"]))))}">問{next_q["no"]} →</a>')
    else:
        nav.append("<span></span>")
    body = f"""  <p class="q-meta-line">過去問形式 · {esc(exam['label'])} 第{s['round']}回 · {esc(fmt)} · {esc(q['category'])}</p>
  <h1 class="q-h1">{esc(h1)}</h1>
  <p class="kk-note">{esc(DISCLAIMER)}</p>
  <section class="q-block" aria-labelledby="q-stem-h">
    <h2 id="q-stem-h" class="q-h2">問題</h2>
    <div class="q-stem">{build_stem_html(row)}</div>
  </section>
  <section class="q-block" aria-labelledby="q-opts-h">
    <h2 id="q-opts-h" class="q-h2">選択肢</h2>
    <ol class="q-opts">{opts_html}</ol>
  </section>
  <details class="kk-answer">
    <summary>正答と解説を見る</summary>
    <section class="q-block q-answer" aria-labelledby="q-ans-h">
      <h2 id="q-ans-h" class="q-h2">正答</h2>
      <p>正答は <strong>{esc(ans_text)}</strong> です。</p>
    </section>
    <section class="q-block" aria-labelledby="q-exp-h">
      <h2 id="q-exp-h" class="q-h2">解説</h2>
      {build_v2_explanation_html(row)}
    </section>
  </details>
  <nav class="kk-qnav" aria-label="前後の問題">{''.join(nav)}</nav>
  <p class="kk-cta"><a class="kk-cta-btn" href="{esc(app_href(rel, s))}">第{s['round']}回を本番形式で解く（採点・合否判定つき）</a></p>"""
    crumbs = [
        ("トップ", "index.html"),
        ("過去問形式", HUB_REL),
        (f"{exam['label']} 第{s['round']}回", set_rel(s)),
        (f"問{no}", None),
    ]
    return page_html(rel_path, title=title, desc=desc, crumbs=crumbs, body=body, json_ld=[], tier=s["tier"])


def build_set_page(s: dict, all_sets: list[dict]) -> str:
    exam = TIER_EXAM[s["tier"]]
    rel_path = set_rel(s)
    rel = Path(rel_path)
    n = exam["marubatsu"] + exam["choice"]
    title = f"{set_title(s)}（全{n}問・解答解説付き）｜{brand_name()}"
    desc = (
        f"{exam['exam_label']}の過去問形式の問題 第{s['round']}回。本試験と同じ{n}問・{exam['total']}点満点で、"
        f"〇×方式{exam['marubatsu']}問・五肢選択方式{exam['choice']}問を収録。全問に正答と解説付き。アプリなら採点と合否判定もできます。"
    )
    cats: dict[str, int] = {}
    for q in s["items"]:
        cats[q["category"]] = cats.get(q["category"], 0) + 1
    cat_rows = "".join(f"<tr><th scope=\"row\">{esc(c)}</th><td>{v}問</td></tr>" for c, v in cats.items())

    def q_list(items: list[dict]) -> str:
        lis = []
        for q in items:
            href = rel_href(rel, q_rel(s, int(q["no"])))
            lis.append(
                f'<li><a href="{esc(href)}"><span class="kk-qno">問{q["no"]}</span>'
                f'<span class="kk-qcat">{esc(q["category"])}</span>'
                f'<span class="kk-qtext">{esc(preview(q["stem"]))}</span></a></li>'
            )
        return f'<ol class="kk-qlist">{"".join(lis)}</ol>'

    m_items = [q for q in s["items"] if q["type"] == "marubatsu"]
    c_items = [q for q in s["items"] if q["type"] == "single"]
    others = [o for o in all_sets if o["id"] != s["id"]]
    other_html = ""
    if others:
        lis = "".join(f'<li><a href="{esc(rel_href(rel, set_rel(o)))}">{esc(set_title(o))}</a></li>' for o in others)
        other_html = f'<section class="q-block"><h2 class="q-h2">ほかの回</h2><ul class="kk-links">{lis}</ul></section>'
    body = f"""  <p class="q-meta-line">過去問形式 · {esc(exam['full'])}</p>
  <h1 class="q-h1">{esc(set_title(s))}（全{n}問）</h1>
  <p class="kk-lead">本試験と同じ問題数・出題形式・配点でつくった、{esc(exam['exam_label'])}の過去問形式の問題です。全問に正答と解説があります。まずは通しで解いて、合格ラインの{exam['pass']}点に届くかを確かめましょう。</p>
  <p class="kk-note">{esc(DISCLAIMER)}</p>
  <p class="kk-cta"><a class="kk-cta-btn" href="{esc(app_href(rel, s))}">アプリで本番形式で解く（採点・合否判定つき）</a></p>
  <section class="q-block" aria-labelledby="kk-spec-h">
    <h2 id="kk-spec-h" class="q-h2">この回の形式</h2>
    {exam_table(s)}
  </section>
  <section class="q-block" aria-labelledby="kk-cat-h">
    <h2 id="kk-cat-h" class="q-h2">分野別の出題数</h2>
    <table class="kk-spec"><tbody>{cat_rows}</tbody></table>
  </section>
  <section class="q-block" aria-labelledby="kk-m-h">
    <h2 id="kk-m-h" class="q-h2">〇×方式（問1〜問{len(m_items)}・各{exam['pt_m']}点）</h2>
    {q_list(m_items)}
  </section>
  <section class="q-block" aria-labelledby="kk-c-h">
    <h2 id="kk-c-h" class="q-h2">五肢選択方式（問{len(m_items) + 1}〜問{n}・各{exam['pt_c']}点）</h2>
    {q_list(c_items)}
  </section>
  {other_html}
  {guide_links(rel)}"""
    crumbs = [("トップ", "index.html"), ("過去問形式", HUB_REL), (f"{exam['label']} 第{s['round']}回", None)]
    item_list = {
        "@type": "ItemList",
        "name": set_title(s),
        "numberOfItems": n,
        "itemListElement": [
            {"@type": "ListItem", "position": int(q["no"]), "url": public_url(BASE, q_rel(s, int(q["no"])))}
            for q in s["items"]
        ],
    }
    return page_html(rel_path, title=title, desc=desc, crumbs=crumbs, body=body, json_ld=[item_list], tier=s["tier"])


HUB_FAQ = [
    (
        "証券外務員試験の過去問は公開されていますか？",
        "日本証券業協会は、外務員資格試験の試験問題を公開していません。試験はパソコンで受験するCBT方式で行われ、問題用紙の持ち帰りもできません。"
        "そのため、市販の問題集や、このサイトの過去問形式の問題のように、出題傾向にそって作成された問題で練習するのが一般的です。",
    ),
    (
        "過去問形式の問題は、実践演習とどう違いますか？",
        "実践演習は、分野や形式を選んで少しずつ練習するための問題です。過去問形式は、本試験と同じ問題数・配点で1回分を通して解き、"
        "得点と合否（7割以上で合格）を確かめるための問題です。",
    ),
    (
        "合格ラインは何点ですか？",
        "二種外務員は300点満点中210点以上、一種外務員は440点満点中308点以上で、いずれも満点の7割が合格の目安です。"
        "〇×方式は1問2点、五肢選択方式は1問10点のため、配点の大きい五肢選択方式で得点することが合格の近道です。",
    ),
]


def build_hub_page(sets: list[dict]) -> str:
    rel = Path(HUB_REL)
    title = f"証券外務員 過去問（過去問形式）一種・二種｜無料・解答解説付き｜{brand_name()}"
    desc = (
        "証券外務員（一種・二種）の過去問対策に。本試験と同じ問題数・配点でつくった過去問形式の問題を、"
        "1回分まるごと無料で解けます。全問に正答と解説付きで、アプリなら採点と合否判定もできます。"
    )
    hub_tiers = [
        t for t in TIER_ORDER if not TIER_EXAM[t].get("secondary") or any(s["tier"] == t for s in sets)
    ]
    tier_blocks = []
    for tier in hub_tiers:
        exam = TIER_EXAM[tier]
        tsets = [s for s in sets if s["tier"] == tier]
        if tsets:
            lis = "".join(
                f'<li><a class="kk-set-link" href="{esc(rel_href(rel, set_rel(s)))}">'
                f'<span class="kk-set-title">第{s["round"]}回</span>'
                f'<span class="kk-set-sub">全{exam["marubatsu"] + exam["choice"]}問・{exam["total"]}点満点・解答解説付き</span></a></li>'
                for s in tsets
            )
            inner = f'<ul class="kk-sets">{lis}</ul>'
        else:
            inner = '<p class="kk-muted">準備中です。公開までは実践演習で練習できます。</p>'
        tier_blocks.append(
            f"""<section class="q-block kk-tier" data-tier="{tier}" aria-labelledby="kk-{tier}-h">
    <h2 id="kk-{tier}-h" class="q-h2 kk-tier-h">{esc(exam['exam_label'])}の過去問形式</h2>
    {inner}
  </section>"""
        )
    spec_rows = "".join(
        f"<tr><th scope=\"row\">{esc(TIER_EXAM[t]['full'])}</th>"
        f"<td>{TIER_EXAM[t]['marubatsu'] + TIER_EXAM[t]['choice']}問（〇×{TIER_EXAM[t]['marubatsu']}・五肢{TIER_EXAM[t]['choice']}）</td>"
        f"<td>{TIER_EXAM[t]['total']}点</td><td>{TIER_EXAM[t]['pass']}点以上</td><td>{TIER_EXAM[t]['time_label']}</td></tr>"
        for t in hub_tiers
    )
    faq_html = "".join(
        f'<details class="kk-faq"><summary>{esc(qq)}</summary><p>{esc(aa)}</p></details>' for qq, aa in HUB_FAQ
    )
    body = f"""  <h1 class="q-h1">証券外務員の過去問形式の問題（一種・二種）</h1>
  <p class="kk-lead">本試験と同じ問題数・出題形式・配点で、1回分を通して解ける「過去問形式」の問題です。全問に正答と、正解の理由・ひっかけの注意点まで書いた解説があります。アプリで解けば、得点と合否もその場でわかります。</p>
  <p class="kk-note">{esc(DISCLAIMER)}</p>
  {''.join(tier_blocks)}
  <section class="q-block" aria-labelledby="kk-format-h">
    <h2 id="kk-format-h" class="q-h2">本試験の形式と合格ライン</h2>
    <div class="kk-table-wrap"><table class="kk-spec kk-spec--wide">
      <thead><tr><th scope="col">区分</th><th scope="col">問題数</th><th scope="col">満点</th><th scope="col">合格ライン</th><th scope="col">試験時間</th></tr></thead>
      <tbody>{spec_rows}</tbody>
    </table></div>
    <p class="kk-muted">配点は〇×方式が1問2点、五肢選択方式が1問10点です。最新の試験要項は日本証券業協会の公式サイトで確認してください。</p>
  </section>
  <section class="q-block" aria-labelledby="kk-howto-h">
    <h2 id="kk-howto-h" class="q-h2">過去問形式の使い方</h2>
    <ol class="kk-steps">
      <li><strong>時間を計って通しで解く。</strong>本試験と同じ順番（〇×方式→五肢選択方式）で、1回分をまとめて解きます。</li>
      <li><strong>得点と合否を確かめる。</strong>合格ライン（満点の7割）に届いたか、分野ごとにどこで失点したかを確認します。</li>
      <li><strong>間違えた問題の解説を読む。</strong>正解の理由と「覚え方・ひっかけ注意」を読み、同じ論点を実践演習でくり返します。</li>
    </ol>
  </section>
  <section class="q-block" aria-labelledby="kk-faq-h">
    <h2 id="kk-faq-h" class="q-h2">よくある質問</h2>
    {faq_html}
  </section>
  {guide_links(rel)}"""
    faq_ld = {
        "@type": "FAQPage",
        "mainEntity": [
            {"@type": "Question", "name": qq, "acceptedAnswer": {"@type": "Answer", "text": aa}} for qq, aa in HUB_FAQ
        ],
    }
    crumbs = [("トップ", "index.html"), ("過去問形式", None)]
    return page_html(HUB_REL, title=title, desc=desc, crumbs=crumbs, body=body, json_ld=[faq_ld])


def build_pages(sets: list[dict]) -> int:
    count = 0

    def write(rel_path: str, text: str) -> None:
        nonlocal count
        out = ROOT / rel_path
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8")
        count += 1

    write(HUB_REL, build_hub_page(sets))
    for s in sets:
        write(set_rel(s), build_set_page(s, sets))
        items = s["items"]
        for i, q in enumerate(items):
            write(
                q_rel(s, int(q["no"])),
                build_question_page(s, q, items[i - 1] if i > 0 else None, items[i + 1] if i + 1 < len(items) else None),
            )
    return count


def main(argv: list[str]) -> int:
    sets = load_sets()
    errs = validate(sets)
    for w in similarity_warnings(sets):
        print("[WARN]", w)
    if errs:
        for e in errs:
            print("[ERROR]", e)
        return 1
    n_q = sum(len(s["items"]) for s in sets)
    if argv[:1] == ["check"]:
        print(f"kakomon: OK（{len(sets)}回・{n_q}問）")
        return 0
    if Q_DIR.exists():
        shutil.rmtree(Q_DIR)
    Q_DIR.mkdir(parents=True)
    write_js(sets)
    shutil.copyfile(CSS_SRC, ROOT / CSS_REL)
    pages = build_pages(sets)
    print(f"kakomon: {len(sets)}回・{n_q}問 → {OUT_JS.relative_to(ROOT)}, q/kakomon/ {pages}ページ")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
