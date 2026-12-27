from pathlib import Path
import tempfile,unittest,sys,math,time,re
from types import SimpleNamespace
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'source'))
import stroke_motion as sm
from gcode_engine import calculate,GCodeEngine
from pen_monitor import measure, Ledger, estimate


class Motion(unittest.TestCase):
    def generate(self,st,config=None,up=0,down=2,**kw):
        return calculate(st,GCodeEngine(),900,1500,up,down,motion=config,**kw)

    def test_moving_contact_xy_and_return(self):
        source=[[[1,2],[4,2]],[[5,2],[5.2,2]]]
        for up,down in ((0.,2.),(2.,0.)):
            path,rows,stats=self.generate(source,dict(glide=.2,stay=True),up,down)
            self.assertEqual(len(path[0]),4)
            self.assertEqual(len(path[1]),2)
            self.assertAlmostEqual(sum(math.dist(a,b) for a,b in zip(path[0],path[0][1:])),3)
            self.assertEqual(stats['stroke_count'],2)
            self.assertTrue(any(f'X1.400 Y2.000 Z{down:.2f}' in s for s in rows))
            self.assertTrue(any(f'X4.000 Y2.000 Z{.1*up+.9*down:.2f}' in s for s in rows))
            self.assertFalse(any('X0 Y0' in s for s in rows))
            self.assertTrue(rows[-2].startswith(f'G1 Z{up:.2f}'))
            again=self.generate(path,dict(glide=.2,stay=True),up,down,prepared=True)
            self.assertEqual(rows,again[1])
        for opts in (dict(glide=.51),dict(glide=.3,lighter=.8),dict(stay='false')):
            with self.assertRaises(ValueError):self.generate(source,opts)
        self.assertIn('G1 X0 Y0 F1500',self.generate(source)[1])

    def test_identity(self):
        st=[[[1,2],[4,2]],[[5,4],[4,2]]]
        self.assertEqual(self.generate(st),self.generate(st,{'direction':0}))
        for invalid in ({'direction':1.01},{'jitter':float('nan')},{'lighter':.5,'direction':.7},{'tiers':[123]},{'approach':3},{'low':.02}):
            with self.assertRaises(ValueError):self.generate(st,invalid)

    def test_exact_backtrack(self):
        st=[[[0,0],[4,0]],[[1,0],[3,0]], [[3,.1],[4,.1]]]
        a,_,stats=self.generate(st,{'retrace':1})
        self.assertEqual(a,[[[0,0],[4,0],[3,0],[1,0]],st[2]])
        self.assertEqual(stats['saved_lifts'],1)
        self.assertEqual(self.generate(st,{'retrace':1},glyphs={0:(0,'a',0),1:(1,'b',0)})[0],st)

    def test_grades_surface_and_partial(self):
        conf={'direction':.2,'lighter':.2,'tiers':['x','','','','y'],'jitter':.1,'low':.7,'approach':.2}
        st=[[[1,0],[1,2],[2,1]],[[2,2],[3,3]],[[3,4],[4,5]]]
        glyphs={0:(8,'x',0),1:(9,'y',0),2:(12,'x',1)}
        for up,down in ((0,2),(2,0)):
            paths,commands,stats=self.generate(st,conf,up,down,glyphs=glyphs)
            heights=[float(m[1]) for line in commands if (m:=re.search(r' Z([-.\d]+)',line))]
            self.assertTrue(all(0<=z<=2 for z in heights))
            self.assertTrue(any(' Z' in l and ' X' in l for l in commands))
            self.assertIn(round(down+math.copysign(.7,up-down),2),heights)
            self.assertEqual(stats['character_ranges'],[[8,'x',0,1,0],[9,'y',1,2,0],[12,'x',2,3,1]])
            filtered=[l.split(';')[0].strip() for l in commands if l.split(';')[0].strip()]
            self.assertEqual(len(sm.lift_indices(filtered,3)),3)
            mm,lifts=estimate(filtered,len(filtered))
            self.assertAlmostEqual(mm,2+math.sqrt(2)*3,places=3)
            self.assertEqual(lifts,3)
            tail=self.generate(paths[1:],conf,up,down,prepared=True,range_tags=[[9,'y',0,1,0],[12,'x',1,2,1]])[1]
            self.assertEqual(commands[commands.index('G1 X3.000 Y4.000 F1500'):],tail[tail.index('G1 X3.000 Y4.000 F1500'):])
        profile={'values':[1.5,1.5,1.7,1.7,2,2],'up':0,'down':2,'width':50,'height':100}
        cal=SimpleNamespace(surface=profile,grid=None,active=True,angle=0,revision='a')
        _,g,_=self.generate([[[0,0],[50,0]]],{'direction':.1},calibration=cal,sheet_size=[50,100])
        self.assertTrue(any('X50.000 Y0.000 Z2.00' in line for line in g))

    def test_limit_to_recorded_contact(self):
        for up,down,edge,light in ((0,2,1.8,1.86),(2,0,.2,.14)):
            paths=[[[0,3],[1,1],[2,3]]]
            config=dict(direction=.5,jitter=.2,lighter=.2,tiers=['a'],contact=edge)
            _,cmd,stats=self.generate(paths,config,up,down,glyphs={0:(0,'a',0)})
            self.assertTrue(any(f'G1 Z{light:.2f} ' in line for line in cmd),cmd)
            self.assertAlmostEqual(stats['motion']['contact'],edge)
            self.assertFalse(any(' X' in row and ' Z' in row for row in cmd))
            for value in (up,down+2*(down-up),math.nan,True,'invalid'):
                with self.assertRaises(ValueError):
                    self.generate(paths,dict(config,contact=value),up,down)
            # At the first clean stroke, all pressure relief must be disabled.
            _,cmd,_=self.generate(paths,dict(config,contact=down),up,down,glyphs={0:(0,'a',0)})
            self.assertTrue(any(f'G1 Z{down:.2f} ' in line for line in cmd))
            with self.assertRaises(ValueError):
                self.generate(paths,dict(contact=edge,low=.2),up,down)
            self.generate(paths,dict(contact=edge,low=.3),up,down)

    def test_long_retrace_stays_on_paper_ink(self):
        source=[[[0,0],[6,0]],[[1,0],[1,1]]]
        self.assertEqual(len(self.generate(source,dict(retrace=3))[0]),2)
        self.assertEqual(len(self.generate(source,dict(retrace=5))[0]),1)
        source[1][0][1]=.01
        self.assertEqual(len(self.generate(source,dict(retrace=5))[0]),2)

    def test_order_mapping(self):
        st=[[[5,0],[6,0]],[[2,0],[3,0]],[[1,0],[.5,0]]]
        glyphs={i:(i,ch,0) for i,ch in enumerate('abc')}
        self.assertEqual(''.join(i[1] for i in self.generate(st,glyphs=glyphs,optimize=True)[2]['character_ranges']),'cba')
        self.assertEqual(''.join(i[1] for i in self.generate(st,glyphs=glyphs,line_ranges=[(0,1),(1,3)])[2]['character_ranges']),'acb')
        with self.assertRaises(ValueError):sm.restore_tags([[0,'a',1,2,0]],1)

    def test_ledger(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'account.json'
            l=Ledger(path)
            l.update('select','blue')
            l.record(['G1 Z0','G1 X5','G1 Z2','G1 Y3','G1 Z0','G1 X9'],5,1.5,False)
            self.assertEqual(Ledger(path).data['pens']['blue'],dict(mm=3,lifts=1,seconds=1.5,jobs=0,partial=1))
            self.assertNotIn('G1',path.read_text())

    def test_measure(self):
        engine=SimpleNamespace(pen_up_z=0,pen_down_z=2,wpos=[0,0,0],pin_state='',pen_speed=900)
        class Port:
            moves=[]
            def status(self,**kw):
                engine.last_work_position_time=time.time()
                return 'Idle'
            def command(self,line):
                self.moves.append(line)
                engine.wpos[2]=float(re.search(rb'Z([\d.]+)',line)[1])
        c=Port()
        self.assertEqual(set(measure(engine,0,2,500,c)),{'up','down'})
        self.assertEqual(len(c.moves),2)
        self.assertFalse(any(b'X' in l or b'Y' in l for l in c.moves))
        for bad in (2.1,100,float('nan')):
            with self.assertRaises(ValueError):measure(engine,0,bad,500,c)
        engine.pin_state='Z'
        with self.assertRaises(ValueError):measure(engine,0,2,500,c)
        self.assertEqual(len(c.moves),2)

if __name__=='__main__':unittest.main()

