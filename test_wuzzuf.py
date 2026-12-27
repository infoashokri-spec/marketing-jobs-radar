import unittest
from snapshot import UTC, dt, supplement_wuzzuf, wu_map_rows

class WuzzufMaps(unittest.TestCase):
    name = "WUZZUF Saudi"
    link = "https://wuzzuf.net/saudi/jobs/p/umsi55u2oigu-media-buyer-goldenmena-alryad-almmlk-alaarby-alsaaody"
    def data(self, *links):
        return ("<urlset>"+"".join("<url><loc>"+link+"</loc><lastmod>2001-01-01</lastmod></url>" for link in links)+"</urlset>").encode()
    def test_paths(self):
        data=self.data(self.link,self.link,self.link.replace("/saudi",""),self.link.replace(".net/",".net.invalid/"),self.link+"?q=5",self.link.replace("media-buyer","assistant"))
        self.assertEqual(1,len(wu_map_rows(self.name,data)))
        with self.assertRaises(ValueError):
            wu_map_rows(self.name,b"<!DOCTYPE html><html/>")
    def test_first_seen(self):
        now=dt.datetime.now(UTC).replace(microsecond=0)
        def run(t,prev):
            feed=dict(sources={},jobs=[])
            supplement_wuzzuf(feed,prev,{},t,lambda name:self.data(self.link,self.link.replace("/saudi/","/")))
            return feed
        first=run(now,{})
        self.assertEqual(len(first["jobs"]),2)
        self.assertTrue(first["jobs"][0]["observedOnly"])
        self.assertEqual(run(now+dt.timedelta(days=1),first)["jobs"], first["jobs"])
        self.assertFalse(run(now+dt.timedelta(days=15),first)["jobs"])
