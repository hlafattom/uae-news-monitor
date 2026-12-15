"""Fetch news from the sites in feeds.json, keep articles that mention any keyword
from keywords.json, write docs/news.json, and optionally send Telegram alerts."""
import hashlib, json, os, re, sys, datetime, urllib.request, urllib.parse
import xml.etree.ElementTree as ET
from html.parser import HTMLParser

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KEYWORDS = json.load(open(os.path.join(ROOT, 'keywords.json'), encoding='utf-8'))
FEEDS = json.load(open(os.path.join(ROOT, 'feeds.json'), encoding='utf-8'))
OUT = os.path.join(ROOT, 'docs', 'news.json')
MAX_KEEP = 300
UA = {'User-Agent': 'Mozilla/5.0 (uae-news-monitor)'}

def get(url):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read()

class FeedLinks(HTMLParser):
    def __init__(self):
        super().__init__(); self.found = []
    def handle_starttag(self, tag, attrs):
        if tag == 'link':
            a = dict(attrs)
            if a.get('rel', '').lower() == 'alternate' and any(t in a.get('type', '') for t in ('rss', 'atom')) and a.get('href'):
                self.found.append(a['href'])

def discover(home):
    p = FeedLinks(); p.feed(get(home).decode('utf-8', 'ignore'))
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
        urllib.request.urlopen(f"https://api.telegram.org/bot{tok}/sendMessage", data=data, timeout=20)
        def send_telegram(items):
    ...

def is_recent(item, hours=6):
    ...

def main():
    ...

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
                    new_items.append({'id': aid, 'site': f['site'], 'country': f.get('country', ''),
                                      'title': it['title'], 'link': it['link'],
                                      'date': it.get('pubDate') or it.get('published') or it.get('updated') or '',
                                      'keywords': hits,
                                      'found': datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')})
        except Exception as e:
            print('skipped', f['site'], e, file=sys.stderr)
    articles = (new_items + old)[:MAX_KEEP]
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    json.dump({'updated': datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%d %H:%M UTC'),
               'articles': articles}, open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('new articles:', len(new_items))
    if not first_run:  # avoid flooding on the very first run
        send_telegram(new_items)

if __name__ == '__main__':
    main()
