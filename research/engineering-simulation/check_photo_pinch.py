"""Replay two public hand photos through the actual camera, model and desktop controls."""

import argparse
import base64
import json
from pathlib import Path
import threading

from open_workspace import server
from test_voice_studio_workflow import browser, until


SETUP = """
window.photoState={pose:'open',offset:0,results:0};
if(LANDMARKS_ONLY){
  const context=OffscreenCanvas.prototype.getContext;
  OffscreenCanvas.prototype.getContext=function(type,options){
    if(type==='2d' && options?.willReadFrequently) return null;
    return context.call(this,type,options);
  };
}
// Observe the view matrix actually submitted to WebGL by the glider renderer.
const gl=WebGL2RenderingContext.prototype, locations=new WeakSet();
const getLocation=gl.getUniformLocation, matrix=gl.uniformMatrix4fv;
gl.getUniformLocation=function(program,name){
  const location=getLocation.call(this,program,name);
  if(location && name==='modelViewMatrix') locations.add(location);
  return location;
};
gl.uniformMatrix4fv=function(location,transpose,data,...args){
  const result=matrix.call(this,location,transpose,data,...args);
  if(locations.has(location)){
    const scale=Math.hypot(data[0],data[1],data[2]), state=photoState, trial=state.trial;
    const n=Math.hypot(data[8],data[9],data[10]), axis=[data[8]/n,data[9]/n,data[10]/n];
    if(trial && (trial.axis ? Math.hypot(...axis.map((v,i)=>v-trial.axis[i]))>.055 : trial.sign*(scale/trial.base-1)>.04)){
      state.motionTimes.push(performance.now()-trial.time);
      state.trial=null;
    }
    state.renderScale=scale;
    if(state.scales) state.scales.push(scale);
    state.renderAxis=axis;
    if(state.headings) state.headings.push(Math.atan2(axis[0],axis[2]));
  }
  return result;
};
navigator.mediaDevices.getUserMedia=async()=>{
  const images=await Promise.all(PHOTOS.map(async src=>{
    const img=new Image(); img.src=src; await img.decode(); return img;
  }));
  const canvas=document.createElement('canvas');canvas.width=360;canvas.height=270;
  const ctx=canvas.getContext('2d'), state=window.photoState;
  const paint=()=>{
    ctx.fillStyle='#999';ctx.fillRect(0,0,360,270);ctx.save();
    if(state.ramp){
      state.offset+=state.ramp;
      if(state.offset>=64 || state.offset<=32) state.ramp=0;
    }
    if(state.pendingOffset!=null){
      state.trial={time:performance.now(),axis:state.renderAxis};
      state.offset=state.pendingOffset;state.pendingOffset=null;
    }
    if(state.pair){
      if(state.zoomRamp){
        state.spread+=state.zoomRamp;
        if(state.spread>=24 || state.spread<=0) state.zoomRamp=0;
      }
      if(state.pendingSpread!=null){
        if(state.freeze) state.freezeBase=state.renderScale;
        state.trial={time:performance.now(),base:state.renderScale,sign:Math.sign(state.pendingSpread-state.spread)};
        state.spread=state.pendingSpread;state.pendingSpread=null;
      }
      const draw=(pose,x,mirror)=>{
        ctx.save();ctx.translate(x,42);if(mirror)ctx.scale(-1,1);
        if(pose==='open'){ctx.scale(-1,1);ctx.drawImage(images[0],365,0,345,382,-60,0,120,174);}
        else ctx.drawImage(images[1],268,258,178,216,-60,0,120,174);
        ctx.restore();
      };
      if(state.first!=='absent') draw(state.first,103-state.spread,false);
      draw(state.second,257+state.spread,true);
      ctx.restore();return;
    }
    if(state.pose==='open'){
      ctx.translate(360,0);ctx.scale(-1,1);
      ctx.drawImage(images[0],365,0,345,382,86+(state.openOffset??0),10,188,248);
    }else ctx.drawImage(images[1],268,258,178,216,80+state.offset,14,200,243);
    ctx.restore();
  };
  paint();state.timer=setInterval(paint,40);return canvas.captureStream(25);
};
const Native=Worker;
window.Worker=class extends Native{
 constructor(...args){super(...args);this.addEventListener('message',event=>{
   const {data}=event;
   if(data.kind==='result' && photoState.freeze){event.stopImmediatePropagation();return;}
   if(data.kind==='result' && photoState.freezeNext && data.result.landmarks?.length===2){
     photoState.freezeNext=false;photoState.freeze=true;
     photoState.pendingSpread=12;
   }
   if(data.kind==='result'){window.photoState.results++;
     if(photoState.samples && photoState.samples.length<61) photoState.samples.push([performance.now(),data.time,data.elapsed]);
     window.photoState.side=data.result.handedness?.[0]?.[0]?.categoryName;
     window.photoState.elapsed=Math.round(data.elapsed);
     const h=data.result.landmarks?.[0], w=data.result.worldLandmarks?.[0];
     if(h && w) {
       const gap=(a,b)=>Math.hypot((h[a].x-h[b].x)*data.width,(h[a].y-h[b].y)*data.height);
       window.photoState.gap=gap(4,8)/Math.max(gap(0,9),gap(5,17));
       window.photoState.depth=Math.abs(w[4].z-w[8].z)/Math.hypot(w[5].x-w[17].x,w[5].y-w[17].y,w[5].z-w[17].z);
     }}
 });}
};
"""


def run(args):
    photos = [
        "data:image/jpeg;base64," + base64.b64encode(p.read_bytes()).decode()
        for p in (args.open_photo, args.pinch_photo)
    ]
    with server() as http:
        thread = threading.Thread(target=http.serve_forever, daemon=True)
        thread.start()
        try:
            with browser(args.chrome, args.output, profile_prefix="vance-photo-pinch-") as (
                rpc,
                js,
                click,
                _,
            ):
                rpc(
                    "Page.addScriptToEvaluateOnNewDocument",
                    source=SETUP.replace("PHOTOS", json.dumps(photos)).replace("LANDMARKS_ONLY", json.dumps(args.landmarks_only)),
                )
                scene = "aircraft" if args.aircraft else "fixture"
                rpc("Page.navigate", url=f"http://127.0.0.1:{http.server_port}/#{scene}")
                until(lambda: js("document.querySelector('#part')?.options.length>2"), seconds=30)
                assert js("document.querySelector('#name').textContent") == ("F-22 Raptor" if args.aircraft else "Desk glider")
                click("#camera")

                def expect(label):
                    try:
                        until(
                            lambda: js(
                                "document.querySelector('#tracking').textContent.includes("
                                + json.dumps(label)
                                + ")"
                            ),
                            seconds=30,
                        )
                    except TimeoutError:
                        raise RuntimeError(
                            js(
                                "[document.querySelector('#tracking').textContent,document.querySelector('#timing').textContent,photoState]"
                            )
                        ) from None

                def view():
                    js("new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))")
                    # A patch on the assembly away from the HUD, cursor and camera thumbnail.
                    box = js("document.querySelector('canvas').getBoundingClientRect().toJSON()")
                    return rpc(
                        "Page.captureScreenshot",
                        format="png",
                        clip={
                            "x": box["x"] + 0.52 * box["width"],
                            "y": box["y"] + 0.49 * box["height"],
                            "width": 100,
                            "height": 80,
                            "scale": 1,
                        },
                    )["data"]

                expect("Hand ready")
                print("Open pose", js("[photoState.side,photoState.gap]"), flush=True)
                js("photoState.pose='pinch'")
                expect("Pinch engaged")
                # Exclude pointer motion itself from the pixel comparison.
                js("document.querySelector('#aim').style.visibility='hidden'")
                before = view()
                js("photoState.offset=32")
                until(lambda: view() != before, seconds=10)
                js("photoState.pose='open'")
                expect("Hand ready")
                released = view()
                js("photoState.openOffset=24;photoState.releaseCount=photoState.results")
                until(lambda: js("photoState.results>=photoState.releaseCount+4"), seconds=10)
                assert view() == released, "Open-hand motion changed the released assembly"
                js("photoState.pose='pinch'")
                expect("Pinch engaged")
                print(js("document.querySelector('#timing').textContent"))
                def measure(pose):
                    js("photoState.samples=[]")
                    until(lambda: js("photoState.samples.length===61"), seconds=45)
                    samples = js("photoState.samples")
                    for label, values in (
                        ("frame age", [now - captured for now, captured, _ in samples[1:]]),
                        ("inference", [elapsed for _, _, elapsed in samples[1:]]),
                        ("update interval", [b[0] - a[0] for a, b in zip(samples, samples[1:])]),
                    ):
                        ordered = sorted(values)
                        print(f"{pose} {label}, n=60: median {(ordered[29]+ordered[30])/2:.1f}, p95 {ordered[56]:.1f} ms", flush=True)

                measure("Warm single")
                def reversals(field, low, high, description):
                    js("photoState.motionTimes=[]")
                    for i in range(16):
                        js(f"new Promise(r=>setTimeout(r,{260 + (i * 37) % 141}))")
                        js(f"photoState.{field}={high if i % 2 == 0 else low}")
                        try:
                            until(lambda: js("photoState.motionTimes.length") == i + 1, seconds=3)
                        except TimeoutError as error:
                            status=js("[document.querySelector('#tracking').textContent,document.querySelector('#timing').textContent,document.querySelector('#zoom').textContent,photoState.trial,photoState.renderScale]")
                            raise AssertionError(f"{description}, reversal {i+1}: {status}") from error
                    times = sorted(js("photoState.motionTimes"))
                    print(f"{description}, n=16: median {(times[7]+times[8])/2:.1f}, p95 {times[-1]:.1f} ms", flush=True)

                reversals("pendingOffset", 32, 44, "Single reversal source paint to WebGL orientation change")
                # A continuous pan of the pinched photograph must draw a continuous turn.
                # Count visible backsteps on a monotone stimulus in both directions.
                backsteps = []
                for direction in (1, -1, 1, -1):
                    js(f"photoState.headings=[];photoState.ramp={direction}")
                    until(lambda: js("photoState.ramp===0"), seconds=5)
                    js("new Promise(r=>setTimeout(r,200))")
                    angles = js("photoState.headings")
                    js("photoState.headings=null")
                    assert len(angles) > 3 and abs(angles[-1] - angles[0]) > .08, "Continuous turn did not move"
                    sign = 1 if angles[-1] > angles[0] else -1
                    backsteps.append(sum((b - a) * sign < -0.0044 for a, b in zip(angles, angles[1:])))
                print("Continuous single-hand sweeps, backward draws above 0.25 degrees:", backsteps, flush=True)
                assert sum(backsteps) <= len(backsteps), "Repeated backward draws during continuous turns"
                js("Object.assign(photoState,{pair:true,first:'open',second:'open',spread:0})")
                expect("Hand ready")
                until(lambda: js("document.querySelectorAll('.hand-cursor:not([hidden])').length===2"), seconds=20)
                js("photoState.first='pinch'")
                expect("Pinch engaged")
                js("photoState.second='pinch'")
                expect("Two hands engaged")
                def scale():
                    return js("parseInt(document.querySelector('#zoom').textContent)")

                original = scale()
                js("document.querySelector('#aim-other').style.visibility='hidden'")
                before = view()
                js("photoState.spread=24")
                until(lambda: scale() > original * 1.15 and view() != before, seconds=10)
                enlarged = scale()
                js("photoState.spread=0")
                until(lambda: scale() < enlarged * 0.9, seconds=10)
                measure("Warm pair")
                reversals("pendingSpread", 0, 12, "Spread/reversal source paint to 4% WebGL scale change")
                backsteps = []
                for direction in (1, -1, 1, -1):
                    js(f"photoState.scales=[];photoState.zoomRamp={direction}")
                    until(lambda: js("photoState.zoomRamp===0"), seconds=5)
                    js("new Promise(r=>setTimeout(r,250))")
                    scales = js("photoState.scales")
                    js("photoState.scales=null")
                    assert len(scales) > 3 and (scales[-1] / scales[0] - 1) * direction > .10
                    backsteps.append(sum((b / a - 1) * direction < -.002 for a, b in zip(scales, scales[1:])))
                print("Continuous two-hand zoom, backward draws over 0.2%:", backsteps, flush=True)
                assert sum(backsteps) <= len(backsteps), "Repeated backward draws during continuous zoom"
                js("photoState.first='absent'")
                expect("Zoom paused")
                held_view = view()
                js("photoState.spread=14;photoState.lossStart=photoState.results")
                until(lambda: js("photoState.results>=photoState.lossStart+6"), seconds=5)
                assert view() == held_view, "Movement of the surviving grip turned the model during zoom loss"
                js("photoState.spread=0")
                js("photoState.first='open'")
                expect("Pinch engaged")
                js("photoState.second='open'")
                expect("Hand ready")
                print(f"Two photographed hands: spread {original}% to {enlarged}%, squeeze and independent releases passed.")
                js("photoState.first=photoState.second='pinch'")
                expect("Two hands engaged")
                js("new Promise(r=>setTimeout(r,400))")
                js("photoState.motionTimes=[];photoState.scales=[];photoState.freezeNext=true")
                until(lambda: js("photoState.freeze && photoState.pendingSpread===null"), seconds=4)
                js("new Promise(r=>setTimeout(r,350))")
                assert js("photoState.scales.every(s=>Math.abs(s/photoState.freezeBase-1)<0.015)"
                          " && Math.abs(photoState.renderScale/photoState.freezeBase-1)<0.015"), "Unconfirmed motion during landmark stall"
                print("Two-hand zoom held through a landmark stall despite a change in the source image.")
                click("#camera")
                js("clearInterval(photoState.timer)")
                print("Open, pinch, visible rotation, release and second grab passed with photo replay.")
        finally:
            http.shutdown()
            thread.join()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--open-photo", type=Path, required=True)
    parser.add_argument("--pinch-photo", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--landmarks-only", action="store_true", help="Replay with the optional image preview unavailable")
    parser.add_argument("--aircraft", action="store_true", help="Replay with aircraft inspection gestures enabled")
    parser.add_argument(
        "--chrome", type=Path, default=Path("C:/Program Files/Google/Chrome/Application/chrome.exe")
    )
    run(parser.parse_args())
