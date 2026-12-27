"""Bounds, calibration, stale previews and dry runs on a memory-only controller."""
import asyncio
import math
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from test_native_print import request, wait_until, load_backend, configure_backend, SOURCE
from test_print_safety import connected
import plot_guard
from print_preflight import Footprint, inspect, Tickets

HEADER=['G21','G90','G94','G1 Z0 F500']
ROWS=HEADER+['G1 X-3 Y-2 F1000','G1 Z3 F500','G4 P0.1','G1 X40 Y50 F900','G1 X61 Y75 Z4 F700',
             'G1 Z0 F500','G1 X0 Y0 F1000']
SHEET=dict(size=[210,297],origin=[5,6])
PROFILE=(0,5,500,None,False)


class Geometry(unittest.TestCase):
    def test_signed_origin_and_partial(self):
        full,unchanged=inspect(ROWS,SHEET,None,None,PROFILE)
        self.assertIs(unchanged,ROWS)
        self.assertEqual(full['extent'],[2,4,66,81])
        self.assertEqual(full['clearance'],[2,4,144,216])
        self.assertEqual(full['first'],[2,4])
        self.assertEqual(full['origin'],[5,6])
        part,_=inspect(ROWS,dict(SHEET,anchor=[12,10]),None,None,PROFILE)
        self.assertEqual(part['first'],[14,14])
        self.assertEqual(part['origin'],[17,16])

    def test_dry_keeps_pen_up_and_original_xy(self):
        for mode in ('frame','travel'):
            report,result=inspect(ROWS,SHEET,None,None,PROFILE,mode)
            self.assertTrue(report['ok'])
            self.assertEqual([x for x in result if 'Z' in x],['G1 Z0.00 F500'])
            self.assertFalse(any(x.startswith('G4') for x in result))
            self.assertEqual(result[-1],'G1 X0.000 Y0.000 F1200')
            self.assertIn('G1 X61.000 Y75.000', '\n'.join(result))
            if mode=='travel':self.assertIn('G1 X40.000 Y50.000 F900',result)
            else:self.assertIn('G1 X-3.000 Y75.000 F1200',result)

    def test_outside_on_each_side_and_nan_blocked(self):
        for x,y in [(-6,0),(0,-7),(206,0),(0,292)]:
            outside=HEADER+[f'G1 X{x} Y{y} F700','G1 X0 Y0 F800']
            report,_=inspect(outside,SHEET,None,None,PROFILE,'preview')
            self.assertFalse(report['ok'])
            for mode in ('check','frame','travel'):
                with self.assertRaisesRegex(ValueError,'выходит за лист'):
                    inspect(outside,SHEET,None,None,PROFILE,mode)
        for value in (float('nan'),-1,True,0,'297'):
            with self.assertRaises(ValueError):Footprint(dict(SHEET,size=[210,value]))
        with self.assertRaises(ValueError):inspect(ROWS,SHEET,None,None,(0,5,500,(0,0,180,180),False))

    def test_measured_grid_and_rotated_corners(self):
        shift=[12,10]
        for frame in [None,((300,100),(-1,1))]:
            for grid in [None,{'matrix':[.99,.021,-.014,1.02]}]:
                cal=SimpleNamespace(active=True,grid=grid,angle=-1.2)
                fp=Footprint(dict(SHEET,anchor=shift),cal,frame)
                for x,y in [(0,0),(50.,145.),(205.,295.)]:
                    self.assertLess(math.dist(fp.sheet(*fp.xy_at(x,y)),(x,y)),1e-8)
        # When mapping a sheet rotated 45 degrees, the fitted frame corners can
        # exceed travel even if the diagonal ink itself fits.
        grid=SimpleNamespace(active=True,grid=None,angle=45)
        lines=HEADER+['G1 X0 Y0 F500','G1 X0 Y100 F500','G1 X0 Y0 F500']
        with self.assertRaisesRegex(ValueError,'вне заданного хода'):
            inspect(lines,SHEET,grid,None,(0,5,500,(-10,-10,10,120),False),'frame')

    def test_ticket_replay_and_expiry(self):
        tickets=Tickets()
        token=tickets.issue(b'payload')
        tickets.consume(token,b'payload')
        with self.assertRaises(ValueError):tickets.consume(token,b'payload')
        with patch('print_preflight.time.monotonic',return_value=1):token=tickets.issue(b'a')
        with patch('print_preflight.time.monotonic',return_value=121):
            with self.assertRaises(ValueError):tickets.consume(token,b'a')


class EndToEnd(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.engine,self.port=connected()
        self.backend=load_backend()
        folder=TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        mock=patch.object(self.backend,'serial_engine',self.engine)
        mock.start()
        self.addCleanup(mock.stop)
        configure_backend(self.backend,Path(folder.name),SOURCE,self_test=False)
        self.app=self.backend.make_app()
        self.app.freeze()
        self.body=dict(sheet=SHEET,gcode=ROWS,print_session=self.backend.job_session.token())

    async def preview(self):
        data=await request(self.app,'/api/print-preflight',self.body)
        self.assertTrue(data['ready'])
        return dict(self.body,test_pass='travel',confirmed=True,ticket=data['report']['ticket'])

    async def test_report_and_raised_only_start(self):
        body=await self.preview()
        self.assertFalse(self.port.writes)
        await request(self.app,'/api/start-print',dict(body,confirmed=False),expect=400)
        self.assertFalse(self.port.writes)
        await request(self.app,'/api/start-print',body)
        await wait_until(lambda:not self.engine.is_streaming)
        self.assertEqual(self.backend.job_session.phase,'complete')
        self.assertEqual([b for b in self.port.writes if b'Z' in b],[b'G1 Z0.00 F2400\n'])
        self.assertTrue(any(b.startswith(b'G1 X40.000') for b in self.port.writes))
        await request(self.app,'/api/start-print',body,expect=409)

    async def test_changed_job_and_expired_coordinate_revision(self):
        body=await self.preview()
        await request(self.app,'/api/start-print',dict(body,gcode=ROWS+['G1 X15 Y10 F600']),expect=400)
        body=await self.preview()
        self.engine.invalidate_coordinates()
        await request(self.app,'/api/start-print',body,expect=409)
        await request(self.app,'/api/start-print',dict(body,print_session=self.backend.job_session.token()),expect=400)
        self.assertFalse(self.port.writes)

    async def test_ordinary_start_checks_sheet_and_revision(self):
        await request(self.app,'/api/start-print',dict(self.body,sheet=dict(SHEET,origin=[0,0])),expect=400)
        check=plot_guard.validate
        def invalidate(*args,**kwargs):
            result=check(*args,**kwargs)
            self.engine.invalidate_coordinates()
            return result
        with patch.object(plot_guard,'validate',side_effect=invalidate):
            await request(self.app,'/api/start-print',self.body,expect=409)
        self.assertFalse(self.port.writes)

    async def test_old_session_rejected_across_port_change(self):
        self.engine.port_name='COM31'
        self.engine.invalidate_coordinates()
        self.assertNotEqual(self.body['print_session'],self.backend.job_session.token())
        await request(self.app,'/api/start-print',self.body,expect=409)
        self.assertFalse(self.port.writes)

    async def test_network_fresh_origin_before_motion(self):
        self.engine.network_transport=True
        self.port.position='10,0,0'
        reply=await request(self.app,'/api/start-print',self.body,expect=409)
        self.assertIn('ноль',reply['error'])
        self.assertEqual(set(self.port.writes),{b'?'})

    async def test_connected_board_with_long_fragmented_status(self):
        self.engine.network_transport=True
        self.port.write_base=self.port.write
        def fragmented(cmd):
            if cmd==b'?':
                self.port.writes.append(cmd)
                self.port.incoming.put(b'<Idle|MPos:12,-7,3|WCO:12,-7,3|FS:0,0|Ov:100,100,100|X:')
                self.port.incoming.put(b'0'*130+b'>\r\n')
            else:self.port.write_base(cmd)
        self.port.write=fragmented
        self.assertTrue((await request(self.app,'/api/start-print',self.body))['success'])
        await wait_until(lambda:not self.engine.is_streaming)
        self.assertEqual(self.backend.job_session.phase,'complete')
        self.assertNotIn(b'G92 X0 Y0\n',self.port.writes)


if __name__=='__main__':unittest.main()
