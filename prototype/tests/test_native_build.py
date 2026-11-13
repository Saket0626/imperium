"""Disposable builder drift/refusal/partial-gate tests against fixed candidate pins; independent review pending."""
import hashlib,json,os,plistlib,shutil,socket,subprocess,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from tools import build_native_shell as nb

PIN_SHA='ca1131299f2a6f1a5530d03d37ad2005d7c3bc1ed41c762a03dcbb6be098a83c'

def pins():
    raw=(Path(__file__).resolve().parents[1]/'evidence/canvas-file-worker-package-inputs.json').read_bytes()
    if hashlib.sha256(raw).hexdigest()!=PIN_SHA:raise AssertionError('candidate input pin artifact changed')
    return json.loads(raw)

class NativeBuildTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='imperium-native-build-');self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name).resolve();self.sources=self.root/'sources';self.sources.mkdir(mode=0o700)
        self.pins=pins()
        for name in nb.SOURCE_FILES:
            target=self.sources/name;target.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
            shutil.copyfile(nb.ROOT/name,target);target.chmod(0o600)
        self.app=self.root/'Preview.app';self.state=self.root/'state'
        self.patchroot=patch.object(nb,'ROOT',self.sources);self.patchroot.start();self.addCleanup(self.patchroot.stop)
        self.verify=patch.object(nb,'verified_launcher',return_value=self.root/'release/launcher');self.verify.start();self.addCleanup(self.verify.stop)
        discord = patch.object(nb, '_release_discord_install_url', return_value=None)
        discord.start(); self.addCleanup(discord.stop)
        oauth = patch.object(nb, '_release_discord_oauth_publisher', return_value=None)
        oauth.start(); self.addCleanup(oauth.stop)
    def build(self,p=None):return nb.build(self.app,self.root/'release','0'*64,self.state,self.pins if p is None else p)
    def refused(self):
        with patch.object(nb.subprocess,'run') as compiler:
            with self.assertRaises((ValueError,OSError)):self.build()
            compiler.assert_not_called()
        self.assertFalse(self.app.exists());self.assertFalse(self.state.exists())
    def test_exact_external_pins_required_before_output_or_compiler(self):
        for value in [{},dict(self.pins,extra='0'*64),dict(self.pins,**{'native_app/bootstrap.py':'0'*64}),dict(self.pins,**{'native_app/bootstrap.py':True})]:
            with self.subTest(value=len(value)):
                with self.assertRaises(ValueError):self.build(value)
                self.assertFalse(self.app.exists())
        with self.assertRaises(TypeError):nb.build(self.app,self.root/'release','0'*64,self.state)
    def test_controller_bootstrap_and_native_source_drift_refuse(self):
        for name in ('tools/runtime_control.py', 'native_app/bootstrap.py', 'native_app/ImperiumShell.m'):
            with self.subTest(input=name), patch.object(nb, 'SOURCE_FILES', (name,)):
                with patch.object(nb.subprocess, 'run') as compiler:
                    with self.assertRaises(ValueError) as fault:
                        self.build({name: '0' * 64})
                    compiler.assert_not_called()
                self.assertEqual(str(fault.exception),
                                 f'Native package input differs from its reviewed pin: {name}')
                self.assertFalse(self.app.exists())
                self.assertFalse(self.state.exists())
    def test_all_mismatched_inputs_reported_before_output_or_compilation(self):
        names = ('native_app/bootstrap.py', 'tools/runtime_control.py')
        with patch.object(nb, 'SOURCE_FILES', tuple(reversed(names))), patch.object(nb.subprocess, 'run') as compiler:
            with self.assertRaisesRegex(ValueError, '2 native package inputs differ.*' + ', '.join(names)):
                self.build(dict.fromkeys(names, '0' * 64))
            compiler.assert_not_called()
        nb.verified_launcher.assert_called_once_with(self.root / "release", "0" * 64)
        self.assertFalse(self.app.exists())
        self.assertFalse(self.state.exists())

    def test_fifo_symlink_hardlink_and_writable_source_refuse_without_read_block(self):
        path=self.sources/'native_app/bootstrap.py';raw=path.read_bytes();path.unlink()
        os.mkfifo(str(path),0o600)
        self.refused();path.unlink()
        target=self.root/'unreviewed';target.write_bytes(raw);path.symlink_to(target)
        self.refused();path.unlink()
        os.link(str(target),str(path));self.refused();path.unlink()
        path.write_bytes(raw);path.chmod(0o622);self.refused()
    def test_oversized_source_refuses_before_output(self):
        path=self.sources/'native_app/bootstrap.py'
        with path.open('wb') as stream:stream.seek(1048576);stream.write(b'x')
        self.refused()
    def test_compiled_executable_can_exceed_source_file_limit(self):
        fixture_pins = {
            name: hashlib.sha256((self.sources / name).read_bytes()).hexdigest()
            for name in nb.SOURCE_FILES
        }
        executable = b'x' * (1048576 + 1)

        def compile_fixture(argv, **options):
            Path(argv[-1]).write_bytes(executable)

        with patch.object(nb.subprocess, 'run', side_effect=compile_fixture):
            record = self.build(fixture_pins)

        self.assertEqual(record['files_sha256']['Contents/MacOS/ImperiumShell'],
                         hashlib.sha256(executable).hexdigest())
        self.assertTrue((self.app / 'Contents/Resources/complete.json').is_file())

    def test_changed_during_source_read_is_refused(self):
        real=nb.os.fstat;calls=[0]
        def altered(fd):
            info=real(fd);calls[0]+=1
            if calls[0]==2:
                class Changed:
                    def __getattr__(self,k):return getattr(info,k)+1 if k=='st_mtime_ns' else getattr(info,k)
                return Changed()
            return info
        with patch.object(nb.os,'fstat',side_effect=altered):self.refused()
    def test_compile_uses_private_verified_bytes_after_upstream_changes(self):
        real=nb.subprocess.run;seen=[]
        def compile_private(argv,**options):
            source=Path(argv[-3]);seen.append(source)
            self.assertEqual(source,self.app/'Contents/Resources/build-source.m')
            self.assertEqual(hashlib.sha256(source.read_bytes()).hexdigest(),self.pins['native_app/ImperiumShell.m'])
            keychain = source.with_name('CanvasKeychainItems.m')
            self.assertIn(str(keychain), argv)
            for name in nb.KEYCHAIN_FILES:
                self.assertEqual(hashlib.sha256(source.with_name(name).read_bytes()).hexdigest(),
                                 self.pins['native_app/'+name])
                (self.sources/'native_app'/name).write_text('SYNTHETIC UPSTREAM DELETED BYTES')
            for name in ['native_app/ImperiumShell.m','native_app/bootstrap.py','tools/runtime_control.py']:(self.sources/name).write_text('SYNTHETIC UPSTREAM DELETED BYTES')
            return real(argv,**options)
        with patch.object(nb.subprocess,'run',side_effect=compile_private):record=self.build()
        self.assertEqual(len(seen),1);self.assertFalse(self.state.exists())
        resources=self.app/'Contents/Resources'
        for name in ['tools/runtime_control.py']:
            self.assertEqual(hashlib.sha256((resources/'controller'/name).read_bytes()).hexdigest(),self.pins[name])
        self.assertEqual(hashlib.sha256((resources/'bootstrap.py').read_bytes()).hexdigest(),self.pins['native_app/bootstrap.py'])
        self.assertEqual(json.loads((resources/'input-pins.json').read_text()),self.pins)
        self.assertEqual(hashlib.sha256((resources/'complete.json').read_bytes()).hexdigest(),record['completion_sha256'])
        for name,digest in record['files_sha256'].items():self.assertEqual(hashlib.sha256((self.app/name).read_bytes()).hexdigest(),digest)
    def test_failed_compile_leaves_no_completion_and_bootstrap_is_inert(self):
        def failed(argv,**options):
            Path(argv[-1]).write_text('synthetic partial executable');raise subprocess.CalledProcessError(1,argv)
        with patch.object(nb.subprocess,'run',side_effect=failed):
            with self.assertRaises(subprocess.CalledProcessError):self.build()
        resources=self.app/'Contents/Resources';self.assertFalse((resources/'complete.json').exists())
        result=subprocess.run(['/usr/bin/python3','-I','-S','-B',str(resources/'bootstrap.py'),'0'*64,'0'*64],stdin=subprocess.DEVNULL,capture_output=True,env={},cwd='/',timeout=3)
        self.assertEqual(result.returncode,1);self.assertEqual(result.stdout,b'');self.assertEqual(result.stderr,b'');self.assertFalse(self.state.exists())
    def test_failed_final_write_cannot_publish_completion(self):
        real=nb._write
        def failure(path,raw,mode=0o600):
            if path.name=='Info.plist':raise OSError('synthetic write failure')
            return real(path,raw,mode)
        with patch.object(nb,'_write',side_effect=failure):
            with self.assertRaises(OSError):self.build()
        self.assertFalse((self.app/'Contents/Resources/complete.json').exists());self.assertFalse(self.state.exists())

    def test_partial_completion_write_cannot_boot_even_with_correct_expected_hash(self):
        real=nb._write;expected=[]
        def failure(path,raw,mode=0o600):
            if path.name=='complete.json':
                expected.append(hashlib.sha256(raw).hexdigest());real(path,raw[:len(raw)//2],mode);raise OSError('synthetic partial completion write')
            return real(path,raw,mode)
        with patch.object(nb,'_write',side_effect=failure):
            with self.assertRaises(OSError):self.build()
        resources=self.app/'Contents/Resources';review_sha=hashlib.sha256((resources/'review.json').read_bytes()).hexdigest()
        self.assertEqual(len(expected),1)
        result=subprocess.run(['/usr/bin/python3','-I','-S','-B',str(resources/'bootstrap.py'),review_sha,expected[0]],stdin=subprocess.DEVNULL,capture_output=True,env={},cwd='/',timeout=3)
        self.assertEqual(result.returncode,1);self.assertEqual(result.stdout,b'');self.assertEqual(result.stderr,b'');self.assertFalse(self.state.exists())

    def test_storage_owner_build_requires_a_fixed_signing_identity(self):
        with self.assertRaisesRegex(ValueError, 'canvas signing identity'):
            nb.build(self.app, self.root/'release', '0'*64, self.state, self.pins,
                     canvas_signing=('org.imperium."invalid"', 'ABCD123456'))
        self.assertFalse(self.app.exists())
        nb.build(self.app, self.root/'release', '0'*64, self.state, self.pins,
                 canvas_signing=('org.imperium.test', 'ABCD123456'))
        info = plistlib.loads((self.app/'Contents/Info.plist').read_bytes())
        self.assertEqual(info['CFBundleIdentifier'], 'org.imperium.test')
        self.assertFalse(self.state.exists())

    def test_combined_sms_bootstrap_channel_roles(self):
        import array
        from contextlib import ExitStack
        from native_app.bootstrap import OWNER_CHANNEL_BUNDLES, adopt_owner_channels

        for mode, bundle in OWNER_CHANNEL_BUNDLES.items():
            tag, roles = bundle
            with self.subTest(mode=mode), ExitStack() as stack:
                def pair():
                    return tuple(stack.enter_context(channel)
                                 for channel in socket.socketpair(socket.AF_UNIX, socket.SOCK_DGRAM))

                sender, receiver = pair()
                offered = [pair() for _ in roles]
                descriptors = array.array("i", [channel.fileno() for _, channel in offered])
                for bad_tag, bad_descriptors in ((b"unknown", descriptors), (tag, descriptors[:-1])):
                    sender.sendmsg([bad_tag], [(socket.SOL_SOCKET, socket.SCM_RIGHTS, bad_descriptors)])
                    with self.assertRaises(ValueError):
                        adopt_owner_channels(receiver, bundle)
                sender.sendmsg([tag], [(socket.SOL_SOCKET, socket.SCM_RIGHTS, descriptors)])
                adopted = [stack.enter_context(channel) for channel in adopt_owner_channels(receiver, bundle)]
                for role, (peer, _), channel in zip(roles, offered, adopted):
                    peer.settimeout(1)
                    self.assertFalse(channel.get_inheritable())
                    channel.send(role.encode())
                    self.assertEqual(peer.recv(64), role.encode())

    def test_sms_mailbox_refuses_wrong_role_and_stale_response(self):
        import array
        from concurrent.futures import ThreadPoolExecutor
        from native_app.bootstrap import request_sms_relay

        for stream, echo in ((True, True), (False, True), (True, False)):
            with self.subTest(stream=stream, echo=echo):
                owner, child = socket.socketpair(socket.AF_UNIX, socket.SOCK_DGRAM)
                peer, relay = socket.socketpair(socket.AF_UNIX, socket.SOCK_STREAM if stream else socket.SOCK_DGRAM)
                with owner, child, peer, relay, ThreadPoolExecutor(max_workers=1) as executor:
                    owner.settimeout(3)
                    future = executor.submit(request_sms_relay, child)
                    request = owner.recv(64)
                    self.assertTrue(request.startswith(b"imperium-owned-sms-v1:"))
                    owner.sendmsg([request if echo else b"stale"], [
                        (socket.SOL_SOCKET, socket.SCM_RIGHTS, array.array("i", [relay.fileno()])),
                    ])
                    if stream and echo:
                        with future.result(timeout=3) as adopted:
                            self.assertFalse(adopted.get_inheritable())
                            adopted.sendall(b"synthetic")
                            self.assertEqual(peer.recv(9), b"synthetic")
                    else:
                        with self.assertRaises(ValueError):
                            future.result(timeout=3)

    def test_sms_relay_launcher_refuses_wrong_request_and_rights(self):
        import array
        from imperium.native_web import serve_sms_pilot_mailbox_once

        binding = json.dumps(dict(
            format="imperium-twilio-pilot-v1", profile="synthetic-pilot", account="AC" + "a" * 32,
            user_number="+12025550101", service_number="+12025550102",
            inbound_url="https://pilot.example.test/inbound", delivery_url="https://pilot.example.test/delivery",
        )).encode()
        pin = hashlib.sha256(binding).hexdigest()
        owner, client = socket.socketpair(socket.AF_UNIX, socket.SOCK_DGRAM)
        with owner, client:
            rights = (socket.SOL_SOCKET, socket.SCM_RIGHTS, array.array("i", [client.fileno()]))
            valid = b"imperium-owned-sms-v1:" + b"x" * 16
            for request, ancillary in ((b"wrong", []), (valid + b"x", []), (valid, [rights])):
                with self.subTest(size=len(request), rights=bool(ancillary)):
                    client.sendmsg([request], ancillary)
                    with patch("imperium.native_web.serve_sms_pilot_transport") as serve:
                        with self.assertRaisesRegex(ValueError, "invalid SMS relay mailbox request"):
                            serve_sms_pilot_mailbox_once(owner, binding, pin, create=lambda **_: None)
                        serve.assert_not_called()
            client.setblocking(False)
            with self.assertRaises(BlockingIOError):
                client.recv(64)

    def test_packaged_sms_bootstrap_requires_pin_and_requests_fresh_relay_on_restart(self):
        import select
        import threading
        import urllib.request
        from imperium.native_web import serve_sms_pilot_mailbox_once
        from imperium.source_release import build_source_release

        submissions = []
        def no_submit(**_fields):
            submissions.append(True)
            raise AssertionError("unexpected carrier submission")

        self.verify.stop()
        binding = json.dumps(dict(
            format="imperium-twilio-pilot-v1", profile="synthetic-pilot", account="AC" + "a" * 32,
            user_number="+12025550101", service_number="+12025550102",
            inbound_url="https://pilot.example.test/inbound", delivery_url="https://pilot.example.test/delivery",
        ), sort_keys=True).encode()
        pin = hashlib.sha256(binding).hexdigest()
        for pilot in (None, pin):
            with self.subTest(pinned=pilot is not None):
                label = "pilot" if pilot else "plain"
                release = self.root / (label + "-release")
                state = self.root / (label + "-state")
                app = self.root / (label + ".app")
                build_source_release(release, self.root / (label + "-config"),
                                     "https://canvas.example.test", sms_pilot_sha256=pilot)
                digest = hashlib.sha256((release / "release.json").read_bytes()).hexdigest()
                record = nb.build(app, release, digest, state, self.pins)
                command = ["/usr/bin/python3", "-I", "-S", "-B",
                           str(app / "Contents/Resources/bootstrap.py"), record["review_sha256"],
                           record["completion_sha256"], "--owned-sms-channel"]
                owner, inherited = socket.socketpair(socket.AF_UNIX, socket.SOCK_DGRAM)
                with owner, inherited:
                    if pilot is None:
                        refused = subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                                 stderr=inherited, env={}, cwd="/", timeout=5)
                        self.assertEqual((refused.returncode, refused.stdout), (1, b""))
                        self.assertFalse(state.exists())
                        owner.setblocking(False)
                        with self.assertRaises(BlockingIOError):
                            owner.recv(64)
                        continue

                    owner.settimeout(5)
                    workers, mailbox_errors = [], []
                    def serve_mailbox():
                        try:
                            serve_sms_pilot_mailbox_once(owner, binding, pin, create=no_submit)
                        except Exception as error:
                            mailbox_errors.append(error)
                    with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                          stderr=inherited, env={}, cwd="/", bufsize=0) as controller:
                        def reply():
                            ready, _, _ = select.select([controller.stdout], [], [], 10)
                            self.assertTrue(ready, "controller reply timed out")
                            return json.loads(controller.stdout.readline())

                        def send(number, action):
                            controller.stdin.write(json.dumps({"id": number, "command": action}).encode() + b"\n")

                        try:
                            self.assertEqual(reply()["status"]["phase"], "stopped")
                            for number in (1, 3):
                                worker = threading.Thread(target=serve_mailbox)
                                worker.start()
                                workers.append(worker)
                                send(number, "start")
                                started = reply()
                                self.assertTrue(started["ok"], started)
                                self.assertEqual(started["status"]["phase"], "running-reported")
                                with urllib.request.urlopen(started["status"]["url"], timeout=3) as page:
                                    self.assertIn(b'name="imperium-setup-accounts" content="sms"', page.read())
                                send(number + 1, "stop")
                                stopped = reply()
                                self.assertTrue(stopped["ok"], stopped)
                                self.assertEqual(stopped["status"]["phase"], "stopped")
                                worker.join(3)
                                self.assertFalse(worker.is_alive())
                                self.assertEqual(mailbox_errors, [])
                                self.assertEqual(submissions, [])
                            send(5, "close")
                            self.assertTrue(reply()["ok"])
                            self.assertEqual(controller.wait(timeout=5), 0)
                        finally:
                            if controller.poll() is None:
                                controller.stdin.close()
                                controller.wait(timeout=5)
                            for worker in workers:
                                worker.join(3)
                                self.assertFalse(worker.is_alive())

    def test_packaged_bootstrap_adopts_only_the_connected_storage_channel(self):
        record = self.build()
        bootstrap = self.app / 'Contents/Resources/bootstrap.py'
        command = ['/usr/bin/python3', '-I', '-S', '-B', str(bootstrap),
                   record['review_sha256'], record['completion_sha256'], '--owned-storage-channel']
        owner, child = socket.socketpair(socket.AF_UNIX, socket.SOCK_DGRAM)
        with owner, child:
            control = subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                     stderr=child, env={}, cwd='/', timeout=3)
            self.assertEqual(control.returncode, 0)
            self.assertEqual(json.loads(control.stdout)['status']['phase'], 'stopped')
            owner.setblocking(False)
            with self.assertRaises(BlockingIOError):
                owner.recv(1)
        refused = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True,
                                 env={}, cwd='/', timeout=3)
        self.assertEqual((refused.returncode, refused.stdout, refused.stderr), (1, b'', b''))
        self.assertFalse(self.state.exists())

    def test_preflight_components_catalog_verified_and_bootstrap_inert(self):
        extras=('imperium/conversation_export.py', 'imperium/gmail_inbox.py', 'tools/state_acquisition_profiles.py', 'tools/state_authority.py', 'tools/state_canvas_history.py', 'tools/state_compatibility.py', 'tools/state_fixture_acquisitions.py', 'tools/state_history_pair.py', 'tools/state_local_notes.py', 'tools/state_memory_only.py', 'tools/state_obligation_contexts.py', 'tools/state_obligation_rows.py', 'tools/state_obligation_sources.py', 'tools/state_population.py', 'tools/state_preferences.py', 'tools/state_profile_history.py', 'tools/state_provider_receipts.py', 'tools/state_quarantine_closed.py', 'tools/state_quarantine_pair.py', 'tools/state_retained_content.py', 'tools/state_rows.py', 'tools/state_schema.py', 'tools/state_selected_history.py', 'tools/state_task_history.py', 'tools/state_preflight.py', 'evidence/state-schema-catalog-canvas-auth-v639.json', 'evidence/canvas-auth-v6-payload-policy.json', 'evidence/canvas-assignment-native-retention-payload-policy.json')
        self.assertEqual(len(self.pins),121)
        self.assertTrue(set(extras).issubset(self.pins))
        record=self.build();resources=self.app/'Contents/Resources'
        review=json.loads((resources/'review.json').read_text())
        for name in extras:
            copied=resources/'controller'/name
            self.assertEqual(hashlib.sha256(copied.read_bytes()).hexdigest(),self.pins[name])
            self.assertEqual(review['controller_sha256'][name],self.pins[name])
        command=['/usr/bin/python3','-I','-S','-B',str(resources/'bootstrap.py'),
                 record['review_sha256'],record['completion_sha256']]
        control=subprocess.run(command,stdin=subprocess.DEVNULL,capture_output=True,env={},cwd='/',timeout=3)
        self.assertEqual(control.returncode,0)
        packet=json.loads(control.stdout)
        self.assertEqual(packet['status']['phase'],'stopped')
        self.assertFalse(packet['status']['owned_handle']);self.assertFalse(self.state.exists())
        for name in extras:
            with self.subTest(name=name):
                copied=resources/'controller'/name;raw=copied.read_bytes()
                try:
                    copied.write_bytes(raw+b'\n')
                    refused=subprocess.run(command,stdin=subprocess.DEVNULL,capture_output=True,env={},cwd='/',timeout=3)
                    self.assertEqual(refused.returncode,1);self.assertEqual(refused.stdout,b'')
                    self.assertEqual(refused.stderr,b'');self.assertFalse(self.state.exists())
                finally:copied.write_bytes(raw)

if __name__=='__main__':unittest.main()

class NativePDFBuildTests(unittest.TestCase):
    def test_optional_pdf_owner_sources_and_exact_review_compile_both_native_paths(self):
        from imperium.source_release import build_source_release
        from tests.test_canvas_pdf_channel import CLIENT
        extra=json.loads((Path(__file__).resolve().parents[1]/'evidence/pdf-native-owner-adoption-candidate-inputs.json').read_text())
        self.assertEqual(set(extra),{'native_app/'+name for name in nb.PDF_OWNER_FILES})
        review=('org.example.imperium','ABCD123456','a'*40,'b'*40)
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder).resolve();release=root/'release'
            build_source_release(release,root/'config',CLIENT.origin,canvas_client=CLIENT,pdf_channel=True)
            digest=hashlib.sha256((release/'release.json').read_bytes()).hexdigest()
            for i,storage in enumerate((None,review[:2])):
                app=root/f'Preview-{i}.app';state=root/f'state-{i}'
                with self.assertRaises(ValueError):
                    nb.build(app,release,digest,state,pins(),pdf_signing=review,canvas_signing=storage)
                self.assertFalse(app.exists())
                record=nb.build(app,release,digest,state,dict(pins(),**extra),pdf_signing=review,canvas_signing=storage)
                self.assertFalse(record['installation_performed']);self.assertFalse(state.exists())
                info=plistlib.loads((app/'Contents/Info.plist').read_bytes())
                self.assertEqual(info['CFBundleIdentifier'],review[0])
                self.assertTrue(all('Contents/Resources/'+name in record['files_sha256'] for name in nb.PDF_OWNER_FILES))
