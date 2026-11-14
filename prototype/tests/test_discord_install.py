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

        option = {'name': 'setup_code', 'type': 3, 'value': 'synthetic-code'}
        for fields in (
            {'user': {'id': user}, 'member': {'user': {'id': user}}},
            {'user': {'id': user}, 'member': None},
            {'data': {'id': command, 'options': [dict(option, type=3.0)]}},
        ):
            with self.subTest(fields=fields):
                candidate = dict(payload, **fields)
                setup_code = option['value'] if 'data' in fields else None
                self.assertFalse(check(json.dumps(candidate).encode(), setup_code=setup_code,
                                       verify_signature=lambda *_: True))
        for fields in (
            {'member': {'user': {'id': user}}},
            {'user': {'id': user}, 'data': {'id': command, 'options': [option]}},
        ):
            with self.subTest(fields=fields):
                candidate = {key: value for key, value in payload.items() if key != 'user'}
                candidate.update(fields)
                setup_code = option['value'] if 'data' in fields else None
                self.assertTrue(check(json.dumps(candidate).encode(), setup_code=setup_code,
                                      verify_signature=lambda *_: True))


    def test_ed25519_signature_covers_timestamp_and_exact_interaction(self):
        import json
        from pathlib import Path
        import subprocess
        from tempfile import TemporaryDirectory

        from imperium.discord_install import DiscordInstallSession, ed25519_verifier, verified_user_installation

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
            session = DiscordInstallSession(application_id=app, command_id=command, public_key=public.hex(),
                                            openssl=openssl, clock=lambda: int(timestamp))
            retired = session.begin(user)
            current = session.begin(user)
            code = current['setup_code']
            interaction = json.loads(body)
            interaction['data']['options'] = [{'name': 'setup_code', 'type': 3, 'value': code}]
            signed_body = json.dumps(interaction).encode()
            data.write_bytes(timestamp.encode() + signed_body)
            session_signature = run('pkeyutl', '-sign', '-inkey', str(key), '-rawin', '-in', str(data)).hex()
            from io import BytesIO
            from tools.discord_publisher import create_app

            settings = {
                'IMPERIUM_DISCORD_APPLICATION_ID': app,
                'IMPERIUM_DISCORD_PUBLISHER_ORIGIN': 'https://publisher.example.test',
                'IMPERIUM_DISCORD_CALLBACK_PATH': '/discord/callback',
                'IMPERIUM_DISCORD_CLIENT_SECRET': 'synthetic-secret',
            }
            publisher = create_app(settings, interaction_session=session)
            with self.assertRaises(ValueError):
                create_app(dict(settings, IMPERIUM_DISCORD_APPLICATION_ID=user),
                           interaction_session=session)

            def post(raw, sig, **overrides):
                response = []
                request = {
                    'REQUEST_METHOD': 'POST', 'PATH_INFO': '/discord/interactions',
                    'CONTENT_LENGTH': str(len(raw)), 'wsgi.input': BytesIO(raw),
                    'HTTP_X_SIGNATURE_TIMESTAMP': timestamp, 'HTTP_X_SIGNATURE_ED25519': sig,
                }
                payload = b''.join(publisher(dict(request, **overrides),
                                             lambda status, _: response.append(status)))
                return response[0], json.loads(payload)

            ping = json.dumps(dict(application_id=app, type=1)).encode()
            data.write_bytes(timestamp.encode() + ping)
            ping_signature = run('pkeyutl', '-sign', '-inkey', str(key), '-rawin', '-in', str(data)).hex()
            self.assertEqual(post(ping, ping_signature), ('200 OK', {'type': 1}))
            self.assertEqual(post(b'', '', PATH_INFO='/discord/install/receipt',
                                  HTTP_AUTHORIZATION='Bearer ' + current['receipt']),
                             ('202 Accepted', {'phase': 'pending'}))
            self.assertEqual(post(signed_body, signature)[0], '401 Unauthorized')
            self.assertEqual(post(signed_body, session_signature, CONTENT_LENGTH='16385')[0], '400 Bad Request')
            self.assertEqual(post(signed_body, session_signature), ('200 OK', {
                'type': 4, 'data': {'content': 'Discord installation verified.', 'flags': 64},
            }))
            self.assertEqual(post(signed_body, session_signature)[0], '400 Bad Request')

            def redeem(receipt, **overrides):
                return post(b'', '', PATH_INFO='/discord/install/receipt', CONTENT_LENGTH='0',
                            HTTP_AUTHORIZATION='Bearer ' + receipt, **overrides)

            self.assertEqual(redeem(retired['receipt']), ('404 Not Found', {'phase': 'receipt-unavailable'}))
            self.assertEqual(redeem(current['receipt'], QUERY_STRING='unexpected'), ('404 Not Found', {'phase': 'receipt-unavailable'}))
            self.assertEqual(redeem(current['receipt']), ('200 OK', {
                'phase': 'installation-verified', 'application_id': app, 'user_id': user,
            }))
            self.assertEqual(redeem(current['receipt']), ('404 Not Found', {'phase': 'receipt-unavailable'}))



        options = dict(timestamp=timestamp, signature=signature, application_id=app,
                       expected_user_id=user, command_id=command, now=int(timestamp),
                       verify_signature=ed25519_verifier(public.hex(), openssl=openssl))
        self.assertTrue(verified_user_installation(body, **options))
        self.assertFalse(verified_user_installation(body + b' ', **options))
        self.assertFalse(verified_user_installation(body, **dict(options, timestamp='1700000001')))
        wrong_key = bytes([public[0] ^ 1]) + public[1:]
        self.assertFalse(verified_user_installation(body, **dict(
            options, verify_signature=ed25519_verifier(wrong_key.hex(), openssl=openssl))))

    def test_setup_session_consumes_only_its_current_signed_code(self):
        import json
        from unittest.mock import patch

        from imperium.discord_install import DiscordInstallSession

        app, user, command = ('123456789012345678', '123456789012345679', '123456789012345680')
        now = [1700000000]
        with patch('imperium.discord_install.ed25519_verifier', return_value=lambda *_: True):
            session = DiscordInstallSession(application_id=app, command_id=command,
                                            public_key='ab' * 32, openssl='/unused',
                                            clock=lambda: now[0])

        def confirm(code, actor=user):
            body = json.dumps(dict(application_id=app, type=2, user={'id': actor},
                                   authorizing_integration_owners={'1': actor},
                                   data={'id': command, 'options': [
                                       {'name': 'setup_code', 'type': 3, 'value': code}]})).encode()
            return session.confirm(body, timestamp=str(now[0]), signature='ab' * 64)

        replaced = session.begin(user)['setup_code']
        current = session.begin(user)['setup_code']
        self.assertFalse(confirm(replaced))
        self.assertFalse(confirm(current, actor=app))
        self.assertTrue(confirm(current))
        self.assertFalse(confirm(current))
        canceled = session.begin(user)['setup_code']
        session.cancel()
        self.assertFalse(confirm(canceled))
        expired = session.begin(user)['setup_code']
        now[0] += 300
        self.assertFalse(confirm(expired))


class DiscordOAuthTests(unittest.TestCase):
    def test_callback_checks_issuer_state_scopes_application_and_replay(self):
        from imperium.discord_install import DiscordOAuthConnection

        app, user = '123456789012345678', '123456789012345679'
        calls = []
        scopes = ['identify', 'applications.commands']
        info = dict(application={'id': app}, user={'id': user}, scopes=scopes)

        def exchange(code, redirect):
            calls.append((code, redirect))
            return dict(access_token='synthetic-token', token_type='Bearer', scope=' '.join(scopes))

        redirect = 'https://publisher.example.test/discord/callback'
        oauth = DiscordOAuthConnection(app, redirect, exchange=exchange, authorization_info=lambda _: info)
        query = parse_qs(urlsplit(oauth.begin()).query)
        self.assertEqual(query['integration_type'], ['1'])
        callback = dict(state=query['state'][0], iss='https://discord.com', code='fixture-code')
        for invalid in (dict(callback, iss='https://example.test'), dict(callback, state='a' * 43)):
            with self.assertRaises(ValueError):
                oauth.complete(invalid)
        self.assertEqual(calls, [])
        self.assertEqual(oauth.complete(callback), {'application_id': app, 'user_id': user})
        with self.assertRaises(ValueError):
            oauth.complete(callback)
        self.assertEqual(calls, [('fixture-code', redirect)])

        for bad_info in (dict(application={'id': user}), dict(scopes=['identify'])):
            original = dict(info)
            info.update(bad_info)
            callback['state'] = parse_qs(urlsplit(oauth.begin()).query)['state'][0]
            with self.assertRaises(ValueError):
                oauth.complete(callback)
            info.update(original)

    def test_publisher_transport_exchanges_at_fixed_endpoints(self):
        import json
        from base64 import b64encode
        from io import BytesIO

        from imperium.discord_install import discord_publisher_connection

        app, user = '123456789012345678', '123456789012345679'
        redirect = 'https://publisher.example.test/discord/callback'
        scopes = ['identify', 'applications.commands']
        requests = []
        replies = []

        class Response(BytesIO):
            def getheader(self, name):
                return 'application/json' if name == 'Content-Type' else None

        class Connection:
            def request(self, method, path, body, headers):
                requests.append((method, path, body, headers))

            def getresponse(self):
                status, payload = replies.pop(0)
                response = Response(json.dumps(payload).encode())
                response.status = status
                return response

            def close(self):
                pass

        def connect(host, *, timeout):
            self.assertEqual((host, timeout), ('discord.com', 5))
            return Connection()

        oauth = discord_publisher_connection(app, redirect, client_secret='synthetic-secret', connect=connect)

        def callback():
            state = parse_qs(urlsplit(oauth.begin()).query)['state'][0]
            return dict(state=state, iss='https://discord.com', code='fixture-code')

        replies.extend([(200, dict(access_token='fixture-token', token_type='Bearer', scope=' '.join(scopes))),
                        (200, dict(application={'id': app}, user={'id': user}, scopes=scopes))])
        self.assertEqual(oauth.complete(callback()), {'application_id': app, 'user_id': user})
        post, get = requests
        self.assertEqual(post[:2], ('POST', '/api/v10/oauth2/token'))
        self.assertEqual(parse_qs(post[2]), dict(grant_type=['authorization_code'],
                                                 code=['fixture-code'], redirect_uri=[redirect]))
        basic = b64encode(f'{app}:synthetic-secret'.encode()).decode()
        self.assertEqual(post[3]['Authorization'], 'Basic ' + basic)
        self.assertEqual(get, ('GET', '/api/v10/oauth2/@me', None, {'Authorization': 'Bearer fixture-token'}))
        replies.append((302, {}))
        with self.assertRaisesRegex(ValueError, 'could not be verified'):
            oauth.complete(callback())
        self.assertEqual(len(requests), 3)

    def test_browser_callback_routes_only_verified_account_to_setup(self):
        from urllib.parse import urlencode
        from http.client import HTTPConnection
        from threading import Thread
        from wsgiref.simple_server import WSGIRequestHandler, make_server

        from imperium.discord_install import DiscordOAuthConnection

        app, user = '123456789012345678', '123456789012345679'
        scopes = ['identify', 'applications.commands']
        received = []
        oauth = DiscordOAuthConnection(
            app, 'https://publisher.example.test/discord/callback',
            exchange=lambda *_: dict(access_token='fixture-token', token_type='Bearer',
                                     scope=' '.join(scopes)),
            authorization_info=lambda _: dict(application={'id': app}, user={'id': user}, scopes=scopes))
        handler = oauth.callback_handler(received.append)
        state = parse_qs(urlsplit(oauth.begin()).query)['state'][0]
        query = urlencode(dict(state=state, iss='https://discord.com', code='fixture-code'))

        class QuietHandler(WSGIRequestHandler):
            def log_message(self, *_):
                pass

        with make_server('127.0.0.1', 0, handler, handler_class=QuietHandler) as server:
            worker = Thread(target=server.serve_forever, daemon=True)
            worker.start()
            try:
                def request(raw, path='/discord/callback'):
                    connection = HTTPConnection('127.0.0.1', server.server_port, timeout=3)
                    try:
                        connection.request('GET', path + '?' + raw)
                        response = connection.getresponse()
                        body = response.read()
                        self.assertNotIn(b'fixture-code', body)
                        if response.status == 200:
                            self.assertIn(b'Return to VANCE.', body)
                        self.assertNotIn(user.encode(), body)
                        self.assertEqual(response.getheader('Cache-Control'), 'no-store')
                        self.assertEqual(response.getheader('Referrer-Policy'), 'no-referrer')
                        return response.status
                    finally:
                        connection.close()

                self.assertEqual(request(query, '/wrong'), 404)
                self.assertEqual(request(query + '&state=' + state), 400)
                self.assertEqual(received, [])
                self.assertEqual(request(query), 200)
                self.assertEqual(received, [{'application_id': app, 'user_id': user}])
                self.assertEqual(request(query), 400)
                self.assertEqual(len(received), 1)
            finally:
                server.shutdown()
                worker.join(timeout=3)

    def test_setup_receipt_is_private_single_use_and_expires(self):
        from imperium.discord_install import DiscordOAuthConnection

        app, user = '123456789012345678', '123456789012345679'
        scopes = ['identify', 'applications.commands']
        now = [10]
        oauth = DiscordOAuthConnection(
            app, 'https://publisher.example.test/discord/callback',
            exchange=lambda *_: dict(access_token='fixture-token', token_type='Bearer',
                                     scope=' '.join(scopes)),
            authorization_info=lambda _: dict(application={'id': app}, user={'id': user}, scopes=scopes),
            clock=lambda: now[0])

        def complete(setup):
            state = parse_qs(urlsplit(setup['authorization_url']).query)['state'][0]
            self.assertNotIn(setup['receipt'], setup['authorization_url'])
            return oauth.complete(dict(state=state, iss='https://discord.com', code='fixture-code'))

        first = oauth.begin_setup()
        self.assertIsNone(oauth.take_setup_receipt(first['receipt']))
        current = oauth.begin_setup()
        with self.assertRaises(ValueError):
            complete(first)
        evidence = complete(current)
        evidence['user_id'] = app
        self.assertIsNone(oauth.take_setup_receipt(first['receipt']))
        self.assertEqual(oauth.take_setup_receipt(current['receipt']), {'application_id': app, 'user_id': user})
        self.assertIsNone(oauth.take_setup_receipt(current['receipt']))

        canceled = oauth.begin_setup()
        complete(canceled)
        oauth.cancel()
        self.assertIsNone(oauth.take_setup_receipt(canceled['receipt']))
        expired = oauth.begin_setup()
        complete(expired)
        now[0] += 300
        self.assertIsNone(oauth.take_setup_receipt(expired['receipt']))

    def test_receipt_endpoint_accepts_only_post_with_desktop_bearer(self):
        import json
        from wsgiref.util import setup_testing_defaults

        from imperium.discord_install import DiscordOAuthConnection

        app, user = '123456789012345678', '123456789012345679'
        scopes = ['identify', 'applications.commands']
        oauth = DiscordOAuthConnection(
            app, 'https://publisher.example.test/discord/callback',
            exchange=lambda *_: dict(access_token='fixture-token', token_type='Bearer',
                                     scope=' '.join(scopes)),
            authorization_info=lambda _: dict(application={'id': app}, user={'id': user}, scopes=scopes))
        handler = oauth.receipt_handler()
        setup = oauth.begin_setup()
        receipt = setup['receipt']
        state = parse_qs(urlsplit(setup['authorization_url']).query)['state'][0]

        def request(**overrides):
            env, response = {}, []
            setup_testing_defaults(env)
            env.update(REQUEST_METHOD='POST', PATH_INFO='/discord/setup/receipt',
                       HTTP_AUTHORIZATION='Bearer ' + receipt)
            env.update(overrides)
            body = b''.join(handler(env, lambda status, headers: response.extend((status, dict(headers)))))
            self.assertEqual(response[1]['Cache-Control'], 'no-store')
            self.assertNotIn(receipt.encode(), body)
            return int(response[0].split()[0]), json.loads(body)

        self.assertEqual(request(), (202, {'phase': 'pending'}))
        oauth.complete(dict(state=state, iss='https://discord.com', code='fixture-code'))
        self.assertEqual(request(REQUEST_METHOD='GET'), (404, None))
        self.assertEqual(request(QUERY_STRING='receipt=' + receipt), (400, None))
        self.assertEqual(request(CONTENT_LENGTH='1'), (400, None))
        self.assertEqual(request(HTTP_AUTHORIZATION='Bearer ' + 'a' * 43), (404, {'phase': 'receipt-unavailable'}))
        self.assertEqual(request(), (200, {'application_id': app, 'user_id': user}))
        self.assertEqual(request(), (404, {'phase': 'receipt-unavailable'}))

    def test_desktop_retrieves_receipt_from_configured_host_only(self):
        import json
        from io import BytesIO
        from unittest.mock import Mock

        from imperium.discord_install import retrieve_setup_receipt

        app, user = '123456789012345678', '123456789012345679'
        receipt = 'a' * 43
        connect = Mock()
        connection = connect.return_value

        def retrieve(status, application, payload=None):
            response = BytesIO(json.dumps(payload or dict(application_id=application, user_id=user)).encode())
            response.status = status
            response.getheader = lambda name: 'application/json' if name == 'Content-Type' else None
            connection.getresponse.return_value = response
            return retrieve_setup_receipt('https://publisher.example.test', app, receipt, connect=connect)

        self.assertEqual(retrieve(200, app), {'application_id': app, 'user_id': user})
        connect.assert_called_once_with('publisher.example.test', 443, timeout=5)
        connection.request.assert_called_once_with(
            'POST', '/discord/setup/receipt', headers={'Authorization': 'Bearer ' + receipt})
        self.assertIsNone(retrieve(202, app, {'phase': 'pending'}))
        self.assertEqual(retrieve(404, app, {'phase': 'receipt-unavailable'}),
                         {'phase': 'receipt-unavailable'})
        for status, payload in ((200, {'phase': 'pending'}), (404, {'phase': 'pending'})):
            with self.subTest(status=status), self.assertRaises(ValueError):
                retrieve(status, app, payload)
        for status, application in ((302, app), (200, user)):
            with self.subTest(status=status, application=application), self.assertRaises(ValueError):
                retrieve(status, application)
        self.assertEqual(connect.call_count, 7)

    def test_installation_receipt_requires_the_reviewed_account_and_application(self):
        import json
        from io import BytesIO
        from unittest.mock import Mock

        from imperium.discord_install import retrieve_installation_receipt

        origin = 'https://publisher.example.test'
        app, user, other = '123456789012345678', '123456789012345679', '123456789012345680'
        receipt = 'b' * 43
        connect = Mock()
        evidence = {'phase': 'installation-verified', 'application_id': app, 'user_id': user}

        def retrieve(status, payload, destination=origin):
            response = BytesIO(json.dumps(payload).encode())
            response.status = status
            response.getheader = lambda name: 'application/json' if name == 'Content-Type' else None
            connect.return_value.getresponse.return_value = response
            return retrieve_installation_receipt(destination, app, user, receipt, connect=connect)

        self.assertEqual(retrieve(200, evidence), evidence)
        connect.assert_called_once_with('publisher.example.test', 443, timeout=5)
        connect.return_value.request.assert_called_once_with(
            'POST', '/discord/install/receipt', headers={'Authorization': 'Bearer ' + receipt})
        self.assertIsNone(retrieve(202, {'phase': 'pending'}))
        self.assertEqual(retrieve(404, {'phase': 'receipt-unavailable'}), {'phase': 'receipt-unavailable'})
        for status, result in ((302, evidence), (200, dict(evidence, user_id=other)),
                               (200, dict(evidence, application_id=other)),
                               (200, dict(evidence, phase='authorized')), (404, evidence)):
            with self.subTest(status=status, result=result), self.assertRaises(ValueError):
                retrieve(status, result)
        connect.reset_mock()
        with self.assertRaises(ValueError):
            retrieve(200, evidence, 'http://publisher.example.test')
        connect.assert_not_called()

    def test_installation_challenge_uses_the_completed_oauth_account(self):
        import json
        from unittest.mock import patch
        from urllib.parse import urlencode

        from imperium.discord_install import (DiscordInstallSession, DiscordOAuthConnection,
                                               DiscordSetupPublisher, begin_installation_challenge)

        app, user, other = '123456789012345678', '123456789012345679', '123456789012345680'
        path = '/discord/callback'
        scopes = ['identify', 'applications.commands']
        clock = lambda: 100

        def connection():
            return DiscordOAuthConnection(
                app, 'https://publisher.example.test' + path,
                exchange=lambda code, _: dict(access_token=code, token_type='Bearer', scope=' '.join(scopes)),
                authorization_info=lambda token: dict(application={'id': app}, user={'id': token}, scopes=scopes),
                clock=clock)

        with patch('imperium.discord_install.ed25519_verifier', return_value=lambda *_: True):
            install = DiscordInstallSession(application_id=app, command_id=other,
                                            public_key='ab' * 32, openssl='/unused', clock=clock)
        publisher = DiscordSetupPublisher(connection, path, clock=clock, interaction_session=install)

        def request(target, receipt='', method='POST', query=''):
            statuses = []
            result = b''.join(publisher({
                'REQUEST_METHOD': method, 'PATH_INFO': target, 'QUERY_STRING': query,
                'HTTP_AUTHORIZATION': 'Bearer ' + receipt,
            }, lambda status, _: statuses.append(int(status.split()[0]))))
            return statuses[0], result

        def callback(setup, account):
            state = parse_qs(urlsplit(setup['authorization_url']).query)['state'][0]
            return request(path, method='GET', query=urlencode(dict(state=state, iss='https://discord.com', code=account)))

        target = '/discord/install/begin'
        first = json.loads(request('/discord/setup/begin')[1])
        second = json.loads(request('/discord/setup/begin')[1])
        self.assertEqual(request(target, first['receipt'])[0], 202)
        self.assertEqual(request(target, 'x' * 43)[0], 404)
        self.assertEqual(callback(first, user)[0], 200)
        self.assertEqual(callback(second, other)[0], 200)
        from io import BytesIO
        from unittest.mock import Mock

        client = Mock()

        def post(method, path, headers):
            self.assertEqual(method, 'POST')
            self.assertEqual(path, target)
            status, raw = request(path, headers['Authorization'].removeprefix('Bearer '))
            response = BytesIO(raw)
            response.status = status
            response.getheader = lambda name: 'application/json' if name == 'Content-Type' else None
            client.return_value.getresponse.return_value = response

        client.return_value.request.side_effect = post
        challenge = begin_installation_challenge('https://publisher.example.test', app,
                                                 first['receipt'], connect=client)
        client.assert_called_once_with('publisher.example.test', 443, timeout=5)
        declined = json.loads(request('/discord/setup/begin')[1])
        state = parse_qs(urlsplit(declined['authorization_url']).query)['state'][0]
        request(path, method='GET', query=urlencode(
            dict(state=state, iss='https://discord.com', error='access_denied')))
        self.assertEqual(begin_installation_challenge('https://publisher.example.test', app,
                                                      declined['receipt'], connect=client),
                         {'phase': 'declined'})
        self.assertEqual(request(target, declined['receipt'])[0], 404)
        self.assertEqual((challenge['application_id'], challenge['user_id']), (app, user))
        self.assertNotEqual(challenge['receipt'], first['receipt'])
        self.assertEqual(request(target, first['receipt'])[0], 404)
        self.assertEqual(request(target, second['receipt'])[0], 202)
        self.assertEqual(install.redeem(challenge['receipt'], report_pending=True), {'phase': 'pending'})
        install.cancel()
        status, result = request(target, second['receipt'])
        self.assertEqual(status, 201)
        self.assertEqual(json.loads(result)['user_id'], other)
        self.assertIsNone(install.redeem(challenge['receipt'], report_pending=True))

    def test_publisher_routes_parallel_setup_attempts_independently(self):
        import json
        from urllib.parse import urlencode

        from imperium.discord_install import DiscordOAuthConnection, DiscordSetupPublisher

        app = '123456789012345678'
        scopes = ['identify', 'applications.commands']
        now = [10]

        def connection():
            return DiscordOAuthConnection(
                app, 'https://publisher.example.test/discord/callback',
                exchange=lambda code, _: dict(access_token=code, token_type='Bearer', scope=' '.join(scopes)),
                authorization_info=lambda token: dict(application={'id': app}, user={'id': token}, scopes=scopes),
                clock=lambda: now[0])

        publisher = DiscordSetupPublisher(connection, '/discord/callback', clock=lambda: now[0])

        def request(path, *, method='POST', query='', receipt='', **headers):
            status = []
            body = b''.join(publisher(dict(PATH_INFO=path, REQUEST_METHOD=method, QUERY_STRING=query,
                                           HTTP_AUTHORIZATION='Bearer ' + receipt, **headers),
                                      lambda line, _: status.append(int(line.split()[0]))))
            return status[0], body

        def begin():
            status, body = request('/discord/setup/begin')
            self.assertEqual(status, 201)
            return json.loads(body)

        def callback(setup, user):
            state = parse_qs(urlsplit(setup['authorization_url']).query)['state'][0]
            query = urlencode(dict(state=state, iss='https://discord.com', code=user))
            return request('/discord/callback', method='GET', query=query)[0]

        first, second = begin(), begin()
        self.assertEqual(callback(second, '123456789012345680'), 200)
        self.assertEqual(request('/discord/setup/receipt', receipt=first['receipt'])[0], 202)
        self.assertEqual(callback(first, '123456789012345679'), 200)
        self.assertEqual(callback(first, '123456789012345679'), 400)
        for setup, user in ((first, '123456789012345679'), (second, '123456789012345680')):
            status, body = request('/discord/setup/receipt', receipt=setup['receipt'])
            self.assertEqual((status, json.loads(body)), (200, {'application_id': app, 'user_id': user}))
            self.assertEqual(request('/discord/setup/receipt', receipt=setup['receipt'])[0], 404)
        abandoned, unaffected = begin(), begin()
        cancel_path = '/discord/setup/cancel'
        for invalid, status in (
                (dict(method='GET', receipt=abandoned['receipt']), 404),
                (dict(query='receipt=' + abandoned['receipt'], receipt=abandoned['receipt']), 400),
                (dict(receipt=abandoned['receipt'], CONTENT_LENGTH='1'), 400),
                (dict(receipt=abandoned['receipt'], HTTP_TRANSFER_ENCODING='chunked'), 400),
                (dict(receipt='a' * 43), 404)):
            with self.subTest(status=status):
                self.assertEqual(request(cancel_path, **invalid)[0], status)
        self.assertEqual(callback(abandoned, '123456789012345679'), 200)
        self.assertEqual(request(cancel_path, receipt=abandoned['receipt'])[0], 200)
        self.assertEqual(request(cancel_path, receipt=abandoned['receipt'])[0], 404)
        self.assertEqual(callback(abandoned, '123456789012345679'), 404)
        self.assertEqual(request('/discord/setup/receipt', receipt=abandoned['receipt'])[0], 404)
        self.assertEqual(callback(unaffected, '123456789012345680'), 200)
        expired = begin()
        now[0] += 300
        self.assertEqual(callback(expired, '123456789012345679'), 404)

    def test_failed_exchange_returns_one_sanitized_setup_result(self):
        from imperium.discord_install import DiscordOAuthConnection

        def exchange(*_):
            raise OSError('private upstream fixture')

        oauth = DiscordOAuthConnection('123456789012345678', 'https://publisher.example.test/discord/callback',
                                       exchange=exchange, authorization_info=lambda _: self.fail('no token'))
        setup = oauth.begin_setup()
        state = parse_qs(urlsplit(setup['authorization_url']).query)['state'][0]
        query = dict(state=state, iss='https://discord.com', code='fixture-code')
        with self.assertRaisesRegex(ValueError, '^Discord authorization could not be verified$'):
            oauth.complete(query)
        self.assertEqual(oauth.take_setup_receipt(setup['receipt']), {'phase': 'failed'})
        self.assertIsNone(oauth.take_setup_receipt(setup['receipt']))
        with self.assertRaises(ValueError):
            oauth.complete(query)

    def test_desktop_start_checks_publisher_application_callback_and_scopes(self):
        import json
        from io import BytesIO
        from unittest.mock import Mock

        from imperium.discord_install import DiscordOAuthConnection, begin_publisher_setup

        app = '123456789012345678'
        origin, path = 'https://publisher.example.test', '/discord/callback'
        oauth = DiscordOAuthConnection(app, origin + path, exchange=lambda *_: None,
                                       authorization_info=lambda _: None)
        setup = oauth.begin_setup()
        connect = Mock()

        def start(result, status=201):
            response = BytesIO(json.dumps(result).encode())
            response.status = status
            response.getheader = lambda name: 'application/json' if name == 'Content-Type' else None
            connect.return_value.getresponse.return_value = response
            return begin_publisher_setup(origin, app, callback_path=path, connect=connect)

        self.assertEqual(start(setup), setup)
        connect.assert_called_once_with('publisher.example.test', 443, timeout=5)
        connect.return_value.request.assert_called_once_with('POST', '/discord/setup/begin', headers={})
        url = setup['authorization_url']
        for invalid in (url.replace('discord.com', 'example.test'),
                        url.replace(app, '123456789012345679'), url.replace('callback', 'other'),
                        url.replace('applications.commands', 'guilds'),
                        url + '&state=' + setup['receipt']):
            with self.subTest(url=invalid), self.assertRaises(ValueError):
                start(dict(setup, authorization_url=invalid))
        with self.assertRaises(ValueError):
            start(setup, 302)

    def test_publisher_review_rejects_unreviewed_destinations_and_fields(self):
        from imperium.discord_install import review_discord_publisher

        app = '123456789012345678'
        publisher = dict(origin='https://publisher.example.test', callback_path='/discord/callback')
        self.assertEqual(review_discord_publisher(publisher, app), publisher)
        for invalid in (dict(origin='http://publisher.example.test'),
                        dict(origin='https://publisher.example.test@other.example.test'),
                        dict(origin='https://publisher.example.test:65536'),
                        dict(callback_path='/discord/../callback'),
                        dict(callback_path='/discord/setup/receipt'),
                        dict(client_secret='unexpected')):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                review_discord_publisher(dict(publisher, **invalid), app)

    def test_desktop_and_publisher_exchange_over_verified_loopback_tls(self):
        import hashlib
        from contextlib import closing
        import json
        from io import BytesIO
        from http.client import HTTPSConnection
        from pathlib import Path
        import ssl
        import subprocess
        from tempfile import TemporaryDirectory
        from threading import Thread
        from urllib.parse import urlencode
        from unittest.mock import patch
        from wsgiref.simple_server import WSGIRequestHandler, make_server

        from imperium.discord_install import (
            DiscordInstallSession, begin_publisher_setup, cancel_publisher_setup,
            retrieve_installation_receipt, retrieve_setup_receipt,
        )

        from imperium.source_release import build_source_release
        from tools.owned_runtime import OwnedRuntime
        from tools.discord_publisher import create_app

        class QuietHandler(WSGIRequestHandler):
            def log_message(self, *_):
                pass

        app, user = '123456789012345678', '123456789012345679'
        path = '/discord/callback'
        scopes = ['identify', 'applications.commands']
        with TemporaryDirectory() as directory, make_server(
                '127.0.0.1', 0, None, handler_class=QuietHandler) as server:
            root = Path(directory).resolve()
            cert, key = root / 'cert.pem', root / 'key.pem'
            config = root / 'tls.cnf'
            config.write_text('[req]\ndistinguished_name=dn\nx509_extensions=extensions\nprompt=no\n'
                              '[dn]\nCN=127.0.0.1\n[extensions]\nsubjectAltName=IP:127.0.0.1\n')
            subprocess.run(['/usr/bin/openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes',
                            '-days', '1', '-config', str(config), '-keyout', str(key), '-out', str(cert)],
                           check=True, capture_output=True, timeout=10)
            tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            tls.load_cert_chain(cert, key)
            server.socket = tls.wrap_socket(server.socket, server_side=True)
            client_tls = ssl.create_default_context(cafile=str(cert))
            origin = f'https://127.0.0.1:{server.server_port}'

            def connect(host, port, *, timeout):
                return HTTPSConnection(host, port, timeout=timeout, context=client_tls)

            provider_requests = []

            class ProviderResponse(BytesIO):
                status = 200

                def getheader(self, name):
                    return 'application/json' if name == 'Content-Type' else None

            class ProviderConnection:
                def request(self, method, route, *, body, headers):
                    provider_requests.append((method, route))
                    if (method, route) == ('POST', '/api/v10/oauth2/token'):
                        if parse_qs(body)['code'] == ['failed-code']:
                            self.response = ProviderResponse(b'{"error":"private fixture"}')
                            self.response.status = 503
                            return
                        self_payload = dict(access_token='synthetic-token', token_type='Bearer',
                                            scope=' '.join(scopes))
                    elif (method, route) == ('GET', '/api/v10/oauth2/@me'):
                        self_payload = dict(application={'id': app}, user={'id': user}, scopes=scopes)
                    else:
                        raise AssertionError('Unexpected Discord API request')
                    self.response = ProviderResponse(json.dumps(self_payload).encode())

                def getresponse(self):
                    return self.response

                def close(self):
                    pass

            def connect_provider(host, *, timeout):
                self.assertEqual((host, timeout), ('discord.com', 5))
                return ProviderConnection()

            openssl = '/opt/homebrew/bin/openssl'
            signing_key, signing_input = root / 'signing-key.pem', root / 'interaction'
            subprocess.check_output([openssl, 'genpkey', '-algorithm', 'ED25519', '-out', str(signing_key)])
            public_key = subprocess.check_output(
                [openssl, 'pkey', '-in', str(signing_key), '-pubout', '-outform', 'DER'])[-32:]
            command = '123456789012345680'
            timestamp = '1700000000'
            session = DiscordInstallSession(application_id=app, command_id=command,
                                            public_key=public_key.hex(), openssl=openssl,
                                            clock=lambda: int(timestamp))

            publisher = create_app({
                'IMPERIUM_DISCORD_APPLICATION_ID': app,
                'IMPERIUM_DISCORD_PUBLISHER_ORIGIN': origin,
                'IMPERIUM_DISCORD_CALLBACK_PATH': path,
                'IMPERIUM_DISCORD_CLIENT_SECRET': 'synthetic-secret',
            }, connect=connect_provider, interaction_session=session)
            receipt_failure = None

            def ingress(environ, respond):
                if receipt_failure is None or environ['PATH_INFO'] != '/discord/setup/receipt':
                    return publisher(environ, respond)
                if receipt_failure == 'after-redemption':
                    statuses = []
                    list(publisher(environ, lambda status, _: statuses.append(status)))
                    self.assertEqual(statuses, ['200 OK'])
                respond('503 Service Unavailable', [('Content-Type', 'text/plain')])
                return [b'private fixture']

            server.set_app(ingress)
            worker = Thread(target=server.serve_forever, daemon=True)
            worker.start()
            try:
                setup = begin_publisher_setup(origin, app, callback_path=path, connect=connect)
                receipt = setup['receipt']
                self.assertIsNone(retrieve_setup_receipt(origin, app, receipt, connect=connect))
                state = parse_qs(urlsplit(setup['authorization_url']).query)['state'][0]
                callback = urlencode(dict(state=state, iss='https://discord.com', code='synthetic-code'))
                browser = connect('127.0.0.1', server.server_port, timeout=3)
                try:
                    browser.request('GET', path + '?' + callback)
                    response = browser.getresponse()
                    self.assertEqual(response.status, 200)
                    self.assertNotIn(receipt.encode(), response.read())
                finally:
                    browser.close()
                self.assertEqual(retrieve_setup_receipt(origin, app, receipt, connect=connect),
                                 {'application_id': app, 'user_id': user})
                self.assertEqual(retrieve_setup_receipt(origin, app, receipt, connect=connect),
                                 {'phase': 'receipt-unavailable'})
                release = root / 'release'
                build_source_release(release, root / 'config', 'https://school.example.test',
                                     discord_application_id=app,
                                     discord_oauth_publisher=dict(origin=origin, callback_path=path, signed_installation=True))
                digest = hashlib.sha256((release / 'release.json').read_bytes()).hexdigest()
                runtime = OwnedRuntime(release, digest, root / 'state')
                try:
                    runtime.start()
                    with patch('ssl._create_default_https_context', return_value=client_tls):
                        for failure in ('before-redemption', 'after-redemption'):
                            started = runtime.discord_setup_request('discord-begin')
                            self.assertEqual(set(started), {'phase', 'authorization_url'})
                            self.assertEqual(started['phase'], 'awaiting-consent')
                            self.assertEqual(runtime.discord_setup_request('discord-check'),
                                             {'phase': 'awaiting-consent'})
                            state = parse_qs(urlsplit(started['authorization_url']).query)['state'][0]
                            query = urlencode(dict(state=state, iss='https://discord.com', code='synthetic-code'))
                            browser = connect('127.0.0.1', server.server_port, timeout=3)
                            try:
                                browser.request('GET', path + '?' + query)
                                response = browser.getresponse()
                                self.assertEqual(response.status, 200)
                                response.read()
                            finally:
                                browser.close()
                            receipt_failure = failure
                            self.assertEqual(runtime.discord_setup_request('discord-check'),
                                             {'phase': 'check-unavailable'})
                            receipt_failure = None
                            expected = ({'phase': 'authorized', 'user_id': user}
                                        if failure == 'before-redemption'
                                        else {'phase': 'receipt-unavailable'})
                            self.assertEqual(runtime.discord_setup_request('discord-check'), expected)
                            self.assertEqual(runtime.discord_setup_request('discord-check'),
                                             {'phase': 'disconnected'})
                        runtime.discord_setup_request('discord-begin')
                        self.assertTrue(cancel_publisher_setup(origin, runtime._discord_attempt[2]))
                        self.assertEqual(runtime.discord_setup_request('discord-check'),
                                         {'phase': 'receipt-unavailable'})
                        self.assertEqual(runtime.discord_setup_request('discord-check'),
                                         {'phase': 'disconnected'})
                        canceled = runtime.discord_setup_request('discord-begin')
                        state = parse_qs(urlsplit(canceled['authorization_url']).query)['state'][0]
                        self.assertEqual(runtime.discord_setup_request('discord-cancel'), {'phase': 'canceled'})
                        query = urlencode(dict(state=state, iss='https://discord.com', code='synthetic-code'))
                        browser = connect('127.0.0.1', server.server_port, timeout=3)
                        try:
                            browser.request('GET', path + '?' + query)
                            response = browser.getresponse()
                            self.assertEqual(response.status, 404)
                            response.read()
                        finally:
                            browser.close()
                        replaced = runtime.discord_setup_request('discord-begin')
                        declined = runtime.discord_setup_request('discord-begin')
                        retired_state = parse_qs(urlsplit(replaced['authorization_url']).query)['state'][0]
                        retired_query = urlencode(dict(state=retired_state, iss='https://discord.com',
                                                       code='synthetic-code'))
                        browser = connect('127.0.0.1', server.server_port, timeout=3)
                        try:
                            browser.request('GET', path + '?' + retired_query)
                            response = browser.getresponse()
                            self.assertEqual(response.status, 404)
                            response.read()
                        finally:
                            browser.close()
                        state = parse_qs(urlsplit(declined['authorization_url']).query)['state'][0]
                        query = urlencode(dict(state=state, iss='https://discord.com', error='access_denied',
                                               error_description='private fixture'))
                        browser = connect('127.0.0.1', server.server_port, timeout=3)
                        try:
                            browser.request('GET', path + '?' + query)
                            response = browser.getresponse()
                            self.assertEqual(response.status, 200)
                            self.assertNotIn(b'private fixture', response.read())
                        finally:
                            browser.close()
                        self.assertEqual(runtime.discord_setup_request('discord-check'), {'phase': 'declined'})
                        self.assertEqual(runtime.discord_setup_request('discord-check'), {'phase': 'disconnected'})
                        failed = runtime.discord_setup_request('discord-begin')
                        state = parse_qs(urlsplit(failed['authorization_url']).query)['state'][0]
                        query = urlencode(dict(state=state, iss='https://discord.com', code='failed-code'))
                        with closing(connect('127.0.0.1', server.server_port, timeout=3)) as browser:
                            browser.request('GET', path + '?' + query)
                            response = browser.getresponse()
                            self.assertEqual(response.status, 400)
                            self.assertNotIn(b'private fixture', response.read())
                        self.assertEqual(runtime.discord_setup_request('discord-check'), {'phase': 'failed'})
                        self.assertEqual(runtime.discord_setup_request('discord-check'), {'phase': 'disconnected'})
                        for parameters, expected_status, phase in (
                                ({'error': 'access_denied'}, 200, 'declined'),
                                ({'code': 'failed-code'}, 400, 'failed')):
                            started = runtime.discord_setup_request('discord-begin')
                            state = parse_qs(urlsplit(started['authorization_url']).query)['state'][0]
                            query = urlencode(dict(state=state, iss='https://discord.com', **parameters))
                            with closing(connect('127.0.0.1', server.server_port, timeout=3)) as browser:
                                browser.request('GET', path + '?' + query)
                                response = browser.getresponse()
                                self.assertEqual(response.status, expected_status)
                                response.read()
                            self.assertEqual(runtime.discord_setup_request('discord-install-begin'), {'phase': phase})
                            self.assertEqual(runtime.discord_setup_request('discord-install-begin'),
                                             {'phase': 'disconnected'})
                        retry = runtime.discord_setup_request('discord-begin')
                        self.assertEqual(retry['phase'], 'awaiting-consent')
                        self.assertNotEqual(parse_qs(urlsplit(retry['authorization_url']).query)['state'][0], state)
                        generation, _, receipt = runtime._discord_attempt
                        runtime._discord_attempt = (generation, 0, receipt)
                        with patch('imperium.discord_install.retrieve_setup_receipt') as retrieve:
                            self.assertEqual(runtime.discord_setup_request('discord-check'), {'phase': 'expired'})
                            retrieve.assert_not_called()
                        self.assertEqual(runtime.discord_setup_request('discord-check'), {'phase': 'disconnected'})
                        for error in (None, ValueError('publisher unavailable')):
                            with self.subTest(error=error):
                                runtime.discord_setup_request('discord-begin')
                                _, deadline, receipt = runtime._discord_attempt
                                with patch('tools.owned_runtime.time') as clock, patch(
                                        'imperium.discord_install.retrieve_setup_receipt',
                                        return_value={'user_id': user}, side_effect=error) as retrieve:
                                    clock.monotonic.side_effect = [deadline - 1, deadline]
                                    self.assertEqual(runtime.discord_setup_request('discord-check'),
                                                     {'phase': 'expired'})
                                    retrieve.assert_called_once_with(origin, app, receipt)
                                self.assertEqual(runtime.discord_setup_request('discord-check'),
                                                 {'phase': 'disconnected'})
                        abandoned = {}
                        from imperium.discord_install import begin_publisher_setup

                        def begin_then_stop(*args, **kwargs):
                            abandoned.update(begin_publisher_setup(*args, **kwargs))
                            runtime.stop()
                            return abandoned

                        with patch('imperium.discord_install.begin_publisher_setup', side_effect=begin_then_stop):
                            with self.assertRaises(ValueError):
                                runtime.discord_setup_request('discord-begin')
                        self.assertFalse(cancel_publisher_setup(origin, abandoned['receipt']))
                        runtime.start()
                        runtime.discord_setup_request('discord-begin')

                        def cancel_then_restart(*args):
                            runtime.stop()
                            runtime.start()
                            return True

                        with patch('imperium.discord_install.cancel_publisher_setup',
                                   side_effect=cancel_then_restart):
                            with self.assertRaises(ValueError):
                                runtime.discord_setup_request('discord-cancel')
                        self.assertEqual(runtime.discord_setup_request('discord-check'),
                                         {'phase': 'disconnected'})
                        before_restart = runtime.discord_setup_request('discord-begin')
                        old_state = parse_qs(urlsplit(before_restart['authorization_url']).query)['state']
                        runtime.stop()
                        query = urlencode(dict(state=old_state[0], iss='https://discord.com',
                                               code='synthetic-code'))
                        browser = connect('127.0.0.1', server.server_port, timeout=3)
                        try:
                            browser.request('GET', path + '?' + query)
                            response = browser.getresponse()
                            self.assertEqual(response.status, 404)
                            response.read()
                        finally:
                            browser.close()
                        with self.assertRaises(ValueError):
                            runtime.discord_setup_request('discord-check')
                        runtime.start()
                        self.assertEqual(runtime.discord_setup_request('discord-check'), {'phase': 'disconnected'})
                        after_restart = runtime.discord_setup_request('discord-begin')
                        new_state = parse_qs(urlsplit(after_restart['authorization_url']).query)['state']
                        self.assertNotEqual(old_state, new_state)
                        self.assertEqual(runtime.discord_setup_request('discord-check'), {'phase': 'awaiting-consent'})
                        def issue_challenge(state):
                            query = urlencode(dict(state=state, iss='https://discord.com', code='synthetic-code'))
                            with closing(connect('127.0.0.1', server.server_port, timeout=3)) as browser:
                                browser.request('GET', path + '?' + query)
                                response = browser.getresponse()
                                self.assertEqual(response.status, 200)
                                response.read()
                            challenge = runtime.discord_setup_request('discord-install-begin')
                            self.assertEqual(set(challenge), {'phase', 'setup_code'})
                            self.assertEqual(challenge['phase'], 'awaiting-installation')
                            self.assertEqual(runtime.discord_setup_request('discord-install-check'),
                                             {'phase': 'awaiting-installation'})
                            return challenge

                        def submit_challenge(challenge, *statuses):
                            interaction = json.dumps({
                                'application_id': app, 'type': 2, 'user': {'id': user},
                                'authorizing_integration_owners': {'1': user},
                                'data': {'id': command, 'options': [
                                    {'name': 'setup_code', 'type': 3, 'value': challenge['setup_code']},
                                ]},
                            }).encode()
                            signing_input.write_bytes(timestamp.encode() + interaction)
                            signature = subprocess.check_output([
                                openssl, 'pkeyutl', '-sign', '-inkey', str(signing_key),
                                '-rawin', '-in', str(signing_input),
                            ]).hex()
                            for expected in statuses:
                                with closing(connect('127.0.0.1', server.server_port, timeout=3)) as discord:
                                    discord.request('POST', '/discord/interactions', body=interaction, headers={
                                        'X-Signature-Timestamp': timestamp, 'X-Signature-Ed25519': signature,
                                    })
                                    response = discord.getresponse()
                                    self.assertEqual(response.status, expected)
                                    response.read()

                        canceled = issue_challenge(new_state[0])
                        self.assertEqual(runtime.discord_setup_request('discord-cancel'), {'phase': 'canceled'})
                        submit_challenge(canceled, 400)

                        def start_installation():
                            started = runtime.discord_setup_request('discord-begin')
                            state = parse_qs(urlsplit(started['authorization_url']).query)['state'][0]
                            return issue_challenge(state)

                        retired = start_installation()
                        submit_challenge(retired, 200)
                        receipt = runtime._discord_attempt[2]
                        runtime.stop()
                        self.assertEqual(retrieve_installation_receipt(origin, app, user, receipt, connect=connect),
                                         {'phase': 'receipt-unavailable'})
                        runtime.start()
                        self.assertEqual(runtime.discord_setup_request('discord-install-check'),
                                         {'phase': 'disconnected'})
                        submit_challenge(retired, 400)
                        current = start_installation()
                        submit_challenge(current, 200, 400)
                        self.assertEqual(runtime.discord_setup_request('discord-install-check'),
                                         {'phase': 'installation-verified'})
                        self.assertEqual(runtime.discord_setup_request('discord-install-check'),
                                         {'phase': 'disconnected'})
                finally:
                    runtime.close()
                exchange = [('POST', '/api/v10/oauth2/token'), ('GET', '/api/v10/oauth2/@me')]
                self.assertEqual(provider_requests, exchange * 3 + [exchange[0]] * 2 + exchange * 3)
            finally:
                server.shutdown()
                worker.join(timeout=3)

    def test_publisher_entry_point_validates_configuration_before_serving(self):
        import json
        from unittest.mock import Mock

        from tools.discord_publisher import create_app

        settings = {
            'IMPERIUM_DISCORD_APPLICATION_ID': '123456789012345678',
            'IMPERIUM_DISCORD_PUBLISHER_ORIGIN': 'https://publisher.example.test',
            'IMPERIUM_DISCORD_CALLBACK_PATH': '/discord/callback',
            'IMPERIUM_DISCORD_CLIENT_SECRET': 'synthetic-secret',
        }
        for field in settings:
            with self.subTest(field=field), self.assertRaises(ValueError):
                create_app({key: value for key, value in settings.items() if key != field})

        transport = Mock()
        publisher = create_app(settings, connect=transport)
        response = []
        raw = b''.join(publisher({
            'REQUEST_METHOD': 'POST', 'PATH_INFO': '/discord/setup/begin', 'QUERY_STRING': '',
        }, lambda status, _: response.append(status)))
        self.assertEqual(response, ['201 Created'])
        setup = json.loads(raw)
        query = parse_qs(urlsplit(setup['authorization_url']).query)
        self.assertEqual(query['redirect_uri'], ['https://publisher.example.test/discord/callback'])
        self.assertNotIn(b'synthetic-secret', raw)
        transport.assert_not_called()
