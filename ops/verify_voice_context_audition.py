"""Verify actual standalone local matched audition browser controls and WAV fallbacks."""
from argparse import ArgumentParser
import json
from pathlib import Path
from urllib.parse import urlsplit
import wave

from test_voice_studio_workflow import browser
from test_voice_studio_ui import until


def run(page,output,chrome):
    output.mkdir(parents=True,exist_ok=False)
    report={'complete':False,'physical_hearing':False,'spend':0,'stages':[]}
    try:
        with browser(chrome,output,profile_prefix='vance-context-audition-chrome-') as (rpc,js,click,screenshot):
            aud='document.querySelectorAll("audio")'
            # Never alter the owner's system clipboard during an automated fixture.
            rpc('Page.addScriptToEvaluateOnNewDocument',source="Object.defineProperty(navigator,'clipboard',{value:{writeText:async()=>{throw Error('fixture clipboard blocked')}}})")
            rpc('Page.navigate',url=page.as_uri())
            until(lambda:js(f"document.readyState==='complete'&&{aud}.length===9&&Array.from({aud}).every(a=>a.readyState>=2&&Number.isFinite(a.duration))"),seconds=20)
            assert js('performance.getEntriesByType("resource").every(r=>!/^https?:/i.test(r.name))')
            duration=js(f'Array.from({aud}).map(a=>a.duration)')
            hrefs=js('Array.from(document.querySelectorAll(".direct")).map(a=>a.href)')
            assert len(hrefs)==9 and all(urlsplit(href).scheme=='file' for href in hrefs)
            names=[f'{case}-{label}.wav' for case in ('work','correction','quiet') for label in 'ABC']
            for i,name in enumerate(names):
                with wave.open(str(page.parent/'audio'/name),'rb') as file:
                    assert abs(duration[i]-file.getnframes()/file.getframerate())<.03
            screenshot('desktop-audition')
            report['stages'].append('nine-embedded-actual-wavs')
            for i in (0,4):
                rpc('Runtime.evaluate',expression=f'{aud}[{i}].play()',userGesture=True,returnByValue=True)
                until(lambda:js(f'!{aud}[{i}].paused&&{aud}[{i}].currentTime>.05'),seconds=8)
            assert js(f'{aud}[0].paused&&!{aud}[4].paused')
            click('#stop')
            until(lambda:js(f'Array.from({aud}).every(a=>a.paused&&a.currentTime===0)'),seconds=5)
            click('#reveal')
            assert js("document.querySelector('#reveal').getAttribute('aria-pressed')==='true'&&Array.from(document.querySelectorAll('.identity')).every(e=>e.textContent!=='Identity hidden')")
            click('#reveal')
            assert js("Array.from(document.querySelectorAll('.identity')).every(e=>e.textContent==='Identity hidden')")
            js("document.querySelector('input[name=pref-quiet][value=B]').click();true")
            assert js("document.querySelector('input[name=pref-quiet][value=B]').checked&&document.querySelector('#status').textContent.includes('No settings changed')")
            click('#summarize')
            until(lambda:js("!document.querySelector('#summary-box').hidden&&document.querySelector('#working-summary').value.includes('Company: B')&&document.querySelector('#working-summary').value.includes('Scheduling: Not selected')"),seconds=5)
            click('#reset-prefs')
            assert js("document.querySelector('#summary-box').hidden&&!document.querySelector('input[name=pref-quiet][value=B]').checked")
            report['stages'].append('exclusive-stop-reveal-preference-summary-reset')
            for width in (390,320):
                rpc('Emulation.setDeviceMetricsOverride',width=width,height=844,deviceScaleFactor=1,mobile=True)
                until(lambda:js('document.documentElement.scrollWidth<=innerWidth'),seconds=5)
                screenshot(f'mobile-{width}')
            report['stages'].append('mobile-390-320')
            rpc('Emulation.clearDeviceMetricsOverride')
            for href in hrefs:
                rpc('Page.navigate',url=href)
                until(lambda:js("(()=>{const a=document.querySelector('video,audio');return a&&Number.isFinite(a.duration)&&a.duration>0&&a.readyState>=2})()"),seconds=10)
            report['stages'].append('all-nine-direct-wav-fallbacks')
            report['durations']=duration
    finally:
        markers=[json.loads(p.read_text(encoding='utf8')) for p in output.glob('browser-ownership-*.json')]
        report['browser_closed']=len(markers)==1 and markers[0]['verified_closed'] and markers[0]['after']['active']==0 and markers[0]['root_wait']==0
        report['complete']=len(report['stages'])==4 and report['browser_closed']
        (output/'report.json').write_text(json.dumps(report,indent=2),encoding='utf8')
    assert report['complete']
    print(json.dumps(report,indent=2))

if __name__=='__main__':
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('--page',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--chrome',type=Path,default=Path(r'C:\Program Files\Google\Chrome\Application\chrome.exe'))
    args=parser.parse_args()
    run(args.page.resolve(),args.output.resolve(),args.chrome)
