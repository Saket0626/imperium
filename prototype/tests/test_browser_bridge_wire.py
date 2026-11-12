import io
import unittest

from imperium.browser_bridge import BrowserBridge, encode_frame, read_frame
from imperium.browser_bridge_wire import NativeConnection, serve
from imperium.runtime import RuntimeFault

ORIGIN='chrome-extension://'+'a'*32+'/'


class WireTests(unittest.TestCase):
    def setUp(self):
        self.bridge=BrowserBridge('a'*32)
        self.wire=NativeConnection(self.bridge, ORIGIN)

    def hello(self):
        return self.wire.handle({'type':'hello','version':1})['session']

    def test_exact_wire_matches_proposed_controller_contract(self):
        session=self.hello()
        op=self.bridge.prepare('open doordash')
        self.assertEqual(self.wire.handle({'type':'poll','session':session}),
            {'type':'navigate','session':session,'id':op['id'],'url':'https://www.doordash.com/'})
        receipt=self.wire.handle({'type':'result','session':session,'id':op['id'],'status':'opened','tab_id':3})
        self.assertEqual(receipt,{'type':'receipt','session':session,'id':op['id'],'status':'extension-reported-opened'})
        self.assertEqual(self.bridge.status(op['id'])['page'],'not-observed')
        self.assertEqual(self.wire.handle({'type':'poll','session':session}),{'type':'idle','session':session})

    def test_hello_types_version_and_origin_cannot_be_supplied_by_client(self):
        for value in (True, '1', 2, None):
            wire=NativeConnection(BrowserBridge('a'*32),ORIGIN)
            with self.assertRaises(RuntimeFault):wire.handle({'type':'hello','version':value})
        with self.assertRaises(RuntimeFault):self.wire.handle({'type':'hello','version':1,'origin':ORIGIN})
        with self.assertRaises(RuntimeFault):NativeConnection(self.bridge,'https://evil.test').handle({'type':'hello','version':1})

    def test_fault_closes_session_and_invalidates_pending(self):
        session=self.hello(); op=self.bridge.prepare('open doordash')
        with self.assertRaises(RuntimeFault):self.wire.handle({'type':'poll','session':session+'x'})
        self.assertEqual(self.bridge.status(op['id'])['status'],'not-sent')
        with self.assertRaises(RuntimeFault):self.wire.handle({'type':'poll','session':session})

    def test_disconnect_after_dispatch_does_not_replay(self):
        session=self.hello(); op=self.bridge.prepare('open doordash')
        self.wire.handle({'type':'poll','session':session}); self.wire.close(); self.wire.close()
        self.assertEqual(self.bridge.status(op['id'])['status'],'outcome-unknown')
        new=NativeConnection(self.bridge,ORIGIN); session=new.handle({'type':'hello','version':1})['session']
        self.assertEqual(new.handle({'type':'poll','session':session})['type'],'idle')

    def test_unexpected_order_or_keys_close_connection(self):
        for message in ({'type':'poll','session':'fake'}, [], {'type':'hello','version':1,'extra':False}):
            wire=NativeConnection(BrowserBridge('a'*32),ORIGIN)
            with self.assertRaises(RuntimeFault):wire.handle(message)
            with self.assertRaises(RuntimeFault):wire.handle({'type':'hello','version':1})
        session=self.hello()
        with self.assertRaises(RuntimeFault):self.wire.handle({'type':'hello','version':1})
        with self.assertRaises(RuntimeFault):self.wire.handle({'type':'poll','session':session})

    def test_stale_or_uninitialized_connection_close_cannot_cancel_new_lease(self):
        old_session=self.hello()
        fresh=NativeConnection(self.bridge,ORIGIN)
        current=fresh.handle({'type':'hello','version':1})['session']
        op=self.bridge.prepare('open doordash')
        with self.assertRaises(RuntimeFault):
            self.wire.handle({'type':'poll','session':old_session})
        untouched=NativeConnection(self.bridge,ORIGIN);untouched.close()
        self.assertEqual(fresh.handle({'type':'poll','session':current})['id'],op['id'])
        self.assertEqual(self.bridge.status(op['id'])['status'],'dispatched')

    def test_stream_framing_short_writes_and_eof_disconnect(self):
        class Short(io.BytesIO):
            def write(self, data):return super().write(data[:3])
        out=Short();serve(self.wire,io.BytesIO(encode_frame({'type':'hello','version':1})),out)
        out.seek(0); reply=read_frame(out)
        self.assertEqual(reply['type'],'hello'); self.assertFalse(reply['accounts'])
        with self.assertRaises(RuntimeFault):self.bridge.prepare('open doordash')

    def test_malformed_frame_sends_no_error_data_and_disconnects(self):
        self.hello(); op=self.bridge.prepare('open doordash');out=io.BytesIO()
        with self.assertRaises(RuntimeFault):serve(self.wire,io.BytesIO(b'\xff'),out)
        self.assertEqual(out.getvalue(),b'');self.assertEqual(self.bridge.status(op['id'])['status'],'not-sent')

    def test_write_or_flush_failure_cancels_connection(self):
        for mode in ('write','flush'):
            class Broken(io.BytesIO):
                def write(self,data):
                    if mode=='write':return 0
                    return super().write(data)
                def flush(self):raise OSError('private diagnostic')
            bridge=BrowserBridge('a'*32);wire=NativeConnection(bridge,ORIGIN)
            with self.assertRaises((RuntimeFault,OSError)):
                serve(wire,io.BytesIO(encode_frame({'type':'hello','version':1})),Broken())
            with self.assertRaises(RuntimeFault):bridge.prepare('open doordash')


if __name__=='__main__':unittest.main()
