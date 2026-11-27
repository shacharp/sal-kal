"""Run directly; all examples synthetic, no external services or private data."""
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app import personal, deal_terms

A='7290027600007'; B='7290058140886'; NOW=202611271200
raw={A:{'club':True,'credit':True,'credit_ids':['2'], 'rules':[
    {'kind':'pct','value':10,'minimum':80,'cap':15,'stack':'unknown','channel':'store','until':'2026-12-01'},
    {'kind':'fixed','value':5,'minimum':80,'stack':'yes','channel':'store'}]}}
p=personal.clean(raw)
assert personal.profile({'personal':p},A)['club']
assert not personal.profile({'personal':p,'club':True},B)['club']
assert personal.profile({'club':True},B)['club']  # legacy
pr={'club_only':1,'club_ids':'1','description':'מועדון חלב ב 8'}
assert personal.eligible_promo(pr,p[A])
assert personal.eligible_promo(pr,personal.profile({'personal':p},B)) is None
credit={'club_only':1,'club_ids':'2','description':'חלב ב 7 למחזיקי כרטיס אשראי','min_qty':1,'discounted_price':7}
q=personal.eligible_promo(credit,p[A]); assert q['credit_eligible'] and q['original_description']==credit['description']
assert deal_terms.promo_terms(q['description'],1,7,None,club=True,price=10)==('unit',7)
assert personal.eligible_promo({**credit,'club_ids':'3'},p[A]) is None
assert personal.eligible_promo({**credit,'club_ids':'?'},p[A]) is None
assert personal.eligible_promo({**credit,'club_ids':'2,3'},p[A]) is None
assert personal.eligible_promo({**credit,'club_ids':None},p[A]) is None
q=personal.eligible_promo({**credit,'description':credit['description']+' בקופון אישי'},p[A]); assert deal_terms.promo_terms(q['description'],1,7,None,club=True,price=10) is None
benefit=lambda total,lines,channel='store',now=NOW,complete=True: personal.basket_benefit(total,lines,p[A],channel,now,complete)
assert benefit(100,[{'promo':{}}])['personal_discount']==10 # no selected promo, unknown stacking irrelevant
x=benefit(100,[{'promo':{'id':'x'}}]); assert x['personal_discount']==5 and x['possible_extra_saving']==5,x
assert benefit(79,[])['personal_discount']==0
assert benefit(200,[])['personal_discount']==15
assert benefit(100,[],channel='delivery')['personal_discount']==0
assert benefit(100,[],now=202612021200)['personal_discount']==5
assert benefit(100,[],complete=False)['personal_discount']==0
assert benefit(100,[{'promo':{'id':'x'},'stack_forbidden':True}])['personal_discount']==0
for bad in [float('nan'), float('inf'), -1, 101]:
    try: personal.clean({A:{'credit':True,'rules':[{'kind':'pct','value':bad,'stack':'yes','channel':'both'}]}})
    except ValueError: pass
    else: raise AssertionError(bad)
pr1={'promo_id':'1','description':'חלב ב 8','terms':('unit',8)}
pr2={'promo_id':'2','description':'10% הנחה','terms':('pct',10)}
stack=lambda profile,promos=[pr1,pr2],fresh=True:personal.product_stack(10,2,promos,profile,16,lambda p:p['terms'],lambda p:p.get('cap'),fresh)
x=stack({}); assert x[0] is None and x[1]==1.6 and x[2][0]['cost']==14.4,x
x=stack({'stack_pairs':[['1','2']]}); assert x[0][0]==14.4 and x[1]==0,x
assert stack({'stack_pairs':[['1','2']]},fresh=False)==(None,0,[])
assert stack({'stack_pairs':[['1','2']]},[pr1,{**pr2,'description':'10% הנחה ללא כפל'}])==(None,0,[])
assert stack({'stack_pairs':[['1','2']]},[pr1,{**pr2,'cap':1}])==(None,0,[])
print('ok personal unit tests')
