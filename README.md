# Wikimedia Commons

国（P17）が日本の Wikidata の項目に付いた画像（P18）について、Wikimedia Commons での URL・大きさ・作者・ライセンスを SQL で引けるようにしたデータセットです。施設・寺社・駅・山などの写真を、作者とライセンスの表示つきで使うためのデータです。

## 出典と利用条件

[Wikimedia Commons](https://commons.wikimedia.org/) のファイルの情報（API の imageinfo）を加工しています。

- 画像そのものはこのデータセットに含みません。画像は `image_url`・`thumbnail_url` から Commons の配信を読み込みます
- 画像のライセンスは画像ごとに異なります（CC BY・CC BY-SA・CC0・パブリックドメインなど）。画像を表示するときは、作者（`artist`）・ライセンス（`license`）・元のページ（`source_url`）を画像の近くに表示してください
- `restrictions` に `personality` がある画像には人が写っています。写っている人の権利は、ライセンスとは別に守る必要があります

## テーブル

| テーブル | 内容 |
| --- | --- |
| `images.files` | 1 行が 1 ファイル。ファイル名、形式、大きさ、画像と縮小画像（幅 640 ピクセル）の URL、作者、ライセンス、表示の要否、注意書き、出典 URL |

## 使い方

Wikidata の項目の写真を、作者とライセンスつきで取り出す:

```sql
SELECT
    i.id,
    i.label_ja,
    f.thumbnail_url,
    f.artist,
    f.license,
    f.source_url
FROM wikidata.items.items AS i
JOIN wikidata.items.statements AS s
    ON s.id = i.id AND s.property = 'P18' AND s.rank <> 'deprecated'
JOIN wikimedia_commons.images.files AS f
    ON f.file_name = s.value
WHERE i.id = 'Q176821';
```

人の写っていない写真だけを、ライセンスごとに数える:

```sql
SELECT license, count(*) AS files
FROM wikimedia_commons.images.files
WHERE NOT list_contains(restrictions, 'personality')
GROUP BY ALL
ORDER BY files DESC;
```

## 収録範囲

- 収録するのは、国（P17）が日本の Wikidata の項目の P18（画像）に入っているファイルです。ロゴ（P154）や地図（P242）は入りません
- Commons で削除されたファイルは入りません。P18 の名前が別のファイルへの転送のときは、P18 の名前の行に転送先のファイルの情報を入れます

## ビルド

```bash
git clone https://github.com/queria-io/dataset-shared.git shared  # 初回のみ。更新は git -C shared pull
uv sync
bash scripts/build.sh
```

`main.py` が Wikidata Query Service で P17 が日本の項目の P18 のファイル名を集め、Commons の API（`imageinfo`）で 50 件ずつ情報を取ります。API の回数制限（連絡先つきの User-Agent で毎分 200 回）に合わせて、同時に 3 本まで、呼び出しを始める間を空けて送ります。そのあと dbt build でテーブルを作り直します。Sync は毎月 5 日 03:00（JST）に取得し直します。

取得した情報を行にする処理は、テスト用のページで確認できます。

```bash
uv run python -m unittest discover -s tests -p 'test_*.py'
```

## ライセンス

このリポジトリのコードのライセンスは [MIT](LICENSE.md) です。データには適用されません。データの利用条件は、出典の説明を確認してください。
