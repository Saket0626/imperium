"""Actual local Qwen + experimental native Flash in one authenticated Studio thread.

Synthetic typed questions, ordinary generated replies, real muted browser PCM.
No owner data, microphone, provider/action, installed default or hearing claim.
"""
from argparse import ArgumentParser
from contextlib import ExitStack
from hashlib import sha256
import json
from pathlib import Path
import re
import secrets
import sys
from tempfile import TemporaryDirectory
import time
from unittest.mock import patch

from imperium.pilot.lifecycle import stop_event
from imperium.pilot.local_voice import _studio_reasoner
from imperium.pilot.model_readiness import synthetic_probe
from imperium.pilot.model_runtime import WindowsLifetime, model_health
from imperium.pilot.reasoning import Cancellation
from imperium.pilot.store import Store
from imperium.pilot.studio_owner import build_owner_pilot
from imperium.pilot.studio_warm_model import warm_host_active
from imperium.pilot.supervision import RuntimeLock
from probe_tontaube_flash_native import verify_assets
from probe_tontaube_native_admission import check, NAME
import run_shared_voice_studio as studio
from test_flash_studio_native import MeasuredFlash
from test_voice_studio_clock_native import INSTRUMENT_ATTRIBUTION, SOURCES
from test_voice_studio_presentation import room, journal
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser

ROOT = Path(__file__).resolve().parents[1]
CASES = (
    ('Why does bread rise?', (r'\b(?:yeast|ferment|carbon dioxide)\b',r'\b(?:gas|carbon dioxide|bubble[s]?)\b'), (), False),
    ("For practice, let's call our notebook project Copperfin.", (r'\bCopperfin\b',), (), False),
    ('Actually, I meant Juniper instead. What name did we choose?', (r'\bJuniper\b',), (r'\bCopperfin\b',), True),
    ('What was the corrected project name again?', (r'\bJuniper\b',), (r'\bCopperfin\b',), False),
)


def hashes():
    paths = {*SOURCES, 'ops/flash_lab_speech.py', 'ops/probe_flash_model_thread.py', 'ops/test_flash_studio_native.py', 'prototype/imperium/pilot/reasoning.py', 'prototype/imperium/pilot/studio_owner.py'}
    return {p:sha256((ROOT/p).read_bytes()).hexdigest() for p in sorted(paths)}


def exercise(lab,renderer,store,chrome,output,report):
    with browser(chrome,output,profile_prefix='vance-flash-model-thread-') as (rpc,js,click,screenshot):
        rpc('Page.addScriptToEvaluateOnNewDocument',source=INSTRUMENT_ATTRIBUTION)
        rpc('Page.navigate',url=f'{lab.origin}/#{lab.token}')
        until(lambda:js("document.getElementById('studio-header-state')?.textContent==='Private local session'"),seconds=25)
        click('#setup-skip')
        until(lambda:js("!!neuralKey&&el('speak').checked&&neuralStreaming"),seconds=15)
        rpc('Runtime.evaluate',expression='window.VancePcmSpeech.prepare()',userGesture=True,returnByValue=True)
        until(lambda:js('window.VancePcmSpeech.ready()'),seconds=12)
        for query,want,forbid,interrupt in CASES:
            until(lambda:js("!pending&&!replyIsPlaying()&&!el('send').disabled"),seconds=15)
            before=js('({frames:qa.clockFrames.length,nodes:qa.nodes.length,media:qa.media.length,events:qa.events.length,acks:qa.presentationAcks.length})')
            native_start=len(renderer.rows)
            js(f"el('text').value={json.dumps(query)};true")
            click('#send')
            until(lambda:js('qa.clockFrames.length')>before['frames'],seconds=90)
            frame=js('qa.clockFrames.at(-1)')
            gen=frame['generation']
            assert frame['action'] is None
            until(lambda:js(f"qa.nodes.slice({before['nodes']}).some(n=>n.signalAt!==null)"),seconds=25)
            stop_at=None
            if interrupt:
                stop_at=js('performance.now()')
                click('#stop')
            state='interrupted' if interrupt else 'played'
            def saved():
                return next((r for r in journal(store,lab.session.id)['turns'] if r['generation']==gen and r['state']==state),None)
            until(saved,seconds=60)
            until(lambda:js('!pending&&!replyIsPlaying()&&qa.media.every(m=>m.closed)'),seconds=12)
            settled=js('performance.now()')
            observed=js(f"({{events:qa.events.slice({before['events']}),nodes:qa.nodes.slice({before['nodes']}),media:qa.media.slice({before['media']}),acks:qa.presentationAcks.slice({before['acks']})}})")
            signals=[n['signalAt'] for n in observed['nodes'] if n['signalAt'] is not None]
            submit=next(e['at'] for e in observed['events'] if e['kind']=='send-text' and e['text']==query)
            native=renderer.rows[native_start:]
            saved_row=saved()
            checks={
                'actual_model': frame['timing'].get('model_ms',0)>0 and not frame['timing'].get('model_error'),
                'generated_facts': all(re.search(p,frame['text'],re.I) for p in want) and not any(re.search(p,frame['text'],re.I) for p in forbid),
                'exact_user': saved_row['user']==query,
                'actual_native_audio': bool(signals and native and observed['media'] and all(r['samples']>0 for r in native)),
                'exact_receipt': saved_row['heard']<len(frame['text']) and not any(a['type']=='played' and a['generation']==gen and a['complete'] for a in observed['acks']) if interrupt else saved_row['heard']==len(frame['text']) and saved_row['assistant']==frame['text'] and all(r['complete'] for r in native) and all(m['wireEnd'] for m in observed['media']),
            }
            row={'query':query,'reply':frame['text'],'state':state,'heard_chars':saved_row['heard'],'model_timing':frame['timing'],'submit_to_reply_ms':round(frame['at']-submit,2),'submit_to_first_digital_signal_ms':round(min(signals)-submit,2),'reply_to_first_digital_signal_ms':round(min(signals)-frame['at'],2),'stop_to_observed_settlement_ms':None if stop_at is None else round(settled-stop_at,2),'native':native,'checks':checks,'pass':all(checks.values())}
            report['rows'].append(row)
            print(json.dumps({k:row[k] for k in ('query','reply','state','pass','submit_to_first_digital_signal_ms','reply_to_first_digital_signal_ms','checks')},ensure_ascii=False),flush=True)
        screenshot('native-model-recovery')


def run(output,chrome,stop):
    source=hashes()
    report={'complete':False,'accepted':False,'spend':0,'real_provider_calls':0,'physical_hearing':False,'source_sha256':source,'rows':[],'model_sha256':studio.QWEN_HASH,'runtime_sha256':studio.LLAMA_HASH,'recipe':{'device':'vulkan','threads':6,'context':4096}}
    model=engine=reasoner=None
    port=studio.ports(1)[0]
    try:
        key=secrets.token_urlsafe(36)
        env=studio.isolated_environment(key)
        python, child_env=studio.python_executable(env)
        config=studio.model_configuration(output/'model-state',port,6,4096,'vulkan')
        config_path=output/'model.json'
        config_path.write_text(json.dumps(config),encoding='utf8')
        began=time.monotonic()
        model=studio.start_process([python,'-m','imperium.pilot.cli','--config',str(config_path),'model-run','--supervised'],child_env,input_pipe=True)
        studio.wait_until(lambda:model_health(config,environment=env)['ready'],[model],stop,180,'flash-model-not-ready')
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
        reasoner=_studio_reasoner(config['reasoning'],key,None,owner_local_review=True,owner_offline=False,crew_timezone=None)
        with TemporaryDirectory(prefix='vance-flash-model-thread-') as tmp:
            store=Store(Path(tmp)/'pilot.sqlite3')
            store.register('owner','+13125550101','+13125550102','AC'+'1'*32,'America/Chicago')
            store.set_provisioned('owner',verified=True)
            with store.db() as db:
                db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
            pilot=build_owner_pilot({'state_directory':tmp},store,reasoner,'owner',daily_model_calls=10,allow_local_only=True)
            assert pilot.sms_adapter is None and pilot.connector is None
            try:
                with room(pilot,renderer,report) as lab,patch('requests.Session.send',side_effect=AssertionError('external provider')) as outbound:
                    exercise(lab,renderer,store,chrome,output,report)
                    state=journal(store,lab.session.id)
                    report['no_external_effect']=len(state['turns'])==4 and state['tasks']==0 and state['schedules']==0 and not outbound.call_count
                    report['usage_rows']=len(state['usage'])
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
        markers=[json.loads(p.read_text(encoding='utf8')) for p in output.glob('browser-ownership-*.json')]
        report['chrome_closed']=len(markers)==1 and markers[0]['verified_closed'] and markers[0]['after']['active']==0 and markers[0]['root_wait']==0
        report['source_unchanged']=source==hashes()
        report['complete']=len(report['rows'])==4 and all(report.get(k) for k in ('native_closed','model_reaped','model_port_closed','chrome_closed','source_unchanged','relay_closed','relay_worker_closed','no_external_effect'))
        report['accepted']=report['complete'] and all(r['pass'] for r in report['rows'])
        (output/'report.json').write_text(json.dumps(report,indent=2),encoding='utf8')
    assert report['complete']


def main():
    p=ArgumentParser(description=__doc__)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--chrome',type=Path,default=Path(r'C:\Program Files\Google\Chrome\Application\chrome.exe'))
    args=p.parse_args()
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
