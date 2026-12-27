"""Delivery checks reach a loopback simulator only. COM and port discovery stay blocked."""
from _app_paths import SOURCE
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import runpy
import socket
import sys
import time
import unittest
from unittest.mock import MagicMock,patch

import serial.tools.list_ports
import fake_grbl
import studio_cli as cli
import studio_send as sender
import test_fake_grbl


class SendTests(unittest.TestCase):
    server=test_fake_grbl.LoopbackTests.server
    read=test_fake_grbl.LoopbackTests.read

    def setUp(self):
        test_fake_grbl.LoopbackTests.setUp(self)
        # Give loopback tests their own pair of Windows mutexes. A running
        # desktop session cannot affect the simulated transport or vice versa.
        identity=patch.dict(os.environ,USERNAME='arctic-test-'+self.tmp.name)
        identity.start()
        self.addCleanup(identity.stop)
        guard=patch.object(serial.tools.list_ports,'comports',side_effect=AssertionError('COM must be untouched'))
        spy=guard.start()
        self.addCleanup(guard.stop)
        self.addCleanup(spy.assert_not_called)
        self.source=self.tmp/'line.svg'
        self.source.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="100mm" height="100mm" viewBox="0 0 100 100">'
                               '<path d="M1 2 L7 3 L8 9 L11 4 M7 12 L14 13"/></svg>',encoding='utf-8')
        self.profile=self.tmp/'test.json'
        self.options=dict(mode='grbl_z',xmin=0,xmax=100,ymin=0,ymax=100,up=0,down=4,feed=750)
        self.counter=0

    def execute(self,*args,code=0):
        with contextlib.redirect_stdout(io.StringIO()) as output:
            status=cli.main([*map(str,args),'--out',str(self.tmp/'results')])
        report=json.loads(output.getvalue())
        self.assertEqual(status,code,str(report)[:1200])
        self.assertEqual(status,report['exit_code'])
        self.assertEqual(code==0,report['success'])
        return report

    def configure(self,target=None,mode='grbl_z'):
        self.counter+=1
        self.options.update(mode=mode)
        if mode=='grbl_servo':
            self.options.update(high=870,low=490)
        self.profile.write_text(json.dumps(self.options),encoding='utf-8')
        self.path=self.tmp/f'plan{self.counter}.json'
        self.used=self.path.with_name(self.path.name+'.used')
        self.common=['--profile',self.profile,'--tcp','127.0.0.1:'+str(target['port'] if target else 9780),
                     '--origin-wco=12,-7,3']
        self.common.extend(['--travel-only'] if mode=='grbl_z' else ['--draw','--pen-only'])
        self.pre=[self.source,'--prepare-send',self.path,'--format','pdf,gcode']

    def prepare(self,target=None,mode='grbl_z'):
        self.configure(target,mode)
        with patch.object(socket.socket,'connect',side_effect=AssertionError('No connection during preparation')) as spy:
            result=self.execute(*self.pre,*self.common)
            spy.assert_not_called()
        doc=result['documents'][0]
        self.assertTrue(self.path.is_file())
        self.assertFalse(self.used.exists())
        self.plan=doc['motion_plan']
        self.gcode=Path(next(v for v in doc['outputs'] if v.endswith('.gcode'))).read_text('ascii')
        raw=self.path.read_bytes()
        self.assertEqual(hashlib.sha256(raw).hexdigest(),self.plan['sha256'])
        self.assertEqual(hashlib.sha256(self.gcode.encode('ascii')).hexdigest(),self.plan['program_sha256'])
        self.send=['--send-plan',self.path,'--confirm-motion',self.plan['sha256']]

    def test_delivery_matches_export_and_no_replay(self):
        for mode in ('grbl_z','grbl_servo','grbl_valve'):
            with self.subTest(mode=mode):
                with self.server('--speed-factor','10') as target:
                    self.prepare(target,mode)
                    result=self.execute(*self.send,*self.common)
                trace=self.read()
                self.assertEqual(trace['commands'],['$$']+self.gcode.splitlines())
                self.assertEqual(result['controller']['span_mm'],[210,297])
                self.assertEqual(result['last_work_mm'],[14.,13.,0.])
                self.assertEqual(result['phase'],'done')
                self.assertEqual(trace['state'],'Idle')
                self.assertEqual(trace['work_mm'],[14.,13.,0.])
                self.assertEqual(self.plan['commands'],result['acknowledged_commands'])
                self.assertEqual(result,json.loads(Path(result['report']).read_text('utf-8')))
                self.assertTrue(self.used.is_file())
                again=self.execute(*self.send,*self.common,code=2)
                self.assertIn('already',again['error'])

    def test_validation_precedes_connection(self):
        self.prepare()
        attempts=[self.send[:2]+self.common,self.send[:-1]+['0'*64]+self.common,
                  self.send+self.common[:-1],self.send+self.common+['--draw'],self.send+self.common+['--feed','10'],
                  self.send+self.common+['--overwrite'],self.send+self.common+['--device','COM1'],
                  self.send+self.common+['--tcp','127.0.0.1:8888'],self.send+self.common+['--fake-grbl'],
                  self.send+self.common+['--origin-wco=12,-7,4'],self.send+self.common+['--wco','12,-7,3'],
                  self.send+self.common[:-2]+['--origin-wco=1,2,3','--travel-only'],
                  self.send+self.common[:3]+['127.0.0.1:9888']+self.common[4:],
                  self.send+self.common[:3]+['8.8.8.8:9780']+self.common[4:]]
        with patch.object(socket.socket,'connect',side_effect=AssertionError('Unexpected connection')) as spy:
            for args in attempts:
                with self.subTest(args=args):
                    self.execute(*args,code=2)
            for key,value in [('xmax',200),('up',2),('feed',810),('return_home',True)]:
                self.profile.write_text(json.dumps(dict(self.options,**{key:value})),encoding='utf-8')
                self.execute(*self.send,*self.common,code=2)
            self.profile.write_text(json.dumps(self.options),encoding='utf-8')
            self.assertFalse(self.used.exists())
            spy.assert_not_called()

    def test_rebuild_refuses_modified_plans_even_with_new_digest(self):
        self.prepare()
        data=json.loads(self.path.read_bytes())
        with patch.object(socket.socket,'connect',side_effect=AssertionError('Unexpected connection')) as spy:
            for key,value in [('commands',['$X']),('program_sha256','1'*64),('extra','G28'),
                              ('created_unix',int(time.time())-sender.TTL-1),('bounds_mm',[0,0,10,10]),
                              ('strokes',[[[250,1],[9,9]]]),('strokes',[[[1,2],[5,4]]]),('strokes',[[[True,1]]])]:
                raw=sender.canonical(dict(data,**{key:value}))+b'\n'
                self.path.write_bytes(raw)
                with self.subTest(key=key):
                    self.execute(*self.send[:-1],hashlib.sha256(raw).hexdigest(),*self.common,code=2)
            spy.assert_not_called()
            self.assertFalse(self.used.exists())

    def test_invalid_profiles_bounds_and_pages(self):
        self.configure()
        for change in (dict(mode='marlin_z'),dict(xmax=12),dict(return_home=True),dict(ymin=1)):
            self.profile.write_text(json.dumps(dict(self.options,**change)),encoding='utf-8')
            result=self.execute(*self.pre,*self.common,code=1 if change==dict(xmax=12) else 2)
            self.assertFalse(self.path.exists())
        self.configure()
        self.execute(*self.pre,*self.common[:-1],'--draw',code=2)
        self.configure(mode='grbl_servo')
        self.execute(*self.pre,*self.common[:-1],code=2)
        other=self.tmp/'multi.txt'
        other.write_text('First\fSecond',encoding='utf-8')
        self.execute(other,*self.pre[1:],*self.common,code=1)
        self.assertFalse(self.path.exists())
        result=self.execute(other,*self.pre[1:],*self.common,'--pages','2')
        self.assertEqual(result['documents'][0]['motion_plan']['page'],2)

    def test_handshake_rejects_origin_wco_switches_and_overrides_before_motion(self):
        for flag,value in [('--wpos','0,0.2,0'),('--wpos','0,0,1'),('--wco','2,3,4'),
                           ('--ov','110,100,100'),('--pins','X'),('--initial-state','Alarm'),
                           ('--position-report','no-wco')]:
            with self.subTest(flag=flag,value=value):
                with self.server(flag,value) as target:
                    self.prepare(target)
                    result=self.execute(*self.send,*self.common,code=1)
                self.assertEqual(result['phase'],'failed')
                self.assertEqual(self.read()['commands'],[])
                self.assertFalse(any(e['type']=='reset' for e in self.read()['events']))

    def test_explicit_work_coordinates_with_reversed_axes(self):
        self.options.update(flip_x=True,flip_y=True,xmin=-100,ymin=-100,xmax=0,ymax=0)
        with self.server('--position-report','wpos') as target:
            self.prepare(target)
            result=self.execute(*self.send,*self.common)
        self.assertEqual(self.plan['expected_end_mm'],[-14,-13,0])
        self.assertEqual(self.read()['work_mm'],[-14,-13,0])
        self.assertEqual(result['last_work_mm'],[-14,-13,0])

    def test_controller_limits_units_and_laser_mode_stop_before_motion(self):
        original=fake_grbl.Simulator.reply
        for key,bad in [('13',1),('32',1),('130',55),('131',99),('111',80),('30',600)]:
            def changed(sim,line,*args):
                if line.startswith('$'+key+'='):
                    line='$'+key+'='+str(bad)
                return original(sim,line,*args)
            with self.subTest(key=key),patch.object(fake_grbl.Simulator,'reply',changed):
                with self.server() as target:
                    self.prepare(target,'grbl_servo')
                    result=self.execute(*self.send,*self.common,code=1)
                self.assertEqual(result['phase'],'failed')
                self.assertEqual(self.read()['commands'],['$$'])
                self.assertEqual(self.read()['resets'],0)

    def test_wrong_reported_endpoint_fails_even_after_all_acknowledgements(self):
        original=fake_grbl.Simulator.status
        def incorrect(sim):
            return original(sim).replace('MPos:26.000,6.000','MPos:25.000,6.000')
        with patch.object(fake_grbl.Simulator,'status',incorrect),self.server() as target:
            self.prepare(target)
            result=self.execute(*self.send,*self.common,code=1)
        self.assertIn('endpoint',result['error'])
        self.assertEqual(result['acknowledged_commands'],self.plan['commands'])
        self.assertEqual(self.read()['commands'],['$$']+self.gcode.splitlines())

    def test_mock_desktop_interlock_is_exclusive_before_any_com_query(self):
        if sys.platform!='win32':
            self.skipTest('Windows desktop mutex')
        import ctypes
        kernel=MagicMock()
        kernel.CreateMutexW.side_effect=[100,101]
        with patch.object(ctypes,'WinDLL',return_value=kernel),patch.object(ctypes,'get_last_error',side_effect=[0,183]):
            with self.assertRaisesRegex(ValueError,'Close the Arctic'):
                with sender.exclusive_device(dict(type='serial',device='COM1')):
                    self.fail('Desktop is already running.')
        self.assertEqual(kernel.CloseHandle.call_count,2)

    def test_faults_stop_without_homing_unlock_or_restart(self):
        for failure in ('alarm','reset','error','disconnect'):
            with self.subTest(failure=failure):
                with self.server('--fault',failure,'--fault-at','7') as target:
                    self.prepare(target)
                    result=self.execute(*self.send,*self.common,code=1)
                self.assertEqual(result['phase'],'failed')
                self.assertEqual(result['acknowledged_commands'],5)
                self.assertEqual(self.read()['commands'],['$$']+self.gcode.splitlines()[:6])

    def test_interrupt_and_windowless_cancel(self):
        for key in ('keyboard','file'):
            with self.subTest(key=key):
                with self.server('--ack-delay','42') as target:
                    self.prepare(target)
                    cancel=self.tmp/f'{key}.cancel'
                    def interrupt():
                        time.sleep(.16)
                        if key=='keyboard':
                            raise KeyboardInterrupt
                        cancel.touch()
                    with patch.object(sender,'_wait_tick',side_effect=interrupt):
                        result=self.execute(*self.send,*self.common,'--cancel-file',cancel,code=130)
                trace=self.read()
                self.assertEqual(result['phase'],'cancelled')
                self.assertTrue(any(e['type']=='reset' for e in trace['events']))
                self.assertGreater(len(trace['commands']),0)
                self.assertLess(len(trace['commands']),self.plan['commands'])
                self.assertEqual(trace['commands'],(['$$']+self.gcode.splitlines())[:len(trace['commands'])])

    def test_frozen_without_console_writes_status_even_for_errors(self):
        self.prepare()
        sentinel=self.tmp/'cancel'
        sentinel.touch()
        with patch.object(sys,'frozen',True,create=True),patch.object(sys,'stdout',None):
            status=cli.main([*map(str,self.send+self.common),'--out',str(self.tmp),'--cancel-file',str(sentinel)])
            self.assertEqual(cli.main(['--bogus','--out',str(self.tmp)]),2)
        self.assertEqual(status,2)
        self.assertFalse(self.used.exists())
        self.assertIn('Cancellation',json.loads((self.tmp/'arctic-report.json').read_text('utf-8'))['error'])
        self.assertIn('unrecognized',json.loads((self.tmp/'arctic-report-2.json').read_text('utf-8'))['error'])

    def test_windowless_launcher_two_invocations_end_to_end(self):
        launcher=(SOURCE / 'desktop_launcher.py')
        def launch(*args):
            cmd=[str(launcher),'--studio-cli',*map(str,args),'--out',str(self.tmp/'launcher')]
            with patch.object(sys,'argv',cmd),patch.object(sys,'frozen',True,create=True),\
                    patch.object(sys,'stdout',None),patch.object(sys,'stderr',None),\
                    patch.dict(os.environ,{'LOCALAPPDATA':str(self.tmp)}),self.assertRaises(SystemExit) as end:
                runpy.run_path(str(launcher),run_name='__main__')
            self.assertEqual(end.exception.code,0)
        with self.server() as target:
            self.configure(target)
            launch(*self.pre,*self.common)
            folder=self.tmp/'launcher'
            preview=json.loads((folder/'arctic-report.json').read_text('utf-8'))
            digest=preview['documents'][0]['motion_plan']['sha256']
            launch('--send-plan',self.path,'--confirm-motion',digest,*self.common)
        receipt=json.loads((folder/'arctic-report-2.json').read_text('utf-8'))
        self.assertEqual(receipt['phase'],'done')
        self.assertEqual(receipt['plan']['sha256'],digest)
        self.assertEqual(self.read()['commands'][1:],(folder/'line-p001.gcode').read_text('ascii').splitlines())


if __name__=='__main__':
    unittest.main()
