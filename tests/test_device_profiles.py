from pathlib import Path
import sys,time,threading,unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'source'))
from device_profiles import MODES,program
from device_sender import Driver,tcp_endpoint

paths=[[[0,0],[2.124,1.123],[4.4,0]],[[20,18],[18,10]]]
settings=dict(baud=115200,feed=800,travel=1200,wait=170,up=0,down=2,vertical=500,
              high=80,low=55,xmin=-5,ymin=-5,xmax=50,ymax=50,sx=80,sy=80)


class Controller:
    def __init__(self,fail=False,wrong=False,stuck=False):
        self.buffer=b''
        self.commands=[]
        self.fail=fail;self.wrong=wrong;self.stuck=stuck;self.closed=False
    def write(self,data):
        self.commands.append(data)
        if self.wrong:
            if data==b'M115\n':
                self.buffer+=b'Error: unidentified device\n'
            else:self.buffer+=b'NOT AN EXPECTED RESPONSE\n'
        elif data==b'V\r':self.buffer+=b'EBBv13_and_above Version 3.0.4\r\n'
        elif data==b'QG\r':self.buffer+=b'10\r\n'
        elif data==b'M115\n':self.buffer+=b'FIRMWARE_NAME:Marlin 2.0\nok\n'
        elif data==b'M114\n':self.buffer+=b'X:100.0 Y:80.0 Z:0.000 E:0.0 Count X:8000 Y:6400 Z:0\nok\n'
        elif data==b'?':self.buffer+=b'<Idle|WPos:0.000,0.000,0.000|FS:0,0>\r\n'
        elif self.fail and data.startswith((b'SM,',b'G1 X')):self.buffer+=b'error:8\r\n'
        elif self.stuck and data.startswith((b'SP,0',b'G1 X')):pass
        else:self.buffer+=b'OK\r\n'
        return len(data)
    @property
    def in_waiting(self):return len(self.buffer)
    def read(self,n):
        if not self.buffer:time.sleep(.001)
        out,self.buffer=self.buffer[:n],self.buffer[n:]
        return out
    def close(self):self.closed=True


class Profiles(unittest.TestCase):
    def test_preset_keeps_only_mechanism(self):
        from device_profiles import preset
        data=preset(dict(settings,mode='grbl_z',dry=False,return_home=True,first_point=True,
                         port='COM9',secret='abc',name='device',host='127.0.0.1',swap_xy=True))
        self.assertTrue(data['swap_xy'])
        self.assertEqual(preset(data),data)
        self.assertTrue(program(paths,data).dry)
        for key in ('corexy','high','low','dry','return_home','first_point','port','host','name','secret'):
            self.assertNotIn(key,data)
        with self.assertRaises(ValueError):preset(dict(data,vertical=40000))

    def make(self,mode,**kw):
        return program(paths,dict(settings,mode=mode,**{'dry':False,**kw}))
    def test_bounds(self):
        for extra in (dict(xmax=12),dict(flip_y=True),dict(sx=0),dict(travel=0),dict(wait=-1),dict(sx=float('inf'))):
            with self.assertRaises(ValueError):self.make('ebb',**extra)
        with self.assertRaises(ValueError):program([['G1 X0 Y0']],dict(settings,mode='grbl_z'))
        with self.assertRaises(ValueError):self.make('marlin_servo',low=80)
        with self.assertRaises(ValueError):self.make('marlin_z',up=2)
    def test_ebbstep(self):
        for core in (True,False):
            job=self.make('ebb',corexy=core)
            sm=[[int(x) for x in line.split(',')[1:]] for line in job.commands if line.startswith('SM,')]
            self.assertTrue(all(0<n<=500 and max(abs(x),abs(y))<=n*25 for n,x,y in sm))
            self.assertEqual(sum(m[1] for m in sm),80*(28 if core else 18))
            self.assertEqual(sum(m[2] for m in sm),80*(8 if core else 10))
            self.assertTrue(job.file().endswith('SP,1,170\r'))
    def test_map_before_limits_across_lifts(self):
        shifted=[[[8,5],[10,9],[7,10]]]
        for mode in MODES:
            opts=dict(settings,mode=mode,swap_xy=True,flip_y=True,first_point=True,dry=True)
            job=program(shifted,opts)
            self.assertEqual(job.bounds,(0,-2,5,1))
            if mode.startswith('grbl'):
                self.assertIn('G1 X4.000 Y-2.000', job.file())
            if mode.startswith('marlin'):
                self.assertIn('G1 X1.000 Y3.000', job.file())
            if mode=='ebb':
                lines=[line.split(',') for line in job.commands if line.startswith('SM,')]
                self.assertEqual(sum(int(v[2]) for v in lines),400)
                self.assertEqual(sum(int(v[3]) for v in lines),80)
            with self.assertRaises(ValueError):program(shifted,dict(opts,ymin=-1))
            with self.assertRaises(ValueError):program(shifted,dict(opts,swap_xy='yes'))
    def test_ebb_rounding_must_stay_inside_travel_on_both_axes(self):
        opts=dict(settings,mode='ebb',xmin=0,ymin=0,xmax=.6,ymax=10,sx=1,sy=1,corexy=False)
        with self.assertRaisesRegex(ValueError,'EBB'):
            program([[[0,0],[.6,0]]],opts)
        with self.assertRaisesRegex(ValueError,'EBB'):
            program([[[0,0],[.006,0]]],dict(opts,corexy=True,sx=80,sy=100))
        # Two legal endpoints with Y=0 but a mid-segment step into Y<0.
        with self.assertRaisesRegex(ValueError,'EBB'):
            program([[[0,0],[1,0]]],dict(opts,corexy=True,sx=1,sy=2,xmax=2,feed=65,dry=False))
        job=program([[[0,0],[.6,0]]],dict(opts,xmax=1,dry=False))
        self.assertEqual(job.bounds,(0,0,1,0))
    def test_marlin_e_file_only(self):
        opts=dict(settings,mode='marlin_e',e_drop=-1.24,dry=False)
        with self.assertRaises(ValueError):program(paths,opts)
        opts['e_pen_raised']=True
        job=program(paths,opts)
        self.assertIn('G91\nM83\n',job.file())
        self.assertEqual(job.commands.count('G1 E-1.240 F500'),2)
        self.assertEqual(job.commands.count('G1 E1.240 F500'),2)
        self.assertTrue(job.file().endswith('M400\nG90\nM82\n'))
        self.assertNotIn('G1 E',program(paths,dict(opts,dry=True)).file())
        for invalid in [0,.001,5.1,'G1',True]:
            with self.assertRaises(ValueError):program(paths,dict(opts,e_drop=invalid))
        with self.assertRaises(ValueError):Driver().start(job,{})

    def test_dry(self):
        self.assertTrue(program(paths,dict(settings,mode='grbl_z')).dry)
        with self.assertRaises(ValueError):self.make('ebb',dry='true')
        for mode in MODES:
            job=self.make(mode,dry=True)
            self.assertTrue(job.dry);self.assertEqual(job.distance,0)
            for down in ('SP,0,','Z2.000','M280 P0 S55','M8','M3 S55'):
                self.assertNotIn(down,job.file())
            for forbidden in ('M500','G28','G92','$H','$X','G1 X0.000 Y0.000 F0'):
                self.assertNotIn(forbidden,job.file())
    def test_sender(self):
        for mode in MODES:
            job=self.make(mode)
            for fail in (True,False):
                port=Controller(fail=fail)
                d=Driver(lambda _:port)
                d.start(job,{})
                d.worker.join(1)
                self.assertFalse(d.active)
                self.assertTrue(port.closed)
                if fail:
                    self.assertEqual(d.phase,'failed')
                    self.assertIn(port.commands[-1],(b'ES,1\r',b'M112\n',b'!\x18'))
                else:
                    self.assertEqual(d.phase,'done')
                    self.assertEqual(d.sent,len(job.commands))
    def test_identity(self):
        for mode in MODES:
            port=Controller(wrong=True)
            d=Driver(lambda _:port);d.start(self.make(mode),{});d.worker.join(1)
            if d.active:d.cancel();d.worker.join(1)
            self.assertTrue(port.closed)
            self.assertEqual(len(port.commands),1)
            self.assertIn(port.commands[0],(b'V\r',b'M115\n',b'?'))
    def test_cancel(self):
        for mode in ('ebb','marlin_z','grbl_z'):
            port=Controller(stuck=True)
            d=Driver(lambda _:port);d.start(self.make(mode),{})
            expires=time.monotonic()+1
            while not any(c.startswith((b'SP,0',b'G1 X')) for c in port.commands) and time.monotonic()<expires:time.sleep(.005)
            with self.assertRaises(ValueError):d.start(self.make(mode),{})
            d.cancel();d.worker.join(1)
            self.assertEqual(d.phase,'cancelled')
            self.assertIn(port.commands[-1],(b'ES,1\r',b'M112\n',b'!\x18'))
    def test_endpoint(self):
        for target in ['10.0.0.4','192.168.10.2','127.0.0.1','172.31.5.5']:
            self.assertEqual(tcp_endpoint(target,8888),'socket://'+target+':8888')
        for target in ['ex.com','255.255.255.255','8.8.8.8','localhost:123','10.0.0.4/path','169.254.169.254']:
            with self.assertRaises(ValueError):tcp_endpoint(target,8888)

    def test_position_and_units(self):
        for mode,trigger,reply,good in (
                ('grbl_z',b'?',b'<Idle|WPos:120,50,5>\n',False),
                ('grbl_servo',b'?',b'<Idle|MPos:120,50,5>\n',False),
                ('grbl_valve',b'?',b'<Idle|MPos:120,50,5|WCO:120,50,5>\n',True),
                ('grbl_z',b'?',b'<Idle|WPos:0,0,2>\n',False),
                ('marlin_z',b'M114\n',b'X:1 Y:3 Z:1.0\nok\n',False),
                ('marlin_servo',b'G21\n',b'echo:Unknown command: "G21"\nok\n',False)):
            with self.subTest(mode=mode,reply=reply):
                class Board(Controller):
                    def write(self,data):
                        if data!=trigger:return super().write(data)
                        self.commands.append(data);self.buffer+=reply;return len(data)
                board=Board()
                d=Driver(lambda _:board);d.start(self.make(mode),{});d.worker.join(3)
                self.assertEqual(d.phase,'done' if good else 'failed',d.failure)
                if not good:self.assertFalse(any(c.startswith((b'G1 ',b'M280',b'M3 ')) for c in board.commands))

    def test_restart(self):
        for mode in ('grbl_z','marlin_servo','ebb'):
            class Board(Controller):
                def write(self,data):
                    if not data.startswith((b'G1 X',b'SM,')):return super().write(data)
                    self.commands.append(data)
                    self.buffer+=dict(grbl_z=b'Grbl 1.1h\n',marlin_servo=b'start\n',ebb=b'EBBv13\n')[mode]+b'ok\n'
                    return len(data)
            board=Board();d=Driver(lambda _:board)
            d.start(self.make(mode),{});d.worker.join(1)
            self.assertEqual(d.phase,'failed')
            self.assertIn('перезапустилась',d.failure)
            self.assertEqual(1,sum(c.startswith((b'G1 X',b'SM,')) for c in board.commands))

    def test_cancel_during_pause(self):
        for mode in ('grbl_z','marlin_z','ebb'):
            board=Controller()
            d=Driver(lambda _:board)
            initial=d.handshake
            def paused():
                initial()
                d.hold.set()
            d.handshake=paused
            d.start(self.make(mode),{})
            deadline=time.monotonic()+1
            while d.phase!='paused' and time.monotonic()<deadline:time.sleep(.001)
            self.assertEqual(d.phase,'paused')
            d.cancel();d.worker.join(1)
            self.assertEqual(d.phase,'cancelled')
            self.assertEqual(d.sent,0)
            self.assertTrue(board.closed)


if __name__=='__main__':unittest.main()
