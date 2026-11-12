"""Observe selector-only schema on real loopback transport; no real model."""
import json
import unittest
from unittest import mock
from imperium.local_model import complete_fixture, new_session_key, SELECTOR_SCHEMA, ModelError
from imperium.runtime import LocalRuntime, RuntimeFault
from tests.test_local_model import _OneShot, _read_request, _send, _answer


class SelectorFormatTests(unittest.TestCase):
    def test_fixed_schema_channel_not_native_tool_authority(self):
        observed=[]
        def handler(conn):
            _,body=_read_request(conn);observed.append(json.loads(body))
            _send(conn,200,'OK',_answer('{"tool":"capabilities","arguments":{}}'))
        server=_OneShot(handler)
        try:
            result=complete_fixture(server.port,new_session_key(),'Synthetic unsupported action',512,selector=True)
        finally:server.close()
        self.assertIn('capabilities',result.content)
        self.assertEqual(observed[0]['response_format'],{'type':'json_object','schema':SELECTOR_SCHEMA})
        self.assertNotIn('tools',observed[0]);self.assertNotIn('tool_choice',observed[0])
        for bad in [1,{},'yes']:
            with self.assertRaisesRegex(ModelError,'selector-mode'):complete_fixture(1,new_session_key(),'Synthetic',selector=bad)
    def test_runtime_forwards_only_explicit_boolean_selector(self):
        runtime=LocalRuntime();runtime._state='ready';runtime._port=12345;runtime._key='a'*64
        with mock.patch('imperium.runtime.complete_fixture',return_value='synthetic') as transport:
            self.assertEqual(runtime.complete('Synthetic',512,selector=True),'synthetic')
            self.assertEqual(transport.call_args.kwargs,{'selector':True})
            runtime.complete('Synthetic',128)
            self.assertEqual(transport.call_args.kwargs,{})
            with self.assertRaisesRegex(RuntimeFault,'selector-mode'):runtime.complete('Synthetic',selector='yes')
        runtime.close()
