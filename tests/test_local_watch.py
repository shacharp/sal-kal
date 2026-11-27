"""Local profile/watch API regression; synthetic prices, no internet or live user data."""
import asyncio
import os
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch
import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
with tempfile.TemporaryDirectory(prefix='sal-watch-') as tmp:
    os.environ.update(SAL_HOME=tmp, SAL_LOCAL='1', BASKET_DB=str(Path(tmp)/'data'/'basket.db'),
                      BASKET_USER_DB=str(Path(tmp)/'data'/'user.db'))
    from app import local, server
    local.DATA.mkdir(parents=True, exist_ok=True)
    local.save(phase='ready')
    local.attach(server.app)
    c=server.con()
    key='7290004131074'; a='7290027600007'; b='7290058140886'
    now=int(time.strftime('%Y%m%d%H%M')); day=now//10000
    c.executemany('INSERT INTO chains(chain_id,name_he) VALUES(?,?)', [(a,'A'),(b,'B')])
    c.executemany('INSERT INTO stores(chain_id,store_id,name,store_type,price_full_ts,promo_full_ts,last_price_ts) VALUES(?,?,?,?,?,?,?)',[(a,1,'A1',1,now,now,now),(b,1,'B1',1,now,now,now)])
    c.execute('INSERT INTO products(key,code,name,scope,store_count,chain_count) VALUES(?,?,?,?,?,?)',(key,key,'Milk','global',2,2))
    c.executemany('INSERT INTO prices VALUES(?,?,?,?,?)',[(key,a,1,7,now),(key,b,1,3,now)])
    c.executemany('INSERT INTO item_names(key,chain_id,name,ts) VALUES(?,?,?,?)',[(key,a,'Milk',now),(key,b,'Milk',now)])
    c.execute('INSERT INTO price_history VALUES(?,?,?,?,?,?)',(key,a,day,7,8,1))
    c.commit()
    origin='http://localhost:8080'
    async def run():
        transport=httpx.ASGITransport(app=server.app,client=('127.0.0.1',50000))
        async with httpx.AsyncClient(transport=transport,base_url=origin,headers={'Origin':origin}) as h:
            r=await h.get('/prices'); assert r.status_code==303 and r.headers['location']=='/#/watch'
            page=await h.get('/'); assert 'data-local-personal="1"' in page.text and 'local-watch.js' in page.text
            assert (await h.get('/api/personal/watch')).json()['items']==[]
            profile={a:{'club':True,'credit':True,'rules':[]}}
            r=await h.put('/api/settings',json={'prefs':{'personal':profile,'home':{'lat':32.0,'lon':34.8,'label':'Test'},'max_km':2}})
            assert r.status_code==200,r.text
            assert r.json()['prefs']['personal'][a]['club']
            assert (await h.put('/api/personal/watch',json={'key':key,'target':8})).status_code==200
            assert (await h.put('/api/personal/watch',json={'key':key})).status_code==200
            with patch.object(server.geo,'store_coords',return_value={(a,1):(32,34.8),(b,1):(33,35)}), patch.object(server,'_near_stores',side_effect=AssertionError('must not query route')):
                r=await h.get('/api/personal/watch'); assert r.status_code==200,r.text
                item=r.json()['items'][0]; assert item['target']==8 and item['near']['price']==7,item
                c.execute('UPDATE stores SET last_price_ts=1 WHERE chain_id=?',(a,)); c.commit()
                assert (await h.get('/api/personal/watch')).json()['items'][0]['near'] is None
            assert (await h.get('/api/history',params={'key':key})).json()['chains'][0]['points'][0]==[day,7,8]
            for bad in [-1,0,'8',True,100001]:
                assert (await h.put('/api/personal/watch',json={'key':key,'target':bad})).status_code==422
            assert (await h.put('/api/personal/watch',json={'key':'unknown'})).status_code==404
            assert (await h.put('/api/personal/watch',json={'key':key,'target':None})).status_code==200
            assert (await h.get('/api/personal/watch')).json()['items'][0]['target'] is None
            assert (await h.put('/api/personal/watch',json={'key':key},headers={'Origin':'https://evil.example'})).status_code==403
            assert (await h.get('/api/personal/watch',headers={'Sec-Fetch-Site':'cross-site'})).status_code==403
            assert (await h.delete('/api/personal/watch',params={'key':key})).status_code==200
            assert (await h.get('/api/personal/watch')).json()['items']==[]
            assert (await h.get('/api/settings')).json()['prefs']['personal'][a]['credit']
            from app import db as dbmod
            second=dbmod.connect()
            second.executemany('INSERT INTO u.price_watch VALUES(?,?,?,?)',[(1,f'fixture{i}',None,1) for i in range(server.WATCH_LIMIT)])
            second.commit(); second.close()
            assert len((await h.get('/api/personal/watch')).json()['items'])==server.WATCH_LIMIT
            assert (await h.put('/api/personal/watch',json={'key':key})).status_code==409

    asyncio.run(run())
print('local watch API OK')
