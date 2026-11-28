# Copy a completed ordinary reply in Studio

After VANCE finishes giving a normal answer or composing a draft, **Copy
reply** appears below the conversation. Use it to copy the literal whole
reply, including line breaks and Unicode, without its VANCE label. The
button is deliberately quiet and keyboard reachable. Clicking it does not
send the draft, grant approval, start work or make another model call. If the
browser denies clipboard access, it reports that access was blocked and
offers retry or ordinary manual selection. It never silently claims success
and does not attempt a hidden fallback clipboard write.

## Exact presentation scope

The client negotiates `vance-reply-copy-v1` only with authenticated local
Studio. The host does not infer eligibility from an action-free looking
string. It reuses the existing `RepeatSource` proof of a successful ordinary
no-action model reply, including completed displayed or played receipt,
normal scope, exact journal fingerprint, current session/transport/account
epoch and newest journal entry. The narrower existing eligibility for Repeat
is unchanged. Genuine guarded compose-only replies can qualify. Proposed
actions, provider/status/review/receipt replies, attached foreground work,
deterministic controls, failed/reduced model context, repeated presentation,
partial playback, private Company and crew sessions do not qualify. Normal
explicit offline owner dialogue can qualify under its existing isolated
policy; provider history is not imported.

After an accepted exact complete displayed or played ACK, the host supplies
only generation, request ID and scope for the eligible original. The browser
requires that the exact latest whole reply is present in its authenticated,
visible conversation, in the same generation, scope and playback epoch. The
copy control retires on new intake, Stop, interruption, new presentation,
mic start, privacy/mute, session end and document hiding. A late initial
offer cannot re-arm the retired binding. A button click sends a bounded,
metadata-only revalidation request; the response must match the one pending
nonce, request, scope and generation. The host independently rechecks the
exact source and returns a boolean, never the text. A newer other-channel
input, changed/erased source or revoked session prevents copying even if the
visible control has not yet learned that the source became stale. The client
rechecks its presentation immediately before invoking the clipboard API.
Only the copy of already-displayed text in browser memory is transferred to
the user's clipboard on explicit click; no new durable record or provider
effect. A clipboard operation that has already been accepted by the browser
cannot be recalled, but a late completion after retirement never restores
the old UI or status.

## Deterministic tests

`test_pilot_voice_copy.py` passed six direct and authenticated loopback tests:
exact full displayed and played gates, valid compose-only draft, partial or
replayed source, stale newer message and scope/epoch/source deletion, work
attachment and review isolation, normal offline owner vs Company, and
metadata-only negotiated revalidation with unchanged journal/model state.
`ops/test_voice_copy_ui.mjs` passed 28 exact-source V8 cases covering only
explicit click, exact Unicode/multiline clipboard argument, no text on wire,
wrong/duplicate nonce and offer, 13 invalid initial presentation cases, eight
late proof retirement cases, no re-arm, clipboard denial/unavailable, host
revocation/timeout, and stale clipboard completion. The existing mic
recovery (15 cases) and repeat UI (three cases) also passed; their source
extraction fixtures were updated only for the new copy retirement dependency.
Node was not on the current shell PATH; available V8 executed the same
reusable source test functions.

Reproduce with a disposable local fixture, no provider or user clipboard:

```powershell
$env:PYTHONPATH='prototype;prototype/tests'
.\.venv\Scripts\python.exe -m unittest -v test_pilot_voice_copy
node ops/test_voice_copy_ui.mjs
.\.venv\Scripts\python.exe ops/test_voice_studio_copy.py --out .vance/NEW-copy-fixture
```

The Chromium fixture substitutes only the disposable model and clipboard
method; it never writes to the operating-system clipboard.

## Actual Chromium verification

The exact Copy and existing Repeat host suites passed together (17/17,
2.915s). One final actual muted Chromium run passed eight integration gates
in 3.687s: actionable clipboard denial; native desktop keyboard activation
of exact Unicode/multiline text; reachable focused button with explicit
click and no page overflow at 320px; Repeat exclusion; Stop retirement;
click-time rejection after a newer other-channel input; Company-private
retirement and no copy; and priority mute plus session-end removal of
private presentation. The two explicit successful fixture copies had the
exact same literal reply, no label, unchanged SQL/model-call snapshots, and
no actual OS clipboard, live model or provider request. Screenshot review
confirmed the compact control and readable feedback in desktop and narrow
mobile layouts; long replies remain in the existing scrollable conversation.

Strict owned Chrome closure: acknowledged Browser.close, 17 total processes,
zero active, root wait and exit code 0, no forced termination. The two
preceding actual attempts closed strictly too. The first stopped because its
readiness poll accessed the controller helper before script load (11 total
processes to zero). The second proved the offered button and denial path,
then stopped on the fixture's Enter key event, which omitted the CDP text
fields used by the existing successful keyboard tests (20 total to zero).
The final fixture uses the established explicit Enter fields on desktop and
separate mobile focus/click. No production source was changed between those
attempts.

Private exact evidence: `.vance/studio-copy-reply-20261128-3/report.json`,
`browser-ownership-*.json` and three desktop/mobile/denial screenshots; failed
attempt markers and earlier screenshots remain in
`.vance/studio-copy-reply-20261128` and `-2`. The report pins the tested
runtime source hashes. Actual clipboard permission behavior and successful
OS clipboard writing on the user's physical browser are not claimed by the
scripted fixture; they remain owner-use verification.
