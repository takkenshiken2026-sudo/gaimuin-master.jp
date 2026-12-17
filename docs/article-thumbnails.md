# 試験ガイド記事のサムネイル

試験ガイド（`articles/`）の各記事に、記事ごとのサムネイル画像を付ける仕組み。

- **SNS 共有画像**（`og:image` / `twitter:image`）と構造化データ（JSON-LD）の `image` に使う
- **記事一覧カード**（`articles/index.html`）の画像に使う（PC はカード上部、スマホは左に小さく）
- 画像が無い記事（日本語フォントが無い環境でビルドした場合など）は、共通画像 `assets/brand/og-image.png` を使う

## 新しい記事を追加したとき（自動）

**何もしなくてよい。** `python3 tools/build_all.py`（GitHub Actions の公開時も同じ）の中で
`tools/article_thumbnails.py` が動き、サムネイルが無い記事の分だけ自動で作る。

- **写真**: `data/article_thumbnail_photo_pool.csv` の、その記事の分類（genre）の候補から選ぶ。
  同じ分類の記事でまだ使っていない写真を優先し、全部使っていれば使用回数の少ないものを選ぶ
- **見出し**: 記事タイトルの「｜」より前。先頭の「証券外務員試験の」などは省く（小さい文字の「証券外務員試験」と重なるため）。
  「｜」が無いタイトルは「？」の後ろを補足にする。2行に分けるときは助詞の後ろなど語の切れ目で改行する
- **補足**: 記事タイトルの「｜」より後
- **手元でビルドしたとき**は、自動で決めた写真と見出しを `data/article_thumbnails.csv` の末尾に追記する。
  次回からはその行が使われるので、写真が勝手に変わらない。気になれば表を直して作り直す（下の手順）
- **GitHub Actions** では対応表に追記しない（公開時に毎回同じ規則で作る）。手元でビルドしてから
  コミットすると、画像と対応表の行もコミットされ、本番で使われる画像が固定される

## ファイル

| パス | 内容 | 公開 |
|------|------|------|
| `images/images-web/` | 元写真（素材置き場） | しない |
| `data/article_thumbnails.csv` | 記事ごとの写真と、画像に載せる文字の対応表 | しない |
| `data/article_thumbnail_photo_pool.csv` | 自動で選ぶときの、分類ごとの写真の候補（`;` 区切り） | しない |
| `tools/article_thumbnails.py` | サムネイル生成スクリプト（`build_all.py` から毎回呼ばれる） | しない |
| `images/thumbnails/{slug}.jpg` | 1200×630・共有画像用 | する |
| `images/thumbnails/{slug}-card.webp` | 640×336・一覧カード用 | する |

## 対応表の列（`data/article_thumbnails.csv`）

| 列 | 内容 |
|----|------|
| `slug` | 記事の slug（`data/guide_articles.csv` と同じ） |
| `photo` | `images/images-web/` 内のファイル名 |
| `kicker` | 見出しの上の小さい文字。空欄なら「証券外務員試験」 |
| `main` | 大きい見出し。`\|` の位置で改行（最大2行。1行6文字程度で改行を入れる）。`\|` が無ければ1行に収まるよう縮小 |
| `sub` | 見出しの下の補足（1行に収まるよう自動で縮小。長すぎると2行、それでも収まらなければ末尾を「…」） |
| `focus_x` / `focus_y` | 任意。写真の切り抜き位置（0〜1、既定 0.5）。列が無ければ中央 |

## 写真や見出しを直すとき

```bash
# 対応表を直したあと、その記事だけ作り直す
python3 tools/article_thumbnails.py --slug pass-score --force

# デザインを変えたとき（全件作り直す）
python3 tools/article_thumbnails.py --force

# その後、通常どおりビルド
python3 tools/build_all.py
```

写真を追加するときは `images/images-web/` に置き、使いたい分類の行に
`data/article_thumbnail_photo_pool.csv` でファイル名を足す。

## 日本語フォント

ヒラギノ（Mac 標準）か Noto Sans CJK が必要。GitHub Actions では `deploy-pages.yml` で `fonts-noto-cjk` を入れている。
日本語フォントが無い環境では、文字化けした画像を作らないよう生成を省く（ビルドは止めない）。
その場合、画像が無い記事は共通画像 `assets/brand/og-image.png` を使う。

Linux でフォントを入れる: `sudo apt-get install -y fonts-noto-cjk`

## 注意

- 共有画像の URL には画像の中身から作った版番号（`?v=...`）が付くため、作り直すと SNS 側の古い画像キャッシュも切り替わる。
- 一覧カードの画像は見出しと同じ内容なので `alt=""`（読み上げの重複を避ける）。共有画像の代替テキストは記事タイトル。
- マスク姿の写真（`businessman-mask-receiving.webp`）と、職場のハラスメントを連想させる写真（`office-shoulder-harassment.webp`）は
  自動の候補に入れていない。
