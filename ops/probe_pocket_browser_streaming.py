"""Local A/B: complete Pocket WAV versus incremental PCM in actual Chromium.

Synthetic fixtures only, using the installed pinned loopback sidecar. This is
an isolated candidate for the Studio, not a change to its speech transport.
Measures render-thread media evidence, not physical hearing or intelligibility.
"""

from __future__ import annotations

import argparse
from contextlib import suppress
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from statistics import median
import threading
from urllib.parse import urlsplit

from probe_pocket_voice import pcm_chunks, serve
from run_shared_voice_studio import POCKET_CONFIG, POCKET_EXE, POCKET_VOICE
from test_voice_studio_workflow import browser

from imperium.pilot.local_speech import MAX_SECONDS, SAMPLE_RATE, PocketSpeech


FIXTURES = {
    "clock": "It's twelve o'clock in the afternoon.",
    "calendar": "You're free on Thursday at noon and two thirty. Would you like for me to offer Joe both?",
}
HTML = b"""<!DOCTYPE html><html lang="en"><meta charset="utf-8"><title>Pocket streaming candidate</title>
<button id="enable">Enable local playback</button><div role="status" id="status">Synthetic audio only.</div>
<script src="/probe.js" defer></script></html>"""

# Use one audio renderer for both modes: only the arrival and buffering differ.
# The queue is bounded; no sample is accepted after stop, and the worklet
# measures actual rendered signal instead of timing a JS play() call.
WORKLET = r"""class PCM extends AudioWorkletProcessor {
  constructor(){
    super();this.q=[];this.count=0;this.offset=0;this.prebuffer=2880;
    this.started=false;this.signal=false;this.eof=false;this.dead=false;
    this.under=0;this.stopFrames=0;this.stopSignal=0;this.stopAck=false;this.rejected=0;
    this.port.onmessage=({data})=>{
      if(data.type==='stop'){this.dead=true;this.q=[];this.count=0;this.offset=0;return;}
      if(this.dead){if(data.type==='pcm')this.rejected+=data.samples.length;return;}
      if(data.type==='eof'){this.eof=true;return;}
      if(data.type==='pcm'){
        if(this.count+data.samples.length>480000){this.dead=true;this.port.postMessage({type:'error',reason:'queue-capacity'});return;}
        const x=new Float32Array(data.samples.length);
        for(let i=0;i<x.length;i++)x[i]=data.samples[i]/32768;
        this.q.push(x);this.count+=x.length;
      }
    };
  }
  process(inputs,outputs){
    const out=outputs[0][0];out.fill(0);
    if(this.dead){
      if(!this.stopAck){this.stopAck=true;this.port.postMessage({type:'stopped',frame:currentFrame});}
      for(const s of out)if(s!==0)this.stopSignal++;
      this.stopFrames+=out.length;
      if(this.stopFrames>=sampleRate/4){this.port.postMessage({type:'settled',postStopSignalSamples:this.stopSignal,rejectedSamples:this.rejected});return false;}
      return true;
    }
    if(!this.started){if(this.count<this.prebuffer&&!this.eof)return true;this.started=true;}
    let o=0;
    while(o<out.length&&this.q.length){
      const a=this.q[0],n=Math.min(out.length-o,a.length-this.offset);
      out.set(a.subarray(this.offset,this.offset+n),o);o+=n;this.offset+=n;this.count-=n;
      if(this.offset===a.length){this.q.shift();this.offset=0;}
    }
    if(!this.signal){for(let i=0;i<o;i++)if(Math.abs(out[i])>=300/32768){this.signal=true;this.port.postMessage({type:'signal',frame:currentFrame+i});break;}}
    if(o<out.length&&!this.eof&&this.signal)this.under+=out.length-o;
    if(!this.count&&this.eof){this.port.postMessage({type:'finished',underrunSamples:this.under,signal:this.signal});return false;}
    return true;
  }
} registerProcessor('pcm-renderer',PCM);"""

SCRIPT = r"""let ctx=null;
document.getElementById('enable').onclick=async()=>{
  ctx=new AudioContext({sampleRate:24000});await ctx.audioWorklet.addModule('/pcm.js');await ctx.resume();
  document.getElementById('status').textContent='Ready';
};
window.runOne=async(mode,fixture,interrupt=false)=>{
  if(ctx?.state!=='running'||ctx.sampleRate!==24000)throw Error('audio context not running at 24 kHz');
  const start=performance.now(),startFrame=Math.round(ctx.currentTime*ctx.sampleRate),controller=new AbortController();
  const renderer=new AudioWorkletNode(ctx,'pcm-renderer',{numberOfInputs:0,numberOfOutputs:1,outputChannelCount:[1]});renderer.connect(ctx.destination);
  const result={mode,fixture,interrupt,sample_rate:ctx.sampleRate,first_pcm_ms:null,first_rendered_signal_ms:null,render_frame_signal_ms:null,stop_ack_ms:null,post_stop_signal_samples:null,rejected_late_samples:null,fetch_complete_at_stop:null,underrun_ms:null};
  let stopped=false,settle,fail,stopAt=null,reader=null,fetchComplete=false;
  const finished=new Promise((resolve,reject)=>{settle=resolve;fail=reject;});
  const timer=setTimeout(()=>{controller.abort();renderer.disconnect();fail(Error('render timeout'));},20000);
  renderer.port.onmessage=({data})=>{
    const now=performance.now();
    if(data.type==='signal'){
      result.first_rendered_signal_ms=now-start;
      result.render_frame_signal_ms=(data.frame-startFrame)*1000/ctx.sampleRate;
      if(interrupt)setTimeout(()=>{if(stopped)return;stopped=true;stopAt=performance.now();result.fetch_complete_at_stop=fetchComplete;controller.abort();renderer.port.postMessage({type:'stop'});
        // Deliberately emulate one late queued transport callback. Its sample
        // must be rejected by the retired render thread, not merely hidden.
        setTimeout(()=>{const late=new Int16Array(480);late.fill(1000);renderer.port.postMessage({type:'pcm',samples:late},[late.buffer]);},40);
      },120);
    }
    if(data.type==='stopped')result.stop_ack_ms=now-stopAt;
    if(data.type==='settled'){result.post_stop_signal_samples=data.postStopSignalSamples;result.rejected_late_samples=data.rejectedSamples;settle();}
    if(data.type==='finished'){result.underrun_ms=data.underrunSamples*1000/ctx.sampleRate;if(!data.signal)fail(Error('no rendered signal'));else settle();}
    if(data.type==='error')fail(Error(data.reason));
  };
  const push=(bytes)=>{
    if(stopped)return;
    if(bytes.byteLength%2)throw Error('unaligned PCM');
    if(bytes.byteLength===0)return;
    if(result.first_pcm_ms===null)result.first_pcm_ms=performance.now()-start;
    const samples=new Int16Array(bytes.buffer,bytes.byteOffset,bytes.byteLength/2);
    // Copy into a bounded transferable buffer. Never enqueue stale data after stop.
    const copied=samples.slice();renderer.port.postMessage({type:'pcm',samples:copied},[copied.buffer]);
  };
  const transfer=(async()=>{
    try{
      const r=await fetch(`/audio/${mode}/${fixture}`,{signal:controller.signal,cache:'no-store'});
      if(!r.ok)throw Error('renderer unavailable');
      if(mode==='buffered'){
        if(r.headers.get('Content-Type')!=='audio/wav')throw Error('unexpected WAV');
        const wav=new Uint8Array(await r.arrayBuffer());if(wav.byteLength<44)throw Error('truncated WAV');
        push(wav.subarray(44));
      }else{
        if(r.headers.get('Content-Type')!=='application/octet-stream')throw Error('unexpected PCM');
        reader=r.body.getReader();let carry=null;
        while(!stopped){const {done,value}=await reader.read();if(done)break;
          let b=value;if(carry!==null){b=new Uint8Array(value.length+1);b[0]=carry;b.set(value,1);carry=null;}
          if(b.length%2){carry=b.at(-1);b=b.subarray(0,b.length-1);}
          push(b);
        }
        if(!stopped&&carry!==null)throw Error('incomplete PCM');
      }
      if(!stopped){fetchComplete=true;renderer.port.postMessage({type:'eof'});}
    }catch(error){if(!stopped)fail(error);}
  })();
  try{await finished;return result;}finally{clearTimeout(timer);controller.abort();if(reader)await reader.cancel().catch(()=>{});await transfer;renderer.disconnect();}
};"""


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def handle(self):
        # Chromium aborts its connection on playback interruption and exits
        # its disposable profile at the end. These are expected peer closes.
        with suppress(ConnectionResetError, BrokenPipeError):
            super().handle()

    def log_message(self, *_):
        pass

    def do_GET(self):
        route = urlsplit(self.path).path
        assets = {
            "/": ("text/html; charset=utf-8", HTML),
            "/probe.js": ("text/javascript; charset=utf-8", SCRIPT.encode()),
            "/pcm.js": ("text/javascript; charset=utf-8", WORKLET.encode()),
        }
        if route in assets:
            content_type, content = assets[route]
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(content)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(content)
            return
        parts = route.split("/")
        if len(parts) != 4 or parts[1] != "audio" or parts[3] not in FIXTURES:
            self.send_error(404)
            return
        text = FIXTURES[parts[3]]
        if parts[2] == "buffered":
            content = PocketSpeech(self.server.pocket_port).render(text, current=lambda: True)
            self.send_response(200)
            self.send_header("Content-Type", "audio/wav")
            self.send_header("Content-Length", str(len(content)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            with suppress(OSError):
                self.wfile.write(content)
            return
        if parts[2] != "streaming":
            self.send_error(404)
            return
        # Independent benchmark bridge. Production must retain session/range
        # grants and interrupt stale frames; this fixture has no user data.
        received = 0
        try:
            with pcm_chunks(self.server.pocket_port, text) as chunks:
                self.send_response(200)
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("Transfer-Encoding", "chunked")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                for chunk in chunks:
                    received += len(chunk)
                    if received > SAMPLE_RATE * 2 * MAX_SECONDS:
                        raise ValueError("fixture PCM too long")
                    self.wfile.write(f"{len(chunk):x}\r\n".encode() + chunk + b"\r\n")
                    self.wfile.flush()
                if received % 2:
                    raise ValueError("unaligned fixture PCM")
                self.wfile.write(b"0\r\n\r\n")
                self.wfile.flush()
        except (OSError, ValueError):
            # Client cancellation or bad/incomplete provider stream: never
            # simulate success by sending a clean end marker.
            self.close_connection = True


def summary(rows):
    report = {}

    def timing_stats(values):
        return {
            "median_ms": round(median(values), 1),
            "p95_ms": round(sorted(values)[(95 * len(values) + 99) // 100 - 1], 1),
        }

    for mode in ("buffered", "streaming"):
        for fixture in FIXTURES:
            samples = [
                r for r in rows if r["mode"] == mode and r["fixture"] == fixture and not r["interrupt"]
            ]
            if not samples:
                continue
            timings = [r["first_rendered_signal_ms"] for r in samples]
            report[f"{mode}/{fixture}"] = {
                "n": len(samples),
                **timing_stats(timings),
                "first_pcm": timing_stats([r["first_pcm_ms"] for r in samples]),
                "underrun_ms_max": round(max(r["underrun_ms"] for r in samples), 1),
            }
        interrupted = [r for r in rows if r["mode"] == mode and r["interrupt"]]
        if interrupted:
            report[f"{mode}/stop"] = {
                "n": len(interrupted),
                **timing_stats([r["stop_ack_ms"] for r in interrupted]),
                "max_post_stop_signal_samples": max(r["post_stop_signal_samples"] for r in interrupted),
                "min_rejected_late_samples": min(r["rejected_late_samples"] for r in interrupted),
                "stopped_before_fetch_complete": sum(not r["fetch_complete_at_stop"] for r in interrupted),
            }
    return report


def run(chrome, output, repeats):
    output.mkdir(parents=True, exist_ok=False)
    with serve(POCKET_EXE, POCKET_CONFIG, POCKET_VOICE, output / "sidecar.log") as port:
        PocketSpeech(port).render("Ready.", current=lambda: True)
        with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
            server.pocket_port = port
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with browser(chrome, output) as (rpc, js, _click, _screenshot):
                    from test_voice_studio_ui import until

                    rpc("Page.navigate", url=f"http://127.0.0.1:{server.server_port}/")
                    until(lambda: js("Boolean(document.getElementById('enable'))"))
                    rect = js(
                        "(()=>{const r=document.getElementById('enable').getBoundingClientRect();return {x:r.x+r.width/2,y:r.y+r.height/2};})()"
                    )
                    rpc("Input.dispatchMouseEvent", type="mousePressed", button="left", clickCount=1, **rect)
                    rpc("Input.dispatchMouseEvent", type="mouseReleased", button="left", clickCount=1, **rect)
                    until(lambda: js("document.getElementById('status').textContent==='Ready'"))
                    rows = []
                    for repeat in range(repeats):
                        for fixture in FIXTURES:
                            # Reverse order every repetition to avoid always
                            # giving one transport the same warm-state position.
                            modes = (
                                ("buffered", "streaming") if repeat % 2 == 0 else ("streaming", "buffered")
                            )
                            for mode in modes:
                                row = js(f"runOne('{mode}','{fixture}')")
                                assert row["first_rendered_signal_ms"] is not None
                                rows.append(row)
                                print(json.dumps(row), flush=True)
                    for mode in ("buffered", "streaming"):
                        for _ in range(repeats):
                            row = js(f"runOne('{mode}','calendar',true)")
                            assert (
                                row["stop_ack_ms"] is not None
                                and row["post_stop_signal_samples"] == 0
                                and row["rejected_late_samples"] == 480
                            ), row
                            rows.append(row)
                            print(json.dumps(row), flush=True)
                    # Prove a later turn can render after cancellation, not
                    # merely that a cancelled worklet stops emitting audio.
                    recovered = js("runOne('streaming','clock')")
                    assert recovered["first_rendered_signal_ms"] is not None
                    report = {
                        "evidence": "Real Chrome AudioWorklet rendered PCM, muted browser; no physical hearing, ASR, model or phone turn timing.",
                        "prebuffer_ms": 120,
                        "samples": rows,
                        "summary": summary(rows),
                        "post_cancel_recovery": recovered,
                    }
                    (output / "timing.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
                    print(json.dumps(report["summary"], indent=2), flush=True)
            finally:
                server.shutdown()
                thread.join(3)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--chrome", type=Path, default=Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
    )
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--repeats", type=int, default=5, choices=range(1, 11))
    args = parser.parse_args()
    run(args.chrome, args.out, args.repeats)
