# 証外マスター（gaimuin-master）

## 本番

| 項目 | 値 |
|------|-----|
| サイトID | `gaimuin-master` |
| ブランド名 | 証外マスター |
| 試験名 | 証券外務員（一種・二種） |
| 公開 URL | https://gaimuin-master.jp（**取得・DNS 設定前** — CNAME / GitHub Pages カスタムドメインは取得後に有効化） |
| GitHub Pages（暫定） | https://takkenshiken2026-sudo.github.io/gaimuin-master/ |
| Git | https://github.com/takkenshiken2026-sudo/gaimuin-master.jp |
| ローカル | `/Users/otedaiki/Projects/gaimuin-master` |

## デプロイ

| 項目 | 値 |
|------|-----|
| 方式 | GitHub Actions（[DEPLOY.md](../../docs/DEPLOY.md) 標準） |
| ワークフロー | `.github/workflows/deploy-pages.yml` |
| トリガー | `main` push / `workflow_dispatch` |
| GitHub 設定 | Settings → Pages → **Source: GitHub Actions** |
| ビルド | `python3 tools/build_all.py` → `public_site/` |

## 新規サイト初回セットアップ

2026-06-16: `exam-site-shell` からコピーして初期化。

```bash
cd ~/Projects/gaimuin-master
python3 tools/generate_brand_assets.py
python3 tools/apply_site_config.py
python3 tools/build_all.py
python3 tools/validate_site_integration.py
```

**ドメイン:** `gaimuin-master.jp`（`site-config.json` / ルート `CNAME` に記載済み）。レジストラ取得・DNS・GitHub Pages カスタムドメインは取得後に有効化してください。

## 同期（テンプレ root で実行）

```bash
cd ~/Projects/exam-site-shell
python3 tools/check_template_drift.py --target ~/Projects/gaimuin-master
python3 tools/sync_from_template.py --target ~/Projects/gaimuin-master --dry-run
python3 tools/sync_from_template.py --target ~/Projects/gaimuin-master --build
```

- 契約・検証: [docs/integration-checklist.md](../../docs/integration-checklist.md)
- 横断一覧: [docs/site-registry.md](../../docs/site-registry.md)

## サイト固有メモ

- 対象: **証券外務員一種・二種**（内部管理責任者は別サイト検討）
- `site-config.json` の `fields` は JSDA 公式テキストの大分類に合わせて 4 分野（商品・勧誘・金商法・その他法令/業務）
- 過去問 CSV・用語 300 件・ガイド 50 本以内はこれから拡充
- CBT 対応: マークシート形式（`extendedCorrectAnswers` は未使用）

## コンテンツ TODO

| 項目 | 目標 | 状態 |
|------|------|------|
| `glossary_terms.csv` | 300+ | **300件**／**編集合格 0/300**（2026-06-21 全文リセット・準備中スタブ）／expert batch33〜で再執筆 |
| `guide_articles.csv` | 50以内 | **50本 published**（通常47＋アフィリ3） |
| 実践演習（二種） | 70問（本番相当）→拡充620 | **620問デプロイ済み**（Phase3 batch50〜62）／[作問手順](practice-tier2-workflow.md) |
| 実践演習の解説（一種・二種 1,120問） | 全問を丁寧な解説に | **v2 で全1,120問書き直し・一次情報でファクトチェック済み**（2026-11）／正本 `data/practice_explanations_v2/` |
| 過去問 | 年度別 | 非表示（hidePast） |
| アフィリエイト | ~10 本 | **3本 published**（textbooks / problem-books / mock-exam）／残7 slug は未着手 |

## 試験形式（公式・2025-06 確認）

| 区分 | 問数 | 時間 |
|------|------|------|
| 二種 | 70問（〇×50＋五肢20） | 2時間 |
| 一種 | 100問（〇×70＋五肢30） | 2時間40分 |

正本: https://www.jsda.or.jp/gaimuin/shiken.html

## 最終同期

- 日付: 2026-06-18
- 備考: 二種実践演習 **620問デプロイ済み**（Phase3 batch50〜62）。用語 expert batch31 まで進行中。

## テンプレ同期時の注意（2026-11 追加）

実践演習の解説 v2 のため、次の **テンプレ同期対象（`template_sync_manifest.txt`）のファイルを本番側で改修** している。
テンプレ（exam-site-shell）から `sync_from_template.py` を実行すると上書きされ、改修が失われる。

| ファイル | 本番側の改修内容 | 上書きされた場合の影響 |
|---|---|---|
| `tools/build_practice_ichimon_pages.py` | 実践演習ページの robots を noindex → index, follow | 実践演習 1,120 ページが再び noindex になる |
| `tools/q_explanation.py` | v2 解説の行は `practice_explanations_v2.build_v2_explanation_html` で描画 | 解説ページの構成（ひとことで／正解の理由／他の選択肢／覚え方）が旧形式に戻る |
| `tools/csv_to_exam_site_past_js.py` | 学習アプリ用 `exp` を「要約＋一言説明」に | ○×一問一答の解説が短い要約だけに戻る |
| `tools/build_all.py` | `tools/practice_explanations_v2.py audit` をビルドに追加 | v2 解説の品質チェックが走らなくなる |

`index.html`（学習アプリで `expHtml` を表示する改修）は site-only のため上書きされない。

**対策済み（2026-11）:** テンプレの `sites/gaimuin-master/site-only.paths` に上記4ファイルと `tools/practice_explanations_v2.py`・`data/practice_explanations_v2/` を登録した。`sync_from_template.py` は target の `siteId` から自動でこのリストを読み込み、上書きしない（`--dry-run` で確認可）。`--no-site-auto` や `--site-only` を指定すると保護が外れるので指定しないこと。
