# Temporary offline Company writing space

Company can already keep a reviewed draft for later delivery in supported
connected contexts. The credential-free offline owner projection intentionally
does not expose that queue or the connected Home draft store. A user who simply
wants to put their own thoughts into words should not need to enter them into
the ordinary model conversation or enable recall.

**Write to someone** is an optional, temporary, text-only activity inside
the Studio's Company & memory panel, available when current authenticated
offline owner Company is on in personal or habitat context, the conversation
and media are idle, and neither user nor priority mute is active. It is not
available in connected owner, dry-crew or independent crew sessions. The
existing authenticated host `studio_word_game` capability and exact
scope/generation gate are reused for the two local offline owner activities.
No additional account setting or automatic check-in is introduced.

## Using it

1. In the supported offline owner Studio, turn Company on in personal or
   habitat context and expand Company & memory (as for the optional word chain).
2. Choose **Start a local note**. Any of the four greeting, update, question
   and closing fields can be left empty. Each is limited to 400 characters.
   The exact note is the nonempty fields in order, separated by blank lines.
   The field labels are optional suggestions, not generated text. Nothing is
   inferred, rewritten, translated, addressed to a recipient, or posted.
3. Read the literal assembled text. **Copy exact note** explicitly invokes
   the browser's clipboard write API if available. **Select note** allows an
   ordinary device copy instead. If copy fails, the panel says so and the
   text remains selectable. The clipboard is under the user's/device's control;
   it may retain a copied note after the writing space clears. No clipboard
   access is attempted until the explicit button is chosen.
4. **Clear writing space** empties the fields immediately. End/Stop, mute,
   scope/generation change, ordinary conversation or mic activity, switching to
   the word game, collapsing the section or leaving/hiding the page retire the
   draft. It cannot be recovered on return; start a new note if desired.

The panel has no send, save, schedule, queue, address, model, or provider
interface, and sends no WebSocket frame. Content is literal textarea values
only; there is no HTML interpolation, client storage, journal, assistant
history, fact, telemetry, recall, action, or server copy. An in-flight clipboard
write explicitly authorized by the user cannot be recalled; its asynchronous
completion cannot recreate a retired editor or report success to a later one.
Normal host reconnection and mission/crew priority controls are untouched.
This is a personal writing aid, not a clinical intervention, operational crew
messaging system, or delivery confirmation.

## Evidence (2026-11-29)

The exact production `company_letter_panel.js` passed isolated V8 DOM fixture
checks (21 guards), including exact/literal assembly, control characters and
length, explicit copy only, copy failure/manual fallback, delayed completion,
scope/generation change, visibility, collapse, clear, pagehide and End. The
portable runner is `node ops/test_company_letter_panel.mjs` where Node is
installed; the evidence here used the existing V8 tool with the exact modules.

The actual disposable Chromium + authenticated local BrowserVoiceLab test:

```powershell
$env:PYTHONPATH='prototype;prototype/tests'
.\.venv\Scripts\python.exe ops/test_voice_studio_company_letter.py --chrome 'C:/Program Files/Google/Chrome/Application/chrome.exe' --output '.vance/evidence/company-letter-20261129-c'
.\.venv\Scripts\ruff.exe check ops/test_voice_studio_company_letter.py
```

Passed all six stages. During note edits, copy and selection, the exact
WebSocket send count and complete synthetic SQL dump stayed unchanged. The
fixture intercepted a single exact clipboard request and verified manual
selection, literal non-markup and no ordinary history/client storage. It
checked desktop and 390px responsive layout and captured screenshots. It then
exercised collapse, hidden page, acknowledged Stop, dry-crew switch, habitat
priority mute/resume, End, new owner session with no replay, connected-owner
negative, and separate crew-profile negative. Zero provider and model calls;
peer grant epochs unchanged; synthetic note absent from SQL; owned browser
job exited with zero remaining active processes. Spend $0.

Evidence: `.vance/evidence/company-letter-20261129-c/report.json`, desktop and
mobile screenshots, and owned-browser closure marker. Attempt A reached the
offline gates and failed waiting for an incorrectly assumed connected-owner
reply; fixed fixture to use the established connected word-chain reply.
Attempt B failed the strict zero traffic / SQL snapshot assertion, without
diagnostic differentiation; attempt C adds distinction without weakening it
and passed. Preserve both earlier attempt directories and do not infer their
cause. Attempt D independently repeated all six passing stages after formatting
the test; evidence is `.vance/evidence/company-letter-20261129-d`, including
`isolated-dom.json` with the exact JS source hashes and 21 passed guards.
The existing word-chain Chromium regression also passed seven stages,
including strict verified closure, in
`.vance/evidence/company-letter-word-game-regression-20261129-b`. The first
word-chain regression passed its six behavioral stages but its owned-browser
closure marker remained unverified (zero active job members but no signaled
root exit); it is preserved in
`.vance/evidence/company-letter-word-game-regression-20261129` and not counted
as a completed proof. No owner
content, physical clipboard, provider account, network loss
in a deployed habitat, human comfort or real crew trial was exercised. The
panel does not alter or accept the persistent queued-delivery, operational
priority, human-factors, or broad Batch C acceptance gates.
