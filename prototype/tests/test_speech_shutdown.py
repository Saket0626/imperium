"""A fully read, accepted request must not begin speech after server closure."""
import threading
import unittest
from unittest import mock

from imperium.speech_output import SpeechClip
from imperium.speech_session import SpeechSession, SpeechSessionFault
from imperium.web import ImperiumHandler
from tests import test_web_chat as helpers


class SpeechShutdownTests(unittest.TestCase):
    setUp = helpers.ChatHTTPTests.setUp
    tearDown = helpers.ChatHTTPTests.tearDown
    post = helpers.ChatHTTPTests.post

    def test_accepted_request_cannot_start_a_renderer_after_close(self):
        entered, release = threading.Event(), threading.Event()
        renders = []
        self.server.speech = SpeechSession(lambda text,cancel_event: (renders.append(text) or SpeechClip(b'synthetic','audio/wav','Samantha')))
        original = ImperiumHandler._body
        def body(handler):
            result = original(handler)
            entered.set()
            if not release.wait(3): raise RuntimeError('test-release-timeout')
            return result
        box = {}
        with mock.patch.object(ImperiumHandler, '_body', body):
            worker = threading.Thread(target=lambda: box.update(result=self.post({'cmd':'speech-generate','text':'Synthetic'})))
            worker.start()
            self.addCleanup(worker.join, 3)
            self.addCleanup(release.set)
            self.assertTrue(entered.wait(2))
            self.server.shutdown()
            self.thread.join(3)
            self.server.server_close()
            release.set()
            worker.join(3)
        self.assertFalse(worker.is_alive())
        self.assertEqual(renders, [])
        self.assertEqual(box['result'][1]['status'], 'rejected')

    def test_close_cancels_active_render_and_permanently_refuses_successor(self):
        started, release = threading.Event(), threading.Event()
        calls = []
        def renderer(text, cancel_event):
            calls.append(text)
            started.set()
            release.wait(3)
            return SpeechClip(b'synthetic','audio/wav','Samantha')
        session = SpeechSession(renderer)
        box = {}
        def run():
            try: box['clip'] = session.generate('Synthetic')
            except SpeechSessionFault as error: box['reason'] = error.reason
        worker = threading.Thread(target=run)
        worker.start()
        self.addCleanup(worker.join, 3)
        self.addCleanup(release.set)
        self.assertTrue(started.wait(2))
        session.close()
        self.assertEqual(session.status(), {'state':'cancelling'})
        release.set(); worker.join(3)
        self.assertFalse(worker.is_alive())
        self.assertEqual(box, {'reason':'cancelled'})
        session.close(); session.cancel()
        with self.assertRaises(SpeechSessionFault) as refused:
            session.generate('successor')
        self.assertEqual(refused.exception.reason, 'unavailable')
        self.assertEqual(calls, ['Synthetic'])
