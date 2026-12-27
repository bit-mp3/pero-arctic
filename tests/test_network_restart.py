"""Run Arctic HTTP start, stop and manual reconnection against two local peers."""
import asyncio
import json
from pathlib import Path
import queue
import tempfile
import threading
from unittest.mock import patch

from test_native_print import request, wait_until, load_backend, configure_backend, ROOT, SOURCE
from test_network_plotter import FakeBoard, free, limits
import fake_grbl
import network_plotter
from backend.test_fake_grbl import arguments

HEADER=['G21','G90','G94','G1 Z0 F800']
STROKE=['G1 X1 Y2 F700','G1 Z1 F850','G1 X12 Y2 F500','G1 Z0 F850']
ROUTE='/api/network-plotter'


async def main(data):
    backend=load_backend()
    configure_backend(backend,data,SOURCE,self_test=False)
    app=backend.make_app()
    app.freeze()
    engine=backend.serial_engine
    engine.simulation_only=True

    async def session():
        return (await request(app,'/api/print-session'))['token']

    ports=queue.Queue()
    path=data/'trace.json'
    sim=threading.Thread(target=fake_grbl.serve,
        args=(arguments('--realtime','--wco','12,-7,3'),path,ports.put),daemon=True)
    sim.start()
    bridge=network_plotter.Bridge(lambda target:board)
    try:
        config=dict(action='connect',host='127.0.0.1',port=ports.get(timeout=5),confirmed=True)
        result=await request(app,ROUTE,config)
        assert result['success'],result
        assert engine.wco==[12.,-7.,3.]
        token=await session()
        assert (await request(app,'/api/start-print',dict(gcode=HEADER+STROKE*45,print_session=token)))['success']
        await wait_until(lambda:engine.completed_lines>=5)
        stopped=await request(app,'/api/stop-print',{})
        assert stopped['success'] and not stopped['released'] and not engine.is_connected
        await asyncio.to_thread(sim.join,4)
        assert not sim.is_alive()
        history=json.loads(path.read_text(encoding='utf-8'))
        assert history['state']=='Alarm', (history['state'],history['events'][-3:])
        assert not any('G92' in str(row['detail']) or '$X' in str(row['detail']) for row in history['events'])
        assert (await request(app,'/api/print-session'))['phase']=='cancelled'
        board=FakeBoard()
        config['port']=free()
        config['code']=bridge.start({'type':'usb'},limits,config['port'])['code']
        await request(app,ROUTE,config,expect=400)
        assert board.writes==[]
        config['new_origin']=True
        connected=await request(app,ROUTE,config)
        assert connected['success'],connected
        assert engine.bridge_transport
        await request(app,'/api/start-print',dict(gcode=HEADER+STROKE,print_session=token),expect=409)
        token=await session()
        await request(app,'/api/start-print',dict(gcode=HEADER+STROKE,print_session=token),expect=409)
        assert set(board.writes)=={b'?'}
        started=await request(app,'/api/start-print',dict(gcode=HEADER+STROKE,print_session=token,new_origin=True))
        assert started['success'],started
        await wait_until(lambda:not engine.is_streaming)
        assert (await request(app,'/api/print-session'))['phase']=='complete'
        assert [x for x in board.writes if x!=b'?']==[(x+'\n').encode() for x in HEADER+STROKE],board.writes
        await request(app,'/api/disconnect',{})
        await asyncio.to_thread(bridge.worker.join,3)
        assert b'!\x18' not in board.writes
        print('PASS: HTTP + GRBL/TCP stop, no auto motion, manual zero, fresh paired connection, stale session blocked')
    finally:
        if engine.is_connected:engine.disconnect()
        if bridge.active:bridge.stop()
        await app.cleanup()


if __name__=='__main__':
    with tempfile.TemporaryDirectory(dir=ROOT) as folder, patch('serial.Serial.open',
            side_effect=AssertionError('No COM access')) as guard, patch('serial.tools.list_ports.comports',return_value=[]):
        asyncio.run(main(Path(folder)))
        guard.assert_not_called()
