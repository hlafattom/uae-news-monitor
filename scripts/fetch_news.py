"""Fetch news from the sites in feeds.json, keep articles that mention any keyword
from keywords.json, write docs/news.json, and optionally send Telegram alerts."""
import hashlib, json, os, re, datetime, urllib.request, urllib.parse
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KEYWORDS = json.load(open(os.path.join(ROOT, 'keywords.json'), encoding='utf-8'))
FEEDS = json.load(open(os.path.join(ROOT, 'feeds.json'), encoding='utf-8'))
OUT = os.path.join(ROOT, 'docs', 'news.json')
MAX_KEEP = 300
MAX_AGE_HOURS = 6
UA = {'User-Agent': 'Mozilla/5.0 (uae-news-monitor)'}


def get(url):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read()


class FeedLinks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.found = []

    def handle_starttag(self, tag, attrs):
        if tag == 'link':
            a = dict(attrs)
            if a.get('rel', '').lower() == 'alternate' and any(t in a.get('type', '') for t in ('rss', 'atom')) and a.get('href'):
                self.found.append(a['href'])


def discover(home):
    p = FeedLinks()
    p.feed(get(home).decode('utf-8', 'ignore'))
    return [urllib.parse.urljoin(home, h) for h in p.found][:2]


def parse_feed(data):
    root = ET.fromstring(data)
    items = []
    for el in root.iter():
        if el.tag.split('}')[-1] not in ('item', 'entry'):
            continue
        d = {}
        for c in el:
            t = c.tag.split('}')[-1]
            if t == 'link':
                d['link'] = c.get('href') or (c.text or '').strip()
            elif t in ('title', 'pubDate', 'published', 'updated') and t not in d:
                d[t] = (c.text or '').strip()
            elif t in ('description', 'summary') and 'desc' not in d:
                d['desc'] = c.text or ''
        if d.get('link') and d.get('title'):
            items.append(d)
    return items


def is_recent(item, hours=MAX_AGE_HOURS):
    raw = item.get('pubDate') or item.get('published') or item.get('updated') or ''
    try:
        t = parsedate_to_datetime(raw)
    except Exception:
        try:
            t = datetime.datetime.fromisoformat(raw.replace('Z', '+00:00'))
        except Exception:
            return False
    if t.tzinfo is None:
        t = t.replace(tzinfo=datetime.timezone.utc)
    return datetime.datetime.now(datetime.timezone.utc) - t < datetime.timedelta(hours=hours)


def find_keywords(text):
    t = text.lower()
    return [k for k in KEYWORDS if k.lower() in t]


def send_telegram(items):
    tok, chat = os.environ.get('TELEGRAM_BOT_TOKEN'), os.environ.get('TELEGRAM_CHAT_ID')
    if not (tok and chat):
        return
    for a in items[:20]:
        msg = f"🔔 {a['site']}\n{a['title']}\n{a['link']}"
        data = urllib.parse.urlencode({'chat_id': chat, 'text': msg}).encode()
        try:
            urllib.request.urlopen(f"https://api.telegram.org/bot{tok}/sendMessage", data=data, timeout=20)
        except Exception as e:
            print(f"telegram failed: {e}")


def main():
    first_run = not os.path.exists(OUT)
    old = []
    if not first_run:
        old = json.load(open(OUT, encoding='utf-8')).get('articles', [])
    known = {a['id'] for a in old}
    new_items, seen_now = [], set()
    for f in FEEDS:
        try:
            urls = [f['rss']] if f.get('rss') else discover(f['home'])
            for fu in urls:
                for it in parse_feed(get(fu))[:60]:
                    if not is_recent(it):
                        continue
                    text = it.get('title', '') + ' ' + re.sub(r'<[^>]+>', ' ', it.get('desc', ''))
                    hits = find_keywords(text)
                    if not hits:
                        continue
                    aid = hashlib.sha1(it['link'].encode()).hexdigest()[:12]
                    if aid in known or aid in seen_now:
                        continue
                    seen_now.add(aid)
                    new_items.append({
                        'id': aid,
                        'site': f['site'],
                        'country': f.get('country', ''),
                        'title': it.get('title', ''),
                        'link': it['link'],
                        'date': it.get('pubDate') or it.get('published') or it.get('updated') or '',
                        'matched': hits[:5],
                        'found': datetime.datetime.now(datetime.timezone.utc).isoformat(),
                    })
        except Exception as e:
            print(f"skipped {f.get('site')} {e}")

    articles = (new_items + old)[:MAX_KEEP]
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, 'w', encoding='utf-8') as fh:
        json.dump({
            'updated': datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
            'articles': articles,
        }, fh, ensure_ascii=False, indent=1)

    print(f"new articles: {len(new_items)}")
    if not first_run:
        send_telegram(new_items)


if __name__ == '__main__':
    main()
