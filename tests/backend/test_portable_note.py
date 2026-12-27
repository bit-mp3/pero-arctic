"""Transfer between synthetic profiles, using real local layout. No physical device."""
from _app_paths import SOURCE
import asyncio
import base64
import copy
import io
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from PIL import Image, PngImagePlugin

import app
from font_catalog import Catalog
from font_engine import FontEngine
from font_interchange import encode_json
import portable_note as note


ROOT = SOURCE
HIDDEN = 'private-never-export'


def profile(root):
    root.mkdir(exist_ok=True)
    user = str(root / 'user_fonts')
    return SimpleNamespace(
        USER_FONTS_DIR=user, font_engine=FontEngine(str(ROOT / 'fonts'), user),
        _compile_document=app._compile_document, _layout_worker=app._layout_worker,
        serial_engine=SimpleNamespace(is_streaming=False, releasing=False), job_session=None)


def row(i):
    return {'width': 14, 'strokes': [[[0, 0], [6 + i/1000, 18], [14, 0]], [[2, 6], [12, 6]]],
            'connections_enabled': True, 'in_point': [0, 0],
            'join_in': {'point': [0, 0], 'handle': [1, 2]},
            'context': {'before': 'а', 'after': 'и'}, 'position': 'medial'}


def personal(fid, name, full=False):
    glyph = row(1)
    if full:
        glyph.update(variants=[row(i) for i in range(4, 513)],
                     word_positions={'single': 512, 'start': 4, 'middle': 81, 'end': 3})
    return dict(id=fid, name=name, author='Author', cap_height=20, default_width=12,
                descender=-10, cursive_enabled=True, license='Test only', license_text='A test license',
                source={'name': 'My own font', 'sha256': 'a'*64, 'secret': HIDDEN},
                additional_licenses=[{'copyright': 'Other author', 'license': 'CC0-1.0',
                                      'license_text': 'Additional notice'}],
                glyphs={'А': glyph, 'А_v2': row(2), 'А_v3': row(3), 'b': row(7)},
                custom_symbols=['Ж', 'А'], custom_symbol_groups=[{'name': 'Symbols', 'symbols': ['Ж', 'А']}],
                token=HIDDEN, controls={'port': HIDDEN})


def bitmap():
    buf = io.BytesIO()
    metadata = PngImagePlugin.PngInfo()
    metadata.add_text('Remote', HIDDEN)
    image = Image.new('RGBA', (40, 40), 'white')
    image.paste('blue', (4, 8, 24, 21))
    image.save(buf, format='PNG', pnginfo=metadata)
    return 'data:image/png;base64,' + base64.b64encode(buf.getvalue()).decode('ascii')


def project():
    return dict(
        documentId=HIDDEN, fontId='personal_primary', text='А А bb А\nА А А\n', pageWidth=148,
        pageHeight=210, fontSize=4.5, lineSpacing=6, marginLeft=4, marginTop=4,
        width=HIDDEN, machine={'port': HIDDEN}, command=HIDDEN, api_key=HIDDEN, uiSettings={'pens': HIDDEN},
        history=[HIDDEN], drafts=[dict(text=HIDDEN)], gridType='squared',
        gridSettings=dict(cellMm=5, rowStride=1, writeOnLines=True, firstRule=1,
                          keepPageOrigin=True, zeroOnBaseline=True, gridOrigin=dict(password=HIDDEN)),
        humanize=dict(jitter_rot=.15, secret=HIDDEN),
        realism=dict(layout_seed=123, variant_cycle=2, compact_formula_spacing=6.5,
                     ink_studio=dict(loops=5, flow=10, password=HIDDEN,
                                     tail_chance=38, tail_limit_mm=1.2, stroke_gap_mm=.2,
                                     sizes={'latin': 125}, mix=[
                                         dict(font_id='personal_second', percent=35),
                                         dict(font_id='font_02', percent=15),
                                         dict(font_id='unused', percent=0),
                                         dict(font_id='personal_second', percent=20)]),
                     paragraph_styles=[dict(quote=True, quote_line=True, align='center',
                                            formula_sizes={HIDDEN+'\u241f1': 9}, draft=HIDDEN,
                                            inline_runs=[dict(start=0, end=3, wavy=True, bold=True, file=HIDDEN)])]),
        sketches=[dict(vector={'type': 'cell-letters', 'settings': {
            'text': 'А', 'kind': 'hand', 'font_id': 'personal_cells', 'step': 5,
            'columns': 6, 'density': 1, 'stride': 1, 'fill': 65, 'grid': True, 'seed': 2**31}},
            strokes=[[[0, 0], [10, 10]]], orig_width=15, orig_height=15,
            id=HIDDEN, x=20, y=55, width=15, height=15)])


class PortableChecks(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.a = profile(self.root/'a')
        self.b = profile(self.root/'b')
        for key in ('personal_primary', 'personal_second', 'personal_cells', 'unused'):
            self.a.font_engine.save_user_font(personal(key, key.replace('_', ' '), key == 'personal_primary'))
        self.t = note.Transfer(self.a)
        self.u = note.Transfer(self.b)

    def transfer(self, src=None):
        data = dict(title='Lesson', project=src if src is not None else project())
        self.t.begin(data, False)
        first = self.t.preview(0)
        raw = self.t.download()
        self.assertNotIn(HIDDEN, raw.decode())
        package = json.loads(raw)
        self.u.begin(package, True)
        self.assertEqual(self.u.preview(0), first)
        return package

    def load(self, result):
        return self.u.notes.run(dict(action='load', **result['note']))['project']

    def test_exact_paper_mix_512_overrides_licenses_and_cell_font_without_overwriting(self):
        folder = Path(self.b.USER_FONTS_DIR)
        self.b.font_engine.save_user_font(personal('personal_primary', 'PERSONAL PRIMARY'))
        old = (folder/'personal_primary.json').read_bytes()
        src = project()
        untouched = copy.deepcopy(src)
        package = self.transfer(src)
        self.assertEqual(src, untouched)
        self.assertEqual(list(package['builtins']), ['font_02'])
        self.assertEqual(len(package['fonts']), 3)
        self.assertNotIn('personal_primary', str(package))
        self.assertFalse(self.u.notes.root.exists())
        self.assertEqual(list(folder.glob('*.json')), [folder/'personal_primary.json'])
        self.assertNotIn('zeroOnBaseline', package['project']['gridSettings'])
        self.assertNotIn('gridOrigin', package['project']['gridSettings'])
        result = self.u.commit()
        self.assertEqual(result['added'], 3)
        doc = self.load(result)
        self.assertNotEqual(doc['documentId'], src['documentId'])
        self.assertNotEqual(doc['fontId'], src['fontId'])
        self.assertEqual((folder/'personal_primary.json').read_bytes(), old)
        primary = self.b.font_engine.fonts[doc['fontId']]
        original = self.a.font_engine.fonts[src['fontId']]
        self.assertEqual(primary['name'], 'personal primary (2)')
        self.assertEqual(primary['glyphs'], original['glyphs'])
        self.assertEqual(primary['custom_symbol_groups'], original['custom_symbol_groups'])
        self.assertEqual(primary['additional_licenses'], original['additional_licenses'])
        self.assertEqual(primary['license_text'], original['license_text'])
        self.assertEqual(primary['glyphs']['А']['word_positions']['single'], 512)
        self.assertEqual(len(primary['glyphs']['А']['variants']), 509)
        ink = doc['realism']['ink_studio']
        for field in ('tail_chance', 'tail_limit_mm', 'stroke_gap_mm', 'sizes'):
            self.assertEqual(ink[field], src['realism']['ink_studio'][field])
        self.assertEqual([row['percent'] for row in ink['mix']], [35, 15])
        self.assertEqual(ink['mix'][1]['font_id'], 'font_02')
        self.assertEqual(self.b.font_engine.fonts[ink['mix'][0]['font_id']]['name'], 'personal second')
        cell = doc['sketches'][0]['vector']['settings']
        self.assertEqual(self.b.font_engine.fonts[cell['font_id']]['name'], 'personal cells')
        self.assertEqual(cell['fill'], 65)
        row = doc['realism']['paragraph_styles'][0]
        self.assertTrue(row['quote_line'])
        self.assertTrue(row['inline_runs'][0]['wavy'])
        self.u.begin(package, True)
        self.u.preview(0)
        duplicate = self.u.commit()
        self.assertEqual(duplicate['note']['title'], 'Lesson (2)')
        self.assertNotEqual(duplicate['note']['id'], result['note']['id'])
        self.assertEqual(self.load(result), doc)
        self.assertEqual(len(list(folder.glob('*.json'))), 7)

    def test_bundled_only_no_user_files_and_long_license(self):
        data = self.transfer(dict(text='ABC', fontId='default'))
        self.assertEqual(data['project']['fontId'], 'font_01')
        self.assertEqual(data['fonts'], {})
        self.assertEqual(self.u.commit()['added'], 0)
        self.assertFalse(Path(self.b.USER_FONTS_DIR).exists())
        custom = personal('test', 'License')
        custom['license_text'] = 'L' * 78000
        custom['source']['revision'] = 'x' * 455
        clean = note.clean_font(custom, 'embedded_1')
        self.assertEqual(clean['license_text'], custom['license_text'])
        self.assertEqual(clean['source']['revision'], custom['source']['revision'])

    def test_all_ten_catalog_notices_match_the_shipped_files(self):
        static = ROOT/'static'
        catalog = Catalog(static)
        for meta in catalog.samples('АA')['fonts']:
            with self.subTest(id=meta['id']):
                original, _ = catalog.prepare(meta['id'], 'АA')
                clean = note.clean_font(original, 'embedded_1')
                checked = note.settings_transfer.clean_font(clean)
                license_text = (static/'ofl'/(meta['id']+'.txt')).read_bytes().decode('utf-8-sig')
                for k in ('license', 'license_text', 'source', 'author', 'copyright'):
                    self.assertEqual(clean.get(k), original.get(k))
                    self.assertEqual(checked.get(k), original.get(k))
                self.assertEqual(checked['license_text'], license_text)

    def test_boxed_overline_tables_code_crop_and_ocr_without_exif_or_original(self):
        expr = r'\boxed{\overline{AB}}'
        src = dict(text='$'+expr+'$\n'+r'$\overline{I}$', fontId='font_01',
                   realism={'paragraph_styles': [dict(formula_sizes={expr+'\u241f0': 7})]},
                   problemLayout={'enabled': True, 'intro': 'Study', 'given': 'a=4', 'find': 'A',
                                  'diagram_height': 22, 'diagram_image_id': 'source_crop_id', 'draft': HIDDEN},
                   formulas=[dict(latex=expr, x=50, y=58, height=9)],
                   tables=[dict(rows=2, cols=2, cells_data=[['A','B'], ['1','2']], x=18, y=105, url=HIDDEN)],
                   graphs=[dict(expr='sin(x)', x=90, y=119, width=40, height=26)],
                   code_blocks=[dict(code_text='print(1)', x=30, y=170)],
                   images=[dict(id='source_crop_id', x=40, y=9, width=20, height=20, base64=HIDDEN,
                                ocrLayer={'base64': bitmap(), 'strokes': [[[0,0],[.5,.4]]], 'draft': HIDDEN},
                                original_base64=HIDDEN, original_ocr_layer={'base64': HIDDEN})])
        self.transfer(src)
        doc = self.load(self.u.commit())
        self.assertEqual(doc['text'], src['text'])
        self.assertEqual(doc['realism'], src['realism'])
        self.assertEqual(doc['formulas'][0]['latex'], expr)
        self.assertEqual(doc['tables'][0]['cells_data'], src['tables'][0]['cells_data'])
        self.assertEqual(doc['code_blocks'][0]['code_text'], 'print(1)')
        self.assertEqual(doc['graphs'][0]['expr'], 'sin(x)')
        image = doc['images'][0]
        self.assertEqual(doc['problemLayout']['diagram_image_id'], image['id'])
        self.assertNotIn('original_base64', image)
        self.assertEqual(image['ocrLayer']['strokes'], src['images'][0]['ocrLayer']['strokes'])
        with Image.open(io.BytesIO(base64.b64decode(image['base64'].split(',')[1]))) as pic:
            self.assertFalse(pic.info)
            self.assertEqual(pic.convert('RGB').getpixel((6, 10)), (0, 0, 255))


    def test_inactive_forms_and_sketch_without_handwriting_are_not_references(self):
        src = project()
        src['sketches'][0]['vector']['settings']['kind'] = 'draft'
        src['realism']['ink_studio']['mix'] = [
            {'font_id': 'font_02', 'percent': 100},
            {'font_id': 'unused', 'percent': 30},
        ]
        package = self.transfer(src)
        self.assertEqual(len(package['fonts']), 1)
        self.assertNotIn('font_id', package['project']['sketches'][0]['vector']['settings'])
        self.assertIn('font_02', package['builtins'])
        self.assertNotIn('unused', str(package))
        self.assertEqual(self.u.commit()['added'], 1)
        sparse = personal('sparse', 'Sparse')
        sparse['glyphs']['А_v2'] = {'width': 14, 'strokes': [], '_inheritsFirst': True}
        sparse['glyphs']['А']['variants'] = [{}, row(5)]
        sparse['glyphs']['А']['word_positions'] = {'end': 5}
        clean = note.clean_font(sparse, 'embedded_1')
        self.assertEqual([i for i, g in note.ordered(clean['glyphs'], 'А')], [1, 3, 5])
        self.assertEqual(clean['glyphs']['А']['word_positions'], {'end': 5})
        self.assertTrue(clean['glyphs']['А_v2']['_inheritsFirst'])

    def test_import_never_falls_back_to_unrelated_font_and_rejects_extra_files(self):
        with self.assertRaisesRegex(note.Problem, 'missing'):
            self.t.begin(dict(title='Test', project=dict(text='A', fontId='absent')), False)
        package = self.transfer()
        for change in ('unreferenced', 'absent', 'wrong-builtin', 'wrong-id', 'too-many', 'coordinate', 'url', 'syntax'):
            with self.subTest(change=change):
                data = copy.deepcopy(package)
                if change == 'unreferenced':
                    data['fonts']['embedded_4'] = personal('embedded_4', 'Extra')
                elif change == 'absent':
                    del data['fonts']['embedded_2']
                elif change == 'wrong-builtin':
                    data['builtins']['font_02'] = '0'*64
                elif change == 'wrong-id':
                    data['fonts']['embedded_1']['id'] = '../../unsafe'
                elif change == 'too-many':
                    data['fonts']['embedded_1']['glyphs']['А']['variants'].append(row(513))
                elif change == 'coordinate':
                    data['fonts']['embedded_2']['glyphs']['А']['strokes'] = [[[200000, 10]]]
                elif change == 'url':
                    data['project']['images'] = [dict(width=21,height=40,base64='https://invalid.invalid/picture')]
                else:
                    data['project']['images'] = [dict(width=4,height=4,
                        base64='data:image/svg+xml;base64,'+base64.b64encode(b'<svg></svg>').decode())]
                with self.assertRaises(note.Problem):
                    self.u.begin(data, True)
                self.assertFalse(Path(self.b.USER_FONTS_DIR).exists())
                self.assertFalse(self.u.notes.root.exists())

    def test_malformed_data_never_touches_installed_files(self):
        for bad in (dict(formulas=[dict(x='a', latex='')]),
                    dict(images=[dict(width=0,height=30,base64=bitmap())]),
                    dict(images=[dict(width=300,height=300,base64=bitmap(),mode='wave',hatch_spacing=.000001)]),
                    dict(sketches=[dict(strokes=[[[float('nan'), 0]]])]),
                    dict(realism=dict(ink_studio=dict(stroke_gap_mm=1.1))),
                    dict(gridSettings={'cellMm':'5'}), dict(pageHeight=-1),
                    dict(components=[], sketches=[dict(vector={'settings': {'port':'X'}})])):
            with self.subTest(data=list(bad)), self.assertRaises((note.Problem, ValueError)):
                self.t.begin(dict(title='Test', project=dict(text='ABC', **bad)), False)
        self.assertFalse(self.u.notes.root.exists())
        self.assertFalse(Path(self.b.USER_FONTS_DIR).exists())

    def test_interrupted_publication_keeps_originals_and_does_not_create_broken_note(self):
        self.b.font_engine.save_user_font(personal('existing', 'Old'))
        folder = Path(self.b.USER_FONTS_DIR)
        original = (folder/'existing.json').read_bytes()
        self.transfer()
        with patch.object(self.u.notes, '_publish', side_effect=OSError('simulated disk fault')):
            with self.assertRaises(OSError):
                self.u.commit()
        self.assertEqual((folder/'existing.json').read_bytes(), original)
        self.assertEqual(list(folder.glob('*.json')), [folder/'existing.json'])
        self.assertEqual(self.u.notes.run(dict(action='list'))['count'], 0)
        self.assertEqual({k for k in self.b.font_engine.fonts if not k.startswith('font_')}, {'existing'})

    def test_names_are_checked_again_and_import_is_blocked_while_printing(self):
        self.transfer()
        self.b.serial_engine.is_streaming = True
        with self.assertRaisesRegex(note.Problem, 'printing'):
            self.u.commit()
        self.b.serial_engine.is_streaming = False
        self.b.font_engine.save_user_font(personal('late_entry', 'Personal Primary'))
        with self.assertRaisesRegex(note.Problem, 'changed'):
            self.u.commit()
        self.assertFalse(self.u.notes.root.exists())

    def test_preview_cancel_confirmation_expiry_and_inert_commands_via_local_api(self):
        async def run():
            routes, cleanup = {}, []
            fake = SimpleNamespace(on_cleanup=cleanup, router=SimpleNamespace(
                add_post=lambda path, endpoint: routes.update({path: endpoint})))
            note.install(fake, self.b)
            endpoint = routes['/api/portable-note']
            async def submit(action, payload, status=200):
                raw = payload if isinstance(payload, bytes) else encode_json(payload)
                async def read():
                    return raw
                response = await endpoint(SimpleNamespace(query={'action': action}, headers={},
                    content_type='application/json', content_length=len(raw), read=read))
                self.assertEqual(response.status, status, response.text[:120])
                return json.loads(response.text)
            await submit('inspect', b'{"a":1,"a":2}', 400)
            await submit('inspect', b'{"format":"arcticnote","version":Infinity}', 400)
            export = await submit('export', dict(title='Lesson', project=dict(text='ABC',fontId='font_01')))
            await submit('commit', dict(ticket=export['ticket'],confirm=True), 409)
            payload = await submit('download', dict(ticket=export['ticket'],confirm=True))
            payload.update(action='commit', confirm=True, command='ignore', ports=[HIDDEN], settings={'secret': HIDDEN})
            payload['project'].update(command='ignore', machine={'password': HIDDEN}, uiSettings={'port': HIDDEN},
                                      documentId='external', __proto__={'value': HIDDEN})
            result = await submit('inspect', payload)
            self.assertFalse(self.u.notes.root.exists())
            ticket = result['ticket']
            await submit('commit', dict(ticket=ticket,confirm=1), 400)
            await submit('commit', dict(ticket=ticket,confirm='true'), 400)
            await submit('commit', dict(ticket='wrong',confirm=True), 409)
            await submit('print', dict(ticket=ticket), 400)
            await submit('cancel', dict(ticket=ticket))
            await submit('commit', dict(ticket=ticket,confirm=True), 409)
            self.assertFalse(self.u.notes.root.exists())
            preview = await submit('inspect', payload)
            await submit('page', dict(ticket=preview['ticket'],page=0))
            with patch.object(note.time, 'monotonic', return_value=1e14):
                await submit('commit', dict(ticket=preview['ticket'],confirm=True), 409)
            self.assertFalse(self.u.notes.root.exists())
            preview = await submit('inspect', payload)
            commit = dict(ticket=preview['ticket'],confirm=True, action='print',
                          project=dict(text='different text',command='anything'))
            result = await submit('commit', commit)
            await submit('commit', commit, 409)
            doc = self.load(result)
            self.assertEqual(doc['text'], 'ABC')
            self.assertNotIn('__proto__', doc)
            self.assertNotIn(HIDDEN, str(doc))
            self.assertNotIn('command', doc)
            self.assertNotIn('uiSettings', doc)
            self.assertNotEqual(doc['documentId'], 'external')
            self.assertEqual(self.u.notes.run(dict(action='list'))['count'], 1)
            for cb in cleanup:
                await cb(fake)
        asyncio.run(run())


if __name__ == '__main__':
    unittest.main()
