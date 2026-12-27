import _app_paths  # Make source modules available to standalone runs.
import base64
import io
import unittest

import numpy as np
from PIL import Image, ImageDraw

from image_labels import clean_labels, diagram_ocr_image


def image_data(image):
    buffer = io.BytesIO()
    image.save(buffer, 'PNG')
    return base64.b64encode(buffer.getvalue()).decode('ascii')


class DiagramLabelTests(unittest.TestCase):
    def setUp(self):
        self.shape = Image.new('RGB', (480, 360), 'white')
        draw = ImageDraw.Draw(self.shape)
        draw.rectangle((30, 30, 450, 160), outline='black', width=3)
        draw.line(((240, 160), (240, 240)), fill='black', width=3)
        draw.polygon(((234, 232), (246, 232), (240, 240)), fill='black')
        self.image = self.shape.copy()
        draw = ImageDraw.Draw(self.image)
        for x in range(182, 288, 18):
            draw.rectangle((x, 84, x + 7, 103), fill='black')
        draw.rectangle((390, 85, 397, 105), fill='black')

    def test_recognition_ignores_frame_and_arrow(self):
        prepared = np.asarray(diagram_ocr_image(self.image))
        structure = np.asarray(self.shape.convert('L')) < 128
        self.assertTrue(np.all(prepared[structure] == 255))
        self.assertTrue(np.all(prepared[84:104, 182:190] == 0))

    def test_cleanup_removes_selected_label_without_changing_frame_or_arrow(self):
        result = clean_labels(image_data(self.image),
                              [{'x': 25, 'y': 80, 'width': 330, 'height': 162}])
        output = Image.open(io.BytesIO(base64.b64decode(result.split(',')[1]))).convert('RGB')
        expected = self.shape.copy()
        ImageDraw.Draw(expected).rectangle((390, 85, 397, 105), fill='black')
        self.assertEqual(expected.tobytes(), output.tobytes())

    def test_cleanup_rejects_nonfinite_or_out_of_bounds_boxes(self):
        original = image_data(self.image)
        with self.assertRaises(ValueError):
            clean_labels(original, [{'x': -100, 'y': 80, 'width': 130, 'height': 30}])
        with self.assertRaises(ValueError):
            clean_labels(original, [{'x': 100, 'y': 80, 'width': float('nan'), 'height': 30}])


if __name__ == '__main__':
    unittest.main()
