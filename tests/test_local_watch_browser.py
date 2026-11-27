"""Browser smoke test using the real local app and synthetic DB, with all external requests blocked."""
import json
import os
import socket
import sys
import tempfile
import threading
import time
from pathlib import Path
from playwright.sync_api import sync_playwright
import uvicorn

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
with tempfile.TemporaryDirectory(prefix='sal-watch-browser-') as tmp:
    os.environ.update(SAL_HOME=tmp,SAL_LOCAL='1',BASKET_DB=str(Path(tmp)/'data'/'basket.db'),BASKET_USER_DB=str(Path(tmp)/'data'/'user.db'))
    from app import local, server
    local.save(phase='ready')
    local.attach(server.app)
    c=server.con(); key='7290004131074'; chain='7290027600007'; now=int(time.strftime('%Y%m%d%H%M'))
    c.execute('UPDATE u.users SET onboarded=1,prefs=? WHERE id=1',(json.dumps({'home':{'lat':32,'lon':34.8,'label':'Test'},'max_km':4}),))
    c.execute('INSERT INTO chains(chain_id,name_he) VALUES(?,?)',(chain,'Test chain'))
    c.execute('INSERT INTO products(key,code,name,scope,store_count,chain_count) VALUES(?,?,?,?,?,?)',(key,key,'Test milk','global',1,1))
    c.execute('INSERT INTO price_history VALUES(?,?,?,?,?,?)',(key,chain,now//10000,7,8,1)); c.commit()
    sock=socket.socket(); sock.bind(('127.0.0.1',0)); sock.listen(128)
    port=sock.getsockname()[1]; base=f'http://127.0.0.1:{port}'
    srv=uvicorn.Server(uvicorn.Config(server.app,log_level='error',proxy_headers=False)); thread=threading.Thread(target=lambda:srv.run(sockets=[sock]),daemon=True); thread.start()
    try:
        for _ in range(100):
            if srv.started:break
            time.sleep(.05)
        assert srv.started
        with sync_playwright() as p:
            exe=os.environ.get('SAL_TEST_CHROMIUM')
            browser=p.chromium.launch(**({'executable_path':exe} if exe else {}))
            page=browser.new_page(viewport={'width':1400,'height':900},service_workers='block')
            page.route('**/*',lambda route:route.continue_() if route.request.url.startswith(base+'/') else route.abort())
            page.goto(base+'/'); page.locator('#account-btn').click(); page.locator('[data-acc=personal]').click()
            page.locator('#personal-settings[open]').wait_for(); page.locator('#personal-rows summary').first.click(); page.locator('#personal-rows [data-p=club]').first.check(); page.locator('#personal-save').click(); page.locator('#personal-settings').wait_for(state='hidden')
            page.locator('#account-btn').click(); page.locator('[data-acc=personal]').click(); page.locator('#personal-settings[open]').wait_for(); page.locator('#personal-rows summary').first.click(); assert page.locator('#personal-rows [data-p=club]').first.is_checked(); page.locator('#personal-close').click()
            page.locator('.pw-tag').click(); page.locator('#local-watch[open]').wait_for(); page.locator('#watch-query').fill(key); page.locator('#watch-search button').click(); page.locator('#watch-results [data-watch-add]').click(); page.locator('.watch-item').wait_for(); page.locator('.watch-target-form input').fill('8'); page.locator('.watch-target-form button').click(); page.wait_for_function("document.querySelector('#watch-message').textContent.includes('מחיר היעד נשמר')")
            page.locator('[data-watch-history]').click(); page.locator('.watch-chart').wait_for(state='attached')
            page.reload(); page.locator('.pw-tag').click(); page.locator('.watch-item').wait_for(); assert page.locator('.watch-target-form input').input_value() in ('8','8.0')
            page.locator('[data-watch-remove]').click(); page.locator('.watch-item').wait_for(state='detached')
            browser.close()
    finally:
        srv.should_exit=True;thread.join(5);sock.close()
print('local profile and watch browser OK')
