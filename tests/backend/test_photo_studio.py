"""Synthetic local fixtures, without a printer, network connection or camera."""
import _app_paths  # Make source modules available to standalone runs.
import base64
import io
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
import cv2
import numpy as np
from PIL import Image, ImageDraw

from image_engine import ImageEngine
from photo_studio import PRESETS, PhotoError, classify, preview, install, caption_height, caption_strokes


def synthetic_photo():
    y, x = np.indices((410, 350), dtype=np.float32)
    tone = np.uint8(np.clip(240 - 170 * x / 350 + 25 * np.sin(y / 16), 0, 255))
    cv2.ellipse(tone, (185, 210), (128, 156), -5, 0, 360, 165, -1)
    cv2.circle(tone, (140, 180), 18, 30, -1)
    cv2.circle(tone, (230, 180), 18, 30, -1)
    cv2.ellipse(tone, (186, 239), (75, 58), 0, 25, 155, 44, 8)
    return tone


def drawing():
    img = np.full((330, 280), 255, np.uint8)
    cv2.rectangle(img, (40, 35), (238, 290), 0, 4)
    cv2.circle(img, (140, 160), 67, 0, 3)
    return img


def raw(gray):
    return cv2.imencode('.png', gray)[1].tobytes()


def model(gray=None, **options):
    source = drawing() if gray is None else gray
    return dict(base64=base64.b64encode(raw(source)).decode('ascii'), width=84., height=100., **options)


def backend():
    glyphs = {'A': {'width': 13, 'strokes': [[[0,0], [6,20], [12,0]]]},
              '?': {'width': 8, 'strokes': [[[0,1], [4,5]]]} }
    return SimpleNamespace(image_engine=ImageEngine(),
                           font_engine=SimpleNamespace(get_font=lambda k:dict(glyphs=glyphs, cap_height=20.)),
                           serial_engine=Mock())


class PhotoTests(unittest.TestCase):
    def test_auto_drawing_dark_drawing_photo(self):
        self.assertEqual(classify(drawing())['kind'], 'drawing')
        self.assertTrue(classify(255 - drawing())['invert'])
        self.assertEqual(classify(synthetic_photo())['kind'], 'photo')
        self.assertEqual(preview(model(), backend())['settings']['mode'], 'line_art')
        self.assertEqual(preview(model(synthetic_photo()), backend())['settings']['mode'], 'photo_portrait')

    def test_existing_controls_generate_same_count_as_preview(self):
        engine = backend()
        for name in PRESETS:
            with self.subTest(preset=name):
                gray = drawing() if name == 'drawing' else synthetic_photo()
                data = preview(model(gray, preset=name), engine)
                settings = data['settings']
                tracks = engine.image_engine.process_image(
                    raw(gray), 4, 9, 84, 100, mode=settings['mode'],
                    hatch_angle_deg=settings['hatch_angle'], hatch_spacing_mm=settings['hatch_spacing'],
                    brightness=settings['brightness'], contrast=settings['contrast'], invert=settings['invert'],
                    threshold=settings['threshold'], min_detail_mm=settings['min_detail'], smoothing=settings['smoothing'])
                self.assertEqual(data['stats']['strokes'], len(tracks))
                self.assertEqual(data['stats']['points'], sum(map(len, tracks)))
                self.assertTrue(len(tracks))
                self.assertTrue(data['preview'].startswith('data:image/png;base64,'))
                self.assertGreater(data['stats']['ink_mm'], 0)
                for stroke in tracks:
                    self.assertTrue(all(4 <= x <= 88 and 9 <= y <= 109 for x, y in stroke))
        self.assertFalse(engine.serial_engine.mock_calls)

    def test_more_ink_in_dark_areas(self):
        img = np.full((120, 120), 255, np.uint8)
        img[:, :40] = 15
        img[:, 40:80] = 155
        paths = ImageEngine().process_image(raw(img), 0, 0, 90, 90, mode='photo_lines',
                                          hatch_spacing_mm=.6, contrast=1., hatch_angle_deg=0)
        counts = [sum(min(s[0][0], s[-1][0]) <= q <= max(s[0][0], s[-1][0]) for s in paths) for q in (10,45,75)]
        self.assertGreater(counts[0], counts[1])
        self.assertGreater(counts[1], counts[2])
        self.assertEqual(counts[2], 0)

    def test_caption_only_preserves_manual_settings_and_drops_other_fields(self):
        manual = dict(mode='photo_lines', contrast=1.35, brightness=.9, threshold=126, hatch_angle=18.,
                      hatch_spacing=.9, min_detail=.65, smoothing=.1, invert=True)
        settings = dict(manual, x=67, path='unused', id='ignore')
        data = preview(model(preset='current', current_settings=settings,
                             photo_caption=dict(text='AA',height_mm=8)), backend())
        self.assertEqual(data['settings'], manual)
        self.assertGreater(data['image_strokes'], 0)
        for bad in (dict(mode='other'), dict(mode='spiral',hatch_spacing=0), dict(threshold=457)):
            with self.assertRaises(PhotoError):
                preview(model(preset='current', current_settings=bad),backend())

    def test_caption_under_image_and_does_not_replace_ocr(self):
        engine = backend()
        img = model(preset='lines', photo_caption=dict(height_mm=10., size_mm=4., text='AA'),
                    label_strokes=[[[.2, .4], [.3, .7]]], x=7., y=4.)
        without = preview(model(preset='lines'), engine)
        result = preview(img, engine)
        self.assertEqual(result['stats']['strokes'] - without['stats']['strokes'], 3)
        self.assertEqual(caption_height(img), 10.)
        glyphs = engine.font_engine.get_font('')['glyphs']
        paths = caption_strokes(img, glyphs, 20)
        self.assertTrue(all(7 < x < 91 and 104 < y < 114 for s in paths for x, y in s))
        self.assertEqual(caption_strokes(dict(img, cutout=True), glyphs, 20), [])
        self.assertEqual(caption_height(dict(img, photo_caption=None)), 0.)

    def test_transparency_is_paper_and_blank_images_are_empty(self):
        alpha = Image.new('RGBA', (120, 80), (0,0,0,0))
        data = io.BytesIO()
        alpha.save(data, 'PNG')
        self.assertEqual(ImageEngine().process_image(data.getvalue(), 0, 0, 70, 40, mode='photo_lines'), [])
        empty = preview(model(np.full((150, 150), 255, np.uint8), preset='portrait'), backend())
        self.assertEqual(empty['image_strokes'], 0)

    def test_invalid_inputs(self):
        for bad in (dict(width=-1), dict(height=float('nan')), dict(preset='unknown'), dict(label_strokes=[[[0,0],[1,1.1]]]),
                    dict(photo_caption=dict(height_mm=8, size_mm=2, text='a'*401))):
            with self.assertRaises(PhotoError):
                preview(dict(model(), **bad), backend())

    def test_automatic_reduction_warns_on_dense_paths(self):
        report = preview(model(synthetic_photo(), preset='wave', quality='fine'), backend())
        self.assertGreater(report['stats']['points'], 90000)
        self.assertTrue(report['stats']['heavy'])


class PhotoAPI(unittest.IsolatedAsyncioTestCase):
    async def test_preview_handler_never_calls_a_machine(self):
        webapp = web.Application(client_max_size=16*1024*1024)
        service = backend()
        install(webapp, service)
        async with TestClient(TestServer(webapp)) as client:
            response = await client.post('/api/photo-studio/preview?lang=en', json=model())
            self.assertEqual(response.status, 200)
            result = await response.json()
            self.assertEqual(result['preset'], 'drawing')
            self.assertFalse(service.serial_engine.mock_calls)
            response = await client.post('/api/photo-studio/preview?lang=en', json=dict(width=12))
            self.assertEqual(response.status, 400)
            self.assertIn('photo', (await response.json())['error'])


if __name__ == '__main__':
    unittest.main()
