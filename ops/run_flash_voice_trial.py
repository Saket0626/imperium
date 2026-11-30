"""Opt-in, disposable local conversation trial of the experimental Flash voice.

Uses exact already verified assets and the current local model/recognizer.
No real owner state, connection, scheduler, external work, or default change.
"""
from argparse import ArgumentParser
from contextlib import ExitStack
from http import HTTPStatus
import json
from pathlib import Path
import secrets
import sys
from tempfile import TemporaryDirectory
import threading
import time
from unittest.mock import patch
from urllib.parse import urlsplit
import webbrowser

from websockets.sync.server import serve
from flash_lab_speech import FlashLabSpeech
from imperium.pilot.engine import Pilot
from imperium.pilot.lifecycle import stop_event
from imperium.pilot.local_voice import BrowserVoiceLab, _studio_reasoner
from imperium.pilot.model_readiness import synthetic_probe
from imperium.pilot.model_runtime import WindowsLifetime, model_health
from imperium.pilot.reasoning import Cancellation
from imperium.pilot.store import Store
from imperium.pilot.studio_warm_model import warm_host_active
from imperium.pilot.supervision import RuntimeLock
from probe_tontaube_flash_native import verify_assets
from probe_tontaube_native_admission import check, NAME
import run_shared_voice_studio as studio
from studio_public_startup_seed import stage_public_seed

TRIAL_LABEL='Experimental voice trial · disposable conversation'


class TrialLab(BrowserVoiceLab):
    def request(self, connection, request):
        response=super().request(connection,request)
        if urlsplit(request.path).path=='/' and response is not None and response.status_code==HTTPStatus.OK:
            html=response.body.decode('utf8')
            replacements={
                '<title>VANCE — Your assistant</title>':'<title>VANCE — Experimental voice trial</title>',
                'Personal assistant / workspace':'Experimental voice trial / disposable',
                '<h1 tabindex="-1">Meet Vance<span class="accent">.</span></h1>':'<h1 tabindex="-1">Try the alternate voice<span class="accent">.</span></h1>',
                "Your personal assistant, with a voice of its own. Let's get you ready for a conversation.":"This is a disposable local conversation trial. It cannot access your connected accounts or normal saved assistant. Your trial data is removed on normal exit.",
                'aria-label="VANCE, main content"':'aria-label="VANCE experimental voice trial, main content"',
                'fill="#e94b16"/></svg> VANCE</a>':'fill="#e94b16"/></svg> VANCE / TRIAL</a>',
                '<div id="studio-main" tabindex="-1" class="sr-only">VANCE workspace</div>':'<div id="studio-main" tabindex="-1" class="sr-only">VANCE experimental trial. No connected accounts, normal saved settings or external work.</div>',
            }
            if any(html.count(old)!=1 for old in replacements):
                return connection.respond(HTTPStatus.SERVICE_UNAVAILABLE,'Trial interface unavailable')
            for old,new in replacements.items():
                html=html.replace(old,new,1)
            response.body=html.encode('utf8')
            del response.headers['Content-Length']
            response.headers['Content-Length']=str(len(response.body))
        return response


def session_retired(lab):
    """The worker idle flag alone is not session closure."""
    return bool(lab._launch_claimed and lab.connection is None and lab.idle.is_set()
                and lab.cleanup_stats.get('profile_lock') == 'closed')


def wait_retired(lab, *, timeout=15):
    deadline=time.monotonic()+timeout
    while time.monotonic()<deadline:
        if not lab._launch_claimed or session_retired(lab):
            if lab.connection is None and lab.idle.is_set():
                return True
        time.sleep(.05)
    return False


def run(stop, *, minutes, url_file=None, open_browser=True, quick_seed=False):
    from vosk import Model, SetLogLevel

    model=engine=reasoner=pilot=None
    model_port=relay_port=seed_path=None
    start=time.monotonic()
    with TemporaryDirectory(prefix='flash-voice-trial-',dir=studio.PRIVATE) as dirname:
        directory=Path(dirname)
        try:
            key=secrets.token_urlsafe(36)
            env=studio.isolated_environment(key)
            python,child_env=studio.python_executable(env)
            model_port=studio.ports(1)[0]
            config=studio.model_configuration(directory/'model-state',model_port,6,4096,'vulkan')
            seed_result,seed_path = stage_public_seed(config,studio.PRIVATE,stop) if quick_seed else ({'state':'standard-cold'},None)
            print('Public synthetic startup seed: '+seed_result['state'],flush=True)
            if stop.is_set():
                raise studio.StudioStopped
            cfg=directory/'model.json'
            cfg.write_text(json.dumps(config),encoding='utf8')
            print('Preparing the local voice trial. The ordinary VANCE account is not loaded.',flush=True)
            model=studio.start_process([python,'-m','imperium.pilot.cli','--config',str(cfg),'model-run','--supervised'],child_env,input_pipe=True)
            studio.wait_until(lambda:model_health(config,environment=env)['ready'],[model],stop,180,'flash-trial-model-not-ready')
            probe=studio.probe_with_stop(synthetic_probe,config,key,stop,model,Cancellation())
            print(f'Public canary cached tokens: {int(probe.get("cached_tokens") or 0)}',flush=True)
            sources,weights=verify_assets(studio.PRIVATE/'tontaube-flash-pinned-20261202')
            dll=check(studio.PRIVATE/'tontaube-public-assets-20261202')
            sys.path.insert(0,str(sources))
            from flash.cpu import engine as native
            from flash.common import build
            if build.library_name(*build.engine_units())!=NAME:
                raise ValueError('native-library-name-mismatch')
            native.engine_library=lambda:dll
            engine=native.Engine(threads=4,cpus='none',weights=str(weights),sample_rate=24000,verbose=False)
            renderer=FlashLabSpeech(engine)
            SetLogLevel(-1)
            recognizer=Model(str(studio.VOSK))
            reasoner=_studio_reasoner(config['reasoning'],key,None,owner_local_review=False,owner_offline=False,crew_timezone=None)
            store=Store(directory/'trial.sqlite3')
            store.register('trial-owner','+13125550101','+13125550102','AC'+'1'*32,'America/Chicago')
            store.set_provisioned('trial-owner',verified=True)
            with store.db() as db:
                db.execute("UPDATE accounts SET enabled=1 WHERE id='trial-owner'")
            # Generic no-provider Pilot, not the configured owner builder.
            pilot=Pilot(store,reasoner=reasoner,sms_adapter=None,daily_model_calls=40,capabilities={})
            if pilot.connector is not None or pilot.sms_adapter is not None or pilot.external_capabilities:
                raise RuntimeError('trial-external-capability')
            # This isolated instance deliberately offers conversation only, no proposed tool work.
            pilot.capabilities = {}
            lab=TrialLab(pilot,'trial-owner',port=0,lifetime=minutes*60,model=recognizer,speech_renderer=renderer,local_reviews=False)
            if lab.external_reviews or lab.local_reminders:
                raise RuntimeError('trial-work-capability')
            with patch('requests.Session.send',side_effect=AssertionError('external network disabled in voice trial')),serve(lab.handle,'127.0.0.1',0,process_request=lab.request,close_timeout=.2) as server:
                relay_port=lab.port=server.socket.getsockname()[1]
                lab.origin=f'http://127.0.0.1:{relay_port}'
                thread=threading.Thread(target=server.serve_forever,daemon=True)
                thread.start()
                try:
                    url=f'{lab.origin}/#{lab.token}'
                    if url_file is not None:
                        url_file.write_text(url,encoding='ascii')
                    print(f'Ready in {time.monotonic()-start:.1f}s. Experimental voice trial: no connected accounts or saved normal settings. Closing or ending the session stops the trial.',flush=True)
                    if open_browser:
                        if not webbrowser.open(url,new=1,autoraise=True):
                            raise RuntimeError('trial-browser-unavailable')
                    while not stop.wait(.15) and time.monotonic()<lab.expires:
                        if session_retired(lab):
                            break
                        if model.poll() is not None:
                            raise RuntimeError('trial-model-stopped')
                finally:
                    if lab.connection is not None:
                        lab.connection.close()
                    retired=wait_retired(lab)
                    server.shutdown()
                    thread.join(5)
                    if not retired or thread.is_alive():
                        raise RuntimeError('trial-relay-cleanup')
        finally:
            if url_file is not None:
                url_file.unlink(missing_ok=True)
            if pilot is not None:
                pilot.close()
            elif reasoner is not None:
                reasoner.close()
            if engine is not None:
                engine.close()
            studio.stop_process(model,cooperative=True,timeout=12)
            if seed_path is not None:
                seed_path.unlink(missing_ok=True)
            if model_port is not None and not studio.socket_closed(model_port):
                raise RuntimeError('trial-model-port-open')
            if relay_port is not None and not studio.socket_closed(relay_port):
                raise RuntimeError('trial-relay-port-open')
    print('Experimental voice trial closed. No normal VANCE settings changed.',flush=True)


def main():
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('--minutes',type=int,default=15)
    parser.add_argument('--url-file',type=Path)
    parser.add_argument('--no-browser',action='store_true')
    parser.add_argument('--quick-seed',action='store_true',help='Use the exact verified public startup canary cache if available')
    args=parser.parse_args()
    if not 1<=args.minutes<=30 or args.no_browser and args.url_file is None:
        parser.error('choose 1–30 minutes; no-browser requires a private URL file')
    url_file=studio.private_file(args.url_file) if args.url_file is not None else None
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
            run(stop,minutes=args.minutes,url_file=url_file,open_browser=not args.no_browser,quick_seed=args.quick_seed)

if __name__=='__main__':
    main()
