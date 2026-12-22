import datetime as dt
import unittest
from io import BytesIO
from unittest.mock import patch
from urllib.error import HTTPError
from scan import fetch
from scan import SOURCES, UTC, read_rows, select


class TestScan(unittest.TestCase):
    def test_retry_and_recovery(self):
        import snapshot
        now = dt.datetime.now(UTC).replace(microsecond=0)
        prev = dict(sources={"Himalayas":dict(ok=False,checkedAt=now.isoformat())})
        calls = []
        def fetcher(src):
            calls.append(src[0])
            return {}, '0 / 1'
        snapshot.build(prev, now+dt.timedelta(minutes=14), fetcher)
        self.assertNotIn("Himalayas", calls)
        result = snapshot.build(prev, now+dt.timedelta(minutes=15), fetcher)
        self.assertIn("Himalayas", calls)
        self.assertEqual(result['sources']['Himalayas']['failures'],0)

    def test_employer_home(self):
        from render_jobs import employer_home, listings
        org = dict(name="Example Group",sameAs=["https://www.linkedin.com/company/example","https://www.example.org/about?ref=private"])
        self.assertEqual(employer_home(org),"https://example.org/")
        for url in ["https://staff@example.org/", "https://localhost/", "https://10.0.0.1/", "https://example.org:42/","https://www.bayt.com/"]:
            self.assertFalse(employer_home(dict(name=org["name"],url=url)))
        now = dt.datetime.now(UTC)
        card = dict(url="https://www.bayt.com/ar/egypt/jobs/marketing-123456/",title="SEO Manager",
                    company=org["name"], published=now.isoformat(),publicEmployer=employer_home(org))
        self.assertNotIn('publicEmployer',listings("Bayt",[card],now)[card['url']])
        card['detailVerified']=True
        self.assertEqual(listings("Bayt",[card],now)[card['url']]['publicEmployer'],"https://example.org/")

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
