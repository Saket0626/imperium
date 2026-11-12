"""Exercise the retained planning policy using independently built disposable stores."""
import fcntl
import hashlib
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from uuid import uuid4

from imperium import native_setup, source_release
from imperium.broker import Broker
from imperium.reviewed_obligations import ReviewedObligations
from imperium.runtime import RuntimeFault
from imperium.selected_uploads import SelectedUploads
from tests.test_local_work_exclusion_peer import HUMAN
from tools.owned_runtime import OwnedRuntime
from tools.owned_state import StateLease, inspect_state
from tools.state_compatibility import CATALOG_PROFILE
from tools.state_preflight import hold_reviewed_planning_pair
from tools.state_reviewed_planning import require_reviewed_planning_pair
from tools.state_schema import PROFILE, schema_digest


class ReviewedPlanningPolicyTests(unittest.TestCase):
    def make_profile(self, root, quote, *, revoked=False, started_schema=False):
        broker = Broker(root)
        if started_schema:
            for kind in ('calendar', 'message', 'canvas', 'canvas-courses', 'canvas-roster'):
                SelectedUploads(broker, kind)
        saved = SelectedUploads(broker, 'text').admit(str(uuid4()), 'synthetic.txt', [quote], True, True)
        source = broker.source_snapshot(saved['source_id'])
        citation = dict(source_id=source.source_id, revision=source.revision, sha256=source.sha256,
                        grant_generation=source.generation, start=0, end=len(quote), offset_basis='utf8-bytes')
        review = ReviewedObligations(broker)
        identity = str(uuid4())
        review.admit(identity, citation, quote, dict(HUMAN, role='response-awaited',
                     time_form='unresolved', minutes=None, earliest=None, deadline=None))
        binding = (identity, source.sha256, source.generation, source.store_epoch)
        review.set_followup(*binding, '2031-07-15', 'America/Chicago', human_confirmed=True)
        review.save_decision(*binding, dict(date='2031-07-14', title='Synthetic decision',
                             options=['A', 'B'], selected=0, rationale='Synthetic rationale'),
                             human_confirmed=True)
        if revoked:
            broker.revoke(source.grant_id)
        pair = (sqlite3.connect(broker.task_path), sqlite3.connect(broker.provider_path))
        for db in pair:
            self.addCleanup(db.close)
        return pair

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        schemas = []
        for started in (False, True):
            reference = self.make_profile(self.root / ('reference-' + str(started)), 'Reference material',
                                          started_schema=started)
            self.freeze(reference)
            schemas.append(schema_digest(reference[0]))
        self.inputs = 'a' * 64
        self.catalog = json.dumps(dict(profile=CATALOG_PROFILE, schema_profile=PROFILE,
                                  inputs_sha256=self.inputs, tasks=sorted(set(schemas)),
                                  provider=schema_digest(reference[1])), sort_keys=True).encode()
        self.pin = hashlib.sha256(self.catalog).hexdigest()

    @staticmethod
    def freeze(pair):
        for db in pair:
            db.commit()
            db.execute('PRAGMA query_only=ON')
            db.execute('BEGIN')

    def check(self, pair):
        self.freeze(pair)
        return require_reviewed_planning_pair(*pair, self.catalog, self.pin, self.inputs)

    def test_selected_review_reminder_and_decision_pass_read_only(self):
        for revoked in (False, True):
            with self.subTest(revoked=revoked):
                pair = self.make_profile(self.root / str(revoked), 'Synthetic candidate', revoked=revoked)
                result = self.check(pair)
                self.assertEqual((result['reviewed_count'], result['reminder_count'],
                                  result['decision_count'], result['selected_source_count']), (1, 1, 1, 1))
                self.assertFalse(result['consent_renewed'])
                self.assertFalse(result['ready_to_start'])
                self.assertNotIn('Synthetic candidate', repr(result))
                for db in pair:
                    self.assertEqual(db.total_changes, 0)
                    self.assertTrue(db.in_transaction)

    def test_refuses_inconsistent_or_unrelated_population_under_same_pin(self):
        for index, (store, sql) in enumerate((
                (0, "UPDATE meta SET value='1' WHERE key='recovery_required'"),
                (0, "UPDATE grants SET capability='source-fixture'"),
                (0, "DELETE FROM grants"),
                (0, "INSERT INTO grants VALUES('extra',1,1,'source-fixture')"),
                (0, "UPDATE reviewed_followups SET day='2031-02-30'"),
                (1, "INSERT INTO effects VALUES('op','h','historical-receipt')"))):
            with self.subTest(sql=sql):
                pair = self.make_profile(self.root / str(index), 'Synthetic candidate')
                pair[store].execute(sql)
                changes = [db.total_changes for db in pair]
                with self.assertRaisesRegex(RuntimeFault, 'state-reviewed-planning-unavailable'):
                    self.check(pair)
                self.assertEqual([db.total_changes for db in pair], changes)

    def test_refuses_unlisted_schema(self):
        pair = self.make_profile(self.root / 'extra-table', 'Synthetic candidate')
        pair[0].execute('CREATE TABLE unexpected(value TEXT)')
        with self.assertRaisesRegex(RuntimeFault, 'state-reviewed-planning-unavailable'):
            self.check(pair)

    def test_closed_preflight_holds_broker_lock_and_preserves_files(self):
        path = self.root / 'closed-candidate'
        lease = StateLease(path, 'b' * 64)
        lease.create()
        self.addCleanup(lease.close)
        pair = self.make_profile(path, 'Closed synthetic candidate')
        for db in pair:
            db.close()

        lease.close()
        release = 'b' * 64
        lease = StateLease(path, release)
        lease.adopt(inspect_state(path, release))
        self.addCleanup(lease.close)
        before = {file.name: file.read_bytes() for file in path.iterdir()}
        with (path / 'broker.lock').open('rb') as peer:
            fcntl.flock(peer, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with self.assertRaisesRegex(RuntimeFault, 'state-preflight-unavailable'):
                with hold_reviewed_planning_pair(lease, self.catalog, self.pin, self.inputs):
                    self.fail('busy broker allowed inspection')
            fcntl.flock(peer, fcntl.LOCK_UN)
            with hold_reviewed_planning_pair(lease, self.catalog, self.pin, self.inputs) as packet:
                self.assertEqual(packet['reviewed_planning_policy']['reminder_count'], 1)
                self.assertFalse(packet['ready_to_start'])
                self.assertEqual(packet['phase'], 'clean')
                with self.assertRaises(BlockingIOError):
                    fcntl.flock(peer, fcntl.LOCK_EX | fcntl.LOCK_NB)
            fcntl.flock(peer, fcntl.LOCK_EX | fcntl.LOCK_NB)
        for catalog_pin, inputs_pin in (('0' * 64, self.inputs), (self.pin, '0' * 64)):
            with self.assertRaisesRegex(RuntimeFault, 'state-preflight-unavailable'):
                with hold_reviewed_planning_pair(lease, self.catalog, catalog_pin, inputs_pin):
                    self.fail('wrong build pins allowed inspection')
        self.assertEqual({file.name: file.read_bytes() for file in path.iterdir()}, before)

    def inspect_over_pipe(self, release, record_sha, state):
        import select
        import socket
        import threading

        from tools.runtime_control import serve

        runtime = OwnedRuntime(release, record_sha, state)
        self.addCleanup(runtime.close)
        caller, server = socket.socketpair()
        with caller, server, server.makefile('rb') as source, server.makefile('wb') as sink, caller.makefile('rb') as replies:
            worker = threading.Thread(target=serve, args=(runtime, source, sink), daemon=True)
            worker.start()
            try:
                self.assertTrue(select.select([caller], [], [], 5)[0])
                self.assertEqual(json.loads(replies.readline())['id'], 0)
                caller.sendall(b'{"id":1,"command":"inspect-reviewed-planning"}\n')
                self.assertTrue(select.select([caller], [], [], 5)[0])
                return json.loads(replies.readline())
            finally:
                caller.shutdown(socket.SHUT_WR)
                worker.join(5)
                self.assertFalse(worker.is_alive())

    def check_packaged_inspection(self, app, build, expected):
        import select
        import subprocess

        command = ['/usr/bin/python3', '-I', '-S', '-B', str(app / 'Contents/Resources/bootstrap.py'),
                   build['review_sha256'], build['completion_sha256']]
        with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              cwd='/', env={}) as child:
            try:
                self.assertTrue(select.select([child.stdout], [], [], 5)[0])
                self.assertEqual(json.loads(child.stdout.readline())['id'], 0)
                child.stdin.write(b'{"id":1,"command":"inspect-reviewed-planning"}\n')
                child.stdin.flush()
                self.assertTrue(select.select([child.stdout], [], [], 5)[0])
                self.assertEqual(json.loads(child.stdout.readline())['inspection'], expected)
                ack = dict(profile='owned-reviewed-planning-adoption-v1', inspection=expected,
                           acknowledge_reviewed_planning_reopen=True, acknowledge_no_consent=True)
                request = dict(id=2, command='adopt-reviewed-planning', acknowledgement=ack)
                child.stdin.write(b'@planrw ' + json.dumps(request).encode() + b'\n')
                child.stdin.flush()
                self.assertTrue(select.select([child.stdout], [], [], 8)[0])
                adopted = json.loads(child.stdout.readline())
                self.assertEqual(adopted['profile'], 'owned-reviewed-planning-reopen-response-v1')
                self.assertTrue(adopted['ok'], adopted)
                self.assertEqual(adopted['status']['phase'], 'running-reported')
                child.stdin.write(b'{"id":3,"command":"stop"}\n')
                child.stdin.flush()
                self.assertTrue(select.select([child.stdout], [], [], 5)[0])
                self.assertEqual(json.loads(child.stdout.readline())['status']['phase'], 'stopped')
                _, errors = child.communicate(timeout=5)
                self.assertEqual(child.returncode, 0, errors)
            finally:
                if child.poll() is None:
                    child.kill()

    def check_adopted_planning(self, release, record_sha, state):
        from contextlib import closing
        import http.client
        import re
        from urllib.parse import urlsplit
        from unittest.mock import patch

        runtime = OwnedRuntime(release, record_sha, state, sms_enabled=True, sms_pilot_sha256='f' * 64,
                               sms_socket_factory=lambda _: self.fail('SMS attached'))
        self.addCleanup(runtime.close)
        inspection = runtime.inspect_reviewed_planning()
        ack = dict(profile='owned-reviewed-planning-adoption-v1', inspection=inspection,
                   acknowledge_reviewed_planning_reopen=True, acknowledge_no_consent=True)
        with patch('tools.owned_runtime.subprocess.Popen') as spawn:
            for invalid in (dict(ack, acknowledge_no_consent=False),
                            dict(ack, inspection=dict(inspection, inspection_sha256='0' * 64))):
                with self.assertRaisesRegex(RuntimeFault, 'owned-runtime-reviewed-planning-adoption-unavailable'):
                    runtime.adopt_reviewed_planning(invalid)
            spawn.assert_not_called()
        self.assertEqual(inspect_state(state, record_sha)['phase'], 'clean')
        result = runtime.adopt_reviewed_planning(ack)
        child = runtime._child
        try:
            self.assertEqual(result['phase'], 'running-reported')
            self.assertIsNone(runtime._canvas_channel)
            endpoint = urlsplit(result['url'])
            connection = http.client.HTTPConnection(endpoint.hostname, endpoint.port, timeout=3)
            try:
                connection.request('GET', '/')
                page = connection.getresponse().read().decode()
                token = re.search(r'<meta name="imperium-session" content="([^"]+)"', page)[1]
                with closing(sqlite3.connect(state / 'tasks.sqlite3')) as db:
                    identity, = db.execute('SELECT id FROM reviewed_obligations').fetchone()
                connection.request('POST', '/api', json.dumps(dict(cmd='review-read', ids=[identity])),
                                   {'Content-Type': 'application/json', 'X-Imperium-Session': token,
                                    'Origin': result['url'].rstrip('/'), 'Sec-Fetch-Site': 'same-origin'})
                reply = connection.getresponse()
                self.assertEqual(reply.status, 200)
                row, = json.loads(reply.read())['rows']
                self.assertEqual(row['followup_reminder'], dict(day='2031-07-15', zone='America/Chicago'))
            finally:
                connection.close()
        finally:
            self.assertEqual(runtime.stop()['phase'], 'stopped')
            self.assertIsNotNone(child.returncode)
        try:
            restarted = runtime.start()
            self.assertEqual(restarted['phase'], 'running-reported')
            self.assertIsNone(runtime._canvas_channel)
            self.assertIsNot(runtime._child, child)
        finally:
            runtime.close()
        self.assertEqual(inspect_state(state, record_sha)['phase'], 'clean')

    def test_owned_controller_inspects_exact_release_catalog_without_launch(self):
        from unittest.mock import patch

        origin = 'https://example.instructure.com'
        public_key = native_setup.new_public_key()
        config = self.root / 'config'
        reference = source_release.build_source_release(self.root / 'reference-release', config, origin, public_key)
        inputs = source_release.reviewed_planning_inputs(reference['payload_sha256'])
        catalog = json.dumps(dict(json.loads(self.catalog), inputs_sha256=inputs), sort_keys=True).encode()
        wrong = self.root / 'wrong-release'
        with self.assertRaisesRegex(RuntimeFault, 'reviewed-planning-release-catalog'):
            source_release.build_source_release(wrong, config, origin, public_key,
                                                reviewed_planning_catalog=self.catalog)
        self.assertFalse(wrong.exists())
        release = self.root / 'release'
        state = self.root / 'state'
        source_release.build_source_release(release, config, origin, public_key, reviewed_planning_catalog=catalog)
        record_sha = hashlib.sha256((release / 'release.json').read_bytes()).hexdigest()
        from tools import build_native_shell
        files = build_native_shell.SOURCE_FILES + build_native_shell.REVIEWED_PLANNING_FILES
        test_pins = {name: hashlib.sha256((build_native_shell.ROOT / name).read_bytes()).hexdigest()
                     for name in files}
        app = self.root / 'Planning.app'
        build = build_native_shell.build(app, release, record_sha, state, test_pins, reviewed_planning=True)
        lease = StateLease(state, record_sha)
        lease.create()
        try:
            for db in self.make_profile(state, 'Synthetic inspected candidate'):
                db.close()
        finally:
            lease.close()

        controller = OwnedRuntime(release, record_sha, state)
        self.addCleanup(controller.close)
        expected = controller.inspect_reviewed_planning()
        self.check_packaged_inspection(app, build, expected)
        with patch('tools.owned_runtime.subprocess.Popen') as spawn:
            packet = controller.inspect_reviewed_planning()
            self.assertEqual(packet['profile'], 'owned-reviewed-planning-inspection-v1')
            self.assertEqual(packet['reviewed_planning_policy']['decision_count'], 1)
            self.assertFalse(packet['consent_renewed'])
            self.assertFalse(packet['ready_to_start'])
            self.assertEqual(self.inspect_over_pipe(release, record_sha, state),
                             dict(profile='owned-reviewed-planning-inspection-response-v1',
                                  id=1, ok=True, inspection=packet, reason=None))
            (release / source_release.REVIEWED_PLANNING_CATALOG).write_bytes(catalog + b' ')
            with patch('tools.owned_state.inspect_state') as inspect:
                with self.assertRaisesRegex(RuntimeFault, 'owned-runtime-inspection-unavailable'):
                    controller.inspect_reviewed_planning()
                self.assertEqual(self.inspect_over_pipe(release, record_sha, state),
                                 dict(profile='owned-reviewed-planning-inspection-response-v1',
                                      id=1, ok=False, inspection=None, reason='inspection-unavailable'))
                inspect.assert_not_called()
            spawn.assert_not_called()
        self.assertEqual(inspect_state(state, record_sha)['phase'], 'clean')
        (release / source_release.REVIEWED_PLANNING_CATALOG).write_bytes(catalog)
        self.check_adopted_planning(release, record_sha, state)
