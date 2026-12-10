"""Disposable local Chromium + actual workbench relay. Radio packets here are fixtures."""
import argparse
import base64
import hashlib
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from open_workspace import server
from test_voice_studio_workflow import browser, until

class Fixture(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        assert self.path == "/events"
        self.send_response(200)
        self.send_header("Content-Type","text/event-stream")
        self.end_headers()
        sequence = 0
        try:
            while not self.server.stop.is_set():
                sequence = (sequence + 1) % 65536
                d = dict(state="fresh",identityVerified=True,biasReady=True,chipId="0011223344556677",
                         sequence=sequence,ageMs=0,integratedDeg=[0,0,self.server.angle],
                         session=1,integrationEpoch=1)
                s = dict(version=1,source="ble",bridgeId="fixture",sentEpochMs=time.time_ns()//1000000,
                         roles={"little":d})
                self.wfile.write(b"data: "+json.dumps(s).encode()+b"\n\n")
                self.wfile.flush()
                time.sleep(.02)
        except OSError:
            pass

def run(chrome, out):
    out.mkdir(parents=True,exist_ok=True)
    with ThreadingHTTPServer(("127.0.0.1",0),Fixture) as upstream, server(locate_port=upstream.server_port) as web:
        upstream.stop=threading.Event()
        upstream.angle=0
        for service in (web, upstream):
            threading.Thread(target=service.serve_forever,daemon=True).start()
        try:
            with browser(chrome,out,profile_prefix="vance-alive-check-") as (rpc,js,click,screenshot):
                rpc("Page.navigate",url=f"http://127.0.0.1:{web.server_port}/alive.html")
                def wait(expr):
                    return until(lambda:js(expr),seconds=20)
                wait("document.querySelector('#state')?.textContent.includes('Ring ready')")
                assert js("document.querySelector('canvas').width===1920 && document.querySelector('canvas').height===1080")
                click("#arm")
                wait("document.querySelector('#state').textContent.startsWith('Tracking')")
                def capture_cad(name):
                    # Same compositor crop for both poses; status and witness are outside it.
                    data = rpc("Page.captureScreenshot", format="png",
                               clip=dict(x=480,y=360,width=480,height=360,scale=1))["data"]
                    pixels = base64.b64decode(data)
                    (out / (name + ".png")).write_bytes(pixels)
                    return pixels
                before = capture_cad("base")
                upstream.angle=32
                wait("document.querySelector('#witness').classList.contains('on')")
                after = capture_cad("turned")
                upstream.stop.set()
                wait("document.querySelector('#arm').textContent==='Engage ring'")
                assert before != after, "CAD crop did not change"
                report=dict(evidence="Chromium pixels; fixture BLE; no physical display",
                            raster=[1920,1080],cad_crop_changed=True,disconnect_released=True,
                            capture_sha256={p.name:hashlib.sha256(p.read_bytes()).hexdigest()
                                            for p in (out/'base.png',out/'turned.png')})
                print(json.dumps(report,indent=2))
        finally:
            upstream.stop.set()
            upstream.shutdown()
            web.shutdown()
if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--chrome",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    args=p.parse_args()
    run(args.chrome,args.output)
