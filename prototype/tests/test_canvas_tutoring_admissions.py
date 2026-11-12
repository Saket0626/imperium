"""Durable admission ledger with ephemeral issuance and synthetic provider data."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from urllib.parse import parse_qs, urlencode, urlsplit

from imperium.broker import Broker, Rejected, database
from imperium.canvas_account_sources import CanvasTutoringAdmissions
from imperium.canvas_connection_setup import CanvasPublicAuthorization, CanvasPublicClient
from tools.state_canvas_history import require_canvas_history
from tools.state_schema import schema_digest


class CanvasTutoringAdmissionsTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.broker = Broker(Path(temporary.name)/'state')
        client = CanvasPublicClient('https://school.example.test', '1234',
                                    'https://publisher.example.test/canvas/oauth',
                                    ('url:GET|/api/v1/courses/:course_id/assignments/:id',))
        token = json.dumps(dict(access_token='ACCESS_SYNTHETIC', refresh_token='REFRESH_SYNTHETIC',
                                token_type='Bearer', expires_in=60, user={'id': 42})).encode()
        self.auth = CanvasPublicAuthorization(client, lambda *args, **kwargs: token)
        self.addCleanup(self.auth.close)
        url = self.auth.begin(expected_generation=0, human_confirmed=True)['authorization_url']
        state = parse_qs(urlsplit(url).query)['state'][0]
        self.connected = self.auth.complete(client.callback+'?'+urlencode(dict(state=state, code='synthetic')))
        self.admission = CanvasTutoringAdmissions(self.broker, self.auth)
        self.calls = 0

    def issue(self, **overrides):
        fields = dict(expected_connection=self.connected['connection_id'], expected_generation=1,
                      confirm_local_tutoring=True, confirm_admission_record=True)
        fields.update(overrides)
        return self.admission.issue(82, 11, **fields)['grant_id']

    def transport(self, origin, path, token, timeout):
        self.calls += 1
        self.assertEqual(path, '/api/v1/courses/82/assignments/11')
        body = json.dumps(dict(id=11, course_id=82, name='Homework',
                               description='<p>PRIVATE_SYNTHETIC_INSTRUCTIONS</p>')).encode()
        return 200, 'application/json', None, body

    def test_separate_confirmation_and_exact_connection_required(self):
        for kwargs in ({'confirm_admission_record':False}, {'confirm_local_tutoring':False},
                       {'expected_connection':'other'}, {'expected_generation':0}):
            with self.subTest(kwargs=kwargs), self.assertRaises(Rejected):
                self.issue(**kwargs)
        with database(self.broker.task_path) as db:
            self.assertEqual(db.execute('SELECT count(*) FROM canvas_api_permits').fetchone()[0], 0)
        self.assertEqual(self.calls, 0)

    def test_attempt_is_durable_but_content_and_credential_are_not(self):
        grant = self.issue()
        result = self.admission.read(grant, _transport=self.transport)
        self.assertEqual(result['text'], 'PRIVATE_SYNTHETIC_INSTRUCTIONS')
        with self.assertRaises(Rejected):
            self.admission.read(grant, _transport=self.transport)
        with closing(sqlite3.connect(self.broker.task_path)) as db:
            db.execute('PRAGMA query_only=ON')
            db.execute('BEGIN')
            self.assertEqual(db.execute('SELECT count(*) FROM sources').fetchone()[0], 0)
            record = db.execute('SELECT requests FROM canvas_api_permits').fetchone()[0]
            self.assertEqual(json.loads(record)['attempt'], result['admission']['attempt'])
            self.assertNotIn('PRIVATE_SYNTHETIC', record)
            self.assertNotIn('ACCESS_SYNTHETIC', record)
            self.assertEqual(require_canvas_history(db, schema_digest(db))['permit_count'], 1)
        self.assertEqual(self.calls, 1)

    def test_restart_and_changed_persisted_scope_do_not_restore_authority(self):
        grant = self.issue()
        reopened = CanvasTutoringAdmissions(self.broker, self.auth)
        with self.assertRaises(Rejected):
            reopened.read(grant, _transport=self.transport)
        with database(self.broker.task_path) as db:
            raw = db.execute('SELECT requests FROM canvas_api_permits').fetchone()[0]
            db.execute('UPDATE canvas_api_permits SET requests=?', (json.dumps(dict(json.loads(raw), assignment_id='12')),))
        with self.assertRaises(Rejected):
            self.admission.read(grant, _transport=self.transport)
        self.assertEqual(self.calls, 0)

    def test_withdrawal_during_read_discards_text_and_spends_ticket(self):
        grant = self.issue()
        def withdraw(*args):
            self.broker.revoke(grant)
            return self.transport(*args)
        with self.assertRaises(Rejected):
            self.admission.read(grant, _transport=withdraw)
        with self.assertRaises(Rejected):
            self.admission.read(grant, _transport=self.transport)
        self.assertEqual(self.calls, 1)
