import datetime as dt
import unittest
from render_jobs import listings, UTC
from snapshot import merge_rendered


class Listings(unittest.TestCase):
    def test_metadata_and_domain(self):
        now = dt.datetime.now(UTC)
        card = dict(url="https://sabbar.com/ar/jobs/abc/id-33445", title="SEO Manager",
                    age="منذ ساعتين", company="hr@example.org")
        matches = listings("Sabbar", [card, dict(card,url="https://example.org/ar/jobs/a/id-4")], now)
        self.assertEqual(len(matches), 1)
        row = matches[card["url"]]
        self.assertEqual(row["company"], "")
        self.assertTrue(row["approximate"])
        self.assertEqual(row["published"], (now-dt.timedelta(hours=2)).isoformat())

    def test_preserve_on_failure(self):
        now = dt.datetime.now(UTC)
        card = dict(url="https://www.bayt.com/ar/egypt/jobs/marketing-123456/", title="SEO Manager",
                    published=now.isoformat(),source="Bayt")
        feed = merge_rendered(dict(jobs=[],sources={}),dict(jobs=[card]),{"Bayt":{"ok":False}},now)
        self.assertEqual(len(feed['jobs']),1)
        self.assertFalse(feed['sources']['Bayt']['ok'])

