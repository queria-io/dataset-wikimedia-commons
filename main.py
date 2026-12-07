"""Wikimedia Commons のデータパイプライン。

1. files: 日本の Wikidata の項目の画像の情報を Commons から取る
2. dbt:   dbt ビルド
"""

import logging

from dbt.cli.main import dbtRunner

from pipelines.commons import download_files

# dbt を import した時点で、依存先の snowplow_tracker が basicConfig() を呼んでルートロガーに
# ハンドラを付ける。後から呼ぶ basicConfig は効かないので、force で付け直す
logging.basicConfig(level=logging.INFO, format="%(message)s", force=True)
logger = logging.getLogger("pipelines")


def dbt_build():
    dbt = dbtRunner()
    for command in (["deps"], ["build"]):
        result = dbt.invoke(command)
        if not result.success:
            raise SystemExit(f"dbt {' '.join(command)} failed")


def main():
    logger.info("1/2: files (Wikimedia Commons)")
    download_files()

    logger.info("2/2: dbt build")
    dbt_build()


if __name__ == "__main__":
    main()
