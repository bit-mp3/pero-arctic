"""Geometry transfer has no printer API and cannot import a project or run G-code."""
import _app_paths  # Make source modules available to standalone runs.
import json
import io
import stat
import zipfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

import sheet_link
from sheet_link import LinkError, decode, export_page, geometry, install, pack


SVG=b'<svg xmlns="http://www.w3.org/2000/svg" width="70mm" height="40mm" viewBox="0 0 70 40"><metadata>hidden</metadata><path d="M1 1L58 2L58 31L1 1"/></svg>'


def archive(entries):
    buf=io.BytesIO()
    with zipfile.ZipFile(buf,'w',compression=zipfile.ZIP_DEFLATED) as z:
        for name,data in entries:z.writestr(name,data)
    return buf.getvalue()


class Library(unittest.TestCase):
    def test_zip_contains_only_sanitized_lines_and_dimensions(self):
        blob=sheet_link.template_zip([('Треугольник.svg',SVG),('diagram 02.svg',SVG)])
        self.assertNotIn(b'hidden',blob)
        shapes=sheet_link.read_templates(blob)
        self.assertEqual([x['name'] for x in shapes],['Треугольник.svg','diagram 02.svg'])
        self.assertEqual((shapes[0]['width'],shapes[0]['height'],shapes[0]['paths'],shapes[0]['points']),(70,40,1,4))
        self.assertIn('M1,1 58,2 58,31 1,1',shapes[0]['svg'])
        self.assertNotIn('metadata',shapes[0]['svg'])

    def test_no_paths_links_unsafe_names_or_mixed_contents(self):
        symlink=zipfile.ZipInfo('link.svg')
        symlink.create_system=3
        symlink.external_attr=(stat.S_IFLNK|0o777)<<16
        for key in ('../test.svg','folder/a.svg','/root.svg','C:/x.svg','a.svg.exe','aux.svg',
                    '.hidden.svg','zip.zip','x\\y.svg',symlink):
            with self.subTest(key=key):
                with self.assertRaises(LinkError):sheet_link.read_templates(archive([(key,SVG)]))
        for data in (archive([('a.svg',SVG),('A.svg',SVG)]),archive([('big.svg',b'a'*1000000)]),b'G00',b'PK\x03\x04bad'):
            with self.assertRaises(LinkError):sheet_link.read_templates(data)
        with self.assertRaises(LinkError):sheet_link.template_zip([(f'{i}.svg',SVG) for i in range(81)])

    def test_reject_active_content_xml_inclusions_and_text(self):
        adversarial=(b'<script>1</script>',b'<g onclick="run()"/>',b'<image href="https://invalid.example/x"/>',
                     b'<foreignObject/>',b'<style>@import "x";</style>',b'<g style="fill:url(http://local/abc)"/>',
                     b'<use href="file:a.svg"/>',b'<text>not a path</text>',b'<g onload="open()"/>')
        for fragment in adversarial:
            data=SVG.replace(b'<metadata>',fragment+b'<metadata>')
            with self.assertRaises(LinkError):sheet_link.template_zip([('not-safe.svg',data)])
        for header in [b'<!DOCTYPE svg []>',b'<?xml-stylesheet href="remote"?>']:
            with self.assertRaises(LinkError):sheet_link.template_zip([('not-safe.svg',header+SVG)])


class TemplateApi(unittest.IsolatedAsyncioTestCase):
    async def test_templates_api(self):
        from aiohttp import FormData
        app=web.Application()
        backend=service()
        install(app,backend)
        async with TestClient(TestServer(app)) as client:
            form=FormData(quote_fields=False)
            form.add_field('file',SVG,filename='chart.svg',content_type='image/svg+xml')
            res=await client.post('/api/sheet-link/templates/pack',data=form)
            self.assertEqual(res.status,200)
            self.assertEqual(res.content_type,'application/zip')
            data=await res.read()
            opened=await client.post('/api/sheet-link/templates/open',data=data)
            self.assertEqual(opened.status,200)
            items=(await opened.json())['entries']
            self.assertEqual(items[0]['name'],'chart.svg')
            self.assertNotIn('metadata',items[0]['svg'])
            rejected=await client.post('/api/sheet-link/templates/open?lang=en',data=archive([('../test.svg',SVG)]))
            self.assertEqual(rejected.status,400)
            self.assertIn('SVG',(await rejected.json())['error'])
            self.assertFalse(backend.serial_engine.mock_calls)


def example():
    return dict(format='arctic.paths.v1', width_mm=210., height_mm=297.,
                strokes=[[[2.,2.], [8.,5.], [2.,5.]], [[10.,10.], [100.,134.5]]])


def service():
    fake = SimpleNamespace(_layout_worker=None, font_engine=SimpleNamespace(fonts={}), serial_engine=Mock())
    def compile(doc, fonts, skew, layers=False):
        assert doc['view_only'] and layers and skew is None
        return dict(width=210, height=297, active=doc['active_page_idx'], strokes=example()['strokes'],
                    templates=[[[1,1],[2,2]]], extra='private-project', gcode_full='fake-instructions')
    fake._compile_document = compile
    return fake


class Transfer(unittest.TestCase):
    def test_roundtrip_exact_geometry_and_source_order(self):
        data = example()
        self.assertEqual(decode(pack(data)), data)
        self.assertEqual(decode(json.dumps(data, indent=2).encode()), data)
        self.assertEqual(decode(b'\xef\xbb\xbf' + pack(data)), data)

    def test_no_project_metadata_or_templates(self):
        backend = service()
        project = dict(active_page_idx=2, text={'content':'private-project'}, auth='example-secret',
                       machine={'feed_rate':20}, glyphs={'A':{}}, original_base64='example-picture')
        result = export_page(backend, project)
        self.assertEqual(json.loads(result), example())
        for forbidden in ('private-project','feed_rate','example-secret','example-picture','glyphs','fake-instructions'):
            self.assertNotIn(forbidden.encode(), result)
        self.assertFalse(backend.serial_engine.mock_calls)

    def test_unknown_commands_and_duplicate_fields_rejected(self):
        bad = [b'G0 X10 Y10', b'<svg/>', b'{}', pack(dict(example(), command='fake')),
               pack(dict(example(), strokes=[[[0,0],[1,1,1]]])), pack(dict(example(), format='different')),
               pack(example()).replace(b'210.0', b'210,"width_mm":300')]
        for raw in bad:
            with self.subTest(raw=raw[:32]), self.assertRaises(LinkError):
                decode(raw)

    def test_rejects_strings_booleans_nonfinite_and_points_outside(self):
        for value in (b'null', b'false', b'true', b'1e400', b'NaN', b'-Infinity', b'-0.01', b'210.01', b'"4"'):
            with self.subTest(value=value), self.assertRaises(LinkError):
                decode(pack(example()).replace(b'[8.0,', b'[' + value + b','))
        for point in ([], [[[]]], [[[1,2]]], [[[0,0],[1,298]]]):
            with self.assertRaises(LinkError):
                geometry(210, 297, point)

    def test_rejects_excessive_path_length_before_returning_file(self):
        with patch.object(sheet_link, 'LIMIT_TRAVEL_MM', 15), self.assertRaises(LinkError):
            decode(pack(example()))

    def test_limits_on_bytes_counts_and_size(self):
        for key in ('LIMIT_PATHS', 'LIMIT_POINTS', 'LIMIT_BYTES'):
            with patch.object(sheet_link, key, 1), self.assertRaises(LinkError):
                decode(json.dumps(example()).encode())
        for width in (-1, 0, 0.1, 2001):
            with self.assertRaises(LinkError):
                geometry(width, 100, example()['strokes'])


class LocalAPI(unittest.IsolatedAsyncioTestCase):
    async def test_only_local_validation_and_export_endpoints(self):
        backend = service()
        webapp = web.Application()
        install(webapp, backend)
        self.assertEqual({r.resource.canonical for r in webapp.router.routes()},
                         {'/api/sheet-link/export', '/api/sheet-link/validate','/api/sheet-link/templates/{op}'})
        async with TestClient(TestServer(webapp)) as client:
            response = await client.post('/api/sheet-link/export', json={'text':{'content':'private-project'}})
            self.assertEqual(response.status, 200)
            self.assertEqual(response.headers['Cache-Control'],'no-store')
            data = await response.read()
            self.assertEqual(decode(data), example())
            imported = await client.post('/api/sheet-link/validate', data=data)
            self.assertEqual(await imported.read(), data)
            rejected = await client.post('/api/sheet-link/validate?lang=en', data=b'G90')
            self.assertEqual(rejected.status, 400)
            self.assertIn('Arctic', (await rejected.json())['error'])
            self.assertFalse(backend.serial_engine.mock_calls)


if __name__ == '__main__':
    unittest.main()
