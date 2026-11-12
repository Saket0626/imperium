"""Synthetic protocol tests: no provider, browser, Keychain, model or new grants."""
import base64
import hashlib
import json
import threading
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlencode, urlsplit
from imperium.canvas_connection_setup import CanvasAuthFault, CanvasPublicAuthorization, CanvasPublicClient, connection_options

ORIGIN='https://school.example.test'
CALLBACK='https://publisher.example.test/oauth/canvas'
SCOPE=('url:GET|/api/v1/courses',)
def response(access='ACCESS_CANARY',refresh='REFRESH_CANARY',user=42,expires=60):
    return json.dumps(dict(access_token=access,refresh_token=refresh,token_type='Bearer',expires_in=expires,user=dict(id=user,name='DISPLAY_CANARY'))).encode()

class PublicAuthTests(unittest.TestCase):
    def setUp(self):
        self.now=100.;self.calls=[];self.answer=response()
        self.client=CanvasPublicClient(ORIGIN,'1234',CALLBACK,SCOPE)
        self.auth=CanvasPublicAuthorization(self.client,self.exchange,_clock=lambda:self.now)
        self.addCleanup(self.auth.close)
    def exchange(self,origin,fields,**options):
        self.calls.append((origin,dict(fields)))
        if isinstance(self.answer,BaseException):raise self.answer
        return self.answer
    def begin(self):
        start=self.auth.begin(expected_generation=self.auth.snapshot()['generation'],human_confirmed=True)
        params=parse_qs(urlsplit(start['authorization_url']).query)
        callback=CALLBACK+'?'+urlencode(dict(state=params['state'][0],code='SYNTHETIC_CODE'))
        return start,params,callback
    def connect(self):return self.auth.complete(self.begin()[2])
    def no_authority(self,status):
        for key in ('account_read','processing','learning','action_authority'):self.assertIs(status[key],False)
        for canary in ('ACCESS_CANARY','REFRESH_CANARY','SYNTHETIC_CODE','DISPLAY_CANARY'):self.assertNotIn(canary,repr(status))
    def test_initial_and_existing_chat_options_do_not_start_anything(self):
        self.assertEqual(self.auth.snapshot()['phase'],'disconnected');self.assertEqual(self.calls,[])
        self.assertEqual(connection_options()['api_connection'],'not-configured');self.no_authority(self.auth.snapshot())
    def test_publisher_configuration_is_canonical_and_closed_read_only(self):
        bad=[dict(origin=ORIGIN+'/'),dict(origin='http://school.example.test'),dict(client_id=True),dict(client_id='0'),dict(client_id='123 secret'),dict(callback=CALLBACK+'?extra=1'),dict(callback=CALLBACK+'#x'),dict(callback=CALLBACK.replace('/oauth/','/%6fauth/')),dict(callback='https://publisher.example.test:443/oauth/canvas'),dict(callback='https://user@publisher.example.test/oauth/canvas'),dict(callback='imperium:/oauth/canvas'),dict(scopes=list(SCOPE)),dict(scopes=SCOPE+SCOPE),dict(scopes=()),dict(scopes=('url:POST|/api/v1/courses',))]
        for change in bad:
            config=dict(origin=ORIGIN,client_id='1234',callback=CALLBACK,scopes=SCOPE);config.update(change)
            with self.subTest(change=change),self.assertRaises(CanvasAuthFault):CanvasPublicClient(**config)
        with self.assertRaises(CanvasAuthFault):CanvasPublicAuthorization(self.client,False)
    def test_confirmation_and_exact_generation_required(self):
        for human,generation in [(False,0),(1,0),(True,True),(True,1),(True,-1)]:
            with self.assertRaises(CanvasAuthFault):self.auth.begin(expected_generation=generation,human_confirmed=human)
        self.assertEqual(self.calls,[]);self.assertEqual(self.auth.snapshot()['generation'],0)
    def test_s256_native_exchange_fields_and_principal_do_not_grant_processing(self):
        start,p,callback=self.begin();self.assertEqual(self.calls,[])
        self.assertEqual(urlsplit(start['authorization_url']).netloc,'school.example.test')
        self.assertEqual(set(p),{'client_id','response_type','redirect_uri','state','scope','code_challenge','code_challenge_method'})
        self.assertEqual(p['scope'],list(SCOPE));self.assertEqual(p['code_challenge_method'],['S256'])
        status=self.auth.complete(callback);origin,fields=self.calls[0]
        self.assertEqual(origin,ORIGIN);self.assertEqual(set(fields),{'grant_type','client_id','redirect_uri','code','code_verifier'})
        verifier=fields['code_verifier'];self.assertRegex(verifier,r'^[A-Za-z0-9_-]{43}$')
        challenge=base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b'=').decode()
        self.assertEqual(p['code_challenge'],[challenge]);self.assertNotIn(verifier,repr(start))
        self.assertEqual((status['phase'],status['user_id']),('connected','42'));self.assertTrue(status['connection_id']);self.no_authority(status)
        with self.assertRaises(CanvasAuthFault):self.auth.complete(callback)
        self.assertEqual(len(self.calls),1)
        with self.assertRaises(CanvasAuthFault):self.auth.begin(expected_generation=1,human_confirmed=True)
    def test_callback_aliases_duplicate_fields_and_bad_encoding_never_dispatch(self):
        _,p,callback=self.begin()
        bad=[callback.replace('publisher.example.test','publisher.example.test.evil.example'),callback.replace('/oauth/canvas','/oauth/canvas/'),callback.replace('https:','http:'),callback.replace('publisher.example.test','PUBLISHER.example.test'),callback+'#fragment',callback+'#',callback+'&state='+p['state'][0],callback+'&extra=1',callback+'&code=SECOND',callback+'\n',True,'x'*8193]
        bad += [callback.replace('SYNTHETIC_CODE',value) for value in ('%ZZ','%00','%ff','','%0A')]
        for value in bad:
            with self.subTest(value=str(value)[:80]),self.assertRaises(CanvasAuthFault):self.auth.complete(value)
        self.assertEqual(self.calls,[]);self.assertEqual(self.auth.complete(callback)['phase'],'connected')
    def test_wrong_state_does_not_consume_valid_attempt(self):
        callback=self.begin()[2]
        with self.assertRaises(CanvasAuthFault):self.auth.complete(CALLBACK+'?'+urlencode(dict(state='X'*43,code='CODE')))
        self.assertEqual(self.calls,[]);self.assertEqual(self.auth.complete(callback)['phase'],'connected')
    def test_replaced_and_disconnected_attempts_cannot_exchange(self):
        first,_,old=self.begin();second,_,new=self.begin();self.assertGreater(second['generation'],first['generation'])
        with self.assertRaises(CanvasAuthFault):self.auth.complete(old)
        self.auth.disconnect(expected_generation=second['generation'])
        with self.assertRaises(CanvasAuthFault):self.auth.complete(new)
        self.assertEqual(self.calls,[]);self.assertIsNone(self.auth.snapshot()['user_id'])
    def test_provider_decline_terminal_without_echo(self):
        _,p,callback=self.begin()
        status=self.auth.complete(CALLBACK+'?'+urlencode(dict(state=p['state'][0],error='PRIVATE_ERROR',error_description='REFRESH_CANARY',error_uri='https://evil.example/ACCESS_CANARY')))
        self.assertEqual(status['phase'],'declined');self.no_authority(status);self.assertNotIn('PRIVATE_ERROR',repr(status))
        self.assertEqual(self.calls,[])
        with self.assertRaises(CanvasAuthFault):self.auth.complete(callback)
    def test_expiry_at_boundary_and_snapshot_expiry_prevent_dispatch(self):
        callback=self.begin()[2];self.now=400
        with self.assertRaises(CanvasAuthFault):self.auth.complete(callback)
        self.assertEqual(self.auth.snapshot()['phase'],'expired');self.assertEqual(self.calls,[])
        callback=self.begin()[2];self.now=700;self.assertEqual(self.auth.snapshot()['phase'],'expired')
        with self.assertRaises(CanvasAuthFault):self.auth.complete(callback)
        self.assertEqual(self.calls,[])
    def test_bad_and_backward_clock_fail_closed(self):
        for value in (float('nan'),float('inf'),True,99):
            self.now=100;auth=CanvasPublicAuthorization(self.client,self.exchange,_clock=lambda:self.now)
            auth.begin(expected_generation=0,human_confirmed=True);self.now=value
            with self.assertRaises(CanvasAuthFault):auth.snapshot()
            self.now=100;self.assertEqual(auth.snapshot()['phase'],'clock-refused');self.assertIsNone(auth.snapshot()['user_id']);auth.close()
        self.assertEqual(self.calls,[])
    def test_malformed_token_responses_leave_no_connection_or_exception_context(self):
        valid=json.loads(response());bad=[b'',b'[]',b'null',b'x'*16385,b'{"access_token":"ACCESS_CANARY","access_token":"SECOND"}',b'{"bad":NaN}',b'\xff',b'['*1000+b']'*1000]
        for key,value in [('expires_in',True),('expires_in',0),('expires_in',86401),('token_type','bearer'),('access_token','A\nB'),('access_token','not:a:bearer'),('access_token',None),('refresh_token','')]:
            item=dict(valid);item[key]=value;bad.append(json.dumps(item).encode())
        for user in ({'id':True},{'id':'42'},{'id':0},{'id':2**63},None):bad.append(json.dumps(dict(valid,user=user)).encode())
        for raw in bad:
            self.answer=raw;callback=self.begin()[2]
            with self.subTest(raw=raw[:30]),self.assertRaisesRegex(CanvasAuthFault,'^canvas-auth-exchange-unavailable$') as caught:self.auth.complete(callback)
            self.assertIsNone(caught.exception.__context__);self.assertEqual(self.auth.snapshot()['phase'],'reconnect-required');self.no_authority(self.auth.snapshot());self.assertIsNone(self.auth.snapshot()['user_id'])
    def test_provider_failure_is_secret_free_and_not_automatically_retried(self):
        self.answer=RuntimeError('ACCESS_CANARY REFRESH_CANARY');callback=self.begin()[2]
        with self.assertRaises(CanvasAuthFault) as caught:self.auth.complete(callback)
        self.assertIsNone(caught.exception.__context__);self.assertNotIn('CANARY',str(caught.exception))
        with self.assertRaises(CanvasAuthFault):self.auth.complete(callback)
        self.assertEqual(len(self.calls),1)
    def test_access_expiry_can_refresh_rotates_token_and_preserves_principal(self):
        status=self.connect();self.now=160;self.assertEqual(self.auth.snapshot()['phase'],'refresh-required')
        self.answer=response('SECOND_ACCESS','SECOND_REFRESH');next_status=self.auth.refresh(expected_generation=status['generation'])
        self.assertEqual((next_status['user_id'],next_status['connection_id']),('42',status['connection_id']))
        self.assertEqual(self.calls[-1][1],dict(grant_type='refresh_token',client_id='1234',redirect_uri=CALLBACK,refresh_token='REFRESH_CANARY'))
        self.answer=response('THIRD_ACCESS','THIRD_REFRESH');self.auth.refresh(expected_generation=status['generation'])
        self.assertEqual(self.calls[-1][1]['refresh_token'],'SECOND_REFRESH');self.no_authority(next_status)
    def test_missing_rotated_refresh_and_changed_user_require_reconnection(self):
        missing=json.loads(response());del missing['refresh_token']
        for raw in (response(user=43),response(),json.dumps(missing).encode()):
            status=self.connect();self.answer=raw
            with self.assertRaises(CanvasAuthFault):self.auth.refresh(expected_generation=status['generation'])
            self.assertEqual(self.auth.snapshot()['phase'],'reconnect-required');self.assertIsNone(self.auth.snapshot()['connection_id'])
            count=len(self.calls)
            with self.assertRaises(CanvasAuthFault):self.auth.refresh(expected_generation=status['generation'])
            self.assertEqual(len(self.calls),count);self.answer=response()
    def test_late_response_cannot_publish(self):
        def late(origin,fields,**options):self.now+=30;return response()
        self.auth._exchange=late;callback=self.begin()[2]
        with self.assertRaises(CanvasAuthFault):self.auth.complete(callback)
        self.assertEqual(self.auth.snapshot()['phase'],'reconnect-required');self.assertIsNone(self.auth.snapshot()['user_id'])
    def race(self,refresh=False):
        status=self.connect() if refresh else None
        callback=None if refresh else self.begin()[2]
        entered,release=threading.Event(),threading.Event();out=[];hits=[]
        def blocked(origin,fields,**options):
            hits.append(options['cancel']);entered.set();self.assertTrue(release.wait(3));return response('LATE_ACCESS','LATE_REFRESH')
        self.auth._exchange=blocked
        def worker():
            try:out.append(self.auth.refresh(expected_generation=status['generation']) if refresh else self.auth.complete(callback))
            except CanvasAuthFault as exc:out.append(str(exc))
        thread=threading.Thread(target=worker);thread.start()
        try:
            self.assertTrue(entered.wait(2))
            if refresh:
                with self.assertRaises(CanvasAuthFault):self.auth.refresh(expected_generation=1)
            self.auth.disconnect(expected_generation=1)
            if not refresh:self.auth.begin(expected_generation=2,human_confirmed=True)
        finally:release.set();thread.join(3)
        self.assertFalse(thread.is_alive());self.assertEqual(len(hits),1);self.assertTrue(hits[0].is_set());self.assertEqual(out,['canvas-auth-stale']);self.assertIsNone(self.auth.snapshot()['user_id'])
        self.assertEqual(self.auth.snapshot()['phase'],'disconnected' if refresh else 'authorizing')
    def test_disconnect_and_new_attempt_beat_late_exchange(self):self.race()
    def test_single_flight_refresh_and_disconnect_beat_late_rotation(self):self.race(True)
    def test_known_rfc7636_s256_vector_and_independent_attempt_entropy(self):
        # RFC7636 Appendix B: an independent known expected value, not a second
        # computation of the implementation's algorithm.
        with patch('imperium.canvas_connection_setup.secrets.token_urlsafe',side_effect=['S'*43,'dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk']):
            _,params,_=self.begin()
        self.assertEqual(params['code_challenge'],['E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM'])
        _,next_params,_=self.begin()
        self.assertNotEqual(params['state'],next_params['state'])
        self.assertNotEqual(params['code_challenge'],next_params['code_challenge'])
    def test_bad_callback_fault_does_not_retain_decoder_exception(self):
        _,_,callback=self.begin()
        with self.assertRaises(CanvasAuthFault) as caught:self.auth.complete(callback.replace('SYNTHETIC_CODE','%ff'))
        self.assertIsNone(caught.exception.__context__)
    def test_failed_refresh_does_not_retain_or_retry_old_credentials(self):
        status=self.connect();self.answer=RuntimeError('REFRESH_CANARY')
        with self.assertRaises(CanvasAuthFault):self.auth.refresh(expected_generation=status['generation'])
        self.assertIsNone(self.auth.snapshot()['user_id']);self.assertEqual(self.auth.snapshot()['phase'],'reconnect-required')
        count=len(self.calls)
        with self.assertRaises(CanvasAuthFault):self.auth.refresh(expected_generation=status['generation'])
        self.assertEqual(len(self.calls),count)
    def test_close_terminal_for_previously_valid_callback(self):
        callback=self.begin()[2];self.auth.close();self.auth.close();self.assertEqual(self.auth.snapshot()['phase'],'closed')
        with self.assertRaises(CanvasAuthFault):self.auth.complete(callback)
        with self.assertRaises(CanvasAuthFault):self.auth.begin(expected_generation=3,human_confirmed=True)
        self.assertEqual(self.calls,[])

if __name__=='__main__':unittest.main()
