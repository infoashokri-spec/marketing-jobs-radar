"""Refresh only due sources and publish a small, public-only snapshot."""
import concurrent.futures
import datetime as dt
import json
import os
from pathlib import Path

from html.parser import HTMLParser
from urllib.parse import quote
from urllib.request import Request, urlopen
from scan import SOURCES as BASE, UTC, date_of, scan as original_scan, select

SOURCES = [*BASE, ("Forasna", "https://forasna.com/a/" + quote("وظائف-تسويق-الكتروني-في-مصر"),
                  "forasna.com", "/job/")]


from render_jobs import BOARDS, listings, bayt_id


def merge_rendered(feed, previous, rendered, now):
    # A failed renderer never discards a successful feed, or refreshes an old posting.
    jobs = {j["url"]: j for j in feed["jobs"]}
    for name in BOARDS:
        part = rendered.get(name, {})
        old = previous.get("sources", {}).get(name, {})
        state = feed["sources"].get(name)
        retained = [j for j in previous.get("jobs", []) if j.get("source")==name]
        for url, row in listings(name,retained,now).items():
            if row.get("detailVerified") or url not in jobs:
                jobs[url] = row
        if not part and not state and old:
            feed["sources"][name] = old
        if not part:
            continue
        if part.get("ok") or not state or not state.get("ok"):
            feed["sources"][name] = dict(ok=bool(part.get("ok")),checkedAt=now.isoformat(),
                lastSuccess=now.isoformat() if part.get("ok") else old.get("lastSuccess"))
        if name.startswith('Bayt'):
            feed["sources"][name]['checks']=part.get('checks',[])[:4]
        if name=='Bayt Saudi':
            feed["sources"][name]['supplement']=part.get('supplement',0)
        if part.get("ok"):
            for url,row in listings(name,part.get("jobs",[]),now).items():
                prev = jobs.get(url,{})
                if name.startswith('Bayt'):
                    for field in ('company','location'):
                        if not row.get(field) and prev.get(field):
                            row[field]=prev[field]
                if prev.get("detailVerified") and not row.get("detailVerified"):
                    if name.startswith('Bayt'):
                        for field in ('company','location','listedAt'):
                            if row.get(field) and (field=='listedAt' or not prev.get(field)):
                                prev[field]=row[field]
                    continue
                if not row.get("detailVerified") and prev.get("published") and row["published"]>prev["published"]:
                    row["published"]=prev["published"]
                jobs[url] = row
    # Prefer country-specific provenance for the same ID. Keep one canonical link.
    unique={}
    for row in jobs.values():
        key=bayt_id(row['url']) or row['url']
        prior=unique.get(key)
        if prior:
            if prior['source']=='Bayt Saudi' or (row['source']!='Bayt Saudi' and prior.get('detailVerified')):
                row,prior=prior,row
            if prior.get('listedAt') and prior['listedAt']>row.get('listedAt',''):
                row['listedAt']=prior['listedAt']
            if prior.get('detailVerified') and not row.get('detailVerified'):
                for f in ('published','closed','detailVerified','approximate','company','location','publicEmployer'):
                    if prior.get(f) is not None:
                        row[f]=prior[f]
            elif not row.get('detailVerified') and row['published']>prior['published']:
                row['published']=prior['published']
            for field in ('company','location'):
                if not row.get(field) and prior.get(field):
                    row[field]=prior[field]
        unique[key]=row
    feed["jobs"]=sorted(unique.values(),key=lambda j:j["published"],reverse=True)[:1500]
    return feed


class EgyptJobs(HTMLParser):
    def __init__(self):
        super().__init__()
        self.rows = []
        self.heading = False
        self.card = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "h2":
            self.heading = "job-title" in (a.get("class") or "").split()
            self.card = None
        if tag == "a" and self.heading and a.get("title") and a.get("href"):
            self.card = a["title"], a["href"]
        if self.card and tag == "time" and a.get("datetime"):
            self.rows.append((*self.card, a["datetime"]))
            self.card = None

    def handle_endtag(self, tag):
        if tag == "h2":
            self.heading = False


def scan(source):
    if source[0] != "Forasna":
        return original_scan(source)
    try:
        req = Request(source[1], headers={"User-Agent": "PublicMarketingJobsRadar/1.0"})
        with urlopen(req, timeout=12) as resp:
            parser = EgyptJobs()
            parser.feed(resp.read(2000000).decode("utf8", "replace"))
        if not parser.rows:
            return {}, "page needs manual review"
        matches = select(source, parser.rows, dt.datetime.now(UTC))
        return matches, f"{len(matches)} / {len(parser.rows)}"
    except Exception as err:
        return {}, f"unavailable ({type(err).__name__} {getattr(err, 'code', '')})"


MINUTES = {"Forasna": 180, "Baaeed": 15, "Mostaql": 15, "Mourjan Jeddah": 30,
           "WWR Marketing": 60, "WWR Design": 60, "Scale Army": 120,
           "Remotive": 360, "Himalayas": 1440}


def build(previous, now, reader=scan):
    previous_sources = previous.get("sources", {})
    def due(source):
        last = date_of(previous_sources.get(source[0], {}).get("checkedAt", ""))
        state = previous_sources.get(source[0], {})
        interval = MINUTES[source[0]]
        if state.get("ok") is False:
            failures = min(3, max(1, int(state.get("failures", 1))))
            interval = min(interval, 15 * 2**(failures - 1))
        return not last or now >= last + dt.timedelta(minutes=interval)
    pending = [s for s in SOURCES if due(s)]
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        updates = dict(zip([s[0] for s in pending], pool.map(reader, pending)))
    jobs, states = {}, {}
    for source in SOURCES:
        name = source[0]
        old = previous_sources.get(name, {})
        items = select(source, [(j["title"], j["url"], j["published"])
                                for j in previous.get("jobs", []) if j["source"] == name], now)
        if name in updates:
            new, status = updates[name]
            ok = status[0].isdigit()
            states[name] = dict(ok=ok, checkedAt=now.isoformat(),
                                failures=0 if ok else min(99, old.get("failures", 0)+1),
                                lastSuccess=now.isoformat() if ok else old.get("lastSuccess"))
            if ok:
                items.update(new)
            else:
                print(f"::warning::{name} - {status}")
        else:
            states[name] = old
        jobs.update(items)
    return dict(version=1, generatedAt=now.isoformat(), sources=states,
                jobs=sorted(jobs.values(), key=lambda j: j["published"], reverse=True)[:1500])


# WUZZUF publishes country-specific job maps. lastmod describes the whole
# map, NOT the posting date. Keep the first observation of each stable ID.
import re
from xml.etree import ElementTree as ET
from scan import MATCH, CONTACT

WU_MAPS = {
    "WUZZUF Saudi": ("sitemap-saudi-job-1.xml", "Saudi Arabia"),
    "WUZZUF Egypt": ("sitemap-job-1.xml", "Egypt"),
}

def wu_map_bytes(filename):
    req = Request("https://wuzzuf.net/" + filename, headers={"User-Agent":"PublicMarketingJobsRadar/1.0"})
    with urlopen(req, timeout=16) as res:
        if res.geturl() != req.full_url:
            raise ValueError("unexpected redirect")
        return res.read(6000001)

def wu_map_rows(name, data):
    if len(data)>6000000 or b"<!DOCTYPE" in data.upper() or b"\x00" in data:
        raise ValueError("invalid map")
    root=ET.fromstring(data)
    if root.tag.split("}")[-1]!="urlset":
        raise ValueError("not a job sitemap")
    base="https://wuzzuf.net"+BOARDS[name][2]
    rows={}
    count=0
    for elt in root.findall("{*}url"):
        url=(elt.findtext("{*}loc") or "").strip()
        if not url.startswith(base):
            continue
        hit=re.fullmatch(r"([a-z0-9]{8,24})-([a-z0-9_-]{3,205})/?",url[len(base):],re.I)
        if not hit:
            continue
        count+=1
        key,slug=hit.groups()
        text=" ".join(slug.replace("-"," ").replace("_"," ").split())
        match=MATCH.search(text)
        if not match or match.start()>42 or CONTACT.search(text):
            continue
        if re.search(r"\b(accountant|cashier|receptionist|driver|financial controller|civil engineer|secretary|warehouse|php developer|call center|purchasing|office boy|hr specialist)\b",text[:match.start()],re.I):
            continue
        text=re.sub(r" (alryad almmlk alaarby alsaaody|mk almkrm almmlk alaarby alsaaody|saudi arabia|egypt)$","",text)
        title=" ".join(w.upper() if w in ("seo","ads","ppc","b2b","b2c","crm","sem","ugc","ai","ui","ux") else w.capitalize() for w in text.split())
        rows[key.lower()]=(url.rstrip('/'),title)
    if not count:
        raise ValueError("no valid job URLs")
    return rows

def supplement_wuzzuf(feed, prior, rendered, now, read=wu_map_bytes):
    stamp=now.replace(microsecond=0).isoformat()
    for name,(filename,location) in WU_MAPS.items():
        last=prior.get("sources",{}).get(name,{})
        prev=last.get("observed",{})
        state=feed["sources"].setdefault(name,{})
        state['observed']=prev
        try:
            rows=wu_map_rows(name,read(filename))
        except Exception as exc:
            print(name,"sitemap unavailable",type(exc).__name__)
            if not rendered.get(name,{}).get('ok'):
                state.update(ok=False,checkedAt=stamp)
            continue
        seen={key:prev.get(key,stamp) for key in rows}
        confirmed={a['url'].split('/')[-1].split('-')[0]:a for a in rendered.get(name,{}).get('jobs',[])}
        old={a['url'].split('/')[-1].split('-')[0]:a for a in prior.get("jobs",[]) if a["source"]==name and not a.get('observedOnly')}
        jobs={a["url"]:a for a in feed["jobs"] if a["source"]!=name}
        for key,(url,title) in rows.items():
            verified=confirmed.get(key,old.get(key))
            if verified and verified.get("url")==url:
                continue
            fresh=select((name,*BOARDS[name]),[(title,url,seen[key])],now)
            for link,row in fresh.items():
                row.update(location=location+" · تاريخ الرصد من خريطة الوظائف",observedOnly=True)
                jobs[link]=row
        for key,row in {**old,**confirmed}.items():
            if key in confirmed or (key in rows and rows[key][0]==row['url']):
                jobs.update(listings(name,[row],now))
        state.update(ok=True,checkedAt=stamp,lastSuccess=stamp,observed=seen,method="sitemap")
        feed["jobs"]=list(jobs.values())
        print(name,"matched active map links",len(rows))
    feed["jobs"]=sorted(feed["jobs"],key=lambda j:j["published"],reverse=True)[:1500]

if __name__ == "__main__":
    path = Path("previous.json")
    prior = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    feed = build(prior, dt.datetime.now(UTC).replace(microsecond=0))
    browser = Path("rendered.json")
    rendered = json.loads(browser.read_text(encoding='utf-8')) if browser.exists() else {}
    feed = merge_rendered(feed,prior,rendered,dt.datetime.now(UTC).replace(microsecond=0))
    supplement_wuzzuf(feed,prior,rendered,dt.datetime.now(UTC))
    Path("jobs.json").write_text(json.dumps(feed, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = ["# فرص التسويق والتصميم", "", "| المصدر | آخر محاولة | الحالة |", "|---|---|---|"]
    for name, state in feed["sources"].items():
        label = "متاح" if state["ok"] else "تعذّر التحديث"
        lines.append(f'| {name} | {state["checkedAt"][:16]} {date_of(state["checkedAt"]).strftime("%z")} | {label} |')
    lines.append(f'\nإجمالي الروابط الفريدة خلال آخر 14 يومًا · {len(feed["jobs"])}')
    for name, part in rendered.items():
        if part.get('checks'):
            lines.append(f"\n{name} | " + " · ".join(f"{c['reason']} ({c['matched']}/{c['dated']})" for c in part['checks']))
    Path(os.environ.get("GITHUB_STEP_SUMMARY", "report.md")).write_text("\n".join(lines)+"\n", encoding="utf-8")
