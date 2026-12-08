"""Browser proof of chat -> explicit consent -> session replacement (no live OAuth)."""
import argparse
import json
from pathlib import Path
import time
from threading import Event
from cryptography.fernet import Fernet
from imperium.pilot.google import EncryptedTokenStore
from imperium.pilot.contracts import ProviderError
from unittest.mock import patch
from imperium.pilot.studio_google_connect import GoogleChatConsent
from test_pilot_local_review import LocalReviewTests
from test_voice_studio_calendar_entry import room
from test_voice_studio_workflow import browser
from test_voice_studio_ui import until


def run(chrome, output, *, reconnect=False):
    output.mkdir(parents=True, exist_ok=False)
    f = LocalReviewTests()
    f.setUp()
    f.session.close()
    token = f.tokens.load("owner")
    f.now = time.time()
    token = {**token, "expires_at": f.now + 3600}
    if reconnect:
        f.tokens.save("owner", token)
    else:
        f.tokens = EncryptedTokenStore(output / "fixture-grant", Fernet.generate_key())
        f.pilot.local_token_store = f.tokens
    client = output.resolve() / "fixture-client.json"
    client.write_text("{}", encoding="utf8")
    calls = []
    allow_callback = Event()
    def consent(owner, path, tokens, *, expected_email, publish):
        calls.append(expected_email)
        if len(calls) == 1:
            raise ProviderError("google-authorization-denied")
        if not allow_callback.wait(15):
            raise AssertionError("fixture not released")
        publish({**token, "access_token": "new-fixture-token"}, tokens.revision(owner))
    f.pilot.google_chat_consent = lambda: GoogleChatConsent(f.store, f.tokens, "owner", client, consent=consent)
    initial = f.tokens.revision("owner")
    try:
        with patch("requests.Session.send", side_effect=AssertionError("live HTTP prohibited")), room(f.pilot) as lab, browser(chrome, output, profile_prefix="vance-google-chat-") as (rpc, js, click, shot):
            rpc("Page.navigate", url=lab.origin + "/#" + lab.token)
            until(lambda: js("document.getElementById('studio-header-state')?.textContent==='Private local session'"), seconds=25)
            if js("!document.getElementById('studio-onboarding').hidden"):
                click("#setup-skip")
            starter = "#studio-starter-list button[aria-label='Copy example to message field: Connect my Google account']"
            if reconnect:
                assert not js(f"!!document.querySelector({json.dumps(starter)})")
                js("document.getElementById('text').value='Reconnect my Gmail and calendar';document.getElementById('text').dispatchEvent(new Event('input',{bubbles:true}));document.getElementById('form').requestSubmit()")
            else:
                until(lambda: js(f"!!document.querySelector({json.dumps(starter)})"), seconds=8)
                shot("00-first-turn")
                rpc("Emulation.setDeviceMetricsOverride", width=390, height=844, deviceScaleFactor=1, mobile=True)
                until(lambda: js("innerWidth===390"))
                assert js("document.documentElement.scrollWidth<=innerWidth+2")
                assert js(f"document.querySelector({json.dumps(starter)}).getBoundingClientRect().height>=44")
                shot("00-mobile-first-turn")
                rpc("Emulation.clearDeviceMetricsOverride")
                click(starter)
                assert js("document.getElementById('text').value")== "Connect my Google account"
                assert not calls and f.tokens.revision("owner")==initial
                js("document.getElementById('text').value='Can you check my unread Gmail messages?';document.getElementById('text').dispatchEvent(new Event('input',{bubbles:true}))")
                click("#send")
            until(lambda: js("!!document.querySelector('.google-connect-button')"), seconds=12)
            if not reconnect:
                assert js("document.querySelector('.google-connect-card').textContent.includes('Connect Gmail to check your unread mail')")
            assert not calls and f.tokens.revision("owner")==initial
            shot("01-connect-google")
            click(".google-connect-button")
            until(lambda: js("document.getElementById('thread')?.innerText.includes(\"Google didn't grant access\")"))
            assert f.tokens.revision("owner")==initial
            shot("02-denied")
            js("document.getElementById('text').value='Link Gmail';document.getElementById('text').dispatchEvent(new Event('input',{bubbles:true}));document.getElementById('form').requestSubmit()")
            until(lambda: js("!!document.querySelector('.google-connect-button')"), seconds=12)
            click(".google-connect-button")
            until(lambda: js("document.querySelector('#thread .google-connect-card:last-child')?.innerText.includes('Waiting for Google sign-in')"))
            click("#thread .google-connect-card:last-child button")
            until(lambda: js("document.getElementById('thread')?.innerText.includes('Connection cancelled')"))
            allow_callback.set()
            time.sleep(0.5)
            assert f.tokens.revision("owner")==initial
            js("document.getElementById('text').value='Connect to Google';document.getElementById('text').dispatchEvent(new Event('input',{bubbles:true}));document.getElementById('form').requestSubmit()")
            until(lambda: js("!!document.querySelector('.google-connect-button')"), seconds=12)
            click(".google-connect-button")
            until(lambda: f.tokens.revision("owner")==initial+1, seconds=12)
            until(lambda: js("document.getElementById('thread')?.innerText.includes('Your Google account is connected')"), seconds=20)
            assert calls==(["owner@example.test"] if reconnect else [None])*3
            shot("03-connected")
            # First useful step immediately after consent, against disposable
            # mailbox data. Exact bounded search does not need a model call.
            from test_pilot_studio_gmail_reply import source_message
            f.http.messages["source1"] = source_message()
            js("document.getElementById('speak').checked=false;document.getElementById('speak').dispatchEvent(new Event('change'));window.readReviews=[];ws.addEventListener('message',e=>{try{const v=JSON.parse(e.data);if(v.type==='local-review'&&v.review)readReviews.push(v.review)}catch{}})")
            model_count=len(f.model.contexts)
            started=time.perf_counter()
            if reconnect:
                click("#thread .google-connect-card button")
            else:
                js("document.getElementById('text').value='Show me my unread mail';document.getElementById('text').dispatchEvent(new Event('input',{bubbles:true}));document.getElementById('form').requestSubmit()")
            until(lambda: js("readReviews.some(r=>r.operation==='gmail.search')"), seconds=15)
            search_review_ms=(time.perf_counter()-started)*1000
            inbox=js("readReviews.find(r=>r.operation==='gmail.search')")
            assert inbox["arguments"]=={"query":"in:inbox is:unread","max_results":5}
            assert f.store.task(inbox["action_id"])["state"]=="proposed" and not f.http.calls
            assert len(f.model.contexts)==model_count
            shot("04-unread-review")
            click(".action-controls button.primary")
            until(lambda: f.store.task(inbox["action_id"])["state"]=="verified", seconds=25)
            until(lambda: js("document.querySelector('.action-result')?.textContent.includes('Headers only')"), seconds=15)
            assert len(f.http.calls)==2 and f.http.calls[0][2]["params"]["q"]=="in:inbox is:unread"
            assert f.http.calls[1][2]["params"]["format"]=="metadata"
            assert len(f.model.contexts)==model_count and f.http.send_count==0
            js("document.querySelector('.action-result').scrollIntoView({block:'center'})")
            shot("05-unread-result")
            # The owner selects the exact verified header, not a guessed ID.
            started=time.perf_counter()
            click('button[aria-label="Review reading Schedule"]')
            until(lambda: js("readReviews.some(r=>r.operation==='gmail.read')"), seconds=15)
            message_review_ms=(time.perf_counter()-started)*1000
            assert len(f.model.contexts)==model_count
            selected = js("readReviews.find(r=>r.operation==='gmail.read')")
            assert selected["arguments"]=={"message_id":"source1"}
            assert js("document.getElementById('thread').innerText.includes('Read the selected Gmail message')")
            assert not js("document.getElementById('thread').innerText.includes('Review selected Gmail message {')")
            action = selected["action_id"]
            assert f.store.task(action)["state"]=="proposed" and len(f.http.calls)==2
            click(".action-controls button.primary")
            until(lambda: f.store.task(action)["state"]=="verified", seconds=25)
            until(lambda: js("document.querySelector('.action-result')?.textContent.toLowerCase().includes('verified')"), seconds=15)
            assert len(f.http.calls)==3 and all(call[0]=="GET" for call in f.http.calls) and f.http.send_count==0
            js("document.querySelector('.action-result').scrollIntoView({block:'center'})")
            shot("06-first-verified-read")
            (output/"report.json").write_text(json.dumps({
                "complete":True,"evidence":"actual Chromium and authenticated host, synthetic OAuth and GoogleHTTP",
                "same_identity_reconnect":reconnect,"natural_inbox_intent_before_and_after_consent":not reconnect,"consent_attempts":len(calls),
                "new_saved_grants":f.tokens.revision("owner")-initial,
                "fixture_http_gets":len(f.http.calls),"model_calls_for_inbox":len(f.model.contexts)-model_count,
                "search_click_to_review_ms":round(search_review_ms,1),"message_click_to_review_ms":round(message_review_ms,1),
                "provider_sends":f.http.send_count,"actual_provider_calls":0,"spend":0
            },indent=2),encoding="utf8")
            print("PASS: browser consent, denial/cancel/retry, fresh session, bounded unread search, selected exact verified read, zero model calls or sends.")
    finally:
        f.doCleanups()

if __name__ == "__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--chrome", required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--reconnect", action="store_true")
    a=p.parse_args()
    run(a.chrome, a.output, reconnect=a.reconnect)
