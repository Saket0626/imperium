# Wording preferences by channel

VANCE already stores one default wording style independently of voice identity,
speaking locale, pace, expression and pronunciation, alongside optional SMS
and voice-channel overrides. The prior Studio settings showed only the
effective voice wording choice. The new **Wording by channel** panel shows
the actual saved default and the effective wording and source of each existing
channel in one place:

- **Texts · SMS wording** uses the existing `sms` profile lane. It does not
  provision a number, enable a carrier, send a message, or imply RCS/iMessage
  delivery support.
- **Speaking · phone & Studio** uses the existing `voice` profile lane.
  Wording is independent of the expressive/system speaker and locale/speed.

Select Butler, Robotic, Friend, or Follow default in either row. **Preview
wording** displays the exact illustrative reference sentence supplied by the
existing `profiles.PRESETS`; it is not actual Calendar availability, a model
answer, an SMS, or a speech preview. The existing ordinary Style Preview
remains available for a separately requested spoken example. **Save choice**
saves the selected override for only that channel. **Follow default** resets
only that channel's override. Nothing is optimistically saved in the UI.

The existing global **Apply style** still updates the default and clears
the current speaking override, preserving any SMS override. **Reset style**
still restores Friend and removes both channel overrides, while preserving
voice and analysis settings. The global picker now displays the actual
default when admitted metadata is available; the account card continues
to display the effective speaking profile. The existing authenticated
`style here <preset>` and `style here reset` commands remain unchanged on
their own channel; no new natural-language, model, text-provider or carrier
execution authority is introduced.

## Host contract

`studio_state` projects only the closed default/override identifiers and
fixed public reference samples for the authenticated current normal/Offline
owner, never a private Company or crew profile. A separate closed Studio-only
frame requests exactly one existing channel override (`sms` or `voice`) and
one known preset or null, with an explicit request ID, current owner scope,
turn generation and exact expected default/SMS/voice values. The same strict
normal/Offline owner/transport/current-generation/idle/peer-context guard used
by the existing owner-local controls is checked inside a BEGIN IMMEDIATE
transaction; concurrent active contexts, account revocation, private/muted
contexts and stale inputs cannot mutate this setting. The worker's own idle
lock is also checked. No provider or model can request this frame.

The host changes only `communication.channel_profiles[channel]` through the
existing validated preference schema. The default, other channel and the
current unrelated settings are preserved; a concurrently changed wording
projection returns **changed** with the actual saved snapshot, not an
overwrite. A same-choice request returns **unchanged** without another write
or audit. A committed change emits only generic preference-field audit
metadata and the actual new fixed projection. No message, task, schedule,
memory, voice setting, consent, external operation or provider state is
created or changed by this control.

The visible UI expects the exact corresponding request/scope/generation and
unchanged peer/default fields before reporting a saved result. Pending controls
are disabled; an unmatched, stale, or malformed result cannot report success.
An eight-second unconfirmed save waits for a fresh saved snapshot; it never
automatically replays the request. Hidden page, scope/turn, mute, revoked
account or End clear previews and pending display. Private and crew scopes
have no new panel. Actual provider action/approval lanes remain independent.

## Verification (2026-11-29)

- Five direct host tests cover the exact reference samples, independent saves
  and resets, stale scope/generation, malformed requests, duplicate no-op
  behavior, compare-and-set conflicts, concurrent unrelated voice changes,
  Offline use, revocation, and private/peer context boundaries. The related
  profile, state and quick-reply suites also passed: **40 tests total**.
- `ops/test_channel_wording_panel.mjs` passed **16 exact-source isolated V8
  guards**, including local previews, matched receipts, stale/timeout handling,
  no automatic retry, and retirement on busy/scope/hidden transitions.
- `ops/test_voice_studio_channel_wording.py` completed all seven authenticated
  disposable Chromium stages. It exercised the existing global Apply/Reset
  controls as well as independent channel changes, duplicate no-op audit,
  actual host conflict/retry, private rejection, priority mute, Offline
  persistence without carrier activation, hidden-page recovery, account
  revocation and a separate crew session. Preview used the exact fixture
  without a send or speech request. The 320-pixel viewport had no horizontal
  overflow; all panel buttons measured at least 44 pixels high. Desktop and
  mobile screenshots were inspected. All 11 owned browser-job processes
  closed normally with zero remaining and no forced termination.
- Evidence: `.vance/evidence/channel-wording-20261129-b/report.json`, adjacent
  desktop/mobile/previews screenshots, isolated-controller source hashes and
  browser ownership record. Earlier run `channel-wording-20261129-a` passed
  its first three stages, then stopped on a fixture's mistaken assumption
  about the exact Company acknowledgment; the actual state-based wait was
  corrected and run B passed. The first failure remains in the evidence.

Reproduction on this Windows checkout: set `PYTHONPATH=prototype;prototype/tests`
and use `.venv/Scripts/python.exe -m unittest
test_pilot_studio_channel_wording.StudioChannelWordingTests test_pilot_profiles
test_pilot_studio_state test_pilot_quick_replies -q`. Run the exact-source JS
guards with `node ops/test_channel_wording_panel.mjs`, and the disposable
browser proof with `ops/test_voice_studio_channel_wording.py` using its local
fixture options.

No live carrier, provider or model calls and no spending occurred. This
proves saved settings and browser controls in the local authenticated fixture,
not real SMS transport, physical sound or actual listener perception.
