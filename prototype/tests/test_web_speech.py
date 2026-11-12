"""Real HTTP transport and cancellation with bounded renderer doubles."""
import base64
import io
import threading
import unittest
import wave

from imperium.speech_output import SpeechClip, SpeechError, OUTPUT_CAP
from imperium.speech_session import SpeechSession
from tests import test_web_chat as helpers


def clip():
    buffer = io.BytesIO()
    with wave.open(buffer, 'wb') as audio:
        audio.setnchannels(1); audio.setsampwidth(2); audio.setframerate(22050)
        audio.writeframes(b'\x00\x00' * 20)
    return SpeechClip(buffer.getvalue(), 'audio/wav', 'Samantha')


class SpeechHTTPTests(unittest.TestCase):
    setUp = helpers.ChatHTTPTests.setUp
    tearDown = helpers.ChatHTTPTests.tearDown
    post = helpers.ChatHTTPTests.post

    def test_explicit_clip_has_no_model_history_or_actions(self):
        seen = []
        def renderer(text, cancel_event):
            seen.append(text)
            return clip()
        self.server.speech = SpeechSession(renderer)
        result = self.post({'cmd':'speech-generate','text':'Synthetic speech.'})[1]
        self.assertEqual(result['status'], 'speech-clip')
        self.assertEqual(base64.b64decode(result['audio_base64'], validate=True), clip().data)
        self.assertEqual(result['bytes'], len(clip().data))
        self.assertEqual(seen, ['Synthetic speech.'])
        self.assertEqual(self.post({'cmd':'speech-status'})[1], {'state':'idle'})
        self.assertEqual(self.predictor.starts, 0)
        self.assertEqual(self.server.companion._history, [])
        self.assertEqual(self.server.broker.effects(), [])
        self.assertEqual(self.post({'cmd':'speech-generate','text':'x'}, token='wrong')[0], 403)
        self.assertEqual(self.post({'cmd':'speech-generate','text':'x','voice':'other'})[0], 400)
        self.assertEqual(self.post({'cmd':'speech-cancel','path':'private'})[0], 400)
        self.assertEqual(seen, ['Synthetic speech.'])

    def test_cancel_discards_blocked_clip_and_refuses_overlap(self):
        started, release = threading.Event(), threading.Event()
        def renderer(text, cancel_event):
            started.set()
            if not release.wait(2): raise RuntimeError('test-release-timeout')
            return clip()
        self.server.speech = SpeechSession(renderer)
        box = {}
        worker = threading.Thread(target=lambda: box.update(result=self.post({'cmd':'speech-generate','text':'Synthetic'})))
        worker.start()
        self.addCleanup(worker.join, 3)
        self.addCleanup(release.set)
        self.assertTrue(started.wait(2))
        self.assertEqual(self.post({'cmd':'speech-generate','text':'second'})[1]['reason'], 'busy')
        self.assertEqual(self.post({'cmd':'speech-cancel'})[1], {'cancel':'requested','state':'cancelling'})
        self.assertEqual(self.post({'cmd':'speech-status'})[1]['state'], 'cancelling')
        release.set(); worker.join(3)
        self.assertFalse(worker.is_alive())
        self.assertEqual(box['result'][1], {'status':'rejected','reason':'cancelled','authority':'audio-only'})

    def test_bounded_errors_and_output_cap(self):
        for error in (SpeechError('text'), RuntimeError('synthetic-private-detail')):
            def renderer(text, cancel_event, error=error): raise error
            self.server.speech = SpeechSession(renderer)
            result = self.post({'cmd':'speech-generate','text':'Synthetic'})[1]
            self.assertEqual(result['status'], 'rejected')
            self.assertEqual(result['reason'], 'text' if isinstance(error, SpeechError) else 'unavailable')
            self.assertNotIn('synthetic-private-detail', str(result))
        self.server.speech = SpeechSession(lambda text,cancel_event: SpeechClip(b'x'*(OUTPUT_CAP+1),'audio/wav','Samantha'))
        self.assertEqual(self.post({'cmd':'speech-generate','text':'Synthetic'})[1]['reason'], 'unavailable')
