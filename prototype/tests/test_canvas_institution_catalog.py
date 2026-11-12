"""Synthetic source and owned selection checks, with no provider callback."""
from contextlib import closing
import hashlib
from http.client import HTTPConnection
import json
from pathlib import Path
import tempfile
import unittest
from urllib.parse import parse_qs, urlsplit

from imperium.canvas_connection_setup import CanvasPublicClient
from imperium.runtime import RuntimeFault
from imperium.source_release import build_source_release
from tools.owned_runtime import OwnedRuntime
from tools.runtime_control import canvas_request


class InstitutionLaunchTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='imperium-school-choice-')
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.clients = [CanvasPublicClient('https://'+name+'.example.test', '42',
            'https://publisher.example.test/oauth/canvas', ('url:GET|/api/v1/courses',))
            for name in ('north','south')]
        self.catalog = json.dumps(dict(profile='canvas-institution-catalog-v1', institutions=[
            dict(key=key, label='Same College', publisher=dict(origin=client.origin, client_id=client.client_id,
                callback=client.callback, scopes=list(client.scopes)))
            for key, client in zip(('north','south'), self.clients)])).encode()

    def runtime(self, *, google=False):
        release = self.root/'release'
        build_source_release(release, self.root/'config', 'https://example.test', canvas_catalog=self.catalog,
            gmail_client_id='sender-test.apps.googleusercontent.com' if google else None)
        digest = hashlib.sha256((release/'release.json').read_bytes()).hexdigest()
        runtime = OwnedRuntime(release, digest, self.root/'state')
        self.addCleanup(runtime.close)
        return runtime

    def test_choice_is_explicit_and_rebound_through_the_actual_child(self):
        runtime = self.runtime(google=True)
        listing = runtime.canvas_institutions()
        self.assertEqual([row['domain'] for row in listing['institutions']],
                         ['north.example.test','south.example.test'])
        self.assertFalse((self.root/'state').exists())
        runtime.choose_canvas_institution('south', owner_generation=listing['owner_generation'])
        started = runtime.start()
        address = urlsplit(started['url'])
        with closing(HTTPConnection(address.hostname, address.port, timeout=2)) as connection:
            connection.request('GET', '/')
            response = connection.getresponse()
            self.assertEqual(response.status, 200)
            self.assertIn(b'name="imperium-canvas-origin" content="https://south.example.test"', response.read())
        context = runtime.canvas_auth_context()
        self.assertEqual(context['publisher']['origin'], self.clients[1].origin)
        begin = runtime.canvas_auth_request('begin', generation=0, human_confirmed=True)
        self.assertEqual(urlsplit(begin['authorization_url']).hostname, 'south.example.test')
        self.assertEqual(parse_qs(urlsplit(begin['authorization_url']).query)['client_id'], ['42'])
        self.assertEqual(runtime.canvas_auth_request('gmail-status')['phase'], 'disconnected')
        with self.assertRaises(ValueError):
            runtime.choose_canvas_institution('north', owner_generation=context['owner_generation'])
        runtime.stop()
        with self.assertRaises(ValueError):
            runtime.choose_canvas_institution('north', owner_generation=listing['owner_generation'])
        current = runtime.canvas_institutions()
        runtime.choose_canvas_institution('north', owner_generation=current['owner_generation'])
        runtime.start()
        self.assertEqual(runtime.canvas_auth_context()['publisher']['origin'], self.clients[0].origin)

    def test_skip_and_stop_do_not_inherit_a_previous_school(self):
        runtime = self.runtime(google=True)
        listing = runtime.canvas_institutions()
        runtime.choose_canvas_institution('north', owner_generation=listing['owner_generation'])
        runtime.start()
        runtime.stop()
        runtime.start()
        self.assertNotIn('publisher', runtime.canvas_auth_context())
        self.assertEqual(runtime.canvas_auth_request('gmail-status')['phase'], 'disconnected')
        with self.assertRaises(RuntimeFault):
            runtime.canvas_auth_request('status')

    def test_catalog_only_skip_starts_without_an_auth_channel(self):
        runtime = self.runtime()
        runtime.choose_canvas_institution(None, owner_generation=0)
        runtime.start()
        with self.assertRaises(RuntimeFault):
            runtime.canvas_auth_context()

    def test_private_choice_envelope_does_not_accept_provider_configuration(self):
        request = dict(profile='owned-canvas-auth-request-v1', id=1, command='canvas-auth',
                       op='choose-institution', institution_key='north', owner_generation=0)
        canvas_request(request)
        for field in (dict(institution_key='https://north.example.test'),
                      dict(owner_generation=True), dict(client_id='42'), dict(human_confirmed=True)):
            with self.subTest(field=field), self.assertRaises(ValueError):
                canvas_request(dict(request, **field))
        runtime = self.runtime()
        with self.assertRaises(ValueError):
            runtime.choose_canvas_institution('unknown', owner_generation=0)
        self.assertFalse((self.root/'state').exists())

    def test_catalog_rejects_a_choice_list_that_cannot_fit_the_native_frame(self):
        from imperium.canvas_institution_catalog import InstitutionCatalog
        record = json.loads(self.catalog)
        example = record['institutions'][0]
        record['institutions'] = [dict(example, key='school-'+str(index), label='界'*32,
            publisher=dict(example['publisher'], origin='https://school'+str(index)+'.example.test'))
            for index in range(32)]
        with self.assertRaisesRegex(ValueError, 'presentation size'):
            InstitutionCatalog(record)
