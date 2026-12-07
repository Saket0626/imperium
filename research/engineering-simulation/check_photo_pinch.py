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
navigator.mediaDevices.getUserMedia=async()=>{
  const images=await Promise.all(PHOTOS.map(async src=>{
    const img=new Image(); img.src=src; await img.decode(); return img;
  }));
  const canvas=document.createElement('canvas');canvas.width=360;canvas.height=270;
  const ctx=canvas.getContext('2d'), state=window.photoState;
  const paint=()=>{
    ctx.fillStyle='#999';ctx.fillRect(0,0,360,270);ctx.save();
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
 constructor(...args){super(...args);this.addEventListener('message',({data})=>{
   if(data.kind==='result'){window.photoState.results++;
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
                    source=SETUP.replace("PHOTOS", json.dumps(photos)),
                )
                rpc("Page.navigate", url=f"http://127.0.0.1:{http.server_port}/#glider")
                until(lambda: js("document.querySelector('#name')?.textContent==='Desk glider'"), seconds=25)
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
    parser.add_argument(
        "--chrome", type=Path, default=Path("C:/Program Files/Google/Chrome/Application/chrome.exe")
    )
    run(parser.parse_args())
