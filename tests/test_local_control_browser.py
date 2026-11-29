"""Compact local status bar, tested with a synthetic local API.
Run: SAL_TEST_CHROMIUM=/usr/bin/chromium python tests/test_local_control_browser.py
No actual downloads, server shutdown, or network access.
"""
import os
from pathlib import Path
from playwright.sync_api import sync_playwright

static = Path(__file__).resolve().parents[1] / 'app' / 'static'
with sync_playwright() as p:
    exe = os.environ.get('SAL_TEST_CHROMIUM')
    browser = p.chromium.launch(**({'executable_path': exe} if exe else {}))
    page = browser.new_page(viewport={'width': 1280, 'height': 800})
    page.route('**/*', lambda route: route.abort())
    errors = []
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.on('dialog', lambda d: d.accept())
    page.set_content('<html lang="he" dir="rtl"><body style="margin:0;min-height:1800px"><main>Page content</main></body></html>')
    page.add_style_tag(content='* {box-sizing:border-box} [hidden]{display:none!important}')
    page.add_style_tag(path=str(static / 'local-control.css'))
    page.add_script_tag(content=r'''
        window.calls=[];
        const state={running:false,phase:'ready', disk:{total:800000000,used:230000000,free:50000000000,root:'C:/local',folders:Array.from({length:80},(_,i)=>({path:'folder/'+i,bytes:1000}))},price_result:{day:'20261129',status:'partial',current:13,expected:18,missing:[{chain_name:'Test',name:'Store',kind:'pricefull'}]}};
        window.fetch=async(url,opts)=>{
          calls.push([url,opts.method]);
          if(url==='/api/local/start') {state.running=true;state.progress={step:'prices',done:8,total:18};}
          if(url==='/api/local/exit') {state.closing=true;}
          return {ok:true,json:async()=>state};
        };
    ''')
    page.add_script_tag(path=str(static / 'local-control.js'))
    bar=page.locator('.sal-local-control')
    line=page.locator('.sal-local-line')
    extra=page.locator('.sal-local-extra')
    update=page.locator('.sal-local-update')
    page.wait_for_function("!document.querySelector('.sal-local-update').disabled && document.body.style.getPropertyValue('--sal-local-control-height')")
    assert not extra.is_visible()
    small=bar.bounding_box(); bottom_line=line.bounding_box()
    reserve=page.evaluate("getComputedStyle(document.body).paddingBottom")
    assert small['height'] < 70 and abs(small['y']+small['height']-800)<1
    line.hover()
    assert extra.is_visible()
    assert line.bounding_box()==bottom_line
    assert page.evaluate("getComputedStyle(document.body).paddingBottom")==reserve
    page.locator('.sal-local-details summary').click()
    assert page.locator('.sal-local-details').get_attribute('open') is not None
    assert extra.evaluate('(e)=>e.scrollHeight>e.clientHeight')
    extra.hover()
    page.mouse.wheel(0,350)
    page.wait_for_function("document.querySelector('.sal-local-extra').scrollTop>0")
    assert page.evaluate('window.scrollY')==0
    page.wait_for_timeout(3200)  # polling must not close the panel or reset its scroll
    assert extra.is_visible() and extra.evaluate('(e)=>e.scrollTop')>0
    page.mouse.move(600,100)
    assert not extra.is_visible()
    assert bar.bounding_box()==small
    assert page.evaluate("getComputedStyle(document.body).paddingBottom")==reserve
    # Keyboard-only access without starting a download.
    page.keyboard.press('Tab')
    page.locator('.sal-local-line').focus()
    assert extra.is_visible()
    page.locator('.sal-local-line').evaluate('(e)=>e.blur()')
    assert not extra.is_visible()
    # The existing buttons still dispatch their original local API requests.
    update.click()
    page.wait_for_function("document.querySelector('.sal-local-status').dataset.active==='true'")
    assert update.is_disabled()
    page.locator('.sal-local-exit').click()
    page.wait_for_function("calls.some(([u,m])=>u==='/api/local/exit' && m==='POST')")
    assert page.evaluate("calls.filter(([u,m])=>u==='/api/local/start' && m==='POST').length")==1
    page.mouse.move(600,100)
    assert not extra.is_visible()
    page.set_viewport_size({'width':390,'height':700})
    page.wait_for_timeout(100)
    assert abs(bar.bounding_box()['y']+bar.bounding_box()['height']-700)<1
    assert not errors, errors
    browser.close()
print('Compact local control browser checks passed')
