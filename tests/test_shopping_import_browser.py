"""Browser integration of the real import dialog and JS with a synthetic local API.
Run: SAL_TEST_CHROMIUM=/usr/bin/chromium python tests/test_shopping_import_browser.py
No real catalogue, network, or personal data is used.
"""
import os
from pathlib import Path
from playwright.sync_api import sync_playwright

static = Path(__file__).resolve().parents[1] / 'app' / 'static'
html = (static / 'index.html').read_text(encoding='utf-8')
entry = html[html.index('<div class="import-entry"'):html.index('<p class="lc-sum"')]
dialog = html[html.index('<dialog id="shopping-import"'):html.index('<dialog id="local-watch"')]
with sync_playwright() as p:
    exe = os.environ.get('SAL_TEST_CHROMIUM')
    browser = p.chromium.launch(**({'executable_path': exe} if exe else {}))
    page = browser.new_page(viewport={'width': 1250, 'height': 900})
    errors = []
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.on('dialog', lambda d: d.accept())
    page.route('**/*', lambda route: route.abort())
    page.set_content('<body data-local-personal="1">' + entry + dialog + '</body>')
    def bootstrap():
        page.add_style_tag(path=str(static / 'styles.css'))
        page.add_script_tag(content=r'''
          const $=s=>document.querySelector(s), esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
          const S={cart:{id:1,name:'Test',items:[]},cartsLoaded:true,meta:{}};
          const mem=new Map(window.seedStorage||[]),local={get:k=>mem.get(k),set:(k,v)=>mem.set(k,v)};
          const flushCartSave=async()=>{}, openSheet=d=>d.showModal(),closeSheet=d=>d.close(),toast=()=>{},renderBasket=()=>{},loadCarts=()=>{},compareNow=()=>{};
          const calls=[]; let fail=false;
          const api=async(path,opts={})=>{
            calls.push({path,opts});
            if(path.startsWith('/api/search?')) {
              const q=new URL(path,'http://localhost').searchParams.get('q');
              if(q.includes('חסה'))return [{key:'7296073413233',name:'חסה עגולה',quantity:'200',unit:'גרם',is_weighted:0}];
              if(q.includes('בצל'))return [{key:'123:45',code:'45',name:'בצל לבן',is_weighted:1}];
              if(q.includes('בקר'))return [{key:'beef1',name:'בקר טחון גדול',quantity:'1.00',unit:'קילוגרם',is_weighted:0},{key:'beef2',name:'בקר טחון קטן',quantity:'500.00',unit:'גרם',is_weighted:0},{key:'beef3',name:'בקר טחון מעדניה',is_weighted:1},{key:'beef4',name:'בקר טחון אריזה לא ידועה',is_weighted:0}];
              if(q.includes('קמח'))return [{key:'11111111',name:'קמח לבן סוגת 1 קג',is_weighted:0},{key:'22222222',name:'קמח לבן רמי 1 קג',is_weighted:0},{key:'123:45',name:'קמח במשקל',is_weighted:1}];
              if(q.includes('חמאה')||q==='12345678')return [{key:'12345678',code:'12345678',name:'חמאה 200 גרם',is_weighted:0}];
              return [];
            }
            if(fail)throw Error('test failure');
            return {id:1,name:opts.body.name,items:JSON.parse(JSON.stringify(opts.body.items))};
          };
        ''')
        for f in ('produce-quantity.js', 'shopping-import-parser.js', 'shopping-import.js'):
            page.add_script_tag(path=str(static / f))
    bootstrap()
    page.locator('#import-open').click()
    page.locator('#import-text').fill('Shopping List\n@@@ירקות@@@\nבצל לבן ×3\nחמאה 200ג x2\nלא ידוע <img src=x onerror=alert(1)>')
    page.locator('#import-parse').click()
    rows = page.locator('.import-row')
    assert rows.count() == 3
    assert page.locator('.import-original img').count() == 0
    assert page.locator('.import-editor:visible').count() == 0
    assert page.locator('#import-commit').is_disabled()
    rows.nth(0).locator('[data-import-action=toggle]').click()
    rows.nth(0).locator('[data-field=matchMode]').select_option('single')
    rows.nth(0).locator('select[data-field=hit] option[value="123:45"]').wait_for(state='attached')
    rows.nth(0).locator('select[data-field=hit]').select_option('123:45')
    assert rows.nth(0).locator('[data-field=grams]').input_value() == '150'
    rows.nth(0).locator('[data-field=grams]').fill('160')
    rows.nth(1).locator('[data-import-action=toggle]').click()
    assert page.locator('.import-editor:visible').count() == 1
    rows.nth(1).locator('select[data-field=hit] option[value="12345678"]').wait_for(state='attached')
    rows.nth(1).locator('select[data-field=hit]').select_option('12345678')
    assert rows.nth(1).locator('[data-field=amount]').input_value() == '2'
    # Missing match must explain the blocker, not silently disable save.
    page.wait_for_function("document.querySelectorAll('.import-status')[2].textContent.includes('לא נמצאו')")
    assert page.locator('#import-commit').is_disabled()
    rows.nth(0).locator('[data-import-action=toggle]').click()
    rows.nth(0).locator('[data-field=grams]').fill('0')
    assert '2 דורשים טיפול' in page.locator('#import-ready').inner_text()
    assert rows.nth(0).locator('.import-validation-state.import-needs-fix').is_visible()
    assert 'משקל ליחידה' in page.locator('#import-blocker-list').text_content()
    assert 'לא נמצאו מוצרים' in page.locator('#import-blocker-list').text_content()
    assert page.evaluate('S.cart.items.length') == 0
    page.locator('#import-jump').click()
    assert rows.nth(0).locator('[data-field=grams]').evaluate('(e)=>document.activeElement===e')
    rows.nth(0).locator('[data-field=grams]').fill('160')
    assert '1 דורשים טיפול' in page.locator('#import-ready').inner_text()
    rows.nth(0).locator('[data-import-action=next]').click()
    assert rows.nth(2).locator('.import-editor').is_visible()
    assert page.locator('.import-editor:visible').count()==1
    page.locator('#import-skip-blocked').click()
    assert not rows.nth(2).locator('[data-field=enabled]').is_checked()
    assert '2 פריטים מוכנים' in page.locator('#import-ready').inner_text()
    assert page.locator('#import-remember').is_checked()
    page.evaluate('fail=true')
    page.locator('#import-commit').click()
    page.wait_for_function("document.querySelector('#import-message').textContent.includes('נכשלה')")
    assert page.evaluate('S.cart.items.length') == 0
    page.evaluate('fail=false')
    page.locator('#import-commit').click()
    page.locator('#shopping-import').wait_for(state='hidden')
    items = page.evaluate('S.cart.items')
    assert items[0]['qty'] == .48 and items[0]['unit_count'] == 3 and items[0]['unit_grams'] == 160, items
    assert items[1]['qty'] == 2 and 'unit_count' not in items[1], items
    # Remembered selection is still reviewed. Duplicate cannot be silently added.
    page.locator('#import-open').click()
    page.locator('#import-text').fill('חמאה 200ג x2')
    page.locator('#import-parse').click()
    page.wait_for_function("document.querySelector('[data-field=hit]').value==='12345678'")
    assert page.locator('#import-commit').is_disabled()
    assert 'כפול' in page.locator('#import-blocker-list').text_content()
    page.locator('.import-options').locator('..').locator('summary').click()
    page.locator('#import-merge').check()
    page.locator('#import-commit').click()
    page.locator('#shopping-import').wait_for(state='hidden')
    assert page.evaluate('S.cart.items[1].qty') == 4
    # Replacing the cart only after explicit confirmation.
    page.locator('#import-open').click()
    page.locator('#import-text').fill('חמאה 200ג x2')
    page.locator('#import-parse').click()
    page.wait_for_function("document.querySelector('[data-field=hit]').value==='12345678'")
    page.locator('.import-options').locator('..').evaluate('(e)=>e.open=true')
    page.locator('#import-replace').check()
    page.locator('#import-commit').click()
    page.locator('#shopping-import').wait_for(state='hidden')
    assert page.evaluate('S.cart.items.length') == 1 and page.evaluate('S.cart.items[0].qty') == 2
    # Generic requirement: clear blocker, explicit candidate approval, reject mixed units.
    page.locator('#import-open').click()
    page.locator('#import-text').fill('קמח לבן x2')
    page.locator('#import-parse').click()
    row=page.locator('.import-row').first
    row.locator('[data-import-action=toggle]').click()
    assert row.locator('[data-field=matchMode]').input_value()=='group'
    row.locator('[data-field=candidate][value="11111111"]').wait_for()
    assert page.locator('#import-commit').is_disabled()
    assert 'סמן לפחות מוצר' in page.locator('#import-blocker-list').text_content()
    row.locator('[data-field=filter]').fill('סוגת')
    assert row.locator('.import-candidate:visible').count()==1
    row.locator('[data-field=candidate][value="11111111"]').check()
    row.locator('[data-field=filter]').fill('רמי')
    assert row.locator('.import-candidate:visible').count()==2
    row.locator('[data-field=filter]').fill('')
    row.locator('[data-field=candidate][value="11111111"]').check()
    row.locator('[data-field=candidate][value="22222222"]').check()
    row.locator('[data-field=candidate][value="123:45"]').check()
    assert 'יחידת מידה שונה' in row.locator('.import-validation-state').inner_text()
    row.locator('[data-field=candidate][value="123:45"]').uncheck()
    assert 'אשר שכל החלופות' in row.locator('.import-validation-state').inner_text()
    row.locator('[data-field=equivalent]').check()
    assert 'מוכן: 2 חלופות' in row.locator('.import-validation-state').inner_text()
    assert page.locator('#import-remember').is_checked()
    page.locator('.import-options').locator('..').evaluate('(e)=>e.open=true')
    page.locator('#import-replace').check()
    page.locator('#import-commit').click()
    page.locator('#shopping-import').wait_for(state='hidden')
    assert page.evaluate('S.cart.items[0].candidate_keys')==['11111111','22222222']
    page.locator('#import-open').click()
    page.locator('#import-text').fill('קמח לבן x3')
    page.locator('#import-parse').click()
    page.wait_for_function("document.querySelector('.import-status').textContent.includes('חלופות שאישרת בעבר')")
    assert row.locator('[data-field=candidate][value="11111111"]').is_checked()
    assert row.locator('[data-field=equivalent]').is_checked()
    assert row.locator('[data-field=amount]').input_value()=='3'
    assert page.locator('#import-commit').is_disabled() # overlap with existing cart
    page.locator('.import-options').locator('..').evaluate('(e)=>e.open=true')
    page.locator('#import-replace').check()
    assert page.locator('#import-commit').is_enabled()
    row.locator('[data-import-action=toggle]').click()
    row.locator('[data-field=candidate][value="22222222"]').uncheck()
    assert row.locator('[data-field=equivalent]').is_checked()
    row.locator('[data-field=query]').fill('לא ידוע')
    row.locator('[data-import-action=search]').click()
    page.wait_for_function("document.querySelector('.import-status').textContent.includes('לא נמצאו הצעות נוספות')")
    assert row.locator('[data-field=candidate][value=\"11111111\"]').is_checked()
    assert page.locator('#import-commit').is_enabled()
    # A sole result is preselected but never remembered or imported until approved.
    page.locator('#import-discard').click()
    page.locator('#import-close').click()
    page.evaluate('S.cart.items=[];mem.clear()')
    def start_import(raw):
        page.locator('#import-open').click()
        page.locator('#import-text').fill(raw)
        page.locator('#import-parse').click()
        page.wait_for_function("!document.querySelector('.import-status').textContent.includes('מחפש בקטלוג') && !document.querySelector('.import-validation-state').textContent.includes('מחפש')")
    start_import('חסה עגולה x1')
    row=page.locator('.import-row').first
    row.locator('[data-import-action=toggle]').click()
    assert row.locator('[data-field=candidate]').is_checked()
    assert not row.locator('[data-field=equivalent]').is_visible()
    assert page.locator('#import-commit').is_disabled()
    assert row.locator('[data-import-action=next]').is_enabled()
    assert 'הצעה יחידה' in row.locator('.import-validation').inner_text()
    assert page.locator('#import-remember').is_visible()
    assert page.evaluate("!mem.has('sal-shopping-import-matches-v1')")
    row.locator('[data-field=candidate]').uncheck()
    assert row.locator('[data-field=equivalent]').is_disabled()
    assert row.locator('[data-import-action=next]').is_disabled()
    assert 'סמן לפחות מוצר' in row.locator('.import-validation').inner_text()
    row.locator('[data-field=candidate]').check()
    assert row.locator('[data-import-action=next]').is_enabled()
    row.locator('[data-import-action=next]').click()
    assert 'נשמר לייבואים הבאים' in row.locator('.import-compact-summary').inner_text()
    assert page.evaluate('S.cart.items.length')==0
    page.locator('#import-discard').click()
    page.locator('#import-close').click()
    start_import('חסה עגולה x3')
    assert row.locator('[data-field=candidate]').is_checked()
    assert row.locator('[data-field=amount]').input_value()=='3'
    assert page.locator('#import-commit').is_enabled()
    page.locator('#import-discard').click()
    page.locator('#import-close').click()
    # Confirm multiple alternatives, then edit the remembered set without saving the cart.
    start_import('קמח לבן x2')
    row.locator('[data-import-action=toggle]').click()
    row.locator('[data-field=candidate][value="11111111"]').check()
    row.locator('[data-field=candidate][value="22222222"]').check()
    row.locator('[data-field=equivalent]').check()
    row.locator('[data-import-action=next]').click()
    page.locator('#import-discard').click()
    page.locator('#import-close').click()
    start_import('קמח לבן x5')
    assert row.locator('[data-field=candidate][value="22222222"]').is_checked()
    assert page.locator('#import-commit').is_enabled()
    row.locator('[data-import-action=toggle]').click()
    row.locator('[data-field=candidate][value="22222222"]').uncheck()
    row.locator('[data-import-action=next]').click()
    page.locator('#import-discard').click()
    page.locator('#import-close').click()
    start_import('קמח לבן x1')
    assert row.locator('[data-field=candidate][value="11111111"]').is_checked()
    assert not row.locator('[data-field=candidate][value="22222222"]').is_checked()
    page.locator('#import-discard').click()
    page.locator('#import-close').click()
    # Opt out before approval; reopening does not treat it as a remembered match.
    start_import('חמאה 200ג x2')
    page.locator('#import-remember').uncheck()
    row.locator('[data-import-action=toggle]').click()
    row.locator('[data-import-action=next]').click()
    assert 'הנוכחי בלבד' in page.locator('#import-message').inner_text()
    page.locator('#import-discard').click()
    page.locator('#import-close').click()
    start_import('חמאה 200ג x3')
    assert page.locator('#import-commit').is_disabled()
    assert 'הצעה יחידה' in row.locator('.import-validation-state').inner_text()
    assert page.evaluate('S.cart.items.length')==0
    page.locator('#import-discard').click()
    page.locator('#import-close').click()
    start_import('בקר טחון 500ג')
    row.locator('[data-import-action=toggle]').click()
    assert row.locator('[data-field=massMode]').input_value()=='mass'
    assert row.locator('[data-field=targetKg]').input_value()=='0.5'
    row.locator('[data-field=candidate][value="beef1"]').check()
    row.locator('[data-field=candidate][value="beef2"]').check()
    row.locator('[data-field=candidate][value="beef3"]').check()
    assert 'עודף 500 גרם' in row.locator('[data-plan-key="beef1"]').inner_text()
    assert '1 אריזות' in row.locator('[data-plan-key="beef2"]').inner_text()
    row.locator('[data-field=targetKg]').fill('1')
    assert '2 אריזות' in row.locator('[data-plan-key="beef2"]').inner_text()
    row.locator('[data-field=candidate][value="beef4"]').check()
    assert row.locator('[data-import-action=next]').is_disabled()
    assert 'משקל אריזה' in row.locator('.import-validation').inner_text()
    row.locator('[data-field=packGrams][data-key="beef4"]').fill('250')
    assert '4 אריזות' in row.locator('[data-plan-key="beef4"]').inner_text()
    row.locator('[data-field=candidate][value="beef4"]').uncheck()
    row.locator('[data-field=equivalent]').check()
    row.locator('[data-field=packCount][data-key="beef2"]').fill('1')
    assert row.locator('[data-import-action=next]').is_disabled()
    assert 'לכסות' in row.locator('.import-validation').inner_text()
    row.locator('[data-field=packCount][data-key="beef2"]').fill('3')
    assert 'עודף 500 גרם' in row.locator('[data-plan-key="beef2"]').inner_text()
    assert row.locator('[data-import-action=next]').is_enabled()
    row.locator('[data-import-action=next]').click()
    assert page.locator('#import-commit').is_enabled()
    page.locator('#import-commit').click()
    page.locator('#shopping-import').wait_for(state='hidden')
    item=page.evaluate('S.cart.items[0]')
    assert item['qty']==1 and item['candidate_plan']=={'beef1':{'grams':1000},'beef2':{'grams':500,'packs':3},'beef3':{'grams':0}},item
    page.evaluate('S.cart.items=[]')
    start_import('בקר טחון 500ג')
    assert row.locator('[data-field=targetKg]').input_value()=='1'
    assert row.locator('[data-field=candidate][value="beef2"]').is_checked()
    assert row.locator('[data-field=packCount][data-key="beef2"]').input_value()==''
    assert page.locator('#import-commit').is_enabled()
    page.locator('#import-discard').click()
    page.locator('#import-close').click()
    # Closing a draft before parsing, and resuming the exact review state.
    page.locator('#import-open').click()
    page.locator('#import-text').fill('בקר טחון 500ג\nחמאה 200ג x2')
    page.locator('#import-close').click()
    page.locator('#import-open').click()
    assert page.locator('#import-text').input_value() == 'בקר טחון 500ג\nחמאה 200ג x2'
    page.locator('#import-parse').click()
    page.wait_for_function("!document.querySelector('#import-summary').textContent.includes('בחיפוש')")
    row=page.locator('.import-row').first
    row.locator('[data-import-action=toggle]').click()
    row.locator('[data-field=targetKg]').fill('1.5')
    row.locator('[data-field=packCount][data-key="beef2"]').fill('4')
    page.locator('#import-remember').uncheck()
    row.locator('[data-field=filter]').fill('קטן')
    page.locator('#shopping-import').evaluate('(d)=>d.close()')
    page.locator('#import-open').click()
    assert row.locator('.import-editor').is_visible()
    assert row.locator('[data-field=targetKg]').input_value()=='1.5'
    assert row.locator('[data-field=packCount][data-key="beef2"]').input_value()=='4'
    assert row.locator('[data-field=filter]').input_value()=='קטן'
    assert row.locator('[data-field=candidate][value="beef2"]').is_checked()
    assert not page.locator('#import-remember').is_checked()
    assert page.locator('#import-commit').is_disabled()
    assert page.evaluate("JSON.parse(mem.get('sal-shopping-import-draft-v1')).rows[0].packOverrides.some(x=>x[0]==='beef2'&&x[1]==='4')")
    # Recreate the application in a fresh page from the serialized local storage.
    stored=page.evaluate('[...mem]')
    page.close()
    page=browser.new_page(viewport={'width':1250,'height':900})
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.on('dialog', lambda d: d.accept())
    page.route('**/*', lambda route: route.abort())
    page.set_content('<body data-local-personal="1">' + entry + dialog + '</body>')
    page.evaluate('(stored)=>window.seedStorage=stored',stored)
    bootstrap()
    row=page.locator('.import-row').first
    assert 'טיוטה' in page.locator('#import-open').inner_text()
    page.locator('#import-open').click()
    assert row.locator('.import-editor').is_visible()
    assert row.locator('[data-field=targetKg]').input_value()=='1.5'
    assert row.locator('[data-field=packCount][data-key="beef2"]').input_value()=='4'
    assert not page.locator('#import-remember').is_checked()
    page.locator('#import-discard').click()
    assert page.locator('#import-text').input_value()==''
    assert page.evaluate("JSON.parse(mem.get('sal-shopping-import-draft-v1'))===null")
    page.locator('#import-close').click()
    # Failed save retains the draft; successful save clears it.
    page.evaluate('S.cart.items=[]')
    start_import('חמאה 200ג x2')
    row=page.locator('.import-row').first
    row.locator('[data-import-action=toggle]').click()
    row.locator('[data-import-action=next]').click()
    page.evaluate('fail=true')
    page.locator('#import-commit').click()
    page.wait_for_function("document.querySelector('#import-message').textContent.includes('נכשלה')")
    page.locator('#import-close').click()
    page.locator('#import-open').click()
    assert page.locator('#import-commit').is_enabled()
    page.evaluate('fail=false')
    page.locator('#import-commit').click()
    page.locator('#shopping-import').wait_for(state='hidden')
    assert page.evaluate("JSON.parse(mem.get('sal-shopping-import-draft-v1'))===null")
    assert not errors, errors
    assert page.evaluate("calls.every(c=>c.path.startsWith('/api/search?')||c.path==='/api/carts/1')")
    browser.close()
print('shopping import browser (synthetic local API) OK')
