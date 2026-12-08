"""Exercise a disposable Chromium workspace with a generated camera stream."""

import argparse
import json
from pathlib import Path
import threading
from open_workspace import server
from test_voice_studio_workflow import browser, until

SETUP = """
const media = navigator.mediaDevices;
media.getUserMedia = async constraints => {
  if (constraints.audio !== false) throw Error('unexpected audio request');
  const canvas = document.createElement('canvas');
  window.testFeedCanvas=canvas;
  canvas.width=256; canvas.height=192;
  const ctx=canvas.getContext('2d');let n=0;
  const timer=setInterval(()=>{ctx.fillStyle='rgb('+((n++%16)+60)+',90,90)';ctx.fillRect(0,0,256,192);},40);
  const stream=canvas.captureStream(25);
  window.testStream=stream;window.testTimer=timer;
  return stream;
};
window.workerResults=0;
const NativeWorker=Worker;
window.Worker=class extends NativeWorker {
  constructor(...args){super(...args);this.addEventListener('message',({data})=>{
    if(data.kind==='result')window.workerResults++;
    if(data.kind==='error')window.workerError=data.reason;
  });}
};
"""


def run(chrome, output):
    with server() as http:
        thread = threading.Thread(target=http.serve_forever, daemon=True)
        thread.start()
        try:
            with browser(chrome, output, profile_prefix="vance-spatial-check-") as (
                rpc,
                js,
                click,
                screenshot,
            ):
                rpc("Page.addScriptToEvaluateOnNewDocument", source=SETUP)
                rpc("Page.navigate", url=f"http://127.0.0.1:{http.server_port}/#fixture")

                def wait(expr, seconds=20):
                    return until(lambda: js(expr), seconds=seconds)

                wait("document.querySelector('#part')?.options.length>2")


                def choose(id, value):
                    js(
                        "(()=>{const e=document.getElementById("
                        + json.dumps(id)
                        + ");e.value="
                        + json.dumps(value)
                        + ";e.dispatchEvent(new Event('change'));})()"
                    )

                choose("model", "module")
                wait("document.querySelector('#name').textContent==='Finger module'")
                module_count = js("document.querySelector('#part').length-1")
                choose("model", "gear")
                wait("document.querySelector('#name').textContent==='Planetary drive'")
                click("#solve")
                wait("document.querySelector('#status').textContent.includes('Carrier 15 rpm')")
                click("#pin-run")
                comparison = "Array.from(document.querySelectorAll('#run-comparison tbody tr'), r => Array.from(r.cells,c=>c.textContent))"
                assert js(comparison)[1] == ["Carrier", "15", "15", "0"]
                js(
                    "document.querySelector('#rpm').value=-36;document.querySelector('#rpm').dispatchEvent(new Event('input'))"
                )
                assert js("document.querySelector('#time').disabled")
                assert js(comparison)[1] == ["Carrier", "15", "—", "—"]
                assert js("document.querySelector('#pin-run').disabled")
                click("#solve")
                wait("document.querySelector('#status').textContent.includes('Carrier -9 rpm')")
                wait("document.querySelector('#time').value==='60'")
                assert js(comparison) == [
                    ["Sun", "60", "-36", "-96"], ["Carrier", "15", "-9", "-24"], ["Planet spin", "-30", "18", "+48"]
                ]
                js("document.querySelector('#run-comparison').scrollIntoView({block:'center'})")
                screenshot("gear-comparison")
                # Hold one completed loopback response until after the user's next edit.
                js("""window.fetch = ((original) => async (...args) => {
                    window.fetch = original;
                    const response = await original(...args);
                    await new Promise(resolve => { window.releaseRun = resolve; });
                    return response;
                })(window.fetch.bind(window))""")
                click("#solve")
                wait("typeof window.releaseRun === 'function'")
                js("document.querySelector('#rpm').value='0';document.querySelector('#rpm').dispatchEvent(new Event('input'))")
                js("window.releaseRun();new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))")
                assert js(comparison)[1] == ["Carrier", "15", "—", "—"]
                assert js("document.querySelector('#time').disabled")
                click("#solve")
                wait("document.querySelector('#status').textContent.includes('Carrier 0 rpm')")
                assert js(comparison)[1] == ["Carrier", "15", "0", "-15"]
                click("#clear-baseline")
                assert js("document.querySelector('#run-comparison').hidden")
                click("#pin-run")
                choose("model", "glider")
                wait("document.querySelector('#name').textContent==='Desk glider'")
                assert js("document.querySelector('#sim').hidden")
                assert js("document.querySelector('#run-comparison').hidden && document.querySelector('#pin-run').disabled")
                choose("part", "1")
                click("#focus")
                click("#isolate")
                assert js("document.querySelector('#isolate').textContent==='Show all'")
                click("#fit")
                choose("mode", "Scale")
                # Exercise a local file selection using the actual bundled example.
                doc = rpc("DOM.getDocument")["root"]["nodeId"]
                node = rpc("DOM.querySelector", nodeId=doc, selector="#file")["nodeId"]
                sample = Path(__file__).with_name("workspace") / "desk-glider.obj"
                rpc("DOM.setFileInputFiles", nodeId=node, files=[str(sample.resolve())])
                wait("document.querySelector('#name').textContent==='desk-glider.obj'")
                assert js("document.querySelector('#part').options.length===7")
                screenshot("desktop-import")
                bounds = js("document.querySelector('canvas').getBoundingClientRect().toJSON()")
                x, y = bounds["x"] + bounds["width"] / 2, bounds["y"] + bounds["height"] / 2

                def view():
                    js("new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))")
                    return rpc(
                        "Page.captureScreenshot",
                        format="png",
                        clip={"x": x - 100, "y": y - 100, "width": 200, "height": 200, "scale": 1},
                    )["data"]

                for mode in ("Orbit", "Move", "Scale"):
                    click("#fit")
                    choose("mode", mode)
                    before = view()
                    rpc(
                        "Input.dispatchMouseEvent",
                        type="mousePressed",
                        x=x,
                        y=y,
                        button="left",
                        buttons=1,
                        clickCount=1,
                    )
                    rpc("Input.dispatchMouseEvent", type="mouseMoved", x=x + 40, y=y + 50, buttons=1)
                    rpc(
                        "Input.dispatchMouseEvent",
                        type="mouseReleased",
                        x=x + 40,
                        y=y + 50,
                        button="left",
                        clickCount=1,
                    )
                    assert view() != before, mode + " failed to change the rendered view"
                click("#camera")
                try:
                    wait("window.workerResults>0", seconds=35)
                except TimeoutError:
                    raise RuntimeError(
                        js("document.querySelector('#tracking').textContent+' / '+window.workerError")
                    ) from None
                wait("document.querySelector('#timing').textContent.includes('p95')")
                click("#camera")
                assert js("window.testStream.getTracks().every(t=>t.readyState==='ended')")
                js("clearInterval(window.testTimer)")
                print(
                    f"Chromium passed: {module_count} hardware parts, six imported glider parts, focus/isolate, corrected gear solve, local hand-model inference on synthetic camera, camera stop."
                )
        finally:
            http.shutdown()
            thread.join()


if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument(
        "--chrome", type=Path, default=Path("C:/Program Files/Google/Chrome/Application/chrome.exe")
    )
    args.add_argument("--output", type=Path, required=True)
    options = args.parse_args()
    run(options.chrome, options.output)
