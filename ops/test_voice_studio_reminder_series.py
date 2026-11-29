"""Actual normal/Offline recurring visual reminder workflow; disposable clock."""

import argparse
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from imperium.pilot.store import Store
from imperium.pilot.studio_owner import build_owner_pilot
from imperium.pilot import studio_reminders
from test_pilot_local_voice import Model
from test_voice_studio_reminders import room
from test_voice_studio_ui import until
from test_voice_studio_workflow import browser


def epoch(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()


ROOT = Path(__file__).resolve().parents[1]
BASE = "studio-reminder-series-"
CLOCK = epoch("2026-11-16T16:59:00Z")
FIRST = "Synthetic recurring café <img src=x>"
SECOND = "Synthetic offline weekday routine"
ONE_OFF = "Synthetic one-time planning item"
SOURCES = [
    ROOT / "prototype/imperium/pilot" / p
    for p in (
        "studio_reminder_series.py",
        "store.py",
        "local_voice.py",
        "studio_reminders.py",
        "voice_lab/index.html",
        "voice_lab/studio.js",
        "voice_lab/voice.js",
        "voice_lab/reminder-series-panel.js",
        "voice_conversation.py",
        "offline_owner.py",
    )
]


def run(chrome, output, combined_status=False):
    output.mkdir(parents=True, exist_ok=False)
    hashes = {p.name: sha256(p.read_bytes()).hexdigest() for p in SOURCES}
    report = {
        "complete": False,
        "spend": 0,
        "combined_status": combined_status,
        "stages": [],
        "source_sha256": hashes,
    }
    now = [CLOCK]

    def mark(stage, **extra):
        report["stages"].append(stage)
        report.update(extra)
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")

    mark("armed")
    with TemporaryDirectory(prefix="vance-reminder-series-") as folder:
        store = Store(Path(folder) / "pilot.sqlite3", clock=lambda: now[0])
        store.register(
            "owner", "+13125550101", "+13125550102", "123456", "America/Chicago", sms_provider="bandwidth"
        )
        store.set_provisioned("owner", verified=True)
        with store.db() as db:
            db.execute("UPDATE accounts SET enabled=1 WHERE id='owner'")
        studio_reminders.initialize(store)
        store.remember(
            "owner", "saved fact", "Independent fixture fact", "explicit-fixture", owner_explicit=True
        )
        task = store.enqueue(
            "owner",
            "action",
            {"name": "calendar.create", "arguments": {}},
            "future-fixture",
            due=CLOCK + 10 * 86400,
        )
        model = Model()
        normal = build_owner_pilot(
            {"state_directory": folder}, store, model, "owner", allow_local_only=True, daily_model_calls=10
        )
        offline = build_owner_pilot(
            {"state_directory": folder},
            store,
            model,
            "owner",
            allow_local_only=True,
            offline=True,
            daily_model_calls=10,
        )

        def read(sql, args=()):
            with store.read_db() as db:
                return [tuple(x) for x in db.execute(sql, args)]

        def series_rows():
            return read(
                "SELECT id,state FROM studio_reminder_series WHERE account_id='owner' ORDER BY created,id"
            )

        def occurrences(sid):
            return read(
                "SELECT civil_date,state FROM studio_reminder_series_occurrences WHERE series_id=? ORDER BY civil_date",
                (sid,),
            )

        def unrelated():
            return (
                store.task(task),
                read("SELECT * FROM memories"),
                read("SELECT * FROM studio_reminders"),
                read("SELECT * FROM schedules"),
                read("SELECT count(*) FROM tasks WHERE kind='sms'"),
            )

        baseline = unrelated()
        try:
            with (
                patch(
                    "requests.Session.send", side_effect=AssertionError("unexpected external HTTP")
                ) as network,
                browser(chrome, output, profile_prefix="vance-reminder-series-chrome-") as (
                    rpc,
                    js,
                    click,
                    shot,
                ),
            ):

                def clock_script():
                    return rpc(
                        "Page.addScriptToEvaluateOnNewDocument",
                        source=f"window.fixtureNow={int(now[0] * 1000)};Date.now=()=>window.fixtureNow;",
                    )["identifier"]

                script = clock_script()

                def enter(lab, allow_notice=True):
                    rpc("Page.navigate", url=f"{lab.origin}/#{lab.token}")
                    until(
                        lambda: js(
                            "document.getElementById('studio-header-state')?.textContent==='Private local session'"
                        ),
                        seconds=20,
                    )
                    if js("!el('studio-onboarding').hidden"):
                        click("#setup-skip")
                    js("""el('speak').checked=false;el('speak').dispatchEvent(new Event('change'));
                        window.seriesFrames=[];window.chatRequests=[];window.chatReplies=[];window.reviewFrames=[];
                        ws.addEventListener('message',e=>{try{const v=JSON.parse(e.data);if(v.type?.startsWith('studio-reminder-series-'))seriesFrames.push(v);if(v.type==='reply')chatReplies.push(v);if(v.type==='local-review')reviewFrames.push(v);}catch{}});
                        const old=WebSocket.prototype.send;WebSocket.prototype.send=function(raw){try{const v=JSON.parse(raw);if(v.type==='text')chatRequests.push(v);}catch{}return old.call(this,raw);};true""")
                    until(
                        lambda: js(
                            "!el('studio-reminder-series-control').hidden&&!el('studio-reminder-series-open').disabled"
                        ),
                        seconds=15,
                    )
                    assert js("Date.now()") == int(now[0] * 1000)
                    if not allow_notice:
                        assert js("el('studio-reminder-series-due').hidden")

                def show():
                    click("#" + BASE + "open")
                    until(
                        lambda: js(
                            "!!el('studio-reminder-series-new')&&seriesFrames.some(v=>v.type==='studio-reminder-series-browse'&&v.view)"
                        ),
                        seconds=10,
                    )
                    return js("seriesFrames.filter(v=>v.type==='studio-reminder-series-browse').at(-1).view")

                def choose(label, root="body"):
                    target = f"Array.from(el('{BASE + root}').querySelectorAll('button')).find(b=>b.textContent==={json.dumps(label)})"
                    until(lambda: js(f"!!{target}&&!{target}.disabled"), seconds=8)
                    js(f"{target}.click();true")

                def draft(text, start, end, frequency="daily"):
                    click("#" + BASE + "new")
                    for field, val in (
                        ("text", text),
                        ("frequency", frequency),
                        ("clock", "11:00"),
                        ("start-date", start),
                        ("end-date", end),
                        ("fold", "first"),
                        ("missing", "skip"),
                    ):
                        js(
                            f"el('{BASE + field}').value={json.dumps(val)};el('{BASE + field}').dispatchEvent(new Event('input',{{bubbles:true}}));el('{BASE + field}').dispatchEvent(new Event('change',{{bubbles:true}}));true"
                        )
                    click("#" + BASE + "preview")
                    return reviewed("create")

                def reviewed(operation):
                    until(lambda: js(f"!!el('{BASE}confirm')&&!el('{BASE}confirm').disabled"), seconds=10)
                    review = js(
                        "seriesFrames.filter(v=>v.type==='studio-reminder-series-preview').at(-1).review"
                    )
                    assert review["operation"] == operation
                    return review

                def confirm(expected):
                    click("#" + BASE + "confirm")
                    until(
                        lambda: js(
                            f"seriesFrames.filter(v=>v.type==='studio-reminder-series-result').at(-1)?.result?.status==={json.dumps(expected)}&&el('{BASE}body').hidden"
                        ),
                        seconds=10,
                    )
                    return js(
                        "seriesFrames.filter(v=>v.type==='studio-reminder-series-result').at(-1).result"
                    )

                def refresh_to(value=None):
                    if value is not None:
                        now[0] = epoch(value)
                        js(f"window.fixtureNow={int(now[0] * 1000)};true")
                    js("studioRefresh();true")

                def notice(text):
                    until(
                        lambda: js(
                            f"!el('{BASE}due').hidden&&el('{BASE}due-list').textContent.includes({json.dumps(text)})"
                        ),
                        seconds=12,
                    )
                    frame = js(
                        "seriesFrames.filter(v=>v.type==='studio-reminder-series-notices'&&Array.isArray(v.notices)&&v.notices.length).at(-1)"
                    )
                    assert len(frame["notices"]) == 1 and frame["notices"][0]["text"] == text
                    return frame["notices"][0]

                def ack():
                    choose("Mark read", "due-list")
                    until(
                        lambda: js(
                            "seriesFrames.filter(v=>v.type==='studio-reminder-series-ack-result').at(-1)?.status==='acknowledged'"
                        ),
                        seconds=10,
                    )
                    # Acknowledgment deliberately leaves a short truthful
                    # status label; the exact due notice/card must be gone.
                    until(
                        lambda: js(
                            f"el('{BASE}due-list').children.length===0&&el('{BASE}due-status').textContent==='Exact local notice marked read.'"
                        ),
                        seconds=10,
                    )

                def leave():
                    click("#leave")
                    until(lambda: js("el('studio-header-state').textContent==='Session ended'"), seconds=12)

                def chat(text):
                    before = js("chatRequests.length")
                    js(
                        f"el('text').value={json.dumps(text)};el('text').dispatchEvent(new Event('input',{{bubbles:true}}));true"
                    )
                    click("#send")
                    until(lambda: js(f"chatRequests.length>{before}"), seconds=10)
                    request = js("chatRequests.at(-1).request")
                    until(
                        lambda: js(
                            f"chatReplies.some(v=>v.request==={json.dumps(request)})&&!el('send').disabled"
                        ),
                        seconds=15,
                    )
                    return js(f"chatReplies.find(v=>v.request==={json.dumps(request)})")

                def create_one_time():
                    frame = chat(
                        "Create local reminder at 2026-11-19T12:00:00-06:00 in America/Chicago with exact text "
                        + json.dumps(ONE_OFF)
                    )
                    assert frame["timing"]["model_ms"] == 0
                    until(
                        lambda: js(
                            "!!document.querySelector('.action-controls button.primary')&&!document.querySelector('.action-controls button.primary').disabled"
                        ),
                        seconds=15,
                    )
                    review = js("reviewFrames.at(-1).review")
                    assert review["arguments"] == {"at": "2026-11-19T12:00:00-06:00", "text": ONE_OFF}
                    click(".action-controls button.primary")
                    until(
                        lambda: js(
                            "document.querySelector('.action-result h4')?.textContent==='Saved local schedule'"
                        ),
                        seconds=15,
                    )
                    assert store.task(review["action_id"])["state"] == "verified"

                def agenda(query, expected, absent=()):
                    marker = studio_reminders.SERIES_HISTORY_REFERENCE

                    def marks():
                        return read(
                            "SELECT event_id,journal_reply FROM messages WHERE role='assistant' AND account_id='owner' AND content=? ORDER BY id",
                            (marker,),
                        )

                    before = len(marks())
                    saved_series = series_rows()
                    saved_occ = read(
                        "SELECT * FROM studio_reminder_series_occurrences ORDER BY account_id,id"
                    )
                    frame = chat(query)
                    reply = frame["text"]
                    assert (
                        frame["timing"].get("local_reminder_series_status") is True
                        and frame["timing"].get("model_ms", 0) == 0
                    )
                    assert frame["action_id"] is None and all(v in reply for v in expected), reply
                    assert all(v not in reply for v in absent), reply
                    until(lambda: len(marks()) > before, seconds=10)
                    event, journal = marks()[-1]
                    assert journal == 1 and read(
                        "SELECT state,heard,reply FROM local_voice_turns WHERE event_id=?", (event,)
                    ) == [("displayed", 0, None)]
                    assert not any(
                        FIRST in m[0] or SECOND in m[0]
                        for m in read("SELECT content FROM messages WHERE role='assistant'")
                    )
                    assert saved_series == series_rows() and saved_occ == read(
                        "SELECT * FROM studio_reminder_series_occurrences ORDER BY account_id,id"
                    )
                    assert unrelated() == baseline and len(model.contexts) == 0
                    return reply

                with room(normal, lifetime=600) as lab:
                    enter(lab)
                    assert show()["series"] == []
                    cancelled = draft(FIRST, "2026-11-16", "2026-11-19")
                    assert not series_rows() and len(cancelled["plan"]["occurrences"]) == 4
                    click("#" + BASE + "cancel")
                    stale = {
                        "type": BASE + "confirm",
                        "request": "b" * 24,
                        "scope": cancelled["scope"],
                        "generation": cancelled["generation"],
                        "token": cancelled["token"],
                        "confirmed": True,
                    }
                    js(f"send({json.dumps(stale)});true")
                    until(
                        lambda: js(
                            "seriesFrames.some(v=>v.request==='bbbbbbbbbbbbbbbbbbbbbbbb'&&v.result?.status==='unavailable')"
                        ),
                        seconds=8,
                    )
                    assert not series_rows()
                    show()
                    review = draft(FIRST, "2026-11-16", "2026-11-19")
                    dates = review["plan"]["occurrences"]
                    assert [r["date"] for r in dates] == [f"2026-11-{d}" for d in range(16, 20)]
                    assert all(r["local_at"].endswith("-06:00") and "T17:00:00" in r["utc_at"] for r in dates)
                    rpc(
                        "Emulation.setDeviceMetricsOverride",
                        width=390,
                        height=844,
                        deviceScaleFactor=1,
                        mobile=False,
                    )
                    js(f"el('{BASE}confirm').scrollIntoView({{block:'center'}});true")
                    assert js("document.documentElement.scrollWidth<=innerWidth")
                    shot("01-mobile-exact-series-review")
                    first = confirm("created")
                    sid = first["id"]
                    assert first["scheduled"] == 4 and first["skipped"] == 0
                    assert len(occurrences(sid)) == 4 and all(
                        state == "scheduled" for _, state in occurrences(sid)
                    )
                    rpc("Emulation.clearDeviceMetricsOverride")
                    mark("reviewed-exact-finite-series-cancel-replay-and-mobile")
                    if combined_status:
                        create_one_time()
                        baseline = unrelated()
                        day = agenda("Show my local reminders for 2026-11-19", (FIRST, ONE_OFF))
                        assert day.index(FIRST) < day.index(ONE_OFF)
                        agenda("When is my next local reminder?", (FIRST,), absent=(ONE_OFF,))
                        mark("combined-exact-day-and-global-next-redacted-journal")
                    refresh_to("2026-11-16T17:00:01Z")
                    first_due = notice(FIRST)
                    assert first_due["series_id"] == sid and not first_due["series_stopped"]
                    assert js(f"!el('{BASE}due-list').querySelector('img,script')")
                    js(f"el('{BASE}due').scrollIntoView({{block:'center'}});true")
                    shot("02-first-due-local-notice")
                    assert occurrences(sid)[0] == ("2026-11-16", "due")
                    show()
                    choose("Review stop future")
                    reviewed("stop")
                    stopped = confirm("stopped")
                    assert stopped["cancelled"] == 3 and stopped["preserved_due"] == 1
                    until(
                        lambda: js(
                            "seriesFrames.filter(v=>v.type==='studio-reminder-series-notices'&&v.notices?.length).at(-1)?.notices[0]?.series_stopped===true"
                        ),
                        seconds=10,
                    )
                    assert notice(FIRST)["occurrence_id"] == first_due["occurrence_id"]
                    ack()
                    assert occurrences(sid)[0] == ("2026-11-16", "acknowledged")
                    show()
                    choose("Review delete settled history")
                    reviewed("delete")
                    confirm("deleted")
                    assert not series_rows() and not occurrences(sid)
                    assert read(
                        "SELECT id FROM studio_reminder_series_tombstones WHERE account_id='owner'"
                    ) == [(sid,)]
                    mark("due-once-stop-future-preserve-and-exact-settled-history-delete")
                    show()
                    draft(SECOND, "2026-11-17", "2026-11-20", frequency="weekdays")
                    second = confirm("created")
                    sid2 = second["id"]
                    assert len(occurrences(sid2)) == 4 and unrelated() == baseline
                    leave()

                now[0] = epoch("2026-11-19T17:00:01Z")
                store.set_preferences("owner", {"quiet_start": "00:00", "quiet_end": "00:00"})
                rpc("Page.removeScriptToEvaluateOnNewDocument", identifier=script)
                script = clock_script()
                with room(offline, lifetime=600) as lab:
                    enter(lab, allow_notice=False)
                    refresh_to()
                    until(
                        lambda: (
                            occurrences(sid2)[:2] == [("2026-11-17", "expired"), ("2026-11-18", "expired")]
                        ),
                        seconds=10,
                    )
                    assert js(f"el('{BASE}due').hidden") and occurrences(sid2)[2] == (
                        "2026-11-19",
                        "scheduled",
                    )
                    store.set_preferences("owner", {"quiet_start": None, "quiet_end": None})
                    refresh_to()
                    due = notice(SECOND)
                    assert due["date"] == "2026-11-19" and occurrences(sid2)[2] == ("2026-11-19", "due")
                    assert (
                        len(
                            read(
                                "SELECT event_key FROM studio_reminder_series_events WHERE series_id=? AND event_key LIKE '%:due'",
                                (sid2,),
                            )
                        )
                        == 1
                    )
                    js(f"el('{BASE}due').scrollIntoView({{block:'center'}});true")
                    shot("03-offline-no-catchup-burst")
                    if combined_status:
                        today = agenda(
                            "What local reminders do I have today?", (SECOND, ONE_OFF), absent=(FIRST,)
                        )
                        assert today.index(SECOND) < today.index(ONE_OFF)
                        refresh_to()
                        assert notice(SECOND)["occurrence_id"] == due["occurrence_id"]
                        mark("offline-combined-day-without-replayed-expired-occurrences")
                    js(
                        "el('text').value='Company on workshop';el('text').dispatchEvent(new Event('input',{bubbles:true}));true"
                    )
                    click("#send")
                    until(lambda: js(f"el('{BASE}due').hidden&&el('{BASE}control').hidden"), seconds=10)
                    js(
                        "el('text').value='Company off';el('text').dispatchEvent(new Event('input',{bubbles:true}));true"
                    )
                    click("#send")
                    until(lambda: js(f"!el('{BASE}control').hidden"), seconds=10)
                    refresh_to()
                    assert notice(SECOND)["occurrence_id"] == due["occurrence_id"]
                    ack()
                    assert occurrences(sid2)[2] == ("2026-11-19", "acknowledged")
                    assert (
                        len(
                            read(
                                "SELECT event_key FROM studio_reminder_series_events WHERE series_id=? AND event_key LIKE '%:due'",
                                (sid2,),
                            )
                        )
                        == 1
                    )
                    assert unrelated() == baseline and len(model.contexts) == 0 and not network.call_count
                    leave()
                    mark("offline-multi-day-gap-quiet-private-one-current-occurrence")
                rpc("Page.removeScriptToEvaluateOnNewDocument", identifier=script)
        finally:
            normal.close()
            offline.close()
    owners = [json.loads(p.read_text()) for p in output.glob("browser-ownership-*.json")]
    assert len(owners) == 1 and owners[0]["verified_closed"] and owners[0]["body_state"] == "completed"
    assert hashes == {p.name: sha256(p.read_bytes()).hexdigest() for p in SOURCES}
    mark(
        "closed",
        complete=True,
        strict_browser_closed=True,
        source_unchanged=True,
        model_calls=0,
        provider_calls=0,
    )
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chrome", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--combined-status", action="store_true")
    args = parser.parse_args()
    print(json.dumps(run(args.chrome, args.output, args.combined_status), indent=2))
