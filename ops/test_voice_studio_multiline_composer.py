"""Authenticated Chromium multiline text interaction; no live provider or audio."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from test_voice_studio_first_turn import journal, room, setup
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser


DESKTOP = 'First idea: a quiet weekend.\nSecond idea: a walk in the park.'
MOBILE = 'I prefer an early start.\nLeave room for a break.'
REPLY = 'We can keep the morning simple.\nA break can fit naturally.'


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    result = {'evidence': 'actual authenticated Chrome and CDP keyboard; scripted reasoning; no live provider/audio', 'stages': []}
    with TemporaryDirectory(prefix='vance-multiline-fixture-') as folder:
        store, model, pilot = setup(Path(folder))
        model.plan = {'reply': REPLY, 'action': None}
        try:
            with (patch('requests.Session.send', side_effect=AssertionError('unexpected provider HTTP')) as outbound,
                  browser(chrome, output, profile_prefix='vance-multiline-chrome-') as (rpc, js, click, screenshot),
                  room(pilot, lifetime=180) as lab):
                rpc('Page.navigate', url=f'{lab.origin}/#{lab.token}')
                until(lambda: js("document.getElementById('studio-header-state')?.textContent==='Private local session'"), seconds=20)
                if js("!document.getElementById('studio-onboarding').hidden"):
                    click('#setup-skip')
                js("document.getElementById('speak').checked=false;document.getElementById('speak').dispatchEvent(new Event('change'))")
                until(lambda: js("!document.getElementById('send').disabled"), seconds=15)
                baseline = journal(store)

                def enter(modifiers=0):
                    rpc('Input.dispatchKeyEvent', type='keyDown', key='Enter', code='Enter', text='\r', unmodifiedText='\r', modifiers=modifiers, windowsVirtualKeyCode=13, nativeVirtualKeyCode=13)
                    rpc('Input.dispatchKeyEvent', type='keyUp', key='Enter', code='Enter', modifiers=modifiers, windowsVirtualKeyCode=13, nativeVirtualKeyCode=13)

                def type_lines(text, modifiers):
                    first, second = text.split('\n')
                    rpc('Page.bringToFront')
                    js("document.getElementById('text').focus()")
                    assert js("document.activeElement.id==='text'&&document.hasFocus()")
                    rpc('Input.insertText', text=first)
                    enter(modifiers)
                    result['typed_prefix'] = js("document.getElementById('text').value")
                    assert result['typed_prefix'] == first + '\n', result
                    rpc('Input.insertText', text=second)
                    assert js("document.getElementById('text').value") == text

                type_lines(DESKTOP, 8)
                assert journal(store) == baseline and not model.calls
                assert js("document.getElementById('text').dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',isComposing:true,bubbles:true,cancelable:true}))")
                js("document.getElementById('send').disabled=true;document.getElementById('form').dispatchEvent(new Event('submit',{bubbles:true,cancelable:true}));document.getElementById('send').disabled=false")
                assert js("document.getElementById('text').value") == DESKTOP
                assert journal(store) == baseline and not model.calls
                screenshot('desktop-multiline-edit')
                enter()
                until(lambda: js(f"document.getElementById('thread').textContent.includes({json.dumps(REPLY)})"), seconds=20)
                assert len(model.calls) == 1 and model.calls[0]['history'][-1]['content'] == DESKTOP
                assert js("document.getElementById('text').value===''&&[...document.querySelectorAll('#thread .entry')].every(e=>getComputedStyle(e).whiteSpace==='pre-wrap')")
                assert js(f"document.getElementById('thread').textContent.includes({json.dumps(DESKTOP)})")
                screenshot('desktop-multiline-thread')
                result['stages'].append('desktop native Shift+Enter, IME protection, blocked submit preserves exact draft, Enter sends once and displays newlines')

                rpc('Emulation.setDeviceMetricsOverride', width=390, height=844, deviceScaleFactor=1, mobile=True)
                rpc('Emulation.setTouchEmulationEnabled', enabled=True, maxTouchPoints=5)
                until(lambda: js("innerWidth===390&&matchMedia('(pointer: coarse)').matches"))
                until(lambda: js("!document.getElementById('send').disabled"))
                type_lines(MOBILE, 0)
                assert len(model.calls) == 1
                # Temporarily inspect a long local-only draft, then restore the exact user turn.
                long = '\n'.join(f'Line {i}' for i in range(12))
                js(f"document.getElementById('text').value={json.dumps(long)};document.getElementById('text').dispatchEvent(new Event('input',{{bubbles:true}}))")
                bounds = js("(()=>{const t=document.getElementById('text'),s=document.getElementById('send'),r=t.getBoundingClientRect(),b=s.getBoundingClientRect();return {height:r.height,client:t.clientHeight,scroll:t.scrollHeight,right:r.right,buttonRight:b.right,viewport:innerWidth,buttonBottom:b.bottom,viewportHeight:innerHeight};})()")
                result['mobile_bounds'] = bounds
                assert 48 <= bounds['height'] <= 145 and bounds['scroll'] > bounds['client'] and bounds['right'] <= bounds['viewport'] and bounds['buttonRight'] <= bounds['viewport'] and bounds['buttonBottom'] <= bounds['viewportHeight'], bounds
                screenshot('mobile-bounded-draft')
                js(f"document.getElementById('text').value={json.dumps(MOBILE)};document.getElementById('text').dispatchEvent(new Event('input',{{bubbles:true}}))")
                click('#send')
                until(lambda: len(model.calls) == 2, seconds=20)
                until(lambda: js(f"document.getElementById('thread').textContent.includes({json.dumps(MOBILE)})"))
                assert model.calls[1]['history'][-1]['content'] == MOBILE
                assert journal(store)['tasks'] == baseline['tasks'] and journal(store)['provider_usage'] == 0
                screenshot('mobile-multiline-thread')
                result['stages'].append('mobile coarse pointer native Return, bounded multiline draft, explicit Send, no task/provider effect')
                click('#leave')
                until(lambda: js("document.getElementById('studio-header-state').textContent==='Session ended'"))
                assert js("document.getElementById('text').value===''&&document.getElementById('thread').childElementCount===0")
                outbound.assert_not_called()
                result.update(passed=True, model_calls=len(model.calls), provider_requests=0)
        finally:
            pilot.close()
            (output / 'report.json').write_text(json.dumps(result, indent=2), encoding='utf-8')
    print(json.dumps(result), flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--chrome', type=Path, default=Path(r'C:\Program Files\Google\Chrome\Application\chrome.exe'))
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    run(args.chrome, args.output)
