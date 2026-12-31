"""Shared progress for the serial downloader and parallel prefetch workers."""
from threading import Lock

_lock = Lock()
_items = {}


def begin(source):
    with _lock:
        _items.pop(source, None)
        _items[source] = dict(source=source, status='Connecting', percent=0, detail='', paused=False)
        while len(_items) > 40:
            oldest = next((k for k,v in _items.items() if v['status'] in ('Failed','Cancelled','Downloaded')), None)
            if oldest is None:
                break
            del _items[oldest]


def update(source, status, percent=0, detail=''):
    with _lock:
        row = _items[source]
        row.update(status=status, percent=min(100,max(0,round(percent,1))), detail=detail)
        if status != 'Downloading':
            row['paused'] = False


def pause(source, state):
    with _lock:
        row = _items.get(source)
        if row and row['status'] in ('Connecting','Downloading'):
            row['paused'] = bool(state)


def paused(source):
    with _lock:
        return _items.get(source,{}).get('paused',False)


def snapshot():
    with _lock:
        return [dict(v) for v in reversed(_items.values())]
