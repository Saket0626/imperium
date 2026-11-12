"""Actual loopback WAV framing; synthetic bytes and stub decoder only."""
import hashlib
import io
import json
import socket
import threading
import unittest
import wave
from imperium.file_asr import Transcript, WEIGHT_SHA256, WAV_CAP, ASRError, transcribe
from unittest.mock import patch
from imperium.asr_session import ASRSession
from tests import test_upload_web as helpers


def wav(frames=2048, rate=22050):
    output=io.BytesIO()
    with wave.open(output,'wb') as writer:
        writer.setnchannels(1);writer.setsampwidth(2);writer.setframerate(rate)
        writer.writeframes(b'\0\0'*frames)
    return output.getvalue()


class ASRHTTPTests(unittest.TestCase):
    setUp=helpers.UploadHTTPTests.setUp
    tearDown=helpers.UploadHTTPTests.tearDown
    post=helpers.UploadHTTPTests.post
    raw=helpers.UploadHTTPTests.raw

    def prepare(self, transcriber=None):
        self.decoded=[]
        def decode(data,cancel_event=None):
            self.decoded.append(data)
            return Transcript('Synthetic editable transcript.',WEIGHT_SHA256,hashlib.sha256(data).hexdigest(),.1)
        self.server.asr.close()
        self.server.asr=ASRSession(transcriber=transcriber or decode)
        return self.post({'cmd':'asr-prepare'})[1]

    def audio(self,data,prepared,headers=None,path='/api/asr-file'):
        values={'Content-Type':'audio/wav','X-Imperium-ASR-Id':prepared['id'],
                'X-Imperium-ASR-Epoch':str(prepared['epoch']),
                'X-Imperium-ASR-Acknowledged':'local-only'}
        values.update(headers or {})
        return self.raw(data,path,values)

    def test_binary_route_exceeds_json_cap_and_never_starts_model_or_stores(self):
        p=self.prepare();data=wav(5000)
        self.assertGreater(len(data),8192)
        status,result=self.audio(data,p)
        self.assertEqual(status,200);self.assertEqual(result['status'],'asr-transcript')
        self.assertEqual(result['id'],p['id']);self.assertEqual(result['epoch'],p['epoch'])
        self.assertEqual(self.decoded,[data]);self.assertEqual(self.predictor.starts,0)
        self.assertEqual(self.server.broker.effects(),[])
        self.assertEqual(self.server.uploads.inspect()['items'],[])
        self.assertEqual(self.audio(data,p)[1]['status'],'rejected')
        self.assertEqual(len(self.decoded),1)
        self.assertEqual(self.raw(b' '*8193,path='/api')[0],400)
        self.assertEqual(self.audio(data,p,path='/api/asr-file?x')[0],404)

    def test_auth_ack_id_epoch_and_size_before_decoder(self):
        p=self.prepare()
        for headers in ({'X-Imperium-Session':'wrong'},{'Content-Type':'application/json'},
                        {'X-Imperium-ASR-Acknowledged':'false'}, {'X-Imperium-ASR-Id':'../path'},
                        {'X-Imperium-ASR-Epoch':'01'}, {'X-Imperium-ASR-Epoch':'true'}):
            self.assertIn(self.audio(wav(),p,headers)[0],(400,403))
        self.assertEqual(self.audio(b'',p,{'Content-Length':str(WAV_CAP+1)})[0],400)
        self.assertEqual(self.decoded,[])
        port=self.server.bound_port
        request=(f'POST /api/asr-file HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n'
                 f'Origin: http://127.0.0.1:{port}\r\nSec-Fetch-Site: same-origin\r\n'
                 f'X-Imperium-Session: {self.server.token}\r\nContent-Type: audio/wav\r\n'
                 f'X-Imperium-ASR-Id: {p["id"]}\r\nX-Imperium-ASR-Id: {p["id"]}\r\n'
                 f'X-Imperium-ASR-Epoch: {p["epoch"]}\r\nX-Imperium-ASR-Acknowledged: local-only\r\n'
                 'Content-Length: 44\r\n\r\n')
        with socket.create_connection(('127.0.0.1',port),timeout=3) as sock:
            sock.sendall(request.encode());self.assertIn(b' 400 ',sock.recv(4096))
        self.assertEqual(self.decoded,[])

    def test_clear_invalidates_prepared_upload_and_closed_commands_have_no_audio_fields(self):
        p=self.prepare();self.post({'cmd':'chat-clear'})
        self.assertEqual(self.audio(wav(),p)[1]['status'],'rejected')
        self.assertEqual(self.decoded,[])
        self.assertEqual(self.post({'cmd':'asr-prepare','path':'not-opened'})[0],400)
        p=self.post({'cmd':'asr-prepare'})[1];self.post({'cmd':'model-stop'})
        self.assertEqual(self.audio(wav(),p)[1]['status'],'rejected')
        self.assertEqual(self.decoded,[])

    def test_actual_audio_validator_refuses_bad_wav_before_runtime_launch(self):
        self.prepare(transcribe)
        with patch('imperium.file_asr.subprocess.Popen',side_effect=AssertionError('spawned')) as spawn:
            for data in (b'not WAV',wav(rate=16000),wav()[:-8]):
                p=self.post({'cmd':'asr-prepare'})[1]
                result=self.audio(data,p)[1]
                self.assertEqual(result['status'],'rejected')
                self.assertEqual(result['reason'],'asr-audio')
            spawn.assert_not_called()
        p=self.post({'cmd':'asr-prepare'})[1]
        self.assertEqual(self.audio(b'',p)[1]['reason'],'body-size')
        self.assertEqual(self.predictor.starts,0)

    def test_cancel_during_decoder_never_returns_transcript(self):
        entered=threading.Event();release=threading.Event();results=[]
        def decode(data,cancel_event=None):
            entered.set();release.wait(2)
            return Transcript('LATE_SENTINEL',WEIGHT_SHA256,hashlib.sha256(data).hexdigest(),.1)
        p=self.prepare(decode)
        worker=threading.Thread(target=lambda:results.append(self.audio(wav(),p)))
        worker.start()
        try:
            self.assertTrue(entered.wait(2));self.post({'cmd':'asr-cancel'})
        finally:
            release.set();worker.join(3)
        self.assertFalse(worker.is_alive());self.assertEqual(results[0][1]['status'],'rejected')
        self.assertNotIn('LATE_SENTINEL',json.dumps(results))
