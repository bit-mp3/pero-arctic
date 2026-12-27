"""Round-trip labels and arrows where drawing editors split the text or hide the axis."""
import _app_paths  # Make source modules available to standalone runs.
import unittest
from test_drawing_reader import dxf,svg
from drawing_reader import read


class LabelImport(unittest.TestCase):
    def setUp(self):
        self.seen=[]

    def render(self,text,height):
        self.seen.append((text,round(height,5)))
        return [[[0,0],[4,-height]]]

    def test_svg_dimension_anchor_index_tail_and_nested_spans(self):
        data=svg('''<style>.sm {font-size:70%;baseline-shift:sub}</style>
          <text x="50" y="12" font-size="5" text-anchor="middle">D<tspan class="sm">1</tspan>=<tspan>25<tspan>m</tspan></tspan>m</text>''')
        page=read(data,'svg',render_text=self.render)
        self.assertEqual(self.seen,[('D',3.65),('1',2.555),('=',3.65),('25',3.65),('m',3.65),('m',3.65)])
        lines=page['strokes']
        self.assertEqual(lines[0][0],[38,12])
        self.assertEqual(lines[1][0],[42,12.875])
        self.assertEqual(lines[2][0],[46,12])
        self.assertEqual(lines[-1][-1],[62,8.35])
        with self.assertRaises(ValueError):
            read(data,'svg',render_text=self.render,labels=False)

    def test_svg_relative_offsets_and_hidden_tspan(self):
        data=svg('''<g font-size="10"><text x="40" y="20" text-anchor="end">
            <tspan style="font-size:.5em" x="30" dy="1.25em">A</tspan>
            <tspan x="30" dy="1em" style="font-size:50%">B</tspan>
            <tspan display="none">SKIP</tspan>
            </text></g>''')
        page=read(data,'svg',render_text=self.render)
        self.assertEqual(self.seen,[('A',3.65),('B',3.65)])
        self.assertEqual(page['strokes'],[[[26,26.25],[30,22.6]],[[26,31.25],[30,27.6]]])

    def test_svg_arrows_visible_on_an_invisible_axis(self):
        data=svg('''<defs><marker id="A" viewBox="0 0 4 2" refX="right" refY="center"
                      markerWidth="4" markerHeight="2" orient="auto-start-reverse">
                    <path d="M0 0L4 1L0 2Z" fill="context-stroke"/></marker></defs>
                 <path d="M10 10L50 10" fill="none" stroke="none"
                   marker-start="url(#A)" marker-end="url(#A)"/>''')
        page=read(data,'svg')
        self.assertEqual(page['strokes'],[[[14,11],[10,10],[14,9],[14,11]],
                                          [[46,9],[50,10],[46,11],[46,9]]])

    def test_dxf_fit_aligned_and_vertical(self):
        for align,span in ((5,2.),(3,10.)):
            raw=dxf([0,'TEXT',1,'22',10,1,20,1,11,21,21,1,72,align,40,2])
            page=read(raw,'dxf',render_text=self.render)
            self.assertEqual(page['strokes'],[[[0,span],[20,0]]])
        raw=dxf([0,'TEXT',1,'2',10,1,20,1,11,1,21,21,72,5,40,2])
        self.assertEqual(read(raw,'dxf',render_text=self.render)['strokes'],[[[2,20],[0,0]]])

    def test_dxf_attribute_prompt_dimensions_stacked_tolerances(self):
        style=[0,'DIMSTYLE',2,'Style',3,'',140,2]
        raw=dxf([0,'ATTDEF',1,'3.2',3,'Enter mass',10,1,20,1,70,2,40,3,
                 0,'DIMENSION',70,32,3,'Style',1,r'{\H1.5x;<>}\X\S+0.1^-0.2;',10,0,20,20,13,0,23,0,14,30,24,0],
                 tables=style)
        page=read(raw,'dxf',render_text=self.render)
        self.assertEqual(self.seen,[('3.2',3.),('30',2.),('+0.1/-0.2',2.)])
        self.assertGreater(len(page['strokes']),6)

    def test_dxf_mtext_center_and_bottom_attachments(self):
        for anchor,expected in ((5,19.65),(8,17.3)):
            data=dxf([0,'LINE',10,0,20,0,11,100,21,40,
                      0,'MTEXT',1,r'12\P34',71,anchor,10,50,20,20,40,2,44,1])
            page=read(data,'dxf',render_text=self.render)
            lines=page['strokes']
            self.assertEqual(lines[1][0],[48,expected])
            self.assertAlmostEqual(lines[2][0][1]-lines[1][0][1],2.7)


if __name__=='__main__':
    unittest.main()
