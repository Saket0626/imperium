"""Synthetic private-channel syllabus file metadata and source packaging."""
import json
from pathlib import Path
import tempfile
import unittest

from imperium.canvas_connection_setup import CanvasPublicClient
from imperium.native_web import CanvasControlFault
from imperium.source_release import build_source_release, SYLLABUS_FILE_SCOPE
from tests import test_canvas_tutoring_channel as tutoring


class FileMetadataChannelTests(unittest.TestCase):
    def setUp(self):
        self.helper = tutoring.TutoringChannelTests()
        self.helper.scopes = self.helper.scopes + (SYLLABUS_FILE_SCOPE,)
        self.helper.setUp()
        self.addCleanup(self.helper.doCleanups)
        self.channel = self.helper.channel
        self.source = {key:self.helper.fields[key] for key in ('connection_id','generation','user_id')}
        self.requests = []
        self.file_id = 91
        self.status = 200

    def response(self, origin, path, token, timeout):
        self.requests.append((origin,path))
        if path == '/api/v1/courses/82?include%5B%5D=syllabus_body':
            value = dict(id=82, syllabus_body='<a href="/courses/82/files/91/download">Syllabus.pdf</a>')
        else:
            self.assertEqual(path, '/api/v1/courses/82/files/91')
            value = dict(id=self.file_id, display_name='Syllabus.pdf', size=1024,
                         **{'content-type':'application/pdf'}, locked_for_user=False, hidden_for_user=False,
                         url='https://storage.example.test/file?signature=private-fixture')
        return self.status, 'application/json', None, json.dumps(value).encode()

    def request(self, **fields):
        base = dict(self.source, course_id='82', file_id='91', ticket='e'*32, confirm_file_metadata=True)
        return self.channel.request('inspect-syllabus-file', **dict(base, **fields))

    def test_approved_syllabus_then_metadata_never_fetches_pdf_or_exports_its_url(self):
        with self.helper.client(self.response):
            syllabus = self.channel.request('discover-syllabus', **self.source, course_id='82', ticket='c'*32,
                                            confirm_instructor_discovery=True)
            details = self.request()
        self.assertEqual(syllabus['file_references'], ['91'])
        self.assertEqual(details['file_id'], '91')
        self.assertEqual(details['origin'], self.helper.publisher.origin)
        self.assertIs(details['bytes_admitted'], False)
        self.assertEqual(len(self.requests), 2)
        self.assertNotIn('private-fixture', repr(details))

    def test_false_review_and_stale_binding_refuse_before_transport(self):
        with self.helper.client(self.response):
            for override in (dict(confirm_file_metadata=False),dict(user_id='43'),
                             dict(connection_id='x'*32),dict(generation=0)):
                with self.subTest(override=override), self.assertRaises(CanvasControlFault):
                    self.request(**override)
        self.assertEqual(self.requests, [])

    def test_metadata_substitution_and_redirect_do_not_publish(self):
        with self.helper.client(self.response):
            self.file_id = 92
            with self.assertRaises(CanvasControlFault):
                self.request()
            self.file_id = 91
            self.status = 302
            with self.assertRaises(CanvasControlFault):
                self.request(ticket='f'*32)
        self.assertEqual(len(self.requests), 2)


class FileMetadataPackagingTests(unittest.TestCase):
    def test_only_explicit_file_scope_adds_the_optional_payload(self):
        with tempfile.TemporaryDirectory(prefix='imperium-file-metadata-release-') as folder:
            root = Path(folder).resolve()
            for label, scopes, expected in (
                ('plain', ('url:GET|/api/v1/courses/:id',), False),
                ('metadata', ('url:GET|/api/v1/courses/:id', SYLLABUS_FILE_SCOPE), True)):
                client = CanvasPublicClient('https://school.example.test','42',
                    'https://publisher.example.test/oauth/canvas', scopes)
                result = build_source_release(root/label,root/(label+'-config'),'https://school.example.test',
                                              canvas_client=client)
                self.assertEqual('imperium/canvas_syllabus_file.py' in result['payload_sha256'], expected)
                self.assertEqual(len(result['payload_sha256']), 107+expected)

from imperium.canvas_syllabus_file import syllabus_file_metadata, syllabus_file_references
from imperium.canvas_connection_setup import CanvasAuthFault, CanvasPublicAuthorization
from imperium.canvas_read import CanvasReadFault, _path
from imperium.canvas_read_process import CanvasProcessTransport, _request
from urllib.parse import parse_qs, urlencode, urlsplit
from unittest.mock import patch
import sys
import subprocess

class SyllabusFileTests(unittest.TestCase):
    def setUp(self):
        self.client = CanvasPublicClient('https://school.example.test', '42',
            'https://publisher.example.test/oauth/canvas', ('url:GET|/api/v1/courses/:id',))

    def parse(self, body, **fields):
        course = dict(id=82, syllabus_body=body, **fields)
        return syllabus_file_references(json.dumps(course).encode(), client=self.client, course_id='82')

    def test_reference_only_returns_the_fixed_course_metadata_route(self):
        result = self.parse('<p><a href="/courses/82/files/125/download">Syllabus.pdf</a></p>')
        self.assertEqual(result['references'],
                         [dict(file_id='125', metadata_route='/api/v1/courses/82/files/125')])
        for field in ('membership_verified','bytes_admitted','recipient_verified'):
            self.assertIs(result[field], False)

    def test_wrong_origin_course_alias_and_credential_links_are_omitted(self):
        paths = ('https://other.example.test/courses/82/files/125',
                 '/courses/83/files/125', '/courses/82/files/0125',
                 '/courses/82/files/125/download?verifier=synthetic',
                 '//other.example.test/courses/82/files/125',
                 '/courses/82/files/%31%32%35',
                 'javascript:alert(1)', 'https:/courses/82/files/125', 'https://[bad]/courses/82/files/125')
        for path in paths:
            with self.subTest(path=path):
                result = self.parse('<a href="'+path+'">Reference</a>')
                self.assertEqual(result['references'], [])
                self.assertEqual(result['omitted_links'], 1)

    def test_presentation_queries_are_discarded_instead_of_becoming_download_authority(self):
        for query in ('wrap=1', 'download_frd=1'):
            with self.subTest(query=query):
                result = self.parse('<a href="/courses/82/files/125/download?'+query+'">Syllabus</a>')
                self.assertEqual(result['references'][0]['metadata_route'], '/api/v1/courses/82/files/125')
                self.assertIs(result['bytes_admitted'], False)
                self.assertNotIn(query, repr(result))

    def test_hidden_duplicate_and_cross_course_links_do_not_gain_authority(self):
        result = self.parse('<template><a href="/courses/82/files/1">Hidden</a></template>'
                            '<a href="/courses/82/files/2" href="/courses/82/files/3">Duplicate</a>'
                            '<a href="https://school.example.test/courses/82/files/4">Visible</a>')
        self.assertEqual([row['file_id'] for row in result['references']], ['4'])
        self.assertEqual(result['omitted_links'], 1)

    def test_mismatched_suppressed_element_does_not_surface_its_links(self):
        result = self.parse('<template></style><a href="/courses/82/files/1">Hidden</a></template>'
                            '<a href="/courses/82/files/2">Source reference</a>')
        self.assertEqual([row['file_id'] for row in result['references']], ['2'])

    def test_link_count_and_duplicate_identity_are_bounded(self):
        body = ''.join('<a href="/courses/82/files/'+str(identity)+'">File</a>' for identity in range(1,11))
        result = self.parse(body+'<a href="/courses/82/files/1">Again</a>')
        self.assertEqual(len(result['references']), 8)
        self.assertEqual(result['omitted_links'], 2)

    def test_resource_identity_must_match_before_html_is_considered(self):
        with self.assertRaises(ValueError):
            syllabus_file_references(json.dumps(dict(id=83, syllabus_body='text')).encode(),
                                     client=self.client, course_id='82')

    def test_metadata_hides_signed_urls_and_distinguishes_locked_from_unknown(self):
        metadata = dict(id=125, display_name='Syllabus.pdf', size=1024, **{'content-type':'application/pdf'},
                        url='https://storage.example.test/fixture.pdf?Signature=synthetic-secret',
                        locked_for_user=False, hidden_for_user=False)

        def project(**fields):
            return syllabus_file_metadata(json.dumps(dict(metadata, **fields)).encode(),
                                          client=self.client, course_id='82', file_id='125')

        view = project()
        self.assertEqual(view['access'], 'reported-available')
        self.assertEqual(view['destination'], dict(kind='other-host', host='storage.example.test'))
        self.assertNotIn('synthetic-secret', repr(view))
        self.assertIs(view['pdf_bytes_verified'], False)
        self.assertIs(view['bytes_admitted'], False)
        self.assertEqual(project(locked_for_user=True)['access'], 'blocked')
        self.assertEqual(project(hidden_for_user=None)['access'], 'unknown')
        self.assertEqual(project(url='https://storage.example.test:invalid/file')['destination']['kind'], 'unavailable')
        self.assertEqual(project(url='https://SCHOOL.example.test:443/file')['destination']['kind'], 'same-origin')

    def test_mismatched_id_and_invalid_sizes_cannot_supply_metadata(self):
        metadata = dict(id=126, display_name='Syllabus.pdf', size=10, **{'content-type':'application/pdf'})
        with self.assertRaises(ValueError):
            syllabus_file_metadata(json.dumps(metadata).encode(), client=self.client, course_id='82', file_id='125')
        metadata['id'] = 125
        for value in (True, -1, '10'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                syllabus_file_metadata(json.dumps(dict(metadata, size=value)).encode(),
                                      client=self.client, course_id='82', file_id='125')



SCOPE = 'url:GET|/api/v1/courses/:course_id/files/:id'


class MetadataTests(unittest.TestCase):
    def setUp(self):
        self.client = CanvasPublicClient('https://school.example.test', '42',
            'https://publisher.example.test/oauth/canvas', (SCOPE,))
        def exchange(*args, **kwargs):
            return json.dumps(dict(access_token='synthetic-access', refresh_token='synthetic-refresh',
                token_type='Bearer', expires_in=60, user=dict(id=125, name='Fixture'))).encode()
        self.authorization = CanvasPublicAuthorization(self.client, exchange)
        self.addCleanup(self.authorization.close)
        started = self.authorization.begin(expected_generation=0, human_confirmed=True)
        state = parse_qs(urlsplit(started['authorization_url']).query)['state'][0]
        self.account = self.authorization.complete(self.client.callback+'?'+urlencode(dict(code='fixture',state=state)))
        self.granted = True
        self.requests = []
        self.admissions = []
        self.result = (200, 'application/json', None, json.dumps(dict(id=91, display_name='Syllabus.pdf',
            size=1024, **{'content-type':'application/pdf'}, locked_for_user=False, hidden_for_user=False,
            url='https://storage.example.test/test?signature=synthetic')).encode())

    def admitted(self, *binding):
        self.admissions.append(binding)
        return self.granted

    def transport(self, origin, path, access, timeout):
        self.requests.append((origin, path))
        return self.result

    def read(self):
        binding = {key:self.account[key] for key in ('connection_id','generation','user_id')}
        return self.authorization.read_course_file_metadata('82','91', **binding,
            admitted=self.admitted, _transport=self.transport)

    def test_explicit_route_account_purpose_and_no_file_bytes(self):
        view = self.read()
        self.assertEqual(self.requests, [('https://school.example.test','/api/v1/courses/82/files/91')])
        self.assertTrue(all(row[-3:] == (SCOPE, '/api/v1/courses/82/files/91',
                                       'local-syllabus-file-metadata') for row in self.admissions))
        self.assertIs(view['bytes_admitted'], False)
        self.assertNotIn('signature=', repr(view))

    def test_revocation_and_redirect_prevent_publication(self):
        self.granted = False
        with self.assertRaises(CanvasAuthFault):
            self.read()
        self.assertEqual(self.requests, [])
        self.granted = True
        self.result = (302, 'application/json', None, b'{}')
        with self.assertRaises(CanvasAuthFault):
            self.read()
        self.assertEqual(len(self.requests), 1)

    def test_real_owned_worker_handles_only_the_metadata_path_and_redacts_its_url(self):
        with tempfile.TemporaryDirectory(prefix='imperium-course-file-worker-') as temp:
            script = Path(temp)/'worker.py'
            code = ("import sys\n"
                    "sys.path.insert(0,"+repr(str(Path(__file__).resolve().parents[1]))+")\n"
                    "from imperium.canvas_read_process import worker_main\n"
                    "def get(origin,path,token,timeout):\n"
                    " assert origin=='https://school.example.test'\n"
                    " assert path=='/api/v1/courses/82/files/91'\n"
                    " return "+repr(self.result)+"\n"
                    "raise SystemExit(worker_main(_get=get))\n")
            script.write_text(code)
            children, commands = [], []

            def spawn(command, **options):
                commands.append(command)
                self.assertEqual(options['env'], {})
                process = subprocess.Popen([sys.executable, '-I', '-S', '-B', str(script)], **options)
                children.append(process)
                return process

            with patch('imperium.canvas_read_process.CanvasProcessTransport',
                       side_effect=lambda: CanvasProcessTransport(_popen=spawn)):
                binding = {key:self.account[key] for key in ('connection_id','generation','user_id')}
                view = self.authorization.read_course_file_metadata('82', '91', **binding, admitted=self.admitted)
            self.assertEqual(view['file_id'], '91')
            self.assertNotIn('synthetic-access', repr(commands))
            self.assertNotIn('signature=', repr(view))
            self.assertEqual(len(children), 1)
            self.assertEqual(children[0].returncode, 0)
            self.assertTrue(children[0].stdin.closed)
            self.assertTrue(children[0].stdout.closed)

    def test_resource_substitution_cannot_publish_a_different_file(self):
        original = json.loads(self.result[3])
        original['id'] = 92
        self.result = self.result[:3] + (json.dumps(original).encode(),)
        with self.assertRaises(CanvasAuthFault):
            self.read()
        self.assertEqual(len(self.requests), 1)

    def test_file_scope_is_not_inherited_from_course_or_syllabus_access(self):
        client = CanvasPublicClient(self.client.origin, '42', self.client.callback,
                                   ('url:GET|/api/v1/courses/:id',))
        authorization = CanvasPublicAuthorization(client, self.authorization._exchange)
        self.addCleanup(authorization.close)
        began = authorization.begin(expected_generation=0, human_confirmed=True)
        state = parse_qs(urlsplit(began['authorization_url']).query)['state'][0]
        account = authorization.complete(client.callback+'?'+urlencode(dict(code='fixture', state=state)))
        with self.assertRaises(CanvasAuthFault):
            authorization.read_course_file_metadata('82', '91',
                **{key:account[key] for key in ('generation','connection_id','user_id')},
                admitted=self.admitted, _transport=self.transport)
        self.assertEqual(self.requests, [])

    def test_revocation_at_credential_checkpoint_prevents_transport(self):
        count = 0

        def admission(*binding):
            nonlocal count
            count += 1
            return count < 2

        self.admitted = admission
        with self.assertRaises(CanvasAuthFault):
            self.read()
        self.assertGreaterEqual(count, 2)
        self.assertEqual(self.requests, [])

    def test_worker_whitelist_requires_exact_course_file_path(self):
        valid = _path('course-file-metadata','82', file_id='91')
        self.assertEqual(_request(self.client.origin, valid, 'fixture', 2)['path'], valid)
        for path in (valid+'/download', valid+'?download=1', '/api/v1/files/91', valid.replace('/91','/091')):
            with self.subTest(path=path), self.assertRaises((ValueError,CanvasReadFault)):
                _request(self.client.origin, path, 'fixture', 2)

    def test_disconnect_during_response_discards_metadata(self):
        def response(origin, path, access, timeout):
            self.authorization.disconnect(expected_generation=self.account['generation'])
            return self.result
        self.transport = response
        with self.assertRaises(CanvasAuthFault):
            self.read()


