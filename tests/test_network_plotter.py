"""Loopback only, synthetic firmware, never enumerate or open a COM device."""
import sys,time,socket,unittest,subprocess
from pathlib import Path
src=Path(__file__).resolve().parents[1]/'source'
sys.path.insert(0,str(src))
import network_plotter as net

limits=dict(xmin=-3,xmax=150,ymin=-3,ymax=210,up=0,down=2,speed=10000)

class FakeBoard:
    def __init__(self,idle=True):
        self.writes=[]
        self.data=b''
        self.idle=idle
    def __enter__(self):return self
    def __exit__(self,*args):pass
    def write(self,cmd):
        self.writes.append(cmd)
        if cmd==b'?':
            self.data+=b'<Idle|WPos:0,0,0|FS:0,0>\r\n' if self.idle else b'<Alarm|WPos:0,0,0|Pn:Z>\r\n'
        if cmd.endswith(b'\n'):self.data+=b'ok\r\n'
        return len(cmd)
    def read(self,n):
        out,self.data=self.data[:n],self.data[n:];return out
    def readline(self):return self.read(300)
    def reset_input_buffer(self):self.data=b''
    @property
    def in_waiting(self):return len(self.data)

def free():
    with socket.socket() as s:
        s.bind(('127.0.0.1',0))
        return s.getsockname()[1]


class Network(unittest.TestCase):
    def create(self,idle=True):
        board=FakeBoard(idle)
        bridge=net.Bridge(lambda target:board)
        port=free()
        info=bridge.start({'type':'usb'},limits,port)
        def done():
            bridge.stop()
            bridge.worker.join(3)
            self.assertFalse(bridge.active)
        self.addCleanup(done)
        return board,bridge,dict(host='127.0.0.1',port=port,code=info['code'])

    def test_limit_guard(self):
        e=net.Envelope(limits)
        with self.assertRaises(ValueError):e.command('G1 Z0 F10')
        for cmd in ('G21','G90','G94','G1 Z0.000 F900','G1 X12.345 Y0.5 F3000','G1 Z1.80 F500','G4 P0.1','G1 X10 Y20 Z2 F300'):
            e.command(cmd)
        for cmd in ('G91','G28','G92 X0','M3 S2','$X','$100=9','G1 Z2.01','G1 X-3.1','G1 Y211','G1 X10 Z2 F10001','G1 F900','G1 X1 X0','G1 XNaN','G1 X1G1 Z9','G4 P5','G1 X3 ;J'):
            with self.assertRaises(ValueError,msg=cmd):e.command(cmd)

    def test_handshake(self):
        board,bridge,t=self.create()
        with socket.create_connection(('127.0.0.1',t['port'])) as s:
            s.sendall(b'ARCTIC/1 invalid\n')
            self.assertFalse(s.recv(200))
        self.assertEqual(board.writes,[])
        self.assertNotIn('code',bridge.info())
        with net.connect(t) as port:
            port.write(b'G21\nG90\nG94\nG1 Z0 F500\nG1 X12 Y7 F900\n')
            for _ in range(5):self.assertEqual(port.readline(),b'ok\r\n')
            port.write(b'G1 X700 Y7 F900\n')
            bridge.worker.join(1)
        self.assertEqual(bridge.state,'failed')
        self.assertIn(b'G1 X12 Y7 F900\n',board.writes)
        self.assertNotIn(b'G1 X700 Y7 F900\n',board.writes)

    def test_no_motion_on_bad_status(self):
        board,bridge,t=self.create(False)
        with self.assertRaises((ValueError,OSError)):net.connect(t)
        self.assertEqual(board.writes,[b'?'])

    def test_remote_stop(self):
        board,bridge,t=self.create()
        with net.connect(t) as port:
            port.write(b'G21\nG90\nG94\nG1 Z0 F500\nG1 X2 Y6 F900\n')
            for _ in range(5):self.assertEqual(port.readline(),b'ok\r\n')
            bridge.stop();bridge.worker.join(1)
        self.assertEqual(board.writes[-1],b'!\x18')

    def test_two_processes(self):
        board,bridge,t=self.create()
        # The ephemeral code is passed to the child over stdin, never on a command line.
        code="""import sys,json
from network_plotter import connect
with connect(json.loads(sys.stdin.readline())) as s:
    s.write(b'?')
    assert s.readline().startswith(b'<Idle|')
    s.write(b'G21\\nG90\\nG94\\nG1 Z0 F500\\nG1 X0.5 Y1 F1200\\n')
    assert all(s.readline()==b'ok\\r\\n' for _ in range(5))"""
        import json
        r=subprocess.run([sys.executable,'-B','-c',code],input=json.dumps(t)+'\n',text=True,cwd=src,timeout=12,capture_output=True)
        self.assertEqual(r.returncode,0,r.stderr[:450])
        self.assertIn(b'G1 X0.5 Y1 F1200\n',board.writes)

if __name__=='__main__':unittest.main()
