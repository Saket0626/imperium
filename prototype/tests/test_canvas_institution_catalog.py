"""Synthetic source and owned selection checks, with no provider callback."""
from contextlib import closing
import hashlib
from http.client import HTTPConnection
import json
from pathlib import Path
import tempfile
import unittest
from urllib.parse import parse_qs, urlencode, urlsplit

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

    def runtime(self, *, google=False, **publishers):
        release = self.root/'release'
        build_source_release(release, self.root/'config', 'https://example.test', canvas_catalog=self.catalog,
            gmail_client_id='sender-test.apps.googleusercontent.com' if google else None, **publishers)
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

    def test_stopped_school_callback_cannot_complete_the_replacement_school_attempt(self):
        runtime = self.runtime(google=True)
        for school in ('south', 'north'):
            listing = runtime.canvas_institutions()
            runtime.choose_canvas_institution(school, owner_generation=listing['owner_generation'])
            runtime.start()
            started = runtime.canvas_auth_request('begin', generation=0, human_confirmed=True)
            query = parse_qs(urlsplit(started['authorization_url']).query)
            if school == 'south':
                old_query = query
                runtime.stop()

        self.assertEqual(query['redirect_uri'], old_query['redirect_uri'])
        self.assertNotEqual(query['state'], old_query['state'])
        old_return = query['redirect_uri'][0] + '?' + urlencode(
            dict(state=old_query['state'][0], error='access_denied'))
        with self.assertRaises(RuntimeFault):
            runtime.canvas_auth_request('callback', callback_url=old_return)
        pending = runtime.canvas_auth_request('status')
        self.assertEqual(pending['phase'], 'authorizing')
        self.assertEqual(pending['generation'], started['generation'])
        current_decline = query['redirect_uri'][0] + '?' + urlencode(
            dict(state=query['state'][0], error='access_denied'))
        self.assertEqual(runtime.canvas_auth_request('callback', callback_url=current_decline)['phase'],
                         'declined')
        self.assertEqual(runtime.canvas_auth_request('gmail-status')['phase'], 'disconnected')

    def test_workspace_and_discord_remain_available_across_school_selection(self):
        from unittest.mock import patch

        catalog = json.loads(self.catalog)
        catalog['institutions'][1]['publisher']['scopes'].extend([
            'url:GET|/api/v1/courses/:id',
            'url:GET|/api/v1/courses/:course_id/enrollments',
            'url:GET|/api/v1/courses/:course_id/users',
        ])
        self.catalog = json.dumps(catalog).encode()
        app = '123456789012345678'
        runtime = self.runtime(
            workspace_publisher=dict(profile='workspace-desktop-publisher-v1',
                                     client_id='123-test.apps.googleusercontent.com',
                                     purposes=['gmail-inbox']),
            discord_application_id=app,
            discord_oauth_publisher=dict(origin='https://publisher.example.test',
                                         callback_path='/discord/callback'))

        for school in (None, 'south', 'north'):
            with self.subTest(school=school):
                listing = runtime.canvas_institutions()
                runtime.choose_canvas_institution(school, owner_generation=listing['owner_generation'])
                target = urlsplit(runtime.start()['url'])
                with closing(HTTPConnection(target.hostname, target.port, timeout=3)) as connection:
                    connection.request('GET', '/')
                    response = connection.getresponse()
                    self.assertEqual(response.status, 200)
                    page = response.read()
                accounts = (b'canvas ' if school else b'') + b'google-workspace workspace-gmail-inbox'
                self.assertTrue(b'name="imperium-setup-accounts" content="' + accounts + b'"' in page)
                self.assertIn(b'name="imperium-discord-oauth" content="available"', page)
                instructor = b'available' if school == 'south' else b''
                self.assertTrue(b'name="imperium-canvas-instructor" content="' + instructor + b'"' in page)

                self.assertEqual(runtime.canvas_auth_request('workspace-status')['requested_purposes'],
                                 ['gmail-inbox'])
                if school:
                    consent = runtime.canvas_auth_request('begin', generation=0, human_confirmed=True)
                    self.assertEqual(urlsplit(consent['authorization_url']).hostname,
                                     school + '.example.test')
                else:
                    with self.assertRaises(RuntimeFault):
                        runtime.canvas_auth_request('begin', generation=0, human_confirmed=True)

                with patch('imperium.discord_install.begin_publisher_setup', return_value={
                        'receipt': 'r' * 43, 'authorization_url': 'https://discord.com/fixture'}) as start:
                    self.assertEqual(runtime.discord_setup_request('discord-begin')['phase'], 'awaiting-consent')
                start.assert_called_once_with('https://publisher.example.test', app,
                                              callback_path='/discord/callback')
                self.assertEqual(runtime.stop()['phase'], 'stopped')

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
