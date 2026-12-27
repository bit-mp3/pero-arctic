from _app_paths import SOURCE
from unittest import TestCase
import io
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import zipfile

from document_tools import DocumentStore
from font_engine import FontEngine
from user_backup import build_backup
from settings_transfer import CATEGORIES, clean_font, decode, merge


def sample(fid='user_example'):
    return dict(name='Course notes',id=fid,cap_height=12,custom_symbols=['a'],
                custom_symbol_groups=[dict(name='My letters',symbols=['a'])],secret='removed',
                glyphs={'a':dict(width=8,strokes=[[[0,0],[2,5]]],word_positions={'start':2}),
                        'a_v2':dict(width=9,strokes=[[[1,2],[4,9]]],join_in={'point':[1,1],'handle':[1,2]})})


def create(folder):
    fonts=folder/'user_fonts'
    fonts.mkdir(parents=True)
    (fonts/'user_example.json').write_text(json.dumps(sample()))
    (folder/'autosave_project.json').write_text('{"text":"private body"}')
    (folder/'paper_profiles.json').write_text('[{"name":"A4","paper":{}}]')
    (folder/'work_templates.json').write_text('[{"name":"Form","format":{}}]')
    (folder/'pen_profiles.json').write_text(json.dumps({'Test':dict(feed_rate=500,travel_speed=5000,pen_up_z=0,pen_down_z=4)}))
    history=folder/'document-history'
    history.mkdir()
    (history/'studio-settings.json').write_text(json.dumps(dict(sound=False,subjects=[
        dict(name='Physics',fontId='user_example',paper={},humanize={},realism={},fontSize=6)])))
    (history/'sheet-bookmark.json').write_text('{"key":"private"}')
    return fonts


class Assets(TestCase):
    def test_many_fonts(self):
        with TemporaryDirectory() as td:
            base=Path(td)
            fonts=base/'user_fonts'
            fonts.mkdir()
            for i in range(101):
                asset=dict(sample(f'f{i}'),name=f'Font {i}')
                (fonts/f'f{i}.json').write_text(json.dumps(asset))
            groups,skipped=decode(build_backup(base,fonts,preferences_only=True))
            self.assertEqual(len(groups['fonts']),101)
            self.assertEqual(skipped,0)

    def test_protect_existing_settings_and_canonical_font_id(self):
        with TemporaryDirectory() as td:
            a,b=Path(td)/'source',Path(td)/'target'
            originals=create(a)
            fonts=b/'user_fonts'
            fonts.mkdir(parents=True)
            (fonts/'user_example.json').write_text(json.dumps(sample()))
            backend=SimpleNamespace(AUTOSAVE_FILE=b/'autosave_project.json',USER_FONTS_DIR=fonts,
                font_engine=FontEngine(b/'empty',fonts),document_store=DocumentStore(b/'document-history'))
            groups,_=decode(build_backup(a,originals,preferences_only=True))
            groups['subjects'][0].update(name='New',fontId='USER_EXAMPLE')
            file=b/'document-history'/'studio-settings.json'
            file.write_bytes(b'{"subjects":[')
            with self.assertRaises(ValueError):
                merge(backend,groups,{'subjects'})
            self.assertEqual(file.read_bytes(),b'{"subjects":[')
            file.write_bytes(b'{"subjects":[]}')
            merge(backend,groups,{'subjects'})
            self.assertEqual(json.loads(file.read_bytes())['subjects'][0]['fontId'],'user_example')

    def test_device_presets_and_catalog_notices(self):
        with TemporaryDirectory() as td:
            src=Path(td)/'source'
            fonts=create(src)
            opts=dict(mode='marlin_e',e_drop=-.82,feed=900,travel=1000,vertical=500,
                    wait=90,xmin=-5,ymin=-5,xmax=50,ymax=50,swap_xy=True,
                    host='192.0.2.3',port='COM3',e_pen_raised=True,return_home=True,dry=False)
            (src/'device-presets.json').write_text(json.dumps({'XY':opts}))
            (fonts/'user_example.json').write_text(json.dumps(dict(sample(),
                license='OFL-1.1',copyright='Test',license_text='Sample notice',source={'name':'Sample'})))
            small=build_backup(src,fonts,preferences_only=True)
            with zipfile.ZipFile(io.BytesIO(small)) as z:
                row=json.loads(z.read('device-presets.json'))['XY']
                self.assertFalse(set(row)&{'host','port','e_pen_raised','dry','return_home'})
            groups,skipped=decode(small)
            self.assertEqual(skipped,0)
            self.assertEqual(groups['fonts'][0]['license_text'],'Sample notice')
            self.assertEqual(groups['fonts'][0]['source'],{'name':'Sample'})
            b=Path(td)/'target'
            backend=SimpleNamespace(AUTOSAVE_FILE=b/'autosave_project.json',USER_FONTS_DIR=b/'user_fonts',
                font_engine=FontEngine(b/'empty',b/'user_fonts'),document_store=DocumentStore(b/'document-history'))
            added,_=merge(backend,groups,{'devices'})
            self.assertEqual(added['devices'],['XY'])
            self.assertEqual(json.loads((b/'device-presets.json').read_bytes())['XY'],row)
            self.assertTrue(row['swap_xy'])
            self.assertFalse(backend.USER_FONTS_DIR.exists())
            self.assertFalse(merge(backend,groups,{'devices'})[0]['devices'])

    def test_roundtrip(self):
        with TemporaryDirectory() as td:
            a=Path(td)/'source'
            fonts=create(a)
            small=build_backup(a,fonts,preferences_only=True)
            with zipfile.ZipFile(io.BytesIO(small)) as z:
                self.assertNotIn('autosave_project.json',z.namelist())
                self.assertNotIn('document-history/sheet-bookmark.json',z.namelist())
                self.assertNotIn(b'secret',z.read('user_fonts/user_example.json'))
            groups,rejected=decode(small)
            self.assertEqual(groups,decode(build_backup(a,fonts))[0])
            self.assertEqual(rejected,0)
            b=Path(td)/'target'
            backend=SimpleNamespace(AUTOSAVE_FILE=b/'autosave_project.json',USER_FONTS_DIR=b/'user_fonts',
                font_engine=FontEngine(b/'empty',b/'user_fonts'),document_store=DocumentStore(b/'document-history'))
            offer,count=merge(backend,groups)
            self.assertFalse(backend.AUTOSAVE_FILE.exists())
            self.assertFalse(backend.USER_FONTS_DIR.exists())
            self.assertEqual(sum(map(len,offer.values())),5)
            self.assertEqual(count,0)
            partial,_=merge(backend,groups,{'subjects'})
            self.assertFalse(partial['subjects'])
            added,_=merge(backend,groups,set(CATEGORIES))
            self.assertEqual(added,offer)
            self.assertEqual(backend.font_engine.fonts['user_example']['glyphs']['a']['word_positions'],{'start':2})
            self.assertEqual(backend.font_engine.fonts['user_example']['glyphs']['a_v2']['join_in']['handle'],[1,2])
            self.assertFalse(backend.AUTOSAVE_FILE.exists())
            before={p:p.read_bytes() for p in b.rglob('*.json')}
            _,count=merge(backend,groups,set(CATEGORIES))
            self.assertEqual(count,5)
            self.assertEqual(before,{p:p.read_bytes() for p in b.rglob('*.json')})

    def test_skips_invalid_ids_and_overrides(self):
        for bad in ['../bad', 'CON', 'NUL','C:/A','user/test', 'x.' ,'']:
            with self.assertRaises(ValueError):clean_font(sample(bad))
        for p in (SOURCE / 'fonts').glob('*.json'):
            self.assertTrue(clean_font(json.loads(p.read_bytes()))['glyphs'])

    def test_manifest(self):
        def bundle(modified):
            buf=io.BytesIO()
            filename='user_fonts/font.json'
            data=b'{"id":"test","glyphs":{}}'
            meta=dict(path=filename,bytes=len(data),sha256=hashlib.sha256(data).hexdigest())
            with zipfile.ZipFile(buf,'w') as archive:
                archive.writestr(filename,data.replace(b'test',b'demo') if modified else data)
                archive.writestr('manifest.json',json.dumps(dict(format='pero-user-backup',version=1,files=[meta])))
                archive.writestr('../outside','bad')
            return buf.getvalue()
        with self.assertRaises(ValueError):decode(bundle(True))
        groups,skipped=decode(bundle(False))
        self.assertEqual(groups['fonts'],[])
        self.assertEqual(skipped,1)

class ExtendedCreditTest(TestCase):
    def test_merged_notices_and_slots(self):
        import font_interchange as fx
        f=sample()
        g=f['glyphs']
        g['a_v3']={**g['a_v2'],'width':10}
        g['a']['variants']=[{**g['a_v2'],'width':11,'position':'final','context':{'before':'n'}}]
        g['a']['word_positions']['end']=4
        f.update(license='OFL',license_text='First',additional_licenses=[dict(license='OFL',license_text='Second',secret='no')])
        copy=clean_font(f)
        self.assertEqual(copy['glyphs']['a']['word_positions']['end'],4)
        self.assertEqual(copy['glyphs']['a']['variants'][0]['context']['before'],'n')
        for kind in ('gfont','strokefont'):
            packed,_,_=fx.encode(copy,kind)
            again,_=fx.decode(packed,kind)
            self.assertEqual(again['license_text'],'First')
            self.assertEqual(again['additional_licenses'],[dict(license='OFL',license_text='Second')])
