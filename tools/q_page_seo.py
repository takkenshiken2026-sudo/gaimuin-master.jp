# -*- coding: utf-8 -*-
"""過去問・実践演習・一問一答の一覧／各問ページ向け SEO 文言（site-config.json の seoCopy）。"""

from __future__ import annotations

import html
import re

from tools.build_past_question_pages import meta_description
from tools.site_config import CONFIG, brand_name, exam_name, exam_name_seo, practice_tiers

_COMBINED_EXAM_SUFFIX_RE = re.compile(r"^(.+?)（.+）$")

MODE_LABEL: dict[str, str] = {
    "past": "過去問",
    "practice": "実践演習",
    "ichimon": "一問一答",
}


def seo_copy() -> dict[str, str]:
    raw = CONFIG.get("seoCopy") if isinstance(CONFIG.get("seoCopy"), dict) else {}
    return {
        "mockExam": str(raw.get("mockExam") or "模試・模擬試験"),
        "studyModes": str(raw.get("studyModes") or "過去問・実践演習・一問一答"),
    }


def study_modes_note_html() -> str:
    """一覧・各問ページ本文に置く短い学習導線（表示＋検索キーワードの自然な含有）。"""
    c = seo_copy()
    text = (
        f"{exam_name()}の{c['studyModes']}と{c['mockExam']}対策を、このサイトでまとめて学習できます。"
        "タブから他の演習モードへ移動できます。"
    )
    return f'<p class="q-study-modes-note">{html.escape(text)}</p>'


def _practice_tier_lead(tier: dict) -> str:
    custom = str(tier.get("seoLead") or "").strip()
    if custom:
        return custom
    subtitle = str(tier.get("subtitle") or "").strip()
    label = str(tier.get("label") or tier.get("shortLabel") or tier.get("tag") or "").strip()
    c = seo_copy()
    if subtitle:
        return (
            f"{subtitle.rstrip('。')}。"
            f"各問題の解説ページで正誤を確認し、アプリで{c['mockExam']}前の演習ができます。"
        )
    if label:
        return (
            f"{label}向けの実践演習を分野別にまとめています。"
            f"{c['mockExam']}に近い形式で力を測る演習として学習できます。"
            "各問題の解説ページで正誤を確認し、アプリで演習できます。"
        )
    return index_lead("practice")


def index_lead(mode: str, *, tier: dict | None = None) -> str:
    if mode == "practice" and tier:
        return _practice_tier_lead(tier)
    ex = exam_name()
    c = seo_copy()
    if mode == "past":
        return (
            f"{ex}の過去問を年度別・分野別にまとめています。"
            f"{c['mockExam']}前の出題傾向の確認や、{c['studyModes']}の中心コンテンツとして使えます。"
            "検索と絞り込みで目的の問題を探し、解説ページで正誤と解説を確認できます。"
        )
    if mode == "practice":
        from tools.site_config import ichimon_enabled, practice_formats

        if not ichimon_enabled() and practice_formats():
            return (
                f"{ex}の実践演習を分野別にまとめています。"
                "〇×方式と五肢選択方式を選んで、二種外務員の本番形式に近い演習ができます。"
                "各問題の解説ページで正誤を確認し、アプリで演習できます。"
            )
        return (
            f"{ex}の実践演習を分野別にまとめています。"
            f"{c['mockExam']}に近い形式で力を測る演習として、{c['studyModes']}と組み合わせて学習できます。"
            "各問題の解説ページで正誤を確認し、アプリで演習できます。"
        )
    return (
        f"{ex}の一問一答を年度・分野別にまとめています。"
        f"{c['mockExam']}前の知識確認や、{c['studyModes']}の隙間学習に使えます。"
        "検索と絞り込みのあと、解説ページからアプリ演習へ進めます。"
    )


def index_meta_description(mode: str, *, count: int, tier: dict | None = None) -> str:
    ex = exam_name()
    c = seo_copy()
    if mode == "practice" and tier:
        custom = str(tier.get("seoDescription") or "").strip()
        if custom:
            # 区分ごとの説明文（site-config.json の practiceTiers[].seoDescription。{count} は問題数）
            return meta_description(custom.replace("{count}", str(count)), 155)
        label = str(
            tier.get("label") or tier.get("shortLabel") or tier.get("tag") or ""
        ).strip()
        subject = f"{label}の実践演習" if label else "実践演習"
        base = (
            f"{subject}{count}問を分野別に掲載。"
            f"{c['mockExam']}前の演習として{c['studyModes']}と併用可能。"
            "検索・絞り込みと解説ページに対応。"
        )
        return meta_description(base, 155)
    if mode == "past":
        base = (
            f"{ex}の過去問{count}問を年度・分野別に掲載。"
            f"{c['mockExam']}対策・{c['studyModes']}の学習に対応。"
            "検索・絞り込みのあと解説ページへ。"
        )
    elif mode == "practice":
        base = (
            f"{ex}の実践演習{count}問を分野別に掲載。"
            f"{c['mockExam']}前の演習として{c['studyModes']}と併用可能。"
            "検索・絞り込みと解説ページに対応。"
        )
    else:
        base = (
            f"{ex}の一問一答{count}問を年度・分野別に掲載。"
            f"{c['mockExam']}・本番前の{c['studyModes']}学習に対応。"
            "検索・絞り込みと解説に対応。"
        )
    return meta_description(base, 155)


_ICHIMON_META_SUFFIX_RE = re.compile(
    r"(は正しい|は誤り|は誤っている|は正しくない|は間違い)[。．]?\s*$"
)


def ichimon_meta_snippet(statement: str, *, answer: str = "") -> str:
    """一問一答 meta 用。設問末尾の「は正しい」等を除去（正答記号は answer_tail で付与）。"""
    s = (statement or "").strip()
    return _ICHIMON_META_SUFFIX_RE.sub("", s).rstrip("。． ")


def question_meta_description(
    mode: str,
    *,
    headline: str,
    category: str,
    body: str = "",
    answer_tail: str = "",
) -> str:
    """各問ページの meta description（問題文抜粋＋正答＋モード横断の一言）。"""
    c = seo_copy()
    prefix = f"{headline}・{category}。"
    if mode == "past":
        tail = f"{c['mockExam']}対策や{c['studyModes']}と併用して学習できます。"
    elif mode == "practice":
        tail = (
            f"{c['mockExam']}前の演習として{c['studyModes']}と併用できます。"
            "選択肢と解説を掲載。"
        )
    else:
        tail = f"{c['mockExam']}前の確認に。{c['studyModes']}と併用できます。正誤と解説を掲載。"
    ans = (answer_tail or "").strip()
    ans_part = f" 正答: {ans}。" if ans else ""
    core = body.strip() if body.strip() else tail
    if body.strip():
        combo = prefix + core + ans_part
        if len(combo) + len(tail) <= 140:
            return meta_description(combo + tail, 155)
        if len(combo) <= 150:
            return meta_description(combo, 155)
        return meta_description(prefix + core[: max(40, 120 - len(prefix) - len(ans_part))] + ans_part, 155)
    combo = prefix + ans_part + tail if ans_part else prefix + tail
    return meta_description(combo, 155)


def index_search_placeholder(mode: str) -> str:
    if mode == "ichimon":
        return "例：2026-01-1、分野、問題文…"
    return "例：第1問、分野、問題文…"


def index_search_index_suffix() -> str:
    """一覧 JSON の search 列に足す共通キーワード。"""
    c = seo_copy()
    return f"{c['mockExam']} {c['studyModes']}"


def index_h1(mode: str, *, tier: dict | None = None) -> str:
    """一覧ページの H1（試験名＋モード名を先頭に）。"""
    if mode == "practice" and tier:
        custom = str(tier.get("seoH1") or "").strip()
        if custom:
            return custom
        tier_label = str(
            tier.get("label") or tier.get("shortLabel") or tier.get("tag") or ""
        ).strip()
        if tier_label:
            return f"{tier_label} {MODE_LABEL[mode]}"
    if mode == "practice" and practice_tiers():
        # 区分ごとの一覧をまとめたページ（特別会員を含む試験名）
        return f"{exam_name_seo()} {MODE_LABEL[mode]}"
    return f"{exam_name()} {MODE_LABEL[mode]}"


def index_page_title(mode: str, *, tier: dict | None = None) -> str:
    """一覧ページの <title>（試験名・モード・模試キーワード・ブランド）。"""
    c = seo_copy()
    label = MODE_LABEL[mode]
    if mode == "past":
        sub = f"{c['mockExam']}対策"
    elif mode == "practice":
        sub = f"{c['mockExam']}前の演習"
    else:
        sub = f"{c['mockExam']}前の確認"
    if mode == "practice" and tier:
        custom = str(tier.get("seoTitle") or "").strip()
        if custom:
            return f"{custom}｜{brand_name()}"
        tier_label = str(
            tier.get("label") or tier.get("shortLabel") or tier.get("tag") or ""
        ).strip()
        if tier_label:
            return f"{tier_label} {label}一覧｜{sub}｜{brand_name()}"
    if mode == "practice" and practice_tiers():
        return f"{exam_name_seo()} {label}一覧｜{sub}｜{brand_name()}"
    return f"{exam_name()} {label}一覧｜{sub}｜{brand_name()}"


def practice_hub_lead() -> str:
    tiers = practice_tiers()
    labels = [
        str(t.get("shortLabel") or t.get("tag") or t.get("label") or "").strip()
        for t in tiers
    ]
    labels = [x for x in labels if x]
    if len(labels) >= 3:
        joined = "・".join(labels)
        return (
            f"{exam_name()}の実践演習を、{joined}の試験ごとに分けて掲載しています。"
            "銀行・保険会社などの社員が受ける特別会員の試験は、範囲が一般の試験と違うため専用の一覧にしています。"
            "それぞれの一覧から分野別に問題を探し、解説ページやアプリで演習できます。"
        )
    if len(labels) >= 2:
        joined = "と".join(labels[:2])
        return (
            f"{exam_name()}の実践演習を{joined}向けに分けて掲載しています。"
            "それぞれの一覧から分野別に問題を探し、解説ページやアプリで演習できます。"
        )
    return index_lead("practice")


def _tier_labels_phrase() -> str:
    labels = [
        str(t.get("shortLabel") or t.get("tag") or "").strip() for t in practice_tiers()
    ]
    labels = [x for x in labels if x]
    return "・".join(labels) if labels else "一種・二種など"


def practice_hub_meta_description(*, total_count: int) -> str:
    c = seo_copy()
    base = (
        f"{exam_name_seo()}の実践演習{total_count}問。"
        f"{_tier_labels_phrase()}の試験ごとの一覧から、{c['mockExam']}前の演習ができます。"
    )
    return meta_description(base, 155)


def past_year_display(year: int, wareki: str = "") -> str:
    """過去問の年度表示。exam_wareki があれば優先（20202 等の内部 ID を避ける）。"""
    w = (wareki or "").strip()
    if w:
        return w
    return f"{year}年"


def practice_exam_name(*, tags: list[str] | None = None, qno: int = 0) -> str:
    """実践演習各問向けの試験名。practiceTiers があるサイトは一種/二種のみ表示。"""
    tiers = practice_tiers()
    if not tiers:
        return exam_name()

    tag_set = {str(t).strip() for t in (tags or []) if str(t).strip()}
    tier_label = ""
    for tier in tiers:
        tg = str(tier.get("tag") or tier.get("shortLabel") or "").strip()
        if tg and tg in tag_set:
            tier_label = tg
            break

    if not tier_label:
        tier_id = "tier1" if qno >= 1000 else "tier2"
        for tier in tiers:
            if str(tier.get("id") or "") == tier_id:
                tier_label = str(
                    tier.get("shortLabel") or tier.get("tag") or ""
                ).strip()
                break

    if not tier_label:
        return exam_name()

    base = exam_name().strip()
    m = _COMBINED_EXAM_SUFFIX_RE.match(base)
    if m:
        return f"{m.group(1)}（{tier_label}）"
    if "（" not in base:
        return f"{base}（{tier_label}）"
    return base


def question_h1(
    mode: str,
    *,
    year: int = 0,
    qno: int = 0,
    question_id: str = "",
    category: str = "",
    year_label: str = "",
    tags: list[str] | None = None,
) -> str:
    """各問ページの H1（試験名＋モード＋識別子＋分野）。"""
    ex = practice_exam_name(tags=tags, qno=qno) if mode == "practice" else exam_name()
    label = MODE_LABEL[mode]
    if mode == "past":
        yl = (year_label or "").strip() or past_year_display(year)
        return f"{ex} {label} {yl} 第{qno}問（{category}）"
    if mode == "practice":
        return f"{ex} {label} 第{qno}問（{category}）"
    return f"{ex} {label} {question_id}（{category}）"


def question_page_title(
    mode: str,
    *,
    year: int = 0,
    qno: int = 0,
    question_id: str = "",
    category: str = "",
    year_label: str = "",
    tags: list[str] | None = None,
) -> str:
    """各問ページの <title>。"""
    return (
        f"{question_h1(mode, year=year, qno=qno, question_id=question_id, category=category, year_label=year_label, tags=tags)}"
        f"｜{brand_name()}"
    )


def question_meta_headline(
    mode: str,
    *,
    year: int = 0,
    qno: int = 0,
    question_id: str = "",
    year_label: str = "",
    tags: list[str] | None = None,
) -> str:
    """各問 meta description の headline 用。"""
    ex = practice_exam_name(tags=tags, qno=qno) if mode == "practice" else exam_name()
    label = MODE_LABEL[mode]
    if mode == "past":
        yl = (year_label or "").strip() or past_year_display(year)
        return f"{ex}の{label} {yl} 第{qno}問"
    if mode == "practice":
        return f"{ex}の{label} 第{qno}問"
    return f"{ex}の{label} {question_id}"


def practice_tier_guide_html(tier: dict | None, href) -> str:
    """区分の一覧ページに置く「試験の説明記事・アプリで解く」の案内（practiceTiers[].guideSlug がある区分だけ）。

    href: サイトのルートからのパスを、そのページからの相対パスに直す関数。
    """
    if not tier:
        return ""
    slug = str(tier.get("guideSlug") or "").strip()
    if not slug:
        return ""
    label = str(tier.get("label") or tier.get("shortLabel") or "").strip()
    tid = str(tier.get("id") or "").strip()
    guide = html.escape(href(f"articles/{slug}/index.html"))
    app = html.escape(href("index.html") + f"#orig-{tid}")
    return (
        '<p class="q-tier-guide">'
        f'<a href="{guide}">{html.escape(label)}試験の範囲と勉強法を読む</a>'
        f'<a href="{app}">アプリで{html.escape(label)}の問題を解く</a>'
        "</p>"
    )


# ---------------------------------------------------------------------------
# 実践演習の各問ページ: タイトルに「論点名」と「要点（explanation_summary）」を入れる（サイト固有・SEO 2026-12）
# 「第50問（金融商品取引法）」のような番号だけのタイトルは、論点で検索する受験者の検索語に一致しないため。
# ---------------------------------------------------------------------------

_PRACTICE_META_TAGS = frozenset(
    {
        "standard", "basic", "Phase1", "〇×", "五肢", "計算",
        "一種", "二種", "特別会員一種", "特別会員二種",
        "第一種外務員", "第二種外務員", "特別会員一種外務員", "特別会員二種外務員",
        "基本", "定義", "制度", "取引", "売買", "業者", "発行", "契約", "投資", "損失", "損益",
        "期間", "金利", "注文", "販売", "銀行", "受験", "業態", "業種", "監督", "登録", "代理", "媒介",
    }
)
_PRACTICE_TAG_ALIAS = {
    "デリバ": "デリバティブ",
    "マネロン": "マネー・ローンダリング",
    "コンプラ": "コンプライアンス",
    "金サ法": "金融サービス提供法",
    "金販法": "金融サービス提供法",
    "犯収法": "犯罪収益移転防止法",
    "インサイダー": "インサイダー取引",
    "TOB": "公開買付け",
    "5%ルール": "5％ルール",
}
_STEM_TOPIC_RE = re.compile(r"^(.{2,20}?)(?:に関する|についての|について)")


def practice_topic(*, tags: list[str] | None, stem: str = "", qtype: str = "") -> str:
    """実践演習1問の論点名（タイトル用）。五肢は問題文の「〇〇に関する」を優先、なければタグ。"""
    s = (stem or "").strip()
    if qtype != "marubatsu":
        m = _STEM_TOPIC_RE.match(s)
        cand = m.group(1) if m else ""
        balanced = cand.count("「") == cand.count("」") and cand.count("（") == cand.count("）")
        if cand and balanced and "、" not in cand and "。" not in cand:
            return cand
    for t in tags or []:
        t = str(t).strip()
        if not t or t in _PRACTICE_META_TAGS:
            continue
        return _PRACTICE_TAG_ALIAS.get(t, t)
    return ""


def _practice_short_exam(tags: list[str] | None, qno: int) -> str:
    """「証券外務員（二種）」→「外務員二種」、「証券外務員（特別会員一種）」→「特別会員一種外務員」。"""
    ex = practice_exam_name(tags=tags, qno=qno)
    m = re.search(r"（(.+?)）", ex)
    if not m:
        return ex
    tier = m.group(1)
    if tier.startswith("特別会員"):
        return f"{tier}外務員"
    return f"外務員{tier}"


def _practice_format_label(qtype: str) -> str:
    return "〇×問題" if qtype == "marubatsu" else "五肢選択問題"


def practice_question_title(
    *,
    qno: int,
    category: str,
    tags: list[str] | None,
    stem: str,
    summary: str,
    qtype: str,
) -> str:
    """例: 預金は有価証券ではない｜有価証券の〇×問題（外務員二種 第1問）｜証外マスター"""
    topic = practice_topic(tags=tags, stem=stem, qtype=qtype) or category
    point = (summary or "").strip().rstrip("。")
    short = _practice_short_exam(tags, qno)
    fmt = _practice_format_label(qtype)
    if point and len(point) <= 36:
        return f"{point}｜{topic}の{fmt}（{short} 第{qno}問）｜{brand_name()}"
    return f"{topic}の{fmt}｜{short} 実践演習 第{qno}問（{category}）｜{brand_name()}"


def practice_question_h1(*, qno: int, category: str, tags: list[str] | None, stem: str, qtype: str) -> str:
    """例: 有価証券の〇×問題｜証券外務員（二種） 実践演習 第1問（解答を明かさない見出し）"""
    topic = practice_topic(tags=tags, stem=stem, qtype=qtype) or category
    ex = practice_exam_name(tags=tags, qno=qno)
    return f"{topic}の{_practice_format_label(qtype)}｜{ex} 実践演習 第{qno}問"
