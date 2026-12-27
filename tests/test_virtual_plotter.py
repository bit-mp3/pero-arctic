"""Enter and leave a fully simulated session with all physical opens forbidden."""
from pathlib import Path
import asyncio
import threading
import tempfile
import unittest
from unittest.mock import patch
from test_native_print import request, wait_until, load_backend, configure_backend, SOURCE
from test_print_preflight import ROWS,SHEET
from serial_engine import SerialEngine
import virtual_plotter

API='/api/virtual-plotter'


class Bench(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        backend=self.backend=load_backend()
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        for obj,key,value in [(backend,'serial_engine',SerialEngine())]:
            stub=patch.object(obj,key,value)
            stub.start()
            self.addCleanup(stub.stop)
        for name in ('serial.Serial','serial.serial_for_url','serial.tools.list_ports.comports'):
            stub=patch(name,side_effect=AssertionError('No real hardware'))
            spy=stub.start()
            self.addCleanup(stub.stop)
            self.addCleanup(spy.assert_not_called)
        self.e=backend.serial_engine
        self.e.on_log=lambda *_:None
        configure_backend(backend,Path(folder.name),SOURCE,self_test=False)
        backend.disable_physical=True
        self.app=backend.make_app()
        self.app.freeze()
        self.session=backend.job_session
        self.e._job_cancelled.set()
        self.session.cancel()
        self.before=self.session.path.read_bytes()
        self.token=self.session.token()
        self.addCleanup(self.close)

    def close(self):
        if self.e.is_streaming:
            self.e.stop_stream()
            self.e._stream_thread.join(2)
        if self.e.virtual:virtual_plotter.detach(self.backend)
        self.assertEqual(self.session.path.read_bytes(),self.before)
        self.assertTrue(self.e._job_cancelled.is_set())
        self.assertEqual(self.session.phase,'cancelled')

    async def attach(self):
        cfg=await request(self.app,API,dict(action='connect',speed=24,contact=3))
        self.assertTrue(cfg['status']['virtual'])
        self.assertEqual(self.e.serial_port.paper.state,'Idle')
        self.assertEqual(self.session.phase,'idle')
        self.assertNotEqual(self.session.token(),self.token)

    async def test_stop_reports_contact_without_lifting_or_travelling(self):
        await self.attach()
        paper=self.e.serial_port.paper
        with self.e._lock:
            paper.work[:]=[12.,18.,5.]
        result=await request(self.app,'/api/stop-print',{})
        self.assertTrue(result['released'])
        self.assertIs(result['sim_pen_contact'],True)
        await asyncio.sleep(.2)
        self.assertEqual(paper.work,[12.,18.,5.])
        self.assertEqual(paper.touch_count,0)

    async def test_complete_real_flow_in_memory(self):
        self.e.completed_lines, self.e.sent_lines, self.e.total_lines = 3, 5, 15
        before=self.e.get_status()['progress']
        await self.attach()
        self.assertEqual(self.e.get_status()['progress']['total'],0)
        self.assertEqual(self.e.serial_port.paper.commands,[])
        rejected=await request(self.app,'/api/connect',dict(port='COM7'))
        self.assertFalse(rejected['success'])
        result=await request(self.app,'/api/compile-document',dict(text=dict(content='Аа',font_id='font_01',size=4),page=dict(width=210,height=297),view_only=True))
        self.assertTrue(result['gcode_full'])
        body=dict(sheet=dict(size=[210,297],origin=[0,0]),gcode=result['gcode_full'],print_session=self.session.token())
        pre=await request(self.app,'/api/print-preflight',body)
        self.assertTrue(pre['ready'])
        await request(self.app,'/api/start-print',dict(body,test_pass='frame',confirmed=True,ticket=pre['report']['ticket']))
        await wait_until(lambda:not self.e.is_streaming)
        self.e._stream_thread.join(1)
        self.assertEqual(self.session.phase,'complete')
        self.assertEqual((await request(self.app,API))['trace']['touches'],0)
        await request(self.app,'/api/start-print',dict(body,print_session=self.session.token()))
        await wait_until(lambda:not self.e.is_streaming)
        self.e._stream_thread.join(1)
        ink=(await request(self.app,API))['trace']
        self.assertGreater(ink['touches'],0)
        self.assertGreater(len(ink['points']),2)
        self.assertEqual(ink['position'],[0.,0.,0.])
        await request(self.app,API,dict(action='clear'))
        self.assertFalse((await request(self.app,API))['trace']['points'])
        await request(self.app,'/api/disconnect',{})
        self.assertIsNone(self.e.serial_port)
        self.assertFalse(self.e.virtual)
        self.assertEqual(self.e.get_status()['progress'],before)

    async def test_notebook_snapshot_has_ink_density_and_really_changes_sheets(self):
        await self.attach()
        body=dict(sheet=dict(size=[210,297],origin=[20,15]),print_session=self.session.token(),
                  simulation_paper={'kind':'lined','step':6.3,'top':3,'bottom':1.5,'rotation':0},
                  gcode=['G21','G90','G94','G1 Z0 F500','G1 X2 Y4 F800','G1 Z3.2 F500',
                         'G1 X7 Y4 F950','G1 Z5 F400','G1 X11 Y4 F800','G1 Z0 F500'])
        await request(self.app,'/api/start-print',body)
        await wait_until(lambda:not self.e.is_streaming)
        self.e._stream_thread.join(1)
        data=(await request(self.app,API+'?sheet=1'))['trace']
        self.assertEqual(data['paper']['kind'],'lined')
        self.assertEqual(data['paper']['step'],6.3)
        self.assertEqual(data['marker'],[31,19])
        self.assertEqual(data['origin'],[20,15])
        self.assertEqual(data['points'][0][:2],[22,19])
        runs=[r for r in data['points'] if r[0]!=r[2]]
        self.assertLess(runs[0][4],runs[-1][4])
        self.assertEqual(len((await request(self.app,API))['trace']['points'][0]),4)
        await request(self.app,'/api/start-print',dict(body,print_session=self.session.token(),page=1,
                      simulation_paper={'kind':'squared','step':1,'rotation':90}))
        await wait_until(lambda:not self.e.is_streaming)
        self.e._stream_thread.join(1)
        data2=(await request(self.app,API+'?sheet=1'))['trace']
        self.assertEqual(data2['paper']['step'],1)
        self.assertEqual(data2['paper']['rotation'],90)
        self.assertNotEqual(data['revision'],data2['revision'])
        self.assertEqual(data2['touches'],1)

    async def test_finish_only_at_confirmed_lift(self):
        await self.attach()
        result=await request(self.app,'/api/start-print',dict(gcode=ROWS*20,sheet=SHEET,print_session=self.session.token()))
        token=dict(print_session=result['print_session'])
        await request(self.app,'/api/finish-at-lift',token,expect=409)
        await wait_until(lambda:self.e.completed_lines>=2)
        await request(self.app,'/api/pause-print',dict(token,after_lift=True))
        await wait_until(lambda:self.e.is_paused and self.e.raised_at is not None)
        self.assertFalse(self.e._job_cancelled.is_set())
        before=self.e.sent_lines,self.e.stop_generation,self.e.coordinate_revision,tuple(self.e.wpos)
        with patch.object(self.e,'raised_at',(100,0,500)):
            self.assertFalse(self.e.finish_at_lift())
        success=await request(self.app,'/api/finish-at-lift',token)
        self.assertTrue(success['success'])
        self.e._stream_thread.join(1)
        self.assertEqual(self.session.phase,'cancelled')
        self.assertFalse(self.e._job_cancelled.is_set())
        self.assertTrue(self.e.is_connected)
        self.assertFalse(self.e.is_streaming or self.e.is_paused)
        self.assertFalse(self.e.stream_queue)
        self.assertLess(self.e.sent_lines,len(ROWS)*20)
        self.assertEqual(before,(self.e.sent_lines,self.e.stop_generation,self.e.coordinate_revision,tuple(self.e.wpos)))
        await request(self.app,'/api/resume-print',token,expect=409)

    async def test_pause_at_full_lift(self):
        await self.attach()
        result=await request(self.app,'/api/start-print',dict(gcode=ROWS*20,sheet=SHEET,print_session=self.session.token()))
        await wait_until(lambda:self.e.completed_lines>=2)
        token=dict(print_session=result['print_session'])
        scheduled=await request(self.app,'/api/pause-print',dict(token,after_lift=True))
        self.assertTrue(scheduled['success'])
        await wait_until(lambda:self.e.is_paused)
        n=self.e.sent_lines
        self.assertLess(n,len(ROWS)*20)
        self.assertEqual(self.e.completed_lines,n)
        self.assertEqual(self.e.state,'Idle')
        self.assertTrue(self.e.get_status()['pause_raised'])
        self.assertAlmostEqual(self.e.wpos[2],self.e.pen_up_z)
        await asyncio.sleep(.2)
        self.assertEqual(n,self.e.sent_lines)
        status=await request(self.app,'/api/resume-print',token)
        self.assertTrue(status['success'])
        await wait_until(lambda:self.e.sent_lines>n)
        await request(self.app,'/api/pause-print',token)
        self.assertTrue(self.e.is_paused)
        self.assertIsNone(self.e.lift_request)
        self.assertIsNone(self.e.raised_at)
        await request(self.app,'/api/stop-print',{})
        self.assertFalse(self.e.is_streaming)

    async def test_stops_and_restart_at_new_zero(self):
        await self.attach()
        result=await request(self.app,'/api/start-print',dict(gcode=ROWS*20,sheet=SHEET,print_session=self.session.token()))
        await wait_until(lambda:self.e.completed_lines>=2)
        token=dict(print_session=result['print_session'])
        await request(self.app,'/api/pause-print',token)
        await request(self.app,'/api/resume-print',token)
        stopped=await request(self.app,'/api/stop-print',{})
        self.assertTrue(stopped['released'],stopped)
        self.assertEqual(self.e.state,'Sleep')
        await request(self.app,'/api/start-print',dict(new_origin=True,gcode=ROWS,sheet=SHEET,print_session=self.session.token()))
        await wait_until(lambda:not self.e.is_streaming)
        self.e._stream_thread.join(1)
        self.assertEqual(self.session.phase,'complete')

    async def test_delayed_simulator_compile_cannot_change_real_pen(self):
        await self.attach()
        original=self.backend._compile_document
        entered,unlock=threading.Event(),threading.Event()
        def delayed(*args):
            entered.set()
            if not unlock.wait(5):raise TimeoutError()
            return original(*args)
        with patch.object(self.backend,'_compile_document',side_effect=delayed):
            work=asyncio.create_task(request(self.app,'/api/compile-document',
                dict(text=dict(content='test',font_id='font_01'),machine=dict(pen_up_z=1,pen_down_z=7,pen_speed=1240))))
            self.assertTrue(await asyncio.to_thread(entered.wait,3))
            await request(self.app,'/api/disconnect',dict(virtual_only=True))
            unlock.set()
            self.assertTrue((await work)['success'])
        self.assertEqual((self.e.pen_up_z,self.e.pen_down_z,self.e.pen_speed),(0.,5.,8000.))

    async def test_explicit_axis_checks_and_travel_limits(self):
        await self.attach()
        url='/api/axis-check'
        async def step(axis,offset,expected=200,**changes):
            info=await request(self.app,url)
            body=dict(info,axis=axis,step=offset,confirmed=True)
            body.update(changes)
            return await request(self.app,url,body,expect=expected)
        await step('Z',-.1,409)
        await step('Z',1,409)
        await step('X',1,409,confirmed=False)
        await step('X',1,409,link='previous-controller')
        await step('Y',5,409,port='COM4')
        self.assertFalse(self.e.serial_port.paper.commands)
        await step('Z',.1)
        await wait_until(lambda:self.e.wpos[2]==.1 and self.e.state=='Idle')
        await step('X',1,409)
        await step('Z',-.1)
        await wait_until(lambda:self.e.wpos[2]==0 and self.e.state=='Idle')
        await request(self.app,'/api/controller-studio',dict(action='limits',limits=[-2,-2,2,2]))
        await step('X',5,409)
        await step('X',1)
        await wait_until(lambda:self.e.wpos[0]==1 and self.e.state=='Idle')
        self.assertEqual(len(self.e.serial_port.paper.commands),3)

    async def test_measured_travel_applies_to_calibration_and_manual_jogs(self):
        await self.attach()
        await request(self.app,'/api/controller-studio',dict(action='limits',limits=[-2,-2,2,2]))
        for target in ('/api/jog','/api/paper-skew/jog'):
            await request(self.app,target,dict(dx=5),expect=409)
            self.assertFalse(self.e.serial_port.paper.commands)
        await request(self.app,'/api/paper-skew/jog',dict(dy=1,link='old'),expect=409)
        self.assertFalse(self.e.serial_port.paper.commands)
        await request(self.app,'/api/jog',dict(dx=1))
        await wait_until(lambda:self.e.wpos[0]==1 and self.e.state=='Idle')
        await request(self.app,'/api/paper-skew/jog',dict(dx=2),expect=409)
        await request(self.app,'/api/paper-skew/jog',dict(dx=1))
        await wait_until(lambda:self.e.wpos[0]==2 and self.e.state=='Idle')
        self.assertEqual(len(self.e.serial_port.paper.commands),2)

    async def test_bad_values_and_double_connect(self):
        for speed,contact in [(0,2),(1,10),(10,0),(40,3),(10,float('nan'))]:
            await request(self.app,API,dict(action='connect',speed=speed,contact=contact),expect=400)
        await self.attach()
        await request(self.app,API,dict(action='connect'),expect=400)
        self.assertFalse(self.e.serial_port.paper.commands)


if __name__=='__main__':unittest.main()
