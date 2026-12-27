"""GRBL test bench, including both Arctic TCP clients on random local ports."""
from _app_paths import SOURCE
import contextlib
import io
import json
from pathlib import Path
import queue
import socket
import subprocess
import sys
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import serial

import fake_grbl
import studio_cli
from controller_studio import trim_feed
from device_profiles import program
from device_sender import Driver
from serial_engine import SerialEngine


def arguments(*args):
    return studio_cli.parser().parse_args(['--fake-grbl','--capture','trace.json','--timeout','8',*args])


class StateTests(unittest.TestCase):
    def make(self,*args):
        self.time=0.
        self.sim=fake_grbl.Simulator(fake_grbl.config(arguments(*args)),clock=lambda:self.time)
        return self.sim

    def send(self,data=b'',dt=0.):
        self.time+=dt
        self.sim.tick()
        self.sim.receive(data)
        return self.sim.flush().decode('ascii').splitlines()

    def test_fragmentation_wco_and_inline_realtime(self):
        sim=self.make('--wco','12,-7,3')
        self.assertIn('MPos:12.000,-7.000,3.000',self.send(b'?')[0])
        self.assertEqual(self.send(b'G21\r\nG90\nG1X1.'),['ok','ok'])
        ack,status=self.send(b'25Y3.5F800\n?')
        self.assertEqual(ack,'ok')
        self.assertIn('MPos:13.250,-3.500,3.000',status)
        self.assertIn('WCO:12.000,-7.000,3.000',status)
        self.assertIn('Ov:100,100,100',status)
        self.assertEqual(self.send(b'G92 X0Y0\n'),['ok'])
        self.assertEqual(sim.work,[0.,0.,0.])
        self.assertEqual(sim.wco,[13.25,-3.5,3.])
        self.assertEqual(self.send(b'$J=G21 G91 X2 Y-2 F100\r'),['ok'])
        self.assertEqual(sim.work,[2.,-2.,0.])
        self.assertEqual(self.send(b'G20 G91\nG1 X1 Y2\n'),['ok','ok'])
        self.assertEqual(sim.work,[27.4,48.8,0.])
        self.assertIn('G20 G91',self.send(b'$G\n')[0])
        self.assertIn('[G54:',self.send(b'$#\n')[0])
        self.assertIn('[VER:',self.send(b'$I\n')[0])
        self.assertIn('$100=80',self.send(b'$$\n'))
        self.assertEqual(self.send(b'$1=255\nG1 X__noop__\n'),['error:3','error:1'])

    def test_planner_delay_hold_resume_overrides_and_reset(self):
        sim=self.make('--realtime','--ack-delay','20')
        self.assertEqual(self.send(b'G1 X100 F600\n'),[])
        self.assertIn('Run',self.send(b'?')[0])
        self.assertEqual(self.send(dt=.02),['ok'])
        self.assertAlmostEqual(sim.work[0],.2)
        self.assertIn('<Hold:0',self.send(b'!?',dt=.98)[0])
        self.assertAlmostEqual(sim.work[0],10.)
        self.send(dt=20.)
        self.assertAlmostEqual(sim.work[0],10.)
        status=self.send(b'~\x91\x96\x9b?')[0]
        self.assertIn('Ov:110,50,90',status)
        self.assertIn('FS:660,',status)
        self.send(dt=1.)
        self.assertAlmostEqual(sim.work[0],21.)
        self.assertIn('Grbl',self.send(b'!\x18')[0])
        self.assertEqual(sim.state,'Alarm')
        self.assertEqual(sim.ov,[100,100,100])
        self.send(dt=100)
        self.assertAlmostEqual(sim.work[0],21.)
        self.assertEqual(sim.snapshot()['motion_count'],0)
        self.assertEqual(sim.resets,1)
        self.assertEqual(sim.commands,['G1 X100 F600'])

    def test_wpos_status_and_wake_from_sleep(self):
        sim=self.make('--position-report','wpos','--wpos','1,2,3','--ov','90,25,120')
        status=self.send(b'?')[0]
        self.assertIn('WPos:1.000,2.000,3.000',status)
        self.assertNotIn('MPos:',status)
        self.assertIn('Ov:90,25,120',status)
        self.assertIn('Sleeping',self.send(b'$SLP\n')[0])
        self.assertIn('Sleep',self.send(b'?')[0])
        self.assertEqual(self.send(b'G1 X0 Y0\n'),['error:9'])
        self.send(b'\x18')
        self.assertIn('Alarm',self.send(b'?')[0])
        self.send(b'$X\n')
        self.assertEqual(sim.work,[1.,2.,3.])
        self.assertIn('Idle',self.send(b'?')[0])

    def test_temporary_and_persistent_offsets_preserve_machine_position(self):
        sim=self.make('--wco','5,2,4')
        self.send(b'G1 X10 Y20 Z2 F600\nG92 X0 Y0\n')
        self.assertEqual(sim.snapshot()['machine_mm'],[15.,22.,6.])
        self.assertEqual(sim.wco,[15.,22.,4.])
        self.assertIn('[G92:10.000,20.000,0.000]',self.send(b'$#\n'))
        self.send(b'G10 L20 P1 X3\n')
        self.assertEqual(sim.g54,[2.,2.,4.])
        self.assertEqual(sim.work,[3.,0.,2.])
        self.send(b'G92.1\n')
        self.assertEqual(sim.work,[13.,20.,2.])
        self.assertEqual(sim.wco,sim.g54)
        self.send(b'G92 Y1\n\x18')
        self.assertEqual(sim.work,[13.,20.,2.])
        self.assertEqual(sim.snapshot()['machine_mm'],[15.,22.,6.])
        self.assertEqual(sim.g92,[0.,0.,0.])

    def test_timing_queue_and_fault_injection(self):
        sim=self.make('--speed-factor','10')
        replies=self.send(b'G91\n'+b'G1 X1 F60\n'*20)
        self.assertEqual(len(replies),1+fake_grbl.PLANNER)
        self.assertTrue(sim.pending)
        self.send(dt=.25)
        self.assertAlmostEqual(sim.work[0],2.5)
        self.send(dt=3.)
        self.assertAlmostEqual(sim.work[0],20.)
        self.assertEqual(sim.state,'Idle')
        self.assertEqual(sim.sent,21)
        self.assertEqual(self.send(b'G4 P2\n'),['ok'])
        self.send(dt=.1)
        self.assertEqual(sim.state,'Run')
        self.send(dt=.15)
        self.assertEqual(sim.state,'Idle')
        sim=self.make('--fault','hold','--fault-at','2')
        self.send(b'G1 X5\nG1 X9\n')
        self.assertEqual(sim.work[0],5.)
        self.assertEqual(sim.state,'Hold:0')
        self.send(b'~')
        self.send(dt=.01)
        self.assertEqual(sim.work[0],9.)
        sim=self.make('--fault','silence','--fault-at','1')
        self.assertEqual(self.send(b'G1 X20\n?'),[])
        self.assertTrue(sim.triggered)
        self.assertEqual(sim.work[0],0.)
        self.assertIn('Grbl',self.send(b'\x18')[0])

    def test_endpoint_rules_and_limits(self):
        for options in (['--port','23'],['--timeout','0'],['--wpos','0,0,nan'],
                        ['--ov','10,33,10'],['--fault-at','1'],['--fault','reset'],
                        ['--speed-factor','0'],['--pins','XX']):
            with self.subTest(options=options),self.assertRaises(ValueError):
                fake_grbl.config(arguments(*options))
        self.make()
        with self.assertRaises(ValueError):
            self.send(b'X'*128)
        self.make()
        with self.assertRaises(ValueError):
            self.send(b'ARCTIC/1 000000000000\n')
        self.assertEqual(self.sim.commands,[])


class LoopbackTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.tmp=Path(temp.name)
        self.trace=self.tmp/'trace.json'
        self.report=self.tmp/'report.json'
        guard=patch.object(serial.Serial,'open',side_effect=AssertionError('No physical COM port'))
        spy=guard.start()
        self.addCleanup(guard.stop)
        self.addCleanup(spy.assert_not_called)
        opts=studio_cli.page_profile(studio_cli.profile_options(arguments()),100.,100.)
        self.job=program([[[0.,0.],[10.,10.]],[[10.,10.],[20.,20.]]],opts)

    @contextlib.contextmanager
    def server(self,*opts):
        ports=queue.Queue()
        result=[]
        args=arguments('--overwrite',*opts)
        def run():
            result.append(fake_grbl.serve(args,self.trace,ports.put))
        server=threading.Thread(target=run,daemon=True)
        server.start()
        port=ports.get(timeout=3)
        try:
            self.assertEqual(self.read()['phase'],'waiting')
            yield {'host':'127.0.0.1','port':port,'type':'tcp'}
        finally:
            server.join(10)
            self.assertFalse(server.is_alive())
            self.assertTrue(result and result[0]['success'],result)
            self.assertEqual(result[0]['simulator']['host'],'127.0.0.1')

    def read(self):
        return json.loads(self.trace.read_text('utf-8'))

    def run_job(self,*options):
        with self.server(*options) as target:
            driver=Driver()
            driver.start(self.job,target)
            driver.worker.join(7)
            self.assertFalse(driver.active)
        return driver.status(),self.read()

    def test_profile_client_with_real_tcp(self):
        status,trace=self.run_job('--speed-factor','10','--ack-delay','2')
        self.assertEqual(status['phase'],'done')
        self.assertEqual(trace['acknowledged'],len(self.job.commands))
        self.assertEqual(trace['work_mm'],[20.,20.,0.])
        self.assertEqual(trace['machine_mm'],[32.,13.,3.])
        self.assertEqual(trace['state'],'Idle')
        self.assertTrue(any(event['detail'].startswith('<Run') for event in trace['events']
                            if event['type']=='status'))

    def test_native_client_over_local_tcp(self):
        with self.server('--speed-factor','15') as target:
            engine=SerialEngine()
            engine.simulation_only=True
            with contextlib.redirect_stdout(io.StringIO()):
                try:
                    self.assertTrue(engine.connect('simulator',network=target),engine.last_error)
                    self.assertEqual(engine.wco,[12.,-7.,3.])
                    self.assertEqual(engine.wpos,[0.,0.,0.])
                    self.assertTrue(engine.start_stream(list(self.job.commands)))
                    deadline=time.monotonic()+6
                    while engine.is_streaming and time.monotonic()<deadline:
                        time.sleep(.025)
                    self.assertFalse(engine.is_streaming)
                    self.assertEqual(engine.completed_lines,len(self.job.commands))
                    self.assertEqual(engine.wpos,[20.,20.,0.])
                finally:
                    engine.disconnect()
        self.assertEqual(self.read()['commands'],list(self.job.commands))

    def test_injected_interruptions_prevent_completion(self):
        for failure in ('alarm','reset','error','disconnect'):
            with self.subTest(failure=failure):
                status,trace=self.run_job('--fault',failure,'--fault-at','6')
                self.assertEqual(status['phase'],'failed')
                self.assertEqual(status['completed'],5)
                self.assertEqual(trace['phase'],'interrupted')
                self.assertTrue(trace['fault_triggered'])
                self.assertEqual(trace['commands'],list(self.job.commands[:6]))
                self.assertEqual(trace['acknowledged'],5)
                if failure!='disconnect':
                    self.assertTrue(any(e['type']=='reset' for e in trace['events']))

    def test_native_pause_override_resume_and_emergency_stop(self):
        def wait_until(condition,seconds=2.):
            deadline=time.monotonic()+seconds
            while not condition() and time.monotonic()<deadline:
                time.sleep(.015)
            self.assertTrue(condition())
        session=SimpleNamespace(valid=lambda key:key=='offline')
        with self.server('--speed-factor','2') as target:
            engine=SerialEngine()
            engine.simulation_only=True
            with contextlib.redirect_stdout(io.StringIO()):
                try:
                    self.assertTrue(engine.connect('simulator',network=target),engine.last_error)
                    self.assertTrue(engine.start_stream(['G21','G90','G1 X100 Y0 F1200']))
                    wait_until(lambda:engine.state=='Run')
                    self.assertTrue(engine.pause_stream())
                    wait_until(lambda:engine.state=='Hold:0')
                    frozen=engine.wpos[:]
                    self.assertEqual(trim_feed(engine,session,'offline',10),110)
                    wait_until(lambda:engine.feed_override==110 and engine.override_pending is None)
                    self.assertEqual(engine.wpos,frozen)
                    self.assertTrue(engine.resume_stream())
                    wait_until(lambda:engine.state=='Run' and engine.wpos[0]>frozen[0])
                    wait_until(lambda:not engine.is_streaming,3.5)
                    self.assertEqual(engine.wpos,[100.,0.,0.])
                    wait_until(lambda:engine.feed_override==100)
                    self.assertTrue(engine.start_stream(['G1 X0 Y0 F600']))
                    wait_until(lambda:engine.state=='Run' and engine.wpos[0]<100.)
                    self.assertTrue(engine.stop_stream())
                    wait_until(lambda:engine.state=='Alarm')
                    self.assertFalse(engine.resume_stream())
                finally:
                    engine.disconnect()
        trace=self.read()
        kinds=[event['type'] for event in trace['events']]
        self.assertIn('hold',kinds)
        self.assertIn('resume',kinds)
        self.assertEqual(kinds.count('override'),2)
        self.assertEqual(trace['resets'],1)
        self.assertTrue(0<trace['work_mm'][0]<100)
        self.assertEqual(trace['commands'],['G21','G90','G1 X100 Y0 F1200','G1 X0 Y0 F600'])
        self.assertEqual(trace['motion_count'],0)

    def test_client_rejects_bad_origin_limits_and_unknown_offset(self):
        for opts in (['--wpos','1,0,0'],['--pins','X'],['--initial-state','Alarm'],
                     ['--position-report','no-wco']):
            with self.subTest(options=opts):
                status,trace=self.run_job(*opts)
                self.assertEqual(status['phase'],'failed')
                self.assertEqual(trace['commands'],[])
                self.assertGreater(trace['status_queries'],0)

    def test_windowless_launch_trace_and_conflict(self):
        cmd=[sys.executable,'-B',str((SOURCE / 'desktop_launcher.py')),
             '--studio-cli','--fake-grbl','--port','0','--timeout','8','--capture',str(self.trace),
             '--report',str(self.report)]
        with subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=subprocess.PIPE) as process:
            deadline=time.monotonic()+4
            while not self.trace.exists() and time.monotonic()<deadline:
                time.sleep(.025)
            boot=self.read()
            self.assertEqual(boot['phase'],'waiting')
            self.assertEqual(boot['host'],'127.0.0.1')
            with socket.create_connection(('127.0.0.1',boot['port']),timeout=2) as client:
                client.sendall(b'?G21\nG90\nG1 X20 Y50 F900\n?')
                data=b''
                while data.count(b'\n')<5:
                    chunk=client.recv(4096)
                    self.assertTrue(chunk)
                    data+=chunk
                self.assertEqual(data.count(b'ok\r\n'),3)
                self.assertIn(b'MPos:32.000,43.000,3.000',data)
            stdout,stderr=process.communicate(timeout=5)
            self.assertEqual(process.returncode,0,stderr[:250])
            self.assertEqual(self.read()['phase'],'closed')
            self.assertEqual(json.loads(stdout)['simulator']['received'],3)
            self.assertEqual(json.loads(self.report.read_text('utf-8'))['simulator']['port'],boot['port'])
        before=self.trace.read_bytes()
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(studio_cli.main(['--fake-grbl','--capture',str(self.trace)]),2)
            self.assertEqual(studio_cli.main(['--fake-grbl','--overwrite','--capture',str(self.trace),
                                              '--report',str(self.trace)]),2)
        self.assertEqual(before,self.trace.read_bytes())


if __name__=='__main__':
    unittest.main()

