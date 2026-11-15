"""Independent release snapshots: disposable code copies, processes and state only."""
import hashlib,http.client,json,os,re,select,shutil,signal,subprocess,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from imperium import native_setup,source_release
from imperium.runtime import RuntimeFault

ORIGIN='https://utdallas.instructure.com'
BASE=Path(__file__).resolve().parents[1]
class ReleaseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.key=native_setup.new_public_key()
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='imperium-release-');self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name).resolve();self.release=self.root/"release ' $ path";self.config=self.root/'runtime'
    def build(self):return source_release.build_source_release(self.release,self.config,ORIGIN,self.key)
    def copied_source(self):
        source=self.root/'project/prototype';source.mkdir(parents=True)
        for directory,names in [('imperium',source_release.PYTHON_FILES),('ui',source_release.UI_FILES),('fixtures',source_release.FIXTURE_FILES),('chrome_extension',source_release.EXTENSION_FILES)]:
            (source/directory).mkdir()
            for n in names:shutil.copyfile(BASE/directory/n,source/directory/n)
        return source
    def run_server(self):
        p=subprocess.Popen([str(self.release/'bundle/start-imperium'),str(self.root/'state')],stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        try:
            self.assertTrue(select.select([p.stdout],[],[],8)[0]);url=p.stdout.readline().decode().strip();self.assertRegex(url,r'^http://127\.0\.0\.1:\d+/$')
            c=http.client.HTTPConnection('127.0.0.1',int(url.rsplit(':',1)[1].rstrip('/')),timeout=3)
            try:
                c.request('GET','/');r=c.getresponse();body=r.read().decode();self.assertEqual(r.status,200)
                token=re.search(r'name="imperium-session" content="([^"]+)"',body).group(1)
                def post(cmd):
                    c.request('POST','/api',json.dumps({'cmd':cmd}),{'Content-Type':'application/json','Origin':url.rstrip('/'),'Sec-Fetch-Site':'same-origin','X-Imperium-Session':token});r=c.getresponse();out=json.loads(r.read());self.assertEqual(r.status,200);return out
                self.assertEqual(post('texting-inbox'), {'status': 'texting-unavailable'})
                self.assertEqual(post('browser-read-status')['phase'],'disabled')
                self.assertEqual(post('canvas-connection-options')['browser_reader'],'configured')
                for cmd in ['load-syllabus','load-day-fixture','load-obligation-fixture']:post(cmd)
            finally:c.close()
            p.send_signal(signal.SIGTERM);out,err=p.communicate(timeout=8)
            self.assertEqual((p.returncode,out,err),(0,b'',b''));self.assertFalse((self.config/'connection.json').exists())
        finally:
            if p.poll() is None:p.kill();p.communicate(timeout=3)
    def test_explicit_payload_checksums_modes_and_no_unlisted_copy(self):
        source=self.copied_source();(source/'private-vault.txt').write_text('PRIVATE_CANARY');(source/'ui/.env').write_text('PRIVATE_CANARY')
        with patch.object(native_setup,'PROTOTYPE',source):v=self.build()
        self.assertEqual(len(v['payload_sha256']),107);self.assertFalse(self.config.exists())
        self.assertEqual(v['payload_sha256']['imperium/conversation_export.py'],
                         hashlib.sha256((BASE/'imperium/conversation_export.py').read_bytes()).hexdigest())
        self.assertEqual(v['payload_sha256']['imperium/local_user_memory.py'],hashlib.sha256((BASE/'imperium/local_user_memory.py').read_bytes()).hexdigest())
        self.assertEqual(v['payload_sha256']['imperium/planning_preferences.py'],hashlib.sha256((BASE/'imperium/planning_preferences.py').read_bytes()).hexdigest())
        self.assertEqual(v['payload_sha256']['imperium/simulated_email.py'],hashlib.sha256((BASE/'imperium/simulated_email.py').read_bytes()).hexdigest())
        self.assertEqual({str(p.relative_to(self.release)) for p in self.release.rglob('*') if p.is_file()},set(v['files_sha256'])|{'release.json'})
        for name,digest in v['files_sha256'].items():self.assertEqual(hashlib.sha256((self.release/name).read_bytes()).hexdigest(),digest)
        self.assertEqual({p.stat().st_mode&0o777 for p in (self.release/'payload').rglob('*') if p.is_file()},{0o600})
        self.assertFalse(any('PRIVATE_CANARY' in p.read_text() for p in self.release.rglob('*') if p.is_file()))
        self.assertEqual(v['effects'],[]);self.assertFalse(v['installation_performed']);self.assertFalse(v['permission_issued'])
    def test_calendar_fit_without_calendar_payload_is_refused(self):
        release = self.build()
        self.assertNotIn('imperium/google_calendar.py', release['payload_sha256'])
        code = '''
from imperium.native_web import _control_request
epoch = '0' * 32
plan = dict(start='2030-03-10T06:00:00Z', end='2030-03-11T06:00:00Z', blocks=[])
for prefix in ('', 'workspace-'):
    try:
        _control_request(dict(profile='canvas-auth-control-v2', epoch=epoch, id=1,
                              op=prefix+'calendar-availability-fit', calendar_plan=plan), epoch)
    except ValueError:
        continue
    raise AssertionError('Unconfigured Calendar fit was accepted')
'''
        result = subprocess.run([sys.executable, '-S', '-B', '-c', code],
                                cwd=self.release / 'payload', env={}, capture_output=True, text=True, timeout=8)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((result.stdout, result.stderr), ('', ''))

    def test_disposable_launch_and_cleanup_both_wrapper_interpreters(self):
        for exe in ['/usr/bin/python3','/usr/local/bin/python3.14']:
            with self.subTest(exe=exe):
                self.release=self.root/('stage39' if exe.endswith('python3') else 'stage314')
                with patch.object(native_setup,'PYTHON',exe):manifest=self.build()
                self.assertNotIn('imperium/voice_calls.py', manifest['payload_sha256'])
                self.run_server()
    def test_discord_setup_uses_only_the_configured_application(self):
        application_id = '123456789012345678'
        publisher = dict(origin='https://publisher.example.test', callback_path='/discord/callback')
        record = source_release.build_source_release(self.release, self.config, ORIGIN, self.key,
                                                     discord_application_id=application_id,
                                                     discord_oauth_publisher=publisher)
        self.assertIn('imperium/discord_install.py', record['payload_sha256'])
        from tools.owned_runtime import _release_discord_install_url, _release_discord_oauth_publisher

        digest = hashlib.sha256((self.release/'release.json').read_bytes()).hexdigest()
        self.assertIn('client_id=' + application_id + '&', _release_discord_install_url(self.release, digest))
        self.assertEqual(_release_discord_oauth_publisher(self.release, digest),
                         dict(application_id=application_id, **publisher))
        with self.assertRaises(ValueError):
            _release_discord_install_url(self.release, '0' * 64)

        with subprocess.Popen([str(self.release/'bundle/start-imperium'), str(self.root/'state')],
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE) as process:
            try:
                self.assertTrue(select.select([process.stdout], [], [], 8)[0])
                url = process.stdout.readline().decode().strip()
                self.assertRegex(url, r'^http://127[.]0[.]0[.]1:[0-9]+/$')
                connection = http.client.HTTPConnection('127.0.0.1', int(url.rsplit(':', 1)[1][:-1]), timeout=3)
                try:
                    connection.request('GET', '/')
                    page = connection.getresponse().read().decode()
                    self.assertIn('href="https://discord.com/oauth2/authorize?client_id='
                                  + application_id + '&amp;integration_type=1&amp;scope=applications.commands"', page)
                    self.assertIn('<section  aria-labelledby="setup-discord-heading">', page)
                    self.assertIn('<p id="setup-discord-scope" hidden>Sign in to approve VANCE on Discord.', page)
                    self.assertNotIn('__IMPERIUM_DISCORD_OAUTH_HIDDEN__', page)
                finally:
                    connection.close()
            finally:
                process.terminate()
                process.communicate(timeout=8)
        bundle = self.release / 'bundle/bundle.json'
        original = bundle.read_text()
        bundle.write_text(original.replace(publisher['origin'], 'https://different.example.test'))
        with self.assertRaises(ValueError):
            _release_discord_oauth_publisher(self.release, digest)
        bundle.write_text(original.replace(application_id, '123456789012345679'))
        with self.assertRaises(ValueError):
            _release_discord_install_url(self.release, digest)

    def test_owned_discord_setup_keeps_receipt_private(self):
        from tools.owned_runtime import OwnedRuntime

        app, user = '123456789012345678', '123456789012345679'
        publisher = dict(origin='https://publisher.example.test', callback_path='/discord/callback')
        source_release.build_source_release(self.release, self.config, ORIGIN, self.key,
                                            discord_application_id=app, discord_oauth_publisher=publisher)
        digest = hashlib.sha256((self.release/'release.json').read_bytes()).hexdigest()
        runtime = OwnedRuntime(self.release, digest, self.root/'state')
        self.addCleanup(runtime.close)
        runtime.start()
        with self.assertRaisesRegex(ValueError, 'verification is unconfigured'):
            runtime.discord_setup_request('discord-install-begin')
        receipt = 'r' * 43
        with patch('imperium.discord_install.begin_publisher_setup',
                   return_value={'receipt': receipt, 'authorization_url': 'https://discord.com/fixture'}) as begin:
            self.assertEqual(runtime.discord_setup_request('discord-begin'),
                             {'phase': 'awaiting-consent', 'authorization_url': 'https://discord.com/fixture'})
        begin.assert_called_once_with(publisher['origin'], app, callback_path=publisher['callback_path'])
        with patch('imperium.discord_install.retrieve_setup_receipt',
                   side_effect=[None, {'application_id': app, 'user_id': user}]) as retrieve:
            self.assertEqual(runtime.discord_setup_request('discord-check'), {'phase': 'awaiting-consent'})
            self.assertEqual(runtime.discord_setup_request('discord-check'), {'phase': 'authorized', 'user_id': user})
            self.assertEqual(runtime.discord_setup_request('discord-check'), {'phase': 'disconnected'})
        self.assertEqual(retrieve.call_count, 2)
        with patch('imperium.discord_install.begin_publisher_setup',
                   return_value={'receipt': receipt, 'authorization_url': 'https://discord.com/fixture'}):
            runtime.discord_setup_request('discord-begin')
        with patch('imperium.discord_install.cancel_publisher_setup', side_effect=ValueError) as cancel:
            self.assertEqual(runtime.discord_setup_request('discord-cancel'), {'phase': 'canceled'})
        cancel.assert_called_once_with(publisher['origin'], receipt)
        with patch('imperium.discord_install.retrieve_setup_receipt') as redeem:
            self.assertEqual(runtime.discord_setup_request('discord-check'), {'phase': 'disconnected'})
        redeem.assert_not_called()

        with patch('imperium.discord_install.begin_publisher_setup',
                   return_value={'receipt': receipt, 'authorization_url': 'https://discord.com/fixture'}):
            runtime.discord_setup_request('discord-begin')

        def stop_before_receipt(*_):
            runtime.stop()
            return {'application_id': app, 'user_id': user}

        with patch('imperium.discord_install.retrieve_setup_receipt', side_effect=stop_before_receipt), \
                patch('imperium.discord_install.cancel_publisher_setup', return_value=True) as cancel:
            with self.assertRaisesRegex(ValueError, 'owner is unavailable'):
                runtime.discord_setup_request('discord-check')
        cancel.assert_called_once_with(publisher['origin'], receipt)

        runtime.start()
        with patch('imperium.discord_install.retrieve_setup_receipt') as redeem:
            self.assertEqual(runtime.discord_setup_request('discord-check'), {'phase': 'disconnected'})
        redeem.assert_not_called()

    def test_owned_discord_installation_keeps_receipt_and_account_private(self):
        import sys

        from tools.owned_runtime import OwnedRuntime
        from tools.runtime_control import canvas_request

        app, user = '123456789012345678', '123456789012345679'
        origin = 'https://publisher.example.test'
        publisher = dict(origin=origin, callback_path='/discord/callback', signed_installation=True)
        source_release.build_source_release(self.release, self.config, ORIGIN, self.key,
                                            discord_application_id=app, discord_oauth_publisher=publisher)
        digest = hashlib.sha256((self.release/'release.json').read_bytes()).hexdigest()
        runtime = OwnedRuntime(self.release, digest, self.root/'state')
        self.addCleanup(runtime.close)
        runtime.start()
        from contextlib import closing
        from urllib.parse import urlsplit

        target = urlsplit(runtime.status()['url'])
        with closing(http.client.HTTPConnection(target.hostname, target.port, timeout=3)) as connection:
            connection.request('GET', '/')
            page = connection.getresponse().read()
        self.assertIn(b'name="imperium-discord-signed-installation" content="available"', page)
        from tools.provider_readiness import inspect_release

        report = inspect_release(self.release, digest)
        self.assertTrue(report['discord_signed_installation_configured'])
        result = subprocess.run([sys.executable, '-m', 'tools.provider_readiness', str(self.release), digest,
                                 '--require-provider', 'discord_signed_installation'],
                                cwd=BASE, capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)['pilot_missing'], [])

        self.assertFalse(report['live_authorization_verified'])
        oauth_receipt, install_receipt, code = 'o' * 43, 'r' * 43, 'c' * 24

        def request(operation):
            envelope = dict(profile='owned-canvas-auth-request-v1', id=1, command='canvas-auth', op=operation)
            canvas_request(envelope)
            with self.assertRaises(ValueError):
                canvas_request(dict(envelope, receipt=install_receipt))
            return runtime.discord_setup_request(operation)

        with patch('imperium.discord_install.begin_publisher_setup',
                   return_value={'receipt': oauth_receipt, 'authorization_url': 'https://discord.com/fixture'}):
            request('discord-begin')
        challenge = dict(receipt=install_receipt, setup_code=code, user_id=user)
        with patch('imperium.discord_install.begin_installation_challenge',
                   side_effect=[{'phase': 'pending'}, challenge]) as begin:
            self.assertEqual(request('discord-install-begin'), {'phase': 'awaiting-consent'})
            self.assertEqual(request('discord-install-begin'),
                             {'phase': 'awaiting-installation', 'setup_code': code})
        self.assertEqual(begin.call_count, 2)
        begin.assert_called_with(origin, app, oauth_receipt)
        self.assertEqual(request('discord-check'), {'phase': 'disconnected'})
        with patch('imperium.discord_install.retrieve_installation_receipt',
                   side_effect=[None, {'phase': 'installation-verified'}]) as retrieve:
            self.assertEqual(request('discord-install-check'), {'phase': 'awaiting-installation'})
            self.assertEqual(request('discord-install-check'), {'phase': 'installation-verified'})
            self.assertEqual(request('discord-install-check'), {'phase': 'disconnected'})
        retrieve.assert_called_with(origin, app, user, install_receipt)

        with patch('imperium.discord_install.begin_publisher_setup',
                   return_value={'receipt': oauth_receipt, 'authorization_url': 'https://discord.com/fixture'}):
            request('discord-begin')

        with patch('imperium.discord_install.begin_installation_challenge', return_value=challenge):
            self.assertEqual(request('discord-install-begin'),
                             {'phase': 'awaiting-installation', 'setup_code': code})
        with patch('imperium.discord_install.cancel_installation_challenge') as cancel:
            self.assertEqual(request('discord-cancel'), {'phase': 'canceled'})
        cancel.assert_called_once_with(origin, install_receipt)
        with patch('imperium.discord_install.retrieve_installation_receipt') as retrieve:
            self.assertEqual(request('discord-install-check'), {'phase': 'disconnected'})
        retrieve.assert_not_called()

        for terminal in ('expired', 'receipt-unavailable'):
            with self.subTest(terminal=terminal), \
                    patch('imperium.discord_install.begin_publisher_setup',
                          return_value={'receipt': oauth_receipt, 'authorization_url': 'https://discord.com/fixture'}), \
                    patch('imperium.discord_install.begin_installation_challenge', return_value=challenge):
                request('discord-begin')
                self.assertEqual(request('discord-install-begin')['setup_code'], code)
                with patch('imperium.discord_install.retrieve_installation_receipt',
                           return_value={'phase': 'receipt-unavailable'}) as retrieve:
                    if terminal == 'expired':
                        with patch('tools.owned_runtime.time.monotonic', return_value=runtime._discord_attempt[1]):
                            self.assertEqual(request('discord-install-check'), {'phase': terminal})
                        retrieve.assert_not_called()
                    else:
                        self.assertEqual(request('discord-install-check'), {'phase': terminal})
                        retrieve.assert_called_once_with(origin, app, user, install_receipt)
                    self.assertEqual(request('discord-install-check'), {'phase': 'disconnected'})

        with patch('imperium.discord_install.begin_publisher_setup',
                   return_value={'receipt': oauth_receipt, 'authorization_url': 'https://discord.com/fixture'}):
            request('discord-begin')

        def stop_during_installation(*_):
            runtime.stop()
            return challenge

        with patch('imperium.discord_install.begin_installation_challenge', side_effect=stop_during_installation), \
                patch('imperium.discord_install.cancel_publisher_setup'), \
                patch('imperium.discord_install.cancel_installation_challenge') as cancel:
            with self.assertRaisesRegex(ValueError, 'owner is unavailable'):
                request('discord-install-begin')
        cancel.assert_called_once_with(origin, install_receipt)

    def test_provider_readiness_distinguishes_missing_and_configured_release_inputs(self):
        import sys

        from imperium.canvas_connection_setup import CanvasPublicClient
        from tools.provider_readiness import inspect_release

        self.build()
        digest = hashlib.sha256((self.release/'release.json').read_bytes()).hexdigest()
        absent_digest = digest
        absent = inspect_release(self.release, digest)
        self.assertEqual(absent['canvas'], 'missing-institution-configuration')
        self.assertFalse(absent['canvas_https_callback_requires_app_association'])
        self.assertEqual(absent['gmail_inbox'], 'missing-inbox-configuration')
        self.assertEqual(absent['discord'], 'missing-application-configuration')
        self.assertFalse(absent['discord_signed_installation_configured'])
        self.assertFalse(absent['live_authorization_verified'])

        release = self.root / 'configured'
        app = '123456789012345678'
        canvas = CanvasPublicClient(ORIGIN, '1234', 'https://publisher.example.test/canvas/callback',
                                    ('url:GET|/api/v1/courses',))
        source_release.build_source_release(
            release, self.config, ORIGIN, self.key, canvas_client=canvas, discord_application_id=app,
            discord_oauth_publisher=dict(origin='https://publisher.example.test', callback_path='/discord/callback'),
            workspace_publisher=dict(profile='workspace-desktop-publisher-v1',
                                     client_id='123-test.apps.googleusercontent.com',
                                     purposes=['gmail-inbox', 'calendar-read']))
        digest = hashlib.sha256((release/'release.json').read_bytes()).hexdigest()
        configured = inspect_release(release, digest)
        self.assertEqual(configured['canvas'], 'configured')
        from tools.provider_readiness import canvas_callback_hosts_missing
        hosts = ['publisher.example.test']
        self.assertEqual(canvas_callback_hosts_missing(hosts, {}), hosts)
        self.assertEqual(canvas_callback_hosts_missing(hosts, {
            'com.apple.developer.associated-domains': ['applinks:publisher.example.test'],
        }), hosts)
        self.assertEqual(canvas_callback_hosts_missing(hosts, {
            'com.apple.developer.associated-domains': ['applinks:*.example.test'],
        }), hosts)
        self.assertEqual(canvas_callback_hosts_missing(hosts, {
            'com.apple.developer.associated-domains': ['webcredentials:publisher.example.test'],
        }), [])
        self.assertTrue(configured['canvas_https_callback_requires_app_association'])
        self.assertEqual(configured['canvas_https_callback_hosts'], ['publisher.example.test'])
        self.assertEqual(configured['discord'], 'configured')
        self.assertFalse(configured['discord_signed_installation_configured'])
        self.assertEqual(configured['gmail_inbox'], 'configured')
        self.assertEqual(configured['calendar'], 'configured')
        self.assertEqual(configured['gmail_send'], 'missing-sender-configuration')
        self.assertFalse(configured['native_package_verified'])
        self.assertFalse(configured['live_authorization_verified'])

        def preflight(root, pin, *options):
            result = subprocess.run([sys.executable, '-m', 'tools.provider_readiness',
                                     str(root), pin, *(options or ('--require-pilot',))],
                                    cwd=BASE, capture_output=True, text=True, timeout=10)
            self.assertEqual(result.stderr, '')
            return result.returncode, json.loads(result.stdout)['pilot_missing']

        self.assertEqual(preflight(self.release, absent_digest), (2, ['canvas', 'gmail_inbox', 'discord']))
        self.assertEqual(preflight(release, digest), (0, []))
        self.assertEqual(preflight(release, digest, '--require-provider', 'discord'), (0, []))
        self.assertEqual(preflight(release, digest, '--require-provider', 'discord_signed_installation'),
                         (2, ['discord_signed_installation']))

        self.assertEqual(preflight(release, digest, '--require-provider', 'calendar'), (0, []))
        self.assertEqual(preflight(release, digest, '--require-provider', 'canvas_instructor'),
                         (2, ['canvas_instructor']))
        self.assertEqual(preflight(release, digest, '--require-provider', 'gmail_send'), (2, ['gmail_send']))
        import plistlib

        entitlements = self.root / 'exported.plist'
        command = [sys.executable, '-m', 'tools.provider_readiness', str(release), digest,
                   '--require-provider', 'canvas', '--canvas-entitlements', str(entitlements)]
        for entries, code, missing in (
            ([], 2, hosts),
            (['applinks:publisher.example.test'], 2, hosts),
            (['webcredentials:publisher.example.test'], 0, []),
        ):
            with self.subTest(entries=entries):
                entitlements.write_bytes(plistlib.dumps({'com.apple.developer.associated-domains': entries}))
                run = subprocess.run(command, cwd=BASE, capture_output=True, text=True, timeout=10)
                self.assertEqual(run.returncode, code, run.stderr)
                self.assertEqual(json.loads(run.stdout)['canvas_callback_hosts_missing_exact_entitlement_entries'],
                                 missing)

        self.assertEqual(preflight(release, digest, '--require-provider', 'gmail_inbox',
                                   '--require-provider', 'canvas', '--canvas-entitlements',
                                   str(entitlements)), (0, []))

        for malformed in (b'<plist><dict></plist>', b'x' * 65537):
            entitlements.write_bytes(malformed)
            run = subprocess.run(command, cwd=BASE, capture_output=True, text=True, timeout=10)
            self.assertEqual(run.returncode, 1)
            self.assertEqual(run.stdout, '')
            self.assertEqual(run.stderr, 'Provider configuration inspection refused.\n')

        entitlements.unlink()
        os.mkfifo(entitlements)
        run = subprocess.run(command, cwd=BASE, capture_output=True, text=True, timeout=3)
        self.assertEqual((run.returncode, run.stdout, run.stderr),
                         (1, '', 'Provider configuration inspection refused.\n'))

        entitlements.unlink()
        real_export = self.root / 'valid-export.plist'
        real_export.write_bytes(plistlib.dumps({
            'com.apple.developer.associated-domains': ['webcredentials:publisher.example.test'],
        }))
        entitlements.symlink_to(real_export)
        run = subprocess.run(command, cwd=BASE, capture_output=True, text=True, timeout=3)
        self.assertEqual((run.returncode, run.stdout, run.stderr),
                         (1, '', 'Provider configuration inspection refused.\n'))

        gmail_only = self.root / 'gmail-only'
        source_release.build_source_release(
            gmail_only, self.config, ORIGIN, self.key,
            workspace_publisher=dict(profile='workspace-desktop-publisher-v1',
                                     client_id='123-test.apps.googleusercontent.com',
                                     purposes=['gmail-inbox']))
        gmail_pin = hashlib.sha256((gmail_only / 'release.json').read_bytes()).hexdigest()
        self.assertEqual(preflight(gmail_only, gmail_pin, '--require-provider', 'gmail_inbox'), (0, []))
        self.assertEqual(preflight(gmail_only, gmail_pin, '--require-provider', 'gmail_inbox',
                                   '--require-provider', 'canvas'), (2, ['canvas']))
        self.assertEqual(preflight(gmail_only, gmail_pin), (2, ['canvas', 'discord']))
        catalog_release = self.root / 'canvas-catalog'
        catalog = json.dumps(dict(profile='canvas-institution-catalog-v1', institutions=[
            dict(key='example-school', label='Example School', publisher=dict(
                origin=canvas.origin, client_id=canvas.client_id, callback=canvas.callback,
                scopes=list(canvas.scopes))),
            dict(key='second-school', label='Second School', publisher=dict(
                origin='https://second.example.test', client_id=canvas.client_id,
                callback='https://callback.example.test/canvas', scopes=[*canvas.scopes,
                    'url:GET|/api/v1/courses/:id',
                    'url:GET|/api/v1/courses/:course_id/enrollments',
                    'url:GET|/api/v1/courses/:course_id/users'])),
        ])).encode()
        source_release.build_source_release(catalog_release, self.config, ORIGIN, self.key,
                                            canvas_catalog=catalog)
        catalog_pin = hashlib.sha256((catalog_release / 'release.json').read_bytes()).hexdigest()
        self.assertEqual(inspect_release(catalog_release, catalog_pin)['canvas_https_callback_hosts'],
                         ['callback.example.test', 'publisher.example.test'])
        self.assertEqual(inspect_release(catalog_release, catalog_pin)['canvas_instructor_https_callback_hosts'],
                         ['callback.example.test'])
        entitlements.unlink()
        entitlements.write_bytes(plistlib.dumps({
            'com.apple.developer.associated-domains': ['webcredentials:callback.example.test'],
        }))
        result = subprocess.run(
            [sys.executable, '-m', 'tools.provider_readiness', str(catalog_release), catalog_pin,
             '--require-provider', 'canvas_instructor', '--canvas-entitlements', str(entitlements)],
            cwd=BASE, capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)['canvas_callback_hosts_missing_exact_entitlement_entries'], [])

        instructor_only_export = subprocess.run(
            [sys.executable, '-m', 'tools.provider_readiness', str(catalog_release), catalog_pin,
             '--require-provider', 'canvas_instructor',
             '--canvas-entitlements', str(entitlements), '--require-canvas-entitlements'],
            cwd=BASE, capture_output=True, text=True, timeout=10)
        self.assertEqual(instructor_only_export.returncode, 2, instructor_only_export.stderr)
        report = json.loads(instructor_only_export.stdout)
        self.assertEqual(report['pilot_missing'], ['canvas_instructor'])
        self.assertEqual(report['canvas_callback_entitlement_check'], 'no-configured-callback-hosts')
        self.assertFalse(report['canvas_https_callback_requires_app_association'])
        self.assertEqual(report['canvas_https_callback_hosts'], [])
        self.assertEqual(report['canvas_instructor_https_callback_hosts'], [])
        self.assertNotIn('canvas_callback_hosts_missing_exact_entitlement_entries', report)

        combined = subprocess.run(
            [sys.executable, '-m', 'tools.provider_readiness', str(catalog_release), catalog_pin,
             '--require-provider', 'canvas', '--require-provider', 'canvas_instructor',
             '--canvas-institution', 'example-school', '--canvas-entitlements', str(entitlements)],
            cwd=BASE, capture_output=True, text=True, timeout=10)
        self.assertEqual(combined.returncode, 2, combined.stderr)
        combined_report = json.loads(combined.stdout)
        self.assertEqual(combined_report['pilot_missing'], ['canvas_instructor'])
        self.assertEqual(combined_report['canvas_callback_hosts_missing_exact_entitlement_entries'],
                         ['publisher.example.test'])

        self.assertEqual(inspect_release(catalog_release, catalog_pin, canvas_institution='example-school')
                         ['canvas_https_callback_hosts'], ['publisher.example.test'])
        self.assertEqual(inspect_release(catalog_release, catalog_pin, canvas_institution='other-school')
                         ['canvas_https_callback_hosts'], [])
        self.assertEqual(preflight(catalog_release, catalog_pin, '--require-provider', 'canvas_instructor',
                                   '--canvas-institution', 'example-school'), (2, ['canvas_instructor']))
        self.assertEqual(preflight(catalog_release, catalog_pin, '--require-provider', 'canvas_instructor',
                                   '--canvas-institution', 'second-school'), (0, []))
        self.assertEqual(preflight(catalog_release, catalog_pin, '--require-provider', 'canvas',
                                   '--canvas-institution', 'example-school'), (0, []))
        self.assertEqual(preflight(catalog_release, catalog_pin, '--require-provider', 'canvas',
                                   '--canvas-institution', 'other-school'), (2, ['canvas']))
        self.assertEqual(preflight(release, digest, '--require-provider', 'canvas',
                                   '--canvas-institution', 'example-school'), (2, ['canvas']))
        missing_school = subprocess.run(
            [sys.executable, '-m', 'tools.provider_readiness', str(catalog_release), catalog_pin,
             '--require-provider', 'canvas', '--canvas-institution', 'other-school',
             '--canvas-entitlements', str(self.root / 'not-yet-exported.plist')],
            cwd=BASE, capture_output=True, text=True, timeout=10)
        self.assertEqual(missing_school.returncode, 2)
        self.assertEqual(missing_school.stderr, '')
        report = json.loads(missing_school.stdout)
        self.assertEqual(report['canvas'], 'missing-requested-institution')
        self.assertIsNone(report['canvas_selected_institution'])
        self.assertEqual(report['pilot_missing'], ['canvas'])
        self.assertNotIn('canvas_callback_hosts_missing_exact_entitlement_entries', report)
        restricted_release = self.root / 'canvas-without-course-list'
        restricted_catalog = json.loads(catalog)
        for institution in restricted_catalog['institutions']:
            scopes = institution['publisher']['scopes']
            scopes.remove('url:GET|/api/v1/courses')
            if not scopes:
                scopes.append('url:GET|/api/v1/courses/:id')
        restricted = json.dumps(restricted_catalog).encode()
        source_release.build_source_release(restricted_release, self.config, ORIGIN, self.key,
                                            canvas_catalog=restricted)
        restricted_pin = hashlib.sha256((restricted_release / 'release.json').read_bytes()).hexdigest()
        self.assertEqual(inspect_release(restricted_release, restricted_pin)['canvas'],
                         'missing-course-read-scope')
        self.assertEqual(preflight(restricted_release, restricted_pin, '--require-provider', 'canvas',
                                   '--canvas-institution', 'example-school'), (2, ['canvas']))
        mixed_release = self.root / 'canvas-mixed-course-scopes'
        mixed_catalog = json.loads(catalog)
        mixed_catalog['institutions'][0]['publisher']['scopes'] = ['url:GET|/api/v1/courses/:id']
        source_release.build_source_release(
            mixed_release, self.config, ORIGIN, self.key, canvas_catalog=json.dumps(mixed_catalog).encode())
        mixed_pin = hashlib.sha256((mixed_release / 'release.json').read_bytes()).hexdigest()
        self.assertEqual(preflight(mixed_release, mixed_pin, '--require-provider', 'canvas',
                                   '--canvas-entitlements', str(entitlements)), (0, []))
        self.assertEqual(inspect_release(mixed_release, mixed_pin)['canvas_https_callback_hosts'],
                         ['callback.example.test'])
        self.assertEqual(inspect_release(mixed_release, mixed_pin, canvas_institution='example-school')
                         ['canvas_https_callback_hosts'], [])

        split_release = self.root / 'canvas-split-instructor-scopes'
        split = json.loads(catalog)
        first, second = [row['publisher']['scopes'] for row in split['institutions']]
        first.append(second.pop())
        source_release.build_source_release(
            split_release, self.config, ORIGIN, self.key, canvas_catalog=json.dumps(split).encode(),
            workspace_publisher=dict(profile='workspace-desktop-publisher-v1',
                                     client_id='123-test.apps.googleusercontent.com',
                                     purposes=['gmail-send']))
        split_pin = hashlib.sha256((split_release / 'release.json').read_bytes()).hexdigest()
        self.assertEqual(preflight(split_release, split_pin, '--require-provider', 'canvas_instructor',
                                   '--require-provider', 'gmail_send'), (2, ['canvas_instructor']))
        self.assertEqual(preflight(split_release, split_pin, '--require-provider', 'canvas',
                                   '--require-provider', 'gmail_send'), (0, []))
        self.assertEqual(preflight(split_release, split_pin, '--require-professor-pilot'),
                         (2, ['canvas_instructor']))
        self.assertEqual(preflight(catalog_release, catalog_pin, '--require-professor-pilot',
                                   '--canvas-institution', 'second-school'), (2, ['gmail_send']))
        professor_release = self.root / 'professor-pilot'
        source_release.build_source_release(
            professor_release, self.config, ORIGIN, self.key, canvas_catalog=catalog,
            workspace_publisher=dict(profile='workspace-desktop-publisher-v1',
                                     client_id='123-test.apps.googleusercontent.com',
                                     purposes=['gmail-send']))
        professor_pin = hashlib.sha256((professor_release / 'release.json').read_bytes()).hexdigest()
        self.assertEqual(preflight(professor_release, professor_pin, '--require-professor-pilot',
                                   '--canvas-institution', 'second-school',
                                   '--canvas-entitlements', str(entitlements),
                                   '--require-canvas-entitlements'), (0, []))
        self.assertEqual(preflight(professor_release, professor_pin, '--require-professor-pilot',
                                   '--canvas-entitlements', str(entitlements),
                                   '--require-canvas-entitlements'), (2, ['canvas_instructor']))
        self.assertEqual(preflight(professor_release, professor_pin, '--require-professor-pilot',
                                   '--canvas-institution', 'example-school'), (2, ['canvas_instructor']))
        entitlements.write_bytes(plistlib.dumps({
            'com.apple.developer.associated-domains': ['applinks:callback.example.test'],
        }))
        wrong_service = subprocess.run(
            [sys.executable, '-m', 'tools.provider_readiness', str(professor_release), professor_pin,
             '--require-professor-pilot', '--canvas-institution', 'second-school',
             '--canvas-entitlements', str(entitlements), '--require-canvas-entitlements'],
            cwd=BASE, capture_output=True, text=True, timeout=10)
        self.assertEqual(wrong_service.returncode, 2, wrong_service.stderr)
        report = json.loads(wrong_service.stdout)
        self.assertEqual(report['pilot_missing'], [])
        self.assertEqual(report['canvas_callback_entitlement_check'], 'missing-entries')
        self.assertEqual(report['canvas_callback_hosts_missing_exact_entitlement_entries'],
                         ['callback.example.test'])


        install_only = self.root / 'discord-install-only'
        source_release.build_source_release(install_only, self.config, ORIGIN, self.key,
                                            discord_application_id=app)
        install_pin = hashlib.sha256((install_only / 'release.json').read_bytes()).hexdigest()
        self.assertEqual(inspect_release(install_only, install_pin)['discord'], 'missing-oauth-publisher')
        self.assertEqual(preflight(install_only, install_pin, '--require-provider', 'discord'),
                         (2, ['discord']))
        self.assertNotIn(app, repr(configured))
        self.assertFalse(self.config.exists())
        with self.assertRaises((RuntimeFault, ValueError)):
            inspect_release(release, '0' * 64)

    def test_canvas_catalog_changes_only_its_own_payload_module(self):
        from imperium.canvas_connection_setup import CanvasPublicClient

        client = CanvasPublicClient(
            ORIGIN, '1234', 'https://publisher.example.test/canvas',
            ('url:GET|/api/v1/courses',))
        catalog = json.dumps({
            'profile': 'canvas-institution-catalog-v1',
            'institutions': [{
                'key': 'pilot-school', 'label': 'Pilot School',
                'publisher': {'origin': client.origin, 'client_id': client.client_id,
                              'callback': client.callback, 'scopes': list(client.scopes)},
            }],
        }).encode()

        default = self.build()
        direct = source_release.build_source_release(
            self.root / 'direct', self.config, ORIGIN, self.key, canvas_client=client)
        selected = source_release.build_source_release(
            self.root / 'catalog', self.config, ORIGIN, self.key, canvas_catalog=catalog)

        module = 'imperium/canvas_institution_catalog.py'
        catalog_file = 'bundle/canvas-institution-catalog.json'
        self.assertEqual(default['payload_sha256'], direct['payload_sha256'])
        self.assertNotIn(module, default['payload_sha256'])
        self.assertNotIn(catalog_file, default['files_sha256'])
        self.assertNotIn(catalog_file, direct['files_sha256'])
        self.assertEqual(selected['files_sha256'][catalog_file], hashlib.sha256(catalog).hexdigest())
        self.assertNotIn('bundle/canvas-public-client.json', selected['files_sha256'])
        expected = dict(default['payload_sha256'])
        expected[module] = hashlib.sha256((BASE / module).read_bytes()).hexdigest()
        self.assertEqual(selected['payload_sha256'], expected)

    def test_combined_pilot_preflight_binds_canvas_school_and_reports_discord_configuration(self):
        import plistlib
        import sys

        catalog = json.dumps({
            'profile': 'canvas-institution-catalog-v1',
            'institutions': [
                {'key': school, 'label': label, 'publisher': {
                    'origin': f'https://{school}.instructure.example.test', 'client_id': '1234',
                    'callback': f'https://{school}.example.test/canvas',
                    'scopes': ['url:GET|/api/v1/courses'],
                }}
                for school, label in [('pilot-school', 'Pilot School'), ('other-school', 'Other School')]
            ],
        }).encode()
        entitlements = self.root / 'entitlements.plist'
        entitlements.write_bytes(plistlib.dumps({
            'com.apple.developer.associated-domains': ['webcredentials:pilot-school.example.test'],
        }))
        for configured, calendar, signed in ((False, False, False), (True, False, False),
                                               (True, True, False), (True, True, True)):
            with self.subTest(discord_publisher=configured, calendar=calendar, signed_installation=signed):
                release = self.root / f'combined-{configured}-{calendar}-{signed}'
                source_release.build_source_release(
                    release, self.config, ORIGIN, self.key, canvas_catalog=catalog,
                    workspace_publisher={'profile': 'workspace-desktop-publisher-v1',
                                         'client_id': '123-test.apps.googleusercontent.com',
                                         'purposes': ['gmail-inbox', 'calendar-read'] if calendar else ['gmail-inbox']},
                    discord_application_id='123456789012345678',
                    discord_oauth_publisher={
                        'origin': 'https://publisher.example.test',
                        'callback_path': '/discord/callback',
                        **({'signed_installation': True} if signed else {}),
                    } if configured else None,
                )
                pin = hashlib.sha256((release / 'release.json').read_bytes()).hexdigest()
                command = [sys.executable, '-m', 'tools.provider_readiness', str(release), pin,
                     '--require-provider', 'gmail_inbox', '--require-provider', 'canvas',
                     '--require-provider', 'discord', '--canvas-institution', 'pilot-school',
                     '--canvas-entitlements', str(entitlements)]
                result = subprocess.run(command, cwd=BASE, capture_output=True, text=True, timeout=10)
                self.assertEqual(result.returncode, 0 if configured else 2, result.stderr)
                report = json.loads(result.stdout)
                self.assertEqual(report['pilot_missing'], [] if configured else ['discord'])
                self.assertEqual(report['canvas_https_callback_hosts'], ['pilot-school.example.test'])
                self.assertEqual(report['canvas_callback_hosts_missing_exact_entitlement_entries'], [])
                self.assertEqual(report['canvas_callback_entitlement_check'], 'matched-export')
                self.assertFalse(report['native_package_verified'])
                self.assertFalse(report['live_authorization_verified'])
                with_calendar = subprocess.run(
                    [*command, '--require-provider', 'calendar', '--require-canvas-entitlements'],
                    cwd=BASE, capture_output=True, text=True, timeout=10)
                missing = ([] if configured else ['discord']) + ([] if calendar else ['calendar'])
                self.assertEqual(with_calendar.returncode, 2 if missing else 0, with_calendar.stderr)
                calendar_report = json.loads(with_calendar.stdout)
                self.assertEqual(calendar_report['pilot_missing'], missing)
                self.assertEqual(calendar_report['canvas_callback_entitlement_check'], 'matched-export')
                if calendar:
                    no_school = subprocess.run(
                        [sys.executable, '-m', 'tools.provider_readiness', str(release), pin,
                         '--require-provider', 'canvas', '--require-provider', 'gmail_inbox',
                         '--require-provider', 'calendar', '--require-provider', 'discord',
                         '--canvas-entitlements', str(entitlements), '--require-canvas-entitlements'],
                        cwd=BASE, capture_output=True, text=True, timeout=10)
                    self.assertEqual(no_school.returncode, 2, no_school.stderr)
                    report = json.loads(no_school.stdout)
                    self.assertEqual(report['canvas'], 'missing-selected-institution')
                    self.assertEqual(report['pilot_missing'], ['canvas'])
                    self.assertEqual(report['canvas_https_callback_hosts'], [])
                    self.assertFalse(report['canvas_https_callback_requires_app_association'])
                    self.assertEqual(report['canvas_callback_entitlement_check'], 'no-configured-callback-hosts')
                if configured:
                    combined_pilot = subprocess.run(
                        [sys.executable, '-m', 'tools.provider_readiness', str(release), pin,
                         '--require-connector-pilot', '--canvas-institution', 'pilot-school',
                         '--canvas-entitlements', str(entitlements), '--require-canvas-entitlements'],
                        cwd=BASE, capture_output=True, text=True, timeout=10)
                    missing = [] if calendar else ['calendar']
                    self.assertEqual(combined_pilot.returncode, 2 if missing else 0, combined_pilot.stderr)
                    pilot_report = json.loads(combined_pilot.stdout)
                    self.assertEqual(pilot_report['pilot_missing'], missing)
                    self.assertEqual(pilot_report['canvas'], 'configured')
                    self.assertEqual(pilot_report['canvas_selected_institution'], {
                        'key': 'pilot-school', 'label': 'Pilot School', 'domain': 'pilot-school.instructure.example.test',
                    })
                    self.assertEqual(pilot_report['canvas_instructor'], 'missing-instructor-read-scopes')
                    self.assertEqual(pilot_report['canvas_callback_entitlement_check'], 'matched-export')
                    self.assertFalse(pilot_report['live_authorization_verified'])
                    self.assertFalse(pilot_report['native_package_verified'])
                    signed_pilot = subprocess.run(
                        [sys.executable, '-m', 'tools.provider_readiness', str(release), pin,
                         '--require-connector-pilot', '--require-discord-installation',
                         '--canvas-institution', 'pilot-school',
                         '--canvas-entitlements', str(entitlements), '--require-canvas-entitlements'],
                        cwd=BASE, capture_output=True, text=True, timeout=10)
                    self.assertEqual(signed_pilot.returncode, 0 if signed else 2, signed_pilot.stderr)
                    self.assertEqual(json.loads(signed_pilot.stdout)['pilot_missing'],
                                     [*missing, *([] if signed else ['discord_signed_installation'])])
                if configured:
                    no_school = subprocess.run(
                        [sys.executable, '-m', 'tools.provider_readiness', str(release), pin,
                         '--require-pilot'], cwd=BASE, capture_output=True, text=True, timeout=10)
                    self.assertEqual(no_school.returncode, 2, no_school.stderr)
                    self.assertEqual(json.loads(no_school.stdout)['pilot_missing'], ['canvas'])
                    combined_no_school = subprocess.run(
                        [sys.executable, '-m', 'tools.provider_readiness', str(release), pin,
                         '--require-connector-pilot'],
                        cwd=BASE, capture_output=True, text=True, timeout=10)
                    self.assertEqual(combined_no_school.returncode, 2, combined_no_school.stderr)
                    self.assertEqual(json.loads(combined_no_school.stdout)['pilot_missing'],
                                     ['canvas'] if calendar else ['canvas', 'calendar'])
                    entitlements.write_bytes(plistlib.dumps({
                        'com.apple.developer.associated-domains': ['webcredentials:other-school.example.test'],
                    }))
                    result = subprocess.run(command, cwd=BASE, capture_output=True, text=True, timeout=10)
                    self.assertEqual(result.returncode, 2, result.stderr)
                    report = json.loads(result.stdout)
                    self.assertEqual(report['canvas_callback_entitlement_check'], 'missing-entries')
                    if calendar:
                        strict = subprocess.run(
                            [*command, '--require-provider', 'calendar', '--require-canvas-entitlements'],
                            cwd=BASE, capture_output=True, text=True, timeout=10)
                        self.assertEqual(strict.returncode, 2, strict.stderr)
                        strict_report = json.loads(strict.stdout)
                        self.assertEqual(strict_report['pilot_missing'], [])
                        self.assertEqual(strict_report['canvas_callback_entitlement_check'], 'missing-entries')
                        self.assertEqual(strict_report['canvas_callback_hosts_missing_exact_entitlement_entries'],
                                         ['pilot-school.example.test'])
                    unchecked = subprocess.run(command[:-2], cwd=BASE, capture_output=True,
                                               text=True, timeout=10)
                    self.assertEqual(unchecked.returncode, 0, unchecked.stderr)
                    self.assertEqual(json.loads(unchecked.stdout)['canvas_callback_entitlement_check'],
                                     'export-not-supplied')
                    required = subprocess.run(
                        [*command[:-2], '--require-canvas-entitlements'],
                        cwd=BASE, capture_output=True, text=True, timeout=10)
                    self.assertEqual(required.returncode, 2, required.stderr)
                    self.assertEqual(json.loads(required.stdout)['canvas_callback_entitlement_check'],
                                     'export-not-supplied')
                    entitlements.write_bytes(plistlib.dumps({
                        'com.apple.developer.associated-domains': ['webcredentials:pilot-school.example.test'],
                    }))
                    matched = subprocess.run(
                        [*command, '--require-canvas-entitlements'],
                        cwd=BASE, capture_output=True, text=True, timeout=10)
                    self.assertEqual(matched.returncode, 0, matched.stderr)
                    matched_report = json.loads(matched.stdout)
                    self.assertEqual(matched_report['pilot_missing'], [])
                    self.assertEqual(matched_report['canvas_callback_hosts_missing_exact_entitlement_entries'], [])

    def test_connector_preflight_refuses_modified_reviewed_release(self):
        import sys

        self.build()
        digest = hashlib.sha256((self.release / 'release.json').read_bytes()).hexdigest()
        command = [sys.executable, '-m', 'tools.provider_readiness', str(self.release), digest,
                   '--require-provider', 'gmail_inbox']
        for relative_path in ('bundle/start-imperium', 'payload/ui/app.js'):
            with self.subTest(path=relative_path):
                path = self.release / relative_path
                original = path.read_bytes()
                try:
                    path.write_bytes(original + b'\nprivate synthetic marker\n')
                    result = subprocess.run(command, cwd=BASE, capture_output=True, text=True, timeout=10)
                    self.assertEqual(result.returncode, 1)
                    self.assertEqual(result.stdout, '')
                    self.assertEqual(result.stderr, 'Provider configuration inspection refused.\n')
                    self.assertFalse(self.config.exists())
                finally:
                    path.write_bytes(original)

    def test_combined_pilot_builds_native_package_with_reviewed_discord_controller(self):
        self.check_combined_pilot_package(signed_installation=True)

    def test_packaged_workspace_recovers_after_synthetic_consent(self):
        self.check_combined_pilot_package(synthetic_transport=True)

    def check_combined_pilot_package(self, *, synthetic_transport=False, signed_installation=False):
        from imperium.canvas_connection_setup import CanvasPublicClient
        from tools import build_native_shell

        canvas = CanvasPublicClient(ORIGIN, '1234', 'https://publisher.example.test/canvas/callback',
                                    ('url:GET|/api/v1/courses',))
        source = BASE
        if synthetic_transport:
            source = self.copied_source()
            for name in (source_release.CALENDAR_PYTHON_FILE, source_release.INBOX_PYTHON_FILE, 'discord_install.py'):
                shutil.copyfile(BASE / 'imperium' / name, source / 'imperium' / name)
            path = source / 'imperium/gmail_authorization.py'
            data = path.read_text()
            fixture = '''def HTTPSConnection(host, *, timeout):
    class Response:
        status = 200

        def getheader(self, name):
            return 'application/json' if name == 'Content-Type' else None

        def read(self, limit):
            return json.dumps(payload).encode()

    class Connection:
        def request(self, method, path, body=None, headers=None):
            nonlocal payload
            if host == 'oauth2.googleapis.com' and method == 'POST' and path == '/token':
                code = dict(parse_qsl(body))['code']
                if code not in ('partial-fixture', 'full-fixture'):
                    raise ValueError('Unexpected synthetic consent')
                scopes = [SCOPES[0], SCOPES[1], 'https://www.googleapis.com/auth/gmail.metadata']
                if code == 'full-fixture':
                    scopes.append('https://www.googleapis.com/auth/calendar.events.owned.readonly')
                payload = dict(access_token=code, scope=' '.join(scopes), expires_in=600, token_type='Bearer')
            elif host == 'openidconnect.googleapis.com' and method == 'GET' and path == '/v1/userinfo':
                token = headers.get('Authorization')
                if token == 'Bearer partial-fixture':
                    payload = dict(sub='first-subject', email='first@example.test', email_verified=True)
                elif token == 'Bearer full-fixture':
                    payload = dict(sub='replacement-subject', email='replacement@example.test', email_verified=True)
                else:
                    raise ValueError('Unexpected synthetic account token')
            elif (host == 'gmail.googleapis.com' and method == 'GET'
                    and headers.get('Authorization') in ('Bearer partial-fixture', 'Bearer full-fixture')):
                route = urlsplit(path)
                if route.path == '/gmail/v1/users/me/messages':
                    payload = dict(messages=[dict(id='fixture-header')])
                elif route.path == '/gmail/v1/users/me/messages/fixture-header':
                    payload = dict(id='fixture-header', internalDate='1900000000000', labelIds=['INBOX'],
                                   payload=dict(headers=[dict(name='Subject', value='Synthetic subject')],
                                                body=dict(data='excluded-body')))
                else:
                    raise ValueError('Unexpected synthetic inbox route')
            elif (host == 'www.googleapis.com' and method == 'GET'
                    and path.startswith('/calendar/v3/calendars/primary/events?')
                    and headers.get('Authorization') == 'Bearer full-fixture'):
                payload = dict(kind='calendar#events', timeZone='UTC', items=[])
            else:
                raise ValueError('Unexpected synthetic provider request')

        def getresponse(self):
            return Response()

        def close(self):
            pass

    payload = None
    return Connection()
'''
            self.assertEqual(data.count('from http.client import HTTPSConnection'), 1)
            path.write_text(data.replace('from http.client import HTTPSConnection', fixture))
        discord = dict(origin='https://publisher.example.test', callback_path='/discord/callback')
        if signed_installation:
            discord['signed_installation'] = True
        with patch.object(native_setup, 'PROTOTYPE', source):
            source_release.build_source_release(
                self.release, self.config, ORIGIN, self.key, canvas_client=canvas,
                workspace_publisher=dict(profile='workspace-desktop-publisher-v1',
                                         client_id='123-test.apps.googleusercontent.com', purposes=['gmail-inbox', 'calendar-read']),
                discord_application_id='123456789012345678',
                discord_oauth_publisher=discord)
        digest = hashlib.sha256((self.release / 'release.json').read_bytes()).hexdigest()
        module = 'imperium/discord_install.py'
        # Synthetic pins exercise the builder. The release workflow still requires independent review.
        pins = {name: hashlib.sha256((BASE / name).read_bytes()).hexdigest()
                for name in (*build_native_shell.SOURCE_FILES, module)}
        app = self.root / 'Pilot.app'
        state = self.root / 'state'
        with self.assertRaises(ValueError):
            build_native_shell.build(app, self.release, digest, state,
                                     {key: value for key, value in pins.items() if key != module})
        self.assertFalse(app.exists())

        result = build_native_shell.build(app, self.release, digest, state, pins)
        resources = app / 'Contents/Resources'
        review = json.loads((resources / 'review.json').read_bytes())
        self.assertEqual(review['record_sha256'], digest)
        self.assertEqual(review['controller_sha256'][module], pins[module])
        self.assertEqual(hashlib.sha256((resources / 'controller' / module).read_bytes()).hexdigest(),
                         pins[module])
        self.assertTrue(os.access(app / 'Contents/MacOS/ImperiumShell', os.X_OK))
        self.assertFalse(result['installation_performed'])
        self.assertFalse(state.exists())

        command = ['/usr/bin/python3', '-I', '-S', '-B', str(resources / 'bootstrap.py'),
                   result['review_sha256'], result['completion_sha256']]
        with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, env={}, cwd='/') as controller:
            def receive():
                self.assertTrue(select.select([controller.stdout], [], [], 10)[0])
                return json.loads(controller.stdout.readline())

            def send(packet, prefix=b''):
                controller.stdin.write(prefix + json.dumps(packet).encode() + b'\n')
                controller.stdin.flush()
                return receive()

            try:
                self.assertEqual(receive()['status']['phase'], 'stopped')
                started = send({'id': 1, 'command': 'start'})
                self.assertTrue(started['ok'], started)
                target = started['status']['url']
                from urllib.parse import parse_qs, urlencode, urlsplit

                url = urlsplit(target)
                from contextlib import closing

                with closing(http.client.HTTPConnection(url.hostname, url.port, timeout=3)) as connection:
                    connection.request('GET', '/')
                    page = connection.getresponse().read()
                    self.assertIn(b'content="canvas google-workspace workspace-gmail-inbox workspace-calendar-read"', page)
                    self.assertIn(b'name="imperium-discord-oauth" content="available"', page)
                    capability = b'available' if signed_installation else b''
                    self.assertIn(b'name="imperium-discord-signed-installation" content="' + capability + b'"', page)
                    self.assertIn(b'id="setup-google-description"', page)
                    self.assertTrue(b'name="imperium-canvas-instructor" content=""' in page)
                    self.assertIn(b'id="setup-workspace-connect"', page)
                    self.assertIn(b'<button  type="button" id="setup-discord-connect">', page)
                    self.assertIn(b'<p id="setup-discord-scope" hidden>Sign in to approve VANCE on Discord.', page)
                    self.assertNotIn(b'__IMPERIUM_DISCORD_OAUTH_HIDDEN__', page)
                discord = send({'id': 2, 'command': 'canvas-auth', 'op': 'discord-check',
                                'profile': 'owned-canvas-auth-request-v1'}, b'@cvauth ')
                self.assertTrue(discord['ok'], discord)
                self.assertEqual(discord['result'], {'phase': 'disconnected'})
                context = send({'id': 3, 'command': 'canvas-auth', 'op': 'context',
                                'profile': 'owned-canvas-auth-request-v1'}, b'@cvauth ')
                self.assertTrue(context['ok'], context)
                self.assertEqual(context['result']['publisher']['origin'], ORIGIN)
                owner = context['result']['owner_generation']
                for identifier, operation in ((4, 'status'), (5, 'workspace-status')):
                    reply = send({'id': identifier, 'command': 'canvas-auth', 'op': operation,
                                  'profile': 'owned-canvas-auth-request-v1',
                                  'owner_generation': owner}, b'@cvauth ')
                    self.assertTrue(reply['ok'], reply)
                    self.assertEqual(reply['result']['phase'], 'disconnected')
                    if operation == 'workspace-status':
                        self.assertEqual(reply['result']['requested_purposes'], ['gmail-inbox', 'calendar-read'])
                        self.assertEqual(reply['result']['granted_purposes'], [])
                from tools.runtime_control import canvas_request

                with self.assertRaises(ValueError):
                    canvas_request({'id': 6, 'command': 'canvas-auth', 'op': 'workspace-begin',
                                    'profile': 'owned-canvas-auth-request-v1', 'owner_generation': owner,
                                    'generation': 0, 'human_confirmed': False})

                for identifier, operation, host, client_id in (
                        (6, 'begin', urlsplit(ORIGIN).hostname, '1234'),
                        (7, 'workspace-begin', 'accounts.google.com', '123-test.apps.googleusercontent.com')):
                    reply = send({'id': identifier, 'command': 'canvas-auth', 'op': operation,
                                  'profile': 'owned-canvas-auth-request-v1', 'owner_generation': owner,
                                  'generation': 0, 'human_confirmed': True}, b'@cvauth ')
                    self.assertTrue(reply['ok'], reply)
                    authorization = urlsplit(reply['result']['authorization_url'])
                    query = parse_qs(authorization.query)
                    self.assertEqual((authorization.scheme, authorization.hostname), ('https', host))
                    self.assertEqual(query['client_id'], [client_id])
                    self.assertEqual(query['code_challenge_method'], ['S256'])
                    if operation == 'begin':
                        self.assertEqual(authorization.netloc, urlsplit(ORIGIN).netloc)
                        self.assertEqual(authorization.path, '/login/oauth2/auth')
                        self.assertEqual(query['redirect_uri'], [canvas.callback])
                        self.assertEqual(query['scope'], ['url:GET|/api/v1/courses'])
                        self.assertNotIn('access_type', query)
                        canvas_query = query
                    else:
                        self.assertEqual(urlsplit(query['redirect_uri'][0]).hostname, '127.0.0.1')
                        scopes, = query['scope']
                        self.assertCountEqual(scopes.split(), [
                            'openid', 'https://www.googleapis.com/auth/userinfo.email',
                            'https://www.googleapis.com/auth/gmail.metadata',
                            'https://www.googleapis.com/auth/calendar.events.owned.readonly',
                        ])
                        self.assertNotIn('access_type', query)

                callback = urlsplit(query['redirect_uri'][0])
                denial = urlencode(dict(state=query['state'][0], error='access_denied'))
                with closing(http.client.HTTPConnection(callback.hostname, callback.port, timeout=3)) as browser:
                    browser.request('GET', callback.path + '?' + denial)
                    response = browser.getresponse()
                    self.assertEqual(response.status, 400)
                    response.read()

                def auth(identifier, operation, **fields):
                    return send(dict(id=identifier, command='canvas-auth', op=operation,
                                     profile='owned-canvas-auth-request-v1',
                                     owner_generation=owner, **fields), b'@cvauth ')

                denied = auth(8, 'workspace-status')['result']
                self.assertEqual(denied['phase'], 'consent-declined')
                self.assertEqual(denied['granted_purposes'], [])
                retried = auth(9, 'workspace-begin', generation=denied['generation'],
                               human_confirmed=True)['result']
                retry_query = parse_qs(urlsplit(retried['authorization_url']).query)
                self.assertNotEqual(retry_query['state'], query['state'])
                self.assertNotEqual(retry_query['code_challenge'], query['code_challenge'])
                self.assertEqual(auth(10, 'status')['result']['phase'], 'authorizing')
                self.assertEqual(send({'id': 11, 'command': 'canvas-auth', 'op': 'discord-check',
                                       'profile': 'owned-canvas-auth-request-v1'},
                                      b'@cvauth ')['result'], {'phase': 'disconnected'})
                canvas_denial = urlencode(dict(state=canvas_query['state'][0], error='access_denied'))
                canvas_denied = auth(12, 'callback', callback_url=canvas_query['redirect_uri'][0] + '?' + canvas_denial)
                self.assertTrue(canvas_denied['ok'], canvas_denied)
                self.assertEqual(canvas_denied['result']['phase'], 'declined')
                self.assertEqual(auth(13, 'workspace-status')['result']['phase'], 'awaiting-consent')
                # The first listener is retired. Its state is invalid even on the new listener.
                retry_callback = urlsplit(retry_query['redirect_uri'][0])
                with closing(http.client.HTTPConnection(retry_callback.hostname, retry_callback.port,
                                                        timeout=3)) as browser:
                    browser.request('GET', retry_callback.path + '?' + denial)
                    response = browser.getresponse()
                    self.assertEqual(response.status, 400)
                    response.read()
                self.assertEqual(auth(14, 'workspace-status')['result']['phase'], 'awaiting-consent')
                retry_denial = urlencode(dict(state=retry_query['state'][0], error='access_denied'))
                with closing(http.client.HTTPConnection(retry_callback.hostname, retry_callback.port,
                                                        timeout=3)) as browser:
                    browser.request('GET', retry_callback.path + '?' + retry_denial)
                    response = browser.getresponse()
                    self.assertEqual(response.status, 400)
                    response.read()
                retry_status = auth(15, 'workspace-status')['result']
                self.assertEqual(retry_status['phase'], 'consent-declined')
                self.assertEqual(retry_status['generation'], retried['generation'])
                self.assertEqual(retry_status['granted_purposes'], [])
                pending_canvas = auth(16, 'begin', generation=canvas_denied['result']['generation'],
                                      human_confirmed=True)
                self.assertTrue(pending_canvas['ok'], pending_canvas)
                pending_query = parse_qs(urlsplit(pending_canvas['result']['authorization_url']).query)
                old_callback = pending_query['redirect_uri'][0] + '?' + urlencode(
                    dict(state=pending_query['state'][0], error='access_denied'))
                self.assertEqual(send({'id': 17, 'command': 'stop'})['status']['phase'], 'stopped')
                restarted = send({'id': 18, 'command': 'start'})
                self.assertTrue(restarted['ok'], restarted)
                stale = auth(19, 'workspace-status')
                self.assertFalse(stale['ok'], stale)
                context = send({'id': 20, 'command': 'canvas-auth', 'op': 'context',
                                'profile': 'owned-canvas-auth-request-v1'}, b'@cvauth ')
                self.assertTrue(context['ok'], context)
                self.assertNotEqual(context['result']['owner_generation'], owner)
                owner = context['result']['owner_generation']
                workspace = auth(21, 'workspace-status')
                self.assertTrue(workspace['ok'], workspace)
                self.assertEqual(workspace['result']['phase'], 'disconnected')
                self.assertEqual(workspace['result']['requested_purposes'], ['gmail-inbox', 'calendar-read'])
                self.assertEqual(workspace['result']['granted_purposes'], [])
                canvas = auth(22, 'status')
                self.assertTrue(canvas['ok'], canvas)
                self.assertEqual(canvas['result']['phase'], 'disconnected')
                stale_callback = auth(23, 'callback', callback_url=old_callback)
                self.assertFalse(stale_callback['ok'], stale_callback)
                refused_preview = auth(24, 'workspace-inbox-read-headers',
                                       generation=workspace['result']['generation'],
                                       human_confirmed=True)
                self.assertFalse(refused_preview['ok'], refused_preview)
                self.assertIsNone(refused_preview['result'])
                refused_calendar = auth(25, 'workspace-calendar-read',
                                        generation=workspace['result']['generation'],
                                        start='2030-03-10T06:00:00Z', end='2030-03-11T05:00:00Z',
                                        human_confirmed=True)
                self.assertFalse(refused_calendar['ok'], refused_calendar)
                self.assertIsNone(refused_calendar['result'])
                self.assertEqual(auth(26, 'workspace-status')['result'], workspace['result'])
                next_id = 27
                if synthetic_transport:
                    def consent(identifier, generation, code):
                        begin = auth(identifier, 'workspace-begin', generation=generation, human_confirmed=True)
                        self.assertTrue(begin['ok'], begin)
                        query = parse_qs(urlsplit(begin['result']['authorization_url']).query)
                        callback = urlsplit(query['redirect_uri'][0])
                        with closing(http.client.HTTPConnection(callback.hostname, callback.port, timeout=3)) as browser:
                            browser.request('GET', callback.path + '?' + urlencode(
                                dict(state=query['state'][0], code=code)))
                            with closing(browser.getresponse()) as response:
                                self.assertEqual(response.status, 200)
                                response.read()
                        return auth(identifier + 1, 'workspace-status')['result']

                    partial = consent(27, workspace['result']['generation'], 'partial-fixture')
                    self.assertEqual(partial['email'], 'first@example.test')
                    self.assertEqual(partial['granted_purposes'], ['gmail-inbox'])
                    window = dict(start='2030-03-10T06:00:00Z', end='2030-03-11T05:00:00Z',
                                  human_confirmed=True)
                    self.assertFalse(auth(29, 'workspace-calendar-read', generation=partial['generation'],
                                          **window)['ok'])
                    disconnected = auth(30, 'workspace-disconnect', generation=partial['generation'],
                                        human_confirmed=True)['result']
                    current = consent(31, disconnected['generation'], 'full-fixture')
                    self.assertEqual(current['email'], 'replacement@example.test')
                    self.assertEqual(current['granted_purposes'], ['gmail-inbox', 'calendar-read'])
                    self.assertFalse(auth(33, 'workspace-calendar-read', generation=partial['generation'],
                                          **window)['ok'])
                    read = auth(34, 'workspace-calendar-read', generation=current['generation'], **window)
                    self.assertTrue(read['ok'], read)
                    self.assertTrue(read['result']['usable_complete'])
                    refused = auth(35, 'workspace-inbox-read-headers',
                                   generation=partial['generation'], human_confirmed=True)
                    self.assertFalse(refused['ok'], refused)
                    self.assertIsNone(refused['result'])
                    with self.assertRaises(ValueError):
                        canvas_request(dict(id=36, command='canvas-auth', op='workspace-inbox-read-headers',
                                            profile='owned-canvas-auth-request-v1', owner_generation=owner,
                                            generation=current['generation'], human_confirmed=False))
                    inbox = auth(37, 'workspace-inbox-read-headers',
                                 generation=current['generation'], human_confirmed=True)
                    self.assertTrue(inbox['ok'], inbox)
                    self.assertEqual(inbox['result']['rows'][0]['subject_header'], 'Synthetic subject')
                    self.assertNotIn('excluded-body', repr(inbox))
                    pending = auth(38, 'begin', generation=canvas['result']['generation'], human_confirmed=True)
                    self.assertTrue(pending['ok'], pending)
                    canvas_setup = pending['result']
                    retired = auth(39, 'workspace-disconnect', generation=current['generation'], human_confirmed=True)
                    self.assertTrue(retired['ok'], retired)
                    self.assertEqual(retired['result']['phase'], 'disconnected')
                    self.assertEqual(auth(40, 'status')['result']['generation'], canvas_setup['generation'])
                    self.assertEqual(auth(41, 'status')['result']['phase'], 'authorizing')
                    restored = consent(42, retired['result']['generation'], 'full-fixture')
                    canceled = auth(44, 'cancel', generation=canvas_setup['generation'])
                    self.assertTrue(canceled['ok'], canceled)
                    self.assertEqual(canceled['result']['phase'], 'disconnected')
                    self.assertEqual(auth(45, 'workspace-status')['result'], restored)
                    self.assertEqual(restored['email'], current['email'])
                    self.assertGreater(restored['generation'], current['generation'])
                    for identifier, operation, fields in (
                            (46, 'workspace-calendar-read', window),
                            (47, 'workspace-inbox-read-headers', {'human_confirmed': True})):
                        stale = auth(identifier, operation, generation=current['generation'], **fields)
                        self.assertFalse(stale['ok'], stale)
                        self.assertIsNone(stale['result'])
                    self.assertTrue(auth(48, 'workspace-calendar-read', generation=restored['generation'],
                                         **window)['ok'])
                    self.assertTrue(auth(49, 'workspace-inbox-read-headers', generation=restored['generation'],
                                         human_confirmed=True)['ok'])
                    stale_disconnect = auth(50, 'workspace-disconnect',
                                            generation=current['generation'], human_confirmed=True)
                    self.assertFalse(stale_disconnect['ok'], stale_disconnect)
                    self.assertEqual(auth(51, 'workspace-status')['result'], restored)
                    next_id = 52
                verification = send({'id': next_id, 'command': 'canvas-auth', 'op': 'discord-install-check',
                                     'profile': 'owned-canvas-auth-request-v1'}, b'@cvauth ')
                self.assertEqual(verification['ok'], signed_installation)
                if signed_installation:
                    self.assertEqual(verification['result'], {'phase': 'disconnected'})
                next_id += 1
                self.assertEqual(send({'id': next_id, 'command': 'stop'})['status']['phase'], 'stopped')
                controller.stdin.close()
                self.assertEqual(controller.wait(timeout=10), 0)
            finally:
                if controller.poll() is None:
                    controller.kill()
                    controller.wait(timeout=5)

    def test_later_development_edits_do_not_change_or_break_snapshot(self):
        source=self.copied_source()
        with patch.object(native_setup,'PROTOTYPE',source):v=self.build()
        (source/'imperium/web.py').write_text('raise RuntimeError("CHANGED DEV")')
        (source/'ui/app.js').write_text('CHANGED DEV')
        shutil.rmtree(source)
        self.run_server()
        for name,digest in v['payload_sha256'].items():self.assertEqual(hashlib.sha256((self.release/'payload'/name).read_bytes()).hexdigest(),digest)
    def test_payload_changes_extra_paths_and_symlinks_refuse_before_runtime(self):
        self.build();payload=self.release/'payload'
        cases=[('ui/app.js',b'CHANGED'),('fixtures/day.json',b'{}'),('imperium/web.py',b'raise Exception()')]
        def refused():
            r=subprocess.run([str(self.release/'bundle/start-imperium'),str(self.root/'state')],capture_output=True,timeout=5)
            self.assertEqual((r.returncode,r.stdout,r.stderr),(1,b'',b''));self.assertFalse(self.config.exists())
        for name,data in cases:
            p=payload/name;old=p.read_bytes();p.write_bytes(data)
            try:refused()
            finally:p.write_bytes(old)
        extra=payload/'unexpected';extra.mkdir()
        try:refused()
        finally:extra.rmdir()
        extra.symlink_to(self.root,target_is_directory=True)
        try:refused()
        finally:extra.unlink()
        os.mkfifo(extra)
        try:refused()
        finally:extra.unlink()
    def test_python_symlink_to_fifo_refused_before_hash_read(self):
        self.build();target=self.release/'payload/imperium/web.py';target.unlink()
        fifo=self.root/'owned-fifo';os.mkfifo(fifo);target.symlink_to(fifo)
        r=subprocess.run([str(self.release/'bundle/start-imperium'),str(self.root/'state')],capture_output=True,timeout=3)
        self.assertEqual((r.returncode,r.stdout,r.stderr),(1,b'',b''));self.assertFalse(self.config.exists())
    def test_completion_record_closed_bounded_regular_and_matching_before_launch(self):
        self.build();marker=self.release/'release.json';raw=marker.read_bytes();v=json.loads(raw)
        def refused():
            r=subprocess.run([str(self.release/'bundle/start-imperium'),str(self.root/'state')],capture_output=True,timeout=5)
            self.assertEqual((r.returncode,r.stdout,r.stderr),(1,b'',b''));self.assertFalse(self.config.exists())
        variants=[b'{',b'x'*262145,json.dumps(dict(v,extra=True)).encode(),json.dumps(dict(v,permission_issued=True)).encode(),json.dumps(dict(v,status=v['status']+'x')).encode(),json.dumps(dict(v,payload_sha256={})).encode(),raw[:-2]+b',"status":"duplicate"}']
        for index, data in enumerate(variants):
            with self.subTest(completion_variant=index):
                marker.write_bytes(data);refused()
        marker.unlink();refused();os.mkfifo(marker);refused();marker.unlink()
        other=self.root/'record-copy';other.write_bytes(raw);marker.symlink_to(other);refused();marker.unlink()
        marker.write_bytes(raw)
        stray=self.release/'payload/release.json';stray.write_bytes(raw);refused();stray.unlink()
        self.run_server()
    def test_source_symlink_fifo_missing_extra_module_refuse_before_stage(self):
        source=self.copied_source();target=source/'ui/app.js';original=target.read_bytes()
        with patch.object(native_setup,'PROTOTYPE',source):
            for mode in ['symlink','fifo','missing']:
                target.unlink()
                if mode=='symlink':target.symlink_to(source/'ui/index.html')
                elif mode=='fifo':os.mkfifo(target)
                with self.assertRaises(RuntimeFault) as caught:self.build()
                self.assertEqual(str(caught.exception),'source-release-assets');self.assertFalse(self.release.exists())
                if target.exists() or target.is_symlink():target.unlink()
                target.write_bytes(original)
            extra=source/'imperium/unreviewed.py';extra.write_text('')
            with self.assertRaises(RuntimeFault):self.build()
            self.assertFalse(self.release.exists())
    def test_destination_and_config_refusals_preserve_existing_data(self):
        self.release.mkdir();(self.release/'sentinel').write_text('KEEP')
        with self.assertRaises(FileExistsError):self.build()
        self.assertEqual((self.release/'sentinel').read_text(),'KEEP')
        for dest,config in [('relative',self.config),(self.root/'other',self.root/'other/private'),(self.root/'other','/'),(BASE/'imperium/no-stage',self.config)]:
            with self.assertRaises(RuntimeFault):source_release.build_source_release(dest,config,ORIGIN,self.key)
        self.assertFalse((self.root/'other').exists())
    def test_partial_stage_has_no_success_marker_and_opaque_error(self):
        original=source_release._write
        def fail(path,data):
            if path.name=='app.js':raise OSError('PRIVATE_CANARY')
            return original(path,data)
        with patch.object(source_release,'_write',side_effect=fail):
            with self.assertRaises(RuntimeFault) as caught:self.build()
        self.assertIsNone(caught.exception.__context__);self.assertNotIn('PRIVATE_CANARY',str(caught.exception))
        self.assertFalse((self.release/'release.json').exists());self.assertTrue((self.release/'README.md').read_text().startswith('# INCOMPLETE'));self.assertFalse(self.config.exists())

if __name__=='__main__':unittest.main()
