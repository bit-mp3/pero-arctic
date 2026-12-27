"""Opt-in local bookmark into document history. Never persist machine commands."""
import asyncio
from bisect import bisect_right
from pathlib import Path
import re
import time
import uuid

from aiohttp import web

from document_tools import atomic, digest, semantic


def intervals_to_indices(ranges,start,end,*,allow_inner=False):
    if ranges is None:return None
    if not isinstance(ranges,list) or not ranges or len(ranges)>100000:
        raise ValueError('Некорректная рамка.')
    result=[]
    prev=start-1
    for pair in ranges:
        if (not isinstance(pair,list) or len(pair)!=2 or not all(type(v) is int for v in pair)
                or not prev<pair[0]<=pair[1]<=end or len(result)+pair[1]-pair[0]+1>750000):
            raise ValueError('Некорректный диапазон.')
        result.extend(range(pair[0],pair[1]+1))
        prev=pair[1]
    if not allow_inner and (result[0]!=start or result[-1]!=end):raise ValueError('Границы диапазона изменились.')
    return result


def install(app, backend):
    # Desktop WebView gets a different localhost port on each launch. Keep the
    # bookmark alongside the history it references, not in origin-bound storage.
    store = backend.document_store
    path = Path(store.root) / 'sheet-bookmark.json'
    lock = asyncio.Lock()
    queued = backend.queue_print_snapshot
    pending = None
    gate = None

    def read():
        state = store.read(path.name, {})
        return state if isinstance(state, dict) else {}

    enabled = bool(read().get('enabled'))

    def remember(project, thumbnail):
        nonlocal pending
        queued(project, thumbnail)
        pending = (backend.job_session.token(), project) if enabled else None

    backend.queue_print_snapshot = remember

    async def api(request):
        nonlocal pending, enabled, gate
        try:
            body = await request.json() if request.method == 'POST' else {}
            if not isinstance(body, dict):
                raise ValueError()
            async with lock:
                state = read()
                if request.method == 'POST':
                    action = body.get('action')
                    item = state.get('item') or {}
                    if action == 'enable' and type(body.get('value')) is bool:
                        state['enabled'] = body['value']
                        if not body['value']:
                            state.pop('item', None)
                            pending = None
                            gate = None
                    elif action == 'begin' and state.get('enabled'):
                        if not pending or pending[0] != body.get('session') or not backend.job_session.valid(pending[0]):
                            raise ValueError()
                        page, start, end = (body.get(k) for k in ('page', 'start', 'end'))
                        shape = body.get('shape')
                        if (not all(type(n) is int for n in (page, start, end))
                                or not 0 <= page < 100000 or not 0 <= start <= end < 10000000
                                or not isinstance(shape, str) or not re.fullmatch('[a-f0-9]{64}', shape)):
                            raise ValueError()
                        intervals=body.get('intervals')
                        subset=intervals_to_indices(intervals,start,end)
                        _, project = pending
                        pending = None
                        queue = backend.serial_engine.stream_queue
                        key = await asyncio.to_thread(digest, semantic(project))
                        state['item'] = dict(id=uuid.uuid4().hex, key=key, shape=shape, page=page,
                                             stroke=start, end=end, time=int(time.time()))
                        # WPos is authoritative for the local bookmark. ACKs alone
                        # can place it several letters ahead of the physical pen.
                        from stroke_motion import lift_indices
                        if subset:state['item']['intervals']=intervals
                        indexes = lift_indices(queue, len(subset) if subset else end-start+1)
                        gate = (state['item']['id'], start, indexes,subset,
                                getattr(backend.serial_engine,'checkpoint',None))
                    elif action in ('discard', 'progress') and item and item.get('id') == body.get('id'):
                        if action == 'discard':
                            state.pop('item')
                            gate = None
                        else:
                            stroke = body.get('stroke')
                            ack = body.get('completed')
                            if (not gate or gate[0] != item['id'] or type(stroke) is not int or
                                    not gate[1] <= stroke <= item['end'] or type(ack) is not int or ack < 0):
                                raise ValueError()
                            tracker=gate[4]
                            if tracker is not None:
                                rank=tracker.lifts
                                stroke=(gate[3][min(len(gate[3])-1,rank)] if gate[3] else min(item['end'],gate[1]+rank))
                            elif gate[2]:
                                rank=bisect_right(gate[2],ack)
                                stroke=(gate[3][min(len(gate[3])-1,rank)] if gate[3] else min(item['end'],gate[1]+rank))
                            elif gate[3]:
                                stroke=gate[3][max(0,bisect_right(gate[3],stroke)-1)]
                            item['stroke'] = max(item['stroke'], stroke)
                    else:
                        raise ValueError()
                    await asyncio.to_thread(atomic, path, state)
                    enabled = bool(state.get('enabled'))
                item = state.get('item')
                if item and request.method == 'GET':
                    # The normal print snapshot is written asynchronously and
                    # subject to history retention. Never substitute another one.
                    item['revision'] = next((r['id'] for r in store.revisions()
                                             if r.get('key') == item['key']), None)
                return web.json_response(dict(success=True, enabled=bool(state.get('enabled')), item=item))
        except (ValueError, KeyError, TypeError, OSError):
            return web.json_response(dict(success=False, error='Не удалось обновить точку остановки.'), status=409)

    app.router.add_get('/api/resume-sheet', api)
    app.router.add_post('/api/resume-sheet', api)
