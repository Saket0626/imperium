"""Actual experimental Flash native → authenticated Studio PCM → browser Stop.

Disposable synthetic owner and clock facts, no general model or provider calls.
The production renderer is never modified. Muted Chrome signal is not hearing.
"""
from argparse import ArgumentParser
from contextlib import closing
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import time
from unittest.mock import patch

from flash_lab_speech import FlashLabSpeech
from imperium.pilot.engine import Pilot
from imperium.pilot.store import Store
from probe_tontaube_flash_native import verify_assets
from probe_tontaube_native_admission import check, NAME
import run_shared_voice_studio as studio
from test_voice_studio_clock_native import INSTRUMENT_ATTRIBUTION, NoModel, SOURCES
from test_voice_studio_presentation import room, journal
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser

ROOT = Path(__file__).resolve().parents[1]

class MeasuredFlash(FlashLabSpeech):
    def __init__(self, engine):
        super().__init__(engine)
        self.rows = []

    def stream(self, text, *, current):
        started = time.perf_counter()
        row = {'text': text, 'first_pcm_ms': None, 'complete': False, 'samples': 0}
        self.rows.append(row)
        try:
            with closing(super().stream(text, current=current)) as chunks:
                for chunk in chunks:
                    if row['first_pcm_ms'] is None:
                        row['first_pcm_ms'] = (time.perf_counter() - started) * 1000
                    row['samples'] += len(chunk) // 2
                    yield chunk
            row['complete'] = True
        finally:
            row['total_ms'] = (time.perf_counter() - started) * 1000


def hashes():
    paths = {*SOURCES, 'ops/flash_lab_speech.py', 'ops/test_flash_studio_native.py'}
    return {path: sha256((ROOT/path).read_bytes()).hexdigest() for path in sorted(paths)}


def exercise(lab, renderer, store, chrome, output, report):
    with browser(chrome, output, profile_prefix='vance-flash-native-chrome-') as (rpc, js, click, screenshot):
        rpc('Page.addScriptToEvaluateOnNewDocument', source=INSTRUMENT_ATTRIBUTION)
        rpc('Page.navigate', url=f'{lab.origin}/#{lab.token}')
        until(lambda: js("document.getElementById('studio-header-state')?.textContent==='Private local session'"), seconds=25)
        click('#setup-skip')
        until(lambda: js("!!neuralKey&&el('speak').checked&&neuralStreaming"), seconds=15)
        rpc('Runtime.evaluate', expression='window.VancePcmSpeech.prepare()', userGesture=True, returnByValue=True)
        until(lambda: js('window.VancePcmSpeech.ready()'), seconds=12)
        for query, expected, interrupt in (
            ('What time is it in Chicago?', '9:15 PM Central Standard Time', False),
            ('What day is it?', 'Tuesday, November 17, 2026', True),
            ("What's the time in UTC?", '3:15 AM UTC', False),
        ):
            until(lambda: js("!pending&&!replyIsPlaying()&&!el('send').disabled"), seconds=15)
            before = js('({frames:qa.clockFrames.length,nodes:qa.nodes.length,media:qa.media.length,events:qa.events.length,acks:qa.presentationAcks.length})')
            native_start = len(renderer.rows)
            js(f"el('text').value={json.dumps(query)};true")
            click('#send')
            until(lambda: js('qa.clockFrames.length') > before['frames'], seconds=12)
            frame = js('qa.clockFrames.at(-1)')
            assert expected in frame['text'] and frame['action'] is None and frame['timing']['model_ms'] == 0
            gen = frame['generation']
            until(lambda: js(f"qa.nodes.slice({before['nodes']}).some(n=>n.signalAt!==null)"), seconds=15)
            stop_at = None
            if interrupt:
                stop_at = js('performance.now()')
                click('#stop')
            state = 'interrupted' if interrupt else 'played'
            def saved():
                return next((r for r in journal(store, lab.session.id)['turns'] if r['generation']==gen and r['state']==state), None)
            until(saved, seconds=30)
            until(lambda: js('!pending&&!replyIsPlaying()&&qa.media.every(m=>m.closed)'), seconds=12)
            settled = js('performance.now()')
            observed = js(f"({{events:qa.events.slice({before['events']}),nodes:qa.nodes.slice({before['nodes']}),media:qa.media.slice({before['media']}),acks:qa.presentationAcks.slice({before['acks']})}})")
            signals = [n['signalAt'] for n in observed['nodes'] if n['signalAt'] is not None]
            submit = next(e['at'] for e in observed['events'] if e['kind']=='send-text' and e['text']==query)
            native = renderer.rows[native_start:]
            assert signals and native and all(r['samples'] > 0 for r in native)
            assert observed['media'] and all(m['frames'] > 0 for m in observed['media'])
            row = saved()
            if interrupt:
                assert row['heard'] < len(frame['text'])
                assert not any(a['type']=='played' and a['generation']==gen and a['complete'] for a in observed['acks'])
            else:
                assert row['heard']==len(frame['text']) and row['assistant']==frame['text']
                assert all(r['complete'] for r in native) and all(m['wireEnd'] for m in observed['media'])
            report['rows'].append({'query':query,'reply':frame['text'],'state':state,'heard':row['heard'], 'submit_to_first_signal_ms':round(min(signals)-submit, 2),'reply_to_first_signal_ms':round(min(signals)-frame['at'],2),'stop_to_observed_settlement_ms':None if stop_at is None else round(settled-stop_at,2),'native':native,'media_closed':True})
            print(json.dumps(report['rows'][-1]), flush=True)
        screenshot('native-experimental-recovery')


def run(output, chrome):
    source = hashes()
    report = {'complete': False, 'spend':0, 'provider_calls':0,'physical_hearing':False,'source_sha256':source,'rows':[]}
    engine = None
    try:
        sources, weights = verify_assets(studio.PRIVATE/'tontaube-flash-pinned-20261202')
        dll = check(studio.PRIVATE/'tontaube-public-assets-20261202')
        sys.path.insert(0,str(sources))
        from flash.cpu import engine as native
        from flash.common import build
        assert build.library_name(*build.engine_units()) == NAME
        native.engine_library = lambda: dll
        engine = native.Engine(threads=4, cpus='none', weights=str(weights), sample_rate=24000, verbose=False)
        renderer = MeasuredFlash(engine)
        model = NoModel()
        with TemporaryDirectory(prefix='vance-flash-studio-') as tmp:
            clock = datetime(2026,11,18,3,15,tzinfo=timezone.utc).timestamp()
            store = Store(Path(tmp)/'pilot.sqlite3',clock=lambda:clock)
            store.register('owner','+13125550101','+13125550102','AC'+'1'*32,'America/Chicago')
            store.set_provisioned('owner',verified=True)
            with store.db() as db:
                db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
            pilot = Pilot(store,reasoner=model,sms_adapter=None,daily_model_calls=0, capabilities={})
            try:
                with room(pilot,renderer,report) as lab, patch('requests.Session.send',side_effect=AssertionError('external provider')) as outbound:
                    exercise(lab,renderer,store,chrome,output,report)
                    state = journal(store,lab.session.id)
                    assert len(state['turns'])==3 and state['tasks']==0 and state['schedules']==0 and not state['usage'] and not model.calls and not outbound.call_count
                    report['no_work_or_model_effect']=True
            finally:
                pilot.close()
    finally:
        if engine is not None:
            engine.close()
            report['native_closed']=True
        markers=[json.loads(p.read_text(encoding='utf8')) for p in output.glob('browser-ownership-*.json')]
        report['chrome_closed']=len(markers)==1 and markers[0]['verified_closed'] and markers[0]['after']['active']==0 and markers[0]['root_wait']==0
        report['source_unchanged']=source==hashes()
        report['complete']=len(report['rows'])==3 and all(report.get(k) for k in ('native_closed','chrome_closed','source_unchanged','relay_closed','relay_worker_closed','no_work_or_model_effect'))
        (output/'report.json').write_text(json.dumps(report,indent=2),encoding='utf8')
    assert report['complete']


def main():
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--chrome', type=Path, default=Path(r'C:\Program Files\Google\Chrome\Application\chrome.exe'))
    args=parser.parse_args()
    output=studio.private_file(args.output)
    output.mkdir()
    run(output,args.chrome)

if __name__=='__main__':
    main()
