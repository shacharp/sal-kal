"""Offline deterministic source extraction and failure handling (not live website acceptance)."""
import sys
import tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import credit_sources as c, personal, deal_terms

texts = {
    'shufersal_cal': 'הטבות למשלמים בכרטיס 5% הנחה קבועה על המותג הפרטי 10% הנחה קבועה על 10 מוצרים בשופרסל ו-Be',
    'carrefour_terms': 'צבירת מטבעות קרפור קניות מזכות בקרפור, יינות ביתן, מגה, שוק מהדרין, ביתן אונליין, קוויק וקרפור אונליין 3% מסכום הקנייה המזכה.',
    'rami_terms': 'כרטיס אשראי רמי לוי הטבות למחזיקי הכרטיס',
    'rami_issuer': 'SuperFly צבירת נקודות',
}
assert c.text_from_html('<div>5% הנחה<script>bad</script><h2>קבועה</h2><p>על המותג הפרטי</p></div>'.encode()) == '5% הנחה קבועה על המותג הפרטי'
assert [x['value'] for x in c.parse('shufersal_cal',texts['shufersal_cal'])] == [5,10]
assert c.parse('shufersal_cal',texts['shufersal_cal'].replace('5%', '7%'))[0]['value'] == 7
assert not c.parse('shufersal_cal','99% הנחה כלשהי')
assert all(x['kind']=='conflict' for x in c.parse('shufersal_cal',texts['shufersal_cal']+' ההנחה בתוקף מינואר 2018 עד ינואר 2020'))
assert not c.parse('shufersal_cal','5% הנחה קבועה על המותג הפרטי 7% הנחה קבועה על המותג הפרטי')
assert c.parse('carrefour_terms', texts['carrefour_terms'])[0]['kind'] == 'reward'
assert c.parse('rami_terms', texts['rami_terms'])[0]['value'] is None
with tempfile.TemporaryDirectory() as d:
    path=Path(d)/'cache.json'; now=200000
    calls=[]
    def fetch(url):
        calls.append(url)
        return texts[next(k for k, v in c.SOURCES.items() if v[2]==url)]
    assert c.refresh_due(path=path,fetcher=fetch,now=now)
    assert len(calls)==4 and all(s['status']=='ok' for s in c.public(c.read(path),now))
    c.refresh_due(path=path,fetcher=fetch,now=now+10); assert len(calls)==4
    c.refresh_due(path=path,fetcher=fetch,now=now+10,force=True); assert len(calls)==4
    sources=c.public(c.read(path),now)
    lines=[{'key':'a','status':'ok','cost':20,'shelf_name':'חלב שופרסל'},{'key':'b','status':'ok','cost':30,'shelf_name':'תנובה'}]
    benefits=c.for_basket(sources,'7290027600007',{'credit':True},lines,{},True)
    assert benefits[0]['possible_saving']==1 and benefits[0]['candidate_count']==1
    assert not c.for_basket(sources,'7290027600007',{'credit':False},lines,{},True)
    assert not c.for_basket(sources,'7290027600007',{'credit':True},lines,{},False)
    def broken(url): raise OSError('blocked')
    c.refresh_due(path=path,fetcher=broken,now=now+c.DAY+1)
    assert all(s['status']=='error' and not s['offers'] for s in c.public(c.read(path),now+c.DAY+1))
    assert all(s['status']=='stale' for s in c.public({k:{'status':'ok','checked':now} for k in c.SOURCES},now+c.DAY+c.RETRY+1))
    c.refresh_due(path=path,fetcher=lambda url:'new unknown layout',now=now+c.DAY+c.RETRY+2)
    assert all(s['status']=='unrecognised' and not s['offers'] for s in c.public(c.read(path),now+c.DAY+c.RETRY+2))
pr={'club_only':1,'club_ids':'2','description':'חלב ב 7 למחזיקי כרטיס אשראי שופרסל','min_qty':1,'discounted_price':7}
profile={'credit':True,'club':False,'credit_ids':[]}
q=personal.eligible_promo(pr,profile,'7290027600007')
assert q['credit_eligible'] and deal_terms.promo_terms(q['description'],1,7,None,club=True,price=10)==('unit',7)
assert personal.eligible_promo(pr,profile,'7290058140886') is None
assert personal.eligible_promo(pr,{'credit':False},'7290027600007') is None
assert personal.eligible_promo({**pr,'club_ids':'2,3'},profile,'7290027600007') is None
q=personal.eligible_promo({**pr,'description':pr['description']+' בקופון אישי'},profile,'7290027600007')
assert deal_terms.promo_terms(q['description'],1,7,None,club=True,price=10) is None
print('ok public credit sources')
