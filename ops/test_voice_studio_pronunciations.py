"""Pinned native Pocket + actual Chromium, synthetic literal pronunciation cases."""

import argparse
import json
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
import threading
import time
from unittest.mock import patch

from imperium.pilot.engine import Pilot
from imperium.pilot.local_speech import PocketSpeech
from imperium.pilot.store import Store

from probe_sealed_dialogue_prefetch import serve_pocket
from test_voice_studio_stock_voices import room
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser


ORIGINAL = "Zoë met José Luis near the observatory."
GUIDED = "ZOH ee met ho ZAY loo EES near the observatory."
SAVED = {"Zoë": "ZOH ee", "José Luis": "ho ZAY loo EES"}


class Model:
    reply = ORIGINAL

    def respond(self, **_context):
        return {"reply": self.reply, "action": None}, {"total_tokens": 1}


class RecordingPocket(PocketSpeech):
    """Observe actual sidecar inputs/audio; save only complete synthetic clips."""

    def __init__(self, port, output):
        super().__init__(port)
        self.output = output
        self.records = []
        self.method = threading.local()

    def render(self, text, *, current):
        self.method.buffered = True
        try:
            return super().render(text, current=current)
        finally:
            self.method.buffered = False

    def stream(self, text, *, current, _preview_voice=None):
        pcm = bytearray()
        started = time.perf_counter()
        first = None
        complete = False
        try:
            for frame in super().stream(text, current=current, _preview_voice=_preview_voice):
                if first is None:
                    first = (time.perf_counter() - started) * 1000
                pcm.extend(frame)
                yield frame
            complete = True
        finally:
            record = {
                "mode": "buffered" if getattr(self.method, "buffered", False) else "streaming",
                "text": text,
                "stock_voice": self.stock_voice,
                "complete": complete,
                "first_pcm_ms": round(first, 1) if first is not None else None,
                "samples": len(pcm) // 2,
                "peak": max((abs(value[0]) for value in struct.iter_unpack("<h", pcm)), default=0),
            }
            if complete and pcm:
                name = f"synthetic-{len(self.records) + 1}.wav"
                (self.output / name).write_bytes(self._closed_wav(bytes(pcm)))
                record["clip"] = name
            self.records.append(record)


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    with TemporaryDirectory(prefix="vance-pronunciation-native-") as folder:
        store = Store(Path(folder) / "pilot.sqlite3")
        store.register(
            "owner", "+13125550101", "+13125550102", "123456", "America/Chicago", sms_provider="bandwidth"
        )
        store.set_provisioned("owner", verified=True)
        with store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        model = Model()
        pilot = Pilot(store, reasoner=model, sms_adapter=None, daily_model_calls=20, capabilities={})

        def last_turn():
            with store.read_db() as db:
                row = db.execute(
                    "SELECT v.state,v.heard,m.content FROM local_voice_turns v LEFT JOIN messages m ON m.account_id=v.account_id AND m.event_id=v.event_id AND m.role='assistant' ORDER BY v.created DESC,v.generation DESC LIMIT 1"
                ).fetchone()
                return tuple(row) if row else None

        def played():
            with store.read_db() as db:
                return db.execute("SELECT COUNT(*) FROM local_voice_turns WHERE state='played'").fetchone()[0]

        checks = []
        try:
            with patch(
                "requests.Session.send", side_effect=AssertionError("unexpected provider HTTP")
            ) as outbound:
                with serve_pocket(threading.Event()) as port:
                    speech = RecordingPocket(port, output)
                    with room(pilot, speech) as lab, browser(chrome, output) as (rpc, js, click, screenshot):
                        rpc("Page.navigate", url=f"{lab.origin}/#{lab.token}")
                        until(
                            lambda: js(
                                "document.getElementById('studio-header-state')?.textContent==='Private local session'"
                            )
                        )
                        click("#setup-skip")
                        assert js(
                            "document.getElementById('neural').checked&&document.getElementById('speak').checked"
                        )
                        rpc(
                            "Runtime.evaluate",
                            expression="window.VancePcmSpeech.prepare()",
                            userGesture=True,
                            returnByValue=True,
                        )
                        until(lambda: js("window.VancePcmSpeech.ready()"), seconds=12)

                        def ask(text):
                            js(f"document.getElementById('text').value={json.dumps(text)}")
                            rpc(
                                "Runtime.evaluate",
                                expression="document.getElementById('send').click()",
                                userGesture=True,
                                returnByValue=True,
                            )

                        def complete(label, question, written, spoken, mode):
                            count = played()
                            initial = len(speech.records)
                            ask(question)
                            until(lambda: played() == count + 1, seconds=25)
                            until(lambda: len(speech.records) > initial, seconds=5)
                            assert last_turn() == ("played", len(written), written)
                            assert js(
                                f"[...document.querySelectorAll('#thread .entry')].some(e=>e.textContent==={json.dumps('VANCE · generated reply: ' + written)})"
                            )
                            records = speech.records[initial:]
                            assert len(records) == 1, records
                            record = records[0]
                            assert (
                                record["text"] == spoken
                                and record["mode"] == mode
                                and record["complete"]
                                and record["peak"] >= 300
                            ), record
                            assert record["stock_voice"] == "pocket-george"
                            checks.append(
                                {"case": label, "written": written, "render": record, "heard": len(written)}
                            )

                        complete("original", "Describe two observers.", ORIGINAL, ORIGINAL, "streaming")
                        store.set_preferences(
                            "owner", {"communication": {"voice": {"pronunciations": SAVED}}}
                        )
                        complete("guided", "Describe the observers again.", ORIGINAL, GUIDED, "streaming")
                        screenshot("visible-original-spelling")
                        complete(
                            "preview",
                            "Voice pronunciation preview Zoë",
                            "Pronunciation preview: Zoë.",
                            "Pronunciation preview: ZOH ee.",
                            "streaming",
                        )
                        model.reply = "The observatory has a blue telescope."
                        complete(
                            "unmatched", "Describe the telescope.", model.reply, model.reply, "streaming"
                        )

                        store.set_preferences("owner", {"communication": {"voice": {"speed": 0.9}}})
                        model.reply = ORIGINAL
                        complete(
                            "buffered-guide",
                            "Describe the observers once more.",
                            ORIGINAL,
                            GUIDED,
                            "buffered",
                        )

                        store.set_preferences("owner", {"communication": {"voice": {"speed": 1.0}}})
                        model.reply = "Zoë and José Luis quietly discussed the stars above the observatory while waiting for the telescope to cool down."
                        previous = played()
                        ask("Tell me a longer story about those observers.")
                        until(
                            lambda: js("document.getElementById('status').textContent==='Speaking…'"),
                            seconds=20,
                        )
                        click("#stop")
                        until(lambda: last_turn() and last_turn()[0] == "interrupted", seconds=5)
                        assert last_turn() == ("interrupted", 0, None)
                        assert played() == previous
                        screenshot("stopped-before-full-chunk")
                        assert outbound.call_count == 0
                    report = {
                        "evidence": "actual pinned Pocket + muted Chromium + fixture reasoner + disposable SQLite",
                        "checks": checks,
                        "interrupted_heard": 0,
                        "external_provider_calls": 0,
                        "spend": 0,
                    }
            with store.read_db() as db:
                assert db.execute("SELECT COUNT(*) FROM tasks WHERE kind='action'").fetchone()[0] == 0
        finally:
            pilot.close()
    (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=True))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--chrome", type=Path, default=Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
    )
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    run(args.chrome, args.output)
