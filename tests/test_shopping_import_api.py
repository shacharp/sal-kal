"""Verify the actual RC10-compatible search/cart HTTP API used by RC11; no sockets or external traffic."""
import asyncio
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch
import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
with tempfile.TemporaryDirectory(prefix='sal-import-') as tmp:
    os.environ.update(SAL_HOME=tmp, SAL_LOCAL='1', BASKET_DB=str(Path(tmp)/'data'/'basket.db'),
                      BASKET_USER_DB=str(Path(tmp)/'data'/'user.db'))
    from app import local, server
    local.DATA.mkdir(parents=True, exist_ok=True)
    local.save(phase='ready')
    local.attach(server.app)
    c = server.con()
    a='7290027600007'; k=f'{a}:123'; b='7290004131074'
    c.execute('INSERT INTO chains(chain_id,name_he) VALUES(?,?)',(a,'Test'))
    c.executemany('INSERT INTO products(key,code,name,scope,store_count,chain_count,norm,is_weighted) VALUES(?,?,?,?,?,?,?,?)',
                  [(k,'123','בצל לבן','chain',1,1,'בצל לבן',1),(b,b,'חמאה 200 גרם','global',1,1,'חמאה',0)])
    c.execute('INSERT INTO products_fts(key,name,manufacturer,code) SELECT key,name,manufacturer,code FROM products')
    c.commit()
    async def run():
        origin='http://localhost:8080'
        transport=httpx.ASGITransport(app=server.app,client=('127.0.0.1',50000))
        async with httpx.AsyncClient(transport=transport,base_url=origin,headers={'Origin':origin}) as h:
            page=await h.get('/')
            assert page.status_code==200 and 'shopping-import.js?v=' in page.text and 'data-local-personal="1"' in page.text
            assert (await h.get('/api/search',params={'q':'בצל לבן'})).json()[0]['key']==k
            assert (await h.get('/api/search',params={'q':b})).json()[0]['key']==b
            items=[{'key':k,'name':'בצל לבן','qty':.48,'unit_count':3,'unit_grams':160},{'key':b,'name':'חמאה 200 גרם','qty':2}]
            with patch.object(server,'want_photos'):
                r=await h.post('/api/carts',json={'name':'Synthetic import','items':items})
                assert r.status_code==200,r.text
                cid=r.json()['id']; assert r.json()['items']==items
                assert (await h.get(f'/api/carts/{cid}')).json()['items']==items
                r=await h.put(f'/api/carts/{cid}',json={'name':'Synthetic import','items':items[1:]})
                assert r.status_code==200 and r.json()['items']==items[1:]
                assert (await h.put(f'/api/carts/{cid}',json={'items':[]},headers={'Origin':'https://evil.example'})).status_code==403
                assert (await h.get(f'/api/carts/{cid}')).json()['items']==items[1:]
                mass={'key':b,'name':'Synthetic mass','qty':.4,'candidate_keys':[b], 'candidate_plan':{b:{'grams':200}}}
                r=await h.put(f'/api/carts/{cid}',json={'items':[mass]})
                assert r.status_code==200 and r.json()['items']==[mass],r.text
                assert (await h.get(f'/api/carts/{cid}')).json()['items']==[mass]
                invalid=dict(mass,candidate_plan={b:{'grams':200,'packs':1}})
                assert (await h.put(f'/api/carts/{cid}',json={'items':[invalid]})).status_code==422
                assert (await h.post('/api/compare',json={'items':[invalid]})).status_code==422
                assert (await h.get(f'/api/carts/{cid}')).json()['items']==[mass]
    asyncio.run(run())
print('shopping import actual local search/cart API OK')
