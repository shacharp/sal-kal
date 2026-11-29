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
            # RC13.3: the local comparison inventory must include all nine polygon shops,
            # not just branches that contribute to the confirmed ranking.
            for sid, ts in [(5,fresh),(6,fresh),(7,fresh),(8,200001010000),(9,0),(10,fresh),(11,fresh)]:
                c.execute('INSERT INTO stores(chain_id,store_id,name,address,city,store_type,last_price_ts,price_full_ts,promo_full_ts) VALUES(?,?,?,?,?,?,?,?,?)',
                          (cid,sid,'Branch '+str(sid),'Street','4000',1,ts,ts,ts))
                coords[cid,sid]=(32.785,35.02,'exact')
            k2=key[:11]+'8'
            k2+=str((-sum(int(n)*(1 if i%2==0 else 3) for i,n in enumerate(k2)))%10)
            c.execute("INSERT INTO products(key,code,name,scope,store_count) VALUES(?,?,?,'global',4)",(k2,k2,'Second product'))
            c.execute('INSERT INTO item_names(key,chain_id,name,ts) VALUES(?,?,?,?)',(k2,cid,'Second product',fresh))
            for sid,k,price,ts in [(1,k2,2,fresh),(4,k2,4,fresh),(5,key,15,fresh),(6,k2,3,fresh),(8,key,1,200001010000),(10,key,9,fresh),(11,key,30,fresh)]:
                c.execute('INSERT INTO prices VALUES(?,?,?,?,?)',(k,cid,sid,price,ts))
            c.execute('INSERT INTO price_flags VALUES(?,?,?,?)',(key,cid,10,11))
            c.commit()
            near=(await cl.get('/api/stores/near')).json()
            r=(await cl.post('/api/compare',json={'items':[{'key':key,'qty':1},{'key':k2,'qty':1}]},headers=headers)).json()
            branches=r['all_branches']; by={b['store_id']:b for b in branches}
            assert len(branches)==near['total']==9 and set(by)=={s['store_id'] for s in near['stores']},(branches,near)
            assert [b['store_id'] for b in branches[:2]]==[1,4],branches
            assert by[1]['total']==13 and by[4]['total']==18
            assert by[1]['lines'][0]['cost']==11 and by[4]['lines'][0]['cost']==14
            assert all(by[i]['comparison_status']=='partial' and by[i]['priced_count']==1 for i in (5,6,11)),by
            assert {i:by[i]['reason'] for i in (7,8,9,10)}=={7:'no_matching_prices',8:'stale',9:'no_data',10:'unconfirmed'},by
            assert all(by[i]['comparison_status']=='unavailable' and by[i]['priced_count']==0 for i in (7,8,9,10))
            assert by[8]['lines']==[] and by[9]['lines']==[]
            assert all(b['total_count']==2 for b in branches)
            assert (await cl.put('/api/settings',json={'prefs':{'area':'home'}},headers=headers)).status_code==200
            assert (await cl.get('/api/stores/near')).json()['polygon'] is None
            assert (await cl.put('/api/settings',json={'prefs':{'area':'polygon'}},headers=headers)).status_code==200
            assert (await cl.get('/api/stores/near')).json()['polygon']==poly
    with patch.object(geo,'_source_located',return_value=coords): asyncio.run(run())
    c.close()
print('shopping area OK')
