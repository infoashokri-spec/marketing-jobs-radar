import datetime as dt
import unittest
from render_jobs import listings, UTC
from snapshot import merge_rendered


class Listings(unittest.TestCase):
    def test_wuzzuf(self):
        now=dt.datetime.now(UTC)
        url="https://wuzzuf.net/saudi/jobs/p/ktkkypjny1ss-digital-marketing-specialist-mk-almkrm-almmlk-alaarby-alsaaody"
        eg=url.replace("/saudi/", "/")
        card=dict(url=url+"?o=2",title="Digital Marketing specialist",company="Confidential",age="10 hours ago",location="Makkah, Saudi Arabia · Remote")
        rows=listings("WUZZUF Saudi",[card,dict(card,url=url),dict(card,url=eg),dict(card,url=url+"-old",age="22 days ago"),dict(card,url=url+"-u",age=""),dict(card,url=url.replace("wuzzuf.net","example.org"))],now)
        self.assertEqual(list(rows),[url])
        self.assertEqual(rows[url]["company"],"")
        self.assertEqual(rows[url]["published"],(now-dt.timedelta(hours=10)).isoformat())
        self.assertEqual(list(listings("WUZZUF Egypt",[card,dict(card,url=eg)],now)),[eg])
        feed=merge_rendered(dict(jobs=[],sources={}),{},{"WUZZUF Saudi":dict(ok=True,jobs=list(rows.values()))},now)
        self.assertEqual(feed["jobs"][0]["location"],card["location"])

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

