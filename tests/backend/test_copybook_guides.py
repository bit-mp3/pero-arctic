"""The extra guides are limited to the background and carry no pen commands."""
import _app_paths  # Make source modules available to standalone runs.
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import math
import unittest

from pypdf import PdfReader, PdfWriter

from paper_profiles import Store, builtin_profiles, validate_paper
from sheet_export import guides, ink_page
from work_templates import validate_format


class CopybookTests(unittest.TestCase):
    def setUp(self):
        self.paper=dict(type='double',first=10,last=35,step=8,gap=3.5,slant=True)
        self.gs=dict(copybook=True,copybookHeight=3.5,copybookSlant=True,writeOnLines=True)
        self.state=dict(gridType='lined',gridSettings=self.gs)

    def test_existing_templates_default_to_plain_ruling(self):
        settings=validate_format(dict(gridType='lined'))['gridSettings']
        self.assertFalse(settings['copybook'])
        self.assertEqual(settings['ruleMm'],8)
        self.assertFalse(settings['copybookSlant'])
        defaults=builtin_profiles()
        self.assertEqual([x['id'] for x in defaults[:3]],
                         ['builtin-grid5','builtin-ruled8','builtin-plain'])
        self.assertTrue(defaults[3]['paper']['gridSettings']['copybook'])

    def test_profile_save_and_validation(self):
        with TemporaryDirectory() as folder:
            path=Path(folder)/'paper.json'
            Store(path).change(dict(action='save',name='Прописи',paper=self.state))
            saved=Store(path).list()[-1]['paper']['gridSettings']
            for key,expected in self.gs.items():
                self.assertEqual(saved[key],expected)
        for value in (float('nan'),0,-5,50,True):
            with self.assertRaises(ValueError):
                validate_paper(dict(gridType='lined',gridSettings={'copybookHeight':value}))
        self.assertFalse(validate_paper(dict(gridSettings={'copybook':'true'}))['gridSettings']['copybook'])

    def test_copybook_edges_and_slant(self):
        paths=guides(210,297,self.paper)
        baseline=guides(210,297,dict(self.paper,type='lined'))
        self.assertEqual(paths[:4],baseline)
        self.assertEqual([a[1] for a,b in paths[4:8]],[6.5,14.5,22.5,30.5])
        self.assertGreater(len(paths),8)
        for a,b in paths[8:]:
            self.assertTrue(0<=b[0]<a[0]<=210)
            self.assertTrue(6.5<=a[1]<b[1]<=34.000001)
            self.assertAlmostEqual((a[0]-b[0])/(b[1]-a[1]),math.tan(math.pi/12))
        self.assertEqual(guides(210,297,dict(self.paper,slant=False)),paths[:8])
        for gap in (float("nan"),-1,9):
            with self.assertRaises(ValueError):
                guides(210,297,dict(self.paper,gap=gap))
        # Never extend a line above the page.
        edge=guides(210,297,dict(self.paper,first=2))
        self.assertTrue(all(y>=0 for stroke in edge for x,y in stroke))
        self.assertEqual(guides(210,297,dict(self.paper,first=42)),[])

    def test_pdf_background_and_ink_remain_separate(self):
        def content(background,ink):
            f=BytesIO()
            w=PdfWriter()
            layer={'width':210,'height':297,'strokes':[[[12,4],[20,5]]]}
            ink_page(w,layer,dict(paper=self.paper,background=background,ink=ink))
            w.write(f)
            return PdfReader(f).pages[0].get_contents().get_data()
        proof=content(True,False)
        self.assertIn(b'0.0000 6.5000 m',proof)
        self.assertIn(b'0.0000 10.0000 m',proof)
        self.assertIn(b'15.0000 6.5000 m',proof)
        self.assertNotIn(b'12.0000 4.0000 m',proof)
        ink=content(False,True)
        self.assertIn(b'12.0000 4.0000 m',ink)
        self.assertNotIn(b'0.0000 6.5000 m',ink)
        self.assertNotIn(b'0.0000 10.0000 m',ink)
        self.assertNotIn(b'15.0000 6.5000 m',ink)


if __name__=='__main__':
    unittest.main()
