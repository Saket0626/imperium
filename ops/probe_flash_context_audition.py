"""Same public reference wording across three actual local voice engines.

A listener can assess work, correction and quiet companionship separately;
no ordinary scripted assistant replies, owner data, provider or hearing claim.
"""
from argparse import ArgumentParser
from contextlib import ExitStack
import json
from pathlib import Path
import sys
import wave

from imperium.pilot.lifecycle import stop_event
from imperium.pilot.model_runtime import WindowsLifetime
from imperium.pilot.pocket_voice_catalog import StockVoiceBank, installed_voices
from imperium.pilot.studio_warm_model import warm_host_active
from imperium.pilot.supervision import RuntimeLock
from probe_tontaube_flash_native import render, verify_assets
from probe_tontaube_native_admission import check, NAME
from probe_tontaube_matched_audition import description
from test_voice_studio_smooth_native import MeasuredPocket
import probe_pocket_smoothness as pocket
import run_shared_voice_studio as studio

CASES = {
    'work': "Looks like you'll be free on Thursday at 12 and 2:30. Do you want me to offer Joe both?",
    'correction': "Friday, not Thursday. I haven't sent anything. Let's check the new time first.",
    'quiet': "We can take a moment. There's no need to fill the silence.",
}


def run(output,stop):
    output.mkdir(parents=True,exist_ok=False)
    report={'complete':False,'spend':0,'physical_hearing':False,'owner_audio':False,'provider_calls':0,'cases':CASES,'rows':[],'native_close':{}}
    engine=None
    try:
        source,weights=verify_assets(studio.PRIVATE/'tontaube-flash-pinned-20261202')
        dll=check(studio.PRIVATE/'tontaube-public-assets-20261202')
        sys.path.insert(0,str(source))
        from flash.cpu import engine as native
        from flash.common import build
        assert build.library_name(*build.engine_units())==NAME
        native.engine_library=lambda:dll
        engine=native.Engine(threads=4,cpus='none',weights=str(weights),sample_rate=24000,verbose=False)
        for case,text in CASES.items():
            if stop.is_set():
                raise RuntimeError('stopped')
            pcm,row=render(engine,text)
            path=output/f'{case}-marcus.wav'
            with wave.open(str(path),'wb') as clip:
                clip.setparams((1,2,24000,0,'NONE','not compressed'))
                clip.writeframes(pcm)
            report['rows'].append({'case':case,'voice':'marcus',**description(path),'first_appendable_ms':row['first_appendable_ms']})
        engine.close()
        engine=None
        report['flash_closed']=True
        with StockVoiceBank(installed_voices(studio.PRIVATE,studio.POCKET_VOICE)) as bank:
            bank_port=bank._server.server_port
            with pocket.native('float32-default',stop,report['native_close']) as port:
                renderer=MeasuredPocket(port,stock_bank=bank)
                for voice in ('pocket-george','pocket-alba'):
                    renderer.select_stock_voice(voice)
                    for case,text in CASES.items():
                        if stop.is_set():
                            raise RuntimeError('stopped')
                        raw=renderer.render(text,current=lambda:not stop.is_set())
                        row=renderer.rows[-1]
                        assert row['complete'] and row['text']==text and row['voice']==voice
                        path=output/f'{case}-{voice}.wav'
                        path.write_bytes(raw)
                        report['rows'].append({'case':case,'voice':voice,**description(path),'first_pcm_ms':row['first_pcm_ms']})
        report['bank_closed']=studio.socket_closed(bank_port)
        report['complete']=len(report['rows'])==9 and report['flash_closed'] and report['bank_closed'] and report['native_close'].get('port_closed') and report['native_close'].get('child_exited')
    finally:
        if engine is not None:
            engine.close()
        (output/'report.json').write_text(json.dumps(report,indent=2),encoding='utf8')
    assert report['complete']
    print(json.dumps({k:report[k] for k in ('complete','native_close','bank_closed','flash_closed')},indent=2))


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
