"""No system port enumeration or physical port opens."""
import asyncio
import sys
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from tempfile import TemporaryDirectory
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'source'))
import controller_studio as cs
import plot_guard
from serial_engine import SerialEngine


def attached():
    engine=SerialEngine()
    engine.is_connected=True
    engine._parse_status_report('<Idle|WPos:0,0,0|Ov:100,100,100>')
    engine.port_name='COM7'
    engine.serial_port=SimpleNamespace(write=lambda d:len(d),is_open=False)
    return engine


class TestStudio(unittest.TestCase):
    def test_confirm_new_speed(self):
        e=attached()
        e.is_streaming=True
        session=SimpleNamespace(valid=lambda t:t==7)
        sent=[]
        e.serial_port.write=lambda v:sent.append(v) or len(v)
        for t,step in [(None,10),(8,-10),(7,-5),(7,False)]:
            with self.assertRaises(ValueError):cs.trim_feed(e,session,t,step)
        self.assertEqual(cs.trim_feed(e,session,7,10),110)
        self.assertEqual(e.get_status()['feed_override'],100)
        self.assertEqual(e.get_status()['feed_pending'],110)
        with self.assertRaises(ValueError):cs.trim_feed(e,session,7,10)
        e._parse_status_report('<Run|WPos:1,2,3|Pn:X|Ov:110,100,100>')
        self.assertEqual(e.pin_state,'X')
        self.assertEqual(cs.trim_feed(e,session,7,-10),100)
        e._parse_status_report('<Run|WPos:1,2,3|Ov:100,100,100>')
        self.assertEqual(e.pin_state,'')
        self.assertEqual(cs.trim_feed(e,session,7,0),100)
        self.assertEqual(sent,[b'\x91',b'\x92',b'\x90'])
        for val,step in [(50,-10),(150,10)]:
            e._parse_status_report(f'<Run|WPos:1,2,3|Ov:{val},100,100>')
            e.override_pending=None
            with self.assertRaises(ValueError):cs.trim_feed(e,session,7,step)
        e.override_time-=30
        with self.assertRaises(ValueError):cs.trim_feed(e,session,7,0)
        e._parse_status_report('<Run|WPos:1,2,3|Ov:120,100,100>')
        e._job_cancelled.set()
        with self.assertRaises(ValueError):cs.trim_feed(e,session,7,0)
        self.assertEqual(len(sent),3)

    def test_config(self):
        e=attached()
        current={str(k):'0' for k in (0,1,10,11,12,13,20,21,22,100,101)}
        current.update({'11':'0.010','12':'0.002'})
        with TemporaryDirectory() as root:
            folder=Path(root)/'backups'
            changes=[]
            def send(command):
                if command=='$$':
                    return '\n'.join('$'+k+'='+v for k,v in current.items())+'\nok'
                self.assertIn('$11=0.010',next(folder.glob('*.txt')).read_text())
                changes.append(command)
                k,v=command[1:].split('=')
                current[k]=v
                return 'ok'
            e.send_command=send
            edit=dict(key='11',port='COM7',value=.009,confirmed=True,previous=current.copy())
            for bad in [dict(key='21'),dict(key='1'),dict(confirmed=1),dict(value='0.010'),dict(value=1),
                        dict(value=float('nan')),dict(previous={}),dict(port='COM6')]:
                with self.assertRaises(ValueError):cs.set_config(e,{**edit,**bad},folder)
            self.assertEqual(changes,[])
            values,name=cs.set_config(e,edit,folder)
            self.assertEqual(values['11'],'0.009')
            self.assertEqual(changes,['$11=0.009'])
            self.assertTrue((folder/name).exists())
            with self.assertRaises(ValueError):cs.set_config(e,edit,folder)
            e.network_transport=True
            with self.assertRaises(ValueError):cs.read_config(e)

    def test_preflight(self):
        base=['; test','G21','G90','G94','G1 Z0.00 F500']
        tail=['G1 Z0 F1000']
        self.assertEqual(plot_guard.validate(base+['G1 X1 Y2','G1 Z2 F500','G4 P0.1','G1 X8 Y3 Z1.8 F600']+tail,0,2),9)
        for bad in ['$X','$SLP','G28','G91','G0 X400','G92 X2','G1 Z2.5','G1 X0 YNaN','G1 X10 E4','M3 S999',
                    'G1 X0.0 F0','G1 F100 X0 X1','G1 Y0\n$RST=*','G4 P500','G1 X9 Y4 F15001','G1 X5000']:
            with self.assertRaises(ValueError,msg=bad):plot_guard.validate(base+[bad]+tail,0,2)
        with self.assertRaises(ValueError):plot_guard.validate(base+['G1 Z2'],0,2)
        with self.assertRaises(ValueError):plot_guard.validate(['G21','G90','G1 X0 F500'],0,2,network=True)
        with self.assertRaises(ValueError):plot_guard.validate(['G21','G90','G1 X0 F500'],0,2)
        with self.assertRaises(ValueError):plot_guard.validate(['G21','G90','G94','G1 X0 F500'],0,2)
        for l in [[0,0,-1,-1],[0.,0.,1.],[-5,1,10,10],[0,0,float('nan'),5]]:
            with self.assertRaises(ValueError):cs.limits_from({'limits':l})
        limits=cs.limits_from({'limits':[-1,-1,100,100]})
        with self.assertRaises(ValueError):plot_guard.validate(base+['G1 X110 Y4']+tail,0,2,limits=limits)


class TestRecovery(unittest.IsolatedAsyncioTestCase):
    async def test_arm(self):
        e=attached()
        def info(port,sn):
            return SimpleNamespace(device=port,serial_number=sn,vid=0x1a86,pid=0x7523)
        p=[info('COM7','')]
        backend=SimpleNamespace(serial_engine=e,_connection_lock=asyncio.Lock(),_machine_busy=lambda:None)
        r=cs.USBRecovery(backend,lambda:p[:])
        with self.assertRaises(ValueError):r.arm()
        p[:]=[info('COM7','42'),info('COM9','42')]
        with self.assertRaises(ValueError):r.arm()
        p.pop()
        calls=[]
        def connect(port,baud,**kw):
            calls.append((port,baud,kw))
            return True
        e.connect=connect
        r.arm()
        e._job_cancelled.set()
        e.is_connected=False
        p[:]=[info('COM7','other'),info('COM9','42')]
        await asyncio.wait_for(r.task,4)
        self.assertEqual(calls,[('COM9',115200,dict(silent=True,probe_only=True))])
        self.assertEqual(r.phase,'restored')
        self.assertTrue(e._job_cancelled.is_set())
        self.assertFalse(e.is_streaming)


if __name__=='__main__':unittest.main()
