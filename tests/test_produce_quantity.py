"""Synthetic local basket estimates; no network. Run with python tests/test_produce_quantity.py."""
import os
import sys
import tempfile
import time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
with tempfile.TemporaryDirectory() as tmp:
    os.environ.update(SAL_LOCAL='1', BASKET_DB=str(Path(tmp)/'basket.db'), BASKET_USER_DB=str(Path(tmp)/'user.db'))
    from app import db, engine, server
    c = db.connect()
    server.con = lambda: c
    server._user.set(server.auth.user_row(c, 1))
    now = int(time.strftime('%Y%m%d%H%M'))
    a,b,d = '7290027600007','7290058140886','7290055700007'
    keys = [f'{chain}:123' for chain in (a,b,d)]
    for chain,key,price,weighted in zip((a,b,d),keys,(10,8,1),(1,1,0)):
        c.execute('INSERT INTO chains(chain_id,name_he) VALUES(?,?)',(chain,chain))
        c.execute('INSERT INTO stores(chain_id,store_id,name,store_type,price_full_ts,promo_full_ts,last_price_ts) VALUES(?,?,?,?,?,?,?)',(chain,1,'Shop',1,now,now,now))
        c.execute('INSERT INTO products(key,code,name,scope,store_count,chain_count,norm,is_weighted) VALUES(?,?,?,?,?,?,?,?)',(key,'123','פלפל אדום','chain',1,1,'פלפל אדום',weighted))
        c.execute('INSERT INTO prices VALUES(?,?,?,?,?)',(key,chain,1,price,now))
    c.commit()
    item={'key':keys[0],'name':'פלפל אדום','qty':0.18,'unit_count':1,'unit_grams':180}
    cart=server.create_cart({'name':'test','items':[item]})
    assert cart['items']==[item],cart
    c2=db.connect(); assert engine.cart_items(c2,cart['id'])==[item]; c2.close()
    assert server._items([dict(item,unit_grams=200)],5)==[{'key':keys[0],'name':'פלפל אדום','qty':0.18}]
    assert server._items([item],5)==[item]
    r=engine.compare(c,[item]); by={x['chain_id']:x for x in r['branches']}
    assert by[a]['estimated_total']==1.8 and by[b]['estimated_total']==1.44,by
    assert not any(x['chain_id']==d and x['estimated_total'] is not None for x in r['branches']),r
    assert all(x['total']==0 for x in r['branches']) and r['n']==0
    three=dict(item,qty=0.54,unit_count=3)
    r=engine.compare(c,[three]); assert next(x for x in r['branches'] if x['chain_id']==a)['estimated_total']==5.4
    server.update_cart(cart['id'],{'items':[dict(item,qty=0.2,unit_count=1,unit_grams=200)]})
    assert server.get_cart(cart['id'])['items'][0]['qty']==0.2
    kg={'key':keys[0],'name':'פלפל אדום','qty':0.2}
    server.update_cart(cart['id'],{'items':[kg]}); assert server.get_cart(cart['id'])['items']==[kg]
    r=engine.compare(c,[kg]); assert all(x['estimated_total'] is None for x in r['branches'])
    c.close()
print('produce quantities, persistence and isolated estimated totals OK')
