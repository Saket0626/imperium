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
                  // The exterior meshes share the root scale. Record changes
                  // to the actual model-view matrices submitted to WebGL.
                  const gl=WebGL2RenderingContext.prototype, locations=new WeakSet();
                  const getLocation=gl.getUniformLocation, matrix=gl.uniformMatrix4fv;
                  gl.getUniformLocation=function(program,name){
                    const loc=getLocation.call(this,program,name);
                    if(loc && name==='modelViewMatrix') locations.add(loc);
                    return loc;
                  };
                  gl.uniformMatrix4fv=function(loc,transpose,data,...args){
                    if(locations.has(loc)){
                      const scale=Math.hypot(data[0],data[1],data[2]);
                      if(window.recordScale && Math.abs(scale/window.lastScale-1)>.00001) window.recordScale.push(scale);
                      window.lastScale=scale;
                      window.drawPose=[data[0]/scale,data[1]/scale,data[2]/scale,data[12],data[13]];
                    }
                    return matrix.call(this,loc,transpose,data,...args);
                  };
                  window.Worker=class {
                    postMessage(m) {
                      if(m.kind==='init') { setTimeout(()=>this.onmessage?.({data:{kind:'ready'}}),0);return; }
                      const width=m.image.width,height=m.image.height;
                      window.workerSize=[width,height];
                      m.image.close();
                      const h=Array.from({length:21},()=>({x:.5,y:.59,z:0}));
                      h[0].y=.78;h[9].y=.56;h[5].x=.43;h[17].x=.57;
                      const tip=(i,x,y)=>h[i]={x,y,z:0};
                      if(pose==='open' || pose==='ramp'){
                        let t=1;
                        if(pose==='ramp'){
                          const step=Math.min(10,Math.max(0,Math.floor((m.time-window.rampStart)/100)));
                          t=(window.inward?10-step:step)/10;
                        }
                        const move=(i,x,y)=>tip(i,.5+t*(x-.5),.59+t*(y-.59));
                        move(4,.24,.60);[8,12,16,20].forEach((i,j)=>move(i,.4+j*.075,.37));
                      }else if(pose==='pinch'){
                        tip(4,window.touchX-.01,.50);tip(8,window.touchX+.01,.50);
                        tip(12,.69,.37);tip(16,.75,.39);tip(20,.77,.46);
                      }else if(pose==='pan'){
                        tip(4,.5,.54);tip(12,.51,.54);tip(8,.31,.35);tip(16,.72,.43);tip(20,.76,.45);
                      }else if(pose==='point'){
                        tip(4,.36,.65);tip(8,.48,.50);tip(12,.52,.50);
                        tip(6,.49,.65);tip(10,.52,.65);tip(16,.53,.65);tip(20,.54,.65);
                      }
                      for(const p of h){p.x+=window.shiftX||0;p.y+=window.shiftY||0;}
                      const result=pose==='rest'?{landmarks:[],handedness:[]}:{landmarks:[h],handedness:[[{categoryName:'Right',score:.99}]]};
                      setTimeout(()=>this.onmessage?.({data:{kind:'result',time:m.time,width,height,result,elapsed:window.mockElapsed||1}}),0);
                    }
                    terminate() {}
                  };
                """,
                )
                rpc("Page.navigate", url=f"http://127.0.0.1:{http.server_port}/")
                until(
                    lambda: js("document.querySelectorAll('#engine-targets button').length===2"), seconds=45
                )

                def choose(name):
                    js(
                        "(()=>{const s=document.querySelector('#part');s.value=[...s.options].find(o=>o.text==="
                        + json.dumps(name)
                        + ").value;s.dispatchEvent(new Event('change'))})()"
                    )
                    js("new Promise(r=>setTimeout(r,500))")

                def full_view():
                    return js("""(()=>{
                      const s=document.querySelector('#stage').getBoundingClientRect();
                      const h=document.querySelector('header').getBoundingClientRect();
                      return s.left===0 && s.width===innerWidth && Math.abs(s.top-h.bottom)<1 &&
                        Math.abs(s.bottom-innerHeight)<1 && document.documentElement.scrollHeight===innerHeight &&
                        document.querySelectorAll('header button').length===1 && !!document.querySelector('header #camera');
                    })()""")

                assert full_view()
                click("#show-tools")
                assert js("document.querySelector('#model').getBoundingClientRect().width>0")
                # Native full screen needs an actual user-activated click.
                rpc("Page.bringToFront")
                rpc("Emulation.setFocusEmulationEnabled", enabled=True)
                for entering in (True, False):
                    if not entering:
                        click("#show-tools")
                    fx, fy = js("""(()=>{
                      const b=document.querySelector('#fullscreen').getBoundingClientRect();
                      return [b.left+b.width/2,b.top+b.height/2];
                    })()""")
                    for event, buttons in (("mousePressed", 1), ("mouseReleased", 0)):
                        rpc(
                            "Input.dispatchMouseEvent",
                            type=event,
                            x=fx,
                            y=fy,
                            button="left",
                            buttons=buttons,
                            clickCount=1,
                        )
                    until(lambda: js("!!document.fullscreenElement") == entering)
                    until(lambda: js("document.querySelector('#tools').hidden"))
                until(full_view)

                def locate(prefix, engine_button=None):
                    # Locate a visible triangle through the user-facing hover
                    # name, then click the canvas using real pointer events.
                    # Controls over the canvas are explicitly excluded.
                    js("new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))")
                    point = js(
                        """(([prefix,button])=>{
                      const c=document.querySelector('canvas'),b=c.getBoundingClientRect();
                      let x=b.x+b.width/2,y=b.y+b.height/2;
                      if(button){
                        const buttons=[...document.querySelectorAll('#engine-targets button')];
                        const r=buttons.find(n=>n.textContent===button).getBoundingClientRect();
                        const other=buttons.find(n=>n.textContent!==button).getBoundingClientRect();
                        x=r.left<other.left?r.right+5:r.left-5;y=r.top+r.height/2;
                      }
                      for(let radius=0;radius<b.width*.35;radius+=7){
                        for(let a=0;a<2*Math.PI;a+=.28){
                          const clientX=x+radius*Math.cos(a),clientY=y+radius*Math.sin(a);
                          if(document.elementFromPoint(clientX,clientY)!==c)continue;
                          c.dispatchEvent(new PointerEvent('pointermove',{clientX,clientY}));
                          const label=document.querySelector('#under-pointer');
                          if(!label.hidden && label.textContent.startsWith(prefix))return [clientX,clientY,label.textContent];
                        }
                      }
                    })(ARGS)""".replace("ARGS", json.dumps([prefix, engine_button]))
                    )
                    assert point, f"No clickable {prefix} triangle"
                    return point

                def mesh_click(prefix, engine_button=None):
                    point = locate(prefix, engine_button)
                    x, y, label = point
                    for kind, buttons in (("mousePressed", 1), ("mouseReleased", 0)):
                        rpc(
                            "Input.dispatchMouseEvent",
                            type=kind,
                            x=x,
                            y=y,
                            button="left",
                            buttons=buttons,
                            clickCount=1,
                        )
                    assert js("document.querySelector('#name').textContent") == label
                    js("new Promise(r=>setTimeout(r,500))")
                    return label

                screenshot("exterior")

                def drawn_view():
                    return js("[...drawPose,lastScale,parseInt(document.querySelector('#zoom').textContent)]")

                def wheel(x, y, dy):
                    rpc("Input.dispatchMouseEvent", type="mouseWheel", x=x, y=y, deltaX=0, deltaY=dy)
                    js("new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))")

                def check_restored(expected):
                    until(lambda: all(abs(a - b) < 0.0001 for a, b in zip(drawn_view(), expected)), seconds=4)

                # Anchor an off-centre engine surface, then drill down from
                # this magnified overview. Back must return the rendered pose.
                ex, ey, label = locate("Port engine exterior", "Port engine")
                start_view = drawn_view()
                wheel(ex, ey, -170)
                assert drawn_view()[-1] > 120
                assert (
                    js(f"""(()=>{{const c=document.querySelector('canvas');c.dispatchEvent(new PointerEvent(
                  'pointermove',{{clientX:{ex},clientY:{ey}}}));return document.querySelector('#under-pointer').textContent;
                }})()""")
                    == label
                )
                zoomed_view = drawn_view()
                mesh_click("Port engine exterior", "Port engine")
                click("#back")
                check_restored(zoomed_view)
                wheel(ex, ey, 170)
                check_restored(start_view)
                rpc("Input.dispatchMouseEvent", type="mousePressed", x=ex, y=ey, button="right", buttons=2)
                rpc("Input.dispatchMouseEvent", type="mouseMoved", x=ex + 25, y=ey, button="right", buttons=2)
                rpc(
                    "Input.dispatchMouseEvent",
                    type="mouseReleased",
                    x=ex + 25,
                    y=ey,
                    button="right",
                    buttons=0,
                )
                until(lambda: abs(drawn_view()[3] - start_view[3]) > 0.01)
                assert max(abs(a - b) for a, b in zip(drawn_view()[:3], start_view[:3])) < 0.0001
                assert js("document.querySelector('#back').hidden")
                click("#fit")
                check_restored(start_view)

                # Use native browser touch input. A physical pinch is 1:1
                # even for a wide spread; neither release may pick a part.
                rpc("Emulation.setTouchEmulationEnabled", enabled=True, maxTouchPoints=5)
                b = js("document.querySelector('canvas').getBoundingClientRect().toJSON()")

                def touch(kind, coords):
                    rpc(
                        "Input.dispatchTouchEvent",
                        type=kind,
                        touchPoints=[
                            {"x": b["x"] + x * b["width"], "y": b["y"] + y * b["height"], "id": i + 1}
                            for i, (x, y) in enumerate(coords)
                        ],
                    )
                    js("new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))")

                touch("touchStart", [(0.26, 0.55), (0.74, 0.55)])
                touch("touchMove", [(0.20, 0.50), (0.80, 0.50)])
                assert drawn_view()[-1] == 125, drawn_view()
                touch("touchMove", [(0.22, 0.43), (0.78, 0.58)])
                assert max(abs(a - b) for a, b in zip(drawn_view()[:3], start_view[:3])) > 0.01, (
                    "touch twist did not rotate"
                )
                touch("touchMove", [(0.26, 0.55), (0.74, 0.55)])
                touch("touchEnd", [])
                check_restored(start_view)
                assert js("document.querySelector('#back').hidden")
                rpc("Emulation.setTouchEmulationEnabled", enabled=False)
                mesh_click("Starboard engine exterior", "Starboard engine")
                click("#isolate")
                mesh_click("Fan blade ")
                screenshot("blade-from-canvas")
                click("#fit")
                mesh_click("Port engine exterior", "Port engine")
                screenshot("engine-from-canvas")
                mesh_click("Fan hub")
                click("#isolate")
                js("new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))")
                hub_view = drawn_view()
                mesh_click("Display winding ")
                screenshot("winding-from-canvas")
                click("#back")
                assert js("document.querySelector('#name').textContent==='Fan hub'")
                check_restored(hub_view)
                assert js("document.querySelector('#isolate').textContent==='Show all'")
                click("#fit")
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

                def pose(name, delay=230, **shift):
                    js(
                        "Object.assign(window,"
                        + json.dumps({"pose": name, **shift})
                        + ");new Promise(r=>setTimeout(r,"
                        + str(delay)
                        + "))"
                    )

                # All interaction below uses the default Orbit mode. Read the
                # submitted mesh transform to distinguish pan, orbit and zoom.
                full_buffer = js("document.querySelector('canvas').width")
                js("window.mockElapsed=85")
                pose("open", delay=550)
                pose("pinch", touchX=0.5)
                start = js("drawPose")
                pose("pinch", shiftX=0.018, delay=160)
                fine = js("drawPose")
                assert max(abs(a - b) for a, b in zip(start[:3], fine[:3])) > 0.018, (
                    "small intentional palm drag stayed stuck"
                )
                pose("pinch", shiftX=0.075)
                turned = js("drawPose")
                assert js("document.querySelector('canvas').width") < full_buffer
                assert max(abs(a - b) for a, b in zip(start[:3], turned[:3])) > 0.08, (
                    "pinch drag failed to orbit"
                )
                pose("open")
                assert js("document.querySelector('canvas').width") == full_buffer
                js("window.mockElapsed=1")
                assert js("document.querySelector('#name').textContent==='F-22 Raptor'"), (
                    "drag release picked a part"
                )
                pose("pan")
                start = js("drawPose")
                pose("pan", shiftX=0)
                panned = js("drawPose")
                assert max(abs(a - b) for a, b in zip(start[:3], panned[:3])) < 0.004, (
                    "pan unexpectedly turned the jet"
                )
                assert abs(start[3] - panned[3]) > 0.04, "middle pinch did not pan"
                pose("open")
                assert js("document.querySelector('#zoom').textContent==='100%'")
                pose("open", shiftX=0.15)
                offcentre = drawn_view()
                js("window.pose='compact'")
                until(lambda: js("document.querySelector('#zoom').textContent==='42%'"))
                assert abs(drawn_view()[3] - offcentre[3] * (1 / 2.4)) > 0.05, (
                    "one-hand zoom stayed centred on the assembly"
                )
                js("window.pose='open'")
                until(lambda: js("document.querySelector('#zoom').textContent==='100%'"))
                js("new Promise(r=>setTimeout(r,300))")
                check_restored(offcentre)
                pose("open", shiftX=0)
                for inward in (True, False):
                    js(
                        "window.recordScale=[lastScale];window.rampStart=performance.now();"
                        f"window.inward={json.dumps(inward)};window.pose='ramp'"
                    )
                    js("new Promise(r=>setTimeout(r,1550))")
                    scales = js("recordScale")
                    js("window.recordScale=null")
                    ratio = scales[-1] / scales[0]
                    assert abs(ratio - (1 / 2.4 if inward else 2.4)) < 0.004, ratio
                    steps = [b / a for a, b in zip(scales, scales[1:])]
                    largest = max(max(step, 1 / step) - 1 for step in steps)
                    print(
                        f"10 Hz {'closing' if inward else 'opening'} ramp: {len(steps)} scale changes, largest {largest:.1%}",
                        flush=True,
                    )
                    assert largest < 0.085 and len(steps) >= 12, "Zoom jumped between landmark samples"
                    assert all((step <= 1.0001 if inward else step >= 0.9999) for step in steps), (
                        "Monotone zoom moved backward"
                    )
                pose("open")
                ex, ey, _ = locate("Port engine exterior", "Port engine")
                # Shift the whole synthetic hand to the target before closing.
                shift_x = 0.5 - (ex - bounds["x"]) / bounds["width"]
                shift_y = (ey - bounds["y"]) / bounds["height"] - 0.5
                pose("open", shiftX=shift_x, shiftY=shift_y)
                pose("pinch", delay=260, touchX=0.5)
                pose("open")
                assert js("document.querySelector('#name').textContent==='Port engine exterior'"), (
                    "stationary pinch did not open the engine"
                )
                pose("open", delay=550, shiftX=0, shiftY=0)
                js("window.pose='point'")
                until(lambda: js("document.querySelector('#part').selectedOptions[0].text==='Fan hub'"))
                # Point well clear of the hub. Break the hold, then finish a
                # fresh one. Continuing the same pose must not pop two levels.
                pose("open", delay=550)
                pose("point", shiftX=0.29, shiftY=-0.21, delay=380)
                until(lambda: js("document.querySelector('#aim-other').classList.contains('returning')"))
                pose("open", delay=220)
                assert js("document.querySelector('#name').textContent==='Fan hub'")
                pose("point", delay=1050)
                until(lambda: js("document.querySelector('#name').textContent==='Port engine exterior'"))
                pose("point", delay=1100)
                assert js("document.querySelector('#name').textContent==='Port engine exterior'")
                pose("open", shiftX=0, shiftY=0)
                home_x, home_y = js("""(()=>{
                  const b=document.querySelector('#stage').getBoundingClientRect();
                  const r=document.querySelector('#fit').getBoundingClientRect();
                  return [(r.left+r.width/2-b.left)/b.width,(r.top+r.height/2-b.top)/b.height];
                })()""")
                pose("point", shiftX=0.5 - home_x, shiftY=home_y - 0.5, delay=1080)
                until(lambda: js("document.querySelector('#name').textContent==='F-22 Raptor'"))
                pose("open", shiftX=0, shiftY=0)
                choose("Port engine exterior")
                choose("Display screw 2")
                js("window.pose='open';new Promise(r=>setTimeout(r,300))")
                js(f"window.touchX={1 - (x - bounds['x']) / bounds['width']};window.pose='pinch'")
                until(
                    lambda: js("document.querySelector('#screw').textContent.startsWith('Restore')"),
                    seconds=5,
                )
                click("#screw")
                click("#fit")
                assert js("document.querySelector('#name').textContent==='F-22 Raptor'")
                # Change the incoming stream, independently of the stage shape.
                for w, h in [(960, 540), (540, 960)]:
                    js(f"testFeedCanvas.width={w};testFeedCanvas.height={h}")
                    until(
                        lambda: js(f"""(()=>{{
                      const v=document.querySelector('#feed'),r=v.getBoundingClientRect();
                      return v.videoWidth==={w} && v.videoHeight==={h} &&
                        Math.abs(r.width/r.height-{w / h})<.015 && r.width>120 &&
                        workerSize[0]==={round(w * 640 / max(w, h))} && workerSize[1]==={round(h * 640 / max(w, h))};
                    }})()""")
                    )
                    pose("point", shiftX=0.23, shiftY=-0.16)
                    assert js("""(()=>{
                      const normalized=(id,box)=>{
                        const r=document.querySelector(id).getBoundingClientRect();
                        const b=document.querySelector(box).getBoundingClientRect();
                        return [(r.left+r.width/2-b.left)/b.width,(r.top+r.height/2-b.top)/b.height];
                      };
                      return [normalized('#feed-right','#feed'),normalized('#aim-other','#stage')]
                        .every(([x,y])=>Math.abs(x-.27)<.012 && Math.abs(y-.34)<.012);
                    })()"""), "Preview and stage must track the same mirrored point"
                screenshot("camera-preview")
                click("#camera")
                assert js("testStream.getTracks().every(t=>t.readyState==='ended')")
                js("clearInterval(testTimer)")
                rpc(
                    "Emulation.setDeviceMetricsOverride",
                    width=390,
                    height=844,
                    deviceScaleFactor=1,
                    mobile=True,
                )
                until(full_view)
                until(
                    lambda: js("""[...document.querySelectorAll('#engine-targets button')].every(b=>{
                  const r=b.getBoundingClientRect(); return r.width>0 && r.left>=0 && r.right<=innerWidth;
                })""")
                )
                screenshot("phone-layout")

                def switch_model(value):
                    js(
                        "(()=>{const s=document.querySelector('#model');s.value="
                        + json.dumps(value)
                        + ";s.dispatchEvent(new Event('change'))})()"
                    )

                click("#show-tools")
                switch_model("module")
                until(
                    lambda: js(
                        "!document.body.classList.contains('showcase') && !!document.querySelector('.bar #camera')"
                    )
                )
                switch_model("aircraft")
                until(full_view)
                print(
                    "Canvas picks on both engines, isolated fan and hub drilldown, blade, winding, lead, "
                    "held screw removal and restore passed. Continuous orbit, pan, two-way 2.4x zoom, "
                    "pinch-release selection and two-finger focus passed. Empty-space hold, cancellation, "
                    "single-level latch, hands-free Home, landscape/portrait camera mapping, "
                    "phone layout and workbench round-trip passed."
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
