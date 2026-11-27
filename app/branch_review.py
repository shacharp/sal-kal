"""Persistent local household branch corrections, independent of incoming price files."""
import math
import time

from .chains import store_kind

STATUSES = {"source", "shop", "online", "closed", "hidden"}


def all_reviews(c):
    # Some tools use a read-only price-only connection; no user database is attached there.
    if not any(r[1] == 'u' for r in c.execute('PRAGMA database_list')):
        return {}
    if not c.execute("SELECT 1 FROM u.sqlite_master WHERE type='table' AND name='branch_reviews'").fetchone():
        return {}
    return {(r['chain_id'], r['store_id']): dict(r) for r in c.execute('SELECT * FROM u.branch_reviews')}


def kind(row, review=None):
    status = (review or {}).get('status', 'source')
    if status in ('closed', 'hidden'):
        return 'none'
    if status != 'source':
        return status
    return store_kind(row['chain_id'], row['name'], row['store_type'], row['sub_chain'])


def apply(row, review):
    row = dict(row)
    if review:
        row['_review_kind'] = kind(row, review)
        if review['status'] == 'shop':
            row['store_type'] = 1 if row['store_type'] != 3 else 3
        for key in ('name', 'address'):
            if review.get(key):
                row[key] = review[key]
    return row


def clean(body):
    if not isinstance(body, dict) or set(body) - {'status', 'lat', 'lon', 'name', 'address'}:
        raise ValueError('invalid fields')
    status = body.get('status', 'source')
    if not isinstance(status, str) or status not in STATUSES:
        raise ValueError('invalid status')
    lat, lon = body.get('lat'), body.get('lon')
    if lat is not None or lon is not None:
        if isinstance(lat, bool) or isinstance(lon, bool) or not isinstance(lat, (float, int)) or not isinstance(lon, (float, int)):
            raise ValueError('coordinates must be numeric')
        if not (math.isfinite(lat) and math.isfinite(lon) and 29 <= lat <= 34 and 34 <= lon <= 36):
            raise ValueError('coordinates outside supported area')
    text = []
    for k in ('name', 'address'):
        v = body.get(k)
        if v is not None and (not isinstance(v, str) or len(v) > 200 or any(ord(ch) < 32 for ch in v)):
            raise ValueError('invalid ' + k)
        text.append((v or '').strip() or None)
    return status, lat, lon, *text


def save(c, chain, store, body):
    if not c.execute('SELECT 1 FROM stores WHERE chain_id=? AND store_id=?', (chain, store)).fetchone():
        raise KeyError('unknown branch')
    status, lat, lon, name, address = clean(body)
    with c:
        c.execute('''INSERT INTO u.branch_reviews(chain_id,store_id,status,lat,lon,name,address,reviewed_at)
                     VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(chain_id,store_id) DO UPDATE SET
                     status=excluded.status,lat=excluded.lat,lon=excluded.lon,name=excluded.name,
                     address=excluded.address,reviewed_at=excluded.reviewed_at''',
                  (chain, store, status, lat, lon, name, address, int(time.time())))


def reset(c, chain, store):
    with c:
        c.execute('DELETE FROM u.branch_reviews WHERE chain_id=? AND store_id=?', (chain, store))


def price_status(ts, cutoff):
    return 'none' if not ts else 'fresh' if ts >= cutoff else 'stale'
