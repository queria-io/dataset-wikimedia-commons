import gzip
import json
import tempfile
import unittest
from pathlib import Path

from pipelines import commons


def page(title, **metadata):
    return {
        "title": f"File:{title}",
        "imageinfo": [{
            "url": f"https://upload.wikimedia.org/wikipedia/commons/a/ab/{title}",
            "descriptionurl": f"https://commons.wikimedia.org/wiki/File:{title}",
            "thumburl": f"https://upload.wikimedia.org/wikipedia/commons/thumb/a/ab/{title}/640px-{title}",
            "thumbwidth": 640, "thumbheight": 480, "width": 4000, "height": 3000, "size": 123456,
            "mime": "image/jpeg",
            "extmetadata": {key: {"value": value, "source": "commons-desc-page"} for key, value in metadata.items()},
        }],
    }


KOKUGIKAN = page(
    "Ryogoku Great Sumo Hall.jpg",
    Artist='<a href="//commons.wikimedia.org/wiki/User:Example" title="User:Example">Example</a> &amp; friends',
    LicenseShortName="CC BY-SA 4.0",
    LicenseUrl="https://creativecommons.org/licenses/by-sa/4.0",
    AttributionRequired="true",
    Copyrighted="True",
    Restrictions="trademark|personality",
)


class FileRowTest(unittest.TestCase):
    def test_row(self):
        row = commons.file_row("Ryogoku Great Sumo Hall.jpg", KOKUGIKAN)
        self.assertEqual(row["file_name"], "Ryogoku Great Sumo Hall.jpg")
        self.assertEqual(row["artist"], "Example & friends")
        self.assertIn("User:Example", row["artist_html"])
        self.assertEqual((row["license"], row["attribution_required"], row["copyrighted"]), ("CC BY-SA 4.0", True, True))
        self.assertEqual(row["restrictions"], ["personality", "trademark"])
        self.assertEqual(row["thumbnail_width"], 640)
        self.assertEqual(row["source_url"], "https://commons.wikimedia.org/wiki/File:Ryogoku Great Sumo Hall.jpg")

    def test_thumbnail_wider_than_asked(self):
        info = {"thumburl": "https://thumb.wikimedia.org/a/ab/X.jpg/960px-X.jpg?utm_source=x", "thumbwidth": 640, "thumbheight": 480}
        self.assertEqual(commons.thumbnail_size(info), (960, 720))

    def test_public_domain_without_restrictions(self):
        row = commons.file_row("Old map.png", page("Old map.png", LicenseShortName="Public domain", AttributionRequired="false", Copyrighted="False"))
        self.assertEqual((row["attribution_required"], row["copyrighted"], row["restrictions"], row["artist"]), (False, False, [], None))

    def test_missing_file(self):
        self.assertIsNone(commons.file_row("Nope.jpg", {"title": "File:Nope.jpg", "missing": True}))


class PagesByNameTest(unittest.TestCase):
    def test_follows_normalized_and_redirects(self):
        query = {
            "normalized": [{"from": "File:old_name.jpg", "to": "File:Old name.jpg"}],
            "redirects": [{"from": "File:Old name.jpg", "to": "File:New name.jpg"}],
            "pages": [page("New name.jpg"), page("Plain.jpg"), {"title": "File:Gone.jpg", "missing": True}],
        }
        pairs = commons.pages_by_name(["old_name.jpg", "Plain.jpg", "Gone.jpg"], query)
        self.assertEqual([(name, p["title"]) for name, p in pairs], [
            ("old_name.jpg", "File:New name.jpg"), ("Plain.jpg", "File:Plain.jpg"), ("Gone.jpg", "File:Gone.jpg"),
        ])
        self.assertEqual(commons.file_row(*pairs[0])["file_name"], "old_name.jpg")


class DownloadTest(unittest.TestCase):
    def test_writes_rows_in_order_without_duplicates(self):
        names = [f"F{n:03}.jpg" for n in range(120)]

        def fake_fetch(batch):
            return [(name, page(name, LicenseShortName="CC0")) for name in reversed(batch)] + [("Gone.jpg", {"title": "File:Gone.jpg", "missing": True})]

        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(commons.download_files(names, Path(tmp), fetch=fake_fetch), 120)
            with gzip.open(Path(tmp) / "file.ndjson.gz", "rt") as f:
                self.assertEqual([json.loads(line)["file_name"] for line in f], names)

    def test_keeps_previous_output_when_empty(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "file.ndjson.gz").write_bytes(b"previous")
            with self.assertRaises(RuntimeError):
                commons.download_files(["Nope.jpg"], Path(tmp), fetch=lambda batch: [])
            self.assertEqual((Path(tmp) / "file.ndjson.gz").read_bytes(), b"previous")


if __name__ == "__main__":
    unittest.main()
