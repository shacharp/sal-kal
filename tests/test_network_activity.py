"""Known-service counters: no storage, no identifiers, no additional requests."""
import json
import sys
import threading
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import geo, images, network_activity as activity

empty = dict.fromkeys(('photos', 'routes', 'addresses', 'hours'), 0)
assert activity.snapshot() == empty
with activity.request('photos'):
    with activity.request('photos'), activity.request('routes'):
        assert activity.snapshot() == {**empty, 'photos': 2, 'routes': 1}
    assert activity.snapshot() == {**empty, 'photos': 1}
assert activity.snapshot() == empty
try:
    with activity.request('hours'):
        raise TimeoutError('test')
except TimeoutError:
    pass
assert activity.snapshot() == empty
started, release = threading.Event(), threading.Event()
def worker():
    with activity.request('addresses'):
        started.set()
        assert release.wait(5)
th = threading.Thread(target=worker)
th.start()
assert started.wait(5)
assert activity.snapshot()['addresses'] == 1
release.set(); th.join(5)
assert not th.is_alive() and activity.snapshot() == empty

class Response:
    def __enter__(self):
        assert activity.snapshot()['addresses'] == 1
        return self
    def __exit__(self, *args):
        pass
    def read(self):
        return json.dumps([]).encode()

with patch.object(geo.urllib.request, 'urlopen', return_value=Response()) as opener:
    assert geo.lookup('synthetic test') == []
    opener.assert_called_once()
assert activity.snapshot() == empty
with patch.object(geo.urllib.request, 'urlopen', side_effect=OSError('test')):
    try:
        geo.lookup('synthetic test')
    except OSError:
        pass
    else:
        raise AssertionError('expected error')
assert activity.snapshot() == empty
with images._lock:
    images._asked.add('7290000000001')
try:
    assert images.pending_count() == 1
finally:
    with images._lock:
        images._asked.clear()
assert images.pending_count() == 0
print('network activity: PASS')
