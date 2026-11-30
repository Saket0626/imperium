"""Real synthetic microphone to Vosk to Qwen to experimental Flash to spoken correction.

Reuses the existing source-pinned real browser capture/barge-in grader exactly.
No physical mic, owner audio, human listener, installed voice change or provider.
"""
from argparse import ArgumentParser
from contextlib import ExitStack
from hashlib import sha256
import json
from pathlib import Path
import secrets
import sys
from tempfile import TemporaryDirectory
import threading
import time
from unittest.mock import patch

from websockets.sync.server import serve
from imperium.pilot import reasoning
from imperium.pilot.lifecycle import stop_event
from imperium.pilot.local_voice import BrowserVoiceLab, _studio_reasoner
from imperium.pilot.model_readiness import synthetic_probe
from imperium.pilot.model_runtime import WindowsLifetime, model_health
from imperium.pilot.reasoning import Cancellation
from imperium.pilot.store import Store
from imperium.pilot.studio_owner import build_owner_pilot
from imperium.pilot.studio_warm_model import warm_host_active
from imperium.pilot.supervision import RuntimeLock
from probe_tontaube_flash_native import verify_assets
from probe_tontaube_native_admission import check, NAME
from test_flash_studio_native import MeasuredFlash
import probe_shared_spoken_correction as speech
import run_shared_voice_studio as studio

ROOT=Path(__file__).resolve().parents[1]


def hashes():
    return speech.source_hashes() | {name:sha256((ROOT/name).read_bytes()).hexdigest() for name in ('ops/probe_flash_spoken_correction.py','ops/flash_lab_speech.py','ops/test_flash_studio_native.py','ops/probe_tontaube_flash_native.py')}


def run(output,chrome,stop):
    from vosk import Model, SetLogLevel

    source=hashes()
    report={'completed':False,'spend':0,'physical_mic':False,'physical_listener':False,'provider_calls':0,'repair_rewrite':True,'owner_recipe':False,'native_recipe':{'device':'vulkan','threads':6,'context_size':4096},'source_sha256':source,'actual_model_owner_messages':[],'model_sha256':studio.QWEN_HASH,'runtime_sha256':studio.LLAMA_HASH}
    initial,followup,report['fixture']=speech.fixtures(output)
    SetLogLevel(-1)
    vosk_model=Model(str(studio.VOSK))
    report['direct_synthetic_asr']=[speech.grade_transcript(speech.direct_asr(vosk_model,pcm),expected) for pcm,expected in ((initial,speech.EXPECTED_INITIAL),(followup,speech.EXPECTED_FOLLOWUP))]
    model=engine=reasoner=None
    relay_port=None
    port=studio.ports(1)[0]
    try:
        key=secrets.token_urlsafe(36)
        env=studio.isolated_environment(key)
        python,child_env=studio.python_executable(env)
        config=studio.model_configuration(output/'model-state',port,6,4096,'vulkan')
        cfg=output/'model.json'
        cfg.write_text(json.dumps(config),encoding='utf8')
        began=time.monotonic()
        model=studio.start_process([python,'-m','imperium.pilot.cli','--config',str(cfg),'model-run','--supervised'],child_env,input_pipe=True)
        studio.wait_until(lambda:model_health(config,environment=env)['ready'],[model],stop,180,'flash-spoken-model-not-ready')
        report['model_health_ms']=(time.monotonic()-began)*1000
        report['model_readiness']=studio.probe_with_stop(synthetic_probe,config,key,stop,model,Cancellation())
        report['model_total_readiness_ms']=(time.monotonic()-began)*1000
        sources,weights=verify_assets(studio.PRIVATE/'tontaube-flash-pinned-20261202')
        dll=check(studio.PRIVATE/'tontaube-public-assets-20261202')
        sys.path.insert(0,str(sources))
        from flash.cpu import engine as native
        from flash.common import build
        assert build.library_name(*build.engine_units())==NAME
        native.engine_library=lambda:dll
        engine=native.Engine(threads=4,cpus='none',weights=str(weights),sample_rate=24000,verbose=False)
        renderer=MeasuredFlash(engine)
        renderer.records=renderer.rows
        reasoner=_studio_reasoner(config['reasoning'],key,None,owner_local_review=True,owner_offline=False,crew_timezone=None)
        original=reasoning._stream_local
        def observe(endpoint,request,*args,**kwargs):
            report['actual_model_owner_messages'].append([row['content'] for row in request['messages'] if row['role']=='user'])
            return original(endpoint,request,*args,**kwargs)
        with TemporaryDirectory(prefix='vance-flash-spoken-') as folder:
            store=Store(Path(folder)/'pilot.sqlite3')
            store.register('owner','+13125550101','+13125550102','AC'+'1'*32,'America/Chicago')
            store.set_provisioned('owner',verified=True)
            with store.db() as db:
                db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
            pilot=build_owner_pilot({'state_directory':folder},store,reasoner,'owner',daily_model_calls=20,allow_local_only=True)
            assert pilot.sms_adapter is None and pilot.connector is None
            lab=BrowserVoiceLab(pilot,'owner',port=0,lifetime=360,model=vosk_model,speech_renderer=renderer)
            try:
                with patch.object(reasoning,'_stream_local',side_effect=observe),patch('requests.Session.send',side_effect=AssertionError('unexpected external provider')) as outbound,serve(lab.handle,'127.0.0.1',0,process_request=lab.request,close_timeout=0.2) as server:
                    relay_port=lab.port=server.socket.getsockname()[1]
                    lab.origin=f'http://127.0.0.1:{lab.port}'
                    thread=threading.Thread(target=server.serve_forever,daemon=True)
                    thread.start()
                    try:
                        speech.browser_turns(lab,store,renderer,initial,followup,chrome,output,report)
                        assert lab.idle.wait(8)
                    finally:
                        if lab.connection is not None:
                            lab.connection.close()
                        server.shutdown()
                        thread.join(5)
                        report['relay_thread_closed']=not thread.is_alive()
                    assert not outbound.called
                report['recognition_worker_closed']=lab.recognition is not None and not lab.recognition.thread.is_alive()
            finally:
                pilot.close()
    except Exception as error:
        report['error_type']=type(error).__name__
        raise
    finally:
        if reasoner is not None:
            reasoner.close()
        if engine is not None:
            engine.close()
            report['native_closed']=True
        studio.stop_process(model,cooperative=True,timeout=12)
        report['model_reaped']=model is None or model.poll() is not None
        report['model_port_closed']=studio.socket_closed(port)
        report['relay_closed']=relay_port is not None and studio.socket_closed(relay_port)
        markers=[json.loads(p.read_text(encoding='utf8')) for p in output.glob('browser-ownership-*.json')]
        report['chrome_closed']=len(markers)==1 and markers[0]['verified_closed'] and markers[0]['after']['active']==0 and markers[0]['root_wait']==0
        report['source_unchanged']=source==hashes()
        report['completed']=report['completed'] and all(report.get(k) for k in ('native_closed','model_reaped','model_port_closed','relay_closed','chrome_closed','recognition_worker_closed','relay_thread_closed','source_unchanged'))
        (output/'report.json').write_text(json.dumps(report,indent=2),encoding='utf8')
    print(json.dumps({k:report.get(k) for k in ('completed','failure','initial_asr','followup_asr','first_reply','second_reply','interruption','gates','source_unchanged','chrome_closed','model_reaped','native_closed')},ensure_ascii=False))
    assert report['completed']


def main():
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--chrome',type=Path,default=Path(r'C:\Program Files\Google\Chrome\Application\chrome.exe'))
    args=parser.parse_args()
    output=studio.private_file(args.output)
    output.mkdir()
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
            run(output,args.chrome,stop)

if __name__=='__main__':
    main()
