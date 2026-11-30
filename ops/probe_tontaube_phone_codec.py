"""Re-read pinned synthetic native/Pocket WAV through phone 8kHz G.711 μ-law.

One deterministic codec round-trip at the existing phone boundary, no call,
packet-loss concealment, microphone, personal audio, or physical listener.
"""
from argparse import ArgumentParser
import audioop
from hashlib import sha256
import json
from pathlib import Path
import wave

from imperium.pilot.asr_final_review import PinnedWhisperFinal
from imperium.pilot.audio import Mulaw16k
from probe_spoken_clock_readback import grade
from probe_tontaube_holdout import CASES
from regrade_tontaube_readback import clock_typography
import run_shared_voice_studio as studio

SOURCE_HASH = 'fbc22bf72f919231c0aefa9bd18cefe987a6c64e3b0b784f918840a86f0b61a0'


def codec(pcm):
    """Match existing phone PCM→μ-law encoding and 20ms decoder packets."""
    if type(pcm) is not bytes or not 2 <= len(pcm) <= 24_000 * 2 * 20 or len(pcm) % 2:
        raise ValueError('phone-source-format')
    raw, _ = audioop.ratecv(pcm, 2, 1, 24000, 8000, None)
    encoded = audioop.lin2ulaw(raw, 2)
    decoder = Mulaw16k()
    out = b''.join(decoder.feed(encoded[i:i+160],source_start=i) for i in range(0,len(encoded),160))
    out += decoder.flush()
    if len(out) != len(encoded) * 4:
        raise ValueError('phone-alignment')
    return encoded, out


def run(source, output):
    from vosk import Model, KaldiRecognizer, SetLogLevel

    output.mkdir(parents=True, exist_ok=False)
    report = {'complete':False,'spend':0,'provider_calls':0,'physical_hearing':False,'carrier':False,'source_report_sha256':SOURCE_HASH,'rows':[]}
    try:
        raw = (source/'report.json').read_bytes()
        if sha256(raw).hexdigest()!=SOURCE_HASH:
            raise ValueError('source-report-drift')
        proof=json.loads(raw)
        if not proof['complete'] or len(proof['rows'])!=18:
            raise ValueError('incomplete-synthetic-source')
        SetLogLevel(-1)
        model=Model(str(studio.VOSK))
        whisper=PinnedWhisperFinal(studio.WHISPER_FINAL)
        expected={case:(times,anchors) for case,_,times,anchors in CASES}
        for row in proof['rows']:
            path=source/row['file']
            if not path.resolve().is_relative_to(source.resolve()):
                raise ValueError('source-path-drift')
            with wave.open(str(path),'rb') as clip:
                if (clip.getnchannels(),clip.getsampwidth(),clip.getframerate())!=(1,2,24000):
                    raise ValueError('source-audio-format')
                pcm=clip.readframes(clip.getnframes())
            if sha256(pcm).hexdigest()!=row['pcm_sha256']:
                raise ValueError('source-pcm-drift')
            encoded,data=codec(pcm)
            rec=KaldiRecognizer(model,16000)
            parts=[]
            for off in range(0,len(data),3200):
                if rec.AcceptWaveform(data[off:off+3200]):
                    parts.append(json.loads(rec.Result())['text'])
            parts.append(json.loads(rec.FinalResult())['text'])
            v=' '.join(x for x in parts if x)
            w=whisper.transcribe(data)
            results={'vosk':{'transcript':v,**grade(v,*expected[row['case']])},'whisper':{'transcript':w,'normalized':clock_typography(w),**grade(clock_typography(w),*expected[row['case']])}}
            report['rows'].append({'voice':row['voice'],'case':row['case'],'source_pcm_sha256':row['pcm_sha256'],'codec_sha256':sha256(encoded).hexdigest(),'phone_samples':len(encoded),'decoded_samples':len(data)//2, 'clean':{k:row[k] for k in ('vosk','whisper')},'phone':results})
        report['counts']={}
        for voice in ('marcus','pocket-george','pocket-alba'):
            rows=[r for r in report['rows'] if r['voice']==voice]
            report['counts'][voice]={mode:{kind:{'times':sum(r[mode][kind]['times_exact'] for r in rows),'joint':sum(r[mode][kind]['times_exact'] and r[mode][kind]['anchors_exact'] for r in rows)} for kind in ('vosk','whisper')} for mode in ('clean','phone')}
        report['complete']=len(report['rows'])==18
    finally:
        (output/'report.json').write_text(json.dumps(report,indent=2),encoding='utf8')
    print(json.dumps(report['counts'],indent=2))
    assert report['complete']


if __name__=='__main__':
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('--source',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    source = args.source.resolve()
    if not source.is_dir() or not source.is_relative_to(studio.PRIVATE.resolve()):
        raise ValueError('private-existing-source-required')
    run(source,studio.private_file(args.output))
