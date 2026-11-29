"""Local synthetic tests for explicit, shopper-approved interchangeable products."""
import os, sys, tempfile, time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
with tempfile.TemporaryDirectory() as tmp:
    os.environ.update(SAL_LOCAL='1',BASKET_DB=str(Path(tmp)/'basket.db'), BASKET_USER_DB=str(Path(tmp)/'user.db'))
    from app import db, engine, server
    from fastapi import HTTPException
    from unittest.mock import patch
    c=db.connect(); server.con=lambda:c; server._user.set(server.auth.user_row(c,1))
    now=int(time.strftime('%Y%m%d%H%M'))
    A,B,C='7290027600007','7290058140886','7290055700007'
    def ean(body): return body+str((-sum(int(d)*(3 if i%2 else 1) for i,d in enumerate(body)))%10)
    k1,k2,k3=[ean('72912345678'+str(i)) for i in range(1,4)]
    v1,v2=f'{A}:123',f'{B}:456'
    for cid in (A,B,C):
        c.execute('INSERT INTO chains(chain_id,name_he) VALUES(?,?)',(cid,cid))
        c.execute('INSERT INTO stores(chain_id,store_id,name,store_type,price_full_ts,promo_full_ts,last_price_ts) VALUES(?,?,?,?,?,?,?)',(cid,1,'Shop',1,now,now,now))
    for k,name,scope,weighted in [(k1,'קמח לבן א 1 קג','global',0),(k2,'קמח לבן ב 1 קג','global',0),(k3,'קמח תופח 1 קג','global',0),(v1,'פלפל אדום','chain',1),(v2,'פלפל אדום','chain',1)]:
        c.execute('INSERT INTO products(key,code,name,scope,store_count,chain_count,norm,is_weighted) VALUES(?,?,?,?,?,?,?,?)',(k,k.split(':')[-1],name,scope,1,1,name,weighted))
    for cid,k,p in [(A,k1,6),(A,k2,7),(A,k3,1),(B,k2,4),(C,k3,1),(A,v1,10),(B,v2,8)]:
        c.execute('INSERT INTO prices VALUES(?,?,?,?,?)',(k,cid,1,p,now))
        if ':' not in k:
            name=c.execute('SELECT name FROM products WHERE key=?',(k,)).fetchone()[0]
            c.execute('INSERT INTO item_names VALUES(?,?,?,?)',(k,cid,name,now))
    c.execute('INSERT INTO products_fts(key,name,manufacturer,code) SELECT key,name,manufacturer,code FROM products'); c.commit()
    group={'key':k1,'name':'קמח לבן','qty':2,'candidate_keys':[k1,k2]}
    veg={'key':v1,'name':'פלפל אדום','qty':.18,'unit_count':1,'unit_grams':180,'candidate_keys':[v1,v2]}
    assert len(server.search('פלפל אדום',all_codes=True))==2
    r=engine.compare(c,[group]); assert r['n']==1
    by={x['chain_id']:x['in_store'] for x in r['chains']}
    assert by[A]['total']==12 and by[A]['lines'][0]['selected_key']==k1,by
    assert by[B]['total']==8 and by[B]['lines'][0]['selected_key']==k2,by
    assert C not in by,by # not a permitted alternative
    r=engine.compare(c,[group,veg]); by={x['chain_id']:x for x in r['branches']}
    assert by[A]['estimated_total']==13.8 and by[B]['estimated_total']==9.44,by
    r=engine.compare(c,[veg]); assert r['n']==0
    assert {x['chain_id']:x['estimated_total'] for x in r['branches']}=={A:1.8,B:1.44}
    with patch.object(server,'want_photos'):
        cart=server.create_cart({'name':'Synthetic','items':[group,veg]})
    assert cart['items']==[group,veg],cart
    other=db.connect(); assert engine.cart_items(other,cart['id'])==[group,veg];other.close()
    for invalid in [[group,{'key':k2,'qty':1}],[dict(group,candidate_keys=[k1,v1])],[dict(group,candidate_keys=[k2])]]:
        try: server.update_cart(cart['id'],{'items':invalid})
        except HTTPException as e: assert e.status_code==422
        else: raise AssertionError('invalid group was accepted')
    assert server.get_cart(cart['id'])['items']==[group,veg]
    # RC13: 1 kg = one 1kg pack or two 500g packs; evaluate promotions at the actual pack count.
    from app import candidate_quantity as cq
    assert cq.purchase(1, {'grams':500})==(2,1000)
    assert cq.purchase(.5, {'grams':1000})==(1,1000)
    assert cq.purchase(.5, {'grams':0})==(.5,500)
    c.execute("UPDATE products SET quantity='1000',unit='גרם' WHERE key=?", (k1,))
    c.execute("UPDATE products SET quantity='500',unit='גרם' WHERE key=?", (k2,))
    c.execute('UPDATE prices SET price=10 WHERE key=? AND chain_id=?',(k1,A))
    c.execute('UPDATE prices SET price=6 WHERE key=?',(k2,))
    plan=dict(group,qty=1,candidate_plan={k1:{'grams':1000},k2:{'grams':500}})
    r=engine.compare(c,[plan]); by={x['chain_id']:x['in_store'] for x in r['chains']}
    assert by[A]['total']==10 and by[A]['lines'][0]['selected_qty']==1,by
    assert by[B]['total']==12 and by[B]['lines'][0]['selected_qty']==2,by
    assert r['items'][0]['candidate_group'] and r['items'][0]['name']==group['name']
    c.execute("INSERT INTO promos(chain_id,store_id,promo_id,description,min_qty,discounted_price,club_only,ts,club_ids) VALUES(?,?,?,?,?,?,?,?,?)",(A,1,'mass-promo','קמח 2 ב 8',2,8,0,now,'0'))
    c.execute('INSERT INTO promo_items VALUES(?,?,?,?,?)',(k2,A,1,'mass-promo',now)); c.commit()
    r=engine.compare(c,[plan]); by={x['chain_id']:x['in_store'] for x in r['chains']}
    line=by[A]['lines'][0]; assert by[A]['total']==8 and line['selected_key']==k2 and line['selected_qty']==2 and line['promo'],line
    half=dict(plan,qty=.5); r=engine.compare(c,[half]); by={x['chain_id']:x['in_store'] for x in r['chains']}
    assert by[A]['total']==6 and by[A]['lines'][0]['selected_qty']==1,by
    excess=dict(plan,qty=.5,candidate_keys=[k1],candidate_plan={k1:{'grams':1000}})
    line=engine.compare(c,[excess])['chains'][0]['in_store']['lines'][0]; assert line['excess_grams']==500 and line['full']==10,line
    manual=dict(plan,candidate_plan={k1:{'grams':1000,'packs':2},k2:{'grams':500,'packs':3}})
    with patch.object(server,'want_photos'):
        cart13=server.create_cart({'name':'Mass plan','items':[manual]})
    other=db.connect(); assert engine.cart_items(other,cart13['id'])==[manual];other.close()
    mixed=dict(plan,candidate_keys=[k1,v1],candidate_plan={k1:{'grams':1000},v1:{'grams':0}})
    server._validate_candidates(c,server._items([mixed],400))
    r=engine.compare(c,[mixed]); assert r['n']==0 and r['branches'][0]['estimated_total']==10,r
    for invalid in [dict(plan,qty=0),dict(plan,qty=float('nan')),dict(plan,qty=.0001),dict(plan,candidate_plan={k1:{'grams':1000}}),dict(plan,candidate_plan={k1:{'grams':1000},k2:{'grams':500,'packs':1}}),dict(plan,candidate_plan={k1:{'grams':1000},k2:{'grams':0}}),dict(plan,candidate_plan={k1:{'grams':1000},k2:{'grams':500,'packs':1.5}}),dict(plan,unit_count=1,unit_grams=1000)]:
        try: server.update_cart(cart13['id'],{'items':[invalid]})
        except HTTPException as e: assert e.status_code==422,e
        else: raise AssertionError('invalid mass plan accepted: '+str(invalid))
    assert server.get_cart(cart13['id'])['items']==[manual]
    c.execute('DELETE FROM promo_items WHERE promo_id=?',('mass-promo',));c.execute('DELETE FROM promos WHERE promo_id=?',('mass-promo',))
    c.execute('UPDATE prices SET price=6 WHERE key=? AND chain_id=?',(k1,A));c.execute('UPDATE prices SET price=7 WHERE key=? AND chain_id=?',(k2,A));c.execute('UPDATE prices SET price=4 WHERE key=? AND chain_id=?',(k2,B));c.commit()
    c.execute('INSERT INTO price_flags VALUES(?,?,1,4)',(k2,B)); c.commit()
    r=engine.compare(c,[group]); by={x['chain_id']:x['in_store'] for x in r['chains']}
    assert by[B]['lines'][0]['status']=='missing' and not by[B]['complete'],by
    c.close()
print('approved candidate groups, persistence, per-store selection and trust checks OK')
