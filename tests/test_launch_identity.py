"""Start only on the controller, work zero and travel verified by the operator."""
import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from test_print_safety import connected
from test_native_print import request, configure_backend, load_backend, SOURCE, wait_until


class LaunchChecks(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        backend=self.backend=load_backend()
        self.engine,self.port=connected()
        self.folder=TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        for stub in (patch.object(backend,'serial_engine',self.engine),
                     patch('serial.Serial',side_effect=AssertionError('No hardware')),
                     patch('serial.tools.list_ports.comports',return_value=[])):
            stub.start()
            self.addCleanup(stub.stop)
        configure_backend(backend,Path(self.folder.name),SOURCE,self_test=False)
        self.app=backend.make_app()
        self.app.freeze()
        self.job=['G21','G90','G94',f'G1 Z{self.engine.pen_up_z} F500','G1 X12 Y2 F600',f'G1 Z{self.engine.pen_up_z} F500']

    async def asyncTearDown(self):
        if self.engine._stream_thread:
            await asyncio.to_thread(self.engine._stream_thread.join,2)

    async def start(self,status=409,**kwargs):
        return await request(self.app,'/api/start-print',
                dict(gcode=self.job,print_session=self.backend.job_session.token(),**kwargs),expect=status)

    async def test_unseen_startup(self):
        self.port.incoming.put(b"Grbl 1.1h ['$' for help]\r\n")
        await self.start()
        self.assertEqual(self.port.writes,[])
        self.assertNotEqual(self.engine.state,'Idle')

    async def test_old_simulator_cannot_drive_new_connection(self):
        for endpoint,payload in (
            ('zero',{'axes':'XY'}),('pen',{'action':'up','up_z':1.32}),
            ('pen',{'action':'down'}),('return-zero',{'feed':300}),
            ('command',{'cmd':'?'}),('jog',{'dx':1}),('jog',{'raw_cmd':'?'}),
            ('reset',{}),('unlock',{})
        ):
            with self.subTest(endpoint=endpoint):
                initial=(self.engine.pen_up_z,self.engine.coordinate_revision)
                result=await request(self.app,'/api/'+endpoint,{**payload,'link':'closed-simulator'},expect=409)
                self.assertIn('Подключение',result['error'])
                self.assertEqual(self.port.writes,[])
                self.assertEqual(initial,(self.engine.pen_up_z,self.engine.coordinate_revision))

    async def test_buffered_limit(self):
        self.port.incoming.put(b'ALARM:1\n')
        await self.start()
        self.assertFalse(self.port.writes)
        self.assertEqual(self.engine.state,'Alarm')

    async def test_recent_door(self):
        self.port.state='Door:1'
        await self.start()
        self.assertEqual(self.port.writes,[b'?'])

    async def test_missing_answer(self):
        self.port.write=self.port.writes.append
        await self.start()
        self.assertEqual(self.port.writes,[b'?'])

    async def test_new_startup_in_idle_response(self):
        write=self.port.write
        def respond(data):
            if data==b'?':self.port.incoming.put(b'Grbl 1.1h\n')
            write(data)
        self.port.write=respond
        await self.start()
        self.assertEqual(self.port.writes,[b'?'])

    async def test_check_does_not_change_home(self):
        self.port.incoming.put(b'ok\n')
        await self.start(200)
        await wait_until(lambda: not self.engine.is_streaming)
        self.assertEqual(self.port.writes[0],b'?')
        self.assertEqual([x.decode().strip() for x in self.port.writes if x!=b'?'],self.job)
        self.assertEqual(self.backend.job_session.phase,'complete')
        status=await request(self.app,'/api/status')
        self.assertEqual(status['link'],self.engine.link_id)
        self.assertTrue(status['session']['last']['completed'])
        self.assertEqual(status['session']['last']['token']['epoch'],self.backend.job_session.epoch-1)

    async def test_invalidated_travel_needs_new_measurement(self):
        url='/api/controller-studio'
        data=dict(action='limits',limits=[-5,-3,150,230],revision=self.engine.coordinate_revision)
        await request(self.app,url,data)
        self.assertTrue(self.engine.set_zero('XY'))
        self.port.writes.clear()
        self.assertTrue(self.engine.travel_stale)
        result=await self.start(400)
        self.assertIn('ход',result['error'])
        self.assertEqual(self.port.writes,[])
        await request(self.app,url,data,expect=400)
        await request(self.app,url,{**data,'revision':self.engine.coordinate_revision})
        self.assertFalse(self.engine.travel_stale)
        self.assertTrue((await self.start(200))['success'])

    async def test_confirm_new_zero_after_stop(self):
        url='/api/controller-studio'
        self.engine.travel_limits=(-1,-1,150,180)
        self.engine.invalidate_coordinates()
        self.backend.job_session.cancel()
        self.port.position='100,100,0'
        data=dict(action='limits',limits=[-5,-3,50,80],revision=self.engine.coordinate_revision)
        await request(self.app,url,data,expect=400)
        await request(self.app,url,{**data,'at_next_zero':True})
        self.assertTrue(self.engine.travel_next_zero)
        await self.start(200,new_origin=True)
        self.assertEqual(self.engine.travel_limits,(-5,-3,50,80))
        self.assertFalse(self.engine.travel_next_zero)

    async def test_relative_sample_has_only_remaining_travel(self):
        self.engine.travel_limits=(-1,-1,150,180)
        self.port.position='100,0,0'
        await self.start(alignment_test=True)
        self.assertEqual(self.engine.travel_limits,(-101,-1,50,180))
        self.assertFalse(any(c.startswith(b'G1 ') for c in self.port.writes))


if __name__=='__main__':unittest.main()
