"""Real comparison/basket renderers with synthetic branch responses and no network.
Run with SAL_TEST_CHROMIUM=/usr/bin/chromium python tests/test_branch_comparison_browser.py.
Map rendering, routing and other unrelated modules are stubbed.
"""
import os
from pathlib import Path
from playwright.sync_api import sync_playwright

static = Path(__file__).resolve().parents[1] / 'app' / 'static'
js = (static / 'app.js').read_text(encoding='utf-8')
def part(a,b):
    return js[js.index(a):js.index(b,js.index(a))]

with sync_playwright() as p:
    exe=os.environ.get('SAL_TEST_CHROMIUM')
    browser=p.chromium.launch(**({'executable_path':exe} if exe else {}))
    page=browser.new_page(viewport={'width':1250,'height':850})
    errors=[]
    page.on('pageerror',lambda e:errors.append(str(e)))
    page.route('**/*', lambda r: r.abort())
    page.set_content('''<html dir="rtl"><body data-view="basket"><div style="width:320px"><p id="lc-sum"></p><p id="lc-label"></p><label class="switch"><input type="checkbox" id="all-branches"></label><div id="lc-stores"></div></div><div id="results"></div><ul id="drawer-items"></ul><div id="drawer-foot"></div><div id="drawer-empty"></div><input id="drawer-cart-name"><span id="cart-label"></span><span id="co-name"></span><span id="basket-count"></span><div id="cart-bar"><span id="cb-n"></span><span id="cb-txt"></span></div><div id="map-go"></div><div id="map-wrap" style="height:10px"></div></body></html>''')
    page.add_style_tag(path=str(static/'styles.css'))
    # about:blank disallows cookies; language-cookie persistence is not part of this renderer test.
    page.add_script_tag(content='\n'.join(line for line in (static/'i18n.js').read_text(encoding='utf-8').splitlines() if 'document.cookie =' not in line))
    page.add_script_tag(path=str(static/'produce-quantity.js'))
    page.add_script_tag(content=part('const $ =','async function api(')+part('const S =','const TRAVEL ='))
    page.add_script_tag(content='''
      const PERSONAL_PRIVATE=true, PH='', brText=(he,en)=>L()==='he'?he:en;
      const photo=()=>'', renderCartTabs=()=>{},refreshCards=()=>{},renderLcWay=()=>{},renderTrend=()=>{},renderSbs=()=>{},renderWayPlan=()=>{},drawPins=()=>{},drawDots=()=>{},renderMapInfo=()=>{},fillDrive=()=>{},clearBranchFocus=()=>{},haptic=()=>{},closeCart=()=>{},go=()=>{};
      const renderStoreCard=()=>{window.selectedMap=selStore()?.store_id;};
    ''')
    page.add_script_tag(content=part('function metaHTML(','let saving =')+part('const realCity =','// Drive times, kept')+part('function selStore()','const mins =')+part('function emptyState(','const realCity =')+part('function facts(','// ---------------------------------------------------------------- price history'))
    page.evaluate('''() => {
      S.cartsLoaded=true; S.allBranches=true; S.sel=null; S.prefs.home={lat:32.8,lon:35};
      S.cart.items=[{key:'a',name:'מוצר א',qty:1},{key:'b',name:'מוצר ב',qty:1}];
      const mk=(id,status,total,reason=null)=>({chain_id:'1',store_id:id,chain:'Shufersal',brand:id===1?'שופרסל דיל':id===2?'שופרסל שלי':'יש בשכונה',name:id===1?'שופרסל דיל חיפה מרכז':id===2?'שופרסל שלי חיפה-זיו':'יש בשכונה סניף ארוך מאוד מאוד מאוד מאוד '+id,distance_km:0.8,precision:'exact',total,covered:status==='full'?2:status==='partial'?1:0,complete:status==='full',estimated_total:null,priced_count:status==='full'?2:status==='partial'?1:0,total_count:2,comparison_status:status,reason,lines:status==='unavailable'?[]:[{key:'a',qty:1,status:'ok',price:total-2,full:total-2,cost:total-2},status==='full'?{key:'b',qty:1,status:'ok',price:2,full:2,cost:2}:{key:'b',qty:1,status:'missing'}]});
      const bs=[mk(1,'full',13),mk(2,'full',18),mk(3,'partial',7,'partial_prices'),mk(4,'partial',8,'partial_prices'),mk(5,'partial',9,'partial_prices'),mk(6,'unavailable',0,'stale'),mk(7,'unavailable',0,'no_data'),mk(8,'unavailable',0,'no_matching_prices'),mk(9,'unavailable',0,'unconfirmed')];
      S.result={n:2,items:[],chains:[{chain_id:'1',name:'Shufersal',in_store:{...bs[0],branches:[bs[0],bs[1]],branch_count:2}}],all_branches:bs,branches:[]};
      renderBasket(); renderResults();
    }''')
    rows=page.locator('#lc-stores .lc-store')
    assert rows.count()==9
    assert '9' in page.locator('#lc-label').inner_text()
    assert rows.nth(0).locator('.ls-name').inner_text().count('שופרסל')==1
    assert 'שופרסל' not in rows.nth(1).locator('.ls-location').inner_text()
    assert page.locator('#results .branch-tag-total').inner_text()=='₪13.00'
    rows.nth(1).click()
    assert rows.nth(1).get_attribute('aria-pressed')=='true'
    assert rows.nth(0).get_attribute('aria-pressed')=='false'
    assert page.locator('#results .branch-tag-total').inner_text()=='₪18.00'
    assert page.locator('#results .selected-branch-detail').get_attribute('data-selected-store')=='1:2'
    assert '₪16.00' in page.locator('#drawer-items').inner_text()
    assert '₪16.00' in page.locator('#results .winner-detail').inner_text()
    assert page.evaluate('window.selectedMap')==2
    assert rows.nth(0).locator('.ls-name em').count()==1 and rows.nth(1).locator('.ls-name em').count()==0
    rows.nth(2).click()
    assert '1 מתוך 2' in page.locator('#results .tag-sub').first.inner_text()
    assert 'אין מחיר מתאים' in page.locator('#results .winner-detail').inner_text()
    # The coverage segment has its own nonshrinking width, even for long names.
    assert rows.nth(2).locator('.ls-coverage').evaluate('(e)=>e.scrollWidth<=e.clientWidth+1')
    rows.nth(5).click()
    assert page.locator('#results .branch-tag-total').inner_text()=='—'
    assert 'אינם עדכניים' in page.locator('#results').inner_text()
    assert page.locator('#drawer-items .lc-price').all_text_contents()==['—','—']
    assert page.evaluate('window.selectedMap')==6
    # All branches still available when there are no rankable chains.
    page.evaluate('S.result.chains=[]; renderBasket(); renderResults()')
    assert rows.count()==9 and page.locator('#results .branch-tag-total').inner_text()=='—'
    assert not errors,errors
    browser.close()
print('branch comparison browser: all nine branches, selection, prices and coverage OK')
