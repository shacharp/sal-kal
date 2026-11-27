"""Persistent manual branch review + map coverage + protected local API (no network)."""
import asyncio
import json
import os
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

import httpx
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

with tempfile.TemporaryDirectory(prefix='sal-branch-review-') as tmp:
    os.environ['SAL_HOME'] = tmp
    os.environ['BASKET_DB'] = str(Path(tmp) / 'data' / 'basket.db')
    os.environ['BASKET_USER_DB'] = str(Path(tmp) / 'data' / 'user.db')
    os.environ['SAL_AUTH'] = str(Path(tmp) / 'data' / 'auth.json')
    from app import local, server, db, geo, trust, branch_review, engine
    c = db.connect()
    cid = '7290027600007'
    fresh = trust.fresh_cutoff() + 100
    c.execute('INSERT INTO chains(chain_id,name_he) VALUES(?,?)', (cid, 'שופרסל'))
    c.executemany('INSERT INTO stores(chain_id,store_id,name,address,city,store_type,last_price_ts) VALUES(?,?,?,?,?,?,?)', [
        (cid, 19, 'זיו', 'ברל 67', '4000', 1, fresh),
        (cid, 306, 'חניתה', 'חניתה 64', '4000', 1, 0),
        (cid, 29, 'להב', 'שניאור 1', '4000', 1, 202001010000),
        (cid, 216, 'נתיב', 'טרומפלדור 54', '4000', 1, fresh),
        (cid, 190, 'unknown', '', '4000', 2, fresh),
    ])
    c.execute('CREATE TABLE IF NOT EXISTS towns(code INTEGER PRIMARY KEY,name TEXT)')
    c.execute('INSERT INTO towns VALUES(4000,?)', ('חיפה',))
    home = {'lat': 32.789692, 'lon': 35.007828, 'label': 'Grand Canyon'}
    c.execute('UPDATE u.users SET prefs=? WHERE id=1', (json.dumps({'home': home, 'max_km': 4}),))
    c.commit()
    original = {(cid,19):(32.80,35.01,'town'), (cid,306):(32.80,35.01,'town'), (cid,29):(32.80,35.01,'town'), (cid,216):(32.79,35.01,'exact')}
    local.attach(server.app)
    async def run():
        origin = 'http://localhost:8080'
        transport = httpx.ASGITransport(app=server.app, client=('127.0.0.1', 50000))
        async with httpx.AsyncClient(transport=transport, base_url=origin) as client:
            async def rows(mode='pending', q=''):
                r = await client.get('/api/local/branch-reviews', params={'mode':mode,'q':q})
                assert r.status_code == 200, r.text
                return r.json()['stores']
            def ids(rows): return {s['store_id'] for s in rows}
            assert ids(await rows()) == {19,306,29,190}, await rows()
            near = (await client.get('/api/stores/near')).json()
            assert ids(near['stores']) == {19,306,29,216}, near
            assert near['price_counts'] == {'fresh':2,'none':1,'stale':1}
            assert ids(await rows('all', f'{cid} 19')) == {19}
            path = f'/api/local/branch-reviews/{cid}/19'
            payload = {'status':'shop','lat':32.791,'lon':35.012,'name':'זיו מתוקן'}
            assert (await client.put(path,json=payload)).status_code == 403
            assert (await client.put(path,json=payload,headers={'Origin':'https://example.com'})).status_code == 403
            assert (await client.put(path,json={'lat':32.8},headers={'Origin':origin})).status_code == 422
            assert (await client.put(path,json=payload,headers={'Origin':origin})).status_code == 200
            assert 19 not in ids(await rows()) and 19 in ids(await rows('reviewed'))
            assert geo.located(c)[(cid,19)] == (32.791,35.012,'exact')
            # Simulate new store file overwriting published metadata; review must remain separate.
            c.execute('UPDATE stores SET name=?, address=?, store_type=2 WHERE chain_id=? AND store_id=19', ('new source','changed',cid)); c.commit()
            near = (await client.get('/api/stores/near')).json()
            corrected = next(s for s in near['stores'] if s['store_id']==19)
            assert corrected['name']=='זיו מתוקן' and corrected['precision']=='manual'
            assert (cid,19) in server._doors(c)
            with db.connect() as reopened:
                assert branch_review.all_reviews(reopened)[(cid,19)]['name']=='זיו מתוקן'
            # Confirm an unlocated branch as closed. No prompt again and no map/compare inclusion.
            assert (await client.put(f'/api/local/branch-reviews/{cid}/190',json={'status':'closed'},headers={'Origin':origin})).status_code==200
            assert 190 not in ids(await rows()) and 190 in ids(await rows('reviewed'))
            rev=branch_review.all_reviews(c)[(cid,190)]
            st=branch_review.apply(c.execute('SELECT * FROM stores WHERE store_id=190').fetchone(),rev)
            assert not engine._is_physical(st) and not engine._is_online(st)
            assert (await client.delete(path,headers={'Origin':origin})).status_code==200
            assert 19 in ids(await rows()) and 19 not in ids(await rows('reviewed'))
            assert geo.located(c)[(cid,19)]==original[(cid,19)]
            assert (await client.get('/api/local/branch-reviews',headers={'Sec-Fetch-Site':'cross-site'})).status_code==403
    with patch.object(geo,'_source_located',return_value=original):
        asyncio.run(run())
    c.close()
print('branch review OK')
