"""Collect public marketing roles without third-party packages, tokens or paid search."""
import concurrent.futures
import datetime as dt
import email.utils
import html
import json
import os
import re
import time
from urllib.error import HTTPError, URLError
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit
from urllib.request import Request, urlopen
from xml.etree import ElementTree as ET

UTC = dt.timezone.utc
DAYS = 14
# Display name, public feed, allowed listing host, listing path prefix
SOURCES = [
    ("Baaeed", "https://baaeed.com/feeds/jobs", "baaeed.com", "/remote-jobs/"),
    ("Mostaql", "https://mostaql.com/rss", "mostaql.com", ("/go/", "/project/")),
    ("WWR Marketing", "https://weworkremotely.com/categories/remote-sales-and-marketing-jobs.rss", "weworkremotely.com", "/remote-jobs/"),
    ("WWR Design", "https://weworkremotely.com/categories/remote-design-jobs.rss", "weworkremotely.com", "/remote-jobs/"),
    ("Himalayas", "https://himalayas.app/jobs/rss", "himalayas.app", "/companies/"),
    ("Remotive", "https://remotive.com/api/remote-jobs", "remotive.com", "/remote-jobs/"),
    ("Scale Army", "https://api.ashbyhq.com/posting-api/job-board/Scale%20Army%20Careers", "jobs.ashbyhq.com", "/Scale%20Army%20Careers/"),
    ("Mourjan Jeddah", "https://www.mourjan.com/sa/jeddah/sales-and-marketing/vacancies/", "www.mourjan.com", "/sa/jeddah/sales-and-marketing/vacancies/"),
]
MATCH = re.compile(
    r"marketing|media buy|social media|content (?:creator|strateg|writ|manager|editor|specialist)|copywrit|"
    r"\b(?:seo|sem|ppc|cro|ads|adwords|ugc|shopify|paid search|paid social|wordpress)\b|"
    r"(?:graphic|web|motion|brand|visual) design|video edit|e-?commerce|"
    r"تسويق|مسوق|إعلان|اعلان|سوش[اي]ل|محتوى|سيو|محركات البحث|تصميم|مصمم|مونتاج|موشن|متاجر|متجر|ميديا باير", re.I)
PRIORITY = re.compile(r"media buy|performance marketing|paid (?:social|search|media)|\b(?:ads|ppc|seo)\b|إعلان|اعلان|سيو|تسويق رقمي", re.I)
CONTACT = re.compile(r"@|(?:\d[\s.()+-]*){8,}|https?://|www\.", re.I)


def date_of(raw):
    try:
        stamp = dt.datetime.fromisoformat(raw.strip().replace("Z", "+00:00"))
    except (TypeError, ValueError, AttributeError):
        try:
            stamp = email.utils.parsedate_to_datetime(raw or "")
        except (ValueError, TypeError, OverflowError):
            return None
    return (stamp if stamp.tzinfo else stamp.replace(tzinfo=UTC)).astimezone(UTC)


class Articles(HTMLParser):
    def __init__(self):
        super().__init__()
        self.jobs, self.job, self.heading, self.read = [], None, False, False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "article":
            self.job = ["", "", ""]
            self.heading = self.read = False
        if self.job is None:
            return
        if tag == "h3":
            self.heading = True
        if self.heading and tag == "a":
            self.job[1] = a.get("href") or ""
            self.read = True
        if tag == "time":
            self.job[2] = a.get("datetime", "")

    def handle_data(self, data):
        if self.job is not None and self.read:
            self.job[0] += data

    def handle_endtag(self, tag):
        if tag == "a":
            self.read = False
        if tag == "h3":
            self.heading = False
        if tag == "article" and self.job is not None:
            self.jobs.append(self.job)
            self.job = None


def read_rows(name, data):
    if name == "Mourjan Jeddah":
        parser = Articles()
        parser.feed(data.decode("utf-8", "replace"))
        return parser.jobs
    if name in ("Remotive", "Scale Army"):
        return [(j.get("title"), j.get("url") or j.get("jobUrl"),
                 j.get("publication_date") or j.get("publishedAt"))
                for j in json.loads(data)["jobs"] if j.get("isListed", True)]
    if b"<!DOCTYPE" in data.upper():
        raise ValueError("Unexpected markup")
    root = ET.fromstring(data)
    return [(i.findtext("title"), i.findtext("link"), i.findtext("pubDate"))
            for i in root.findall("./channel/item")]


def clean_link(raw, host, prefix):
    if not raw:
        return
    if raw.startswith("/"):
        raw = "https://" + host + raw
    try:
        parts = urlsplit(raw)
    except ValueError:
        return
    path = parts.path.replace(" ", "%20")
    if parts.scheme != "https" or parts.netloc.lower() != host or not path.startswith(prefix):
        return
    if not path.rstrip("/").split("/")[-1] or path.endswith(prefix) or re.search(r"[\x00-\x20<>\\@?#]|\.\.|%40|%0[ad]", path, re.I):
        return
    if host == "www.mourjan.com" and not re.fullmatch(r"\d+/?", path[len(prefix):]):
        return
    return urlunsplit(("https", host, path, "", ""))


def select(source, rows, now):
    name, _, host, prefix = source
    found = {}
    for title, raw, date in rows:
        title = " ".join(html.unescape(title or "").split())
        if not MATCH.search(title) or CONTACT.search(title) or len(title) > 210:
            continue
        link, stamp = clean_link(raw, host, prefix), date_of(date)
        if not link or not stamp or not now - dt.timedelta(days=DAYS) <= stamp <= now:
            continue
        found[link] = dict(title=title, url=link, source=name, published=stamp.isoformat())
    return found


def fetch(source):
    req = Request(source[1], headers={"User-Agent": "PublicMarketingJobsRadar/1.0"})
    for attempt in range(2):
        try:
            with urlopen(req, timeout=18) as response:
                data = response.read(8_000_001)
            if len(data) > 8_000_000:
                raise ValueError("size limit")
            if not data.strip():
                raise EOFError("empty response")
            return read_rows(source[0], data)
        except HTTPError as exc:
            if attempt or exc.code not in (502, 503, 504) or exc.headers.get("Retry-After"):
                raise
        except (ET.ParseError, EOFError, TimeoutError, URLError, json.JSONDecodeError):
            if attempt:
                raise
        time.sleep(10)


def scan(source):
    try:
        rows = fetch(source)
        if not rows:
            return {}, "empty feed or changed format"
        found = select(source, rows, dt.datetime.now(UTC))
        return found, f"{len(found)} / {len(rows)}"
    except Exception as error:
        # Do not echo remote bodies or uncontrolled text into workflow logs.
        return {}, f"unavailable ({type(error).__name__} {getattr(error, 'code', '')})"


def main():
    lines = ["# فرص التسويق والتصميم", "", "آخر 14 يومًا · راجع قيود البلد وشروط العمل في الإعلان الأصلي.",
             "", "| المصدر | مطابق / مفحوص |", "|---|---|"]
    jobs = {}
    missing = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        for source, (items, status) in zip(SOURCES, pool.map(scan, SOURCES)):
            lines.append(f"| {source[0]} | {status} |")
            print(source[0], status)
            if not status[0].isdigit():
                missing.append(source[0])
                print(f"::warning::Could not read {source[0]} - review the original source")
            jobs.update(items)
    if missing:
        lines.insert(2, "**فحص جزئي** · تعذّرت قراءة " + "، ".join(missing) + ". راجع المصادر يدويًا.\n")
    ranked = sorted(jobs.values(), key=lambda j: (bool(PRIORITY.search(j["title"])), j["published"]), reverse=True)
    lines.extend(["", f"## فرص فريدة حسب الرابط ({len(ranked)})", ""])
    for j in ranked:
        label = re.sub(r"[^\w\s\u0600-\u06FF+&–-]", " ", j["title"]).replace("_", " ")
        lines.append(f"- {j['published'][:10]} · {j['source']} · [{label}](<{j['url']}>)")
    Path("jobs.json").write_text(json.dumps(ranked, ensure_ascii=False, indent=2), encoding="utf-8")
    Path(os.environ.get("GITHUB_STEP_SUMMARY", "report.md")).write_text("\n".join(lines)+"\n", encoding="utf-8")
    print("Unique links:", len(ranked))
    if len(missing) == len(SOURCES):
        raise SystemExit("No readable source")


if __name__ == "__main__":
    main()
