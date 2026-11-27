"""Pinned Pocket + muted Chromium, exact local work speech continuity.

Calendar running/verified state is a disposable fixture, not provider evidence.
The local reminder executes the genuine in-app review/scheduler contract. No
provider, live data, real listener or speech recognition is used.
"""

import argparse
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sqlite3
import struct
from tempfile import TemporaryDirectory
import threading
import time
from unittest.mock import patch

from websockets.sync.server import serve

from imperium.pilot.google import CAPABILITIES
from imperium.pilot.local_speech import LocalSpeechError, PocketSpeech
from imperium.pilot.local_voice import BrowserVoiceLab, LocalVoiceSession
from imperium.pilot.pocket_voice_catalog import StockVoiceBank, installed_voices
from imperium.pilot.store import Store
from imperium.pilot.studio_owner import build_owner_pilot
from probe_sealed_dialogue_prefetch import serve_pocket
from run_shared_voice_studio import POCKET_VOICE, PRIVATE
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser
import test_pilot_local_voice as calendar_fixture


class RecordingPocket(PocketSpeech):
    def __init__(self, port, bank):
        super().__init__(port, stock_bank=bank)
        self.records = []

    def stream(self, text, *, current, _preview_voice=None):
        started = time.perf_counter()
        first = None
        count = peak = 0
        complete = False
        failure = None
        selected = self.stock_voice
        try:
            for frame in super().stream(text, current=current, _preview_voice=_preview_voice):
                if first is None:
                    first = (time.perf_counter() - started) * 1000
                count += len(frame) // 2
                peak = max(peak, max(abs(v[0]) for v in struct.iter_unpack("<h", frame)))
                yield frame
            complete = True
        except LocalSpeechError as error:
            failure = str(error)
            raise
        except GeneratorExit:
            failure = "generator-retired"
            raise
        finally:
            self.records.append(
                dict(
                    text=text,
                    voice=selected,
                    first_pcm_ms=round(first, 1) if first is not None else None,
                    samples=count,
                    peak=peak,
                    complete=complete,
                    failure=failure,
                )
            )


@contextmanager
def room(pilot, speech, *, local_reviews=False):
    lab = BrowserVoiceLab(
        pilot, "owner", port=0, lifetime=180, speech_renderer=speech, local_reviews=local_reviews
    )
    with serve(lab.handle, "127.0.0.1", 0, process_request=lab.request, close_timeout=0.2) as server:
        lab.port = server.socket.getsockname()[1]
        lab.origin = f"http://127.0.0.1:{lab.port}"
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield lab
        finally:
            lab.idle.wait(5)
            if lab.local_review_worker:
                lab.local_review_worker.join(5)
            server.shutdown()
            thread.join(3)


def open_browser(lab, rpc, js, click):
    rpc("Page.navigate", url=f"{lab.origin}/#{lab.token}")
    until(lambda: js("document.getElementById('studio-header-state')?.textContent==='Private local session'"))
    click("#setup-skip")
    assert js(
        "stockVoiceState?.active==='pocket-alba'&&document.getElementById('neural').checked&&document.getElementById('speak').checked"
    )
    js(
        "document.getElementById('speak-work').checked=true;document.getElementById('speak-work').dispatchEvent(new Event('change'))"
    )
    rpc(
        "Runtime.evaluate", expression="window.VancePcmSpeech.prepare()", userGesture=True, returnByValue=True
    )
    until(lambda: js("window.VancePcmSpeech.ready()"), seconds=12)


def ask(rpc, js, text):
    js(f"document.getElementById('text').value={json.dumps(text)}")
    rpc(
        "Runtime.evaluate",
        expression="document.getElementById('send').click()",
        userGesture=True,
        returnByValue=True,
    )


def histories(store):
    with store.read_db() as db:
        return [
            tuple(row)
            for row in db.execute(
                "SELECT v.state,v.heard,m.content FROM local_voice_turns v JOIN messages m ON m.account_id=v.account_id AND m.event_id=v.event_id AND m.role='assistant' ORDER BY v.created,v.generation"
            )
        ]


def current_action(store):
    with store.read_db() as db:
        row = db.execute(
            "SELECT action_id FROM local_voice_turns WHERE action_id IS NOT NULL ORDER BY created DESC,generation DESC LIMIT 1"
        ).fetchone()
        return row[0] if row else None


def wait_work_start(js):
    until(
        lambda: js("workAudioActive()&&Number.isFinite(sample?.work_synthesis_request_to_start_event_ms)"),
        seconds=15,
    )
    return js("sample.work_synthesis_request_to_start_event_ms")


def record_for(speech, message, start):
    until(lambda: any(r["text"] == message for r in speech.records[start:]), seconds=10)
    selected = next(r for r in speech.records[start:] if r["text"] == message)
    assert selected["voice"] == "pocket-alba" and selected["samples"] > 0 and selected["peak"] >= 300, (
        selected
    )
    return selected


def calendar_run(chrome, output, speech):
    f = calendar_fixture.LocalVoiceTests()
    f.setUp()
    try:
        f.pilot.capabilities = CAPABILITIES
        f.store.set_preferences(
            "owner", {"communication": {"voice": {"stock_voice_id": "pocket-alba", "language": "en-US"}}}
        )
        evidence = []
        with (
            patch("imperium.pilot.local_voice.WORK_PROGRESS_SECONDS", 0),
            room(f.pilot, speech) as lab,
            browser(chrome, output) as (rpc, js, click, screenshot),
        ):
            open_browser(lab, rpc, js, click)

            def running(question):
                previous = len(histories(f.store))
                old = current_action(f.store)
                primary_start = len(speech.records)
                ask(rpc, js, question)
                until(
                    lambda: (
                        len(histories(f.store)) == previous + 1
                        and histories(f.store)[-1][0] == "played"
                        and current_action(f.store) != old
                    ),
                    seconds=25,
                )
                primary = histories(f.store)[-1]
                assert primary[0] == "played" and primary[1] == len(primary[2])
                main_audio = speech.records[primary_start:]
                assert main_audio and all(r["voice"] == "pocket-alba" and r["complete"] for r in main_audio)
                assert "".join(r["text"] for r in main_audio) == primary[2]
                action = current_action(f.store)
                start = len(speech.records)
                with f.store.db() as db:
                    db.execute(
                        "UPDATE tasks SET state='running',lease='fixture',lease_until=? WHERE id=?",
                        (f.now + 60, action),
                    )
                until(lambda: js("!document.getElementById('work-progress').hidden"), seconds=8)
                text = js("document.getElementById('work-progress').textContent")
                latency = wait_work_start(js)
                return action, text, start, latency, histories(f.store)

            action, progress, start, delay, baseline = running("When am I free tomorrow from 9 AM to 10 AM?")
            progress_record = record_for(speech, progress, start)
            assert js("workAudioActive()")
            screenshot("calendar-progress-expressive")
            # A real currently playing/queued notice must withdraw when the
            # saved result changes. The browser's next work receipt remains
            # exact and uses the same selected expressive voice.
            f.save_calendar_result(action)
            until(
                lambda: js(
                    "workProgressTarget?.result===true&&!document.getElementById('work-progress').hidden"
                ),
                seconds=10,
            )
            result = js("document.getElementById('work-progress').textContent")
            assert result != progress and "no busy time" in result.casefold()
            result_delay = wait_work_start(js)
            result_record = record_for(speech, result, start)
            until(lambda: js("!workAudioActive()"), seconds=25)
            assert result_record["complete"] and js("sample.work_speech_complete===true"), result_record
            assert histories(f.store) == baseline and f.store.task(action)["state"] == "verified"
            evidence.append(
                dict(
                    case="fixture-progress-to-verified",
                    progress=progress_record,
                    result=result_record,
                    progress_start_ms=delay,
                    result_start_ms=result_delay,
                    unchanged_primary_history=True,
                    same_primary_stock_voice=True,
                    complete_work_playback=True,
                )
            )

            action, progress, start, delay, baseline = running("When am I free tomorrow from 11 AM to noon?")
            assert js("workAudioActive()")
            js(
                "document.getElementById('speak-work').checked=false;document.getElementById('speak-work').dispatchEvent(new Event('change'))"
            )
            until(lambda: js("!workAudioActive()"))
            record = record_for(speech, progress, start)
            f.save_calendar_result(action)
            until(lambda: js("workProgressTarget?.result===true"), seconds=8)
            time.sleep(0.5)
            assert len(speech.records[start:]) == 1 and histories(f.store) == baseline
            evidence.append(
                dict(case="work-opt-out", progress=record, result_audio=False, unchanged_primary_history=True)
            )

            js(
                "document.getElementById('speak-work').checked=true;document.getElementById('speak-work').dispatchEvent(new Event('change'))"
            )
            action, progress, start, delay, baseline = running("When am I free tomorrow from 1 PM to 2 PM?")
            click("#stop")
            until(lambda: js("!workAudioActive()&&workProgressTarget===null"))
            record = record_for(speech, progress, start)
            assert histories(f.store) == baseline and f.store.task(action)["state"] == "running"
            evidence.append(
                dict(
                    case="stop-work-audio-not-external-work",
                    progress=record,
                    unchanged_primary_history=True,
                    task_state="running",
                )
            )
        return evidence
    finally:
        f.doCleanups()


def reminder_run(chrome, output, speech):
    text = "Check the telescope lens"
    at = (datetime.now(timezone.utc) + timedelta(hours=2)).replace(microsecond=0).isoformat()

    class Model:
        def respond(self, **_):
            return {
                "reply": "",
                "action": {"name": "reminder.create", "arguments": {"at": at, "text": text}},
            }, {"total_tokens": 1}

    with TemporaryDirectory(prefix="vance-work-speech-reminder-") as folder:
        store = Store(Path(folder) / "pilot.sqlite3")
        store.register(
            "owner", "+13125550101", "+13125550102", "123456", "America/Chicago", sms_provider="bandwidth"
        )
        store.set_provisioned("owner", verified=True)
        with store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        store.set_preferences(
            "owner", {"communication": {"voice": {"stock_voice_id": "pocket-alba", "language": "en-US"}}}
        )
        pilot = build_owner_pilot(
            {"state_directory": folder}, store, Model(), "owner", daily_model_calls=10, allow_local_only=True
        )
        observed = {"media_proof_reads": 0, "media_proof_busy": 0, "media_proof_empty": 0}
        original_work_progress = LocalVoiceSession.work_progress

        def observe(session, work, **kwargs):
            media = kwargs.get("current_delivery") is not None
            if media:
                observed["media_proof_reads"] += 1
            try:
                result = original_work_progress(session, work, **kwargs)
            except sqlite3.OperationalError:
                if media:
                    observed["media_proof_busy"] += 1
                raise
            if media and result[1] is None:
                observed["media_proof_empty"] += 1
            return result

        try:
            with (
                patch.object(LocalVoiceSession, "work_progress", observe),
                room(pilot, speech, local_reviews=True) as lab,
                browser(chrome, output) as (rpc, js, click, screenshot),
            ):
                open_browser(lab, rpc, js, click)
                primary_start = len(speech.records)
                ask(rpc, js, f'Remind me at {at} with exact reminder text "{text}".')
                until(
                    lambda: js(
                        "Boolean(document.querySelector('.action-controls button.primary')&&!document.querySelector('.action-controls button.primary').disabled)"
                    ),
                    seconds=15,
                )
                until(lambda: len(histories(store)) == 1 and histories(store)[0][0] == "played", seconds=25)
                baseline = histories(store)
                main_audio = speech.records[primary_start:]
                assert main_audio and all(r["voice"] == "pocket-alba" and r["complete"] for r in main_audio)
                assert "".join(r["text"] for r in main_audio) == baseline[0][2]
                start = len(speech.records)
                click(".action-controls button.primary")
                until(
                    lambda: js(
                        "document.querySelector('.action-result h4')?.textContent==='Saved local schedule'"
                    ),
                    seconds=15,
                )
                until(
                    lambda: js(
                        "workProgressTarget?.result===true&&!document.getElementById('work-progress').hidden"
                    ),
                    seconds=12,
                )
                result = js("document.getElementById('work-progress').textContent")
                latency = wait_work_start(js)
                record = record_for(speech, result, start)
                until(lambda: js("!workAudioActive()"), seconds=25)
                assert record["complete"] and js("sample.work_speech_complete===true"), (record, observed)
                screenshot("reminder-verified-expressive-result")
                with store.read_db() as db:
                    saved = db.execute(
                        "SELECT r.state,t.state,json_extract(t.args,'$.arguments.text') FROM studio_reminders r JOIN tasks t ON t.id=r.action_id AND t.account_id=r.account_id"
                    ).fetchall()
                    assert [tuple(row) for row in saved] == [("scheduled", "verified", text)]
                assert histories(store) == baseline
                return dict(
                    case="reviewed-local-reminder",
                    result=record,
                    result_start_ms=latency,
                    saved_reminders=1,
                    unchanged_primary_history=True,
                    same_primary_stock_voice=True,
                    complete_work_playback=True,
                    proof_checks=observed,
                )
        finally:
            pilot.close()


def run(chrome, output):
    output.mkdir(parents=True, exist_ok=False)
    assets = installed_voices(PRIVATE, POCKET_VOICE)
    assert "pocket-alba" in assets
    with patch("requests.Session.send", side_effect=AssertionError("unexpected provider")) as outbound:
        with StockVoiceBank(assets) as bank, serve_pocket(threading.Event()) as port:
            speech = RecordingPocket(port, bank)
            checks = calendar_run(chrome, output, speech)
            checks.append(reminder_run(chrome, output, speech))
            assert outbound.call_count == 0
            report = dict(
                evidence="actual muted Chromium + pinned Pocket local Alba; Calendar state fixture; actual reviewed local reminder",
                checks=checks,
                external_provider_calls=0,
                spent=0,
                actual_listener=False,
            )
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
