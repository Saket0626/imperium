"""Actual private Unix and loopback HTTP, synthetic sources, NO Chrome install."""
from pathlib import Path
import tempfile
import threading
import unittest
from unittest import mock
from imperium import native_web
from imperium.native_bridge_service import NativeClient
from imperium.native_bridge_host import load_configuration
from imperium.runtime import RuntimeFault
from imperium.web import create_server
from tests import test_web_chat as helpers
from tests.test_browser_selection import packet

SOURCE='https://canvas.example.test'
NATIVE='chrome-extension://'+'a'*32+'/'


class ScopedNativeHTTPTests(unittest.TestCase):
    post=helpers.ChatHTTPTests.post
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix='imperium-scoped-web-')
        self.root=Path(self.tmp.name).resolve();self.predictor=helpers.Predictor()
        with mock.patch('imperium.web.LocalRuntime',return_value=self.predictor):
            self.app=native_web.PairedApplication(str(self.root/'state'),0,'a'*32,str(self.root/'native'),source_origin=SOURCE)
        self.server=self.app.server;self.thread=threading.Thread(target=self.server.serve_forever,daemon=True);self.thread.start()
        self.config=load_configuration(self.app.publication.path,NATIVE)
    def tearDown(self):
        self.server.shutdown();self.thread.join(3);self.app.close();self.tmp.cleanup()
        self.assertFalse(self.thread.is_alive())
    def grant(self):
        status=self.post({'cmd':'browser-read-status'})[1]
        return self.post({'cmd':'browser-read-issue','generation':status['generation'],'human_confirmed':True,'acknowledged':True})[1]

    def test_production_composition_is_same_broker_inbox_and_disabled_on_start(self):
        inbox=self.server.browser_selections
        self.assertIs(self.app.service._selection_receiver._inbox,inbox)
        self.assertIs(inbox._inbox._session.store.broker,self.server.broker)
        self.assertIs(self.server.navigation._bridge,self.app.service.bridge)
        status=self.post({'cmd':'browser-read-status'})[1]
        self.assertEqual(status['phase'],'disabled');self.assertEqual(status['authority'],'local-consent-only')
        client=NativeClient(self.config,NATIVE)
        try:
            with self.assertRaises(RuntimeFault):client.exchange({'type':'selection-hello','version':1})
        finally:client.close()
        self.assertEqual(self.server.broker.inspect_state()['sources'],[]);self.assertEqual(self.predictor.starts,0)

    def test_actual_unix_to_same_http_preview_then_explicit_source_storage(self):
        self.assertEqual(self.grant()['phase'],'active')
        client=NativeClient(self.config,NATIVE)
        try:
            hello=client.exchange({'type':'selection-hello','version':1})
            receipt=client.exchange({'type':'selection','session':hello['session'],
                'id':'00000000-0000-0000-0000-000000000002','packet':packet()})
        finally:client.close()
        self.assertEqual(self.server.broker.inspect_state()['sources'],[])
        pending=self.post({'cmd':'browser-selection-pending'})[1]
        self.assertEqual(pending['id'],receipt['preview_id']);self.assertEqual(pending['packet'],packet())
        saved=self.post({'cmd':'browser-selection-confirm','id':pending['id'],'human_confirmed':True,'acknowledged':True})[1]
        self.assertTrue(saved['eligible']);self.assertEqual(self.server.broker.source_snapshot(saved['source_id']).content,packet()['text'].encode())
        self.post({'cmd':'browser-read-revoke'});self.assertEqual(len(self.server.broker.inspect_state()['sources']),1)
        self.assertEqual(self.server.broker.effects(),[]);self.assertEqual(self.predictor.starts,0)

    def test_closed_permission_routes_and_authentication(self):
        before=self.post({'cmd':'browser-read-status'})[1]
        for body in [dict(cmd='browser-read-issue',generation=0,human_confirmed=1,acknowledged=True),
            dict(cmd='browser-read-issue',generation=True,human_confirmed=True,acknowledged=True),
            dict(cmd='browser-read-status',origin='https://evil.example'),dict(cmd='browser-read-revoke',packet=packet())]:
            self.assertEqual(self.post(body)[0],400)
        self.assertEqual(self.post({'cmd':'browser-read-issue','generation':0,'human_confirmed':True,'acknowledged':True},token='wrong')[0],403)
        self.assertEqual(self.post({'cmd':'browser-read-status'})[1],before)

    def test_stop_clear_or_revoke_invalidates_displayed_grant_and_pending_preview(self):
        for command in ['model-stop','chat-clear','browser-read-revoke']:
            active=self.grant();pending=self.server.browser_selections.offer(packet())
            stopped=self.post({'cmd':command})[1]
            if command in ['model-stop','chat-clear']:self.assertEqual(stopped['browser_text_consent'],'revoked')
            late=self.post({'cmd':'browser-read-issue','generation':active['generation'],'human_confirmed':True,'acknowledged':True})[1]
            self.assertEqual(late['status'],'rejected')
            self.assertEqual(self.post({'cmd':'browser-selection-confirm','id':pending['id'],'human_confirmed':True,'acknowledged':True})[1]['status'],'rejected')
            self.assertEqual(self.post({'cmd':'browser-read-status'})[1]['phase'],'revoked')
        self.assertEqual(self.server.broker.inspect_state()['sources'],[])

    def test_two_profiles_share_capacity_but_source_does_not_replace_navigation(self):
        self.grant();nav=NativeClient(self.config,NATIVE);source=NativeClient(self.config,NATIVE)
        try:
            navigation=nav.exchange({'type':'hello','version':1})
            source.exchange({'type':'selection-hello','version':1})
            self.assertEqual(nav.exchange({'type':'poll','session':navigation['session']}),{'type':'idle','session':navigation['session']})
        finally:source.close();nav.close()


class ScopedStartupFailureTests(unittest.TestCase):
    def test_default_native_startup_still_has_no_read_context(self):
        with tempfile.TemporaryDirectory() as root:
            root=Path(root).resolve()
            with mock.patch('imperium.web.LocalRuntime',return_value=helpers.Predictor()):
                app=native_web.PairedApplication(str(root/'state'),0,'a'*32,str(root/'native'))
            try:self.assertIsNone(app.server.browser_selections);self.assertIsNone(app.service._selection_receiver)
            finally:app.close()

    def test_failed_source_service_unwinds_server_scope_and_publication(self):
        with tempfile.TemporaryDirectory() as root:
            root=Path(root).resolve();servers=[];original=create_server
            def server(*args,**kwargs):
                value=original(*args,**kwargs);servers.append(value);return value
            with mock.patch('imperium.web.LocalRuntime',return_value=helpers.Predictor()),\
                 mock.patch.object(native_web,'create_server',side_effect=server),\
                 mock.patch.object(native_web,'NativeService',side_effect=RuntimeFault('synthetic-service-failure')):
                with self.assertRaises(RuntimeFault):native_web.PairedApplication(str(root/'state'),0,'a'*32,str(root/'native'),source_origin=SOURCE)
            self.assertEqual(len(servers),1);self.assertEqual(servers[0].socket.fileno(),-1)
            self.assertEqual(servers[0].browser_selections.snapshot()['phase'],'closed')
            self.assertFalse((root/'native'/'connection.json').exists())

    def test_plain_server_consent_unavailable_and_factory_configuration_is_exclusive(self):
        with tempfile.TemporaryDirectory() as root:
            with self.assertRaises(ValueError):create_server(root,browser_selection_origin=SOURCE,browser_selection_factory=lambda broker:None)
