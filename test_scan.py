import datetime as dt
import unittest
from io import BytesIO
from unittest.mock import patch
from urllib.error import HTTPError
from scan import fetch
from scan import SOURCES, UTC, read_rows, select


class TestScan(unittest.TestCase):
    @patch("scan.time.sleep")
    def test_empty_feed_is_retried_once(self, wait):
        xml = b"<rss><channel><item><title>SEO</title></item></channel></rss>"
        with patch("scan.urlopen", side_effect=[BytesIO(b""), BytesIO(xml)]) as call:
            self.assertEqual(fetch(SOURCES[0])[0][0], "SEO")
            self.assertEqual(call.call_count, 2)
            wait.assert_called_once_with(10)

    def test_access_denied_is_not_retried(self):
        for code in (403, 429):
            with patch("scan.urlopen", side_effect=HTTPError("", code, "", {}, None)) as call:
                with self.assertRaises(HTTPError):
                    fetch(SOURCES[0])
                self.assertEqual(call.call_count, 1)

    def test_selection(self):
        today = dt.datetime(2026, 1, 20, tzinfo=UTC)
        url = "https://baaeed.com/remote-jobs/marketing"
        rows = [
            ("تسويق رقمي", url, "2026-01-18"),
            ("SEO", url + "?utm_source=test", "2026-01-18"),
            ("SEO", url + "-old", "2025-10-04"),
            ("Marketing", "https://example.org/remote-jobs/abc", "2026-01-18"),
            ("Sales", url + "-sales", "2026-01-18"),
            ("Marketing name@example.org", url + "-mail", "2026-01-18"),
            ("SEO", url + "-future", "2026-02-03"),
        ]
        self.assertEqual(list(select(SOURCES[0], rows, today)), [url])

    def test_feed(self):
        xml = b"<rss><channel><item><title>Designer</title><link>/a</link><pubDate>2026-01-01</pubDate></item></channel></rss>"
        self.assertEqual(read_rows("Baaeed", xml), [("Designer", "/a", "2026-01-01")])

    def test_html(self):
        page = b'<article><h3><a href="/a">SEO</a></h3><time datetime="2026-01-01"></time></article>'
        self.assertEqual(read_rows("Mourjan Jeddah", page), [["SEO", "/a", "2026-01-01"]])

    def test_hidden_listings(self):
        self.assertEqual(read_rows("Scale Army", b'{"jobs":[{"isListed":false}]}'), [])
