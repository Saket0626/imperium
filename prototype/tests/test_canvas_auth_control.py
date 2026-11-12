"""Real private socketpairs with synthetic OAuth only, no native UI/provider."""
import json
import subprocess
import sys
from pathlib import Path
import socket
import struct
import threading
import unittest
from urllib.parse import parse_qs,urlsplit,urlencode
from imperium.canvas_connection_setup import CanvasPublicAuthorization,CanvasPublicClient
from imperium.native_web import (CanvasAuthControlService,CanvasAuthControlClient,CanvasControlFault,
    _control_send,_control_receive,_control_request,_control_result,_control_socket)

CLIENT=CanvasPublicClient('https://school.example.test','1234','https://publisher.example.test/oauth/canvas',('url:GET|/api/v1/courses',))
EPOCH='a'*32
BODY=json.dumps(dict(access_token='ACCESS_CANARY',refresh_token='REFRESH_CANARY',expires_in=60,token_type='Bearer',user={'id':42})).encode()

class ChannelTests(unittest.TestCase):
    def setUp(self):self.owners=[];self.sockets=[];self.calls=[]
    def tearDown(self):
        for owner in self.owners:owner.close()
        for sock in self.sockets:sock.close()
    def pair(self):
        pair=socket.socketpair();self.sockets.extend(pair);return pair
    def factory(self,client):return CanvasPublicAuthorization(client,self.exchange)
    def exchange(self,origin,fields,**options):self.calls.append((origin,dict(fields),options));return BODY
    def channel(self,exchange=None,default=False):
        if exchange is not None:self.exchange=exchange
        a,b=self.pair()
        service=CanvasAuthControlService(a,EPOCH,CLIENT,**({} if default else {'_auth_factory':self.factory}))
        client=CanvasAuthControlClient(b,EPOCH,CLIENT);self.owners.extend((client,service));return service,client
    def callback(self,client):
        begin=client.request('begin',generation=0,human_confirmed=True)
        state=parse_qs(urlsplit(begin['authorization_url']).query)['state'][0]
        return CLIENT.callback+'?'+urlencode(dict(state=state,code='CODE_CANARY'))
    def test_connected_status_has_no_tokens_verifier_or_processing_authority(self):
        service,client=self.channel();callback=self.callback(client)
        state=client.request('callback',callback_url=callback)
        self.assertEqual((state['phase'],state['user_id']),('connected','42'))
        self.assertFalse(state['account_read']);self.assertFalse(state['processing']);self.assertFalse(state['learning']);self.assertFalse(state['action_authority'])
        self.assertNotIn('CANARY',repr(state));self.assertNotIn('code_verifier',repr(state));self.assertEqual(len(self.calls),1)
        self.assertEqual(client.request('status')['generation'],1)
        self.assertEqual(client.request('cancel',generation=1)['phase'],'connected')
        state=client.request('disconnect',generation=1);self.assertEqual((state['phase'],state['generation']),('disconnected',2))
        self.assertIsNone(state['connection_id'])
    def test_default_channel_starts_no_child_and_confirms_owned_cleanup_when_closed(self):
        service,client=self.channel(default=True);self.callback(client)
        transport=service._auth.cleanup_status()['transport']
        self.assertFalse(transport['in_flight']);self.assertFalse(transport['cleanup_uncertain'])
        value=service.close();self.assertTrue(value['owned_child_cleanup_confirmed']);self.assertTrue(value['operation_finished'])
        self.assertEqual(value,service.close())
    def test_status_and_cancel_overtake_blocked_exchange_without_reauthorization(self):
        entered,release=threading.Event(),threading.Event();seen=[];out=[]
        def blocked(origin,fields,**options):
            seen.append(options['cancel']);entered.set();self.assertTrue(release.wait(3));return BODY
        service,client=self.channel(blocked);callback=self.callback(client)
        def run():
            try:out.append(client.request('callback',callback_url=callback))
            except CanvasControlFault as exc:out.append(str(exc))
        thread=threading.Thread(target=run);thread.start()
        try:
            self.assertTrue(entered.wait(2));self.assertEqual(client.request('status')['phase'],'exchanging')
            with self.assertRaises(CanvasControlFault):client.request('begin',generation=1,human_confirmed=True)
            value=client.request('cancel',generation=1);self.assertEqual(value['generation'],2);self.assertTrue(seen[0].is_set())
        finally:release.set();thread.join(3)
        self.assertFalse(thread.is_alive());self.assertEqual(out,['auth-control-operation-refused'])
        self.assertEqual(client.request('status')['phase'],'disconnected')
    def test_invalid_request_schema_is_local_and_channel_remains_healthy(self):
        service,client=self.channel()
        for op,fields in [('refresh',{}),('status',{'url':'https://evil.example'}),('begin',{'generation':True,'human_confirmed':True}),('begin',{'generation':0,'human_confirmed':1}),('callback',{'callback_url':'x\n'}),('status',{'client_id':'999'}),('status',{'token':'CANARY'}),('status',{'id':50})]:
            with self.subTest(op=op,fields=fields),self.assertRaises(CanvasControlFault):client.request(op,**fields)
        for timeout in (True,0,float('inf'),float('nan'),10**1000):
            with self.assertRaises(CanvasControlFault):client.request('status',timeout=timeout)
        self.assertEqual(client.request('status')['phase'],'disconnected');self.assertEqual(self.calls,[])
    def test_published_uri_and_raw_error_cannot_escape_result_schema(self):
        service,client=self.channel()
        with self.assertRaises(CanvasControlFault) as caught:client.request('callback',callback_url=CLIENT.callback+'?code=CODE_CANARY&state='+'X'*43)
        self.assertNotIn('CANARY',str(caught.exception));self.assertIsNone(caught.exception.__context__)
        self.assertEqual(self.calls,[])
        state=service._auth.snapshot()
        for extra in ({'access_token':'ACCESS_CANARY'},{'processing':True},{'origin':'https://evil.example'},{'requested_scopes':['url:POST|/api/v1/courses']},{'user_id':str(2**63)}):
            with self.assertRaises(ValueError):_control_result(dict(state,**extra),'status',CLIENT)
        value=service._auth.begin(expected_generation=0,human_confirmed=True)
        for url in (value['authorization_url'].replace('school.example.test','evil.example'),value['authorization_url']+'#',value['authorization_url']+'&code_verifier=CANARY'):
            with self.assertRaises(ValueError):_control_result(dict(value,authorization_url=url),'begin',CLIENT)
    def test_raw_wrong_epoch_replay_unknown_op_and_duplicate_keys_close_service(self):
        for kind in ('epoch','replay','op','duplicate'):
            a,b=self.pair();service=CanvasAuthControlService(a,EPOCH,CLIENT,_auth_factory=self.factory);self.owners.append(service)
            value=dict(profile='canvas-auth-control-v2',epoch=EPOCH,id=1,op='status')
            if kind=='replay':
                _control_send(b,threading.Event(),value);self.assertTrue(_control_receive(b,threading.Event())['ok'])
            if kind=='epoch':value['epoch']='b'*32
            if kind=='op':value['op']='post'
            if kind=='duplicate':
                raw=(json.dumps(value)[:-1]+',"op":"status"}').encode();b.sendall(struct.pack('>I',len(raw))+raw)
            else:_control_send(b,threading.Event(),value)
            self.assertTrue(service._stop.wait(2));self.assertTrue(service.close()['operation_finished'])
        self.assertEqual(self.calls,[])
    def test_partial_frame_deadline_and_peer_eof_close_without_dispatch(self):
        for partial in (True,False):
            a,b=self.pair();service=CanvasAuthControlService(a,EPOCH,CLIENT,_auth_factory=self.factory);self.owners.append(service)
            if partial:b.sendall(b'\x00')
            else:b.close()
            self.assertTrue(service._stop.wait(3));service.close()
        self.assertEqual(self.calls,[])
    def test_timeout_closes_channel_wakes_waiters_and_does_not_replay(self):
        a,b=self.pair();client=CanvasAuthControlClient(a,EPOCH,CLIENT);self.owners.append(client)
        with self.assertRaises(CanvasControlFault):client.request('status',timeout=.05)
        self.assertTrue(client._stop.is_set())
        with self.assertRaises(CanvasControlFault):client.request('status')
    def test_four_pending_limit_is_bounded_and_close_wakes_all(self):
        a,b=self.pair();client=CanvasAuthControlClient(a,EPOCH,CLIENT);self.owners.append(client);out=[]
        def run():
            try:out.append(client.request('status',timeout=3))
            except CanvasControlFault as exc:out.append(str(exc))
        threads=[threading.Thread(target=run) for _ in range(4)]
        for thread in threads:thread.start()
        messages=[_control_receive(b,threading.Event()) for _ in range(4)]
        self.assertEqual([x['id'] for x in messages],[1,2,3,4])
        with self.assertRaises(CanvasControlFault):client.request('status')
        client.close()
        for thread in threads:thread.join(2);self.assertFalse(thread.is_alive())
        self.assertEqual(out,['auth-control-unavailable']*4)
    def test_out_of_order_older_result_cannot_restore_old_generation(self):
        a,b=self.pair();client=CanvasAuthControlClient(a,EPOCH,CLIENT);self.owners.append(client);out=[]
        auth=self.factory(CLIENT);self.addCleanup(auth.close);base=auth.snapshot()
        def run():
            try:out.append(client.request('status',timeout=3))
            except CanvasControlFault as exc:out.append(str(exc))
        threads=[threading.Thread(target=run) for _ in range(2)]
        for thread in threads:thread.start()
        first,second=(_control_receive(b,threading.Event()) for _ in range(2))
        for request,generation in ((second,2),(first,1)):
            _control_send(b,threading.Event(),dict(profile='canvas-auth-control-result-v2',epoch=EPOCH,id=request['id'],ok=True,result=dict(base,generation=generation),reason=None))
        for thread in threads:thread.join(2);self.assertFalse(thread.is_alive())
        self.assertEqual(sum(type(x)is dict and x['generation']==2 for x in out),1)
        self.assertIn('auth-control-stale-result',out)
    def test_bad_reply_never_returns_private_fields_or_reason_text(self):
        for kind in ('private','reason','epoch'):
            a,b=self.pair();client=CanvasAuthControlClient(a,EPOCH,CLIENT);self.owners.append(client);out=[]
            auth=self.factory(CLIENT);self.addCleanup(auth.close)
            def run():
                try:out.append(client.request('status',timeout=2))
                except CanvasControlFault as exc:out.append(str(exc))
            thread=threading.Thread(target=run);thread.start();request=_control_receive(b,threading.Event())
            value=dict(profile='canvas-auth-control-result-v2',epoch=EPOCH,id=request['id'],ok=True,result=auth.snapshot(),reason=None)
            if kind=='private':value['result']['refresh_token']='REFRESH_CANARY'
            elif kind=='reason':value.update(ok=False,result=None,reason='REFRESH_CANARY')
            else:value['epoch']='b'*32
            _control_send(b,threading.Event(),value);thread.join(3)
            self.assertFalse(thread.is_alive());self.assertEqual(out,['auth-control-unavailable'])
            self.assertNotIn('CANARY',repr(out))
    def test_channel_peer_close_signals_inflight_and_reports_injected_uncertainty(self):
        entered,release=threading.Event(),threading.Event();events=[];out=[]
        def blocked(origin,fields,**options):events.append(options['cancel']);entered.set();release.wait(3);return BODY
        service,client=self.channel(blocked);callback=self.callback(client)
        def run():
            try:out.append(client.request('callback',callback_url=callback))
            except CanvasControlFault as exc:out.append(str(exc))
        thread=threading.Thread(target=run);thread.start()
        try:
            self.assertTrue(entered.wait(2));client.close();self.assertTrue(service._stop.wait(2));self.assertTrue(events[0].is_set())
            value=service.close();self.assertFalse(value['owned_child_cleanup_confirmed'])
        finally:release.set();thread.join(3)
        self.assertEqual(out,['auth-control-unavailable']);self.assertTrue(service.close()['operation_finished'])
    def test_poisoned_owned_transport_refuses_new_authorization_before_uri(self):
        service,client=self.channel(default=True)
        service._auth._owned_exchange._unreaped=object() # synthetic uncertainty, not a process
        with self.assertRaises(CanvasControlFault):client.request('begin',generation=0,human_confirmed=True)
        state=client.request('status');self.assertEqual((state['phase'],state['generation']),('disconnected',0))
        self.assertFalse(service.close()['owned_child_cleanup_confirmed'])
    def test_factory_failure_closes_transferred_endpoint_and_has_no_error_context(self):
        a,b=self.pair()
        def failed(client):raise RuntimeError('REFRESH_CANARY')
        with self.assertRaises(CanvasControlFault) as caught:CanvasAuthControlService(a,EPOCH,CLIENT,_auth_factory=failed)
        self.assertEqual(a.fileno(),-1);self.assertNotIn('CANARY',str(caught.exception));self.assertIsNone(caught.exception.__context__)
    def test_actual_inherited_socketpair_with_synthetic_child_service(self):
        a,b=self.pair();root=str(Path(__file__).resolve().parents[1])
        script='import sys,socket,json;sys.path.insert(0,'+repr(root)+');from imperium.native_web import CanvasAuthControlService;from imperium.canvas_connection_setup import CanvasPublicAuthorization,CanvasPublicClient;c=CanvasPublicClient('+repr(CLIENT.origin)+',"1234",'+repr(CLIENT.callback)+','+repr(CLIENT.scopes)+');s=CanvasAuthControlService(socket.socket(fileno=int(sys.argv[1])),'+repr(EPOCH)+',c,_auth_factory=lambda v:CanvasPublicAuthorization(v,lambda *a,**k:'+repr(BODY)+'));assert s._stop.wait(4);r=s.close();print(json.dumps({"channel_closed":r["channel_closed"],"operation_finished":r["operation_finished"]}))'
        process=subprocess.Popen([sys.executable,'-I','-S','-B','-c',script,str(b.fileno())],pass_fds=(b.fileno(),),close_fds=True,cwd='/',env={},stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        b.close();client=CanvasAuthControlClient(a,EPOCH,CLIENT);self.owners.append(client)
        try:
            callback=self.callback(client);state=client.request('callback',callback_url=callback)
            self.assertEqual((state['phase'],state['user_id']),('connected','42'));self.assertNotIn('CANARY',repr(state))
            client.close();stdout,stderr=process.communicate(timeout=4)
            self.assertEqual((process.returncode,stderr),(0,b''));self.assertEqual(json.loads(stdout),dict(channel_closed=True,operation_finished=True))
        finally:
            if process.poll() is None:process.kill();process.communicate(timeout=2)
    def test_quiesce_acknowledges_owned_cleanup_before_channel_eof(self):
        service,client=self.channel(default=True);self.callback(client)
        result=client.request('quiesce')
        self.assertEqual(result,dict(profile='canvas-auth-quiesce-v1',auth_closed=True,operation_finished=True,owned_child_cleanup_confirmed=True))
        with self.assertRaises(CanvasControlFault):client.request('status')
        self.assertTrue(service._stop.wait(2));self.assertTrue(service.close()['owned_child_cleanup_confirmed'])
    def test_quiesce_preempts_active_callback_and_preserves_unknown_resources(self):
        entered,release=threading.Event(),threading.Event();out=[];events=[]
        def blocked(origin,fields,**options):events.append(options['cancel']);entered.set();release.wait(3);return BODY
        service,client=self.channel(blocked);callback=self.callback(client)
        def run():
            try:out.append(client.request('callback',callback_url=callback))
            except CanvasControlFault as exc:out.append(str(exc))
        thread=threading.Thread(target=run);thread.start()
        try:
            self.assertTrue(entered.wait(2));result=client.request('quiesce');self.assertTrue(events[0].is_set())
            self.assertTrue(result['auth_closed']);self.assertFalse(result['operation_finished']);self.assertFalse(result['owned_child_cleanup_confirmed'])
        finally:release.set();thread.join(3)
        self.assertFalse(thread.is_alive());self.assertEqual(out,['auth-control-quiesced'])
    def test_quiesce_has_reserved_slot_and_drains_known_superseded_replies(self):
        a,b=self.pair();client=CanvasAuthControlClient(a,EPOCH,CLIENT);self.owners.append(client);out=[]
        auth=self.factory(CLIENT);self.addCleanup(auth.close);state=auth.snapshot()
        def run():
            try:out.append(client.request('status',timeout=3))
            except CanvasControlFault as exc:out.append(str(exc))
        threads=[threading.Thread(target=run) for _ in range(4)]
        for thread in threads:thread.start()
        requests=[_control_receive(b,threading.Event()) for _ in range(4)]
        acknowledgments=[]
        def quiesce():
            try:acknowledgments.append(client.request('quiesce',timeout=3))
            except CanvasControlFault as exc:acknowledgments.append(str(exc))
        closing=threading.Thread(target=quiesce);closing.start();request=_control_receive(b,threading.Event());self.assertEqual(request['op'],'quiesce')
        for old in requests:
            _control_send(b,threading.Event(),dict(profile='canvas-auth-control-result-v2',epoch=EPOCH,id=old['id'],ok=True,result=state,reason=None))
        result=dict(profile='canvas-auth-quiesce-v1',auth_closed=True,operation_finished=False,owned_child_cleanup_confirmed=False)
        _control_send(b,threading.Event(),dict(profile='canvas-auth-control-result-v2',epoch=EPOCH,id=request['id'],ok=True,result=result,reason=None))
        for thread in [*threads,closing]:thread.join(2);self.assertFalse(thread.is_alive())
        self.assertEqual(out,['auth-control-quiesced']*4);self.assertEqual(acknowledgments,[result])
    def test_only_connected_unix_stream_and_exact_epoch_are_admitted(self):
        for sock in (socket.socket(socket.AF_INET,socket.SOCK_STREAM),socket.socket(socket.AF_UNIX,socket.SOCK_DGRAM),socket.socket(socket.AF_UNIX,socket.SOCK_STREAM)):
            self.sockets.append(sock)
            with self.assertRaises(CanvasControlFault):_control_socket(sock,EPOCH,CLIENT)
        a,b=self.pair()
        for epoch in ('A'*32,'a'*31,True):
            with self.assertRaises(CanvasControlFault):_control_socket(a,epoch,CLIENT)
        _control_socket(a,EPOCH,CLIENT);self.assertFalse(a.get_inheritable())

if __name__=='__main__':unittest.main()
