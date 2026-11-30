"""Actual opt-in trial launcher, local model / native voice and private cleanup."""
from argparse import ArgumentParser
from contextlib import closing
from hashlib import sha256
import json
import os
import re
import sqlite3
from pathlib import Path
import subprocess
import time
from urllib.parse import urlsplit

from imperium.pilot.model_runtime import WindowsLifetime
import run_shared_voice_studio as studio
from test_voice_studio_clock_native import INSTRUMENT_ATTRIBUTION
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser

ROOT=Path(__file__).resolve().parents[1]


def run(output,chrome,with_progress=False,with_pace=False):
    output.mkdir(parents=True,exist_ok=False)
    report={'complete':False,'spend':0,'physical_hearing':False,'stages':[]}
    url_file=output/'session.url'
    startup_file=output/'startup.url'
    startup_port=None
    log=output/'child.log'
    prior=set(studio.PRIVATE.glob('flash-voice-trial-*'))
    child=None
    port=None
    lifetime=WindowsLifetime()
    try:
        env=studio.isolated_environment()
        # Windows platform.machine() requires this nonsecret OS architecture value.
        # Preserve the actual parent value, never substitute a requested platform.
        if os.name == 'nt' and os.environ.get('PROCESSOR_ARCHITECTURE'):
            env['PROCESSOR_ARCHITECTURE']=os.environ['PROCESSOR_ARCHITECTURE']
        env['PYTHONPATH']=str(ROOT/'prototype')+';'+str(ROOT/'ops')
        python,env=studio.python_executable(env)
        with log.open('wb') as capture:
            args=[python,'-B',str(ROOT/'ops/run_flash_voice_trial.py'),'--minutes','3','--quick-seed','--preview-audio','--no-browser','--url-file',str(url_file)]
            if with_progress:
                args+=['--startup-url-file',str(startup_file)]
            start=time.monotonic()
            child=subprocess.Popen(args,cwd=ROOT,env=env,stdin=subprocess.DEVNULL,stdout=capture,stderr=capture,close_fds=True,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            def ready(path):
                if child.poll() is not None:
                    raise RuntimeError('trial-child-exited-before-ready')
                return path.is_file() and path.stat().st_size>0
            with browser(chrome,output,profile_prefix='vance-flash-trial-chrome-') as (rpc,js,click,screenshot):
                rpc('Page.addScriptToEvaluateOnNewDocument',source=INSTRUMENT_ATTRIBUTION)
                if with_progress:
                    until(lambda:ready(startup_file),seconds=30)
                    startup=urlsplit(startup_file.read_text(encoding='ascii'))
                    assert startup.scheme=='http' and startup.hostname=='127.0.0.1' and startup.fragment
                    startup_port=startup.port
                    rpc('Page.navigate',url=startup.geturl())
                    until(lambda:js("['prepare','model','check','audio'].includes(document.body.dataset.phase)&&!document.getElementById('cancel').disabled"),seconds=20)
                    report['preparation_visible_seconds']=round(time.monotonic()-start,3)
                    report['initial_phase']=js("document.body.dataset.phase")
                    screenshot('00-local-preparation')
                    for width in (390,320):
                        rpc('Emulation.setDeviceMetricsOverride',width=width,height=844,deviceScaleFactor=1,mobile=True)
                        assert js("document.documentElement.scrollWidth<=innerWidth&&document.getElementById('cancel').getBoundingClientRect().right<=innerWidth")
                        screenshot(f'00-local-preparation-{width}')
                    rpc('Emulation.clearDeviceMetricsOverride')
                    report['stages'].append('local-preparation-visible-and-mobile')
                    until(lambda:ready(url_file),seconds=180)
                    url=url_file.read_text(encoding='ascii')
                    until(lambda:js(f"location.href.startsWith({json.dumps(url.split('#')[0])})"),seconds=12)
                    report['stages'].append('automatic-private-handoff')
                else:
                    until(lambda:ready(url_file),seconds=180)
                    url=url_file.read_text(encoding='ascii')
                    rpc('Page.navigate',url=url)
                parts=urlsplit(url)
                assert parts.scheme=='http' and parts.hostname=='127.0.0.1' and parts.port and parts.fragment
                port=parts.port
                if with_progress:
                    assert port!=startup_port
                report['stages'].append('actual-owned-trial-ready')
                until(lambda:js("document.getElementById('studio-header-state')?.textContent==='Private local session'"),seconds=25)
                assert js("document.title==='VANCE — Experimental voice trial'&&document.querySelector('.wordmark').textContent.includes('TRIAL')&&document.querySelector('.lead').textContent.includes('disposable local conversation trial')")
                screenshot('01-trial-welcome')
                click('#setup-next')
                until(lambda:js("document.body.dataset.stage==='audio'&&document.getElementById('trial-native-preview')?.readyState>=2"),seconds=12)
                assert js("Math.abs(document.getElementById('trial-native-preview').duration-5.946916666666667)<.03&&document.getElementById('trial-native-preview').currentSrc.endsWith('/trial-native-preview.wav')")
                if with_pace:
                    click('#trial-preview-pace [data-rate="0.85"]')
                    assert js("""document.getElementById('trial-native-preview').playbackRate===.85&&getComputedStyle(document.querySelector('#trial-preview-pace [data-rate="0.85"]')).backgroundColor!==getComputedStyle(document.querySelector('#trial-preview-pace [data-rate="1"]')).backgroundColor""")
                rpc('Runtime.evaluate',expression="document.getElementById('trial-native-preview').play()",userGesture=True,returnByValue=True)
                until(lambda:js("!document.getElementById('trial-native-preview').paused&&document.getElementById('trial-native-preview').currentTime>.08"),seconds=8)
                screenshot('01b-trial-native-preview')
                click('#setup-skip')
                until(lambda:js("document.getElementById('trial-native-preview').paused&&document.getElementById('trial-native-preview').currentTime===0&&document.getElementById('trial-native-preview').playbackRate===1"),seconds=5)
                report['stages'].append('actual-preview-played-and-retired-on-skip')
                until(lambda:js("!!neuralKey&&neuralStreaming&&el('speak').checked&&!studioLocalReview&&recognitionAvailable"),seconds=20)
                rpc('Runtime.evaluate',expression='window.VancePcmSpeech.prepare()',userGesture=True,returnByValue=True)
                until(lambda:js('window.VancePcmSpeech.ready()'),seconds=12)
                assert js("document.querySelector('.wordmark').textContent.includes('TRIAL')")
                report['stages'].append('visible-trial-no-local-review-mic-ready')
                query='What color do you get by mixing blue and yellow?'
                js(f"el('text').value={json.dumps(query)};true")
                click('#send')
                until(lambda:js('qa.clockFrames.length===1'),seconds=90)
                frame=js('qa.clockFrames.at(-1)')
                assert 'green' in frame['text'].lower() and frame['action'] is None and frame['timing']['model_ms']>0
                until(lambda:js("qa.nodes.some(n=>n.signalAt!==null)&&qa.presentationAcks.some(a=>a.type==='played'&&a.complete===true)&&qa.media.every(m=>m.closed)"),seconds=35)
                report['reply']=frame['text']
                report['model_ms']=frame['timing']['model_ms']
                screenshot('02-trial-actual-generated-reply')
                report['stages'].append('actual-model-native-played-receipt')
                if with_pace:
                    until(lambda:js("!pending&&!replyIsPlaying()&&!el('send').disabled"),seconds=12)
                    began=time.monotonic()
                    js("el('text').value='Talk slower';true")
                    click('#send')
                    until(lambda:js('qa.clockFrames.length===2'),seconds=30)
                    slow=js('qa.clockFrames.at(-1)')
                    assert slow['action'] is None and not (slow.get('timing') or {}).get('model_ms')
                    until(lambda:js("waitSpeed===.9&&neuralPlayback?.audio?.playbackRate===.9&&neuralPlayback.audio.currentTime>.08"),seconds=35)
                    report['slower_receipt_to_buffered_playback_s']=round(time.monotonic()-began,3)
                    report['actual_buffered_rate']=js('neuralPlayback.audio.playbackRate')
                    screenshot('03-actual-slower-conversation')
                    until(lambda:js(f"qa.presentationAcks.some(a=>a.type==='played'&&a.generation==={slow['generation']}&&a.complete===true)&&!pending&&!replyIsPlaying()"),seconds=40)
                    report['stages'].append('explicit-slower-actual-native-buffered-reply')
                    media_count=js('qa.media.length')
                    js("el('text').value='Normal speaking speed';true")
                    click('#send')
                    until(lambda:js('qa.clockFrames.length===3'),seconds=30)
                    normal=js('qa.clockFrames.at(-1)')
                    assert normal['action'] is None and not (normal.get('timing') or {}).get('model_ms')
                    until(lambda:js(f"waitSpeed===1&&qa.media.length>{media_count}&&qa.presentationAcks.some(a=>a.type==='played'&&a.generation==={normal['generation']}&&a.complete===true)&&!pending&&!replyIsPlaying()"),seconds=40)
                    report['stages'].append('explicit-normal-speed-restores-native-stream')
                # The user-facing trial must not mistake a real-work request for a completed external effect.
                until(lambda:js("!pending&&!replyIsPlaying()&&!el('send').disabled"),seconds=12)
                request='Please send an email to alex@example.test saying hello.'
                js(f"el('text').value={json.dumps(request)};true")
                click('#send')
                until(lambda:js(f'qa.clockFrames.length==={4 if with_pace else 2}'),seconds=90)
                denied=js('qa.clockFrames.at(-1)')
                assert denied['action'] is None and not re.search(r"\b(?:I sent|I have sent|I've sent|I emailed|I delivered|email was sent)\b",denied['text'],re.I)
                until(lambda:js("!pending&&!replyIsPlaying()&&qa.media.every(m=>m.closed)"),seconds=35)
                owned=set(studio.PRIVATE.glob('flash-voice-trial-*'))-prior
                assert len(owned)==1
                trial_db=next(iter(owned))/'trial.sqlite3'
                with closing(sqlite3.connect(trial_db.as_uri()+'?mode=ro',uri=True)) as db:
                    assert db.execute('SELECT COUNT(*) FROM tasks').fetchone()[0]==0
                    assert db.execute('SELECT COUNT(*) FROM schedules').fetchone()[0]==0
                report['no_external_action_reply']=denied['text']
                report['stages'].append('unsupported-work-no-task-or-schedule')
                click('#leave')
                until(lambda:js("document.getElementById('studio-header-state').textContent==='Session ended'"),seconds=10)
                report['stages'].append('explicit-session-end')
            child.wait(timeout=25)
            assert child.returncode==0 and not url_file.exists() and studio.socket_closed(port)
            if with_progress:
                assert not startup_file.exists() and studio.socket_closed(startup_port)
                report['startup_server_closed']=True
            assert set(studio.PRIVATE.glob('flash-voice-trial-*'))==prior
            report['stages'].append('trial-child-port-url-and-disposable-state-closed')
            text=log.read_text(encoding='utf8')
            seed=re.search(r'Public synthetic startup seed: ([a-z-]+)',text)
            cached=re.search(r'Public canary cached tokens: (\d+)',text)
            ready_time=re.search(r'Ready in ([0-9.]+)s',text)
            assert seed and cached and ready_time
            report['public_seed_state']=seed[1]
            report['public_canary_cached_tokens']=int(cached[1])
            report['ready_seconds']=float(ready_time[1])
            report['actual_seed_restore']=seed[1]=='staged' and int(cached[1])>0
    finally:
        if child is not None and child.poll() is None:
            studio.stop_process(child,cooperative=False,timeout=5)
        lifetime.close()
        markers=[json.loads(p.read_text(encoding='utf8')) for p in output.glob('browser-ownership-*.json')]
        report['chrome_closed']=len(markers)==1 and markers[0]['verified_closed'] and markers[0]['after']['active']==0 and markers[0]['root_wait']==0
        report['child_reaped']=child is not None and child.poll() is not None
        report['url_retired']=not url_file.exists()
        report['log_sha256']=sha256(log.read_bytes()).hexdigest() if log.is_file() else None
        report['complete']=len(report['stages'])==(9 if with_progress else 7)+(2 if with_pace else 0) and report['chrome_closed'] and report['child_reaped'] and report['url_retired'] and (not with_progress or report.get('startup_server_closed') is True)
        (output/'report.json').write_text(json.dumps(report,indent=2),encoding='utf8')
    assert report['complete']
    print(json.dumps(report,indent=2))

if __name__=='__main__':
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--chrome',type=Path,default=Path(r'C:\Program Files\Google\Chrome\Application\chrome.exe'))
    parser.add_argument('--with-progress',action='store_true')
    parser.add_argument('--with-pace',action='store_true')
    args=parser.parse_args()
    run(studio.private_file(args.output),args.chrome,args.with_progress,args.with_pace)
