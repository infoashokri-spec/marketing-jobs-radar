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


class BaytExtraction(unittest.TestCase):
    def test_saudi_cards(self):
        import importlib.util
        if not importlib.util.find_spec("parsel"):
            self.skipTest("browser extra")
        from render_jobs import bayt_cards, SA_DIGITAL, listings
        page = """<ul><li><div><h2><a href="/ar/saudi-arabia/jobs/seo-1234567/?ref=x">SEO Manager</a></h2>
        <div class="job-company-location-wrapper"><a href="/ar/company/acme-1/">Company One</a></div></div>
        <div class="jb-label-location job-company-location-wrapper"><a>الرياض</a>، السعودية</div><span class="t-mute">في الامس</span></li>
        <li><h2><a href="/ar/saudi-arabia/jobs/test-1234568/">Marketing</a></h2>
        <span class="t-mute">قبل ٣ أيام</span></li>
        <li><h2><a href="/ar/saudi-arabia/jobs/marketing-jobs/">Marketing Jobs</a></h2></li></ul>"""
        now=dt.datetime.now(UTC)
        cards=bayt_cards(page,SA_DIGITAL)
        self.assertEqual(len(cards),2)
        one,two=listings('Bayt Saudi',cards,now).values()
        self.assertEqual(one['company'],'Company One')
        self.assertIn('الرياض',one['location'])
        self.assertEqual(two['company'],'')
        self.assertEqual(two['published'],(now-dt.timedelta(days=3)).isoformat())
        self.assertEqual(one['published'],(now-dt.timedelta(days=1)).isoformat())

    def test_saudi_dedupe(self):
        from snapshot import merge_rendered
        now=dt.datetime.now(UTC)
        job=dict(url='https://www.bayt.com/ar/saudi-arabia/jobs/marketing-1234567/',title='Marketing',published=now.isoformat(),company='Example')
        other=dict(job, url=job['url'].replace('/ar/','/en/'),detailVerified=True)
        parts={'Bayt':dict(ok=True,jobs=[other]),'Bayt Saudi':dict(ok=True,jobs=[job])}
        data=merge_rendered(dict(sources={},jobs=[]),{},parts,now)
        self.assertEqual(len(data['jobs']),1)
        self.assertEqual(data['jobs'][0]['source'],'Bayt Saudi')
        self.assertTrue(data['jobs'][0]['detailVerified'])

    def test_secondary_saudi(self):
        from render_jobs import supplement_saudi
        url='https://www.bayt.com/en/saudi-arabia/jobs/marketing-1234567/'
        row=dict(url=url,title='Marketing')
        sa=dict(ok=False,jobs=[])
        data={'Bayt Saudi':sa,'Bayt':dict(jobs=[row,dict(url=url.replace('saudi-arabia','egypt'))]),
              'Bayt Managers':dict(jobs=[dict(url=url.replace('/en/','/ar/'))])}
        supplement_saudi(data)
        self.assertEqual(sa['supplement'],1)
        self.assertTrue(sa['ok'])
        self.assertEqual(sa['jobs'],[dict(row,source='Bayt Saudi')])

    def test_time_and_metadata(self):
        from render_jobs import when,job_schemas
        now=dt.datetime.now(UTC)
        self.assertEqual(when(dict(age="قبل يومين"),now)[0],(now-dt.timedelta(days=2)).isoformat())
        self.assertFalse(when(dict(age="قبل 30+ يومًا"),now)[0])
        self.assertEqual(len(list(job_schemas({'@graph':[{'mainEntity':{'@type':['JobPosting']}}]}))),1)

    def test_suppress_placeholder(self):
        from render_jobs import listings
        now=dt.datetime.now(UTC)
        label="اسم الشركة محجوب من قبل صاحب العمل"
        card=dict(url='https://www.bayt.com/ar/saudi-arabia/jobs/marketing-1234567/',title='Marketing',published=now.isoformat(),company=label,location=label)
        row=next(iter(listings('Bayt Saudi',[card],now).values()))
        self.assertEqual((row['location'],row['company']),('',''))
