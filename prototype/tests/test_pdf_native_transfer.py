"""Real native SCM_RIGHTS offer and frame exchange; PDFKit is a local test seam."""
import array
import errno
import hashlib
import json
import select
import socket
import struct
import subprocess
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path

from imperium.native_web import CanvasControlFault, CanvasPDFLeaseReceiver
from tests.test_canvas_pdf_channel import CLIENT, EPOCH, approval

ROOT = Path(__file__).resolve().parents[1]


class NativePDFTransferTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.probe = Path(folder.name) / 'native-pdf-transfer'
        command = ['/usr/bin/clang', '-fobjc-arc', '-fblocks', '-Wall', '-Wextra', '-Werror',
                   '-Wno-unused-parameter', '-Wno-deprecated-declarations',
                   '-I', str(ROOT / 'native_app'), '-framework', 'Foundation',
                   '-framework', 'PDFKit', '-framework', 'Security']
        paths = ['evidence/PDFTextTransferProbe.m', 'native_app/PDFTextTransfer.m',
                 'native_app/PDFTextClient.m', 'native_app/PDFTextPackage.m', 'native_app/PDFTextCore.m']
        subprocess.run(command + [str(ROOT / path) for path in paths] + ['-o', str(cls.probe)],
                       check=True, capture_output=True, timeout=20)
        cls.source = (ROOT / 'evidence/canvas-pdf-parser-synthetic.pdf').read_bytes()

    @contextmanager
    def launch(self, mode):
        owner, mailbox = socket.socketpair(socket.AF_UNIX, socket.SOCK_DGRAM)
        with owner, mailbox, subprocess.Popen([str(self.probe), str(owner.fileno()), mode],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, pass_fds=(owner.fileno(),), env={}, cwd='/') as child:
            owner.close()
            try:
                yield mailbox, child
            finally:
                if child.poll() is None:
                    child.kill()
                    child.wait(timeout=3)

    def outcome(self, child):
        output, error = child.communicate(timeout=4)
        self.assertEqual(child.returncode, 0, error)
        return json.loads(output)

    def test_native_bootstrap_rights_are_received_in_exact_roles(self):
        from native_app.bootstrap import adopt_owner_channels
        pairs=[socket.socketpair(socket.AF_UNIX,socket.SOCK_DGRAM) for _ in range(3)]
        try:
            (sender,receiver),(storage,storage_peer),(pdf,pdf_peer)=pairs
            fds=(sender.fileno(),storage_peer.fileno(),pdf_peer.fileno())
            result=subprocess.run([str(self.probe),str(fds[0]),'bootstrap',str(fds[1]),str(fds[2])],
                                  capture_output=True,pass_fds=fds,env={},cwd='/',timeout=3,check=True)
            self.assertTrue(json.loads(result.stdout)['offered'])
            a,b=adopt_owner_channels(receiver)
            # The native shell keeps these originals until controller status
            # proves both descriptors were adopted, then releases the copies.
            storage_peer.close();pdf_peer.close()
            receiver.close();sender.close()
            with a,b:
                self.assertFalse(a.get_inheritable() or b.get_inheritable())
                a.settimeout(1);b.settimeout(1)
                storage.send(b'fixture-storage');pdf.send(b'fixture-pdf')
                self.assertEqual(a.recv(32),b'fixture-storage')
                self.assertEqual(b.recv(32),b'fixture-pdf')
        finally:
            for pair in pairs:
                for channel in pair:channel.close()

    def test_native_offer_backend_stream_and_actual_pdfkit(self):
        with self.launch('success') as (mailbox, child):
            receiver = CanvasPDFLeaseReceiver(mailbox, EPOCH, CLIENT)
            try:
                with receiver.acquire(approval(), lambda *_: True) as channel:
                    result = channel.extract(self.source)
            finally:
                receiver.close()
            self.assertEqual(result['content_sha256'], hashlib.sha256(self.source).hexdigest())
            self.assertIn('Professor', ' '.join(page['text'] for page in result['pages']))
            self.assertFalse(result['recipient_verified'])
            self.assertEqual(self.outcome(child), dict(accepted=True, offered=True, calls=1, cancellations=0))

    def test_native_unread_offer_times_out_without_poisoning_fresh_exchange(self):
        with self.launch('canceled-then-fresh') as (mailbox, child):
            receiver = CanvasPDFLeaseReceiver(mailbox, EPOCH, CLIENT)
            try:
                self.assertTrue(select.select([mailbox], [], [], 2)[0])
                with self.assertRaises(CanvasControlFault):
                    with receiver.acquire(approval(), lambda *_: False):
                        self.fail('A canceled offer must never reach PDFKit')
                with receiver.acquire(approval(2), lambda *_: True) as channel:
                    result = channel.extract(self.source)
            finally:
                receiver.close()
            self.assertEqual(result['content_sha256'], hashlib.sha256(self.source).hexdigest())
            self.assertEqual(self.outcome(child), dict(accepted=True, offered=True, calls=1, cancellations=0))

    def test_current_approval_is_required_even_to_offer(self):
        with self.launch('no-grant') as (mailbox, child):
            self.assertEqual(self.outcome(child), dict(accepted=False, offered=False, calls=0, cancellations=0))
            self.assert_mailbox_empty(mailbox)

    def test_retirement_and_timeout_discard_results(self):
        for mode in ('retire', 'timeout'):
            with self.subTest(mode=mode), self.launch(mode) as (mailbox, child):
                receiver = CanvasPDFLeaseReceiver(mailbox, EPOCH, CLIENT)
                try:
                    with receiver.acquire(approval(), lambda *_: True) as channel:
                        with self.assertRaises(CanvasControlFault):
                            channel.extract(self.source)
                finally:
                    receiver.close()
                observed = self.outcome(child)
                self.assertEqual(observed, dict(accepted=False, offered=True, calls=1, cancellations=1))

    def assert_mailbox_empty(self, mailbox):
        # Darwin may report EOF readiness after the owner process closes.
        if select.select([mailbox], [], [], 0)[0]:
            try:
                raw, ancillary, _, _ = mailbox.recvmsg(2048, socket.CMSG_SPACE(4))
            except ConnectionResetError as error:
                self.assertEqual(error.errno, errno.ECONNRESET)
                return
            self.assertEqual(raw, b'')
            self.assertEqual(ancillary, [])

    def test_unprovisioned_package_does_not_offer_or_parse(self):
        with self.launch('unprovisioned') as (mailbox, child):
            self.assertEqual(self.outcome(child), dict(accepted=False, offered=False, calls=0, cancellations=0))
            self.assert_mailbox_empty(mailbox)

    def test_native_refuses_noncanonical_foreign_and_extra_input_before_pdfkit(self):
        for case in ('duplicate', 'foreign', 'digest', 'trailing', 'no-eof'):
            with self.subTest(case=case), self.launch('success') as (mailbox, child):
                mailbox.settimeout(3)
                raw, ancillary, flags, _ = mailbox.recvmsg(2048, socket.CMSG_SPACE(4))
                self.assertEqual(json.loads(raw), approval())
                self.assertEqual(flags & (socket.MSG_CTRUNC | socket.MSG_TRUNC), 0)
                self.assertEqual(len(ancillary), 1)
                level, kind, data = ancillary[0]
                self.assertEqual((level, kind), (socket.SOL_SOCKET, socket.SCM_RIGHTS))
                descriptor = array.array('i')
                descriptor.frombytes(data)
                self.assertEqual(len(descriptor), 1)
                with socket.socket(fileno=descriptor[0]) as peer:
                    binding = approval()
                    if case == 'foreign':
                        binding['user_id'] = '43'
                    digest = hashlib.sha256(self.source).hexdigest() if case != 'digest' else '0' * 64
                    header = json.dumps(dict(profile='canvas-native-pdf-frame-v1', approval=binding,
                        content_sha256=digest, content_length=len(self.source)), sort_keys=True, separators=(',', ':')).encode()
                    if case == 'duplicate':
                        header = b'{"content_length":1,' + header[1:]
                    packet = struct.pack('>I', len(header)) + header + struct.pack('>I', len(self.source)) + self.source
                    if case == 'trailing':
                        packet += b'x'
                    peer.sendall(packet)
                    if case != 'no-eof':
                        try:
                            peer.shutdown(socket.SHUT_WR)
                        except OSError:
                            pass
                    observed = self.outcome(child)
                    self.assertEqual(observed, dict(accepted=False, offered=True, calls=0, cancellations=0))

    def test_private_control_reads_exact_approved_file_and_projects_pdfkit_candidates(self):
        from unittest.mock import patch
        from imperium.source_release import SYLLABUS_FILE_SCOPE, DOWNLOAD_SCOPE
        from tests.test_canvas_tutoring_channel import TutoringChannelTests

        helper = TutoringChannelTests()
        helper.scopes += (SYLLABUS_FILE_SCOPE, DOWNLOAD_SCOPE)
        helper.setUp()
        self.addCleanup(helper.doCleanups)
        owner, mailbox = socket.socketpair(socket.AF_UNIX, socket.SOCK_DGRAM)
        self.addCleanup(owner.close)
        receiver = CanvasPDFLeaseReceiver(mailbox, EPOCH, helper.publisher)
        self.addCleanup(receiver.close)
        helper.service._pdf_lease = receiver  # Trusted synthetic native endpoint.
        source = {k: helper.fields[k] for k in ('generation', 'connection_id', 'user_id')}
        fields = dict(source, course_id='82', file_id='91')
        calls = []

        def metadata_transport(origin, path, token, timeout):
            self.assertEqual(path, '/api/v1/courses/82/files/91')
            return 200, 'application/json', None, json.dumps(dict(id=91, display_name='Syllabus.pdf',
                size=len(self.source), **{'content-type':'application/pdf'}, locked_for_user=False,
                hidden_for_user=False, url=CLIENT.origin+'/courses/82/files/91/download')).encode()

        test = self
        class Download:
            def read(self, origin, path, token, timeout, *, cancel):
                calls.append((origin, path))
                test.assertFalse(cancel.is_set())
                return 200, 'application/pdf', None, test.source
            def close(self):
                pass
            def cleanup_confirmed(self):
                return True

        with helper.client(metadata_transport), patch('imperium.canvas_file_download.CanvasFileProcessTransport', Download):
            details = helper.channel.request('inspect-syllabus-file', **fields, ticket='c'*32, confirm_file_metadata=True)
            self.assertFalse(details['bytes_admitted'])
            with self.assertRaises(CanvasControlFault):
                helper.channel.request('read-syllabus-pdf', **fields, ticket='d'*32, sequence=1,
                                       metadata_sha256='0'*64, confirm_file_bytes=True)
            self.assertEqual(calls, [])
            details = helper.channel.request('inspect-syllabus-file', **fields, ticket='e'*32, confirm_file_metadata=True)
            with self.assertRaises(CanvasControlFault):
                helper.channel.request('read-syllabus-pdf', **fields, ticket='0'*32, sequence=2,
                                       metadata_sha256=details['source_sha256'], confirm_file_bytes=True)
            self.assertEqual(calls, [])  # Even exact metadata cannot replace the native descriptor offer.
            details = helper.channel.request('inspect-syllabus-file', **fields, ticket='2'*32, confirm_file_metadata=True)
            request = dict(fields, ticket='f'*32, sequence=3, metadata_sha256=details['source_sha256'])
            binding = dict(request, profile='canvas-native-pdf-lease-v1', epoch=EPOCH,
                           origin=CLIENT.origin, purpose='local-syllabus-pdf-text')
            with subprocess.Popen([str(self.probe), str(owner.fileno()), 'success', json.dumps(binding)],
                    pass_fds=(owner.fileno(),), stdout=subprocess.PIPE, stderr=subprocess.PIPE, env={}, cwd='/') as child:
                try:
                    result = helper.channel.request('read-syllabus-pdf', **request, confirm_file_bytes=True)
                    observed = self.outcome(child)
                finally:
                    if child.poll() is None:
                        child.kill();child.wait(timeout=3)
            self.assertTrue(observed['accepted'])
            self.assertEqual(observed['calls'], 1)
            self.assertEqual(result['content_sha256'], hashlib.sha256(self.source).hexdigest())
            self.assertEqual(result['metadata_sha256'], details['source_sha256'])
            self.assertFalse(result['recipient_verified'])
            self.assertTrue(result['contacts'])
            self.assertEqual(set(result['contacts'][0]), {'address','page','line'})
            self.assertNotIn('pages',result)
            with self.assertRaises(CanvasControlFault):
                helper.channel.request('read-syllabus-pdf', **dict(request,ticket='1'*32,sequence=4), confirm_file_bytes=True)
            self.assertEqual(calls, [(CLIENT.origin, '/courses/82/files/91/download')])
