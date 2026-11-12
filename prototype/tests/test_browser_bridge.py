import io
import struct
import unittest

from imperium.browser_bridge import BrowserBridge, encode_frame, read_frame, MAX_FRAME
from imperium.runtime import RuntimeFault


class FrameTests(unittest.TestCase):
    def test_fragmented_unicode_and_multiple_frames(self):
        class Fragmented(io.BytesIO):
            def read(self, size=-1):
                return super().read(min(size, 1))
        stream = Fragmented(encode_frame({'x':'café'}) + encode_frame({'y':2}))
        self.assertEqual(read_frame(stream), {'x':'café'})
        self.assertEqual(read_frame(stream), {'y':2})
        self.assertIsNone(read_frame(stream))

    def test_invalid_input_and_truncation(self):
        for raw in (b'\x01', struct.pack('=I', MAX_FRAME+1), struct.pack('=I', 0),
                    struct.pack('=I', 3)+b'{}', struct.pack('=I', 2)+b'\xff\xff'):
            with self.subTest(raw=raw), self.assertRaises(RuntimeFault):
                read_frame(io.BytesIO(raw))
        for body in (b'{"a":1,"a":2}', b'{"a":NaN}', b'[]', b'{"x":"\\ud800"}', b'['*1100+b']'*1100):
            with self.subTest(body=body), self.assertRaises(RuntimeFault):
                read_frame(io.BytesIO(struct.pack('=I',len(body))+body))
        for value in ([], {'a':float('nan')}, {'a':'\ud800'}, {'a':'x'*MAX_FRAME}):
            with self.assertRaises(RuntimeFault):
                encode_frame(value)


class BridgeTests(unittest.TestCase):
    def setUp(self):
        self.now = [10]
        self.bridge = BrowserBridge('a'*32, clock=lambda:self.now[0])
        self.session = self.bridge.connect('chrome-extension://'+'a'*32+'/')['session']

    def prepare(self):
        return self.bridge.prepare('take me to doordash')

    def result(self, identity, status='opened', tab=3):
        return {'type':'result','id':identity,'status':status,'tab_id':tab}

    def test_explicit_only_no_arbitrary_url_or_execution(self):
        for text in ('https://evil.test', 'open gmail', 'send email', {'url':'https://evil.test'}):
            with self.assertRaises(RuntimeFault):
                self.bridge.prepare(text)
        op = self.prepare()
        op['url'] = 'https://evil.test'
        self.assertEqual(self.bridge.exchange(self.session, {'type':'poll'})['url'], 'https://www.doordash.com/')
        self.assertEqual(self.bridge.exchange(self.session, {'type':'poll'}), {'type':'idle'})

    def test_ack_is_report_not_page_proof_and_first_wins(self):
        op = self.prepare()
        self.bridge.exchange(self.session, {'type':'poll'})
        result = self.bridge.exchange(self.session, self.result(op['id']))
        self.assertEqual(result['status'], 'extension-reported-opened')
        self.assertEqual(result['page'], 'not-observed')
        self.assertEqual(self.bridge.exchange(self.session, self.result(op['id'],'failed',None)), result)

    def test_cancel_and_reconnect_do_not_retry_or_revive(self):
        taken = self.prepare(); self.bridge.exchange(self.session, {'type':'poll'})
        queued = self.prepare(); self.bridge.cancel()
        with self.assertRaises(RuntimeFault):
            self.bridge.exchange(self.session, self.result(taken['id']))
        session = self.bridge.connect(self.bridge.origin)['session']
        self.assertEqual(self.bridge.exchange(session, {'type':'poll'}), {'type':'idle'})
        self.assertEqual(self.bridge.status(taken['id'])['status'], 'outcome-unknown')
        self.assertEqual(self.bridge.status(queued['id'])['status'], 'not-sent')
        self.assertEqual(self.bridge.exchange(session,self.result(queued['id']))['status'],'not-sent')

    def test_reconnect_invalidates_old_session_and_queued_work(self):
        op = self.prepare(); new = self.bridge.connect(self.bridge.origin)['session']
        with self.assertRaises(RuntimeFault):
            self.bridge.exchange(self.session, {'type':'poll'})
        self.assertEqual(self.bridge.exchange(new, {'type':'poll'}), {'type':'idle'})
        self.assertEqual(self.bridge.status(op['id'])['status'],'not-sent')

    def test_expiry_before_dispatch_and_after_dispatch(self):
        op=self.prepare(); self.now[0]=310
        with self.assertRaises(RuntimeFault):
            self.bridge.exchange(self.session, {'type':'poll'})
        self.assertEqual(self.bridge.status(op['id'])['status'],'not-sent')
        self.session=self.bridge.connect(self.bridge.origin)['session']
        op=self.prepare(); self.bridge.exchange(self.session,{'type':'poll'}); self.now[0]=610
        with self.assertRaises(RuntimeFault):
            self.bridge.exchange(self.session,self.result(op['id']))
        self.assertEqual(self.bridge.status(op['id'])['status'],'outcome-unknown')

    def test_origin_closed_schema_and_boolean_tab_id(self):
        for origin in (self.bridge.origin+'evil', 'https://evil.test', None):
            with self.assertRaises(RuntimeFault): self.bridge.connect(origin)
        op=self.prepare()
        for message in ({'type':'poll','url':'https://evil.test'}, self.result(op['id'],tab=True),
                        self.result(op['id'],'failed',3), self.result('missing'), [],
                        self.result(op['id'],'unknown',None)):
            with self.assertRaises(RuntimeFault): self.bridge.exchange(self.session,message)
        self.assertEqual(self.bridge.status(op['id'])['status'],'queued')
        self.bridge.cancel(close=True)
        with self.assertRaises(RuntimeFault): self.bridge.connect(self.bridge.origin)

    def test_status_expires_without_poll(self):
        op=self.prepare(); self.now[0]=310
        self.assertEqual(self.bridge.status(op['id'])['status'],'not-sent')

    def test_bound_and_copy(self):
        for _ in range(64): self.prepare()
        with self.assertRaises(RuntimeFault): self.prepare()
        identity=self.bridge.exchange(self.session,{'type':'poll'})['id']
        view=self.bridge.status(identity); view['status']='fake'
        self.assertEqual(self.bridge.status(identity)['status'],'dispatched')


if __name__ == '__main__':
    unittest.main()
