"""CLI font conversion checks using tiny generated fonts and the built-in collection."""
from _app_paths import SOURCE
import io
import json
from pathlib import Path
import unittest

from fontTools.fontBuilder import FontBuilder
from fontTools.pens.t2CharStringPen import T2CharStringPen
from fontTools.pens.ttGlyphPen import TTGlyphPen

import studio_tools as tools
from test_studio_tools import Local


def outline(kind):
    ttf=kind!='otf'
    fb=FontBuilder(1000,isTTF=ttf)
    order=['.notdef','H','A','uni0411','uni03B1']
    fb.setupGlyphOrder(order)
    fb.setupCharacterMap({ord(c):n for c,n in zip('HAБα',order[1:])})
    glyphs={}
    for name in order:
        pen=TTGlyphPen(None) if ttf else T2CharStringPen(800,None)
        if name!='.notdef':
            pen.moveTo((80,0))
            for p in [(80,700),(155,700),(155,385),(510,385),(510,700),(585,700),
                      (585,0),(510,0),(510,320),(155,320),(155,0)]:
                pen.lineTo(p)
            pen.closePath()
        glyphs[name]=pen.glyph() if ttf else pen.getCharString()
    if ttf:
        fb.setupGlyf(glyphs)
    else:
        fb.setupCFF('ArcticSample',dict(FullName='Arctic Sample',FamilyName='Arctic',Weight='Regular'),glyphs,{})
    fb.setupHorizontalMetrics({g:(800,80) for g in order})
    fb.setupHorizontalHeader(ascent=800,descent=-200)
    fb.setupNameTable(dict(familyName='Arctic Sample',styleName='Regular'))
    fb.setupOS2(sTypoAscender=800,sTypoDescender=-200,usWinAscent=800,usWinDescent=200)
    fb.setupPost()
    if kind=='woff':
        fb.font.flavor='woff'
    data=io.BytesIO()
    fb.save(data)
    return data.getvalue()


class Conversion(Local):
    def test_synthetic_ttf_otf_and_woff_to_centreline(self):
        for kind in ('ttf','otf','woff'):
            with self.subTest(kind=kind):
                path=self.data('sample.'+kind,outline(kind))
                target=self.root/(kind+'.plotfont')
                report=self.execute(path,'--convert-font',target,'--characters','HAБα*!')
                self.assertEqual(report['characters'],4)
                self.assertEqual(report['missing'],['*','!'])
                data=json.loads(target.read_bytes())
                lines=data['glyphs']['H']['strokes']
                self.assertTrue(all(0<len(line)<40 for line in lines))
                self.assertTrue(all(line[0]!=line[-1] for line in lines))
                ys=[p[1] for line in lines for p in line]
                self.assertAlmostEqual(max(ys),20.,places=2)
                self.assertAlmostEqual(min(ys),0.,places=2)
                note=self.data(kind+'.txt','HAБα'.encode())
                compiled=self.execute(note,'--font',target,'--analyze')
                self.assertTrue(compiled['documents'][0]['pages'][0]['can_export_program'])
        self.net.assert_not_called()

    def test_installed_font_and_explicit_sample_with_anchors_and_dots(self):
        first=self.execute('--font','font_01','--characters','0AB','--convert-font',self.root/'hand.svg')
        self.assertGreater(first['variants'],0)
        source=dict(name='Hand',glyphs={
            'A':dict(width=12.25,strokes=[[[0,0],[6,20],[12,0]],[[1,4]]],in_point=[.125,1],_editorLeft=-.5,
                     join_out=dict(point=[11,2],handle=[13,3]),join_in=[0,0],connections_enabled=True),
            'A_v2':dict(width=13,strokes=[[[0,0],[7,20],[13,0]]],out_point=[13,0]),
            'A_v3':dict(width=14,strokes=[[[0,0],[9,20],[14,0]]],connections_disabled=True),
            '♥':dict(width=14,strokes=[[[3,3],[5,11]]])},cap_height=20,cursive_enabled=True)
        path=self.data('hand.json',source)
        svg=self.root/'exchange.svg'
        detail=self.execute(path,'--convert-font',svg,'--font-name','A & B')
        self.assertEqual(detail['characters'],2)
        self.assertEqual(detail['variants'],4)
        roundtrip=self.root/'restored.json'
        self.execute(svg,'--convert-font',roundtrip)
        result=json.loads(roundtrip.read_bytes())
        self.assertEqual(result['glyphs'],source['glyphs'])
        self.assertTrue(result['cursive_enabled'])
        self.assertEqual(result['name'],'A & B')
        self.execute(svg,'--convert-font',roundtrip,code=2)

    def test_bundled_handwriting_roundtrip(self):
        collection=sorted((SOURCE / 'fonts').glob('font_*.json'))
        self.assertTrue(collection)
        for file in collection:
            with self.subTest(file=file.name):
                a,b=tools.Handwriting(None),tools.Handwriting(None)
                a.native(json.loads(file.read_bytes()))
                tools.safe_svg(tools.svg_export(a),b)
                self.assertTrue(a.mapping)
                self.assertEqual(a.mapping,b.mapping)
                self.assertEqual(a.cap,b.cap)

    def test_512_svg_forms_positions_and_multiple_ofl_records(self):
        from font_catalog import Catalog
        catalog=Catalog(SOURCE/'static')
        source,_=catalog.prepare('caveat','ЖA')
        other,_=catalog.prepare('neucha','ЖA')
        keys=('license','license_text','copyright','source','author')
        source['additional_licenses']=[{key:other[key] for key in keys}]
        def form(i):
            return dict(width=16,strokes=[[[0,0],[.01*i,20],[12,0]],[[1,4]]],
                        position='medial',context=dict(before='&',after='"'),leadIn=.25,lift=-.1)
        glyphs=source['glyphs']
        glyphs['Ж_v2']=form(2)
        glyphs['Ж_v3']=form(3)
        glyphs['Ж'].update(variants=[form(i) for i in range(4,513)],
                           word_positions=dict(start=4,middle=1,end=512,single=0))
        svg=self.root/'context.svg'
        report=self.execute(self.data('context.json',source),'--convert-font',svg)
        self.assertEqual(report['variants'],513)
        self.assertEqual(report['extra_variants'],0)
        dest=self.root/'context-out.json'
        self.execute(svg,'--convert-font',dest)
        restored=json.loads(dest.read_bytes())
        self.assertEqual(restored['glyphs'],glyphs)
        self.assertEqual(restored['additional_licenses'],source['additional_licenses'])
        for key in keys:
            self.assertEqual(restored[key],source[key])
        self.net.assert_not_called()

    def test_sparse_legacy_assignments_and_explicit_empty_slots(self):
        first=dict(width=12,strokes=[[[0,0],[10,20]]],word_positions=dict(end=512))
        last=dict(width=11,strokes=[[[2,0],[9,17]]])
        base=tools.Handwriting(None)
        base.put('A',1,first)
        base.put('A',512,last)
        empty=tools.Handwriting(None)
        tools.safe_svg(tools.svg_export(base),empty)
        data=empty.json()
        self.assertEqual(len(data['glyphs']['A']['variants']),509)
        self.assertEqual(data['glyphs']['A']['variants'][-1],last)
        again=tools.Handwriting(None)
        again.native(data)
        self.assertEqual(base.mapping,again.mapping)
        legacy=tools.Handwriting(None)
        legacy.native(dict(glyphs={'A':dict(first,variants=[last,first]),'A_v2':dict(strokes=[])}))
        self.assertNotIn(('A',2),legacy.mapping)
        self.assertEqual(legacy.mapping['A',3],last)
        self.assertEqual(legacy.mapping['A',4]['strokes'],first['strokes'])

    def test_oversized_variant_count_is_reported(self):
        path='<glyph unicode="A" d="M0 0L100 700"/>'
        xml=('<svg xmlns="http://www.w3.org/2000/svg"><defs><font horiz-adv-x="500">'
             '<font-face cap-height="700"/>'+path*515+'</font></defs></svg>').encode()
        hand=tools.Handwriting(None)
        tools.safe_svg(xml,hand)
        self.assertEqual(len(hand.mapping),512)
        self.assertEqual(hand.extra,3)

    def test_svg_paths_are_geometry_only(self):
        xml='<svg xmlns="http://www.w3.org/2000/svg"><defs><font horiz-adv-x="500"><font-face cap-height="700"/>'
        xml+='<glyph unicode="P" d="M0 0 L0 700 C600 720 600 270 0 300 Z"/>'
        xml+='<glyph unicode="P" d="M0 0 L0 700 Q600 420 0 300"/>'
        xml+='</font></defs></svg>'
        src=self.data('hershey.svg',xml.encode())
        target=self.root/'hershey.json'
        result=self.execute(src,'--convert-font',target)
        self.assertEqual(result['variants'],2)
        record=json.loads(target.read_bytes())['glyphs']['P']
        self.assertGreater(len(record['strokes'][0]),4)
        self.assertEqual(record['strokes'][0][1],[0.,20.])
        for unsafe in ('<script>alert(1)</script>','<image href="https://invalid.example/img"/>',
                       '<g onclick="trigger()"/>','<foreignObject/>','<use href="#external"/>'):
            src.write_bytes(xml.replace('<defs>',unsafe+'<defs>').encode())
            self.execute(src,'--convert-font',self.root/'denied.json',code=1)
        self.assertFalse((self.root/'denied.json').exists())
        self.net.assert_not_called()

    def test_catalogue_and_limits(self):
        catalog=tools.alphabet_map()
        self.assertIn('ẞ',catalog['de'])
        self.assertIn('ệ',catalog['vi'])
        self.assertIn('Ё',catalog['ru'])
        self.assertIn('İ',catalog['tr'])
        self.assertIn('Ω',catalog['el'])
        self.assertGreaterEqual(len(catalog),55)
        self.execute('--font','font_01','--convert-font',self.root/'en.json','--alphabet','en,digits')
        subset=json.loads((self.root/'en.json').read_bytes())['glyphs']
        self.assertTrue(subset)
        self.assertTrue(all(k[0] in catalog['en']+catalog['digits'] for k in subset))
        self.execute('--font','font_01','--convert-font',self.root/'bad.json','--alphabet','invalid',code=1)
        self.execute('--font','font_01','--convert-font',self.root/'bad.json','--alphabet','ru','--characters','A',code=2)
        bad=self.data('bad.woff',b'wOFF'+b'OTTO'+b'\xff'*1000)
        self.execute(bad,'--convert-font',self.root/'bad.json',code=1)
        self.assertFalse((self.root/'bad.json').exists())


if __name__=='__main__':
    unittest.main()
