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


if __name__ == "__main__":
    path = Path("previous.json")
    prior = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    feed = build(prior, dt.datetime.now(UTC).replace(microsecond=0))
    browser = Path("rendered.json")
    rendered = json.loads(browser.read_text(encoding='utf-8')) if browser.exists() else {}
    feed = merge_rendered(feed,prior,rendered,dt.datetime.now(UTC).replace(microsecond=0))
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
