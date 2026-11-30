"""Actual exact trial onboarding preview in mobile Chromium, no model/work."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import threading

from websockets.sync.server import serve
from imperium.pilot.engine import Pilot
from imperium.pilot.store import Store
from run_flash_voice_trial import TrialLab, load_public_preview, PREVIEW_WAV_SHA
import run_shared_voice_studio as studio
from test_voice_studio_clock_native import NoModel
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser


class NoSpeech:
    def stream(self,*args,**kwargs):
        raise AssertionError('unexpected-conversation-speech')
    def render(self,*args,**kwargs):
        raise AssertionError('unexpected-conversation-speech')


def run(output,chrome):
    output.mkdir(parents=True,exist_ok=False)
    report={'complete':False,'stages':[],'spend':0,'physical_hearing':False}
    port=None
    model=NoModel()
    try:
        preview=load_public_preview(studio.PRIVATE)
        assert preview and sha256(preview).hexdigest()==PREVIEW_WAV_SHA
        with TemporaryDirectory(prefix='vance-trial-preview-fixture-') as tmp:
            store=Store(Path(tmp)/'pilot.sqlite3')
            store.register('owner','+13125550101','+13125550102','AC'+'1'*32,'America/Chicago')
            store.set_provisioned('owner',verified=True)
            with store.db() as db:
                db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
            pilot=Pilot(store,reasoner=model,sms_adapter=None,daily_model_calls=0,capabilities={})
            lab=TrialLab(pilot,'owner',port=0,lifetime=180,speech_renderer=NoSpeech(),preview=preview)
            try:
                with serve(lab.handle,'127.0.0.1',0,process_request=lab.request,close_timeout=.2) as server:
                    port=lab.port=server.socket.getsockname()[1]
                    lab.origin=f'http://127.0.0.1:{port}'
                    th=threading.Thread(target=server.serve_forever,daemon=True)
                    th.start()
                    try:
                        with browser(chrome,output,profile_prefix='vance-trial-preview-mobile-') as (rpc,js,click,screenshot):
                            rpc('Page.navigate',url=f'{lab.origin}/#{lab.token}')
                            until(lambda:js("document.getElementById('studio-header-state')?.textContent==='Private local session'"),seconds=20)
                            click('#setup-next')
                            until(lambda:js("document.body.dataset.stage==='audio'&&document.getElementById('trial-native-preview')?.readyState>=2"),seconds=12)
                            for width in (390,320):
                                rpc('Emulation.setDeviceMetricsOverride',width=width,height=844,deviceScaleFactor=1,mobile=True)
                                a="document.getElementById('trial-native-preview')"
                                until(lambda:js(f"document.documentElement.scrollWidth<=innerWidth&&{a}.getBoundingClientRect().width>0&&{a}.getBoundingClientRect().right<=innerWidth"),seconds=5)
                                js(f"{a}.scrollIntoView({{block:'center',behavior:'instant'}});true")
                                screenshot(f'trial-preview-mobile-{width}')
                            rpc('Emulation.clearDeviceMetricsOverride')
                            report['stages'].append('actual-native-wav-mobile-390-320')
                            clip="document.getElementById('trial-native-preview')"
                            def choice(rate):
                                return f'#trial-preview-pace [data-rate="{rate}"]'
                            for rate in ('0.85','1.15','1'):
                                click(choice(rate))
                                assert js(f"{clip}.paused&&{clip}.currentTime===0&&{clip}.playbackRate==={rate}&&{clip}.preservesPitch&&document.querySelector('{choice(rate)}').getAttribute('aria-pressed')==='true'")
                                assert js("document.querySelectorAll('#trial-preview-pace [aria-pressed=true]').length===1&&document.getElementById('trial-preview-pace-note').textContent.includes('Preview only')")
                                rpc('Runtime.evaluate',expression=f'{clip}.play()',userGesture=True,returnByValue=True)
                                until(lambda:js(f"!{clip}.paused&&{clip}.currentTime>.08"),seconds=7)
                            screenshot('trial-preview-pace-desktop')
                            report['stages'].append('same-wav-three-explicit-preview-paces')
                            def start():
                                rpc('Runtime.evaluate',expression="document.getElementById('trial-native-preview').play()",userGesture=True,returnByValue=True)
                                until(lambda:js("!document.getElementById('trial-native-preview').paused&&document.getElementById('trial-native-preview').currentTime>.08"),seconds=7)
                            def retired(stage):
                                until(lambda:js(f"document.body.dataset.stage==='{stage}'&&document.getElementById('trial-native-preview').paused&&document.getElementById('trial-native-preview').currentTime===0&&document.getElementById('trial-native-preview').playbackRate===1"),seconds=7)
                            click(choice('0.85'))
                            start()
                            click('#setup-back')
                            retired('welcome')
                            click('#setup-next')
                            until(lambda:js("document.body.dataset.stage==='audio'"),seconds=5)
                            start()
                            click('#setup-skip')
                            retired('room')
                            report['stages'].append('back-and-skip-retire-preview')
                            click('#leave')
                            until(lambda:js("document.getElementById('studio-header-state').textContent==='Session ended'"),seconds=8)
                            report['stages'].append('explicit-session-end')
                    finally:
                        if lab.connection is not None:
                            lab.connection.close()
                        server.shutdown()
                        th.join(5)
                        report['relay_thread_closed']=not th.is_alive()
                with store.db() as db:
                    assert db.execute('SELECT COUNT(*) FROM tasks').fetchone()[0]==0
                    assert db.execute('SELECT COUNT(*) FROM schedules').fetchone()[0]==0
                assert model.calls==0
                report['no_model_or_work']=True
            finally:
                pilot.close()
    finally:
        markers=[json.loads(p.read_text(encoding='utf8')) for p in output.glob('browser-ownership-*.json')]
        report['chrome_closed']=len(markers)==1 and markers[0]['verified_closed'] and markers[0]['after']['active']==0 and markers[0]['root_wait']==0
        report['relay_closed']=port is not None and studio.socket_closed(port)
        report['complete']=len(report['stages'])==4 and all(report.get(k) for k in ('chrome_closed','relay_thread_closed','relay_closed','no_model_or_work'))
        (output/'report.json').write_text(json.dumps(report,indent=2),encoding='utf8')
    assert report['complete']
    print(json.dumps(report,indent=2))

if __name__=='__main__':
    p=ArgumentParser(description=__doc__)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--chrome',type=Path,default=Path(r'C:\Program Files\Google\Chrome\Application\chrome.exe'))
    args=p.parse_args()
    run(studio.private_file(args.output),args.chrome)
