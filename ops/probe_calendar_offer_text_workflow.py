"""Run actual signed synthetic cross-channel workflows and export redacted trace evidence.

No real account/provider calls. Phone transcript rendering is evidence of exact
fixture wire payloads and callbacks, never an actual handset screenshot.
"""

import argparse
from hashlib import sha256
from html import escape
import json
from pathlib import Path

from imperium.pilot.store import identity
from imperium.pilot.native_mail_review import VERSION as NATIVE_REVIEW_VERSION, details as native_details
import test_pilot_calendar_offer_carrier_workflow as bw_test
import test_pilot_calendar_offer_native_workflow as native_test


ROOT = Path(__file__).resolve().parents[1]
PATHS = (
    "prototype/imperium/pilot/calendar_offer_text_continuity.py",
    "prototype/imperium/pilot/store.py",
    "prototype/imperium/pilot/native_mail_review.py",
    "prototype/imperium/pilot/engine.py",
    "prototype/imperium/pilot/privacy.py",
    "prototype/imperium/pilot/voice_conversation.py",
    "prototype/imperium/pilot/local_voice.py",
    "prototype/imperium/pilot/calendar_offer_conversation.py",
    "prototype/imperium/pilot/studio_calendar_offer.py",
    "prototype/imperium/pilot/work_status.py",
    "prototype/imperium/pilot/google.py",
    "prototype/imperium/pilot/bandwidth.py",
    "prototype/imperium/pilot/messages.py",
    "prototype/imperium/pilot/rbm.py",
    "prototype/tests/test_pilot_bandwidth_integration.py",
    "prototype/tests/test_pilot_messages.py",
    "prototype/tests/test_pilot_rbm.py",
    "prototype/tests/test_pilot_calendar_offer_carrier_workflow.py",
    "prototype/tests/test_pilot_calendar_offer_native_workflow.py",
    "ops/probe_calendar_offer_text_workflow.py",
)


def hashes():
    return {name: sha256((ROOT / name).read_bytes()).hexdigest() for name in PATHS}


def evidence(f, source, action, transport):
    store = f.store
    saved = store.task(action)
    source_task = store.task(source)
    assert saved["state"] == "verified" and source_task["state"] == "verified"
    assert f.http.send_count == 1 and saved["args"]["calendar_offer"]["transport"] == transport
    with store.read_db() as db:
        incoming = [
            dict(r)
            for r in db.execute(
                "SELECT m.id,m.event_id,m.content,m.created FROM messages m JOIN receipts r ON r.account_id=m.account_id AND r.event_id=m.event_id WHERE m.account_id='owner' AND m.role='user' ORDER BY m.id"
            )
        ]
        out_ids = [
            r["id"]
            for r in db.execute(
                "SELECT id FROM tasks WHERE account_id='owner' AND kind='sms' ORDER BY created,rowid"
            )
        ]
    messages = []
    for item in incoming:
        # These are fabricated fixture addresses and IDs, not actual user data.
        messages.append(
            {
                "direction": "owner",
                "body": item["content"],
                "at": item["created"],
                "operation_id": identity("owner", "conversation", item["event_id"]),
                "state": "authenticated-fixture-intake",
            }
        )
    for op in out_ids:
        row = store.task(op)
        args = row["args"]
        result = row["result"] or {}
        messages.append(
            {
                "direction": "vance",
                "body": args.get("body", "[No retained body]"),
                "at": row["created"],
                "operation_id": op,
                "parent": row.get("parent"),
                "state": row["state"],
                "review_action": row.get("sms_review_action"),
                "provider_correlation": result.get("provider_message_id") or result.get("external_id"),
                "callback_delivery": result.get("delivery"),
            }
        )
    messages.sort(key=lambda row: (row["at"], row["direction"] != "owner"))
    mime = f.http.parsed("sent1")
    exact = saved["args"]["arguments"]
    verified = {
        "to": str(mime["To"]),
        "subject": str(mime["Subject"]),
        "body": mime.get_body().get_content().replace("\r\n", "\n").strip(),
        "state": saved["state"],
    }
    assert {k: verified[k] for k in ("to", "subject", "body")} == exact
    review_format = saved["args"].get("review_format")
    if transport in {"RCS", "iMessage"}:
        assert review_format == NATIVE_REVIEW_VERSION
        review_parts = [m for m in messages if m.get("review_action") == action]
        assert len(review_parts) == 1
        assert native_details("gmail.send", exact) in review_parts[0]["body"]
    else:
        assert review_format is None
    final_parts = [m for m in messages if m.get("parent") == action and m.get("review_action") is None]
    assert final_parts and all(
        m["state"] == "delivered" and m["callback_delivery"] == "delivered" for m in final_parts
    )
    assert any("I sent your email to joe@example.test" in m["body"] for m in final_parts)

    return {
        "transport": transport,
        "source_action_id": source,
        "offer_action_id": action,
        "source_state": source_task["state"],
        "outcome": verified,
        "review_format": review_format or "legacy",
        "messages": messages,
        "fixture_gmail_sends": 1,
        "final_reply_delivered_fixture": True,
        "final_reply_part_ids": [m["operation_id"] for m in final_parts],
        "outbound_parts": len(out_ids),
        "delivered_parts": sum(x["state"] == "delivered" for x in messages),
        "real_provider_calls": 0,
        "physical_handset": False,
    }


def render(cases):
    parts = []
    for case in cases:
        items = []
        for message in case["messages"]:
            who = "YOU" if message["direction"] == "owner" else "VANCE"
            state = message["state"].replace("-", " ")
            mid = message["operation_id"][:10]
            corr = message.get("provider_correlation")
            meta = f"{who} · {state} · {mid}" + (f" · fixture correlation {str(corr)[:16]}" if corr else "")
            items.append(
                f'<article class="message {message["direction"]}"><div class="bubble">{escape(message["body"])}</div><small>{escape(meta)}</small></article>'
            )
        payload = case["outcome"]
        parts.append(
            f'''<section id="{escape(case["transport"].lower())}" class="case"><div class="case-head"><div><p class="eyebrow">Authenticated synthetic route</p><h2>{escape(case["transport"])}</h2></div><span class="badge">Verified fixture · one send</span></div><p class="description">A disposable Calendar receipt, exact delivered reply, recipient selection and separate exact approval. The following messages are rendered from the actual fixture journal and transport payloads, not generated example text.</p><div class="columns"><div class="phone"><div class="phone-label">VANCE · {escape(case["transport"])}<small>ACTUAL FIXTURE TRACE · NOT A HANDSET</small></div><div class="thread">{"".join(items)}</div></div><div class="result"><p class="eyebrow">Independent fixture mailbox</p><h3>Exact sent payload</h3><dl><dt>Recipient</dt><dd>{escape(payload["to"])}</dd><dt>Subject</dt><dd>{escape(payload["subject"])}</dd><dt>Message</dt><dd class="body">{escape(payload["body"])}</dd></dl><div class="receipt"><strong>1</strong><div>Verified Gmail fixture send<small>No duplicate effect after repeat approval.</small></div></div><p class="fine">Calendar source {case["source_action_id"][:12]} · offer {case["offer_action_id"][:12]}<br>{case["delivered_parts"]} / {case["outbound_parts"]} synthetic outgoing parts recorded delivered. Accepted-only parts are not delivery proof.</p></div></div></section>'''
        )
    return (
        """<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>VANCE — Cross-channel proof</title><style>*{box-sizing:border-box}body{margin:0;background:#f7f6f2;color:#24221f;font:15px/1.55 "Segoe UI",Arial,sans-serif}a{color:inherit}header{background:#20211e;color:#f7f6f2;padding:4vw 5vw}header .eyebrow{color:#e8a586}h1{font-size:clamp(45px,7vw,100px);font-weight:600;line-height:1;letter-spacing:-.06em;margin:22px 0}header p{max-width:650px;color:#d4d1c7}nav{display:flex;gap:12px;flex-wrap:wrap;margin-top:27px}nav a{font-weight:600;border:1px solid #77776c;padding:9px 15px;text-decoration:none}nav a:hover{border-color:#e8a586}.eyebrow{font:600 11px/1.5 "Segoe UI",Arial;letter-spacing:.14em;text-transform:uppercase;margin:0 0 6px;color:#8b4d34}.wrap{max-width:1200px;margin:auto;padding:0 28px}.case{padding:64px 0;border-bottom:1px solid #d7d1c6}.case-head{display:flex;align-items:end;justify-content:space-between;gap:15px}h2{font-size:clamp(38px,5vw,62px);margin:0;line-height:1;letter-spacing:-.045em}h3{font-size:27px;letter-spacing:-.045em;margin:9px 0 21px}.badge{color:#365841;font-weight:600;font-size:13px;border:1px solid #bcc8ba;padding:7px 12px}.description{max-width:730px;color:#655f54;margin:20px 0 31px}.columns{display:grid;grid-template-columns:minmax(0,1.05fr) minmax(0,.95fr);gap:clamp(20px,4vw,55px);align-items:start}.phone{border:1px solid #cac5bc;background:#fefdF8;border-radius:20px;overflow:hidden;box-shadow:0 18px 50px #35301b12}.phone-label{padding:17px 20px;border-bottom:1px solid #ddd9cf;font-weight:600}.phone-label small{display:block;font-size:9px;letter-spacing:.12em;color:#6d6a62}.thread{padding:18px;max-height:850px;overflow:auto;display:flex;flex-direction:column;gap:15px}.message{max-width:92%;align-self:flex-start}.message.owner{align-self:flex-end;text-align:right}.bubble{padding:10px 13px;border-radius:14px;border:1px solid #dad5ca;white-space:pre-wrap;overflow-wrap:anywhere;background:#eeece5;text-align:left}.owner .bubble{background:#262824;color:#fff;border-color:#262824}.message small{display:block;color:#797469;font-size:10px;line-height:1.3;margin-top:4px;overflow-wrap:anywhere}.result{position:sticky;top:22px;padding:25px;border:1px solid #d7d1c6;background:#faf8f3}dl{margin:0}dt{font-size:11px;text-transform:uppercase;font-weight:600;letter-spacing:.08em;color:#736e65;margin-top:12px}dd{margin:4px 0 0;padding-bottom:14px;border-bottom:1px solid #ded9cf;overflow-wrap:anywhere}.body{white-space:pre-wrap}.receipt{display:flex;align-items:center;gap:16px;margin-top:23px;color:#365841;font-weight:600}.receipt strong{font-size:56px;font-weight:400;letter-spacing:-.06em;line-height:1}.receipt small{display:block;color:#70695d;font-weight:400}.fine{font-size:12px;color:#746d62}.footer{padding:22px 0 50px;color:#655f54;font-size:13px}@media(max-width:760px){.wrap{padding:0 16px}.case-head{align-items:flex-start;flex-direction:column}.columns{grid-template-columns:1fr}.result{position:static}.thread{max-height:620px}.case{padding:38px 0}}</style></head><body><header><p class="eyebrow">VANCE / Messaging evidence</p><h1>One assistant.<br>Three text routes.</h1><p>Every trace below comes from a completed, disposable test of the actual VANCE runtime, authenticated owner intake, synthetic carrier delivery notifications and a verified fixture Gmail mailbox. It is not a live handset demonstration. No real messages were sent and no money was spent.</p><nav><a href="#bandwidth">Bandwidth SMS</a><a href="#rcs">RCS</a><a href="#imessage">iMessage</a></nav></header><main class="wrap">"""
        + "".join(parts)
        + """<footer class="footer">Actual local test evidence only · provider correlations and addresses are synthetic · source SHA-256 and full exact trace are in report.json.</footer></main></body></html>"""
    )


def run(output):
    output.mkdir(parents=True, exist_ok=False)
    frozen = hashes()
    cases = []
    bw = bw_test.CalendarOfferCarrierWorkflowTests()
    bw.setUp()
    try:
        bw.test_studio_to_signed_text_with_clarification_exact_review_and_one_send()
        with bw.store.read_db() as db:
            row = db.execute(
                "SELECT id FROM tasks WHERE account_id='owner' AND kind='action' AND json_extract(args,'$.calendar_offer.version')='calendar-offer-text-v1'"
            ).fetchone()
        cases.append(evidence(bw.f, bw.source.action, row["id"], "bandwidth"))
    finally:
        bw.doCleanups()
    for transport in ("RCS", "iMessage"):
        native = native_test.CalendarOfferNativeWorkflowTests()
        try:
            f, source, action = native.run_exact(transport)
            cases.append(evidence(f, source, action, transport))
        finally:
            native.doCleanups()
    assert frozen == hashes()
    report = {
        "complete": True,
        "evidence": "actual signed synthetic transport and disposable Google fixture; no live carrier, phone or provider",
        "spend": 0,
        "source_sha256": frozen,
        "cases": cases,
    }
    (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")
    (output / "VANCE Messaging Proof.html").write_text(render(cases), encoding="utf8")
    return {
        "complete": True,
        "transport_cases": len(cases),
        "fixture_gmail_sends": [c["fixture_gmail_sends"] for c in cases],
        "outbound_parts": [c["outbound_parts"] for c in cases],
        "delivered_parts": [c["delivered_parts"] for c in cases],
        "spend": 0,
    }


def visual(output, chrome):
    from test_voice_studio_ui import until
    from test_voice_studio_workflow import browser

    preview = output / "preview"
    preview.mkdir()
    with browser(chrome, preview, profile_prefix="vance-messaging-proof-") as (rpc, js, click, shot):
        rpc("Page.navigate", url=(output / "VANCE Messaging Proof.html").resolve().as_uri())
        until(
            lambda: js("document.readyState==='complete'&&document.querySelectorAll('.case').length===3"),
            seconds=15,
        )
        assert js("performance.getEntriesByType('resource').every(r=>!/^https?:/i.test(r.name))")
        assert js(
            "document.documentElement.scrollWidth<=innerWidth+2&&[...document.querySelectorAll('.result')].every(e=>e.textContent.includes('joe@example.test')&&e.textContent.includes('Meeting time options'))"
        )
        shot("01-messaging-proof-desktop")
        for route in ("bandwidth", "rcs", "imessage"):
            js(f"document.getElementById('{route}').scrollIntoView({{block:'start',behavior:'instant'}})")
            shot(f"02-{route}-trace-desktop")
        for width in (390, 320):
            rpc(
                "Emulation.setDeviceMetricsOverride",
                width=width,
                height=844,
                deviceScaleFactor=1,
                mobile=False,
            )
            assert js("document.documentElement.scrollWidth<=innerWidth+2")
            js("document.getElementById('rcs').scrollIntoView({block:'start',behavior:'instant'})")
            shot(f"03-rcs-trace-{width}")
    markers = [json.loads(p.read_text(encoding="utf8")) for p in preview.glob("browser-ownership-*.json")]
    assert len(markers) == 1 and markers[0]["verified_closed"] and markers[0]["body_state"] == "completed"
    result = {
        "complete": True,
        "routes": 3,
        "mobile_widths": [390, 320],
        "horizontal_overflow": False,
        "owned_browser_closed": True,
        "physical_handset": False,
        "spend": 0,
    }
    (preview / "report.json").write_text(json.dumps(result, indent=2), encoding="utf8")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--chrome", type=Path)
    args = parser.parse_args()
    report = run(args.output)
    if args.chrome:
        report["visual"] = visual(args.output, args.chrome)
    print(json.dumps(report, indent=2))
