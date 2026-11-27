"""Transient activity counters for known in-process external service calls.

Not telemetry or a packet monitor. No URLs, personal data, history or disk writes.
Manual update subprocesses are represented separately by the pipeline state.
"""
from contextlib import contextmanager
from threading import Lock

_KINDS = ('photos', 'routes', 'addresses', 'hours')
_active = dict.fromkeys(_KINDS, 0)
_lock = Lock()


@contextmanager
def request(kind):
    with _lock:
        _active[kind] += 1
    try:
        yield
    finally:
        with _lock:
            _active[kind] -= 1


def snapshot():
    with _lock:
        return dict(_active)
