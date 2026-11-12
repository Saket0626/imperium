"""Validate the Discord user-install destination and authority."""
import unittest
from urllib.parse import parse_qs, urlsplit

from imperium.discord_install import user_install_url


class DiscordInstallTests(unittest.TestCase):
    def test_install_is_bound_to_the_reviewed_application_and_user_context(self):
        target = urlsplit(user_install_url('123456789012345678'))
        self.assertEqual((target.scheme, target.netloc, target.path, target.fragment),
                         ('https', 'discord.com', '/oauth2/authorize', ''))
        self.assertEqual(parse_qs(target.query), {
            'client_id': ['123456789012345678'],
            'integration_type': ['1'],
            'scope': ['applications.commands'],
        })

    def test_refuses_malformed_publisher_ids(self):
        for value in (None, 123456789012345678, '123456789012345678&scope=bot',
                      '000000000000000000', '18446744073709551616'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                user_install_url(value)


class DiscordInstallationEvidenceTests(unittest.TestCase):
    def test_requires_signed_matching_command_application_and_install_owner(self):
        import json
        from imperium.discord_install import verified_user_installation

        app, user, command = ('123456789012345678', '123456789012345679', '123456789012345680')
        payload = dict(application_id=app, type=2, data={'id': command},
                       user={'id': user}, authorizing_integration_owners={'1': user})
        body = json.dumps(payload).encode()
        timestamp = '1700000000'
        signature = 'ab' * 64

        def check(raw=body, **overrides):
            options = dict(timestamp=timestamp, signature=signature, application_id=app,
                           expected_user_id=user, command_id=command, now=int(timestamp),
                           verify_signature=lambda message, sig:
                               (message, sig) == (timestamp.encode() + body, bytes.fromhex(signature)))
            return verified_user_installation(raw, **dict(options, **overrides))

        self.assertTrue(check())
        self.assertFalse(check(signature='ac' * 64))
        self.assertFalse(check(now=int(timestamp) + 61))
        self.assertFalse(check(raw=body + b' '))
        for mutation in (dict(application_id=user), dict(type=1), dict(data={'id': user}),
                         dict(user={'id': app}), dict(authorizing_integration_owners={'0': user}),
                         dict(authorizing_integration_owners={'1': app})):
            with self.subTest(mutation=mutation):
                self.assertFalse(check(json.dumps(dict(payload, **mutation)).encode(),
                                       verify_signature=lambda *_: True))
        self.assertFalse(check(b'{"type":1,' + body[1:], verify_signature=lambda *_: True))

    def test_ed25519_signature_covers_timestamp_and_exact_interaction(self):
        import json
        from pathlib import Path
        import subprocess
        from tempfile import TemporaryDirectory

        from imperium.discord_install import ed25519_verifier, verified_user_installation

        openssl = Path('/opt/homebrew/bin/openssl')
        if not openssl.is_file():
            self.skipTest('Existing OpenSSL 3 executable unavailable')

        def run(*args):
            return subprocess.check_output([str(openssl), *args], stderr=subprocess.DEVNULL)

        app, user, command = ('123456789012345678', '123456789012345679', '123456789012345680')
        body = json.dumps(dict(application_id=app, type=2, data={'id': command},
                               user={'id': user}, authorizing_integration_owners={'1': user})).encode()
        timestamp = '1700000000'
        with TemporaryDirectory() as directory:
            key, data = Path(directory) / 'test-key.pem', Path(directory) / 'message'
            run('genpkey', '-algorithm', 'ED25519', '-out', str(key))
            public = run('pkey', '-in', str(key), '-pubout', '-outform', 'DER')[-32:]
            data.write_bytes(timestamp.encode() + body)
            signature = run('pkeyutl', '-sign', '-inkey', str(key), '-rawin', '-in', str(data)).hex()

        options = dict(timestamp=timestamp, signature=signature, application_id=app,
                       expected_user_id=user, command_id=command, now=int(timestamp),
                       verify_signature=ed25519_verifier(public.hex(), openssl=openssl))
        self.assertTrue(verified_user_installation(body, **options))
        self.assertFalse(verified_user_installation(body + b' ', **options))
        self.assertFalse(verified_user_installation(body, **dict(options, timestamp='1700000001')))
        wrong_key = bytes([public[0] ^ 1]) + public[1:]
        self.assertFalse(verified_user_installation(body, **dict(
            options, verify_signature=ed25519_verifier(wrong_key.hex(), openssl=openssl))))
