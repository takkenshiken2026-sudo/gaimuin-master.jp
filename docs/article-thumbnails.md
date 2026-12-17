# 試験ガイド記事のサムネイル

試験ガイド（`articles/`）の各記事に、記事ごとのサムネイル画像を付ける仕組み。

- **SNS 共有画像**（`og:image` / `twitter:image`）と構造化データ（JSON-LD）の `image` に使う
- **記事一覧カード**（`articles/index.html`）の画像に使う（PC はカード上部、スマホは左に小さく）
- 対応表に登録がない記事は、従来どおり共通画像 `assets/brand/og-image.png` を使う

## ファイル

| パス | 内容 | 公開 |
|------|------|------|
| `images/images-web/` | 元写真（素材置き場） | しない |
| `data/article_thumbnails.csv` | 記事ごとの写真と、画像に載せる文字の対応表 | しない |
| `tools/article_thumbnails.py` | サムネイル生成スクリプト | しない |
| `images/thumbnails/{slug}.jpg` | 1200×630・共有画像用 | する |
| `images/thumbnails/{slug}-card.webp` | 640×336・一覧カード用 | する |

## 対応表の列（`data/article_thumbnails.csv`）

| 列 | 内容 |
|----|------|
| `slug` | 記事の slug（`data/guide_articles.csv` と同じ） |
| `photo` | `images/images-web/` 内のファイル名 |
| `kicker` | 見出しの上の小さい文字。空欄なら「証券外務員試験」 |
| `main` | 大きい見出し。`\|` の位置で改行（最大2行。1行6文字程度で改行を入れる） |
| `sub` | 見出しの下の補足（1行に収まるよう自動で縮小。長すぎると2行） |
| `focus_x` / `focus_y` | 任意。写真の切り抜き位置（0〜1、既定 0.5）。列が無ければ中央 |

## 手順

日本語フォント（Noto Sans CJK またはヒラギノ）が必要なため、**CI では生成しない**。
手元で生成し、`images/thumbnails/` をコミットする。

```bash
# 新しい記事を追加したとき（足りない分だけ生成）
python3 tools/article_thumbnails.py

# 文字や写真を変えたとき（その記事だけ作り直す）
python3 tools/article_thumbnails.py --slug pass-score --force

# デザインを変えたとき（全件作り直す）
python3 tools/article_thumbnails.py --force

# その後、通常どおりビルド
python3 tools/build_all.py
```

Linux でフォントが無い場合: `sudo apt-get install -y fonts-noto-cjk`

## 注意

- 共有画像の URL には画像の中身から作った版番号（`?v=...`）が付くため、作り直すと SNS 側の古い画像キャッシュも切り替わる。
- 一覧カードの画像は見出しと同じ内容なので `alt=""`（読み上げの重複を避ける）。共有画像の代替テキストは記事タイトル。
- 写真は同じ分類（ジャンル）の記事で重複しないように割り当てている。差し替えは対応表の `photo` を変えて `--force` で作り直す。
