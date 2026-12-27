"""Document round trips using generated fixtures and a stubbed model. Never accesses a printer."""
import _app_paths  # Make source modules available to standalone runs.
import base64
from io import BytesIO
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from aiohttp import FormData
from aiohttp.test_utils import TestClient, TestServer
from PIL import Image, ImageDraw

import ai_assistant
import app
from desktop_launcher import configure_backend
from word_math import W, M


class Documents(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        data = tempfile.TemporaryDirectory()
        self.addCleanup(data.cleanup)
        configure_backend(app, Path(data.name), Path(app.BASE_DIR), self_test=True)
        self.client = TestClient(TestServer(app.make_app()))
        await self.client.start_server()
        self.addAsyncCleanup(self.client.close)

    async def upload(self, name, data):
        form = FormData()
        form.add_field("file", data, filename=name, content_type='application/octet-stream')
        response = await self.client.post('/api/upload-document', data=form)
        self.assertEqual(response.status, 200, (await response.text())[:120])
        return await response.json()

    @staticmethod
    def drawing(fmt):
        output = BytesIO()
        image = Image.new("RGB", (72, 60), "white")
        ImageDraw.Draw(image).line([(2, 55), (36, 4), (70, 55)], width=3, fill="black")
        image.save(output, format=fmt)
        return output.getvalue()

    async def test_docx_formula_and_image_in_the_same_document(self):
        document = f'''<w:document xmlns:w="{W}" xmlns:m="{M}"><w:body>
          <w:p><w:r><w:t>Пример</w:t></w:r>
          <m:oMath><m:f>
          <m:num><m:r><m:t>a</m:t></m:r></m:num>
          <m:den><m:r><m:t>b</m:t></m:r></m:den>
          </m:f></m:oMath></w:p></w:body></w:document>'''
        data = BytesIO()
        img = self.drawing("JPEG")
        with zipfile.ZipFile(data, 'w') as archive:
            archive.writestr('word/document.xml', document)
            archive.writestr('word/media/example.jpg', img)
        result = await self.upload('test.docx', data.getvalue())
        self.assertEqual(result['formula_count'], 1)
        self.assertIn('Пример', result['text'])
        self.assertIn(r'\frac{a}{b}', result['text'])
        images = result['images']
        self.assertEqual(len(images), 1)
        self.assertTrue(images[0]['base64'].startswith('data:image/jpeg;base64,'))
        self.assertEqual(base64.b64decode(images[0]['base64'].split(',')[1]), img)
        images[0].update(page=1, mode='contour')
        payload = {'images':images, 'text':{'font_id':'font_01', 'content':'A'}}
        for page in [0, 1, 0]:
            response = await self.client.post('/api/compile-document', json={**payload, 'active_page_idx':page})
            compiled = await response.json()
            self.assertTrue(compiled['success'])
            begin, end = compiled['image_stroke_range']
            self.assertEqual(end > begin, page == 1)

    async def test_pdf_image_and_text_encodings(self):
        result = await self.upload('test.pdf', self.drawing("PDF"))
        self.assertEqual(len(result["images"]), 1)
        for encoding in ['utf-8-sig', 'cp1251']:
            text = 'Перо и бумага'
            doc = await self.upload('test.txt', text.encode(encoding))
            self.assertEqual(doc['text'], text)

    async def test_assistant_mock_preview_and_rejection(self):
        answer = {'text':'Два\nслова 12', 'format':{k:8 for k in ai_assistant.FORMAT}, 'notes':[]}
        request = {'text':'Два слова 12', 'payload':{'text':{'font_id':'font_01'}}}
        with patch.object(app.ai_settings, 'key', return_value='fixture'), \
                patch.object(ai_assistant, 'generate', return_value=answer) as model:
            response = await self.client.post('/api/ai/prepare', json=request)
            self.assertEqual(response.status, 200, (await response.text())[:160])
            self.assertTrue((await response.json())['preview']['strokes'])
            model.return_value = {**answer, 'text':'Два слова 42'}
            for mode in ('preserve', 'summarize'):
                failed = await self.client.post('/api/ai/prepare', json={**request, 'mode':mode})
                self.assertEqual(failed.status, 400)
                self.assertFalse((await failed.json())['success'])
        self.assertFalse(Path(app.AUTOSAVE_FILE).exists())
        self.assertFalse(app.serial_engine.is_connected)


if __name__ == '__main__':
    unittest.main()
