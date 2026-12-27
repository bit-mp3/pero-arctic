"""Offline checks for rich Markdown in the windowless exporter."""
import _app_paths  # Make source modules available to standalone runs.
import unittest
from pathlib import Path
from pypdf import PdfReader

import studio_cli as cli
import test_studio_cli as fixtures


class MarkdownTests(unittest.TestCase):
    setUp = fixtures.CliTests.setUp
    data = fixtures.CliTests.data
    execute = fixtures.CliTests.execute

    def test_explicit_pages_and_dividers(self):
        for i, marker in enumerate(('===',r'\newpage','===\n\\newpage')):
            file=self.data(f'notes{i}.md', 'A\n'+marker+'\nB')
            item=self.execute(file,'--format','pdf,gcode')['documents'][0]
            self.assertEqual(item['page_count'],2)
            self.assertEqual(len(item['outputs']),3)
            self.assertEqual(len(PdfReader(next(Path(p) for p in item['outputs'] if p.endswith('.pdf'))).pages),2)
        text,style=cli.markdown('----\n====\n===\n\\newpage\nA')
        self.assertEqual(text,'\n\n\nA')
        self.assertTrue(all(s['horizontal_rule'] for s in style[:3]))

    def test_text(self):
        text,style=cli.markdown('# A\n## B\n-> C <-\n-> D ->\n- [x] A\n- [ ] B\n~~~text\n===\n~~~')
        self.assertEqual(text,'A\nB\nC\nD\n☑ A\n☐ B\n===')
        self.assertEqual([s['align'] for s in style[:4]],['center','left','center','right'])
        self.assertTrue(style[1]['inline_runs'][0]['underline'])
        self.execute(self.data('tasks.md','- [x] A\n- [ ] B'),'--format','gcode')

    def test_flow(self):
        raw='A\n~~~qr\nArctic\n~~~\nB\n| A | B |\n|---|---:|\n|1|2|\n~~~graph\ny = sin(x)\nx: -6..6\n~~~\n===\n![Рис. 1](test.png){width=60}\nC'
        picture=self.data('TEST.PNG',fixtures.png())
        source=self.data('notes.md',raw)
        pages=self.execute(source,'--md-asset',picture,'--format','pdf,gcode')['documents'][0]['pages']
        self.assertEqual([[b['kind'] for b in p['blocks']] for p in pages],
                         [['text','qr','text','table','graph'],['image','caption','text']])
        for page in pages:
            last=0
            for b in page['blocks']:
                self.assertGreater(b['strokes'],0)
                self.assertGreaterEqual(b['y_mm'],last)
                last=b['y_mm']+b['height_mm']
        self.assertIn('--md-asset',self.execute(source,'--analyze',code=1)['documents'][0]['error'])

    def test_bad_blocks(self):
        for bad in ['~~~qr\nA','~~~graph\ny = sin(x)\nx: 1..-1\n~~~','~~~graph\ny = work(x)\n~~~',
                    '|A|B|\n|C|','~~~graph\ny = x\nx: 1..2\nx: 3..4\n~~~']:
            self.execute(self.data('bad.md',bad),'--analyze',code=1)


if __name__=='__main__':
    unittest.main()
