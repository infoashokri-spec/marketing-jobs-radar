import datetime as dt
import unittest
from scan import SOURCES, UTC, read_rows, select


class TestScan(unittest.TestCase):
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
