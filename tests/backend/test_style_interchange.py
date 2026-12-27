"""Fixtures for authoring presets and safe partial imports."""
import _app_paths  # Make source modules available to standalone runs.
import math
import unittest
from style_interchange import dumps, loads, template, MAX_BYTES


class Style(unittest.TestCase):
    def test_roundtrip(self):
        item=template("Прописи #1 '\" 🖋")
        item['humanize'].update(jitter_y=.25,jitter_rot=-.1)
        item['paper']['gridSettings'].update(copybook=True, lineCount=48, rowStride=2)
        item['realism'].update(line_waviness=1.5,hyphenation=False)
        item['paper'].update(lineSpacing=7.65)
        item['fontSize']=7.2
        encoded=dumps(item)
        self.assertEqual(loads(encoded,'.TOML'),(item,[]))
        self.assertEqual(loads(b'\xef\xbb\xbf'+encoded.replace(b'\n',b'\r\n'),'toml'),(item,[]))

    def test_skip(self):
        item=template()
        item['port']='do-not-export'
        item['paper']['device']='do-not-export'
        archive=dumps(item)
        self.assertNotIn(b'do-not-export',archive)
        other,warnings=loads(archive+b'\n[Device]\nanything=do-not-export','toml')
        self.assertEqual(other,template())
        self.assertTrue(warnings)
        self.assertNotIn('do-not-export',str(warnings))

    def test_ini(self):
        raw=b'''[DrawConfig]
PaperType=StandardPaper
PaperName=A5
PaperOrientation=Horizontal
[WriteConfig]
min_first_line_indent=15
max_first_line_indent=17
first_text_not_align=true
first_text_not_align_range=2
[CharacterDeformation]
EnableCharacterDeformation=true
enable_base_deform=true
min_rotation_angle=-2
max_rotation_angle=2
[Unknown]
ignore=do-not-export'''
        p,w=loads(raw,'.ini','en')
        self.assertEqual(p['paper']['pageWidth'],210.)
        self.assertEqual(p['paper']['pageHeight'],148.)
        self.assertEqual(p['realism']['paragraph_indent'],16)
        self.assertEqual(p['realism']['line_start_drift_mm'],2)
        self.assertAlmostEqual(p['humanize']['jitter_rot'],math.radians(4)/.18)
        self.assertTrue(w)
        self.assertNotIn('do-not-export',str((p,w)))

    def test_pen(self):
        raw=b'''[handwriting]
enabled=true
[handwriting.first_line_indent]
min = 10.1
max = 15.9
[handwriting.line_start_offset]
min = 0.0
max = 1.7
[deformation]
enabled=true
base=true
[deformation.rotation_deg]
min = -3 # degrees
max = 3'''
        p,w=loads(raw,'.toml')
        self.assertEqual(p['realism']['paragraph_indent'],13)
        self.assertEqual(p['realism']['line_start_drift_mm'],1.7)
        self.assertAlmostEqual(p['humanize']['jitter_rot'],math.radians(6)/.18)
        self.assertTrue(w)

    def test_malformed(self):
        for raw in [b'\0',b'\xff',b'no=1',b'anything = "private"',b'first_line_indent.min = 2',
                    b'arctic_style=1\nfontSize=0',b'arctic_style=true\nfontSize=1',
                    b'arctic_style=1\nfontSize=false',b'arctic_style=1\nfontSize=1e400',
                    b'arctic_style=1\nfontSize=1\nfontSize=2',b'arctic_style=1\nname="\\ud800"',
                    b'arctic_style=1\nname="private"junk',b'a'*(MAX_BYTES+1)]:
            with self.assertRaises(ValueError) as err:
                loads(raw,'toml')
            self.assertNotIn('private',str(err.exception))
        with self.assertRaises(ValueError):
            loads(b'[WriteConfig]\nfirst_text_not_align_range=0.7','xml')


if __name__ == '__main__':
    unittest.main()
