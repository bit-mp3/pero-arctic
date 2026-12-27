"""Bundled OFL catalog. No network, devices or live application data."""
from _app_paths import SOURCE
import asyncio
import hashlib
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from font_catalog import Catalog,Problem,install,read_bundled,save_new
from font_engine import FontEngine
import studio_tools


ROOT=SOURCE
STATIC=ROOT/'static'


class CatalogChecks(unittest.TestCase):
    def setUp(self):
        self.catalog=Catalog(STATIC)
        local=tempfile.TemporaryDirectory()
        self.addCleanup(local.cleanup)
        self.user=Path(local.name)
        self.engine=FontEngine(str(ROOT/'fonts'),str(self.user))

    def test_all_ten_fonts_actual_centerline_and_license(self):
        sample='Ёжик 25°, Ab!'
        data=self.catalog.samples(sample)
        self.assertEqual(len(data['fonts']),10)
        before=set(self.engine.fonts)
        self.assertFalse(any(self.user.iterdir()))
        for i,row in enumerate(data['fonts'],11):
            with self.subTest(source=row['id']):
                self.assertEqual(row['name'],'Arctic '+str(i))
                self.assertNotEqual(row['name'],row['title'])
                self.assertEqual(row['license_text'],(STATIC/'ofl'/(row['id']+'.txt')).read_bytes().decode('utf-8-sig'))
                self.assertIn('SIL OPEN FONT LICENSE',row['license_text'].upper())
                self.assertEqual(hashlib.sha256(row['license_text'].encode()).hexdigest(),row['license_sha256'])
                self.assertEqual(hashlib.sha256((STATIC/'ofl'/(row['id']+'.ttf')).read_bytes()).hexdigest(),row['sha256'])
                self.assertTrue(all(k in row['glyphs'] for k in 'Ёжик25Ab'))
                draft=self.catalog.preview(row['id'],sample)
                self.assertEqual(draft['glyphs'],row['glyphs'])
                glyph=draft['glyphs']['A']
                self.assertTrue(glyph['strokes'] and not glyph['connections_enabled'])
                self.assertTrue(any(len(s)>1 and s[0]!=s[-1] for s in glyph['strokes']))
                output=save_new(self.engine,self.catalog.redeem(draft['ticket']))['font']
                self.assertEqual(output['name'],row['name'])
                self.assertTrue(output['id'].startswith('user_ofl_'))
                self.assertEqual(output['source']['name'],row['title'])
                self.assertEqual(output['license'],'OFL-1.1')
                self.assertEqual(output['license_text'],row['license_text'])
                self.assertTrue(output['copyright'].startswith('Copyright'))
                self.assertEqual(output['glyphs'],row['glyphs'])
                loaded=json.loads((self.user/(output['id']+'.json')).read_bytes())
                self.assertEqual(loaded,output)
        self.engine.load_all_fonts()
        self.assertTrue(before<=set(self.engine.fonts))
        self.assertEqual(len(self.engine.fonts)-len(before),10)

    def test_exact_matching_with_cli_and_unavailable_symbols(self):
        chars='АЯёЙерН123XYz°±×÷✔𐀀'
        data=self.catalog.preview('marckscript',chars+'   АЯё')
        reference=studio_tools.Handwriting(chars)
        studio_tools.outline_import((STATIC/'ofl'/'marckscript.ttf').read_bytes(),reference)
        self.assertEqual(data['glyphs'],reference.json()['glyphs'])
        self.assertIn('𐀀',data['missing'])
        self.assertEqual(data['requested'],len(chars))
        no=self.catalog.preview('caveat','𐀀')
        self.assertEqual((no['count'],no['ticket']),(0,''))
        self.assertFalse(any(self.user.iterdir()))

    def test_no_overwrites_or_ticket_replays(self):
        original={'id':'user_old','name':'Arctic 11','glyphs':{'A':{'width':10,'strokes':[[[0,0],[4,2]]]}}}
        self.engine.save_user_font(original)
        before=(self.user/'user_old.json').read_bytes()
        for i in [2,3]:
            ticket=self.catalog.preview('caveat','АБВ')['ticket']
            item=save_new(self.engine,self.catalog.redeem(ticket))['font']
            self.assertEqual(item['name'],'Arctic 11 ('+str(i)+')')
            with self.assertRaisesRegex(Problem,'expired'):
                self.catalog.redeem(ticket)
        self.assertEqual(before,(self.user/'user_old.json').read_bytes())
        self.assertEqual(len(list(self.user.glob('*.json'))),3)
        token=self.catalog.preview('neucha','Ж')['ticket']
        with patch('font_catalog.time.monotonic',return_value=1e14),self.assertRaisesRegex(Problem,'expired'):
            self.catalog.redeem(token)

    def test_invalid_or_damaged_input_does_not_save(self):
        for identifier,chars in (('../fonts/font_01','А'),('Caveat','XY'),(None,'AB'),
                                 ('caveat','\u200d \t'),('caveat','A'*9000),
                                 ('caveat',''.join(chr(0x4100+i) for i in range(1025)))):
            with self.assertRaises(Problem):
                self.catalog.preview(identifier,chars)
        for suffix in ('.json','.ttf','.txt'):
            def bad(path,cap):
                raw=read_bundled(path,cap)
                return raw if path.suffix!=suffix else raw[:-4]
            with patch('font_catalog.read_bundled',side_effect=bad),self.assertRaisesRegex(Problem,'resources'):
                self.catalog.preview('caveat','A')
        self.assertFalse(any(self.user.iterdir()))

    def test_mock_route_requires_explicit_confirmation_and_ignores_external_targets(self):
        async def run():
            routes={}
            install(SimpleNamespace(router=SimpleNamespace(add_post=lambda k,h: routes.update({k:h}))),
                    SimpleNamespace(STATIC_DIR=STATIC,font_engine=self.engine))
            async def submit(action,status=200,**body):
                async def parse():
                    return dict(action=action,lang='en',**body)
                r=await routes['/api/font-catalog'](SimpleNamespace(content_length=5,json=parse))
                self.assertEqual(r.status,status,r.text[:300])
                return json.loads(r.text)
            data=await submit('preview',id='neucha',characters='Ёж123*')
            await submit('add',400,ticket=data['ticket'],confirm=1)
            await submit('overwrite',400,id='font_01')
            self.assertFalse(any(self.user.iterdir()))
            saved=await submit('add',ticket=data['ticket'],confirm=True,id='font_01',name='Neucha')
            self.assertEqual(saved['font']['name'],'Arctic 12')
            self.assertNotEqual(saved['font']['id'],'font_01')
            await submit('add',400,ticket=data['ticket'],confirm=True)
            self.assertEqual(len(list(self.user.glob('*.json'))),1)
        asyncio.run(run())


if __name__=='__main__':
    unittest.main()
