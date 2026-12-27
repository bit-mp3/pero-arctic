"""Small real DXF, SVG, PDF and G-code fixtures. All geometry is in memory."""
import _app_paths  # Make source modules available to standalone runs.
import io
import math
import unittest
from unittest.mock import patch

from pypdf import PdfWriter
from pypdf.generic import (ArrayObject, DecodedStreamObject, DictionaryObject,
                           NameObject, NumberObject, RectangleObject)

from drawing_reader import read


def dxf(entities, *, units=4, tables=(), blocks=(), reverse=False):
    data=[0,'SECTION',2,'HEADER',9,'$INSUNITS',70,units,0,'ENDSEC',
          0,'SECTION',2,'TABLES',*tables,0,'ENDSEC',0,'SECTION',2,'BLOCKS',*blocks,0,'ENDSEC',
          0,'SECTION',2,'ENTITIES',*entities,0,'ENDSEC',0,'EOF']
    return ('\r\n'.join(map(str,data))+'\r\n').encode('cp1251' if reverse else 'utf8')


def svg(body, heading='width="100mm" height="50mm" viewBox="0 0 100 50"'):
    return ('<svg xmlns="http://www.w3.org/2000/svg" '+heading+'>'+body+'</svg>').encode('utf-8')


def as_pdf(operations, rotate=0, form=None, font=False):
    writer=PdfWriter()
    page=writer.add_blank_page(720,360)
    if rotate:
        page.rotate(rotate)
    def stream(code):
        obj=DecodedStreamObject()
        obj.set_data(code)
        return obj
    if font:
        fonts=DictionaryObject({NameObject('/F1'):DictionaryObject({
            NameObject('/Type'):NameObject('/Font'),NameObject('/Subtype'):NameObject('/Type1'),
            NameObject('/BaseFont'):NameObject('/Helvetica')})})
        page['/Resources'][NameObject('/Font')]=fonts
    if form:
        obj=stream(form)
        obj[NameObject('/Type')]=NameObject('/XObject')
        obj[NameObject('/Subtype')]=NameObject('/Form')
        obj[NameObject('/BBox')]=RectangleObject([0,0,72,72])
        obj[NameObject('/Matrix')]=ArrayObject([NumberObject(x) for x in [1,0,0,1,72,0]])
        page['/Resources'][NameObject('/XObject')]=DictionaryObject({NameObject('/test'):writer._add_object(obj)})
    page[NameObject('/Contents')]=writer._add_object(stream(operations))
    page2=writer.add_blank_page(144,144)
    page2[NameObject('/Contents')]=writer._add_object(stream(b'0 0 72 72 re S'))
    pdf=io.BytesIO()
    writer.write(pdf)
    return pdf.getvalue()


class DrawingReaderTests(unittest.TestCase):
    def assert_points_inside(self, result):
        self.assertTrue(result['strokes'])
        for line in result['strokes']:
            self.assertGreaterEqual(len(line),2)
            for x,y in line:
                self.assertTrue(0<=x<=result['width']+1e-4 and 0<=y<=result['height']+1e-4,(x,y))

    def test_dxf_units_negative_origin_layers_and_hidden(self):
        drawing=dxf([0,'LINE',8,'Размеры',10,-2,20,-5,11,0,21,-4,
                     0,'LINE',8,'Axis',10,0,20,0,11,10,21,0,
                     0,'LINE',8,'Off',10,0,20,0,11,100,21,100],
                    units=1,tables=[0,'LAYER',2,'Off',62,-7],reverse=True)
        result=read(drawing,'.DXF',layers=['Размеры'])
        self.assertEqual(result['layers'],['Размеры','Axis'])
        self.assertEqual(result['strokes'],[[[0,25.4],[50.8,0]]])
        self.assertEqual(result['width'],50.8)
        self.assert_points_inside(result)
        self.assertEqual(read(drawing,'dxf')['width'],304.8)

    def test_old_and_light_polylines_bulge_and_arc(self):
        data=dxf([0,'LWPOLYLINE',70,0,10,0,20,0,42,1,10,20,20,0])
        arc=read(data,'dxf')
        self.assertEqual((arc['width'],arc['height']),(20,10))
        self.assertGreater(len(arc['strokes'][0]),10)
        self.assertEqual(arc['strokes'][0][0],[0,0])
        self.assertAlmostEqual(max(p[1] for p in arc['strokes'][0]),10)
        classic=read(dxf([0,'POLYLINE',70,1,0,'VERTEX',10,0,20,0,
                          0,'VERTEX',10,30,20,0,0,'VERTEX',10,30,20,10,0,'SEQEND']),'dxf')
        self.assertEqual(classic['strokes'][0][0],classic['strokes'][0][-1])
        self.assertEqual(len(classic['strokes'][0]),4)
        quarter=read(dxf([0,'ARC',10,10,20,5,40,9,50,270,51,0]),'dxf')
        self.assertEqual((quarter['width'],quarter['height']),(9,9))
        ellipse=read(dxf([0,'ELLIPSE',10,9,20,10,11,20,21,0,40,.25,41,0,42,math.tau]),'dxf')
        self.assertEqual((ellipse['width'],ellipse['height']),(40,10))

    def test_blocks_scale_rotate_base_arrays_and_solid(self):
        block=[0,'BLOCK',2,'B',10,10,20,2,0,'LINE',8,'0',10,10,20,2,11,20,21,2,0,'ENDBLK']
        obj=[0,'INSERT',2,'B',8,'Paper',10,12,20,9,41,2,42,1,50,90,70,2,44,32]
        result=read(dxf(obj,blocks=block),'dxf')
        self.assertEqual(result['layers'],['Paper'])
        self.assertEqual(result['strokes'],[[[0,52],[0,32]],[[0,20],[0,0]]])
        arrow=read(dxf([0,'SOLID',10,0,20,0,11,4,21,-1,12,4,22,1,13,4,23,1]),'dxf')
        self.assertEqual(arrow['width'],4)
        self.assertGreater(len(arrow['strokes']),1)
        self.assert_points_inside(arrow)

    def test_dxf_labels_and_dashes(self):
        seen=[]
        def labels(text,h):
            seen.append((text,h))
            return [[[0,0],[0,-h],[h,-h]]]
        labels_data=dxf([0,'TEXT',1,'22%%d',10,10,20,10,40,.3,
                         0,'MTEXT',1,r'A\PB',10,10,20,6,40,.2],units=5)
        result=read(labels_data,'dxf',render_text=labels)
        self.assertEqual(seen,[('22°',3.),('A',2.),('B',2.)])
        self.assertEqual(len(result['strokes']),3)
        table=[0,'LTYPE',2,'CUSTOM',49,2,49,-2,0,'LAYER',2,'Grid',6,'CUSTOM']
        line=dxf([0,'LINE',8,'Grid',10,0,20,0,11,10,21,0],tables=table)
        result=read(line,'dxf')
        self.assertEqual(result['strokes'],[[[0,0],[2,0]],[[4,0],[6,0]],[[8,0],[10,0]]])
        self.assert_points_inside(read(labels_data,'dxf'))

    def test_dxf_spline(self):
        result=read(dxf([0,'SPLINE',71,2,40,0,40,0,40,0,40,1,40,1,40,1,
                         10,0,20,0,10,8,20,20,10,16,20,0]),'dxf')
        self.assertEqual(result['width'],16)
        self.assertAlmostEqual(result['height'],10,delta=.1)

    def test_svg_scale_viewbox_groups_use_clipping(self):
        result=read(svg('''<defs><path id="a" d="M1 1 h3"/></defs>
          <g id="MyLayer" transform="translate(40 10) rotate(90) scale(2)">
          <use href="#a" x="1" y="2"/></g>
          <g id="Side"><line x1="-20" y1="8" x2="120" y2="8"/></g>'''),'svg')
        self.assertEqual(result['strokes'],[[[34,14],[34,20]],[[0,8],[100,8]]])
        self.assertEqual(result['layers'],['MyLayer','Side'])
        inch=read(svg('<path d="M5 10 101 106"/>',
                      'width="1in" height="72pt" viewBox="5 10 96 96"'),'svg')
        self.assertEqual(inch['strokes'],[[[0,0],[25.4,25.4]]])
        layer=read(svg('<g id="x"><path d="M0 0h5"/></g><g id="y"><path d="M0 0v5"/></g>'),'svg',layers=['y'])
        self.assertEqual(layer['strokes'],[[[0,0],[0,5]]])

    def test_svg_arcs_shapes_styles_text(self):
        seen=[]
        def renderer(text,height):
            seen.append((text,height))
            return [[[0,0],[height,-height]]]
        result=read(svg('''<style>.ignore{display:none}.dash{stroke:#444;stroke-dasharray:2,2}</style>
          <rect class="ignore" x="0" y="0" width="100" height="50"/>
          <line class="dash" x1="0" y1="0" x2="10" y2="0"/>
          <path d="M10 15 C20 15 20 20 10 25 Q5 20 10 15 M30 12 A5 5 0 0 1 40 12"/>
          <rect x="30" y="30" width="10" height="12" rx="1"/>
          <polygon points="1,1 2,1 2,2"/><circle cx="7" cy="5" r="3"/>
          <text x="50" y="40" font-size="10">Я</text>'''),'svg',render_text=renderer)
        self.assertEqual(len(result['strokes']),9)
        self.assertEqual(result['strokes'][1],[[4,0],[6,0]])
        self.assertEqual(seen,[('Я',7.3)])
        self.assertEqual(result['strokes'][-1],[[50,40],[57.3,32.7]])
        self.assert_points_inside(result)

    def test_pdf_page_clips_rotation_curves_and_forms(self):
        source=as_pdf(b'1 g 0 0 720 360 re f 0 G q 1 0 0 1 72 0 cm 0 0 m 72 72 l S Q '
                      b'0 0 m 22 17 58 86 100 45 c S /test Do',
                      form=b'0 72 m 200 72 l S')
        result=read(source,'pdf')
        self.assertEqual(result['pages'],2)
        self.assertEqual((result['width'],result['height']),(254.,127.))
        self.assertEqual(result['strokes'][0],[[25.4,127],[50.8,101.6]])
        self.assertGreater(len(result['strokes'][1]),3)
        self.assertEqual(result['strokes'][2],[[25.4,101.6],[50.8,101.6]])
        self.assert_points_inside(result)
        self.assertEqual(read(source,'pdf',2)['width'],50.8)
        self.assertEqual(read(source,'pdf',2,metadata=True)['pages'],2)
        rotated=read(as_pdf(b'0 0 m 72 0 l S',rotate=90),'pdf')
        self.assertEqual(rotated['strokes'],[[[0,0],[0,25.4]]])
        self.assertEqual((rotated['width'],rotated['height']),(127.,254.))
        with self.assertRaises(ValueError):
            read(source,'pdf',3)

    def test_pdf_dashes_and_text(self):
        calls=[]
        def render(text,height):
            calls.append((text,height))
            return [[[0,0],[height,-height]]]
        data=as_pdf(b'[18 18] 0 d 0 0 m 72 0 l S BT /F1 10 Tf 1 0 0 1 72 72 Tm (ABC) Tj ET',font=True)
        result=read(data,'pdf',render_text=render)
        self.assertEqual(result['strokes'][:2],[[[0,127],[6.35,127]],[[12.7,127],[19.05,127]]])
        self.assertEqual(calls[0][0],'ABC')
        self.assertEqual(result['strokes'][-1][0],[25.4,101.6])
        self.assertEqual(len(read(data,'pdf',labels=False)['strokes']),2)

    def test_plotter_geometry_never_executes_instructions(self):
        source=b"""; --- Generated by Pero Arctic ---
G21 G90
G1 Z0
G1 X50 Y50
G1 Z5
G1 X60 Y60
G1 Z0
G1 X0 Y0
M30
G1 X999 Y999
"""
        self.assertEqual(read(source,'gcode')['strokes'],[[[0,0],[10,10]]])
        src=b'G90 G20\nG0X1Y1\nM3\nG1X2 Y1\nM5\nG0X0Y0\nM3\nG91\nG1 Y.5\n'
        result=read(src,'nc')
        self.assertEqual(result['strokes'],[[[25.4,0],[50.8,0]],[[0,25.4],[0,12.7]]])
        for cmd in ('G2 X20 Y0 I10 J0','G3 X20 Y0 R10'):
            result=read(cmd.encode(),'tap')
            self.assertEqual(result['height'],10)
            self.assertEqual(result['width'],20)
        self.assert_points_inside(result)

    def test_dxf_inferred_dimensions_and_leader(self):
        labels=[]
        def render(text,h):
            labels.append((text,round(h,4)))
            return [[[0,0],[1,-h]]]
        style=[0,'DIMSTYLE',2,'Example',40,2,41,1.2,140,1.5,271,1,278,44,78,8]
        shapes=[
            0,'DIMENSION',70,32,3,'Example',1,'L=<>',10,0,20,20,13,0,23,0,14,30.5,24,0,
            0,'DIMENSION',70,33,10,7,20,7,13,0,23,0,14,3,24,4,
            0,'DIMENSION',70,35,10,0,20,0,15,12,25,0,
            0,'DIMENSION',70,36,10,0,20,0,15,0,25,6,
            0,'DIMENSION',70,37,10,3,20,3,13,5,23,0,14,0,24,5,15,0,25,0,
            0,'DIMENSION',70,34,10,0,20,10,13,0,23,0,14,10,24,0,15,0,25,0,16,5,26,5,
            0,'DIMENSION',70,102,10,0,20,0,13,7,23,1,14,9,24,4,
            0,'LEADER',71,1,10,0,20,0,10,7,20,2,10,9,20,2]
        result=read(dxf(shapes,tables=style),'dxf',render_text=render)
        self.assertEqual(labels,[('L=30,5',3.),('5',2.5),('Ø12',2.5),('R6',2.5),
                                 ('90°',2.5),('90°',2.5),('7',2.5)])
        self.assert_points_inside(result)
        self.assertGreater(len(result['strokes']),20)
        rendered=[0,'BLOCK',2,'*D1',0,'LINE',10,0,20,2,11,7,21,2,0,'ENDBLK']
        picture=[0,'DIMENSION',2,'*D1',70,32,13,0,23,0,14,80,24,20]
        self.assertEqual(read(dxf(picture,blocks=rendered),'dxf')['width'],7)

    def test_dxf_mesh_hatch_and_variable_width_arrows(self):
        mesh=[0,'POLYLINE',70,64]
        for x,y in [(0,0),(10,0),(10,10),(0,10)]:
            mesh.extend([0,'VERTEX',70,192,10,x,20,y])
        mesh.extend([0,'VERTEX',70,128,71,1,72,-2,73,3,74,4,0,'SEQEND'])
        result=read(dxf(mesh),'dxf')
        self.assertEqual(len(result['strokes']),3)
        self.assertNotIn([[10,10],[10,0]],result['strokes'])
        grid=[0,'POLYLINE',70,16,71,2,72,2]
        for x,y in [(0,0),(10,0),(0,10),(10,10)]:
            grid.extend([0,'VERTEX',70,64,10,x,20,y])
        self.assertEqual(len(read(dxf(grid+[0,'SEQEND']),'dxf')['strokes']),4)
        boundary=[0,'HATCH',92,2,72,0,73,1,93,3,10,0,20,0,10,1,20,1,10,3,20,0,97,0]
        self.assertEqual(read(dxf(boundary),'dxf')['strokes'],[[[0,1],[1,0],[3,1],[0,1]]])
        wide=[0,'LWPOLYLINE',10,0,20,0,40,4,41,0,10,10,20,0]
        result=read(dxf(wide),'dxf')
        self.assertEqual((result['width'],result['height']),(10,4))
        self.assert_points_inside(result)
        self.assertGreater(len(result['strokes']),4)

    def test_svg_marker_units_orientation_start_end_and_curved_midpoints(self):
        marker='''<defs><marker id="Arrow" viewBox="0 0 5 5" markerWidth="5" markerHeight="5"
           orient="auto-start-reverse" refX="5" refY="2.5" markerUnits="strokeWidth">
           <path d="M0 0L5 2.5L0 5Z" fill="#222"/></marker></defs>'''
        line='<path d="M20 20L80 20" style="stroke:#111;stroke-width:2;marker-start:url(#Arrow);marker-end:url(#Arrow)"/>'
        result=read(svg(marker+line),'svg')
        self.assertEqual(result['strokes'][1],[[30,25],[20,20],[30,15],[30,25]])
        self.assertEqual(result['strokes'][2],[[70,15],[80,20],[70,25],[70,15]])
        shape='<path transform="translate(0 40) scale(1 -1)" d="M10 10Q20 5 30 10L50 10" marker-mid="url(#Arrow)"/>'
        result=read(svg(marker+shape),'svg')
        self.assertEqual(len(result['strokes']),2)
        self.assertEqual(result['strokes'][1][1],[30,30])
        self.assert_points_inside(result)

    def test_real_plot_library_page_and_local_text_fallback(self):
        from matplotlib.figure import Figure
        figure=Figure(figsize=(4,3))
        axes=figure.subplots()
        axes.plot([0,1,2],[1,0,3],'o--')
        axes.annotate('A',(1.5,2),(.5,2.4),arrowprops={'arrowstyle':'->'})
        axes.set_title('График 3')
        for ext in ('svg','pdf'):
            buf=io.BytesIO()
            figure.savefig(buf,format=ext)
            result=read(buf.getvalue(),ext)
            self.assertEqual((result['width'],result['height']),(101.6,76.2))
            self.assertGreater(len(result['strokes']),20)
            self.assert_points_inside(result)
            self.assertFalse(any(min(p[0] for p in line)==0 and max(p[0] for p in line)>101
                                 for line in result['strokes']))
        def missing(ch,h):
            raise ValueError('Missing glyph')
        result=read(svg('<text x="5" y="12" font-size="8">ABC</text>'),'svg',render_text=missing)
        self.assertTrue(result['warnings'])
        self.assertGreater(len(result['strokes']),2)

    def test_short_lifts_omit_travel(self):
        source=b"""; --- Generated by Pero Arctic ---
G21 G90
G1 Z0
G1 X1 Y2
G1 Z4
G1 Z5
G1 X6 Y2 Z4.8
G1 Z3.7
G1 X10 Y2
G1 Z5
G1 X18 Y2
G1 Z0
G1 X0 Y0"""
        self.assertEqual(read(source,'gcode')['strokes'],[[[0,0],[5,0]],[[9,0],[17,0]]])


    def test_arctic_gcode_round_trip_and_orientation(self):
        from gcode_engine import GCodeEngine
        ticks=[[[10,10],[40,20]],[[10,20],[40,30]]]
        code,_=GCodeEngine().generate_gcode(ticks,prepared=True)
        data='\n'.join(code).encode()
        automatic=read(data,'gcode',y_down=None)
        self.assertEqual(automatic['strokes'],[[[0,0],[30,10]],[[0,10],[30,20]]])
        self.assertEqual(read(data,'gcode',y_down=False)['strokes'][0],[[0,20],[30,10]])

    def test_localized_errors_and_layer_controls(self):
        malformed=svg('<path d="M1 1L4 4"/>','width="3zz" height="10mm"')
        with self.assertRaisesRegex(ValueError,'Неизвестная единица'):
            read(malformed,'svg')
        with self.assertRaisesRegex(ValueError,'Unknown SVG unit'):
            read(malformed,'svg',lang='en')
        invalid_types=({'layers':'not a list'},{'layers':[2]},{'page':True},{'page':0})
        for options in invalid_types:
            with self.assertRaises(ValueError):
                read(svg('<path d="M0 0 H10"/>'),'svg',**options)
        result=read(svg('<line x1="0" x2="3" y1="0" y2="2"/>',
                        'style="width: 80mm; height:40mm" viewBox="0 0 8 4"'),'svg')
        self.assertEqual(result['strokes'],[[[0,0],[30,20]]])


    def test_non_executable_input_and_limits(self):
        malicious=svg('<script>window.pwned=1</script><image href="https://invalid.invalid/test"/>'
                      '<use href="file:///not-an-image"/><path d="M1 1H5"/>')
        with patch('socket.socket.connect',side_effect=AssertionError):
            result=read(malicious,'svg')
            self.assertEqual(result['strokes'],[[[1,1],[5,1]]])
            self.assertTrue(result['warnings'])
        bad=[
            (b'', 'svg'), (b'\0' * 8,'dxf'), (b'not a pdf','pdf'),
            (b'<!DOCTYPE svg [<!ENTITY x "x">]><svg>&x;</svg>','svg'),
            (svg('<g id="x"><use href="#x"/></g>'),'svg'),
            (svg('<path d="M1 1 L1e99 1"/>'),'svg'),
            (svg('<path d="M0 0 L10 0" transform="scale(1e500)"/>'),'svg'),
            (dxf([0,'INSERT',2,'B'],blocks=[0,'BLOCK',2,'B',0,'INSERT',2,'B',0,'ENDBLK']),'dxf'),
            (dxf([0,'INSERT',2,'B',70,10000000],blocks=[0,'BLOCK',2,'B',0,'ENDBLK']),'dxf'),
            (b'G0 X100 Y100\nM3\n$H\nM5','gcode'),
            (b'G1 X3 Y3','exe')
        ]
        for data,ext in bad:
            with self.subTest(ext=ext,part=data[:30]),self.assertRaises(ValueError):
                read(data,ext)


if __name__=='__main__':
    unittest.main()

