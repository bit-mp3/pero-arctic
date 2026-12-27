"""Restart with a bookmark, without reconnecting or executing saved commands."""
import asyncio
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from aiohttp import web

from test_native_print import request
from document_tools import DocumentStore
from pen_checkpoint import PenCheckpoint, next_full_lift
import resume_sheet


def fixture(root):
    store = DocumentStore(root)
    session = SimpleNamespace(token=lambda: 'current', valid=lambda s: s == 'current')
    engine = SimpleNamespace(stream_queue=['G1 Z0', 'G1 X1', 'G1 Z2', 'G1 X2', 'G1 Z0',
                                          'G1 X3', 'G1 Z2', 'G1 X4', 'G1 Z0', 'G1 Z0'])
    backend = SimpleNamespace(document_store=store, queue_print_snapshot=lambda p, t: store.snapshot(p),
                              job_session=session, serial_engine=engine)
    app = web.Application()
    resume_sheet.install(app, backend)
    return app, backend


async def run(root):
    path = '/api/resume-sheet'
    app, backend = fixture(root)
    project = {'documentId':'handwriting', 'text':'Local project', 'uiSettings': {'name':'private'}}
    start = dict(action='begin', session='current', shape='a' * 64, page=2, start=8, end=9)
    assert not (await request(app, path))['enabled']
    backend.queue_print_snapshot(project, '')
    await request(app, path, start, expect=409)
    await request(app, path, dict(action='enable', value=True))
    backend.queue_print_snapshot(project, '')
    await request(app, path, dict(start, session='stale'), expect=409)
    await request(app, path, dict(start, end=7), expect=409)
    item = (await request(app, path, start))['item']
    mark = dict(action='progress', id=item['id'], stroke=8, completed=5)
    await request(app, path, dict(mark, id='old'), expect=409)
    assert (await request(app, path, mark))['item']['stroke'] == 9
    data = (root / 'sheet-bookmark.json').read_text('utf-8')
    assert not any(s in data for s in ('private', 'Local project', 'G1', 'current', 'gcode'))
    assert json.loads(data)['item']['page'] == 2
    app, backend = fixture(root)
    backend.document_store.snapshot(dict(project, text='Changed after interruption'))
    saved = (await request(app, path))['item']
    assert backend.document_store.load(saved['revision']) == project
    assert saved['stroke'] == saved['end'] == 9
    await request(app, path, mark, expect=409)
    await request(app, path, dict(action='discard', id=saved['id']))
    assert (await request(app, path))['item'] is None
    assert backend.document_store.load(saved['revision']) == project
    print('PASS: opt-in, ACK estimate, restart, exact revision, stale updates rejected, no executable data')
    backend.queue_print_snapshot(project,'')
    await request(app,path,dict(start,intervals=[[8,9],[9,9]]),expect=409)
    selected=await request(app,path,dict(start,intervals=[[8,8],[30,30]],end=30))
    sparse=await request(app,path,dict(mark,id=selected['item']['id']))
    assert sparse['item']['stroke']==30 and sparse['item']['intervals']==[[8,8],[30,30]]
    print('PASS: sparse selections skip ink outside the box.')
    await request(app,path,dict(action='discard',id=selected['item']['id']))
    queue=['G1 Z0','G1 X1 Y2','G1 Z2','G1 X2 Y2','G1 Z0',
           'G1 X3 Y2','G1 Z2','G1 X4 Y2','G1 Z0','G1 Z0']
    machine=backend.serial_engine
    machine.stream_queue=queue
    machine.checkpoint=tracker=PenCheckpoint(queue,0,(0,0,0))
    backend.queue_print_snapshot(project,'')
    saved=await request(app,path,dict(start,intervals=[[8,8],[30,30]],end=30))
    update=dict(mark,id=saved['item']['id'],completed=len(queue),stroke=30)
    for pos,stroke in [((1.5,2,2),8),((5,40,2),8),((float('inf'),0,0),8),((3.5,2,2),30)]:
        tracker.observe(pos,len(queue))
        result=await request(app,path,update)
        assert result['item']['stroke']==stroke, (result,tracker.lifts)
    assert next_full_lift(queue,2,0)==5
    assert next_full_lift(queue,5,0)==5
    assert next_full_lift(queue,6,0)==9
    assert next_full_lift(queue,len(queue),0) is None
    print('PASS: accepted commands ahead of the actual pen do not skip missing strokes')


if __name__ == '__main__':
    with TemporaryDirectory() as temp:
        asyncio.run(run(Path(temp)))
