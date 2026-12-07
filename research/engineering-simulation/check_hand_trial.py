"""Exercise recording, marking and saving in a disposable browser with synthetic camera input."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

from check_workspace import SETUP
from hand_trial import trial_server
from review_hand_trial import review
from test_voice_studio_workflow import browser, until


def check(chrome, output):
    with TemporaryDirectory() as temp, trial_server(Path(temp)) as http:
        thread = Thread(target=http.serve_forever, daemon=True)
        thread.start()
        try:
            with browser(chrome, output, profile_prefix="vance-hand-trial-check-") as (rpc, js, click, _):
                rpc("Page.addScriptToEvaluateOnNewDocument", source=SETUP)
                rpc("Page.navigate", url=f"http://127.0.0.1:{http.server_port}/?trial={http.token}#glider")
                until(lambda: js("document.querySelector('#trial')?.hidden===false"), seconds=20)
                assert not list(Path(temp).iterdir())
                click("#trial-start")
                until(lambda: js("window.workerResults>=3"), seconds=30)
                click("#trial-mark")
                click("#fit")
                until(lambda: js("new Promise(r=>requestAnimationFrame(()=>r(true)))"))
                click("#trial-finish")
                until(
                    lambda: js(
                        "document.querySelector('#trial-prompt').textContent.startsWith('Saved locally')"
                    )
                )
                assert js("testStream.getTracks().every(t=>t.readyState==='ended')")
                js("clearInterval(testTimer)")
                (path,) = Path(temp).glob("*.jsonl")
                rows = [json.loads(line) for line in path.read_text().splitlines()]
                assert {r[0] for r in rows} == set(range(5))
                assert rows[-1][0] == 4 and rows[-1][2] == 1
                assert sum(r[0] == 3 for r in rows) == 1
                review(path)
        finally:
            http.shutdown()
            thread.join()


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument(
        "--chrome", type=Path, default=Path("C:/Program Files/Google/Chrome/Application/chrome.exe")
    )
    cli.add_argument("--output", type=Path, required=True)
    args = cli.parse_args()
    check(args.chrome, args.output)
