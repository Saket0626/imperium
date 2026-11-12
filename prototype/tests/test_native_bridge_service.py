import os
from pathlib import Path
import socket
import time
import unittest

from imperium.native_bridge_service import NativeService, NativeClient, SocketFrames
from imperium.runtime import RuntimeFault


class NativeServiceTests(unittest.TestCase):
    def setUp(self):
        self.service=NativeService('a'*32,frame_seconds=0.15)
        self.addCleanup(self.service.close)
        self.config=self.service.configuration()

    def client(self):
        client=NativeClient(self.config,self.config['origin']);self.addCleanup(client.close);return client

    def test_private_ephemeral_socket_and_explicit_navigation_only(self):
        self.assertEqual(Path(self.service.path).stat().st_mode & 0o777,0o600)
        self.assertEqual(Path(self.service.path).parent.stat().st_mode & 0o777,0o700)
        client=self.client();hello=client.exchange({'type':'hello','version':1});session=hello['session']
        self.assertEqual(client.exchange({'type':'poll','session':session})['type'],'idle')
        op=self.service.bridge.prepare('open doordash')
        self.assertEqual(client.exchange({'type':'poll','session':session})['id'],op['id'])
        receipt=client.exchange({'type':'result','session':session,'id':op['id'],'status':'opened','tab_id':7})
        self.assertEqual(receipt['status'],'extension-reported-opened')
        self.assertEqual(self.service.bridge.status(op['id'])['page'],'not-observed')
        self.assertFalse(hello['reads']);self.assertFalse(hello['screen']);self.assertFalse(hello['accounts'])

    def test_wrong_token_or_origin_does_not_take_over_current_session(self):
        client=self.client();hello=client.exchange({'type':'hello','version':1});session=hello['session']
        for change in ({'token':'bad'}, {'origin':'chrome-extension://'+'b'*32+'/'}):
            with self.assertRaises(RuntimeFault):NativeClient(dict(self.config,**change),self.config['origin'])
        self.assertEqual(client.exchange({'type':'poll','session':session})['type'],'idle')

    def test_new_connection_old_cleanup_cannot_cancel_new_lease(self):
        old=self.client();old.exchange({'type':'hello','version':1})
        new=self.client();hello=new.exchange({'type':'hello','version':1})
        op=self.service.bridge.prepare('open doordash');old.close()
        self.assertEqual(new.exchange({'type':'poll','session':hello['session']})['id'],op['id'])

    def test_partial_frame_deadline_drops_connection_without_diagnostics(self):
        stream=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM);self.addCleanup(stream.close)
        stream.connect(self.service.path);stream.sendall(b'\x20')
        stream.settimeout(1)
        self.assertEqual(stream.recv(100),b'')

    def test_disconnect_marks_dispatched_unknown_no_replay(self):
        client=self.client();session=client.exchange({'type':'hello','version':1})['session']
        op=self.service.bridge.prepare('open doordash');client.exchange({'type':'poll','session':session});client.close()
        limit=time.monotonic()+1
        while self.service.bridge.status(op['id'])['status']=='dispatched' and time.monotonic()<limit:
            time.sleep(0.005)
        self.assertEqual(self.service.bridge.status(op['id'])['status'],'outcome-unknown')
        new=self.client();session=new.exchange({'type':'hello','version':1})['session']
        self.assertEqual(new.exchange({'type':'poll','session':session})['type'],'idle')

    def test_close_cleans_path_and_clients_and_is_idempotent(self):
        client=self.client();client.exchange({'type':'hello','version':1});path=self.service.path
        self.service.close();self.service.close()
        self.assertFalse(os.path.exists(path))
        with self.assertRaises(RuntimeFault):client.exchange({'type':'poll','session':'x'})

    def test_client_fault_never_echoes_secret_or_origin(self):
        bad=dict(self.config,token='PRIVATE_TOKEN_CANARY')
        try:NativeClient(bad,bad['origin'])
        except RuntimeFault as error:
            self.assertEqual(str(error),'native-pair')
        else:self.fail('bad token accepted')


if __name__=='__main__':unittest.main()
