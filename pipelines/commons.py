"""Wikimedia Commons から、日本の Wikidata の項目の画像（P18）の情報を取る。

1. Wikidata Query Service（SPARQL）で、国（P17）が日本の項目の画像（P18）のファイル名を集める
2. Commons の API（imageinfo）で、50 件ずつ画像の URL・大きさ・作者・ライセンスを取る
3. data/files/file.ndjson.gz に書く
"""

import gzip
import json
import logging
import re
import threading
import time
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from html.parser import HTMLParser
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import unquote, urlencode
from urllib.request import Request

from shared.fetch import replacing, request

logger = logging.getLogger("pipelines")

# Wikimedia の API は、連絡先の URL を含む User-Agent の利用者に毎分 200 回まで答える
USER_AGENT = "QueriaDatasetWikimediaCommons/1.0 (https://github.com/queria-io/dataset-wikimedia-commons) python-urllib"
SPARQL_URL = "https://query.wikidata.org/sparql"
API_URL = "https://commons.wikimedia.org/w/api.php"

OUTPUT_DIR = Path("data/files")

JAPAN_IMAGES_QUERY = "SELECT DISTINCT ?file WHERE { ?item wdt:P17 wd:Q17 ; wdt:P18 ?file . }"
FILE_PATH_PREFIX = "http://commons.wikimedia.org/wiki/Special:FilePath/"
# imageinfo が 1 回で返すファイルの上限（ログインしない利用者）
BATCH_SIZE = 50
# 一覧や地図のカードに出す大きさの縮小画像を、幅を決めて作らせる
THUMBNAIL_WIDTH = 640
# 縮小画像の URL のファイル名の頭にある幅 (…/960px-Name.jpg)
_THUMB_WIDTH = re.compile(r"/(\d+)px-[^/]*$")
METADATA_KEYS = (
    "Artist", "Credit", "LicenseShortName", "LicenseUrl", "AttributionRequired",
    "Copyrighted", "Restrictions", "UsageTerms",
)
# 毎分 200 回を超えないよう、呼び出しを始める間を空け、同時に 3 本まで送る
MIN_INTERVAL = 0.31
CONCURRENCY = 3
REQUEST_TIMEOUT = 120
RATE_LIMIT_RETRIES = 30

_pace_lock = threading.Lock()
_next_call = 0.0


def _pace() -> None:
    global _next_call
    with _pace_lock:
        start = max(time.monotonic(), _next_call)
        _next_call = start + MIN_INTERVAL
    time.sleep(max(0.0, start - time.monotonic()))


def _post(url: str, form: dict[str, str]) -> bytes:
    req = Request(
        url,
        data=urlencode(form).encode(),
        headers={"User-Agent": USER_AGENT, "Content-Type": "application/x-www-form-urlencoded"},
    )
    for _ in range(RATE_LIMIT_RETRIES):
        try:
            return request(req, lambda response: response.read(), timeout=REQUEST_TIMEOUT, retries=2)
        except HTTPError as error:
            if error.code != 429:
                raise
            # 回数制限は 1 分ごと。Retry-After の秒数だけ待つ
            wait = int(error.headers.get("Retry-After") or 30) + 1
            logger.info("rate limited, retry in %ds", wait)
            time.sleep(wait)
    raise RuntimeError(f"{url}: still rate limited after {RATE_LIMIT_RETRIES} retries")


def japan_image_names() -> list[str]:
    """P17 が日本の項目の P18 のファイル名を、名前の順に返す。"""
    body = json.loads(_post(SPARQL_URL, {"query": JAPAN_IMAGES_QUERY, "format": "json"}))
    names = {
        unquote(binding["file"]["value"].removeprefix(FILE_PATH_PREFIX))
        for binding in body["results"]["bindings"]
        if binding["file"]["value"].startswith(FILE_PATH_PREFIX)
    }
    return sorted(names)


def get_imageinfo(names: list[str]) -> list[tuple[str, dict]]:
    """imageinfo でファイルの情報を取る。頼んだ名前とページ（formatversion 2）の組を返す。

    転送されたファイルは転送先の情報を返す。名前は Wikidata の P18 と結べるよう、頼んだ名前のままにする。
    """
    _pace()
    body = json.loads(
        _post(
            API_URL,
            {
                "action": "query",
                "format": "json",
                "formatversion": "2",
                "prop": "imageinfo",
                "iiprop": "url|size|mime|extmetadata",
                "iiurlwidth": str(THUMBNAIL_WIDTH),
                "iiextmetadatafilter": "|".join(METADATA_KEYS),
                "redirects": "1",
                "titles": "|".join(f"File:{name}" for name in names),
            },
        )
    )
    if "error" in body:
        raise RuntimeError(f"imageinfo: {body['error']}")
    return pages_by_name(names, body.get("query", {}))


def pages_by_name(names: list[str], query: dict) -> list[tuple[str, dict]]:
    """API が書き直した名前（normalized・redirects）をたどり、頼んだ名前ごとのページを返す。"""
    renamed = {item["from"]: item["to"] for key in ("normalized", "redirects") for item in query.get(key, [])}
    pages = {page["title"]: page for page in query.get("pages", [])}

    def resolve(title: str) -> str:
        seen = set()
        while title in renamed and title not in seen:
            seen.add(title)
            title = renamed[title]
        return title

    return [(name, pages[title]) for name in names if (title := resolve(f"File:{name}")) in pages]


class _Text(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []

    def handle_data(self, data: str) -> None:
        self.parts.append(data)


def plain_text(html: str | None) -> str | None:
    """作者・クレジットの HTML から文字だけを取り出す。"""
    if not html:
        return None
    parser = _Text()
    parser.feed(html)
    text = " ".join("".join(parser.parts).split())
    return text or None


def _flag(value: str | None) -> bool | None:
    return None if value is None else value.strip().lower() == "true"


def thumbnail_size(info: dict) -> tuple[int | None, int | None]:
    """縮小画像の実際の大きさ。Commons は頼んだ幅 (thumbwidth) より大きい決まった幅 (960px など) の画像の URL を
    返すことがあるので、URL の「960px-」の幅を使い、高さは縦横比で計算する。"""
    width, height = info.get("thumbwidth"), info.get("thumbheight")
    found = _THUMB_WIDTH.search(info.get("thumburl") or "")
    if not found or not width or not height:
        return width, height
    actual = int(found.group(1))
    return actual, round(height * actual / width)


def file_row(name: str, page: dict) -> dict | None:
    """imageinfo のページを、頼んだ名前（P18 の値）の 1 行にする。無いファイルは None。"""
    if page.get("missing") or page.get("invalid") or not page.get("imageinfo"):
        return None
    info = page["imageinfo"][0]
    meta = {key: (value or {}).get("value") for key, value in (info.get("extmetadata") or {}).items()}
    restrictions = meta.get("Restrictions")
    return {
        "file_name": name,
        "mime": info.get("mime"),
        "width": info.get("width"),
        "height": info.get("height"),
        "size_bytes": info.get("size"),
        "image_url": info.get("url"),
        "thumbnail_url": info.get("thumburl"),
        **dict(zip(("thumbnail_width", "thumbnail_height"), thumbnail_size(info))),
        "artist": plain_text(meta.get("Artist")),
        "artist_html": meta.get("Artist"),
        "credit": plain_text(meta.get("Credit")),
        "license": meta.get("LicenseShortName"),
        "license_url": meta.get("LicenseUrl"),
        "usage_terms": meta.get("UsageTerms"),
        "attribution_required": _flag(meta.get("AttributionRequired")),
        "copyrighted": _flag(meta.get("Copyrighted")),
        "restrictions": sorted(r for r in restrictions.split("|") if r) if restrictions else [],
        "source_url": info.get("descriptionurl"),
    }


def batches(names: list[str], size: int = BATCH_SIZE) -> Iterator[list[str]]:
    for start in range(0, len(names), size):
        yield names[start : start + size]


def download_files(
    names: list[str] | None = None,
    output_dir: Path = OUTPUT_DIR,
    fetch: Callable[[list[str]], list[tuple[str, dict]]] = get_imageinfo,
) -> int:
    """画像の情報を取り、file.ndjson.gz を書き直す。0 件なら前回の出力を残す。"""
    names = japan_image_names() if names is None else names
    logger.info("%d files", len(names))
    output_dir.mkdir(parents=True, exist_ok=True)
    count = 0
    seen = set()
    with ExitStack() as stack:
        executor = stack.enter_context(ThreadPoolExecutor(CONCURRENCY))
        # 例外のときは送っていない呼び出しを取り消して抜ける
        stack.callback(executor.shutdown, wait=False, cancel_futures=True)
        out = stack.enter_context(
            gzip.open(stack.enter_context(replacing(output_dir / "file.ndjson.gz")), "wt", encoding="utf-8")
        )
        chunks = list(batches(names))
        for number, pages in enumerate(executor.map(fetch, chunks), 1):
            for row in sorted(filter(None, (file_row(name, page) for name, page in pages)), key=lambda r: r["file_name"]):
                if row["file_name"] in seen:
                    continue
                seen.add(row["file_name"])
                out.write(json.dumps(row, ensure_ascii=False))
                out.write("\n")
                count += 1
            if number % 200 == 0:
                logger.info("%d / %d files", min(number * BATCH_SIZE, len(names)), len(names))
        if count == 0:
            raise RuntimeError("no files")
    logger.info("rows: %d", count)
    return count
