"""Execute the exact browser preparation script in actual Chromium VM with fixed mocks."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import threading
from urllib.parse import urlsplit
from flash_trial_startup import StartupProgress
from test_voice_studio_ui import until

import run_shared_voice_studio as studio
from test_voice_studio_workflow import browser

HERE=Path(__file__).resolve().parent


def run(output,chrome):
    output.mkdir(parents=True,exist_ok=False)
    report={"complete":False,"spend":0,"provider_calls":0,"stages":[]}
    source=(HERE/"flash_trial_startup.js").read_text(encoding="utf8")
    test=(HERE/"test_preparation_poll.mjs").read_text(encoding="utf-8-sig")
    report["source_sha256"]=sha256(source.encode("utf8")).hexdigest()
    try:
        with browser(chrome,output,profile_prefix="vance-preparation-poll-vm-") as (rpc,js,click,screenshot):
            result=rpc("Runtime.evaluate",expression=test+"\nrunPreparationPollTests("+json.dumps(source)+")",
                       awaitPromise=True,returnByValue=True)
            if result.get("exceptionDetails"):
                raise RuntimeError("preparation-browser-vm-failed")
            report["stages"]=result["result"]["value"]
            assert report["stages"]==["invalid-phase","invalid-target","exact-private-handoff","accessible-distinct-stage-messages"]
            progress=StartupProgress(threading.Event(),variant="offline")
            with progress.serve() as url:
                port=urlsplit(url).port
                progress.update("model")
                rpc("Page.navigate",url=url)
                until(lambda:js("document.body.dataset.phase==='model'&&document.querySelector('.stage[aria-current=step]').dataset.phase==='model'"),seconds=6)
                assert js("document.querySelector('.status').getAttribute('role')==='status'&&Array.from(document.querySelectorAll('.stage-status')).map(e=>e.textContent).join('|')==='Done|In progress|Waiting|Waiting'")
                for width in (390,320):
                    rpc("Emulation.setDeviceMetricsOverride",width=width,height=844,deviceScaleFactor=1,mobile=True)
                    assert js("document.documentElement.scrollWidth<=innerWidth&&Array.from(document.querySelectorAll('.stage-status')).every(e=>e.getBoundingClientRect().right<=innerWidth)")
                    screenshot(f"actual-preparation-accessible-{width}")
                rpc("Emulation.clearDeviceMetricsOverride")
                # The only focusable control is the actual authenticated local cancellation.
                rpc("Input.dispatchKeyEvent",type="keyDown",key="Tab",code="Tab",windowsVirtualKeyCode=9)
                rpc("Input.dispatchKeyEvent",type="keyUp",key="Tab",code="Tab",windowsVirtualKeyCode=9)
                assert js("document.activeElement.id==='cancel'")
                click("#cancel")
                until(lambda:js("document.body.dataset.phase==='cancelled'&&document.getElementById('cancel').disabled"),seconds=6)
                assert progress.stop.is_set()
                assert js("!document.querySelector('[aria-current=step]')&&Array.from(document.querySelectorAll('.stage-status')).map(e=>e.textContent).join('|')==='Done|Last seen|Unconfirmed|Unconfirmed'")
                screenshot("actual-preparation-accessible-cancel")
            report["startup_port_closed"]=studio.socket_closed(port)
            report["stages"].append("actual-preparation-mobile-keyboard-and-cancel")

    finally:
        markers=[json.loads(p.read_text(encoding="utf8")) for p in output.glob("browser-ownership-*.json")]
        report["chrome_closed"]=len(markers)==1 and markers[0]["verified_closed"] and markers[0]["after"]["active"]==0 and markers[0]["root_wait"]==0
        report["complete"]=len(report["stages"])==5 and report["chrome_closed"] and report.get("startup_port_closed",False)
        (output/"report.json").write_text(json.dumps(report,indent=2),encoding="utf8")
    assert report["complete"]
    print(json.dumps(report,indent=2))


if __name__=="__main__":
    parser=ArgumentParser(description=__doc__)
    parser.add_argument("--output",type=Path,required=True)
    parser.add_argument("--chrome",type=Path,default=Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"))
    args=parser.parse_args()
    run(studio.private_file(args.output),args.chrome)
