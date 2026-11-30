"""Independent ASR check on exact already-generated audio-native synthetic WAVs."""
from argparse import ArgumentParser
import audioop
from hashlib import sha256
import json
from pathlib import Path
import wave

from imperium.pilot.asr_final_review import PinnedWhisperFinal
from probe_audio_native_matched_correction import grade
import run_shared_voice_studio as studio

SOURCE_SHA='c865d31eb92f1c69c547246860b78d61bd5814c41f9cd26ce312f277be251ed8'


def run(output):
    from vosk import KaldiRecognizer, Model, SetLogLevel
    output.mkdir(parents=True,exist_ok=False)
    report={'complete':False,'spend':0,'physical_hearing':False,'provider_calls':0,'source_report_sha256':SOURCE_SHA,'rows':[]}
    try:
        source=studio.PRIVATE/'audio-native-matched-correction-20261202-a'
        raw=(source/'report.json').read_bytes()
        if sha256(raw).hexdigest()!=SOURCE_SHA:
            raise ValueError('audio-native-source-drift')
        proof=json.loads(raw)
        if proof.get('complete') is not True or proof.get('owner_audio') is not False:
            raise ValueError('source-not-synthetic')
        SetLogLevel(-1)
        vosk=Model(str(studio.VOSK))
        whisper=PinnedWhisperFinal(studio.WHISPER_FINAL)
        for row in proof['rows']:
            path=source/row['file']
            if not path.resolve().is_relative_to(source.resolve()):
                raise ValueError('source-path')
            with wave.open(str(path),'rb') as clip:
                if (clip.getnchannels(),clip.getsampwidth(),clip.getframerate())!=(1,2,row['output_rate']):
                    raise ValueError('audio-format')
                pcm=clip.readframes(clip.getnframes())
            if sha256(pcm).hexdigest()!=row['reply_pcm_sha256']:
                raise ValueError('pcm-drift')
            if row['status']=='cancelled':
                report['rows'].append({'mode':row['mode'],'turn':row['turn'],'status':'cancelled','graded':False,'audio_seconds':row['output_seconds']})
                continue
            data=audioop.ratecv(pcm,2,1,row['output_rate'],16000,None)[0]
            rec=KaldiRecognizer(vosk,16000)
            parts=[]
            for offset in range(0,len(data),3200):
                if rec.AcceptWaveform(data[offset:offset+3200]):
                    parts.append(json.loads(rec.Result())['text'])
            parts.append(json.loads(rec.FinalResult())['text'])
            v=' '.join(x for x in parts if x)
            w=whisper.transcribe(data)
            city='Madrid' if row['turn']==1 else 'Berlin'
            forbid=('Rome','Italy') if row['turn']==1 else ('Madrid','Rome')
            report['rows'].append({'mode':row['mode'],'turn':row['turn'],'status':row['status'],'graded':True,'generated_text':row['text'],'vosk':v,'whisper':w,'vosk_fact_grade':grade(v,city,forbid),'whisper_fact_grade':grade(w,city,forbid),'pcm_sha256':row['reply_pcm_sha256']})
        report['complete']=len(report['rows'])==4
    finally:
        (output/'report.json').write_text(json.dumps(report,indent=2),encoding='utf8')
    assert report['complete']
    print(json.dumps(report['rows'],indent=2,ensure_ascii=False))

if __name__=='__main__':
    p=ArgumentParser(description=__doc__)
    p.add_argument('--output',type=Path,required=True)
    run(studio.private_file(p.parse_args().output))
