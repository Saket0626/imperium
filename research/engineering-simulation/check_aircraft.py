"""Check the locally built showcase through its normal browser controls."""

import argparse
import json
from pathlib import Path
from threading import Thread

from open_workspace import server
from check_workspace import SETUP
from test_voice_studio_workflow import browser, until


def check(chrome, output):
    with server() as http:
        thread = Thread(target=http.serve_forever, daemon=True)
        thread.start()
        try:
            with browser(chrome, output, profile_prefix="vance-aircraft-") as (rpc, js, click, screenshot):
                # Feed known landmark poses through normal camera callbacks.
                # Hand-camera recognition itself is checked by the photo replay.
                rpc(
                    "Page.addScriptToEvaluateOnNewDocument",
                    source=SETUP
                    + """
                  window.pose='rest';
                  window.Worker=class {
                    postMessage(m) {
                      if(m.kind==='init') { setTimeout(()=>this.onmessage?.({data:{kind:'ready'}}),0);return; }
                      const width=m.image.width,height=m.image.height;
                      m.image.close();
                      const h=Array.from({length:21},()=>({x:.5,y:.59,z:0}));
                      h[0].y=.78;h[9].y=.56;h[5].x=.43;h[17].x=.57;
                      const tip=(i,x,y)=>h[i]={x,y,z:0};
                      if(pose==='open'){
                        tip(4,.24,.60);[8,12,16,20].forEach((i,j)=>tip(i,.4+j*.075,.37));
                      }else if(pose==='pinch'){
                        tip(4,window.touchX-.01,.50);tip(8,window.touchX+.01,.50);
                        tip(12,.69,.37);tip(16,.75,.39);tip(20,.77,.46);
                      }else if(pose==='point'){
                        tip(4,.36,.65);tip(8,.48,.50);tip(12,.52,.50);
                        tip(6,.49,.65);tip(10,.52,.65);tip(16,.53,.65);tip(20,.54,.65);
                      }
                      const result=pose==='rest'?{landmarks:[],handedness:[]}:{landmarks:[h],handedness:[[{categoryName:'Right',score:.99}]]};
                      setTimeout(()=>this.onmessage?.({data:{kind:'result',time:m.time,width,height,result,elapsed:1}}),0);
                    }
                    terminate() {}
                  };
                """,
                )
                rpc("Page.navigate", url=f"http://127.0.0.1:{http.server_port}/")
                until(lambda: js("document.querySelector('#part')?.options.length > 40"), seconds=45)

                def choose(name):
                    js(
                        "(()=>{const s=document.querySelector('#part');s.value=[...s.options].find(o=>o.text==="
                        + json.dumps(name)
                        + ").value;s.dispatchEvent(new Event('change'))})()"
                    )
                    js("new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))")

                screenshot("exterior")
                choose("Port wing")
                assert "Port wing" in js("document.querySelector('#status').textContent")
                choose("Cockpit")
                choose("Port engine exterior")
                screenshot("cutaway")
                choose("Fan blade 07")
                assert "Fan blade 07" in js("document.querySelector('#status').textContent")
                choose("Display lead 2")
                choose("Display screw 2")
                screenshot("screw")
                bounds = js("document.querySelector('canvas').getBoundingClientRect().toJSON()")
                x, y = bounds["x"] + bounds["width"] / 2, bounds["y"] + bounds["height"] / 2
                # The focused head has a recess at its centre. Hold a little
                # to the right so the ray lands on its metal rim.
                x += bounds["height"] * 0.17
                rpc(
                    "Input.dispatchMouseEvent",
                    type="mousePressed",
                    x=x,
                    y=y,
                    button="left",
                    buttons=1,
                    clickCount=1,
                )
                try:
                    until(
                        lambda: js("document.querySelector('#screw').textContent.startsWith('Restore')"),
                        seconds=3,
                    )
                finally:
                    rpc(
                        "Input.dispatchMouseEvent",
                        type="mouseReleased",
                        x=x,
                        y=y,
                        button="left",
                        clickCount=1,
                    )
                click("#screw")
                assert "restored" in js("document.querySelector('#status').textContent")
                click("#back")
                assert "Display fan" in js("document.querySelector('#status').textContent")
                click("#fit")
                assert js("document.querySelector('#back').hidden")
                click("#camera")
                until(
                    lambda: js("document.querySelector('#tracking').textContent.includes('open hand')"),
                    seconds=12,
                )
                js("window.pose='compact';new Promise(r=>setTimeout(r,450))")
                js("window.pose='open'")
                until(lambda: js("document.querySelector('#zoom').textContent==='240%'"))
                js("window.pose='compact'")
                until(lambda: js("parseInt(document.querySelector('#zoom').textContent)===100"))
                js("new Promise(r=>setTimeout(r,300))")
                assert js("document.querySelector('#zoom').textContent==='100%'")
                choose("Port engine exterior")
                js("window.pose='point'")
                until(lambda: js("document.querySelector('#part').selectedOptions[0].text==='Fan hub'"))
                choose("Display screw 2")
                js("window.pose='open';new Promise(r=>setTimeout(r,300))")
                js(f"window.touchX={1 - (x - bounds['x']) / bounds['width']};window.pose='pinch'")
                until(
                    lambda: js("document.querySelector('#screw').textContent.startsWith('Restore')"),
                    seconds=5,
                )
                click("#screw")
                click("#camera")
                assert js("testStream.getTracks().every(t=>t.readyState==='ended')")
                js("clearInterval(testTimer)")
                print(
                    "Exterior, wing, cockpit, blade, lead, held screw removal, restore, 100%-240%-100% fingertip zoom and two-finger focus passed."
                )
        finally:
            http.shutdown()
            thread.join()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--chrome", type=Path, default=Path("C:/Program Files/Google/Chrome/Application/chrome.exe")
    )
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    check(args.chrome, args.output)
