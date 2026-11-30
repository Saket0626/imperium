"""Exact public WAV admission and local preview route fences."""
from hashlib import sha256
from http import HTTPStatus
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import wave

import run_flash_voice_trial as trial


class FlashTrialPreviewTest(unittest.TestCase):
    def test_exact_fixture_bytes_only_and_missing_fallback(self):
        with TemporaryDirectory() as tmp:
            private=Path(tmp)
            self.assertIsNone(trial.load_public_preview(private))
            root=private/'tontaube-matched-audition-20261202-a'
            root.mkdir()
            pcm=b'\x01\0'*480
            buf=BytesIO()
            with wave.open(buf,'wb') as wav:
                wav.setparams((1,2,24000,0,'NONE','not compressed'))
                wav.writeframes(pcm)
            raw=buf.getvalue()
            wav_sha=sha256(raw).hexdigest()
            pcm_sha=sha256(pcm).hexdigest()
            report=json.dumps({'complete':True,'owner_audio':False,'rows':[{'voice':'marcus-flash','file':'marcus-flash.wav','wav_sha256':wav_sha,'pcm_sha256':pcm_sha}]}).encode()
            (root/'report.json').write_bytes(report)
            file=root/'marcus-flash.wav'
            file.write_bytes(raw)
            with patch.object(trial,'PREVIEW_REPORT_SHA',sha256(report).hexdigest()),patch.object(trial,'PREVIEW_WAV_SHA',wav_sha),patch.object(trial,'PREVIEW_PCM_SHA',pcm_sha):
                self.assertEqual(trial.load_public_preview(private),raw)
                file.write_bytes(raw+b'bad')
                self.assertIsNone(trial.load_public_preview(private))

    def test_route_fixed_host_path_expiry_and_no_preview(self):
        lab=trial.TrialLab.__new__(trial.TrialLab)
        lab.preview=b'public-preview'
        lab.port=8790
        lab.clock=lambda:1
        lab.expires=10
        def respond(status,message):
            return SimpleNamespace(status_code=status,body=message.encode(),headers={'Content-Type':'text/plain','Content-Length':str(len(message))})
        conn=SimpleNamespace(respond=respond)
        def request(path,host='127.0.0.1:8790',upgrade=None):
            headers={'Host':host}
            if upgrade:
                headers['Upgrade']=upgrade
            return lab.request(conn,SimpleNamespace(path=path,headers=headers))
        response=request('/trial-native-preview.wav')
        self.assertEqual((response.status_code,response.body,response.headers['Content-Type'],response.headers['Cache-Control']),(HTTPStatus.OK,b'public-preview','audio/wav','no-store'))
        self.assertEqual(request('/trial-preview.js').body,trial.PREVIEW_JS)
        for path,host,upgrade in (('/trial-native-preview.wav?x=1','127.0.0.1:8790',None),('/trial-native-preview.wav','localhost:8790',None),('/trial-preview.js','127.0.0.1:8790','websocket')):
            self.assertEqual(request(path,host,upgrade).status_code,HTTPStatus.FORBIDDEN)
        lab.preview=None
        self.assertEqual(request('/trial-native-preview.wav').status_code,HTTPStatus.NOT_FOUND)
        lab.clock=lambda:11
        self.assertEqual(request('/trial-preview.js').status_code,HTTPStatus.FORBIDDEN)


if __name__=='__main__':
    unittest.main()
