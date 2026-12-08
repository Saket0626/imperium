"""Exercise recording, marking and saving in a disposable browser with synthetic camera input."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

from check_workspace import SETUP
from hand_trial import trial_server
from review_hand_trial import review, zoom_readings
from test_voice_studio_workflow import browser, until


def check(chrome, output, cycle=False):
    trace = []
    for mask, left, right in ((3, 1, 1), (3, 1, 2), (3, 0, 1), (1, 1, 1), (0, 0, 0)):
        row = [0] * 21
        row[5], row[13], row[20] = mask, left, right
        trace.append(row)
    assert zoom_readings(trace) == (1, 2, 2)
    with TemporaryDirectory() as temp, trial_server(Path(temp)) as http:
        thread = Thread(target=http.serve_forever, daemon=True)
        thread.start()
        try:
            with browser(chrome, output, profile_prefix="vance-hand-trial-check-") as (rpc, js, click, _):
                rpc("Page.addScriptToEvaluateOnNewDocument", source=SETUP)
                protocol = "&cycle=1" if cycle else ""
                rpc(
                    "Page.navigate",
                    url=f"http://127.0.0.1:{http.server_port}/?trial={http.token}{protocol}#fixture",
                )
                until(lambda: js("document.querySelector('#trial')?.hidden===false"), seconds=20)
                assert not list(Path(temp).iterdir())
                click("#trial-start")
                until(lambda: js("window.workerResults>=3"), seconds=30)
                assert js("document.querySelector('#trial-review').hidden")
                click("#fit")
                until(lambda: js("new Promise(r=>requestAnimationFrame(()=>r(true)))"))
                if not cycle:
                    click("#trial-finish")
                until(
                    lambda: js(
                        "document.querySelector('#trial-prompt').textContent.startsWith('Saved locally')"
                    ),
                    seconds=135 if cycle else 15,
                )
                assert js("testStream.getTracks().every(t=>t.readyState==='ended')")
                click("#trial-choices input")
                click("#trial-save-feedback")
                until(lambda: js("document.querySelector('#trial-prompt').textContent.startsWith('Feedback saved')"))
                js("clearInterval(testTimer)")
                (path,) = Path(temp).glob("*.jsonl")
                rows = [json.loads(line) for line in path.read_text().splitlines()]
                assert {r[0] for r in rows} == set(range(5))
                assert rows[-2][0] == 4 and rows[-2][2] == (0 if cycle else 1)
                assert rows[-1] == [3, -1]
                if cycle:
                    phases = [r for r in rows if r[0] == 0 and r[2] >= 0]
                    assert [r[2] for r in phases] == list(range(24))
                    assert 119900 <= rows[-2][1] - phases[0][1] <= 121000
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
    cli.add_argument("--cycle", action="store_true", help="Exercise all 24 prompts and automatic stop")
    args = cli.parse_args()
    check(args.chrome, args.output, args.cycle)
