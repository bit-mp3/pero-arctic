"""Synthetic pen paths, the project's own fonts and isolated local API tests."""
from _app_paths import SOURCE
import asyncio
import base64
import copy
import io
import json
from pathlib import Path
import struct
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import zipfile

from font_catalog import Catalog
from font_engine import FontEngine
import font_interchange as fx


ROOT = SOURCE


def pack(entries, stored=False):
    data = io.BytesIO()
    with zipfile.ZipFile(data, 'w', compression=zipfile.ZIP_STORED if stored else zipfile.ZIP_DEFLATED) as z:
        for name, val in entries.items():
            z.writestr(name, val if isinstance(val, bytes) else json.dumps(val))
    return data.getvalue()


def record(ch, coords, flags):
    return struct.pack('>HI', ord(ch), len(coords)) + struct.pack('>' + 'f' * len(coords), *coords) + \
           struct.pack('>I', len(flags)) + bytes(flags)


def demo():
    return dict(name='My ABC', cap_height=20, default_width=12, descender=-10, cursive_enabled=True,
                custom_symbols=['π'], glyphs={
        'Ж': dict(strokes=[[[0, 20], [7, 9.5], [12, 0]], [[0, 0], [12, 20]]], width=14,
                  connections_enabled=True, in_point=[0, 20], out_point=[12, 0],
                  join_in={'point': [0, 20], 'handle': [1.5, 23]}),
        'Ж_v2': dict(width=16, strokes=[[[1, 21], [10, 0]]]),
        'Ж_v3': dict(width=15, strokes=[[[1, 19], [14, -2]]]),
        'π': dict(width=12, strokes=[[[-1, 13], [11, 12]], [[6, 12], [4, -1]]]),
        '.': dict(width=5, strokes=[[[2, 0]]]),
    })


def vector(glyphs):
    return dict(format='strokefont', version=1, units=1000, name='Synthetic', source='Local',
                license='Test', glyphs=glyphs)


class ExchangeTests(unittest.TestCase):
    def test_numeric_gfont_with_negative_bearing_and_shifted_guides(self):
        for stored in (True, False):
            data = pack({
                '72': record('H', [-40, -180, -40, 120, 90, -180, 90, 120, -40, 5, 90, 5], [0,1,0,1,0,1]),
                '103': record('g', [130, -110, 150, 100, 145, 210], [0,1,1]),
                '46': record('.', [0, 120], [0]),
            }, stored)
            font, counts = fx.decode(data, 'gfont')
            self.assertEqual(len(font['glyphs']['H']['strokes']), 3)
            self.assertEqual(font['glyphs']['H']['strokes'][0], [[0, 20], [0, 0]])
            self.assertEqual(font['glyphs']['.']['strokes'], [[[0, 0]]])
            subset, stats = fx.decode(data, 'gfont', ' gg???')
            self.assertEqual(subset['glyphs']['g'], font['glyphs']['g'])
            self.assertEqual(subset['glyphs']['g']['strokes'][0][-1][1], -6)
            self.assertEqual(stats['missing'], '?')
            self.assertEqual(counts['points'], 10)
            higher, _ = fx.decode(data, 'gfont', 'H', 2)
            self.assertEqual(higher['glyphs']['H']['strokes'][0], [[0, 22], [0, 2]])

    def test_openhand_forms_dedup_join_and_extra_variant(self):
        forms = [dict(strokes=[[dict(x=3, y=-200, pressure=.65, time=10), dict(x=x, y=0)]],
                      advance=124, originX=1, position='final',
                      entry=dict(stroke=0, end='start'), exit=dict(stroke=0, end='end'))
                 for x in (93, 94, 95, 96)]
        data = pack({'65': record('A', [3,-200,94,0], [0,1]),
                     'openhand/65.forms.json': dict(version=1, forms=forms),
                     'openhand/65.pen.json': dict(version=1, points=[])})
        font, stats = fx.decode(data, 'gfont')
        self.assertEqual((stats['count'],stats['variants'],stats['limited']), (1,4,0))
        self.assertTrue(stats['pen'])
        self.assertEqual(font['glyphs']['A']['in_point'], [.2,20])
        self.assertEqual(font['glyphs']['A']['out_point'], [9.3,0])
        self.assertEqual(font['glyphs']['A']['width'], 12.4)
        self.assertEqual(font['glyphs']['A_v2']['strokes'][0][1][0], 9.2)
        self.assertEqual(font['glyphs']['A']['variants'][0]['position'],'final')

    def test_gfont_binary_is_standard_and_geometry_survives(self):
        original = demo()
        was = copy.deepcopy(original)
        raw, stats, _ = fx.encode(original, 'gfont')
        self.assertEqual(stats['variants'], 5)
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            self.assertEqual(z.testzip(), None)
            self.assertEqual(z.read('1046'), record('Ж', [0,-320,112,-152,192,0,0,0,192,-320],[0,1,1,0,1]))
            forms = json.loads(z.read('openhand/1046.forms.json'))
            self.assertEqual(len(forms['forms']), 3)
            self.assertEqual(forms['forms'][0]['entry'], dict(stroke=0, end='start'))
            self.assertEqual(forms['forms'][0]['exit'], dict(stroke=0, end='end'))
        result, _ = fx.decode(raw, 'gfont')
        self.assertEqual(result['glyphs'], original['glyphs'])
        self.assertEqual(result['custom_symbols'], original['custom_symbols'])
        self.assertEqual(original, was)
        result, _ = fx.decode(raw, 'gfont', shift=-1)
        self.assertEqual(result['glyphs']['Ж']['join_in']['handle'], [1.5, 22])

    def test_long_context_lists_retain_all_256_forms_and_hints(self):
        forms=[dict(strokes=[[dict(x=0,y=-300),dict(x=60+i,y=0)]],position='medial',
                    context=dict(before='К',after='я'),leadIn=0.25,lift=-.1)
               for i in range(256)]
        raw=pack({'72':record('H',[0,-300,60,0],[0,1]),
                  'openhand/72.forms.json':dict(version=1,forms=forms)})
        font,stats=fx.decode(raw,'gfont')
        self.assertEqual(stats['limited'],0)
        self.assertEqual(stats['variants'],256)
        self.assertEqual(set(font['glyphs']),{'H','H_v2','H_v3'})
        base=font['glyphs']['H']
        self.assertEqual(len(base['variants']),253)
        self.assertTrue(all('variants' not in g for g in base['variants']))
        self.assertEqual(base['variants'][0]['strokes'][0][1],[4.2,0])
        self.assertEqual(base['variants'][-1]['context'],{'before':'К','after':'я'})
        self.assertEqual(base['variants'][-1]['leadIn'],.25)
        self.assertEqual(base['variants'][-1]['lift'],-.1)
        base['word_positions']=dict(start=256,middle=5,end=18,single=1)
        data,summary,_=fx.encode(font,'gfont')
        self.assertEqual(summary['variants'],256)
        restored,preview=fx.decode(data,'gfont')
        self.assertEqual(restored['glyphs'],font['glyphs'])
        self.assertEqual(preview['variants'],256)
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            exported=json.loads(z.read('openhand/72.forms.json'))['forms']
            self.assertEqual(exported[-1]['position'],'initial')
            self.assertEqual(exported[-1]['context'],{'before':'К','after':'я'})
        single,_,_=fx.encode(font,'strokefont',variant=256)
        self.assertEqual(json.loads(single)['glyphs']['H'],[[0,-1000,1050,0]])

    def test_legacy_inline_and_explicit_empty_slots(self):
        def glyph(x):
            return dict(width=11,strokes=[[[0,18],[x,0]]])
        primary=glyph(1)
        primary['variants']=[glyph(i) for i in (2,4,5)]
        primary['word_positions']={'start':4,'middle':2,'end':5}
        src=dict(name='Local',glyphs={'H':primary,'H_v3':glyph(3)})
        raw,stats,_=fx.encode(src,'gfont')
        back=fx.decode(raw,'gfont')[0]['glyphs']
        self.assertEqual(stats['variants'],5)
        self.assertEqual(back['H_v2'],glyph(2))
        self.assertEqual(back['H_v3'],glyph(3))
        self.assertEqual(back['H']['variants'],[glyph(4),glyph(5)])
        src['glyphs']['H_v2']=dict(strokes=[])
        v,stats,_=fx.encode(src,'strokefont',variant=4)
        self.assertEqual(json.loads(v)['glyphs']['H'],[[0,-900,100,0]])
        v,stats,_=fx.encode(src,'strokefont',variant=2)
        self.assertEqual(stats['fallback'],1)
        self.assertEqual(json.loads(v)['glyphs']['H'],[[0,-900,50,0]])
        raw,stats,_=fx.encode(src,'gfont')
        back=fx.decode(raw,'gfont')[0]['glyphs']
        self.assertEqual(back['H']['word_positions'],{'start':3,'end':4})

    def test_limits_keep_all_primary_paths_and_warn(self):
        records=[dict(strokes=[[dict(x=0,y=-300),dict(x=60+i,y=0)]]) for i in range(515)]
        raw=pack({'72':record('H',[0,-300,60,0],[0,1]),'65':record('A',[0,-300,10,0],[0,1]),
                  'openhand/72.forms.json':dict(version=1,forms=records)})
        font,stats=fx.decode(raw,'gfont')
        self.assertEqual(stats['variants'],513)
        self.assertEqual(stats['maximum'],512)
        self.assertEqual(stats['limited'],3)
        self.assertEqual(len(font['glyphs']['H']['variants']),509)
        source=copy.deepcopy(font)
        source['glyphs']['H']['variants'].append(source['glyphs']['H_v2'])
        _,stats,_=fx.encode(source,'gfont')
        self.assertEqual(stats['limited'],1)
        with patch.object(fx,'MAX_POINTS',8):
            few,stats=fx.decode(raw,'gfont')
            self.assertIn('A',few['glyphs'])
            self.assertEqual(stats['limited'],512)
            self.assertEqual(stats['points'],8)
            _,stats,_=fx.encode(font,'gfont')
            self.assertEqual(stats['limited'],509)

    def test_stroke_variants_metrics_and_json(self):
        data = json.dumps(vector({'A': [[0,0,280,-800,560,0],[150,-300,420,-300]], 'у': [[0,-500,160,240]]})).encode()
        result, _ = fx.decode(data, 'strokefont')
        self.assertEqual(result['glyphs']['A']['strokes'][0][1], [7,20])
        self.assertEqual(result['glyphs']['у']['strokes'][0][-1], [4,-6])
        raw, stats, _ = fx.encode(demo(), 'strokefont', 'Жπ', 3)
        v = json.loads(raw)
        self.assertEqual([v['format'], v['version'], v['units']], ['strokefont',1,1000])
        self.assertEqual(v['glyphs']['Ж'], [[50,-950,700,100]])
        self.assertEqual(stats['fallback'], 1)
        self.assertEqual(stats['extra'], 2)
        new, _ = fx.decode(raw,'strokefont')
        self.assertEqual(new['glyphs']['Ж'], demo()['glyphs']['Ж_v3'])

    def test_unicode_beyond_gfont_and_empty_selection(self):
        t = demo()
        t['glyphs']['𝛑'] = t['glyphs']['π']
        _, stats, _ = fx.encode(t, 'gfont', '𝛑π')
        self.assertEqual(stats['bmp'],1)
        raw, _, _ = fx.encode(t,'strokefont','𝛑')
        self.assertIn('𝛑',fx.decode(raw,'strokefont')[0]['glyphs'])
        with self.assertRaises(fx.Problem):
            fx.encode(t, 'gfont', '𝛑')

    def test_reports_malformed_records_before_saving(self):
        record_a = record('A', [0,0,1,-1], [0,1])
        for bad in [record_a[:-1], record_a + b'x', record('X',[1,2],[0]),
                    record('A',[1,2],[1]), record('A',[1,2],[2]),
                    record('A',[float('inf'),0],[0]),record('A',[float('nan'),0],[0])]:
            with self.assertRaises(ValueError):
                fx.decode(pack({'65':bad}),'gfont')
        for bad in [dict(glyphs={'A':[[1,2]]}), vector({'A':[[1]]}), vector({'A':[[True,1]]}),
                    vector({'A':[['bad',1]]}),vector({'A':[[1,float('inf')]]}),
                    vector({'A':[[1,2]*12001]}), dict(vector({'H':[[1,2]]}),version=2)]:
            with self.assertRaises(ValueError):
                fx.decode(json.dumps(bad).encode(),'strokefont')
        with self.assertRaises(ValueError):
            fx.decode(b'{"format":"strokefont","version":1,"units":1000,"glyphs":{"A":[[0,0]],"A":[[1,2]]}}','strokefont')

    def test_only_plain_safe_zip_data(self):
        base = record('A',[0,0,9,-18],[0,1])
        for name in ('../65', 'folder/65', 'openhand/../65', '065', '65.exe','openhand/65.py','65536','55296'):
            with self.assertRaises(ValueError):
                fx.decode(pack({'65':base, name:base}),'gfont')
        raw = pack({'65':base})
        encrypted = bytearray(raw)
        encrypted[encrypted.index(b'PK\x01\x02')+8] |= 1
        with self.assertRaisesRegex(fx.Problem,'zip'):
            fx.decode(bytes(encrypted),'gfont')
        with patch.object(fx, 'MAX_PACKED', 6), self.assertRaisesRegex(fx.Problem,'size'):
            fx.decode(raw,'gfont')
        with self.assertRaisesRegex(fx.Problem,'zip'):
            fx.decode(raw[:-17],'gfont')

    def test_ofl_credits_preserved_both_ways(self):
        catalog = Catalog(ROOT / 'static')
        for row in catalog.entries():
            source, _ = catalog.prepare(row['id'],'ЖиA1')
            for kind in ('gfont', 'strokefont'):
                raw, _, _ = fx.encode(source,kind)
                restored, _ = fx.decode(raw,kind)
                for key in ('license','license_text','copyright','source','author'):
                    self.assertEqual(restored[key],source[key])
                self.assertIn('WARRANTY',restored['license_text'])

    def test_all_bundled_styles(self):
        count=0
        for path in sorted((ROOT/'fonts').glob('font_*.json')):
            current=json.loads(path.read_bytes())
            count+=1
            for kind in ('gfont','strokefont'):
                data,expected,groups=fx.encode(current,kind)
                recovered,stats=fx.decode(data,kind)
                for key in ('points','variants','count'):
                    self.assertEqual(expected[key],stats[key])
                for ch,items in groups.items():
                    for slot,glyph in enumerate(items,1):
                        item=recovered['glyphs'][fx.key_for(ch,slot)]
                        self.assertAlmostEqual(item['width'],glyph['width'],places=5)
                        self.assertEqual(len(item['strokes']),len(glyph['strokes']))
                        for a,b in zip(item['strokes'],glyph['strokes']):
                            self.assertEqual(len(a),len(b))
                            self.assertLessEqual(max(abs(x-y) for p,q in zip(a,b) for x,y in zip(p,q)),
                                                 .01001 if kind=='strokefont' else .00001)
        self.assertGreaterEqual(count,10)

    def test_api_preview_does_not_store_or_replace_any_file(self):
        async def run(engine):
            handlers={}
            fx.install(SimpleNamespace(router=SimpleNamespace(add_post=lambda k,h:handlers.update({k:h}))),
                       SimpleNamespace(font_engine=engine))
            async def submit(action,status=200,**body):
                async def payload():
                    return dict(action=action,lang='en',**body)
                res=await handlers['/api/font-exchange'](SimpleNamespace(content_length=100,json=payload))
                self.assertEqual(res.status,status)
                return res.body if res.content_type=='application/octet-stream' else json.loads(res.body)
            await submit('preview',400,direction='export',id='missing',kind='gfont')
            proof=await submit('preview',direction='export',draft=demo(),kind='gfont')
            await submit('add',400,name='test',confirm=True,ticket=proof['ticket'])
            raw=await submit('download',ticket=proof['ticket'],confirm=True)
            signed=await submit('preview',direction='import',kind='gfont',file=base64.b64encode(raw).decode())
            for name in ['<script>', '../outside', 0]:
                await submit('add',400,name=name,confirm=True,ticket=signed['ticket'])
            await submit('add',400,name='ABC',confirm=1,ticket=signed['ticket'])
            self.assertEqual(len(engine.fonts),1)
            saved=await submit('add',name='ABC',confirm=True,ticket=signed['ticket'],id='user_1')
            self.assertEqual(saved['name'],'ABC (2)')
            await submit('add',400,name='ABC',confirm=True,ticket=signed['ticket'])
            self.assertEqual(len(engine.fonts),2)
            self.assertEqual(engine.fonts['user_1']['glyphs'],{})
            self.assertEqual(engine.fonts[saved['id']]['glyphs'],demo()['glyphs'])
            another=await submit('preview',direction='export',draft=demo(),kind='gfont')
            with patch('font_interchange.time.monotonic',return_value=1e14):
                await submit('download',400,confirm=True,ticket=another['ticket'])
        with tempfile.TemporaryDirectory() as work:
            folder=Path(work)
            engine=FontEngine(str(folder/'empty'),str(folder/'handwriting'))
            engine.save_user_font(dict(id='user_1',name='ABC',glyphs={}))
            asyncio.run(run(engine))


if __name__=='__main__':
    unittest.main()
