"""Opt-in, disposable local conversation trial of the experimental Flash voice.

Uses exact already verified assets and the current local model/recognizer.
Default trial remains disposable. An explicit existing owner Offline mode
reuses private local context and exact local controls, never provider work.
"""
from argparse import ArgumentParser
from contextlib import ExitStack
from http import HTTPStatus
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
import secrets
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import threading
import time
from unittest.mock import patch
from urllib.parse import urlsplit
import webbrowser
import wave

from websockets.sync.server import serve
from flash_lab_speech import FlashLabSpeech
from flash_trial_startup import StartupProgress
from imperium.pilot.engine import Pilot
from imperium.pilot.lifecycle import stop_event
from imperium.pilot.local_voice import BrowserVoiceLab, _studio_reasoner
from imperium.pilot.model_readiness import synthetic_probe
from imperium.pilot.model_runtime import WindowsLifetime, model_health, model_slot_idle
from imperium.pilot.reasoning import Cancellation
from imperium.pilot.store import Store
from imperium.pilot.studio_warm_model import warm_host_active
from imperium.pilot.supervision import RuntimeLock
from probe_tontaube_flash_native import verify_assets
from probe_tontaube_native_admission import check, NAME
import run_shared_voice_studio as studio
from studio_public_startup_seed import stage_public_seed

PREVIEW_REPORT_SHA='70aa77f85d6eb4aef26f44aa484dcbf35081b215fc19516d520115f302b28002'
PREVIEW_WAV_SHA='6787ecb247df25b82f42599c47c96c95b07e47aac26a58f1b3fa5aa7fd6b121f'
PREVIEW_PCM_SHA='621d0f867d83768aeb8f8c6ef199a27b0841586c5b6f619002a0277ac64147b4'
PREVIEW_JS=r"""(()=>{
 const a=document.getElementById('trial-native-preview'),group=document.getElementById('trial-preview-pace'),note=document.getElementById('trial-preview-pace-note');
 if(!a||!group||!note)return;
 const choices=[...group.querySelectorAll('button[data-rate]')];
 const rates=new Set(['0.85','1','1.15']);
 const stop=()=>{a.pause();a.currentTime=0};
 const select=(rate)=>{
   if(!rates.has(rate))return;
   stop();a.playbackRate=Number(rate);a.preservesPitch=true;
   for(const b of choices)b.setAttribute('aria-pressed',String(b.dataset.rate===rate));
   note.textContent='Preview only: '+rate+'×. Press Play to listen. Conversation speed is separate.';
 };
 for(const b of choices)b.addEventListener('click',()=>{if(document.body.dataset.stage==='audio'&&!document.hidden)select(b.dataset.rate)});
 const reset=()=>select('1');
 ['setup-next','setup-back','setup-skip','leave'].forEach(id=>document.getElementById(id)?.addEventListener('click',reset,true));
 document.getElementById('speaker-check')?.addEventListener('click',stop,true);
 document.addEventListener('visibilitychange',()=>{if(document.hidden)reset()});
 window.addEventListener('pagehide',reset);
 new MutationObserver(()=>{if(document.body.dataset.stage!=='audio')reset()}).observe(document.body,{attributes:true,attributeFilter:['data-stage']});
 a.addEventListener('play',()=>{if(document.body.dataset.stage!=='audio'||document.hidden)reset()});
 select('1');
})();""".encode('utf8')


def load_public_preview(private):
    """Exact already-rendered synthetic voice reference; never personal audio."""
    private=Path(private).resolve()
    folder=private/'tontaube-matched-audition-20261202-a'
    try:
        if not folder.resolve().is_relative_to(private) or folder.is_symlink():
            return None
        report=folder/'report.json'
        wav=folder/'marcus-flash.wav'
        if report.is_symlink() or wav.is_symlink() or report.stat().st_size>65536 or wav.stat().st_size>1024*1024:
            return None
        raw_report=report.read_bytes()
        if sha256(raw_report).hexdigest()!=PREVIEW_REPORT_SHA:
            return None
        proof=json.loads(raw_report)
        matches=[r for r in proof['rows'] if r.get('voice')=='marcus-flash' and r.get('file')=='marcus-flash.wav']
        if proof.get('complete') is not True or proof.get('owner_audio') is not False or len(matches)!=1:
            return None
        row=matches[0]
        raw=wav.read_bytes()
        if sha256(raw).hexdigest()!=PREVIEW_WAV_SHA or row.get('wav_sha256')!=PREVIEW_WAV_SHA:
            return None
        with wave.open(BytesIO(raw),'rb') as clip:
            if (clip.getnchannels(),clip.getsampwidth(),clip.getframerate())!=(1,2,24000):
                return None
            pcm=clip.readframes(clip.getnframes())
        if sha256(pcm).hexdigest()!=PREVIEW_PCM_SHA or row.get('pcm_sha256')!=PREVIEW_PCM_SHA:
            return None
        return raw
    except (OSError,ValueError,KeyError,TypeError,EOFError,wave.Error):
        return None


class TrialLab(BrowserVoiceLab):
    def __init__(self,*args,preview=None,owner_offline=False,**kwargs):
        super().__init__(*args,**kwargs)
        if type(owner_offline) is not bool or (owner_offline and (
            not self.pilot.owner_offline or self.external_reviews or not self.local_reminders
        )):
            raise ValueError('flash-owner-offline-mode-invalid')
        self.preview=preview
        self.owner_offline=owner_offline

    def request(self, connection, request):
        path=urlsplit(request.path).path
        if path in ('/trial-native-preview.wav','/trial-preview.js'):
            if request.path!=path or request.headers.get('Host')!=f'127.0.0.1:{self.port}' or self.clock()>=self.expires or request.headers.get('Upgrade'):
                return connection.respond(HTTPStatus.FORBIDDEN,'Unavailable')
            if self.preview is None:
                return connection.respond(HTTPStatus.NOT_FOUND,'Unavailable')
            body,kind=(self.preview,'audio/wav') if path.endswith('.wav') else (PREVIEW_JS,'text/javascript; charset=utf-8')
            response=connection.respond(HTTPStatus.OK,'')
            response.body=body
            del response.headers['Content-Type']
            del response.headers['Content-Length']
            response.headers['Content-Type']=kind
            response.headers['Content-Length']=str(len(body))
            response.headers['Cache-Control']='no-store'
            response.headers['Referrer-Policy']='no-referrer'
            response.headers['X-Content-Type-Options']='nosniff'
            return response
        response=super().request(connection,request)
        if urlsplit(request.path).path=='/' and response is not None and response.status_code==HTTPStatus.OK:
            html=response.body.decode('utf8')
            replacements={
                '<title>VANCE — Your assistant</title>':'<title>VANCE — Experimental voice trial</title>',
                'Personal assistant / workspace':'Experimental voice trial / disposable',
                '<h1 tabindex="-1">Meet Vance<span class="accent">.</span></h1>':'<h1 tabindex="-1">Try the alternate voice<span class="accent">.</span></h1>',
                "Your personal assistant, with a voice of its own. Let's get you ready for a conversation.":"This is a disposable local conversation trial. It cannot access your connected accounts or normal saved assistant. Your trial data is removed on normal exit.",
                'aria-label="VANCE, main content"':'aria-label="VANCE experimental voice trial, main content"',
                'Expressive local voice <small>Pocket TTS · English</small>':'Experimental local voice <small>Flash · English</small>',
                'fill="#e94b16"/></svg> VANCE</a>':'fill="#e94b16"/></svg> VANCE / TRIAL</a>',
                '<div id="studio-main" tabindex="-1" class="sr-only">VANCE workspace</div>':'<div id="studio-main" tabindex="-1" class="sr-only">VANCE experimental trial. No connected accounts, normal saved settings or external work.</div>',
            }
            if self.owner_offline:
                replacements={
                    '<title>VANCE — Your assistant</title>':'<title>VANCE — Experimental Offline voice</title>',
                    'Personal assistant / workspace':'Experimental alternate voice / private Offline',
                    '<h1 tabindex="-1">Meet Vance<span class="accent">.</span></h1>':'<h1 tabindex="-1">Your alternate voice<span class="accent">.</span></h1>',
                    "Your personal assistant, with a voice of its own. Let's get you ready for a conversation.":"Your private Offline assistant using an experimental alternate voice. Your authorized local context stays available. No connected accounts are loaded.",
                    'aria-label="VANCE, main content"':'aria-label="VANCE experimental Offline voice, main content"',
                    'Expressive local voice <small>Pocket TTS · English</small>':'Experimental local voice <small>Flash · English</small>',
                    'Type a message or speak naturally. Your conversation and work status share this same session.':'Experimental alternate local voice · Offline. Use your private context and separately reviewed local reminders. Regular Offline Studio retains its stock voice.',
                    '<div id="studio-main" tabindex="-1" class="sr-only">VANCE workspace</div>':'<div id="studio-main" tabindex="-1" class="sr-only">VANCE alternate voice, private Offline workspace. No connected provider work.</div>',
                }
            if any(html.count(old)!=1 for old in replacements):
                return connection.respond(HTTPStatus.SERVICE_UNAVAILABLE,'Trial interface unavailable')
            for old,new in replacements.items():
                html=html.replace(old,new,1)
            if self.preview is not None:
                anchor='<div id="setup-stock-voice" class="setup-voice-sample" hidden>'
                script_anchor='<script src="/voice.js" defer></script>'
                if html.count(anchor)!=1 or html.count(script_anchor)!=1:
                    return connection.respond(HTTPStatus.SERVICE_UNAVAILABLE,'Trial preview interface unavailable')
                html=html.replace(anchor,'<div class="setup-voice-sample" style="flex-wrap:wrap"><div><h3>Alternate voice preview</h3><p>Actual local reference from the experimental renderer. Playing it does not change settings.</p></div><audio id="trial-native-preview" controls preload="metadata" aria-label="Experimental native voice preview" src="/trial-native-preview.wav" style="width:100%;max-width:340px"></audio><div style="width:100%;min-width:0"><style>#trial-preview-pace button[aria-pressed=true]{background:#e8deca;border-color:#9c7547;color:#27251f}</style><div id="trial-preview-pace" class="controls" role="group" aria-label="Preview pace"><button type="button" data-rate="0.85" aria-pressed="false">Slower</button><button type="button" data-rate="1" aria-pressed="true">Natural</button><button type="button" data-rate="1.15" aria-pressed="false">Faster</button></div><p id="trial-preview-pace-note" class="note" role="status">Preview only. This does not change conversation speed.</p></div></div>'+anchor,1)
                html=html.replace(script_anchor,script_anchor+'<script src="/trial-preview.js" defer></script>',1)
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


def run(stop, *, minutes, url_file=None, open_browser=True, quick_seed=False, show_preview=False, progress=None, owner_identity=None, warm_args=None):
    from vosk import Model, SetLogLevel

    def stage(name):
        if stop.is_set() or progress is not None and not progress.update(name):
            raise studio.StudioStopped

    model=lease=engine=reasoner=pilot=None
    model_port=relay_port=seed_path=None
    start=time.monotonic()
    with TemporaryDirectory(prefix='flash-voice-trial-',dir=studio.PRIVATE) as dirname:
        directory=Path(dirname)
        try:
            stage('prepare')
            if warm_args is not None:
                if owner_identity is None:
                    raise ValueError('flash-warm-lease-requires-owner-offline')
                lease=studio.acquire_model_lease(warm_args,directory/'model-state',stop)
                model=lease
                key=lease.key
                model_port=lease.port
            else:
                key=secrets.token_urlsafe(36)
                model_port=studio.ports(1)[0]
            env=studio.isolated_environment(key)
            python,child_env=studio.python_executable(env)
            config=studio.model_configuration(directory/'model-state',model_port,6,4096,'vulkan')
            seed_result,seed_path = stage_public_seed(config,studio.PRIVATE,stop) if quick_seed and lease is None else ({'state':'warm-lease' if lease else 'standard-cold'},None)
            print('Public synthetic startup seed: '+seed_result['state'],flush=True)
            if stop.is_set():
                raise studio.StudioStopped
            cfg=directory/'model.json'
            cfg.write_text(json.dumps(config),encoding='utf8')
            print('Preparing experimental private Offline voice. No connected provider configuration is loaded.' if owner_identity else 'Preparing the local voice trial. The ordinary VANCE account is not loaded.',flush=True)
            stage('model')
            if lease is None:
                model=studio.start_process([python,'-m','imperium.pilot.cli','--config',str(cfg),'model-run','--supervised'],child_env,input_pipe=True)
            else:
                print('Using the explicitly selected verified warm local model lease.',flush=True)
            studio.wait_until(lambda:model_health(config,environment=env)['ready'],[model],stop,10 if lease else 180,'flash-trial-model-not-ready')
            stage('check')
            if lease is None:
                try:
                    probe=studio.probe_with_stop(synthetic_probe,config,key,stop,model,Cancellation())
                except Exception:
                    if stop.is_set():
                        raise studio.StudioStopped from None
                    raise
                print(f'Public canary cached tokens: {int(probe.get("cached_tokens") or 0)}',flush=True)
            else:
                studio.wait_until(lambda:model_slot_idle(config,environment=env),[model],stop,8,'flash-warm-model-idle-slot-unverified')
                print('Warm lease authenticated transport and idle slot verified; reused host canary proof.',flush=True)
            stage('audio')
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
            owner_mode=owner_identity is not None
            reasoner=_studio_reasoner(config['reasoning'],key,None,owner_local_review=owner_mode,owner_offline=owner_mode,crew_timezone=None)
            if owner_mode:
                from imperium.pilot.studio_owner import build_owner_pilot
                state,account=owner_identity
                store=Store(state/'pilot.sqlite3')
                pilot=build_owner_pilot({'state_directory':str(state)},store,reasoner,account,
                                        daily_model_calls=config['reasoning']['daily_call_limit'],allow_local_only=True,offline=True)
            else:
                store=Store(directory/'trial.sqlite3')
                account='trial-owner'
                store.register(account,'+13125550101','+13125550102','AC'+'1'*32,'America/Chicago')
                store.set_provisioned(account,verified=True)
                with store.db() as db:
                    db.execute("UPDATE accounts SET enabled=1 WHERE id='trial-owner'")
                # Default isolated instance deliberately offers conversation only.
                pilot=Pilot(store,reasoner=reasoner,sms_adapter=None,daily_model_calls=40,capabilities={})
                pilot.capabilities = {}
            if pilot.connector is not None or pilot.sms_adapter is not None or pilot.external_capabilities:
                raise RuntimeError('trial-external-capability')
            if owner_mode and (not pilot.owner_offline or not pilot.local_reminders_enabled):
                raise RuntimeError('flash-owner-offline-admission')
            preview=load_public_preview(studio.PRIVATE) if show_preview else None
            lab=TrialLab(pilot,account,port=0,lifetime=minutes*60,model=recognizer,speech_renderer=renderer,local_reviews=owner_mode,preview=preview,owner_offline=owner_mode)
            if lab.external_reviews or lab.local_reminders!=owner_mode:
                raise RuntimeError('trial-work-capability')
            with patch('requests.Session.send',side_effect=AssertionError('external network disabled in voice trial')),serve(lab.handle,'127.0.0.1',0,process_request=lab.request,close_timeout=.2) as server:
                relay_port=lab.port=server.socket.getsockname()[1]
                lab.origin=f'http://127.0.0.1:{relay_port}'
                thread=threading.Thread(target=server.serve_forever,daemon=True)
                thread.start()
                try:
                    url=f'{lab.origin}/#{lab.token}'
                    if progress is not None and not progress.handoff(url):
                        raise studio.StudioStopped
                    if url_file is not None:
                        url_file.write_text(url,encoding='ascii')
                    mode_text='Experimental private Offline voice: existing local context, no connected accounts or provider work.' if owner_mode else 'Experimental voice trial: no connected accounts or saved normal settings.'
                    print(f'Ready in {time.monotonic()-start:.1f}s. {mode_text} Closing or ending the session stops it.',flush=True)
                    if open_browser and progress is None:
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
            if lease is None:
                studio.stop_process(model,cooperative=True,timeout=12)
            else:
                if not lease.close():
                    raise RuntimeError('flash-warm-model-lease-reset-unverified')
                print('Verified warm lease retired and native slot reset; warm host not stopped.',flush=True)
            if seed_path is not None:
                seed_path.unlink(missing_ok=True)
            if model_port is not None and not studio.socket_closed(model_port):
                raise RuntimeError('trial-model-port-open')
            if relay_port is not None and not studio.socket_closed(relay_port):
                raise RuntimeError('trial-relay-port-open')
    print('Experimental Offline voice closed. Regular Solo/Offline launchers are unchanged.' if owner_identity else 'Experimental voice trial closed. No normal VANCE settings changed.',flush=True)


def main():
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('--minutes',type=int,default=15)
    parser.add_argument('--owner-config',type=Path,help='Explicit existing owner config for credential-free alternate Offline voice')
    parser.add_argument('--owner-account',help='Explicit existing enabled owner account')
    parser.add_argument('--prefer-warm-model',action='store_true',help='Owner Offline only: lease an already verified matching idle warm host, otherwise cold only if none held')
    parser.add_argument('--url-file',type=Path)
    parser.add_argument('--startup-url-file',type=Path,help='Headless test only: private preparation page URL')
    parser.add_argument('--no-browser',action='store_true')
    parser.add_argument('--quick-seed',action='store_true',help='Use the exact verified public startup canary cache if available')
    parser.add_argument('--preview-audio',action='store_true',help='Show the exact verified public native audio preview if available')
    args=parser.parse_args()
    if bool(args.owner_config)!=bool(args.owner_account) or (args.owner_account and not re.fullmatch(r'[A-Za-z0-9_-]{1,64}',args.owner_account)):
        parser.error('owner mode requires explicit matching config and existing account')
    if args.prefer_warm_model and not args.owner_config:
        parser.error('warm model preference requires explicit owner Offline mode')
    if not 1<=args.minutes<=30 or args.no_browser and args.url_file is None:
        parser.error('choose 1–30 minutes; no-browser requires a private URL file')
    if args.startup_url_file is not None and not args.no_browser:
        parser.error('startup-url-file requires no-browser')
    url_file=studio.private_file(args.url_file) if args.url_file is not None else None
    startup_file=studio.private_file(args.startup_url_file) if args.startup_url_file is not None else None
    if startup_file is not None and (startup_file == url_file or startup_file.exists()):
        parser.error('choose a distinct new preparation URL file')
    with ExitStack() as guards:
        lock=RuntimeLock(studio.STUDIO/'studio.lock')
        if not lock.claim():
            raise studio.StudioError('another-owned-studio-is-running')
        guards.callback(lock.close)
        owner_identity=None
        if args.owner_config:
            state=studio.read_owner_state(args.owner_config,args.owner_account)
            worker=RuntimeLock(state/'runtime/worker.lock')
            if not worker.claim():
                raise studio.StudioError('owner-dispatch-worker-is-active')
            guards.callback(worker.close)
            if state!=studio.read_owner_state(args.owner_config,args.owner_account):
                raise studio.StudioError('owner-state-changed')
            owner_identity=(state,args.owner_account)
        warm_args=None
        if args.prefer_warm_model:
            choice=SimpleNamespace(prefer_warm_model=True,warm_model=False,threads=6,context_size=4096,device='vulkan',minutes=args.minutes)
            studio.check_model_mode(choice)
            if choice.warm_model:
                warm_args=choice
        elif warm_host_active(studio.STUDIO/'warm-model'):
            raise studio.StudioError('warm-model-running')
        lifetime=WindowsLifetime()
        guards.callback(lifetime.close)
        with stop_event() as stop:
            progress = None
            if not args.no_browser or startup_file is not None:
                progress = StartupProgress(stop,variant="offline" if owner_identity else "trial")
                startup = guards.enter_context(progress.serve())
                if startup_file is not None:
                    with startup_file.open('x',encoding='ascii') as file:
                        file.write(startup)
                    guards.callback(startup_file.unlink,missing_ok=True)
                elif not webbrowser.open(startup,new=1,autoraise=True):
                    raise RuntimeError('trial-browser-unavailable')
            try:
                run(stop,minutes=args.minutes,url_file=url_file,open_browser=not args.no_browser,
                    quick_seed=args.quick_seed,show_preview=args.preview_audio,progress=progress,owner_identity=owner_identity,warm_args=warm_args)
            except studio.StudioStopped:
                if not stop.is_set():
                    raise
                print('Experimental voice trial preparation cancelled; local cleanup completed.',flush=True)

if __name__=='__main__':
    main()
