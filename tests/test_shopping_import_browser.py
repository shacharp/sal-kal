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
    page.add_style_tag(path=str(static / 'styles.css'))
    page.add_script_tag(content=r'''
      const $=s=>document.querySelector(s), esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
      const S={cart:{id:1,name:'Test',items:[]},cartsLoaded:true,meta:{}};
      const mem=new Map(),local={get:k=>mem.get(k),set:(k,v)=>mem.set(k,v)};
      const flushCartSave=async()=>{}, openSheet=d=>d.showModal(),closeSheet=d=>d.close(),toast=()=>{},renderBasket=()=>{},loadCarts=()=>{},compareNow=()=>{};
      const calls=[]; let fail=false;
      const api=async(path,opts={})=>{
        calls.push({path,opts});
        if(path.startsWith('/api/search?')) {
          const q=new URL(path,'http://localhost').searchParams.get('q');
          if(q.includes('בצל'))return [{key:'123:45',code:'45',name:'בצל לבן',is_weighted:1}];
          if(q.includes('קמח'))return [{key:'11111111',name:'קמח לבן א 1 קג',is_weighted:0},{key:'22222222',name:'קמח לבן ב 1 קג',is_weighted:0},{key:'123:45',name:'קמח במשקל',is_weighted:1}];
          if(q.includes('חמאה')||q==='12345678')return [{key:'12345678',code:'12345678',name:'חמאה 200 גרם',is_weighted:0}];
          return [];
        }
        if(fail)throw Error('test failure');
        return {id:1,name:opts.body.name,items:JSON.parse(JSON.stringify(opts.body.items))};
      };
    ''')
    for f in ('produce-quantity.js', 'shopping-import-parser.js', 'shopping-import.js'):
        page.add_script_tag(path=str(static / f))
    page.locator('#import-open').click()
    page.locator('#import-text').fill('Shopping List\n@@@ירקות@@@\nבצל לבן ×3\nחמאה 200ג x2\nלא ידוע <img src=x onerror=alert(1)>')
    page.locator('#import-parse').click()
    rows = page.locator('.import-row')
    assert rows.count() == 3
    assert page.locator('.import-original img').count() == 0
    rows.nth(0).locator('[data-field=matchMode]').select_option('single')
    rows.nth(0).locator('select[data-field=hit] option[value="123:45"]').wait_for(state='attached')
    rows.nth(0).locator('select[data-field=hit]').select_option('123:45')
    assert rows.nth(0).locator('[data-field=grams]').input_value() == '150'
    rows.nth(0).locator('[data-field=grams]').fill('160')
    rows.nth(1).locator('select[data-field=hit] option[value="12345678"]').wait_for(state='attached')
    rows.nth(1).locator('select[data-field=hit]').select_option('12345678')
    assert rows.nth(1).locator('[data-field=amount]').input_value() == '2'
    # Missing match must explain the blocker, not silently disable save.
    page.wait_for_function("document.querySelectorAll('.import-status')[2].textContent.includes('לא נמצאו')")
    assert page.locator('#import-commit').is_enabled()
    rows.nth(0).locator('[data-field=grams]').fill('0')
    page.locator('#import-commit').click()
    assert '2 פריטים' in page.locator('#import-ready').inner_text()
    assert page.locator('#import-blocker-details').evaluate('(e)=>e.open')
    assert 'משקל ליחידה' in page.locator('#import-blocker-list').inner_text()
    assert 'לא נמצאו מוצרים' in page.locator('#import-blocker-list').inner_text()
    assert page.evaluate('S.cart.items.length') == 0
    page.locator('#import-jump').click()
    assert rows.nth(0).locator('[data-field=grams]').evaluate('(e)=>document.activeElement===e')
    rows.nth(0).locator('[data-field=grams]').fill('160')
    assert '1 פריטים' in page.locator('#import-ready').inner_text()
    page.locator('#import-skip-blocked').click()
    assert not rows.nth(2).locator('[data-field=enabled]').is_checked()
    assert '2 פריטים מוכנים' in page.locator('#import-ready').inner_text()
    page.locator('#import-remember').check()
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
    page.locator('#import-commit').click()
    assert 'כפילויות' in page.locator('#import-message').inner_text()
    page.locator('#import-merge').check()
    page.locator('#import-commit').click()
    page.locator('#shopping-import').wait_for(state='hidden')
    assert page.evaluate('S.cart.items[1].qty') == 4
    # Replacing the cart only after explicit confirmation.
    page.locator('#import-open').click()
    page.locator('#import-text').fill('חמאה 200ג x2')
    page.locator('#import-parse').click()
    page.wait_for_function("document.querySelector('[data-field=hit]').value==='12345678'")
    page.locator('#import-replace').check()
    page.locator('#import-commit').click()
    page.locator('#shopping-import').wait_for(state='hidden')
    assert page.evaluate('S.cart.items.length') == 1 and page.evaluate('S.cart.items[0].qty') == 2
    # Generic requirement: clear blocker, explicit candidate approval, reject mixed units.
    page.locator('#import-open').click()
    page.locator('#import-text').fill('קמח לבן x2')
    page.locator('#import-parse').click()
    row=page.locator('.import-row').first
    assert row.locator('[data-field=matchMode]').input_value()=='group'
    row.locator('[data-field=candidate][value="11111111"]').wait_for()
    page.locator('#import-commit').click()
    assert 'סמן לפחות מוצר' in page.locator('#import-blocker-list').inner_text()
    row.locator('[data-field=candidate][value="11111111"]').check()
    row.locator('[data-field=candidate][value="22222222"]').check()
    row.locator('[data-field=candidate][value="123:45"]').check()
    assert 'יחידת מידה שונה' in row.locator('.import-validation-state').inner_text()
    row.locator('[data-field=candidate][value="123:45"]').uncheck()
    assert 'אשר שכל החלופות' in row.locator('.import-validation-state').inner_text()
    row.locator('[data-field=equivalent]').check()
    assert 'מוכן: 2 חלופות' in row.locator('.import-validation-state').inner_text()
    page.locator('#import-remember').check()
    page.locator('#import-replace').check()
    page.locator('#import-commit').click()
    page.locator('#shopping-import').wait_for(state='hidden')
    assert page.evaluate('S.cart.items[0].candidate_keys')==['11111111','22222222']
    page.locator('#import-open').click()
    page.locator('#import-text').fill('קמח לבן x2')
    page.locator('#import-parse').click()
    page.wait_for_function("document.querySelector('.import-status').textContent.includes('חלופות שאישרת בעבר')")
    assert row.locator('[data-field=candidate][value="11111111"]').is_checked()
    assert not row.locator('[data-field=equivalent]').is_checked()
    assert not errors, errors
    assert page.evaluate("calls.every(c=>c.path.startsWith('/api/search?')||c.path==='/api/carts/1')")
    browser.close()
print('shopping import browser (synthetic local API) OK')
