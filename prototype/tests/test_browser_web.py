"""Closed same-origin HTTP preparation/launch, injected process only."""
import unittest
from unittest import mock
from tests import test_web_chat as helpers
from tests.test_browser_navigation import Child


class BrowserHTTPTests(unittest.TestCase):
    setUp=helpers.ChatHTTPTests.setUp
    tearDown=helpers.ChatHTTPTests.tearDown
    post=helpers.ChatHTTPTests.post

    def test_explicit_route_and_replay_do_not_start_model_or_read_accounts(self):
        spawn=mock.Mock(return_value=Child())
        self.server.navigation._spawn=spawn
        self.assertEqual(self.post({'cmd':'browser-prepare','text':'Open DoorDash','url':'https://evil.invalid'})[0],400)
        self.assertEqual(self.post({'cmd':'browser-prepare','text':'Open DoorDash'},token='wrong')[0],403)
        self.assertEqual(self.post({'cmd':'browser-prepare','text':'Do not open DoorDash'})[1]['reason'],'browser-explicit-request')
        p=self.post({'cmd':'browser-prepare','text':'Open DoorDash in Chrome'})[1]
        spawn.assert_not_called()
        r=self.post({'cmd':'browser-launch','id':p['id']})[1]
        self.assertEqual(r['status'],'launch-requested')
        self.assertEqual(self.post({'cmd':'browser-launch','id':p['id']})[1],r)
        self.assertEqual(spawn.call_count,1);self.assertEqual(self.predictor.starts,0)
        self.assertEqual(self.server.broker.inspect_state()['grants'],[])
        self.assertEqual(self.server.broker.effects(),[])

    def test_clear_stop_close_block_prepared_and_delayed_launches(self):
        spawn=mock.Mock(return_value=Child());self.server.navigation._spawn=spawn
        for command in ['chat-clear','model-stop']:
            p=self.post({'cmd':'browser-prepare','text':'Open DoorDash'})[1]
            self.post({'cmd':command})
            self.assertEqual(self.post({'cmd':'browser-launch','id':p['id']})[1]['status'],'not-sent')
        p=self.post({'cmd':'browser-prepare','text':'Open DoorDash'})[1]
        self.server.navigation.close()
        self.assertEqual(self.post({'cmd':'browser-launch','id':p['id']})[1]['status'],'not-sent')
        self.assertEqual(self.post({'cmd':'browser-prepare','text':'Open DoorDash'})[1]['reason'],'browser-closed')
        spawn.assert_not_called()
