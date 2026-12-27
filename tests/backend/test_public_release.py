"""Small offline contracts for the published edition."""
import _app_paths  # Make source modules available to standalone runs.
from io import BytesIO
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import warnings
import zipfile

import app


class PublicEdition(unittest.TestCase):
    def test_only_numbered_examples(self):
        names = []
        items = sorted(Path(app.FONTS_DIR).glob('*.json'))
        self.assertEqual(len(items), 10)
        for i, path in enumerate(items, start=1):
            item = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(path.stem, f'font_{i:02d}')
            self.assertEqual(item['id'], path.stem)
            self.assertEqual(item['name'], str(i))
            self.assertTrue(item['glyphs'])
            self.assertNotIn("path", item)
            names.append(item['name'])
        self.assertEqual(len(set(names)), len(names))

    def test_no_default_connection(self):
        self.assertFalse(app.serial_engine.is_connected)
        self.assertFalse(app.serial_engine.is_streaming)

    def test_no_duplicate_word_parts(self):
        data = BytesIO()
        with warnings.catch_warnings(), zipfile.ZipFile(data, 'w') as archive:
            warnings.simplefilter("ignore", UserWarning)
            archive.writestr('word/document.xml', b'<root/>')
            for size in (1, 2):
                archive.writestr('word/media/image.png', b'0' * size)
        with self.assertRaises(ValueError):
            app.extract_docx(data.getvalue())

    def test_extracted_images_have_a_total_budget(self):
        data = BytesIO()
        with zipfile.ZipFile(data, 'w') as archive:
            archive.writestr('word/document.xml', b'<root/>')
            for i in range(2):
                archive.writestr(f'word/media/{i}.jpg', b'0123')
        image = SimpleNamespace(data=b'0123', name="pic.jpg")
        reader = SimpleNamespace(pages=[SimpleNamespace(extract_text=lambda: '', images=[image, image])])
        with patch.object(app, 'MAX_DOCUMENT_IMAGES', 7, create=True):
            with self.assertRaises(ValueError):
                app.extract_docx(data.getvalue())
            with patch.object(app.pypdf, 'PdfReader', return_value=reader):
                with self.assertRaises(ValueError):
                    app.extract_pdf(b'fixture')

    def test_reject_bad_preview_sizes_before_rendering(self):
        for body in ({'page':{'width':float('inf')}}, {'text':{'size':float('nan')}},
                     {'images':[{'width': 1000000}]}, {'images':[{'height':0}]},
                     {'machine':[]}, {'text':{'line_spacing':-10}}):
            with self.subTest(body=body), self.assertRaises(ValueError):
                app._compile_document(body, app.font_engine, None)


if __name__ == '__main__':
    unittest.main()
