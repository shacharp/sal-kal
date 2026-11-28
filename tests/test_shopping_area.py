"""Polygon membership and consistent local map/downloader/comparison selection."""
import asyncio
import json
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch
import httpx
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import shopping_area as a
poly = a.clean([[35.0,32.78],[35.03,32.78],[35.03,32.81],[35.015,32.79],[35.0,32.81]])
assert a.contains(poly,32.785,35.02)
assert not a.contains(poly,32.805,35.015)
assert a.contains(poly,32.78,35.01)
assert not a.includes(poly,(32.785,35.02),False)
for bad in ([[35,32.8]]*3, [[35,32.8],[35.1,32.9],[35,32.9],[35.1,32.8]], [[35,32.8],[35.1,32.8],[35.2,32.8]], [[35,float('nan')],[35,32.8],[35.1,32.8]], [[True,32],[35,32],[35,33]]):
    try: a.clean(bad)
    except ValueError: pass
    else: raise AssertionError(bad)
with tempfile.TemporaryDirectory(prefix='sal-poly-') as tmp:
    os.environ.update(SAL_HOME=tmp,BASKET_DB=str(Path(tmp)/'data'/'basket.db'),BASKET_USER_DB=str(Path(tmp)/'data'/'user.db'))
    from app import local,server,db,geo,trust,engine
    c=db.connect(); cid='7290027600007'; fresh=trust.fresh_cutoff()+100
    c.execute('INSERT INTO chains(chain_id,name_he) VALUES(?,?)',(cid,'שופרסל'))
    for n in range(1,5):
        c.execute('INSERT INTO stores(chain_id,store_id,name,address,city,store_type,last_price_ts,price_full_ts,promo_full_ts) VALUES(?,?,?,?,?,?,?,?,?)',(cid,n,'Branch '+str(n),'Street','4000',1,fresh,fresh,fresh))
    c.execute('CREATE TABLE IF NOT EXISTS towns(code INTEGER PRIMARY KEY,name TEXT)');c.execute('INSERT INTO towns VALUES(4000,?)',('חיפה',))
    home={'lat':32.789,'lon':35.01,'label':'Test'}
    c.execute('UPDATE u.users SET prefs=? WHERE id=1',(json.dumps({'home':home,'max_km':1}),))
    key='7290001234569'
    # EAN check digit
    body=key[:12]; key=body+str((-sum(int(n)*(1 if i%2==0 else 3) for i,n in enumerate(body)))%10)
    c.execute("INSERT INTO products(key,code,name,scope,store_count) VALUES(?,?,?,'global',4)",(key,key,'Test product'))
    c.execute('INSERT INTO item_names(key,chain_id,name,ts) VALUES(?,?,?,?)',(key,cid,'Test product',fresh))
    for n in range(1,5): c.execute('INSERT INTO prices VALUES(?,?,?,?,?)',(key,cid,n,10+n,fresh))
    c.commit(); local.attach(server.app)
    coords={(cid,1):(32.785,35.02,'exact'),(cid,2):(32.805,35.015,'exact'),(cid,3):(32.785,35.02,'town'),(cid,4):(32.78,35.01,'exact')}
    async def run():
        origin='http://localhost:8080'; headers={'Origin':origin}
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app,client=('127.0.0.1',50000)),base_url=origin) as cl:
            payload={'prefs':{'area':'polygon','polygon':poly}}
            assert (await cl.put('/api/settings',json=payload)).status_code==403
            assert (await cl.put('/api/settings',json={'prefs':{'polygon':[[35,32.8]]*3}},headers=headers)).status_code==422
            r=await cl.put('/api/settings',json=payload,headers=headers); assert r.status_code==200,r.text
            assert r.json()['prefs']['polygon']==poly
            near=(await cl.get('/api/stores/near')).json(); assert {s['store_id'] for s in near['stores']}=={1,4},near
            assert near['polygon']==poly
            assert set(local.wanted_stores(c))=={(cid,1),(cid,4)}
            assert {s['store_id'] for s in (await cl.get('/api/local/polygon-stores')).json()['stores']}=={1,2,3,4}
            r=await cl.post('/api/compare',json={'items':[{'key':key,'qty':1}]},headers=headers); assert r.status_code==200,r.text
            assert {b['store_id'] for b in r.json()['branches']}=={1,4},r.json()['branches']
            assert (await cl.put('/api/settings',json={'prefs':{'area':'home'}},headers=headers)).status_code==200
            assert (await cl.get('/api/stores/near')).json()['polygon'] is None
            assert (await cl.put('/api/settings',json={'prefs':{'area':'polygon'}},headers=headers)).status_code==200
            assert (await cl.get('/api/stores/near')).json()['polygon']==poly
    with patch.object(geo,'_source_located',return_value=coords): asyncio.run(run())
    c.close()
print('shopping area OK')
