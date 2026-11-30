"""Publish a standalone matched synthetic voice audition from a complete local report."""
from argparse import ArgumentParser
import base64
from hashlib import sha256
from html import escape
from io import BytesIO
import json
from math import sqrt
from pathlib import Path
import struct
import wave

from probe_flash_context_audition import CASES

LABELS={
    'work': ('A grounded work question','Scheduling reference', 'Illustrative timing fixture, not an actual Calendar action.'),
    'correction': ('When the details change','Correction', 'Listen for the difference between acknowledgement and an unsupported completion claim.'),
    'quiet': ('When someone needs space','Company', 'A short companion reference; does not infer anyone’s emotional state.'),
}
# Fixed blinded assignment in every context, not inferred user preference.
ORDER={'A':'pocket-alba','B':'marcus','C':'pocket-george'}
IDENTITY={'pocket-alba':'Pocket · Alba','marcus':'Tontaube Flash · Marcus','pocket-george':'Pocket · George'}
CSS='''
:root{color-scheme:dark;--bg:#111413;--ink:#f2f3ee;--sub:#a0aaa1;--line:#333b35;--accent:#b5cfb7;--panel:#1a201d}*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.5 system-ui,-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif}main{max-width:1100px;margin:auto;padding:42px 34px 84px}header{display:flex;justify-content:space-between;align-items:center;border-bottom:1px solid var(--line);padding-bottom:20px}.brand{font-weight:700;letter-spacing:.22em;font-size:14px}.tag,.eyebrow{letter-spacing:.13em;text-transform:uppercase;font-size:10px;color:var(--accent);font-weight:650}.hero{padding:48px 0 34px;border-bottom:1px solid var(--line)}h1{font-weight:520;font-size:clamp(40px,5.7vw,76px);line-height:1.02;letter-spacing:-.06em;margin:12px 0 24px}.hero p{max-width:690px;color:var(--sub);font-size:19px;margin:0 0 24px}.controls{display:flex;gap:10px;flex-wrap:wrap}.button{padding:11px 17px;border:1px solid #647268;border-radius:8px;color:var(--ink);background:#202821;cursor:pointer;font:600 13px system-ui;min-height:44px}.button.primary{background:var(--accent);color:#131a14;border-color:var(--accent)}.button:focus-visible,a:focus-visible,input:focus-visible{outline:2px solid var(--accent);outline-offset:3px}.context{padding:35px 0;border-bottom:1px solid var(--line)}.context-header{display:grid;grid-template-columns:1fr 1fr;gap:28px;align-items:end;margin-bottom:22px}.context h2{font-size:30px;font-weight:550;letter-spacing:-.04em;margin:6px 0}.context-header p{color:var(--sub);margin:0}.script{border-left:1px solid #738875;padding:0 0 0 14px;color:#dde5db;font-size:16px}.script small{display:block;color:var(--sub);font-size:12px;margin-top:7px}.cards{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px}.card{border:1px solid var(--line);background:var(--panel);border-radius:12px;padding:17px;min-width:0}.card-head{display:flex;justify-content:space-between;align-items:flex-start;gap:8px;margin-bottom:9px}.letter{font-size:34px;line-height:1.05;letter-spacing:-.06em;font-weight:500}.duration{font-size:12px;color:var(--sub)}.identity{color:var(--accent);font-size:12px;margin:3px 0 0;min-height:18px}.waveform{height:34px;display:flex;align-items:center;gap:2px;margin:14px 0}.waveform i{width:100%;height:var(--h);background:#788e7d;border-radius:1px;opacity:.78}.card audio{width:100%;height:40px;display:block}.direct{display:inline-block;color:#c2cdc0;font-size:12px;margin-top:12px;text-underline-offset:3px}.preference{margin-top:17px;display:flex;align-items:center;gap:9px;color:var(--sub);font-size:13px}.preference input{accent-color:var(--accent);width:17px;height:17px}.foot{color:var(--sub);font-size:12px;max-width:760px;padding-top:24px}#status{min-height:22px;color:var(--sub);font-size:13px;margin-top:12px}.summary{margin-top:15px;max-width:650px;display:grid;gap:7px}.summary[hidden]{display:none}.summary label{font-size:12px;color:var(--sub)}.summary textarea{resize:vertical;min-height:105px;background:#171c18;color:var(--ink);border:1px solid var(--line);border-radius:8px;padding:11px;width:100%;font:14px/1.45 system-ui}a{color:inherit} @media(max-width:720px){main{padding:24px 18px 50px}.context-header{grid-template-columns:1fr;gap:14px}.cards{grid-template-columns:1fr}.hero{padding:38px 0 28px}.context h2{font-size:26px}.hero p{font-size:16px}.card{padding:15px}.waveform{height:24px}} @media(prefers-reduced-motion:reduce){*{scroll-behavior:auto!important}}'''
JS=r'''const audios=[...document.querySelectorAll('audio')],status=document.querySelector('#status');audios.forEach(a=>{a.addEventListener('play',()=>{audios.forEach(b=>{if(b!==a)b.pause()});status.textContent='Playing '+a.dataset.label+' · '+a.dataset.context});a.addEventListener('error',()=>{status.textContent='Playback unavailable. Use the direct WAV link.'})});document.querySelector('#stop').addEventListener('click',()=>{audios.forEach(a=>{a.pause();a.currentTime=0});status.textContent='All samples stopped.'});const reveal=document.querySelector('#reveal');reveal.addEventListener('click',()=>{const shown=reveal.getAttribute('aria-pressed')==='true';reveal.setAttribute('aria-pressed',String(!shown));reveal.textContent=shown?'Reveal voice identities':'Hide voice identities';document.querySelectorAll('.identity').forEach(i=>i.textContent=shown?'Identity hidden':i.dataset.identity)});document.querySelectorAll('input[type=radio]').forEach(r=>r.addEventListener('change',()=>{status.textContent='Preference noted for this page only. No settings changed.'}));const box=document.querySelector('#summary-box'),field=document.querySelector('#working-summary');document.querySelector('#summarize').addEventListener('click',async()=>{const labels=[['work','Scheduling'],['correction','Correction'],['quiet','Company']];const chosen=labels.map(([k,label])=>label+': '+(document.querySelector('input[name=pref-'+k+']:checked')?.value||'Not selected'));field.value=['VANCE Voice Lab 02 preferences',...chosen,'Identities currently '+(reveal.getAttribute('aria-pressed')==='true'?'revealed':'hidden')+'.','No settings changed.'].join('\n');box.hidden=false;field.focus();field.select();try{await navigator.clipboard.writeText(field.value);status.textContent='Preference summary copied locally.'}catch{status.textContent='Summary selected. Copy it with your device’s usual command.'}});document.querySelector('#reset-prefs').addEventListener('click',()=>{document.querySelectorAll('input[type=radio]').forEach(r=>{r.checked=false});field.value='';box.hidden=true;status.textContent='Preferences cleared for this page. No settings changed.'});'''


def verify_wav(raw,row):
    if sha256(raw).hexdigest()!=row['wav_sha256']:
        raise ValueError('wav-hash-drift')
    with wave.open(BytesIO(raw),'rb') as wav:
        if (wav.getnchannels(),wav.getsampwidth(),wav.getframerate())!=(1,2,24000):
            raise ValueError('wav-format')
        pcm=wav.readframes(wav.getnframes())
    if sha256(pcm).hexdigest()!=row['pcm_sha256'] or abs(len(pcm)/48000-row['audio_seconds'])>1e-8:
        raise ValueError('pcm-or-duration-drift')
    samples=[v[0] for v in struct.iter_unpack('<h',pcm)]
    size=max(1,len(samples)//40)
    values=[sqrt(sum(x*x for x in samples[i:i+size])/len(samples[i:i+size])) for i in range(0,len(samples),size)][:40]
    peak=max(values)
    if peak<1:
        raise ValueError('silent-wav')
    return ''.join(f'<i style="--h:{max(8,round(v/peak*100))}%"></i>' for v in values)


def publish(source,output):
    proof=json.loads((source/'report.json').read_text(encoding='utf8'))
    if proof.get('complete') is not True or proof['cases']!=CASES or len(proof['rows'])!=9 or proof.get('owner_audio') is not False:
        raise ValueError('invalid-source-proof')
    rows={(row['case'],row['voice']):row for row in proof['rows']}
    if set(rows)!={(case,voice) for case in CASES for voice in ORDER.values()}:
        raise ValueError('incomplete-matched-grid')
    output.mkdir(parents=True,exist_ok=False)
    (output/'audio').mkdir()
    sections=[]
    for num,(case,text) in enumerate(CASES.items(),1):
        title,short,detail=LABELS[case]
        cards=[]
        for label,voice in ORDER.items():
            row=rows[case,voice]
            file=source/row['file']
            if not file.resolve().is_relative_to(source.resolve()):
                raise ValueError('source-file-escape')
            raw=file.read_bytes()
            waves=verify_wav(raw,row)
            name=f'{case}-{label}.wav'
            (output/'audio'/name).write_bytes(raw)
            encoded=base64.b64encode(raw).decode('ascii')
            cards.append(f'''<article class="card"><div class="card-head"><div><div class="eyebrow">Blind sample</div><div class="letter">{label}</div><p class="identity" data-identity="{escape(IDENTITY[voice])}">Identity hidden</p></div><span class="duration">{row['audio_seconds']:.1f}s</span></div><div class="waveform" aria-hidden="true">{waves}</div><audio controls preload="metadata" aria-label="{escape(short)} sample {label}" data-label="{label}" data-context="{escape(short)}" src="data:audio/wav;base64,{encoded}"></audio><a class="direct" href="audio/{name}" target="_blank" rel="noopener">Open WAV directly ↗</a><label class="preference"><input type="radio" name="pref-{case}" value="{label}">Prefer this sample</label></article>''')
        sections.append(f'''<section class="context" id="{case}"><div class="context-header"><div><div class="eyebrow">0{num} / {escape(short)}</div><h2>{escape(title)}</h2><p>{escape(detail)}</p></div><div class="script">“{escape(text)}”<small>Exact reference text · same for A, B and C</small></div></div><div class="cards">{''.join(cards)}</div></section>''')
    page=f'''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>VANCE — Voice Lab 02</title><style>{CSS}</style><body><main><header><span class="brand">VANCE / VOICE LAB</span><span class="tag">02 · LOCAL AUDITION</span></header><div class="hero"><div class="eyebrow">Same words. Different delivery.</div><h1>Which voice feels<br>right to you?</h1><p>Listen to three real local voices across work, corrections and quiet company. Each set uses identical reference wording. The identities are initially hidden; preferences here do not change your saved voice.</p><div class="controls"><button id="reveal" class="button primary" aria-pressed="false">Reveal voice identities</button><button id="stop" class="button">Stop all</button><button id="summarize" class="button">Copy my preferences</button><button id="reset-prefs" class="button">Reset choices</button></div><div id="summary-box" class="summary" hidden><label for="working-summary">Local preference summary (copy or select)</label><textarea id="working-summary" readonly></textarea></div><div id="status" role="status" aria-live="polite">Start with any sample. Direct WAV links are available if the embedded player is silent.</div></div>{''.join(sections)}<footer class="foot">Actual 24 kHz local synthetic samples. No real personal audio, external work, carrier calls, or spending. Playback in the browser does not establish physical hearing. This is a listening comparison; the alternate candidate is not installed or selected as your default.</footer></main><script>{JS}</script></body></html>'''
    target=output/'VANCE — Voice Lab 02.html'
    target.write_text(page,encoding='utf8')
    return target


if __name__=='__main__':
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('--source',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    print(publish(args.source.resolve(),args.output.resolve()))
