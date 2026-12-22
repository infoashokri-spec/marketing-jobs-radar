"""Public, unauthenticated job boards only. Never sign in or solve challenges."""
import asyncio
import datetime as dt
import json
import re
from pathlib import Path
from urllib.parse import quote, urlsplit, unquote
from scan import select, UTC, CONTACT, date_of

BOARDS = {
    "Bayt": ("https://www.bayt.com/ar/international/jobs/digital-marketing-jobs/", "www.bayt.com", ("/ar/", "/en/")),
    "Bayt Managers": ("https://www.bayt.com/ar/international/jobs/marketing-manager-jobs/", "www.bayt.com", ("/ar/", "/en/")),
    "Bayt Saudi": ("https://www.bayt.com/ar/saudi-arabia/jobs/marketing-jobs/", "www.bayt.com", ("/ar/saudi-arabia/", "/en/saudi-arabia/")),
    "Sabbar": ("https://sabbar.com/ar/jobs/k-" + quote("عن-بعد"), "sabbar.com", "/ar/jobs/"),
    "Forasna": ("https://forasna.com/a/" + quote("وظائف-تسويق-الكتروني-في-مصر"), "forasna.com", "/job/"),
    "Tars": ("https://jbscv.com/sitemap.xml", "jbscv.com", "/jobs/"),
}
SELECTORS = {
    "Bayt": 'a[href*="/jobs/"]',
    "Sabbar": 'a[href*="/id-"][title]',
    "Forasna": 'h2.job-title a[href]',
    "Tars": 'a[href*="/jobs/"]',
}
CARDS = """anchors => anchors.slice(0,120).map(a=>{
 const box=a.querySelector('h2')?a:a.closest('article,li,[data-job-id],.job-card,.job,div[class*="job-container"]')||a.parentElement.parentElement;
 const text=(q)=>box.querySelector(q)?.textContent?.trim()||'';
 return {title:a.querySelector('h2')?.textContent||a.title||a.innerText,url:a.href,
 published:box.querySelector('time[datetime]')?.dateTime||box.querySelector('[itemprop="datePosted"]')?.content||'',
 age:(box.innerText||'').slice(0,750),company:text('[itemprop="hiringOrganization"],.job-company,.company-name')||(a.querySelector('h2')?text('p'):''),
 location:text('[itemprop="addressLocality"],.job-location,.location')};
})"""


def public_label(raw):
    if not isinstance(raw, str):
        return ""
    clean = " ".join(raw.split())
    return clean if len(clean) <= 95 and not CONTACT.search(clean) and not re.search(r'[<>\\]', clean) else ""


def when(card, now):
    stamp = date_of(card.get('published', ''))
    if stamp:
        return stamp.isoformat(), bool(card.get("approximate"))
    age = card.get('age', '')
    match = re.search(r'(?:قبل|منذ)\s*(\d+)?\s*(دقيقتين|دقائق|دقيقة|ساعتين|ساعات|ساعة|يومين|يومان|أيام|يوم|أسبوعين|أسبوع)', age)
    if not match:
        match = re.search(r'(\d+)\s*(minutes?|hours?|days?|weeks?) ago', age, re.I)
    if not match:
        return "", False
    unit = match[2].lower()
    count = int(match[1] or (2 if unit.endswith(('ين', 'ان')) else 1))
    minutes = {'د':1, 'm':1, 'س':60, 'h':60, 'ي':1440, 'أ':10080, 'w':10080, 'd':1440}
    size = 1440 if unit == 'أيام' else minutes[unit[0]]
    return (now - dt.timedelta(minutes=size*min(10000,count))).isoformat(), True


def employer_home(org):
    """Only public company origins, without tracking parameters or user data."""
    if not isinstance(org, dict) or not public_label(org.get('name')):
        return ''
    for group in (org.get('url'), org.get('sameAs')):
        for value in group[:6] if isinstance(group, list) else [group]:
            if not isinstance(value, str) or len(value) > 1000:
                continue
            try:
                url = urlsplit(value)
                host = (url.hostname or '').removeprefix('www.')
                if url.scheme not in ('https', 'http') or url.username is not None or url.port is not None:
                    continue
            except ValueError:
                continue
            if len(host) > 240 or not re.fullmatch(r'(?:[a-z0-9][a-z0-9-]{0,62}\.)+[a-z]{2,24}',host):
                continue
            if re.search(r'\d{8}|(?:^|\.)(?:localhost|local|internal|example|invalid|test|facebook.com|linkedin.com|twitter.com|x.com|instagram.com|t.me|wa.me|youtu.be|youtube.com|bayt.com|forasna.com|jbscv.com|sabbar.com|google.com|goo.gl|bit.ly|whatsapp.com|tiktok.com|github.io|linktr.ee)$',host):
                continue
            return 'https://' + host + '/'
    return ''


def listings(name, cards, now):
    rows = {}
    for card in cards:
        url = card.get('url', '')
        if not isinstance(card.get('title'),str) or not isinstance(url, str) or len(url)>1800 or '@' in unquote(url) or re.search(r'(?<!\d)\d{10,}(?!\d)',unquote(url).split('?')[0]):
            continue
        try:
            path = urlsplit(url).path
        except ValueError:
            continue
        if name.startswith('Bayt') and not re.fullmatch(r'/(?:ar|en)/[a-z-]+/jobs/[^/]+-\d{6,}/?', path):
            continue
        if name == 'Sabbar' and '/id-' not in path:
            continue
        if name == 'Tars' and not re.fullmatch(r'/jobs/(?:opportunity-[a-z0-9-]+|\d+)/?',path):
            continue
        stamp, approx = when(card, now)
        valid = select((name,*BOARDS[name]),[(card.get('title'),url,stamp)],now)
        for link, item in valid.items():
            rows[link] = dict(item, company=public_label(card.get('company')), location=public_label(card.get('location')), approximate=approx, detailVerified=card.get('detailVerified') is True, closed=card.get('closed') is True)
            if rows[link]['detailVerified']:
                site = employer_home(dict(name=rows[link]['company'], url=card.get('publicEmployer')))
                if site:
                    rows[link]['publicEmployer'] = site
    return rows


async def collect(names):
    from crawlee.crawlers import PlaywrightCrawler
    from crawlee import ConcurrencySettings
    crawler = PlaywrightCrawler(browser_type="firefox",headless=True, fingerprint_generator=None, use_session_pool=False,
        max_request_retries=1, retry_on_blocked=False, respect_robots_txt_file=True,
        concurrency_settings=ConcurrencySettings(max_concurrency=2),
        navigation_timeout=dt.timedelta(seconds=25), request_handler_timeout=dt.timedelta(seconds=15))
    targets = {BOARDS[n][0]: n for n in names}
    result = {n: dict(ok=False, jobs=[]) for n in names}

    details = {}
    async def posting(ctx, original):
        if ctx.response.status != 200 or urlsplit(ctx.page.url).hostname != urlsplit(original['url']).hostname:
            return
        for raw in await ctx.page.locator('script[type="application/ld+json"]').all_text_contents():
            try:
                data = json.loads(raw)
            except ValueError:
                continue
            items = data if isinstance(data,list) else data.get('@graph',[data]) if isinstance(data,dict) else []
            for job in items:
                if not isinstance(job,dict) or job.get('@type')!='JobPosting' or not date_of(job.get('datePosted')):
                    continue
                if urlsplit(ctx.page.url).path.rstrip('/')!=urlsplit(original['url']).path.rstrip('/'):
                    continue
                org = job.get('hiringOrganization')
                where = job.get('jobLocation')
                if isinstance(where,list) and where:
                    where=where[0]
                address = where.get('address') if isinstance(where,dict) else {}
                if isinstance(address,dict):
                    loc = ', '.join(filter(None,[public_label(address.get(k)) for k in ('addressLocality','addressCountry')]))
                    if loc: original['location']=loc
                if isinstance(org,dict) and public_label(org.get('name')):
                    original['company']=public_label(org['name'])
                    if site := employer_home(org):
                        original['publicEmployer']=site
                until = date_of(job.get('validThrough'))
                original['closed'] = bool(until and until<dt.datetime.now(UTC))
                original['detailVerified'] = True
                original['published'] = date_of(job['datePosted']).isoformat()
                original['approximate'] = False
                return

    async def tars(ctx):
        url = ctx.request.url
        if url == BOARDS["Tars"][0]:
            from xml.etree import ElementTree
            data = await ctx.response.body()
            if len(data)>4_000_000 or b'<!DOCTYPE' in data.upper():
                return
            candidates = []
            for item in ElementTree.fromstring(data).findall('{*}url'):
                link = item.findtext('{*}loc') or ''
                date = item.findtext('{*}lastmod') or ''
                if re.fullmatch(r'https://jbscv[.]com/jobs/(?:opportunity-[a-z0-9-]+|[0-9]+)/?',link):
                    candidates.append((date,link))
            await crawler.add_requests([link for date,link in sorted(candidates, reverse=True)[:8]])
            return
        if ctx.page.url.rstrip('/') != url.rstrip('/'):
            return
        for raw in await ctx.page.locator('script[type="application/ld+json"]').all_text_contents():
            try:
                j = json.loads(raw)
            except ValueError:
                continue
            if not isinstance(j,dict) or j.get('@type')!='JobPosting' or not date_of(j.get('datePosted')):
                continue
            info = result["Tars"]
            info['ok']=True
            info['dated']=info.get('dated',0)+1
            until = date_of(j.get('validThrough'))
            now = dt.datetime.now(UTC)
            if j.get('jobLocationType')!='TELECOMMUTE' or (until and until < now):
                return
            org=j.get('hiringOrganization')
            place=j.get('applicantLocationRequirements') or j.get('applicantLocationRequirement')
            card=dict(title=j.get('title'),url=url,published=j['datePosted'],
                      company=org.get('name') if isinstance(org,dict) else '',
                      publicEmployer=employer_home(org),detailVerified=True,
                      location=place.get('name') if isinstance(place,dict) else '')
            info['jobs'].extend(listings("Tars",[card],now).values())
            return

    @crawler.router.default_handler
    async def page_handler(ctx):
        if ctx.request.url in details:
            await posting(ctx,details[ctx.request.url])
            return
        if urlsplit(ctx.request.url).hostname == "jbscv.com":
            if urlsplit(ctx.page.url).hostname == "jbscv.com" and ctx.response.status == 200:
                await tars(ctx)
            return
        name = next(n for u,n in targets.items() if unquote(u)==unquote(ctx.request.url))
        if urlsplit(ctx.page.url).hostname != BOARDS[name][1] or ctx.response.status >= 400:
            return
        loc = ctx.page.locator(SELECTORS.get(name, SELECTORS['Bayt']))
        await loc.first.wait_for(state='attached',timeout=7000)
        cards = await loc.evaluate_all(CARDS)
        now = dt.datetime.now(UTC)
        valid = listings(name,cards,now)
        dated = sum(bool(when(card,now)[0]) for card in cards)
        result[name] = dict(ok=bool(dated), jobs=list(valid.values()), dated=dated)
        if name.startswith("Bayt") or name in ("Forasna", "Sabbar"):
            # Small, public data sample only. No login or employer contact data.
            pool = [u for u in valid if u not in details]
            # Rotate the remaining pages, so a broken early result cannot starve later ones.
            offset = (int(now.timestamp() // 3600) * 7) % max(1,len(pool)-3)
            tail = pool[3:]
            picked = pool[:3] + (tail[offset:] + tail[:offset])[:7]
            details.update({u:valid[u] for u in picked})
            if picked:
                await crawler.add_requests(picked)

    stats = await crawler.run(list(targets))
    if not any(v.get('ok') for v in result.values()):
        print("::warning::All browser requests failed. Retaining existing jobs.")
    return result


if __name__ == '__main__':
    result = asyncio.run(collect(BOARDS))
    for name, data in result.items():
        print(name, 'verified job pages:', sum(1 for j in data['jobs'] if j.get('detailVerified')))
        print(name, 'dated cards:', data.get('dated',0), 'matches:', len(data['jobs']))
    Path('rendered.json').write_text(json.dumps(result,ensure_ascii=False),encoding='utf8')

