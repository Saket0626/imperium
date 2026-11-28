"""Build a private, offline blind comparison from the exact existing stock probe.

Only the previously recorded, pinned synthetic speech is admitted. No audio
capture, synthesis, user material, provider, network, or saved preference change.
"""

import argparse
import base64
from hashlib import sha256
import html
from io import BytesIO
import json
from pathlib import Path
from secrets import SystemRandom
import wave


REPORT_HASH = "f156c40a9a15201d97259fb2e1c67e0f6c47ce1b8432154535180e146186d849"
VOICES = ("pocket-george", "pocket-alba", "pocket-anna", "pocket-marius")
PHRASES = (
    ("An everyday greeting", "Good morning. I am here when you need me."),
    ("A calendar exchange", "You're free Thursday at twelve and two thirty. Should I offer Joe both?"),
    ("A little patience", "Of course. Take your time."),
)
LABELS = tuple("ABCD")

STYLE = """
:root{color-scheme:light;--paper:#f7f4ee;--ink:#252823;--sub:#595950;--line:#d9d4c8;--accent:#a44726}
*{box-sizing:border-box} body{margin:0;background:var(--paper);color:var(--ink);font:16px/1.5 system-ui,sans-serif}
main{max-width:980px;margin:auto;padding:38px clamp(16px,5vw,54px) 65px}.eyebrow{font-size:12px;font-weight:700;letter-spacing:.15em;color:var(--accent);text-transform:uppercase}
header{padding:18px 0 24px;border-bottom:1px solid var(--line)}h1{font-size:clamp(32px,5vw,50px);letter-spacing:-.045em;line-height:1.05;margin:10px 0 15px;font-weight:580}h2{font-size:22px;font-weight:600;letter-spacing:-.025em;margin:0}p{margin:0 0 12px}.sub{color:var(--sub);max-width:70ch}
.step{margin:24px 0 16px}.choices{display:flex;gap:8px;flex-wrap:wrap;margin:14px 0}.choices button{border:1px solid var(--line);background:transparent;color:var(--ink);padding:10px 15px;border-radius:6px;font:inherit;cursor:pointer;min-height:44px}.choices button[aria-pressed=true]{background:var(--ink);color:white;border-color:var(--ink)}button:focus-visible,input:focus-visible,select:focus-visible,a:focus-visible,summary:focus-visible,audio:focus-visible{outline:3px solid var(--accent);outline-offset:3px}
.scenario{background:#eee9df;border:1px solid var(--line);padding:12px 16px;border-radius:6px;margin:0 0 20px}.scenario summary{cursor:pointer;color:var(--sub);font-size:14px;min-height:28px}.scenario p{margin:7px 0 0}
.grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px}.card{border:1px solid var(--line);background:#fffcf6;border-radius:8px;padding:19px;min-width:0}.cardhead{display:flex;align-items:center;justify-content:space-between;gap:8px;margin-bottom:12px}.letter{display:inline-grid;place-items:center;width:34px;height:34px;border-radius:50%;background:#eee9df;color:var(--ink);font-weight:700}.cardhead h3{margin:0;font-size:18px;font-weight:600;display:flex;align-items:center;gap:10px}.favorite{white-space:nowrap;font-size:14px;color:var(--sub);display:flex;align-items:center;gap:5px;cursor:pointer;min-height:40px}.favorite input{accent-color:var(--accent);width:17px;height:17px}audio{width:100%;min-width:0;height:48px;margin:8px 0 5px}.take{display:flex;gap:7px;align-items:center;flex-wrap:wrap}.take button{font:inherit;font-size:13px;padding:7px 12px;min-height:38px;border:1px solid var(--line);background:transparent;color:var(--ink);border-radius:5px;cursor:pointer}.take button[aria-pressed=true]{border-color:var(--accent);color:var(--accent);font-weight:630}.heard{font-size:12px;color:var(--sub)}.ratings{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:9px;margin-top:14px}.ratings label{font-size:13px;font-weight:600}.ratings select{width:100%;font:inherit;font-size:14px;border:1px solid var(--line);background:#fff;color:var(--ink);border-radius:5px;padding:8px 6px;margin-top:4px;min-height:38px}
.finish{margin-top:24px;border-top:1px solid var(--line);padding-top:20px}.self{display:flex;align-items:flex-start;gap:10px;color:var(--sub);margin:14px 0}.self input{width:18px;height:18px;accent-color:var(--accent);flex-shrink:0}.actions{display:flex;flex-wrap:wrap;gap:10px;align-items:center;margin:15px 0}.primary,.secondary{font:inherit;padding:11px 16px;border-radius:6px;min-height:44px;font-weight:600;cursor:pointer}.primary{background:var(--ink);color:white;border:1px solid var(--ink)}.secondary{background:transparent;color:var(--ink);border:1px solid var(--line)}.reveal{font-size:14px;color:var(--accent);text-decoration:underline;text-underline-offset:3px;padding:10px 2px}.note{font-size:13px;color:var(--sub);margin-top:12px}.status{font-size:14px;color:var(--sub);min-height:24px}.attribution{border-top:1px solid var(--line);margin-top:30px;padding-top:13px;color:var(--sub);font-size:12px;line-height:1.5}
@media(max-width:630px){main{padding-top:16px}.grid{grid-template-columns:1fr}.card{padding:15px}.choices button{flex:1;text-align:center;padding:9px 7px;font-size:14px}.actions>*{width:100%;text-align:center}}@media(prefers-reduced-motion:reduce){*{scroll-behavior:auto!important}}
"""

SCRIPT = """
const payload=JSON.parse(document.getElementById('clips').textContent);
const labels=['A','B','C','D'],scenarios=payload.scenarios;
const q=id=>document.getElementById(id);
let scenario=0,takes={A:0,B:0,C:0,D:0};const completed=new Set(),playing=new Map();
function stopAll(except=null){for(const id of labels){const a=q('audio-'+id);if(a!==except){playing.delete(id);a.pause();a.currentTime=0;}}}
function update(id){const a=q('audio-'+id);playing.delete(id);a.pause();a.src=payload.audio[id][scenario][takes[id]];a.load();for(const t of [0,1])q('take-'+id+'-'+t).setAttribute('aria-pressed',String(t===takes[id]));q('heard-'+id).textContent=completed.has(id+':'+scenario+':'+takes[id])?'Playback ended':'Not yet ended';}
function changeScenario(index){stopAll();scenario=index;q('scenario-text').textContent=scenarios[index][1];q('scenario-script').open=false;for(const k of [0,1,2])q('scenario-'+k).setAttribute('aria-pressed',String(index===k));for(const id of labels){takes[id]=0;update(id);}q('status').textContent='';}
for(const id of labels){const a=q('audio-'+id);a.addEventListener('play',()=>{const src=payload.audio[id][scenario][takes[id]];if(a.currentSrc!==src){a.pause();return;}stopAll(a);playing.set(id,{scenario,take:takes[id],src});});a.addEventListener('ended',()=>{const p=playing.get(id);playing.delete(id);if(!p||!a.ended||p.scenario!==scenario||p.take!==takes[id]||p.src!==a.currentSrc)return;completed.add(id+':'+scenario+':'+takes[id]);q('heard-'+id).textContent='Playback ended';});for(const t of [0,1])q('take-'+id+'-'+t).addEventListener('click',()=>{stopAll();takes[id]=t;update(id);});}
for(const i of [0,1,2])q('scenario-'+i).addEventListener('click',()=>changeScenario(i));
q('stop').addEventListener('click',()=>{stopAll();q('status').textContent='Playback stopped.';});
q('export').addEventListener('click',()=>{stopAll();const rows=labels.map(id=>({label:id,clarity:Number(q('clarity-'+id).value)||null,comfort:Number(q('comfort-'+id).value)||null}));const choice=document.querySelector('input[name="favorite"]:checked')?.value||null;const value={version:'vance-stock-voice-listening-v1',evidence:'self-reported anonymous optional ratings',self_reported_listening:q('self').checked,choice,ratings:rows,completed_playback:[...completed].sort()};const url=URL.createObjectURL(new Blob([JSON.stringify(value,null,2)+'\\n'],{type:'application/json'}));const a=document.createElement('a');a.href=url;a.download='vance-voice-ratings.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);q('status').textContent='Ratings prepared for download. Nothing was uploaded.';});
document.addEventListener('visibilitychange',()=>{if(document.hidden)stopAll();});window.addEventListener('pagehide',()=>stopAll());
changeScenario(0);
"""


def verified(source: Path):
    report_raw = (source / "report.json").read_bytes()
    if sha256(report_raw).hexdigest() != REPORT_HASH:
        raise ValueError("unknown-stock-probe-report")
    report = json.loads(report_raw)
    rows = {}
    for row in report["rows"]:
        voice, phrase, repeat = row["voice"], row["phrase"], row["repeat"]
        key = voice, phrase, repeat
        if key in rows or voice not in VOICES or phrase not in range(3) or repeat not in range(2):
            raise ValueError("wrong-stock-probe-coverage")
        name = f"{voice}-{phrase}-{repeat}.wav"
        path = source / name
        if row["file"] != name or not 44 < path.stat().st_size < 1_000_000:
            raise ValueError("wrong-stock-probe-file")
        raw = path.read_bytes()
        with wave.open(BytesIO(raw), "rb") as wav:
            if (wav.getnchannels(), wav.getsampwidth(), wav.getframerate(), wav.getcomptype()) != (1, 2, 24000, "NONE"):
                raise ValueError("wrong-stock-probe-format")
            if wav.getnframes() != row["frames"] or sha256(wav.readframes(row["frames"])).hexdigest() != row["pcm_sha256"]:
                raise ValueError("wrong-stock-probe-pcm")
        # Canonical stock probe WAV has precisely a 44-byte header, followed by
        # the matched PCM. Don't package trailing metadata or unrelated bytes.
        if len(raw) != 44 + row["frames"] * 2 or raw[:4] != b"RIFF" or raw[36:40] != b"data":
            raise ValueError("wrong-stock-probe-container")
        rows[key] = "data:audio/wav;base64," + base64.b64encode(raw).decode("ascii")
    if set(rows) != {(v, p, r) for v in VOICES for p in range(3) for r in range(2)}:
        raise ValueError("wrong-stock-probe-coverage")
    return rows


def build(source: Path, output: Path, *, order=None):
    clips = verified(source)
    randomized = order is None
    order = list(VOICES if randomized else order)
    if sorted(order) != sorted(VOICES):
        raise ValueError("invalid-voice-assignment")
    if randomized:
        SystemRandom().shuffle(order)
    payload = {"scenarios": PHRASES, "audio": {
        label: [[clips[(voice, phrase, rep)] for rep in range(2)] for phrase in range(3)]
        for label, voice in zip(LABELS, order, strict=True)
    }}
    assignment = dict(zip(LABELS, order, strict=True))
    options = '<option value="">Skip</option>' + ''.join(f'<option value="{n}">{n}</option>' for n in range(1, 6))
    cards = ''.join(f'''<article class="card"><div class="cardhead"><h3><span class="letter">{label}</span> Voice {label}</h3><label class="favorite"><input type="radio" name="favorite" value="{label}"> Favorite</label></div>
<audio id="audio-{label}" aria-label="Voice {label} sample" controls preload="none"></audio><div class="take"><button id="take-{label}-0" type="button" aria-pressed="true">Take 1</button><button id="take-{label}-1" type="button" aria-pressed="false">Take 2</button><span id="heard-{label}" class="heard">Not yet completed</span></div><div class="ratings"><label for="clarity-{label}">Clarity<select id="clarity-{label}">{options}</select></label><label for="comfort-{label}">Comfort / fit<select id="comfort-{label}">{options}</select></label></div></article>''' for label in LABELS)
    buttons = ''.join(f'<button id="scenario-{i}" type="button" aria-pressed="{str(i == 0).lower()}">{html.escape(p[0])}</button>' for i, p in enumerate(PHRASES))
    digest = base64.b64encode(sha256(SCRIPT.encode()).digest()).decode()
    csp = f"default-src 'none'; script-src 'sha256-{digest}'; style-src 'unsafe-inline'; media-src data:; connect-src 'none'; base-uri 'none'; form-action 'none'"
    page = f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta http-equiv="Content-Security-Policy" content="{csp}"><title>VANCE · A listening check</title><style>{STYLE}</style></head><body><main>
<header><div class="eyebrow">VANCE · Voice study</div><h1>How should VANCE sound?</h1><p class="sub">Four actual local expressive voices. The same three short phrases, two takes each, with the voice names concealed until you choose. Focus on clarity, comfort, and how each would feel in conversation.</p></header>
<section class="step"><h2>01 · Choose a moment</h2><div class="choices" aria-label="Choose a scenario">{buttons}</div><details class="scenario" id="scenario-script"><summary>Show the expected words after listening</summary><p id="scenario-text"></p></details></section>
<section><h2>02 · Listen and compare</h2><p class="sub">Play the same moment across all four voices. Switch takes to check variation. Optionally rate each voice from 1 (poor) to 5 (excellent).</p><div class="grid">{cards}</div></section>
<section class="finish"><h2>03 · Make it yours</h2><p class="sub">Select a favorite above, if one stands out. You can stop or skip any audio. Nothing is saved or uploaded unless you explicitly download ratings.</p><label class="self"><input type="checkbox" id="self"> I personally listened to the samples I rated.</label><div class="actions"><button class="primary" id="export" type="button">Download optional ratings</button><button class="secondary" id="stop" type="button">Stop audio</button><a class="reveal" href="../voice-key.html" target="_blank" rel="noopener">Reveal voice names after choosing ↗</a></div><p id="status" role="status" class="status"></p><p class="note">This is a local synthetic playback comparison, not a live conversation, phone call, or clinical evaluation. Playback-completed indicators do not establish hearing.</p></section>
<footer class="attribution">Audio: Kyutai Labs public Pocket TTS English stock voices (CC-BY-4.0), synthesized by VANCE's pinned local renderer. No microphone, network or tracker.</footer></main>
<script id="clips" type="application/json">{json.dumps(payload, separators=(',', ':'), ensure_ascii=True).replace('<', chr(92)+'u003c')}</script><script>{SCRIPT}</script></body></html>'''
    key_rows = ''.join(f'<p><strong>Voice {label}</strong> · {html.escape(voice.removeprefix("pocket-").title())}</p>' for label, voice in assignment.items())
    key_page = f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'"><title>VANCE · Voice key</title><style>{STYLE}</style></head><body><main><header><div class="eyebrow">VANCE · Voice study</div><h1>Your voice key</h1><p class="sub">These names match the expressive voice choices in Studio. The comparison did not alter your saved settings.</p></header><section class="step">{key_rows}<p class="sub">Open VANCE Studio → Voice → Expressive voice, choose the voice you prefer, and select Use this voice.</p><p><a class="reveal" href="listener/index.html">Return to the listening study</a></p></section></main></body></html>'''
    listener = output / "listener"
    listener.mkdir(parents=True, exist_ok=False)
    (listener / "index.html").write_text(page, encoding="utf-8", newline="\n")
    (output / "voice-key.html").write_text(key_page, encoding="utf-8", newline="\n")
    (output / "private-key.json").write_text(json.dumps({"voice_assignment": assignment, "report_sha256": REPORT_HASH,
                                                       "synthetic_only": True}, indent=2) + "\n", encoding="utf-8")
    return {"clips": 24, "scenarios": 3, "voices": 4, "listener_sha256": sha256(page.encode()).hexdigest(),
            "synthetic_only": True, "human_ratings": 0, "spend": 0}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise SystemExit("choose a fresh comparison directory")
    print(json.dumps(build(args.source, args.output), indent=2))


if __name__ == "__main__":
    main()
