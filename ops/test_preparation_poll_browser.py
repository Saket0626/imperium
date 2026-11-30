"""Execute the exact browser preparation script in actual Chromium VM with fixed mocks."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path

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
        with browser(chrome,output,profile_prefix="vance-preparation-poll-vm-") as (rpc,_,__,___):
            result=rpc("Runtime.evaluate",expression=test+"\nrunPreparationPollTests("+json.dumps(source)+")",
                       awaitPromise=True,returnByValue=True)
            if result.get("exceptionDetails"):
                raise RuntimeError("preparation-browser-vm-failed")
            report["stages"]=result["result"]["value"]
            assert report["stages"]==["invalid-phase","invalid-target","exact-private-handoff"]
    finally:
        markers=[json.loads(p.read_text(encoding="utf8")) for p in output.glob("browser-ownership-*.json")]
        report["chrome_closed"]=len(markers)==1 and markers[0]["verified_closed"] and markers[0]["after"]["active"]==0 and markers[0]["root_wait"]==0
        report["complete"]=len(report["stages"])==3 and report["chrome_closed"]
        (output/"report.json").write_text(json.dumps(report,indent=2),encoding="utf8")
    assert report["complete"]
    print(json.dumps(report,indent=2))


if __name__=="__main__":
    parser=ArgumentParser(description=__doc__)
    parser.add_argument("--output",type=Path,required=True)
    parser.add_argument("--chrome",type=Path,default=Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"))
    args=parser.parse_args()
    run(studio.private_file(args.output),args.chrome)
