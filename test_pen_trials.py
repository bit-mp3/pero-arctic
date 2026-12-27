"""Dry checks only. The test server has no connected device."""
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from test_native_print import load_backend, request, configure_backend, SOURCE
import pen_trials


MACHINE = dict(pen_up_z=0, pen_down_z=5, feed_rate=8000, travel_speed=10000)


class PenTrials(unittest.TestCase):
    def test_horizontal_ladder_never_goes_past_the_end(self):
        from plot_guard import validate
        rows=pen_trials.build(dict(kind='contact',machine=MACHINE,start=1.7,end=5,step=.3,across=True))
        self.assertEqual(len(rows['levels']),12)
        self.assertEqual(rows['levels'][-1],5)
        self.assertLessEqual(rows['stats']['print_width'],45)
        self.assertEqual(len({s[0][0] for s in rows['print_strokes']}),12)
        self.assertTrue(validate(rows['gcode'],0,5))
        reverse=pen_trials.build(dict(kind='contact',machine={**MACHINE,'pen_up_z':7},start=6,end=5,step=.3,across=True))
        self.assertEqual(reverse['levels'],[6,5.7,5.4,5.1,5])
        self.assertTrue(validate(reverse['gcode'],7,5))
        for extra in [dict(across=1),dict(step=.4),dict(step=.15),dict(step=0),dict(step=.1,start=3.8)]:
            data=dict(kind='contact',machine=MACHINE,start=4.8,end=5,step=.2,across=True)
            with self.assertRaises(ValueError):
                pen_trials.build({**data,**extra})

    def test_trace(self):
        trial=pen_trials.build(dict(kind='trace',machine=MACHINE))
        self.assertEqual(len(trial['print_strokes']),6)
        self.assertLessEqual(trial['stats']['print_width'],36)
        self.assertLessEqual(trial['stats']['print_height'],25)
        from plot_guard import validate
        self.assertTrue(validate(trial['gcode'],0,5))
        self.assertEqual(trial['gcode'][-1],'G1 Z0.0 F500')

    def test_patterns_and_bounds(self):
        for kind in ('contact', 'speed', 'backlash'):
            result = pen_trials.build(dict(kind=kind, machine=MACHINE, start=4.5, end=5))
            self.assertEqual(result['gcode'][-1], 'G1 Z0.0 F500')
            for line in result['gcode']:
                self.assertIn(line.split()[0], ['G21', 'G90', 'G94', 'G1'])
                for part in line.split()[1:]:
                    self.assertTrue(0 <= float(part[1:]) <= {
                        'X':result['stats']['print_width'], 'Y':result['stats']['print_height'],
                        'Z':5, 'F':8000}[part[0]])
            if kind == 'speed':
                self.assertEqual(result['levels'][-1], 8000)
            elif kind == 'contact':
                self.assertEqual(result['levels'], [4.5, 4.6, 4.7, 4.8, 4.9, 5])
            else:
                self.assertEqual(len(result['print_strokes']), 16)

    def test_limits(self):
        for start,end in [(None, 5), (5, 4.8), (2, 5), (4.8, 5.1), (False, 1),
                          (float('nan'), 1), (4.55, 5)]:
            with self.assertRaises(ValueError):
                pen_trials.build(dict(kind='contact', machine=MACHINE, start=start, end=end))
        neg = dict(MACHINE, pen_up_z=6)
        self.assertEqual(pen_trials.build(dict(kind='contact', machine=neg, start=5.2,
                                               end=5))['levels'], [5.2, 5.1, 5])

    def test_stale_and_confirm(self):
        engine = SimpleNamespace(is_connected=True, is_streaming=False, releasing=False,
                                 state='Idle', coordinate_revision=1, stop_generation=2,
                                 wpos=[0,0,0], last_work_position_time=time.time(), **MACHINE)
        owner = SimpleNamespace(serial_engine=engine, paper_skew=SimpleNamespace(active=False))
        row = dict(machine=MACHINE, revision=1, epoch=2)
        approved = dict(confirm_pen_trial=True)
        pen_trials.check_start(owner, row, approved)
        for data in ({}, dict(approved, partial=True)):
            with self.assertRaises(ValueError):
                pen_trials.check_start(owner, row, data)
        for key,value in [('wpos',[0,0,1]), ('coordinate_revision',2), ('state','Alarm'),
                          ('last_work_position_time',0), ('stop_generation',3)]:
            original = getattr(engine,key)
            setattr(engine,key,value)
            with self.assertRaises(ValueError):
                pen_trials.check_start(owner, row, approved)
            setattr(engine,key,original)


class PenTrialsAPI(unittest.IsolatedAsyncioTestCase):
    async def test_profiles_and_offline_preview(self):
        backend = load_backend()
        with tempfile.TemporaryDirectory() as root:
            configure_backend(backend,Path(root),SOURCE,self_test=True)
            server=backend.make_app()
            server.freeze()
            api='/api/pen-trials'
            save=dict(action='save', machine=MACHINE, name='Black')
            await request(server,api,save)
            self.assertEqual((await request(server,api))['profiles']['Black'], MACHINE)
            await request(server,api,save,expect=400)
            await request(server,api,dict(action='delete',name='Black'))
            self.assertFalse((await request(server,api))['profiles'])
            preview=await request(server,api,dict(action='preview',machine=MACHINE,kind='speed'))
            await request(server,'/api/start-print',dict(paper_sample_id=preview['sample_id']),expect=409)
            self.assertFalse(backend.serial_engine.is_streaming)
