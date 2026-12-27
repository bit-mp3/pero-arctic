from pathlib import Path
import hashlib
import io
import json
import tempfile
import unittest
import zipfile
import sys
from test_native_print import load_backend, configure_backend, SOURCE

sys.path.insert(0, str(SOURCE))
from grbl_export import export
from aiohttp.test_utils import TestClient, TestServer


def commands(rows):
    return [s.split(';')[0].strip() for s in rows if s.split(';')[0].strip()]


class ExportTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.b = load_backend()
        self.temp = tempfile.TemporaryDirectory()
        configure_backend(self.b, Path(self.temp.name), SOURCE, self_test=True)
        self.addCleanup(setattr, self.b.serial_engine, 'travel_limits', self.b.serial_engine.travel_limits)
        self.addCleanup(setattr, self.b.serial_engine, 'pen_down_z', self.b.serial_engine.pen_down_z)
        self.b.serial_engine.travel_limits = None
        self.server = self.b.make_app()
        self.doc = {'text': {'font_id':'font_01','content':'ABC123'},
                    'page': {'width':210, 'height':297}, 'active_page_idx': 0,
                    'machine': {'pen_up_z': 0, 'pen_down_z': 4.2, 'pen_speed':700},
                    'sketches':[dict(page=1, x=10, y=30, width=100, height=100,
                                     strokes=[[[0,0],[100,100]]])]}
        self.request = dict(document=self.doc, pages=[0], mode='plot')

    async def asyncTearDown(self):
        self.temp.cleanup()

    def compile(self, **kw):
        return json.loads(self.b._compile_document(dict(self.doc, **kw), self.b.font_engine, None).text)

    async def test_exact_page(self):
        expected = self.compile()
        self.b.serial_engine.pen_down_z = 1.25
        async with TestClient(TestServer(self.server)) as client:
            response = await client.post('/api/export/grbl', json=self.request)
            text = await response.text()
            self.assertEqual(response.status, 200, text[:200])
            self.assertIn('p001.gcode', response.headers['Content-Disposition'])
            self.assertEqual(int(response.headers['X-Strokes']), len(expected['print_strokes']))
            self.assertEqual(commands(text.splitlines()), commands(expected['gcode_full']))
            self.assertEqual(self.b.serial_engine.pen_down_z, 1.25)
            response = await client.post('/api/export/grbl', json=dict(self.request, pages=[44]))
            self.assertEqual(response.status, 400)
            self.assertNotIn('Content-Disposition', response.headers)

    async def test_several(self):
        content, name, count = await export(self.b, dict(self.request, pages=[1, 0]))
        self.assertTrue(name.endswith('.zip'))
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            manifest = json.loads(archive.read('manifest.json'))
            self.assertIsNone(archive.testzip())
            self.assertEqual([x['page'] for x in manifest['pages']], [2,1])
            self.assertEqual(sum(x['strokes'] for x in manifest['pages']), count)
            for meta in manifest['pages']:
                item = archive.read(meta['file'])
                self.assertEqual(hashlib.sha256(item).hexdigest(), meta['sha256'])
                expected = self.compile(active_page_idx=meta['page']-1)
                self.assertEqual(commands(item.decode().splitlines()), commands(expected['gcode_full']))

    async def test_selection(self):
        expected = self.compile(export_intervals=[[0,0],[2,3]])
        selected = dict(strokes=expected['print_strokes'], intervals=[[0,0],[2,3]])
        payload = dict(self.request, selection=selected)
        content, _, count = await export(self.b, payload)
        self.assertEqual(count, 3)
        self.assertEqual(commands(content.decode().splitlines()), commands(expected['gcode_full']))
        with self.assertRaises(ValueError):
            await export(self.b, dict(payload, pages=[0,1]))
        selected['strokes'][1][0][0] += .2
        with self.assertRaisesRegex(ValueError, 'изменилось'):
            await export(self.b, payload)
        with self.assertRaises(ValueError):
            self.compile(editor_response=True, export_intervals=[[0,1]])

    async def test_safe_paths(self):
        for mode in ('frame','travel'):
            content, _, _ = await export(self.b, dict(self.request, mode=mode))
            rows = commands(content.decode().splitlines())
            self.assertEqual(rows[:3], ['G21','G90','G94'])
            self.assertEqual([s for s in rows if 'Z' in s], ['G1 Z0.00 F700'])
            self.assertGreater(len(rows), 8)
            self.assertTrue(rows[-1].startswith('G1 X0.000 Y0.000'))

    async def test_physical_first_point_and_bounds(self):
        first=dict(self.doc['page'],zero_at_first_stroke=True)
        p={'paragraph_styles':[{'align':'center'},{}]}
        text=dict(self.doc['text'],content='ABC\n123')
        for angle in [0,90,180,270]:
            for order in ['natural','tsp','serpentine']:
                page=dict(first,rotation=angle)
                machine=dict(self.doc['machine'],order_mode=order)
                doc=dict(self.doc,page=page,text=text,realism=p,machine=machine)
                result=self.compile(page=page,text=text,realism=p,machine=machine)
                self.assertEqual(result['print_strokes'][0][0],[0.,0.])
                x,y=result['stats']['first_ink_origin']
                self.assertEqual(x,result['stats']['print_origin_x'])
                self.assertEqual(y,result['stats']['print_origin_y'])
                ref=result['stats']['reference_anchor']
                if order=='natural':
                    a,b=result['editor_strokes'][0][0]
                    self.assertAlmostEqual(ref['x'],a,places=3)
                    self.assertAlmostEqual(ref['y'],b,places=3)
                content, _, _=await export(self.b,dict(self.request,document=doc,mode='travel'))
                self.assertIn(b'G1 X0.000 Y0.000',content)
        with self.assertRaises(ValueError):
            self.compile(page=dict(first,zero_on_baseline=True))

    async def test_fail_closed(self):
        for changes in (dict(pages=[]),dict(pages=[0,0]),dict(pages=[0,4]),dict(pages=[True]),
                        dict(pages=list(range(101))),dict(mode='arbitrary'),dict(gcode_full=['G1 Z57']),
                        dict(document=dict(self.doc,text={'font_id':'font_01','content':'㑧'})),
                        dict(document=dict(self.doc,export_intervals=[[0,0]]))):
            with self.assertRaises(ValueError, msg=str(changes)):
                await export(self.b, dict(self.request, **changes))
        self.b.serial_engine.travel_limits=(0,0,1,1)
        with self.assertRaises(ValueError):
            await export(self.b,self.request)

    async def test_stale_travel_limits(self):
        from unittest.mock import patch
        self.b.serial_engine.travel_limits=(-100,-100,500,500)
        with patch.object(self.b.serial_engine,'travel_stale',True,create=True):
            with self.assertRaisesRegex(ValueError,'Ноль'):
                await export(self.b,self.request)

    async def test_physical_rule_and_automatic_baseline_use_paper_pitch(self):
        body=dict(self.doc['page'],height=60,margin_top=2,margin_bottom=4,first_rule=3,
                  squared=False,zero_on_baseline=True)
        p={'_guide_origin':2,'_guide_step':14,'_guide_pitch':7}
        job=dict(page=body,text=dict(self.doc['text'],size=4,line_spacing=14,content='A\nB\nC\nD\nE\nF'),
                 realism=p,sketches=[])
        def verify(rows,index=0):
            result=self.compile(**job,active_page_idx=index)
            self.assertEqual([x['y'] for x in result['lines']],rows)
            self.assertEqual(result['stats']['print_origin_y'],rows[0])
        verify([16,30,44])
        verify([2,16,30],1)
        body.update(margin_top=0,first_rule=0)
        p['_guide_origin']=0
        verify([7,21,35,49])
        body.update(margin_top=16,squared=True)
        p.update(_guide_pitch=5,_guide_origin=5,_guide_step=10)
        job['text']['line_spacing']=10
        verify([20,30,40,50])
        verify([20,30],1)
        body['first_rule']=5
        verify([25,35,45,55])
        verify([20,30],1)
        p['_guide_pitch']=6
        with self.assertRaises(ValueError):
            self.compile(**job)

    async def test_cli_and_editor_use_same_first_rule(self):
        import studio_cli as cli
        from types import SimpleNamespace
        options=SimpleNamespace(paper=None,margin=None,size=None,line_spacing=None)
        backend=SimpleNamespace(font_engine=self.b.font_engine,override_font=None)
        project={'text':'A\nB\nC','fontSize':4,'marginTop':2,'gridType':'lined',
                 'gridSettings':dict(firstRule=3,ruleMm=7,lineStride=2,writeOnLines=True)}
        for mode,step,first,pitch,margin,rule,ys in [
                ('lined',14,2,7,2,3,[16,30,44]),
                ('squared',10,5,5,16,0,[20,30,40]),
                ('squared',10,5,5,16,5,[25,35,45])]:
            project.update(gridType=mode,marginTop=margin)
            project['gridSettings'].update(firstRule=rule,cellMm=5,rowStride=2)
            job=cli.document(options,backend,project)
            job['realism']['layout_seed']=1777
            ui=dict(job,page=dict(job['page'],first_rule=rule,squared=mode=='squared'),
                    realism=dict(job['realism'],_guide_pitch=pitch,_guide_origin=first,_guide_step=step))
            cli_result=self.compile(**job)
            self.assertEqual([x['y'] for x in cli_result['lines']],ys)
            self.assertEqual(cli_result['editor_strokes'],self.compile(**ui)['editor_strokes'])
        options.line_spacing=9
        self.assertNotIn('first_rule',cli.document(options,backend,project)['page'])

    async def test_continue_on_rule_even_odd_and_next_page(self):
        body=dict(self.doc['page'],height=56,margin_top=2,margin_bottom=4,first_rule=4,squared=True,zero_on_baseline=True)
        p={'_guide_origin':5,'_guide_step':10}
        job=dict(page=body,text=dict(self.doc['text'],size=4,content='A\nB\nC\nD\nE\nF'),realism=p,sketches=[])
        result=self.compile(**job)
        self.assertEqual([x['y'] for x in result['lines']],[20,30,40,50])
        self.assertEqual(result['stats']['print_origin_y'],20)
        extra=self.compile(**job,active_page_idx=1)
        self.assertEqual([x['y'] for x in extra['lines']],[5,15])
        self.assertEqual(extra['stats']['print_origin_y'],5)
        body.update(squared=False,first_rule=2)
        p.update(_guide_origin=2,_guide_step=8)
        self.assertEqual([x['y'] for x in self.compile(**job)['lines']],[10,18,26,34,42,50])
        for value in (True,-1,50,1.3,'4'):
            body['first_rule']=value
            with self.assertRaises(ValueError):self.compile(**job)


if __name__ == '__main__':
    unittest.main()

