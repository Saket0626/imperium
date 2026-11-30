"""Actual LFM3 audio-native comparator using the exact Flash correction fixtures.

Direct speech-to-speech, no owner audio, tools, external provider or listening
claim. Explicit cancel-after-first-frame is not acoustic spoken barge-in.
"""
from argparse import ArgumentParser
from contextlib import ExitStack
from hashlib import sha256
import http.client
import json
from pathlib import Path
import re
import secrets
import subprocess
import time
import wave

from websockets.sync.client import connect
from imperium.pilot.lifecycle import stop_event
from imperium.pilot.model_runtime import WindowsLifetime
from imperium.pilot.studio_warm_model import warm_host_active
from imperium.pilot.supervision import RuntimeLock
from probe_native_voice import open_session, load_wav, voice_turn
import run_shared_voice_studio as studio

FLASH_REPORT_SHA='79f753046db30c764d330f49c5924e68e98eaef3711948e13d1d4ae605daec85'
SERVER_SHA='740af7a7897cc7848cc9d8ee58e91889c10341f364c437f9b62bf4e254b4e7ac'
MODEL_SHA='9a773289bd321ed879cd3a76545f6aca506e403851a45fb315420aee45625be2'
PROJECTOR_SHA='1a3a895160aad17c1f52117a6ee4cea8e68988651ea5a33c5b990539e8eae81d'


def digest(path):
    h=sha256()
    with path.open('rb') as f:
        for block in iter(lambda:f.read(1024*1024),b''):
            h.update(block)
    return h.hexdigest()


def grade(text,city,forbidden):
    return bool(re.search(r'\b'+city+r'\b',text,re.I)) and not any(re.search(r'\b'+name+r'\b',text,re.I) for name in forbidden)


def run(output,stop):
    output.mkdir(parents=True,exist_ok=False)
    report={'complete':False,'spend':0,'physical_hearing':False,'owner_audio':False,'provider_calls':0,'rows':[],'source_flash_report_sha256':FLASH_REPORT_SHA,'mode':'two direct audio-native sessions, one full and one explicit cancel-after-first-frame'}
    model=None
    port=None
    try:
        source=studio.PRIVATE/'flash-spoken-correction-20261202-a'
        before=(source/'report.json').read_bytes()
        if sha256(before).hexdigest()!=FLASH_REPORT_SHA:
            raise ValueError('matched-flash-report-drift')
        prior=json.loads(before)
        if prior.get('completed') is not True or prior.get('physical_mic') is not False:
            raise ValueError('matched-source-not-synthetic')
        paths=(source/'initial-combined.wav',source/'followup-combined.wav')
        for path,expected in zip(paths,('initial_sha256','followup_sha256'),strict=True):
            if sha256(load_wav(path,16000)).hexdigest()!=prior['fixture'][expected]:
                raise ValueError('matched-synthetic-pcm-drift')
        exe=studio.PRIVATE/'assets/ollama-v0.40.16-cpu/lib/ollama/llama-server.exe'
        asset=studio.PRIVATE/'lfm3-audio-gguf'
        weights=asset/'LFM3-Audio-2B-Q4_K_M.gguf'
        projector=asset/'mmproj-LFM3-Audio-2B-Q4_K_M.gguf'
        for path,want in ((exe,SERVER_SHA),(weights,MODEL_SHA),(projector,PROJECTOR_SHA)):
            if digest(path)!=want:
                raise ValueError('pinned-audio-native-artifact-drift')
        report['asset_sha256']={'server':SERVER_SHA,'model':MODEL_SHA,'projector':PROJECTOR_SHA}
        port=studio.ports(1)[0]
        key=secrets.token_urlsafe(32)
        env=studio.isolated_environment()
        env['LLAMA_API_KEY']=key
        command=[str(exe),'--model',str(weights),'--mmproj',str(projector),'--host','127.0.0.1','--port',str(port),'--ctx-size','4096','--parallel','1','--threads','6','--n-gpu-layers','0','--no-mmproj-offload','--no-webui']
        with (output/'server.log').open('xb') as log:
            started=time.monotonic()
            model=subprocess.Popen(command,env=env,cwd=exe.parent,stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,close_fds=True,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            deadline=time.monotonic()+90
            while time.monotonic()<deadline and model.poll() is None and not stop.is_set():
                client=http.client.HTTPConnection('127.0.0.1',port,timeout=1)
                try:
                    client.request('GET','/health',headers={'Authorization':f'Bearer {key}'})
                    with client.getresponse() as response:
                        if response.status==200:
                            break
                except OSError:
                    pass
                finally:
                    client.close()
                time.sleep(.15)
            else:
                raise RuntimeError('audio-native-model-not-ready')
            report['health_ready_ms']=(time.monotonic()-started)*1000
            for mode in ('full','cancel-first'):
                with connect(f'ws://127.0.0.1:{port}/v1/realtime',additional_headers={'Authorization':f'Bearer {key}'},open_timeout=10,close_timeout=1,max_size=262144,proxy=None) as ws:
                    input_rate,output_rate=open_session(ws)
                    for i,path in enumerate(paths):
                        if stop.is_set():
                            raise RuntimeError('stopped')
                        pcm=load_wav(path,input_rate)
                        cancel=mode=='cancel-first' and i==0
                        out,metrics=voice_turn(ws,input_rate,output_rate,pcm,interrupt=cancel)
                        file=f'{mode}-turn-{i+1}.wav'
                        with wave.open(str(output/file),'wb') as wav:
                            wav.setparams((1,2,output_rate,0,'NONE','not compressed'))
                            wav.writeframes(out)
                        correct=None if cancel else grade(metrics['text'],'Madrid' if i==0 else 'Berlin',('Rome', 'Italy') if i==0 else ('Madrid','Rome'))
                        report['rows'].append({'mode':mode,'turn':i+1,'source_pcm_sha256':sha256(pcm).hexdigest(),'reply_pcm_sha256':sha256(out).hexdigest(),'file':file,'fact_grade':correct,**metrics})
                        print(json.dumps({k:report['rows'][-1][k] for k in ('mode','turn','status','text','first_audio_ms','fact_grade')},ensure_ascii=False),flush=True)
    except Exception as error:
        report['error_type']=type(error).__name__
        raise
    finally:
        studio.stop_process(model,cooperative=False,timeout=10)
        report['model_reaped']=model is not None and model.poll() is not None
        report['port_closed']=port is not None and studio.socket_closed(port)
        report['complete']=len(report['rows'])==4 and report['model_reaped'] and report['port_closed']
        report['quality_accepted']=report['complete'] and all(r['fact_grade'] is True for r in report['rows'] if r['fact_grade'] is not None)
        (output/'report.json').write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding='utf8')
    assert report['complete']

if __name__=='__main__':
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    output=studio.private_file(args.output)
    with ExitStack() as guards:
        lock=RuntimeLock(studio.STUDIO/'studio.lock')
        if not lock.claim():
            raise studio.StudioError('another-owned-studio-is-running')
        guards.callback(lock.close)
        if warm_host_active(studio.STUDIO/'warm-model'):
            raise studio.StudioError('warm-model-running')
        lifetime=WindowsLifetime()
        guards.callback(lifetime.close)
        with stop_event() as stop:
            run(output,stop)
