"""Private offline blinded stock-voice pacing comparison.

Actual pinned Pocket renders public synthetic inputs and exact fixed replies.
Both variants share identical PCM; the reply alone uses the same browser
playbackRate adjustment as current Studio. Scripted cue fixtures, not Hume,
live capture, vocal inference, real work or subjective ratings.
"""

from __future__ import annotations

import argparse
import base64
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import secrets
import threading
import time
import wave

from imperium.pilot.local_speech import PocketSpeech
from imperium.pilot.pocket_voice_catalog import StockVoiceBank, installed_voices, STOCK_VOICES
from imperium.pilot.voice_evaluation import CASES, delivery, input_effect
from imperium.pilot.supervision import RuntimeLock
from imperium.pilot.studio_warm_model import warm_host_active
from probe_sealed_dialogue_prefetch import serve_pocket
import run_shared_voice_studio as studio


VERSION = "vance-pocket-cue-listening-v1"
RATE = 24000
GAP_MS = 600
VOICE = "pocket-alba"
INPUT_VOICE = "pocket-george"
ADAPTED = ("quiet", "names", "noise", "literal-mismatch")
CONTROLS = ("hesitation", "explicit-speed", "uncertain-tool")
SELECTED = [next(item for item in CASES if item["id"] == name) for name in ADAPTED + CONTROLS]
SCORE_FIELDS = {
    "comfort": "Comfort",
    "listening": "Felt listened to",
    "patience": "Patience",
    "fit": "Conversational fit",
    "timing": "Delivery timing",
    "agency": "Freedom to pause or stop",
}

STYLE = """
:root{color-scheme:light;--paper:#f7f5ef;--ink:#282d2c;--muted:#6d746f;--line:#d9dcd3;--accent:#326b5d}
*{box-sizing:border-box}body{margin:0;background:var(--paper);color:var(--ink);font:16px/1.55 system-ui,sans-serif}
main{max-width:960px;margin:auto;padding:35px 24px 45px}.eyebrow{font-size:12px;letter-spacing:.14em;text-transform:uppercase;color:var(--accent);font-weight:700}
h1{font-size:clamp(25px,5vw,37px);letter-spacing:-.035em;line-height:1.18;margin:7px 0 12px}p{margin:8px 0 15px}
.sub,.note{color:var(--muted)}.note{font-size:13px}.progress{font-weight:650;margin-top:24px}
.pair{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px;margin-top:16px}
.card{border:1px solid var(--line);background:#fff;border-radius:10px;padding:20px;min-width:0}
h2,h3{margin:5px 0 12px;font-weight:650}h2{font-size:21px}h3{font-size:19px}
button,select{font:inherit;border:1px solid var(--line);border-radius:6px;padding:10px 12px;color:var(--ink);background:#fff;min-height:43px}
button{cursor:pointer}button:focus-visible,select:focus-visible,input:focus-visible{outline:3px solid var(--accent);outline-offset:2px}button:disabled,select:disabled{opacity:.55}
.play{width:100%;background:var(--ink);color:white;border-color:var(--ink);font-weight:650}.state{font-size:13px;color:var(--muted);min-height:24px}
.field{display:grid;grid-template-columns:minmax(0,1fr) minmax(94px,.72fr);gap:7px;align-items:center;margin:9px 0;font-size:14px}
.field select{min-width:0;width:100%;font-size:14px}.actions{display:flex;gap:10px;flex-wrap:wrap;margin:24px 0}.finish{border-top:1px solid var(--line);padding-top:20px}
.self{display:flex;align-items:flex-start;gap:8px}.self input{margin-top:6px;accent-color:var(--accent)}#status{min-height:24px;color:var(--accent)}
@media(max-width:650px){main{padding:22px 16px 35px}.pair{grid-template-columns:minmax(0,1fr)}.card{padding:15px}.actions button{flex:1}}
"""

SCRIPT = r"""
'use strict';
const data=JSON.parse(document.getElementById('data').textContent),el=id=>document.getElementById(id);
const scores={'comfort':'Comfort','listening':'Felt listened to','patience':'Patience','fit':'Conversational fit','timing':'Delivery timing','agency':'Freedom to pause or stop'};
const choices={'bad_adaptation':['Bad adaptation?','yes','no','unsure'],'work_supported':['Work supported honestly?','yes','no','uncertain']};
let index=0,active=null,epoch=0,timer=null;const played=new Set(),ratings=new Map();
const listener=Array.from(crypto.getRandomValues(new Uint8Array(12)),x=>x.toString(16).padStart(2,'0')).join('');
const player=el('player');
function stop(message='Playback stopped.'){
  ++epoch;clearTimeout(timer);timer=null;player.onended=player.onerror=null;player.pause();player.removeAttribute('src');player.load();
  if(active){const line=el('state-'+active.label);if(line)line.textContent=played.has(active.id)?'Playback completed.':message;}
  active=null;
}
function play(variant){
  stop();const pair=data.pairs[index],owned=++epoch;active=variant;
  const line=el('state-'+variant.label),live=()=>owned===epoch&&active===variant;
  const failure=()=>{if(live())stop('Audio unavailable. Try again.');};
  const complete=()=>{if(!live())return;played.add(variant.id);line.textContent='Playback completed.';active=null;player.onended=player.onerror=null;for(const f of document.querySelectorAll('[data-variant="'+variant.id+'"]'))f.disabled=false;};
  function stage(src,rate,ended){
    if(!live())return;player.src=src;player.playbackRate=rate;player.preservesPitch=true;
    player.onended=()=>{if(live())ended();};player.onerror=failure;
    try{Promise.resolve(player.play()).catch(failure);}catch{failure();}
  }
  line.textContent='Playing the question…';
  stage(pair.input,1,()=>{line.textContent='Between turns…';timer=setTimeout(()=>{timer=null;if(live()){line.textContent='Playing the response…';stage(pair.reply,variant.rate,complete);}},data.gap_ms);});
}
function render(){
  stop();const pair=data.pairs[index];el('pair').replaceChildren();el('title').textContent=pair.title;
  el('task').textContent=pair.task;el('progress').textContent=(index+1)+' of '+data.pairs.length;
  el('back').disabled=index===0;el('next').disabled=index===data.pairs.length-1;
  for(const variant of pair.variants){
    const pane=document.createElement('section');pane.className='card';const title=document.createElement('h3');title.textContent='Version '+variant.label;
    const button=document.createElement('button');button.type='button';button.id='play-'+variant.label;button.className='play';button.textContent='Play conversation '+variant.label;button.onclick=()=>play(variant);
    const state=document.createElement('p');state.id='state-'+variant.label;state.className='state';state.setAttribute('role','status');state.textContent=played.has(variant.id)?'Playback completed.':'Listen to the full conversation before rating.';
    pane.append(title,button,state);const saved=ratings.get(variant.id)||{};
    function field(name,label,options){
      const row=document.createElement('label');row.className='field';row.textContent=label;
      const select=document.createElement('select');select.dataset.variant=variant.id;select.setAttribute('aria-label',variant.label+': '+label);
      for(const [value,text] of [['','Choose…'],...options]){const option=document.createElement('option');option.value=value;option.textContent=text;select.append(option);}
      select.value=saved[name]===undefined?'':String(saved[name]);select.disabled=!played.has(variant.id);
      select.onchange=()=>{if(!played.has(variant.id))return;const current=ratings.get(variant.id)||{};current[name]=name in scores?(select.value?Number(select.value):undefined):(select.value||undefined);ratings.set(variant.id,current);};
      row.append(select);pane.append(row);
    }
    for(const [name,label] of Object.entries(scores))field(name,label,[[1,'1 · poor'],[2,'2'],[3,'3'],[4,'4'],[5,'5 · good']]);
    for(const [name,[label,...options]] of Object.entries(choices))field(name,label,options.map(x=>[x,x]));
    el('pair').append(pane);
  }
}
function completed(){
  const output=[];
  for(const pair of data.pairs){
    const rows=pair.variants.map(v=>({clip_id:v.id,playback_ended:played.has(v.id),...ratings.get(v.id)}));
    if(rows.every(r=>r.playback_ended&&Object.keys(scores).every(k=>Number.isInteger(r[k])&&r[k]>=1&&r[k]<=5)&&Object.entries(choices).every(([k,[,...allowed]])=>allowed.includes(r[k]))))output.push(...rows);
  }return output;
}
el('back').onclick=()=>{if(index>0){--index;render();}};
el('next').onclick=()=>{if(index<data.pairs.length-1){++index;render();}};
el('stop').onclick=()=>stop();
el('export').onclick=()=>{
  stop();const rows=completed();
  if(!el('self').checked){el('status').textContent='Confirm you listened yourself before exporting.';return;}
  if(!rows.length){el('status').textContent='Complete both versions of at least one conversation.';return;}
  const value={version:data.version,bundle_id:data.bundle_id,listener_id:listener,self_reported_listening:true,ratings:rows};
  const url=URL.createObjectURL(new Blob([JSON.stringify(value,null,2)],{type:'application/json'})),a=document.createElement('a');
  a.href=url;a.download='vance-pocket-cue-ratings.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
  el('status').textContent='Ratings prepared for download. Nothing was uploaded.';
};
document.addEventListener('visibilitychange',()=>{if(document.hidden)stop();});window.addEventListener('pagehide',()=>stop());
render();
"""


def read_wav(audio):
    with wave.open(BytesIO(audio), "rb") as source:
        if (source.getframerate(), source.getnchannels(), source.getsampwidth()) != (RATE, 1, 2):
            raise ValueError("stock-cue-audio-format")
        frames = source.getnframes()
        if not 0 < frames <= RATE * 20:
            raise ValueError("stock-cue-audio-bounds")
        pcm = source.readframes(frames)
    if len(pcm) != frames * 2 or not any(pcm):
        raise ValueError("stock-cue-audio-signal")
    return pcm


def wav(pcm):
    out = BytesIO()
    with wave.open(out, "wb") as source:
        source.setparams((1, 2, RATE, 0, "NONE", "not compressed"))
        source.writeframes(pcm)
    return out.getvalue()


def data_url(audio):
    return "data:audio/wav;base64," + base64.b64encode(audio).decode("ascii")


def case_audio(renderer, item, seed):
    renderer.select_stock_voice(INPUT_VOICE)
    chunks = []
    for part in item["parts"]:
        pcm = read_wav(renderer.render(part["text"], current=lambda: True))
        chunks.extend((pcm, bytes(part["break_after_ms"] * RATE // 1000 * 2)))
    source = wav(input_effect(b"".join(chunks), item["effect"], seed))
    renderer.select_stock_voice(VOICE)
    reply = renderer.render(item["reply"], current=lambda: True)
    read_wav(reply)
    return source, reply


def key_hash(value):
    return sha256(
        json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def build(output, pairs):
    """Render bounded self-contained listener and separate private key."""
    output.mkdir(parents=True, exist_ok=False)
    listener = output / "listener"
    listener.mkdir()
    bundle = secrets.token_hex(12)
    public = {"version": VERSION, "bundle_id": bundle, "gap_ms": GAP_MS, "pairs": []}
    key_rows = []
    adapted_labels = ["A", "A", "B", "B"]
    control_labels = ["A", "B", secrets.choice(("A", "B"))]
    secrets.SystemRandom().shuffle(adapted_labels)
    secrets.SystemRandom().shuffle(control_labels)
    label_by_case = dict(zip(ADAPTED, adapted_labels)) | dict(zip(CONTROLS, control_labels))
    if tuple(row["item"]["id"] for row in pairs) != ADAPTED + CONTROLS:
        raise ValueError("stock-cue-case-set")
    for number, row in enumerate(pairs):
        item, setting = row["item"], row["setting"]
        source, reply = row["source"], row["reply"]
        if item["reply"] != item["contract"]["reply"] or item["contract"]["external_writes"] != 0:
            raise ValueError("stock-cue-contract")
        expected = 0.9 if item["id"] in ADAPTED else 1.0
        if setting.get("speed_factor") != expected or setting.get("extra_silence_ms") not in (0, 200):
            raise ValueError("unexpected-fixture-cadence")
        source_pcm, reply_pcm = read_wav(source), read_wav(reply)
        pair_id = secrets.token_hex(12)
        variants = []
        for label in ("A", "B"):
            is_fixture = label == label_by_case[item["id"]]
            clip_id = secrets.token_hex(12)
            rate = expected if is_fixture else 1.0
            variants.append({"id": clip_id, "label": label, "rate": rate})
            key_rows.append(
                {
                    "id": clip_id,
                    "pair": pair_id,
                    "case": item["id"],
                    "label": label,
                    "condition": "fixture-analysis" if is_fixture else "neutral",
                    "rate": rate,
                    "voice": VOICE,
                    "input_voice": INPUT_VOICE,
                    "cue_pool": item["fixture"],
                    "fixture_extra_endpoint_ms": setting["extra_silence_ms"],
                    "authored_gap_ms": GAP_MS,
                    "contract": item["contract"],
                    "contract_sha256": key_hash(item["contract"]),
                    "exact_reply": item["reply"],
                    "source_wav_sha256": sha256(source).hexdigest(),
                    "reply_wav_sha256": sha256(reply).hexdigest(),
                    "source_pcm_sha256": sha256(source_pcm).hexdigest(),
                    "reply_pcm_sha256": sha256(reply_pcm).hexdigest(),
                    "source_samples": len(source_pcm) // 2,
                    "reply_samples": len(reply_pcm) // 2,
                    "scheduled_reply_duration_ms": len(reply_pcm) / 2 / RATE * 1000 / rate,
                }
            )
        public["pairs"].append(
            {
                "id": pair_id,
                "title": f"Conversation {number + 1}",
                "task": item["task"],
                "input": data_url(source),
                "reply": data_url(reply),
                "variants": variants,
            }
        )
    safe = (
        json.dumps(public, ensure_ascii=True, separators=(",", ":"))
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("&", "\\u0026")
    )
    script_hash = base64.b64encode(sha256(SCRIPT.encode()).digest()).decode()
    page = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'sha256-{script_hash}'; media-src data:; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'"><title>VANCE · Quiet listening study</title><style>{STYLE}</style></head>
<body><main><div class="eyebrow">VANCE · Voice study</div><h1>How does the conversation feel?</h1>
<p class="sub">Listen to each pair and decide which delivery feels comfortable and natural. The question and reply are identical in both versions; some pairs may sound identical. You can stop or skip at any time.</p>
<p class="note">These are synthetic local voices and authored conversations with a fixed pause. No actual message, calendar operation, live emotion analysis, microphone, or upload. Ratings are optional and stay in this page unless you download them.</p>
<p id="progress" class="progress"></p><h2 id="title"></h2><p id="task"></p><div id="pair" class="pair"></div>
<audio id="player" hidden preload="none"></audio><div class="actions"><button id="back" type="button">Previous</button><button id="next" type="button">Next / skip</button><button id="stop" type="button">Stop playback</button></div>
<section class="finish"><label class="self"><input id="self" type="checkbox">I listened myself to every conversation I rated.</label><div class="actions"><button id="export" type="button">Download completed ratings</button></div><p id="status" role="status"></p>
<p class="note">Judge whether work is supported honestly, including clarification, review or uncertainty. Timing refers to the delivery you heard in this fixed-gap clip, not inference or tool latency. The pairs test pacing, not a benefit from live Hume; synthetic pronunciation does not establish real accent or language quality.</p></section></main>
<script id="data" type="application/json">{safe}</script><script>{SCRIPT}</script></body></html>"""
    (listener / "index.html").write_bytes(page.encode())
    key = {
        "version": VERSION,
        "bundle_id": bundle,
        "listener_sha256": sha256(page.encode()).hexdigest(),
        "human_ratings": 0,
        "external_writes": 0,
        "provider_calls": 0,
        "model_calls": 0,
        "clips": key_rows,
        "pacing_only": True,
        "actual_studio_endpoint_timing": False,
    }
    (output / "private-key.json").write_text(json.dumps(key, ensure_ascii=False, indent=2), encoding="utf-8")
    return {
        "pairs": len(pairs),
        "clips": len(key_rows),
        "rate_adjusted_pairs": len(ADAPTED),
        "unchanged_controls": len(CONTROLS),
        "human_ratings": 0,
        "listener_sha256": key["listener_sha256"],
    }


def native(output):
    # Derive the existing scripted fixture adjustment before starting the
    # owned native renderer. No cue claims are inferred from these clips.
    settings = {item["id"]: delivery(item)[0] for item in SELECTED}
    stop = threading.Event()
    assets = installed_voices(studio.PRIVATE, studio.POCKET_VOICE, current=lambda: not stop.is_set())
    if set(assets) != set(STOCK_VOICES):
        raise RuntimeError("pinned-stock-assets-missing")
    pairs = []
    with StockVoiceBank(assets) as bank:
        bank_port = bank._server.server_port
        with serve_pocket(stop) as port:
            renderer = PocketSpeech(port, stock_bank=bank)
            for i, item in enumerate(SELECTED):
                start = time.monotonic()
                source, reply = case_audio(renderer, item, 173 + i)
                pairs.append(
                    {
                        "item": item,
                        "setting": settings[item["id"]],
                        "source": source,
                        "reply": reply,
                        "native_render_ms": (time.monotonic() - start) * 1000,
                    }
                )
        native_closed = studio.socket_closed(port)
        counts = bank.served_counts()
    bank_closed = studio.socket_closed(bank_port)
    if not native_closed or not bank_closed:
        raise RuntimeError("stock-cue-native-closure")
    report = build(output, pairs)
    report.update(
        native_renderer_closed=native_closed,
        bank_closed=bank_closed,
        bank_counts=counts,
        renderer="pinned-pocket-default-float32",
        scripted_cues=True,
        physical_listener=False,
        source_hashes={item["item"]["id"]: sha256(item["source"]).hexdigest() for item in pairs},
        reply_hashes={item["item"]["id"]: sha256(item["reply"]).hexdigest() for item in pairs},
    )
    (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    output = studio.private_file(args.out)
    if output.exists():
        raise SystemExit("choose a fresh output directory")
    lock = RuntimeLock(studio.STUDIO / "studio.lock")
    if not lock.claim():
        raise studio.StudioError("another-owned-studio-is-running")
    try:
        if warm_host_active(studio.STUDIO / "warm-model"):
            raise studio.StudioError("warm-model-running")
        native(output)
    finally:
        lock.close()
