"""Public, unauthenticated job boards only. Never sign in or solve challenges."""
import asyncio
import datetime as dt
import json
import re
from pathlib import Path
from urllib.parse import quote, urlsplit, unquote, urljoin
from scan import select, UTC, CONTACT, date_of

BOARDS = {
    "WUZZUF Egypt": ("https://wuzzuf.net/a/Marketing-Jobs-in-Egypt", "wuzzuf.net", "/jobs/p/"),
    "WUZZUF Saudi": ("https://wuzzuf.net/saudi/a/jobs-in-saudi-arabia", "wuzzuf.net", "/saudi/jobs/p/"),
    "Bayt": ("https://www.bayt.com/ar/international/jobs/digital-marketing-jobs/", "www.bayt.com", ("/ar/", "/en/")),
    "Bayt Managers": ("https://www.bayt.com/ar/international/jobs/marketing-manager-jobs/", "www.bayt.com", ("/ar/", "/en/")),
    "Bayt Saudi": ("https://www.bayt.com/ar/saudi-arabia/jobs/marketing-jobs/", "www.bayt.com", ("/ar/saudi-arabia/", "/en/saudi-arabia/")),
    "Sabbar": ("https://sabbar.com/ar/jobs/k-" + quote("عن-بعد"), "sabbar.com", "/ar/jobs/"),
    "Forasna": ("https://forasna.com/a/" + quote("وظائف-تسويق-الكتروني-في-مصر"), "forasna.com", "/job/"),
    "Tars": ("https://jbscv.com/sitemap.xml", "jbscv.com", "/jobs/"),
}
SA_DIGITAL = "https://www.bayt.com/ar/saudi-arabia/jobs/digital-marketing-jobs/"
SA_CITIES = (
    "https://www.bayt.com/ar/saudi-arabia/jobs/marketing-jobs-in-riyadh/",
    "https://www.bayt.com/ar/saudi-arabia/jobs/marketing-jobs-in-jeddah/",
)
BAYT_PATH = re.compile(r"^/(?:ar|en)/([a-z-]+)/jobs/[^/?#]+-([0-9]{6,10})/?$")


def bayt_id(url):
    try:
        link = urlsplit(url)
        match = BAYT_PATH.fullmatch(link.path)
        if link.scheme == 'https' and link.netloc == 'www.bayt.com' and match:
            return match.group(2)
    except ValueError:
        pass
    return ''


def bayt_cards(html, base):
    from parsel import Selector
    root = Selector(text=html, type='html')
    cards = {}
    for a in root.css('h2 a[href*="/jobs/"],a[href*="/jobs/"]:has(h2),[data-job-id] h3 a[href]'):
        link = urljoin(base, a.attrib['href']).split('?')[0].split('#')[0]
        ident = bayt_id(link)
        if not ident or ident in cards:
            continue
        box = a.xpath('ancestor::*[self::li or self::article or @data-job-id][1]')
        if not box:
            continue
        def txt(node):
            return ' '.join(node.xpath('string(.)').get(default='').split())
        title = txt(a.css('h2')) or txt(a)
        name = txt(box.css('a[href*="/company/"], [itemprop="hiringOrganization"], .jb-company, .company-name'))
        if not name:
            name = re.sub(r'\s+logo$', '', box.css('img[alt$=" logo"]::attr(alt)').get(default=''),flags=re.I)
        if re.search('confidential|غير معلن|محجوب|سري[ةه]|^logo$',name,re.I):
            name = ''
        city = txt(box.css('.jb-label-location,[itemprop="addressLocality"],.job-location'))
        age = ' '.join(txt(node) for node in box.css('.t-mute, time') if txt(node))
        if not age:
            age = ' '.join(box.xpath('.//text()[not(ancestor::script or ancestor::style)]').getall())[-350:]
        cards[ident] = dict(title=title,url=link,company=name,location=city,
                            published=box.css('time[datetime]::attr(datetime),[itemprop="datePosted"]::attr(content)').get(default=''),
                            age=age)
    return list(cards.values())


def job_schemas(node, depth=0):
    if depth>7:
        return
    if isinstance(node,list):
        for item in node[:100]:
            yield from job_schemas(item,depth+1)
    elif isinstance(node,dict):
        types=node.get('@type',[])
        if types=='JobPosting' or isinstance(types,list) and 'JobPosting' in types:
            yield node
        for field in ('@graph','mainEntity','itemListElement','item'):
            if field in node:
                yield from job_schemas(node[field],depth+1)


WUZZUF_CARDS = r"""nodes=>nodes.slice(0,100).map(a=>{
 const title=a.innerText.trim(), h=a.closest("h2"), meta=h?.nextElementSibling;
 if(!meta)return null;
 const employer=meta.querySelector('a[href*="/jobs/careers/"]');
 const place=meta.innerText.match(/(?:^|[-\n])\s*([^\n-]{1,60},\s*(?:Egypt|Saudi Arabia))/i);
 const remote=/\bRemote\b/i.test(h.parentElement.innerText);
 return {title, url:a.href, age:meta.innerText, company:(employer?.innerText||'').replace(/[\s-]+$/,''),
 location:(place?place[1]:a.pathname.startsWith('/saudi/')?'Saudi Arabia':'Egypt')+(remote?' · Remote':'')};
}).filter(Boolean)"""
SELECTORS = {
    "WUZZUF Egypt": 'h2 a[href*="/jobs/p/"]',
    "WUZZUF Saudi": 'h2 a[href*="/saudi/jobs/p/"]',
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
    age = re.sub(r'[\u064b-\u065f\u200e\u200f\u200b\u0640]', '',str(card.get('age') or '')).strip().lower()
    age = age.translate(str.maketrans('٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹','01234567890123456789'))
    if re.search(r'(?<!\w)(?:في\s+)?(?:[اأ]مس|ال[أا]مس|yesterday)(?!\w)',age):
        return (now-dt.timedelta(days=1)).isoformat(),True
    if re.search(r'(?<!\w)(?:اليوم|الآن|today|just now)(?!\w)',age):
        return now.isoformat(),True
    match = re.search(r'(?:قبل|منذ)\s*(\d+)?\s*(دقيقتين|دقيقتان|دقائق|دقيقة|ساعتين|ساعتان|ساعات|ساعة|يومين|يومان|[أا]يام|يوما?|[أا]سبوعين|[أا]سبوع)',age)
    if not match:
        match = re.search(r'(\d+|an?)\s*(minutes?|hours?|days?|weeks?) ago', age)
    if not match:
        return "",False
    unit=match[2]
    count=int(match[1]) if match[1] and match[1].isdigit() else (2 if unit.endswith(('ين','ان')) else 1)
    size=1440 if unit in ('ايام','أيام') else {'د':1,'m':1,'س':60,'h':60,'ي':1440,'أ':10080,'ا':10080,'w':10080,'d':1440}[unit[0]]
    return (now-dt.timedelta(minutes=size*min(10000,count))).isoformat(), True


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
        if name.startswith('WUZZUF'):
            if not re.fullmatch(BOARDS[name][2]+r'[a-zA-Z0-9]{8,24}-[a-zA-Z0-9_-]+/?',path):
                continue
            url=url.split('?')[0].split('#')[0].rstrip('/')
            if re.match(r'confidential\b',str(card.get('company','')),re.I):
                card=dict(card,company='')
        if name == 'Sabbar' and '/id-' not in path:
            continue
        if name == 'Tars' and not re.fullmatch(r'/jobs/(?:opportunity-[a-z0-9-]+|\d+)/?',path):
            continue
        stamp, approx = when(card, now)
        valid = select((name,*BOARDS[name]),[(card.get('title'),url,stamp)],now)
        for link, item in valid.items():
            rows[link] = dict(item, company=public_label(card.get('company')), location=public_label(card.get('location')), approximate=approx, detailVerified=card.get('detailVerified') is True, closed=card.get('closed') is True)
            if name.startswith('Bayt'):
                if re.search(r'confidential|محجوب|غير معلن|اسم الشركة مخفي',rows[link]['company'],re.I):
                    rows[link]['company']=''
                if rows[link]['location']==public_label(card.get('company')):
                    rows[link]['location']=''
                checked=date_of(card.get('listedAt',''))
                if checked and checked<=now:
                    rows[link]['listedAt']=checked.isoformat()
            if rows[link]['detailVerified']:
                site = employer_home(dict(name=rows[link]['company'], url=card.get('publicEmployer')))
                if site:
                    rows[link]['publicEmployer'] = site
    return rows


def supplement_saudi(result):
    """Use actual Saudi postings on the two global boards, never infer a country from a title."""
    sa = result['Bayt Saudi']
    seen = {bayt_id(r['url']) for r in sa['jobs']}
    extra = []
    for name in ('Bayt','Bayt Managers'):
        for row in result.get(name,{}).get('jobs',[]):
            ident = bayt_id(row['url'])
            if ident and ident not in seen and '/saudi-arabia/jobs/' in urlsplit(row['url']).path:
                extra.append(dict(row,source='Bayt Saudi'))
                seen.add(ident)
    if extra:
        sa['jobs'].extend(extra)
        sa['supplement'] = len(extra)
        sa['ok'] = True


async def collect(names):
    from crawlee.crawlers import PlaywrightCrawler
    from crawlee import ConcurrencySettings
    from crawlee.request_loaders import ThrottlingRequestManager
    from crawlee.storages import RequestQueue
    limiter = ThrottlingRequestManager(inner=await RequestQueue.open(),
        domains=sorted({BOARDS[n][1] for n in names}), request_manager_opener=RequestQueue.open)
    crawler = PlaywrightCrawler(request_manager=limiter,browser_type="firefox",headless=True, fingerprint_generator=None, use_session_pool=False,
        max_request_retries=1, retry_on_blocked=False, respect_robots_txt_file=True,
        concurrency_settings=ConcurrencySettings(max_concurrency=2),
        navigation_timeout=dt.timedelta(seconds=25), request_handler_timeout=dt.timedelta(seconds=15))
    targets = {BOARDS[n][0]: n for n in names}
    if "Bayt Saudi" in names:
        targets[SA_DIGITAL]="Bayt Saudi"
        targets.update({url:"Bayt Saudi" for url in SA_CITIES})
    if "WUZZUF Saudi" in names:
        targets[BOARDS["WUZZUF Saudi"][0]+"?filters%5Bworkplace_arrangement%5D%5B0%5D=remote"]="WUZZUF Saudi"
    bayt_runs={}
    for url,name in targets.items():
        if name.startswith("Bayt"):
            bayt_runs[url]=dict(source=name, reason='unavailable', dated=0, matched=0)
    result = {n: dict(ok=False, jobs=[]) for n in names}

    @crawler.failed_request_handler
    async def failed(ctx, error):
        url = ctx.request.url
        if url not in bayt_runs:
            return
        code = re.search(r'(?<!\d)(403|404|429|5\d\d)(?!\d)', str(error))
        bayt_runs[url]['reason'] = 'http_'+code[1] if code else (
            'timeout' if 'timeout' in str(error).lower() else 'read_error')
    details = {}
    async def posting(ctx, original):
        if not ctx.response or ctx.response.status != 200 or urlsplit(ctx.page.url).hostname != urlsplit(original['url']).hostname:
            return
        for raw in await ctx.page.locator('script[type="application/ld+json"]').all_text_contents():
            try:
                data = json.loads(raw)
            except ValueError:
                continue
            for job in job_schemas(data):
                if not date_of(job.get('datePosted')):
                    continue
                if unquote(urlsplit(ctx.page.url).path.rstrip('/'))!=unquote(urlsplit(original['url']).path.rstrip('/')):
                    continue
                org = job.get('hiringOrganization')
                if isinstance(org,list) and len(org)==1:
                    org=org[0]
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
        if name.startswith("Bayt"):
            log=bayt_runs[ctx.request.url]
            if ctx.response.status!=200 or urlsplit(ctx.page.url).hostname!='www.bayt.com':
                log['reason']='http_'+str(ctx.response.status)
                return
            log['reason']='no_cards'
            if await ctx.page.locator('h2 a[href*="/jobs/"],a[href*="/jobs/"] h2').count()==0:
                return
            try:
                cards=bayt_cards(await ctx.page.content(),ctx.page.url)
            except ImportError:
                # Lightweight deployments may only have the browser extra installed.
                cards=await ctx.page.locator('li h2 a[href*="/jobs/"]').evaluate_all("""nodes=>nodes.map(a=>{
                  const box=a.closest("li"), text=q=>box.querySelector(q)?.textContent?.trim()||"";
                  return {title:a.innerText, url:a.href,company:text('a[href*="/company/"]'),location:text('.jb-label-location'),
                          age:box.innerText.slice(-300),published:box.querySelector('time[datetime]')?.dateTime||''};
                })""")
            if name=='Bayt Saudi':
                cards=[c for c in cards if '/saudi-arabia/jobs/' in c['url']]
            now=dt.datetime.now(UTC)
            valid=listings(name,cards,now)
            dated=sum(bool(when(card,now)[0]) for card in cards)
            for row in valid.values():
                row['listedAt']=now.isoformat()
            log.update(reason='ok' if dated else 'missing_dates', dated=dated, matched=len(valid))
            part=result[name]
            part['dated']=part.get('dated',0)+dated
            part['ok']=bool(part['dated'])
            existing={bayt_id(j['url']) for j in part['jobs']}
            part['jobs'].extend(j for j in valid.values() if bayt_id(j['url']) not in existing)
        elif urlsplit(ctx.page.url).hostname != BOARDS[name][1] or ctx.response.status >= 400:
            return
        else:
            loc = ctx.page.locator(SELECTORS.get(name, SELECTORS['Bayt']))
            await loc.first.wait_for(state='attached',timeout=7000)
            cards = await loc.evaluate_all(WUZZUF_CARDS if name.startswith("WUZZUF") else CARDS)
            now = dt.datetime.now(UTC)
            valid = listings(name,cards,now)
            dated = sum(bool(when(card,now)[0]) for card in cards)
            if name.startswith("WUZZUF"):
                part=result[name]
                part["dated"]=part.get("dated",0)+dated
                part["ok"]=bool(part["dated"])
                combined={item["url"]:item for item in part["jobs"]}
                combined.update(valid)
                part["jobs"]=list(combined.values())
            else:
                result[name] = dict(ok=bool(dated), jobs=list(valid.values()), dated=dated)
        if name.startswith("Bayt") or name in ("Forasna", "Sabbar"):
            # Small, public data sample only. No login or employer contact data.
            pool = [u for u in valid if u not in details]
            # Rotate the remaining pages, so a broken early result cannot starve later ones.
            offset = (int(now.timestamp() // 3600) * 7) % max(1,len(pool)-3)
            tail = pool[3:]
            picked = pool[:3] + (tail[offset:] + tail[:offset])[:7]
            if name=='Bayt Saudi':
                picked=picked[:5]
            details.update({u:valid[u] for u in picked})
            if picked:
                await crawler.add_requests(picked)

    ordered=list(targets)
    if SA_DIGITAL in targets:
        ordered.remove(SA_DIGITAL)
        ordered.insert(0,SA_DIGITAL)
    await crawler.run(ordered)
    if "Bayt Saudi" in result:
        supplement_saudi(result)
    for url,run in bayt_runs.items():
        print('Bayt listing',url,run['reason'],run['dated'],run['matched'])
        path_key={SA_DIGITAL:'digital',SA_CITIES[0]:'riyadh',SA_CITIES[1]:'jeddah'}.get(url,'main')
        result[run['source']].setdefault('checks',[]).append(dict(path=path_key,**{k:v for k,v in run.items() if k!='source'}))
    for part in result.values():
        for row in part['jobs']:
            if row['url'] in details:
                row.update({k:v for k,v in details[row['url']].items() if k!='source' and v!=''})
    if not any(v.get('ok') for v in result.values()):
        print("::warning::All browser requests failed. Retaining existing jobs.")
    return result


if __name__ == '__main__':
    result = asyncio.run(collect(BOARDS))
    for name, data in result.items():
        print(name, 'verified job pages:', sum(1 for j in data['jobs'] if j.get('detailVerified')))
        print(name, 'dated cards:', data.get('dated',0), 'matches:', len(data['jobs']))
    Path('rendered.json').write_text(json.dumps(result,ensure_ascii=False),encoding='utf8')

