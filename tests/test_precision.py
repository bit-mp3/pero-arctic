import math
import sys
import time
import unittest
from pathlib import Path
from threading import RLock
from types import SimpleNamespace
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'source'))
import precision
from gcode_engine import GCodeEngine, calculate
from paper_skew import Calibration
from print_origin import alignment_gcode


def mock():
    return SimpleNamespace(_lock=RLock(),is_connected=True,is_streaming=False,releasing=False,
        state='Idle',wpos=[0,0,0],pen_up_z=0,pen_down_z=5,last_work_position_time=time.time())


class PrecisionTest(unittest.TestCase):
    def setUp(self):
        self.engine=mock()
        self.c=Calibration(self.engine)
        for i,(x,y) in enumerate([(0,0),(101,1),(-1,99),(100,100),(50,50)]):
            self.engine.wpos=[x,y,0]
            self.c.update(dict(action='point',index=i,revision=self.c.revision))
        self.c.update(dict(action='grid',cols=20,rows=20,pitch=5,revision=self.c.revision))

    def test_scale_and_partial(self):
        kw=dict(calibration=self.c,sheet_size=(100,100))
        strokes,lines,stats=calculate([[[0,0],[100,100]]],GCodeEngine(),1000,2000,0,5,**kw)
        self.assertAlmostEqual(self.c.grid['dy'],math.hypot(1,99)/20)
        self.assertIn('G1 X100.000 Y100.000 F1000',lines)
        self.assertEqual(strokes[0][1],[100,100])
        self.c.validate_start(dict(gcode=lines,partial=True))
        self.assertIn('G1 X101.000 Y1.000 F1200',alignment_gcode(self.engine,self.c))
        self.c.validate_start(dict(alignment_test=True,alignment_revision=self.c.revision))
        self.c.clear()
        with self.assertRaises(ValueError):self.c.validate_start(dict(gcode=lines))

    def test_profile(self):
        self.c.update(dict(action='surface',revision=self.c.revision,up=0,down=5,
            width=100,height=100,values=[4,4.2,4.3,4.5,4.8,5]))
        kw=dict(calibration=self.c,sheet_size=(100,100))
        strokes,lines,stats=calculate([[[50,50],[55,52]],[[100,100],[99,99]]],GCodeEngine(),1000,2000,0,5,**kw)
        self.assertIn('G1 Z4.40',' '.join(lines))
        self.assertIn('G1 Z5.00',' '.join(lines))
        self.assertEqual(calculate(strokes,GCodeEngine(),1000,2000,0,5,prepared=True,physical=True,**kw)[1],lines)
        with self.assertRaises(ValueError): self.c.validate_start(dict(alignment_test=True,alignment_revision=self.c.revision))
        with self.assertRaises(ValueError): calculate(strokes,GCodeEngine(),1000,2000,0,4.2,**kw)

    def test_follow_spine_and_repeat(self):
        body=dict(action='surface',up=0,down=5,width=100,height=100,
                  values=[5,5,4.2,4.2,5,5],continuous=True)
        self.c.update(dict(body,revision=self.c.revision))
        kw=dict(calibration=self.c,sheet_size=(100,100),sheet_origin=(15,20))
        paths=[[[-15,0],[85,0]],[[83,44],[-13,44]]]
        strokes,lines,stats=calculate(paths,GCodeEngine(),1000,2000,0,5,**kw)
        self.assertEqual(len(strokes),2)
        self.assertAlmostEqual(strokes[0][1][0],35.35)
        self.assertTrue(any('X35.350 Y0.350 Z4.20' in row for row in lines))
        self.assertEqual(sum(' Z4.20' in row for row in lines),2)
        self.assertEqual(calculate(strokes,GCodeEngine(),1000,2000,0,5,prepared=True,physical=True,**kw)[1],lines)
        self.c.update(dict(body,continuous=False,revision=self.c.revision))
        flat,cmd,_=calculate(paths,GCodeEngine(),1000,2000,0,5,motion={'dwell':10},**kw)
        self.assertEqual(list(map(len,flat)),[2,2])
        self.assertFalse(any(' X' in row and ' Z' in row for row in cmd))
        with self.assertRaises(ValueError):
            precision.surface(dict(body,continuous='false'))

    def test_follow_curve_limits_and_sign(self):
        for sign in (-1,1):
            profile=precision.surface(dict(up=0,down=sign*5,width=100,height=100,continuous=True,
                values=[sign*z for z in [4,5,5,4,4,5]]))
            depth=precision.depth_function(profile,(100,100),(0,0),0,sign*5)
            path=[[[-8,-8],[107,107]],[[10,2],[11,2]]]
            traced=precision.follow_surface(path,(100,100),(0,0),depth)
            self.assertEqual(traced[1],path[1])
            self.assertGreater(len(traced[0]),6)
            for a,b in zip(traced[0],traced[0][1:]):
                self.assertEqual(a[0],a[1])
                self.assertLess(a[0],b[0])
                mid=(a[0]+b[0])*.5
                self.assertLessEqual(abs(depth(mid,mid)-(depth(*a)+depth(*b))*.5),.00501)

    def test_outliers(self):
        for v in [math.nan,5.1,3.8,0]:
            with self.assertRaises(ValueError):precision.surface(dict(up=0,down=5,width=100,height=100,values=[v]*6))
        for end in [(51,50),(0,0),(100,100),(math.inf,0)]:
            with self.assertRaises(ValueError):precision.measure(self.c.points[:4]+[end],20,20,5)
        for cols in [22,3,-10,20.2]:
            with self.assertRaises(ValueError):precision.measure(self.c.points,cols,20,5)
        self.engine.wpos[2]=4
        with self.assertRaises(ValueError):self.c.update(dict(action='point',index=0,revision=self.c.revision))
        with self.assertRaises(ValueError):self.c.validate_start(dict(gcode=[]))
        with self.assertRaises(ValueError):self.c.validate_start(dict(gcode=['; PERO_SKEW '+self.c.revision]),True)

if __name__=='__main__':unittest.main()
