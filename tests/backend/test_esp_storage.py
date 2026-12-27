"""SD storage protocol tests. The device transport is always replaced in this suite."""
import _app_paths  # Make source modules available to standalone runs.
import asyncio
from email.parser import BytesParser
import json
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

import esp_storage as esp
from prepared_jobs import snapshot


HOST = '192.168.1.25'
NAME = 'PAGE12.NC'
CID = '1c' * 16


def listing(*entries):
    return {'path': '/', 'status': 'ok', 'occupation': '40', 'total': '8.00 GB',
            'used': '3.20 GB', 'files': list(entries)}


def item(name='Notes', size='-1', alias=None):
    return {'name': name, 'size': size, 'shortname': alias or name}


def generated():
    return snapshot({'current_page': 2, 'stats': {'print_width': 210, 'print_height': 297}, 'gcode_full': [
        '; local heading', 'G21 ; mm', 'G90', 'G94', 'G1 Z0.00 F2000', 'G1 X12 Y34 F1900',
        'G1 Z5.00 F500', 'G4 P0.1', 'G1 X15 Y32 F500', 'G1 Z0.00 F2500', ''
    ], 'print_strokes': [[[12, 34], [15, 32]]]}, {'machine': {'pen_up_z': 0, 'pen_down_z': 5}})


def backend():
    return SimpleNamespace(disable_physical=False, serial_engine=SimpleNamespace(is_streaming=False,
                           releasing=False, travel_limits=None), _machine_busy=lambda: None,
                           job_session=SimpleNamespace(phase='idle'), _connection_lock=asyncio.Lock(),
                           prepared_jobs=SimpleNamespace(store=SimpleNamespace(lock=threading.RLock()),
                           cache={CID: (time.monotonic(), generated())}))


class GuardTests(unittest.TestCase):
    def test_device_address(self):
        for addr in ('192.168.0.4', '172.16.0.2', '172.31.255.250', '10.0.1.2'):
            self.assertEqual(esp.address(addr), addr)
        for addr in ('127.0.0.1', '8.8.8.8', '172.15.0.3', '172.32.0.4', '192.169.2.3', '10.0.1.255',
                     '169.254.169.254', '10.0.0.0', '100.64.0.1', 'http://192.168.1.1', '10.0.0.1:80',
                     '[::1]', '::ffff:192.168.1.1', 'localhost', '192.168.1.2/x', '10.0.0.1@site.com',
                     '10.0.0.1\n', '10.0.00.1', None, True, 167772161):
            with self.subTest(addr=addr), self.assertRaises(esp.Problem):
                esp.address(addr)

    def test_filename(self):
        for name in ('A.NC', 'J0.NC', 'PAGE0123.NC'):
            self.assertEqual(name, esp.filename(name))
        for name in ('autoexec.nc', 'AUTOEXEC.NC', 'AUTO0.NC', 'RUN.NC', 'BOOT.NC', 'ESP3D.NC',
                     'STARTUP.NC', 'CONFIG.NC', 'FIRMWARE.NC', 'INIT.NC', 'UPDATE.NC', 'AUX.NC',
                     'COM1.NC', 'CON.NC', 'PAGE.NC.GCO', 'TYPE.GCO', 'A.NC\n', 'ABCDEFGH1.NC',
                     '1.NC', 'a.NC', '../A.NC', r'C:\A.NC', '/A.NC', 'Ä.NC', 'A\0.NC', '', {}, None):
            with self.subTest(name=name), self.assertRaises(esp.Problem):
                esp.filename(name)

    def test_card_listing_and_aliases(self):
        c = esp.card(listing(item('/page12.nc ', '28 B'), item('codes')))
        with self.assertRaisesRegex(esp.Problem, 'exists'):
            c.check(NAME, 80)
        with self.assertRaisesRegex(esp.Problem, 'exists'):
            esp.card(listing(item('PAGE 12.NC', '8 B'))).check(NAME, 80)
        c = esp.card(listing(item('lab results.nc', '2.40 KB', 'Page12.nc')))
        with self.assertRaisesRegex(esp.Problem, 'exists'):
            c.check(NAME, 80)
        self.assertFalse(c.verify(NAME, 2457))
        real = esp.card(listing(item(NAME, '2.40 KB')))
        self.assertTrue(real.verify(NAME, 2457))
        self.assertFalse(real.verify(NAME, 3457))
        for invalid in ({}, {'status': 'no SD card'}, {'status':'not available'}, {**listing(),'path':'/other'},
                        {**listing(),'used':'nan'}, {**listing(),'total':'0 B'}, {**listing(),'occupation':101},
                        {**listing(),'files':None}, listing(item('../file.txt')), listing(item('line\nbreak')),
                        listing(item('abc'),item('ABC')), listing(item('bad','1 PB')),
                        listing(*([item('n')] * (esp.MAX_FILES+1)))):
            with self.assertRaises(esp.Problem):
                esp.card(invalid)
        with self.assertRaisesRegex(esp.Problem, 'space'):
            esp.card({**listing(), 'occupation': '100'}).check(NAME, 32)

    def test_artifact_has_no_metadata(self):
        b = backend()
        job = esp._build(b, CID, NAME)
        self.assertEqual(job.page, 2)
        self.assertEqual(job.count, 9)
        self.assertNotIn(b';', job.payload)
        self.assertNotIn(b'local heading', job.payload)
        headers, body = esp.multipart(NAME, job.payload)
        parts = BytesParser().parsebytes(('Content-Type: '+headers['Content-Type']+'\r\n\r\n').encode()+body).get_payload()
        self.assertEqual([x.get_param('name',header='content-disposition') for x in parts], ['path','/PAGE12.NCS','myfiles'])
        self.assertEqual([p.get_payload(decode=True) for p in parts], [b'/', str(len(job.payload)).encode(), job.payload])
        self.assertEqual(parts[-1].get_filename(), '/PAGE12.NC')

    def test_sheet_limits_use_gcode_and_work_zero(self):
        b = backend()
        job = b.prepared_jobs.cache[CID][1]
        job['stats'].update(print_origin_x=10, print_origin_y=20)
        job['print_strokes'] = [[[4, 2], [206, 2]]]
        job['gcode_full'][5] = 'G1 X4 Y2 F1900'
        job['gcode_full'][8] = 'G1 X206 Y2 F500'
        with self.assertRaisesRegex(esp.Problem, 'invalid'):
            esp._build(b, CID, NAME)
        job['stats'].update(print_width=297, print_height=210)
        self.assertIn(b'X206 Y2', esp._build(b, CID, NAME).payload)
        job['gcode_full'][8] = 'G1 X206 Y191 F500'
        with self.assertRaisesRegex(esp.Problem, 'invalid'):
            esp._build(b, CID, NAME)
        job['stats'].clear()
        with self.assertRaisesRegex(esp.Problem, 'invalid'):
            esp._build(b, CID, NAME)

    def test_reject_invalid_trajectory_or_profile(self):
        for command in ('M3', 'M30', 'G0 X10', 'G1 X2001', 'G1 X0 S2000', 'G1 Z6', 'G1 X1\x19', 'G4 P90'):
            b = backend()
            b.prepared_jobs.cache[CID][1]['gcode_full'].insert(-2, command)
            with self.subTest(command=command), self.assertRaisesRegex(esp.Problem, 'invalid'):
                esp._build(b, CID, NAME)
        b = backend()
        b.serial_engine.travel_limits = (-2, -2, 5, 5)
        with self.assertRaisesRegex(esp.Problem, 'invalid'):
            esp._build(b, CID, NAME)
        b.prepared_jobs.cache[CID] = (time.monotonic()-601, generated())
        with self.assertRaisesRegex(esp.Problem, 'snapshot'):
            esp._build(b, CID, NAME)


class ServiceTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.b = backend()
        self.store = esp.Storage(self.b)
        self.mocked = patch.object(esp, '_exchange')
        self.http = self.mocked.start()
        self.addCleanup(self.mocked.stop)
        self.http.return_value = listing()

    async def prepare(self):
        state = await self.store.run('list', {'host': HOST, 'idle': True})
        result = await self.store.run('prepare', {'host': HOST, 'view': state['view'], 'name': NAME, 'compile_id': CID})
        self.assertEqual(result['page'], 2)
        self.assertNotIn('payload', result)
        self.size = result['size']
        return {'token': result['token'], 'confirmed': True, 'idle': True, 'host': HOST, 'name': NAME}

    async def test_no_lan_when_simulating(self):
        self.b.serial_engine.virtual=True
        with self.assertRaisesRegex(esp.Problem,'disabled'):
            await self.store.run('list', {'host':HOST,'idle':True})
        self.http.assert_not_awaited()

    async def test_new_limits_invalidate_upload(self):
        body = await self.prepare()
        self.b.serial_engine.travel_limits = (-2,-2,5,5)
        with self.assertRaisesRegex(esp.Problem,'expired'):
            await self.store.run('upload',body)
        self.http.assert_awaited_once_with(HOST)
        self.b.serial_engine.travel_stale = True
        self.b.serial_engine.travel_limits = (-2,-2,500,500)
        with self.assertRaisesRegex(esp.Problem,'invalid'):
            esp._build(self.b,CID,NAME)

    async def test_success_and_immutable_single_use(self):
        body = await self.prepare()
        self.http.assert_awaited_once_with(HOST)
        self.b.prepared_jobs.cache.clear()
        self.http.side_effect = [listing(), {'status': 'ok'}, listing(item(NAME, f'{self.size} B'))]
        result = await self.store.run('upload', body)
        self.assertEqual(result['card']['files'][0]['name'], NAME)
        self.assertEqual(self.http.await_count, 4)
        self.assertTrue(all(call.args == (HOST,) for call in self.http.await_args_list))
        self.assertEqual([bool(c.kwargs) for c in self.http.await_args_list], [False,False,True,False])
        with self.assertRaisesRegex(esp.Problem, 'expired'):
            await self.store.run('upload', body)
        self.assertEqual(self.http.await_count, 4)

    async def test_upload_requires_exact_confirmation(self):
        for update in ({'idle': False}, {'confirmed': 1}, {'name':'OTHER.NC'}, {'host':'10.0.0.6'}, {'token':'x'}):
            body = await self.prepare()
            n = self.http.await_count
            with self.assertRaises(esp.Problem):
                await self.store.run('upload', {**body, **update})
            self.assertEqual(n, self.http.await_count)
        body = await self.prepare()
        with patch.object(esp, 'TTL', -1):
            expired = await self.store.run('list', {'host': HOST, 'idle': True})
        with self.assertRaisesRegex(esp.Problem, 'expired'):
            await self.store.run('prepare', {'host':HOST,'view':expired['view'],'name':NAME,'compile_id':CID})
        with self.assertRaisesRegex(esp.Problem, 'expired'):
            await self.store.run('upload', body)

    async def test_collision_at_last_check(self):
        for reply, code in ((listing(item(NAME.lower(), '10 B')), 'exists'),
                            (listing(item('New file.nc','1 KB',NAME)), 'exists'),
                            (listing(item('Other directory')), 'changed'),
                            ({'status':'not available'}, 'card')):
            self.http.return_value = listing()
            body = await self.prepare()
            self.http.return_value = reply
            with self.assertRaisesRegex(esp.Problem, code):
                await self.store.run('upload', body)
        self.assertTrue(all(not c.kwargs for c in self.http.await_args_list))

    async def test_uncertain_transfer_never_retried(self):
        for response in ([esp.Problem('offline')], [{'status':'ok'}, listing()],
                         [{'status':'ok'}, listing(item(NAME,'1 B'))]):
            self.http.side_effect = None
            self.http.reset_mock()
            body = await self.prepare()
            self.http.side_effect = [listing(), *response]
            with self.assertRaisesRegex(esp.Problem, 'uncertain'):
                await self.store.run('upload', body)
            with self.assertRaisesRegex(esp.Problem, 'expired'):
                await self.store.run('upload', body)
            self.assertEqual(1, sum('job' in call.kwargs for call in self.http.await_args_list))

    async def test_busy_or_test_mode_never_access_lan(self):
        for blocked in ('disable_physical', 'active', 'paused', 'connection', 'driver', 'bridge', 'releasing'):
            self.b = backend()
            self.store = esp.Storage(self.b)
            if blocked == 'disable_physical': self.b.disable_physical = True
            if blocked == 'active': self.b.serial_engine.is_streaming = True
            if blocked == 'releasing': self.b.serial_engine.releasing = True
            if blocked == 'paused': self.b.job_session.phase = 'paused'
            if blocked == 'connection': await self.b._connection_lock.acquire()
            if blocked == 'driver': self.b.device_driver = SimpleNamespace(active=True)
            if blocked == 'bridge': self.b.plot_bridge = SimpleNamespace(active=True)
            with self.assertRaises(esp.Problem):
                await self.store.run('list', {'host': HOST, 'idle': True})
        self.http.assert_not_awaited()

    async def test_busy_during_final_check(self):
        body = await self.prepare()
        async def change_state(host):
            self.assertTrue(self.b._connection_lock.locked())
            self.b.serial_engine.is_streaming = True
            return listing()
        self.http.side_effect = change_state
        with self.assertRaisesRegex(esp.Problem,'busy'):
            await self.store.run('upload', body)
        self.assertEqual(self.http.await_count, 2)

    async def test_page_calibration_never_passes_to_storage(self):
        body = await self.prepare()
        self.b.paper_skew = SimpleNamespace(active=True)
        with self.assertRaisesRegex(esp.Problem,'calibration'):
            await self.store.run('upload', body)
        self.http.assert_awaited_once_with(HOST)
        with self.assertRaisesRegex(esp.Problem,'calibration'):
            await self.prepare()
        self.assertEqual(self.http.await_count, 2)

    async def test_local_routes_no_arbitrary_actions_or_paths(self):
        app = web.Application()
        esp.install(app, self.b)
        async with TestClient(TestServer(app)) as client:
            base = '/api/esp-storage/'
            for route, data in [('list', json.dumps({'host':HOST,'path':'/'})),
                                ('list?action=delete',json.dumps({'host': HOST})),
                                ('list','{"host":"10.0.0.1","host":"10.0.0.2"}'),
                                ('list','x'*2049), ('list', '[]'),
                                ('prepare',json.dumps({'host':HOST,'gcode':['G1 X9']})),
                                ('upload',json.dumps({'host':HOST,'file':'C:/notes'}))]:
                response = await client.post(base + route, data=data, headers={'Content-Type':'application/json'})
                self.assertIn(response.status, (400,413))
            self.assertEqual((await client.get(base+'list')).status,405)
            self.assertEqual((await client.post(base+'delete')).status,404)
            self.http.assert_not_awaited()
            self.b.disable_physical = True
            self.assertEqual((await client.post(base+'list',json={'host':HOST})).status,403)
            self.http.assert_not_awaited()
            self.b.disable_physical = False
            denied = await client.post(base+'list',json={'host':HOST,'idle':False})
            self.assertEqual(denied.status,409)
            self.http.assert_not_awaited()
            ok = await client.post(base+'list',json={'host':HOST,'idle':True})
            self.assertTrue((await ok.json())['success'])
            self.http.assert_awaited_once_with(HOST)



class HttpTests(unittest.IsolatedAsyncioTestCase):
    async def test_stubbed_endpoint_and_transport_guards(self):
        class Fake:
            def __init__(self):
                self.status, self.data, self.headers = 200, json.dumps(listing()).encode(), {}
                self.sent = []
                self.content = self

            async def __aenter__(self):
                return self

            async def __aexit__(self, *exc):
                return False

            def request(self, *args, **kwargs):
                self.sent.append((args, kwargs))
                return self

            async def iter_chunked(self, size):
                for i in range(0, len(self.data), size):
                    yield self.data[i:i+size]

        fake = Fake()
        with patch.object(esp.aiohttp, 'TCPConnector'), patch.object(esp.aiohttp, 'ClientSession', return_value=fake) as session:
            self.assertEqual(await esp._exchange(HOST), listing())
            self.assertEqual(fake.sent[0][0], ('GET', 'http://192.168.1.25/sdfiles?action=list&path=/'))
            self.assertFalse(fake.sent[0][1]['allow_redirects'])
            self.assertIsNone(fake.sent[0][1]['data'])
            self.assertFalse(session.call_args.kwargs['trust_env'])
            self.assertFalse(session.call_args.kwargs['auto_decompress'])
            self.assertLessEqual(session.call_args.kwargs['timeout'].total, 10)
            job = esp._build(backend(), CID, NAME)
            await esp._exchange(HOST, job=job)
            self.assertEqual(fake.sent[1][0], ('POST', 'http://192.168.1.25/sdfiles'))
            self.assertFalse(fake.sent[1][1]['allow_redirects'])
            self.assertIn(job.payload, fake.sent[1][1]['data'])
            for status, data, headers, code in (
                (301,b'',{'Location':'https://example.invalid'},'card'),
                (401,b'',{},'auth'),
                (200,b'{}',{'Content-Encoding':'gzip'},'card'),
                (200,b'{"status":"Upload failed"}',{},'card'),
                (200,b'{"status":"ok","status":"ok"}',{},'reply'),
                (200,b'not json',{},'reply'),
                (200,b'x'*(esp.MAX_REPLY+1),{},'large')):
                fake.status, fake.data, fake.headers = status, data, headers
                count = len(fake.sent)
                with self.assertRaisesRegex(esp.Problem, code):
                    await esp._exchange(HOST)
                self.assertEqual(len(fake.sent), count+1)


if __name__ == '__main__':
    unittest.main()

