"""End-to-end calibration on a fake position feed, with no serial connection."""
import tempfile
import unittest
from pathlib import Path
import time
from test_native_print import load_backend, request, configure_backend, SOURCE


class PrecisionAPI(unittest.IsolatedAsyncioTestCase):
    async def test_calibrated_compile(self):
        backend = load_backend()
        with tempfile.TemporaryDirectory() as root:
            configure_backend(backend,Path(root),SOURCE,self_test=True)
            server=backend.make_app()
            server.freeze()
            engine=backend.serial_engine
            engine.is_connected=True
            engine.state='Idle'
            try:
                state=await request(server,'/api/paper-skew')
                for i,(x,y) in enumerate([(0,0),(101,1),(-1,99),(100,100),(50,50)]):
                    engine.wpos=[x,y,0]
                    engine.last_work_position_time=time.time()
                    state=await request(server,'/api/paper-skew',dict(action='point',index=i,revision=state['revision']))
                state=await request(server,'/api/paper-skew',dict(action='grid',cols=20,rows=20,pitch=5,revision=state['revision']))
                state=await request(server,'/api/paper-skew',dict(action='surface',width=210,height=297,up=0,down=5,values=[4.5]*6,revision=state['revision']))
                payload=dict(page=dict(width=210,height=297,zero_on_baseline=True),
                             text=dict(content='Перо\nПеро\nПеро',font_id='font_01',size=4),
                             realism=dict(_guide_step=5,_guide_origin=5),
                             machine=dict(feed_rate=5000,travel_speed=9000,pen_up_z=0,pen_down_z=5))
                document=await request(server,'/api/compile-document',payload)
                self.assertEqual(document['gcode_full'][0],'; PERO_SKEW '+state['revision'])
                self.assertIn('G1 Z4.50',' '.join(document['gcode_full']))
                self.assertAlmostEqual(document['lines'][2]['y']-document['lines'][0]['y'],10)
                stats=document['stats']
                part=dict(revision=state['revision'],machine=payload['machine'],strokes=document['print_strokes'][:1],
                          origin=[stats['print_origin_x'],stats['print_origin_y']],size=[210,297])
                subset=await request(server,'/api/compile-print-range',part)
                self.assertEqual(subset['gcode'][:8],document['gcode_full'][:8])
                probe=await request(server,'/api/paper-sample',dict(payload=payload,phrase='Перо'))
                self.assertEqual(probe['gcode'][0],document['gcode_full'][0])
                payload['page'].update(squared=True,margin_top=16,first_rule=8)
                payload['realism'].update(_guide_step=10,_guide_pitch=5)
                resumed=await request(server,'/api/paper-sample',dict(payload=payload,phrase='Перо'))
                self.assertEqual(resumed['anchors'][0][1],40)
                self.assertTrue(all(y%10==0 for x,y in resumed['anchors']))
                engine.invalidate_coordinates()
                self.assertFalse((await request(server,'/api/paper-skew'))['active'])
                await request(server,'/api/compile-print-range',part,expect=400)
            finally:
                engine.is_connected=False
                engine.state='Disconnected'
