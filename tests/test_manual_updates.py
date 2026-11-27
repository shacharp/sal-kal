"""Manual update policy, today's files, storage cleanup, shutdown and route protections."""
import asyncio
import json
import os
import re
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch
import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
with tempfile.TemporaryDirectory(prefix='sal-manual-') as tmp:
    os.environ.update(SAL_HOME=tmp, BASKET_DB=str(Path(tmp)/'data'/'basket.db'), BASKET_USER_DB=str(Path(tmp)/'data'/'user.db'))
    from app import local, server
    local.DATA.mkdir(parents=True, exist_ok=True)
    local.save(phase='ready')
    p = local.Pipeline()
    calls = []
    with patch.object(p, '_tick', side_effect=lambda job: calls.append(job)):
        p.start()
        time.sleep(.1)
        assert calls == [] and not p.running
        assert p.request()
        for _ in range(100):
            if not p.running: break
            time.sleep(.01)
        assert calls == ['all'] and not p.running
        time.sleep(.1)
        assert calls == ['all']
        local._exiting.set(); p.wake.set(); p.thread.join(2)
        assert not p.thread.is_alive()
        local._exiting.clear()
    p = local.Pipeline()
    assert p.request() and not p.request('benefits')
    rx = re.compile(local._regex([('7290027600007',1)], '20261127'))
    for n in ('PriceFull7290027600007-001-202611270200.gz','PromoFull7290027600007-000-001-20261127-020000.xml'):
        assert rx.search(n), n
    for n in ('PriceFull7290027600007-001-202611260200.gz','PriceFull7290027600007-001-202611280200.gz','PromoFull7290027600007-002-202611270200.gz'):
        assert not rx.search(n), n
    local.DUMPS.mkdir(); a=local.DUMPS/'indexed.xml'; b=local.DUMPS/'pending.xml'; a.write_bytes(b'abc'); b.write_bytes(b'abcde')
    con=local._con(); con.execute('INSERT INTO files VALUES(?,?,?,?,?)',(str(a),3,'pricefull',1,1)); con.commit()
    assert local._size(local.DUMPS)==8
    p._delete_files(time.time()+1)
    assert not a.exists() and b.exists()
    disk=local._disk(); assert disk['root']==tmp and disk['used']>=5 and disk['total']>=disk['used']
    assert any(f['name']=='dumps' and f['bytes']==5 for f in disk['files'])
    assert disk['downloads']=={'path':str(local.DUMPS),'bytes':5}
    local._disk_cache=None
    b.unlink(); local.DUMPS.rmdir()
    assert local._disk()['downloads']=={'path':str(local.DUMPS),'bytes':0}
    from app import images
    from datetime import datetime, timedelta
    day = time.strftime("%Y%m%d")
    want = [('7290027600007', 1), ('7290027600007', 2)]
    got = {('pricefull', want[0][0], 1), ('promofull', want[1][0], 2)}
    missing = local._expected(want) - got
    rx = re.compile(local._missing_regex(missing, day))
    assert rx.search(f'PromoFull7290027600007-001-{day}-020000.xml')
    assert rx.search(f'PriceFull7290027600007-002-{day}-020000.xml')
    assert not rx.search(f'PriceFull7290027600007-001-{day}-020000.xml')
    assert not rx.search(f'PromoFull7290027600007-002-{day}-020000.xml')
    result = local._price_result(con, day, want, got)
    assert result['status'] == 'partial' and result['current'] == 2 and result['expected'] == 4
    assert {(f['kind'], f['chain'], f['store']) for f in result['missing']} == missing
    assert local._price_result(con, day, want, local._expected(want))['status'] == 'complete'
    assert local._price_result(con, day, want, got, failed=True)['status'] == 'error'
    local.save(last_stores=int(time.time()), update_day=day, current_files=2, expected_files=4)
    p = local.Pipeline()
    with patch.object(local, 'wanted_stores', return_value=want), patch.object(p, '_prune'), patch.object(p, '_today_files', return_value=got), patch.object(p, '_today_indexed', return_value=got), patch.object(p, '_index'), patch.object(p, '_maintain_storage'), patch.object(local, '_py', return_value=(0, [])) as run:
        p.update()
        assert run.call_args_list[0].args[4] == local._missing_regex(missing, day)
        assert local.load()['price_result']['status'] == 'partial'
    old_day = int((datetime.now()-timedelta(days=60)).strftime('%Y%m%d'))
    cutoff = int((datetime.now()-timedelta(days=30)).strftime('%Y%m%d'))
    con.executemany('INSERT INTO price_history VALUES(?,?,?,?,?,?)', [('test','chain',old_day,2,3,1),('ended','chain',old_day,None,None,0)])
    con.commit()
    photo_dir = local.DATA/'photos'; photo_dir.mkdir(exist_ok=True)
    (photo_dir/'123.webp').write_bytes(b'a'*20); (photo_dir/'456.webp').write_bytes(b'b'*20)
    os.utime(photo_dir/'123.webp',(1,1))
    (photo_dir/'keep.txt').write_text('keep')
    with patch.object(images,'PHOTO_DIR',str(photo_dir)):
        images.prune_photo_cache(20)
        assert not (photo_dir/'123.webp').exists() and (photo_dir/'456.webp').exists() and (photo_dir/'keep.txt').exists()
        p._maintain_storage()
    assert tuple(con.execute("SELECT day,mn FROM price_history WHERE key='test'").fetchone()) == (cutoff,2)
    assert not con.execute("SELECT 1 FROM price_history WHERE key='ended'").fetchone()
    local.attach(server.app)
    async def run():
        tr=httpx.ASGITransport(app=server.app,client=('127.0.0.1',50000))
        async with httpx.AsyncClient(transport=tr,base_url='http://localhost:8080') as c:
            r=await c.get('/'); assert r.status_code==200 and 'local-control.js' in r.text
            assert (await c.get('/api/local/health')).json()=={'local':True}
            state=(await c.get('/api/local/state')).json(); assert state['next_run'] is None and not state['running']
            assert state['activity'] == dict.fromkeys(('photos','routes','addresses','hours','photo_pending'), 0)
            for ep in ('/api/local/start','/api/local/exit'):
                assert (await c.post(ep,headers={'Origin':'https://outside.example'})).status_code==403
                assert (await c.post(ep)).status_code==403
            assert (await c.post('/api/local/exit',headers={'Origin':'http://localhost:8080'})).status_code==409
    asyncio.run(run())
print('manual updates OK')
