import _app_paths  # Make source modules available to standalone runs.
import io
import math
import unittest

from PIL import Image, ImageDraw

from image_engine import ImageEngine


def png(image):
    data = io.BytesIO()
    image.save(data, format='PNG')
    return data.getvalue()


class LineArtTests(unittest.TestCase):
    def setUp(self):
        self.engine = ImageEngine()

    def test_thick_line_is_traced_once_with_joined_branch_and_faint_marks(self):
        image = Image.new('RGBA', (30, 30))
        draw = ImageDraw.Draw(image)
        draw.line((3, 9, 24, 9), fill='black', width=3)
        draw.line((13, 9, 13, 19), fill='black')
        draw.rectangle((3, 23, 4, 24), fill='#d2d2d2')
        draw.point((25, 23), fill='black')
        source = png(image)
        strokes = self.engine.process_image(source, 0, 0, 30, 0, 'line_art')
        self.assertEqual(len(strokes), 4)
        main, branch = sorted(strokes, key=lambda stroke: -math.dist(stroke[0], stroke[-1]))[:2]
        self.assertTrue(all(y == 9.5 for _, y in main))
        self.assertTrue(all(x == 13.5 for x, _ in branch))
        self.assertIn([13.5, 9.5], main)
        self.assertIn([13.5, 9.5], branch)
        dots = sorted(strokes, key=lambda stroke: math.dist(stroke[0], stroke[-1]))[:2]
        self.assertTrue(all(0 < math.dist(*dot) < .2 for dot in dots))
        self.assertTrue(all(23 <= y <= 25 for dot in dots for _, y in dot))
        self.assertEqual(
            strokes, self.engine.process_image(
                source, 0, 0, 30, 0, 'line_art',
                contrast=.1, brightness=.1, threshold=255, min_detail_mm=100, smoothing=1,
            ),
        )

    def test_closed_outline_keeps_shape_within_placement(self):
        image = Image.new('L', (60, 30), 255)
        ImageDraw.Draw(image).rectangle((3, 3, 56, 26), outline=0, width=2)
        strokes = self.engine.process_image(png(image), 2, 5, 206, 0, 'line_art')
        self.assertEqual(len(strokes), 1)
        self.assertEqual(strokes[0][0], strokes[0][-1])
        self.assertTrue(all(2 <= x <= 208 and 5 <= y <= 108 for x, y in strokes[0]))

    def test_inversion_preserves_transparent_background(self):
        image = Image.new('RGBA', (30, 30))
        ImageDraw.Draw(image).line((3, 9, 24, 9), fill='white')
        source = png(image)
        self.assertEqual(self.engine.process_image(source, 0, 0, 30, 30, 'line_art'), [])
        strokes = self.engine.process_image(source, 0, 0, 30, 30, 'line_art', invert=True)
        self.assertEqual(strokes, [[[3.5, 9.5], [24.5, 9.5]]])

    def test_bold_dark_accent_gets_extra_ink(self):
        image = Image.new('L', (30, 30), 255)
        ImageDraw.Draw(image).ellipse((6, 6, 23, 23), fill=0)
        strokes = self.engine.process_image(png(image), 0, 0, 30, 30, 'line_art')
        self.assertGreater(len(strokes), 10)
        self.assertTrue(all(6 < x < 24 and 6 < y < 24 for stroke in strokes for x, y in stroke))


if __name__ == '__main__':
    unittest.main()
