"""Public credit benefits: fixed official endpoints, conservative extraction and local cache.
No account data, cookies, LLM or arbitrary URLs. Only explicitly supported layouts are parsed.
Marketing claims lacking item eligibility, exclusions or stacking never change checkout ranking.
"""
import json
import logging
import os
import re
import tempfile
import threading
import time
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

log = logging.getLogger(__name__)
DAY = 86400
RETRY = 3600
MAX_BYTES = 5_000_000
SOURCES = {
    'shufersal_cal': ('7290027600007', 'כאל — שופרסל', 'https://www.cal-online.co.il/cards/shufersal-cards/'),
    'carrefour_terms': ('7290055700007', 'קרפור — תקנון', 'https://brand.carrefour.co.il/content/carrefour_club_terms'),
    'rami_terms': ('7290058140886', 'רמי לוי — תקנון', 'https://www.rami-levy.co.il/he/club-rules'),
    'rami_issuer': ('7290058140886', 'ישראכרט — SuperFly', 'https://www.isracard.co.il/credit-cards/superfly'),
}
_lock = threading.Lock()


def cache_path():
    return Path(os.environ.get('BASKET_DB', '/srv/sal/data/basket.db')).parent / 'credit_sources.json'


def text_from_html(raw):
    from lxml import html
    doc = html.fromstring(raw, parser=html.HTMLParser(encoding='utf-8', no_network=True))
    for el in doc.xpath('//script|//style|//noscript|//template|//svg'):
        el.drop_tree()
    return ' '.join(' '.join(doc.itertext()).replace('\u200f', '').replace('\u200e', '').split())


def parse(source, text):
    """Return public offer records, not unconditional basket discounts. Rates come from current text."""
    out = []
    def add(key, label, kind, value=None, reason=''):
        out.append(dict(id=key, label=label, kind=kind, value=value, reason=reason))
    def rate(pattern):
        hits = {float(m.group(1)) for m in re.finditer(pattern, text, re.I)}
        return next(iter(hits)) if len(hits) == 1 and 0 < next(iter(hits)) <= 100 else None
    if source == 'shufersal_cal':
        conflict = bool(re.search(r'ההנחה בתוקף.{0,80}?עד ינואר 2020', text))
        r = rate(r'(?<![\d.])(\d{1,2}(?:\.\d+)?)\s*%\s*הנחה\s*קבועה\s*על\s*המותג\s*הפרטי')
        if r is not None:
            add('shufersal_private_label', 'הנחת מותג פרטי', 'product_scope', r,
                'נדרשת רשימת מוצרים מזכים, החרגות וכללי כפל; לא הנחה על כל הסל.')
            if conflict:
                out[-1].update(kind='conflict', reason='באותו דף מופיעים גם תנאי תוקף היסטוריים עד ינואר 2020; יש לאמת שההטבה עדיין פעילה. אין אומדן.')
        r = rate(r'(?<![\d.])(\d{1,2}(?:\.\d+)?)\s*%\s*הנחה\s*קבועה\s*על\s*10\s*מוצרים')
        if r is not None:
            add('shufersal_selected', 'מוצרים נבחרים', 'selected_products', r,
                'אין רשימת ברקודים מלאה ומאומתת במקור זה.')
            if conflict:
                out[-1].update(kind='conflict', reason='הדף כולל תנאים ישנים; יש לאמת את הרשימה והתוקף הנוכחיים.')
    elif source == 'carrefour_terms':
        r = rate(r'קניות\s*מזכות\s*בקרפור[,،]\s*יינות\s*ביתן.{0,150}?קרפור\s*אונליין\s*(\d{1,2}(?:\.\d+)?)\s*%\s*מסכום\s*הקנייה\s*המזכה')
        if r is not None and 'מטבעות קרפור' in text:
            add('carrefour_coins', 'צבירת מטבעות קרפור', 'reward', r,
                'צבירה עתידית בלבד; כפופה לעסקאות מזכות, תקרה ומימוש. אינה הנחה בקופה.')
    elif source == 'rami_terms':
        if 'כרטיס אשראי רמי לוי' in text and 'הטבות' in text:
            add('rami_terms', 'הטבות למחזיקי אשראי רמי לוי', 'terms', reason='תנאי זכאות כלליים; לא פורסם כאן סכום הנחה אחיד לסל.')
    elif source == 'rami_issuer':
        if 'SuperFly' in text and ('נקודות' in text or 'צבירה' in text):
            add('rami_superfly', 'צבירת נקודות SuperFly', 'reward', reason='מסלול כרטיס נפרד ותנאי צבירה; לא הנחה בקופה ולא בהכרח הכרטיס שלך.')
    return out


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # Permit only same-host HTTPS redirects. Never follow an arbitrary third party or downgrade.
        a, b = urlsplit(req.full_url), urlsplit(newurl)
        if b.scheme != 'https' or b.netloc != a.netloc:
            raise ValueError('unexpected redirect')
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch(url):
    req = urllib.request.Request(url, headers={'User-Agent': 'Sal-Kal-Personal/0.2 (public benefit lookup)', 'Accept': 'text/html'})
    with urllib.request.build_opener(NoRedirect()).open(req, timeout=15) as res:
        if res.headers.get_content_type() not in ('text/html', 'application/xhtml+xml'):
            raise ValueError('not HTML')
        raw = res.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            raise ValueError('response too large')
        return text_from_html(raw)


def read(path=None):
    try:
        obj = json.loads((path or cache_path()).read_text(encoding='utf-8'))
        return obj if isinstance(obj, dict) else {}
    except (OSError, ValueError):
        return {}


def write(data, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=path.parent, prefix='.credit-', suffix='.tmp')
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def refresh_due(*, force=False, path=None, fetcher=fetch, now=None):
    """At most once/day per source; retry errors hourly. Atomic writes; failure never masquerades as fresh."""
    path = path or cache_path()
    now = time.time() if now is None else now
    if not _lock.acquire(blocking=False):
        return False
    try:
        data = read(path)
        for key, (_, _, url) in SOURCES.items():
            prev = data.get(key, {})
            interval = DAY if prev.get('status') == 'ok' else RETRY
            # A manual refresh can bypass daily cadence, not the one-minute safety limit.
            if prev and now - prev.get('attempted', 0) < (60 if force else interval):
                continue
            try:
                offers = parse(key, fetcher(url))
                data[key] = {'attempted': now, 'checked': now, 'status': 'ok' if offers else 'unrecognised', 'offers': offers}
            except Exception as e:
                log.warning('Credit source %s unavailable: %s', key, type(e).__name__)
                data[key] = {**prev, 'attempted': now, 'status': 'error'}
            write(data, path)
        return True
    finally:
        _lock.release()


def public(data=None, now=None):
    data = read() if data is None else data
    now = time.time() if now is None else now
    result = []
    for key, (chain, title, url) in SOURCES.items():
        row = data.get(key, {})
        checked = row.get('checked', 0)
        fresh = row.get('status') == 'ok' and 0 <= now - checked < DAY + RETRY
        result.append(dict(source=key, chain_id=chain, title=title, url=url, checked=checked,
                           status=('ok' if fresh else 'stale' if row.get('status') == 'ok' else row.get('status', 'pending')),
                           offers=row.get('offers', []) if fresh else []))
    return result


def for_basket(sources, chain, profile, lines, products, complete):
    """Informational only. A product name is not verified eligibility; no deduction or additive estimate."""
    if not profile.get('credit') or not complete:
        return []
    out = []
    for source in sources:
        if source['chain_id'] != chain or source['status'] != 'ok':
            continue
        for benefit in source['offers']:
            b = {**benefit, 'source': source['url'], 'checked': source['checked']}
            if b['kind'] == 'product_scope':
                keys = [l for l in lines if l.get('status') == 'ok' and re.search(r'שופרסל|gala\s*home',
                    ' '.join(str(x or '') for x in (l.get('shelf_name'), products.get(l['key'], {}).get('name'))), re.I)]
                if keys:
                    # Estimate on named candidates only, not a guaranteed discount or exhaustive match.
                    b['possible_saving'] = round(sum(l['cost'] for l in keys) * b['value']/100, 2)
                    b['candidate_count'] = len(keys)
            out.append(b)
    return out
