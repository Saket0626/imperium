# Company short word-chain game

The existing Company "Short game" branches supplied only a phrase to begin
a word chain. A subsequent ordinary word went into conversation reasoning;
there was no game sequence. The new isolated company_word_game component
implements a genuinely playable, opt-in, nonclinical word chain. It is
attached to credential-free offline owner Studio Company & memory, with an
explicit text-only panel. Connected Company retains its prior starter.

## Rules and user experience

- Closed commands: Short game, Game word followed by one token, Game stop.
  ASCII command matching is case-insensitive and tolerates one terminal
  sentence mark. Bare words, ordinary questions, mixed requests, stop,
  wait, human-contact/priority-mute, listening, memories, action and other
  Company controls are not intercepted.
- Start with moon, then the owner supplies a word beginning with N. Casual
  English letter chain only: one A to Z token of 2–24 letters; validates
  spelling shape, starting letter and reuse, not a dictionary or purported
  vocabulary verification. Non-ASCII, punctuation, missing/oversized
  explicit single token receives a private usage correction; no Unicode
  normalization/transliteration changes the owner's word. Multiword requests
  (including Unicode whitespace) stay outside the game command lane.
- One original deterministic versioned A–Z common-word response list.
  Avoid repeated user/assistant words, answer with a word beginning with the
  owner's last letter, prompt the next required letter. Eight accepted owner
  moves maximum. Wrong letter, invalid token or repeat does not consume a
  move. A depleted letter list, eight-move limit or explicit Game stop ends
  the game without pressure or automatic restart. Restart is an explicit
  new Short game.
- Butler/Robotic/Friend reply styles vary without changing rules, word
  choices, turn count, stop condition or state. No model/third-party
  dictionary, provider access, external work, proactive check-in, memory
  write, wellbeing inference or game-history collection.

## Component contract

VERSION vance-company-word-chain-v1. command(text) returns only a closed
GameCommand or None; reduce(state, command, profile) is pure and deterministic.
WordChain(session_id) is a private RAM-only controller with immutable bounded
state (next letter, at most 15 used validated words, at most seven committed
rounds). Host passes GameContext(session_id, scope, generation, eligible);
eligible means current authenticated allowed private Company game lane,
not supplied from owner/model text. prepare(text, context, profile) returns
a pending GameDelivery or None. Current session and scope are exact; newer
legitimate sequential generations may advance without requiring equality.
Stale or foreign requests cannot alter/retire newer state. A new turn while
an assistant move is still pending discards that unseen game, rather than
silently moving to its next letter.

GameDelivery is ephemeral and exact-object one-use, holds generation/scope
and literal reply only. presentable(delivery, current_context) checks current
binding, eligibility and exact pending object; a current observed scope,
eligibility or generation change retires the pending game. Only exact full
display/heard acknowledgment via complete commits proposed state; duplicate,
copied, stale, foreign or out-of-scope ACK cannot commit. retire(generation)
clears state/pending while retaining monotonically fenced generation; close
permanently clears this session, no reconnection restoration. Operational
status exposes only active/pending/round count/version/closed, no owner words,
session or scope identifiers. No SQLite or memory/model imports.

## Studio integration and privacy boundary

LocalVoiceSession._begin presently inserts the raw user text into messages;
generate and acknowledge/acknowledge_displayed persist a ready turn and
acknowledged assistant text. Calling the reducer only from
offline_owner.respond would therefore leak these game inputs/replies into
durable conversation history, contrary to their strictly temporary purpose.
Do not use that route for game words.

The implementation uses a dedicated authenticated **text-only** temporary
Word chain panel in credential-free offline Studio Company & memory, only
for the current unmuted owner account/Company context with no reviewed
dry-crew speech requirement or current conversation/work. Connected, crew
and carrier voice behavior is unchanged. The offline chat Short game starter
points plainly to this panel (no claimed game progress), which has explicit
start, one-word submission and stop. This ordinary navigation reply may
enter ordinary conversation history; the game panel itself never does. It uses a closed WS request/ack schema with exact unique
request ID, current Company scope, separately monotonic game generation
bound to the host session's current turn generation, and no model/tool call.
Require current session/owner/offline context, not busy, listening, finishing
capture or priority-mute/pending control. Return the exact temporary reply
only after current check. A matching one-use current request/generation/scope
and full displayed character count commits the move; no optimistic advance
or replay. State and current visible literal are transient only. No standard
journal turn, user/assistant messages, Activity, model history, metrics with
content or clipboard/repeat integration. No localStorage/sessionStorage,
browser raw-history persistence, analytics, or automatic restoration.
Ordinary conversation/Stop/interrupt/mic-start/priority mute, Company
scope/change/recall, privacy/forget/end/disconnect, and unexpected new
generation retire state and clear pending/visible panel. Human communication
controls keep priority. The panel becomes temporarily unavailable when Stop
is requested and reopens only after a strictly newer confirmed host
generation. Hiding the tab or collapsing the Company & memory panel also
retires this session-only game; an old panel nonce cannot retire a newer
game even within the same ordinary generation. If introducing a supported heard/voice lane later,
implement separate host presentation completion and generation fencing
rather than using an unverified text/synthesis ACK as heard proof.

The game remains optional and local. A browser fixture demonstrates a playable multi-turn chain, wrong word retry, explicit stop,
scope/private/mute/normal/end/rejoin, duplicate/stale ACK/no replay, empty
SQL messages/facts/activity/work deltas, zero model/provider, and literal
DOM without persistent client storage. A failed privacy or stale-delivery
case blocks integration. This is a nonclinical activity, not a wellbeing
measurement, identity inference or replacement for human contact.

## Verification

12/12 isolated reducer/controller tests passed (0.003 s) including exact
grammar and ordinary controls, Unicode/bounds, deterministic style facts,
playable multi-turn chain and reuse, list depletion/eight-round exit, no
game restart without explicit command, pending/unheard reply and current
generation, duplicate/concurrent ACK, stale command/foreign session, scope,
mute, interruption and ordinary-control retirement, reconnect no state,
and malformed context. Ruff/mypy pass. No local/model/provider/browser
work or owner credentials used in the isolated reducer test.

    $env:PYTHONPATH='prototype;prototype/tests'
    .\.vance\activity-env\Scripts\python.exe -m unittest test_pilot_company_word_game -v
    .\.venv\Scripts\ruff.exe check prototype/imperium/pilot/company_word_game.py prototype/tests/test_pilot_company_word_game.py
    .\.venv\Scripts\mypy.exe --follow-imports=silent prototype/imperium/pilot/company_word_game.py


Eight additional host-only PanelSession tests verify exact one-use frame
schema, binding, expiry, retirement, panel nonce replay and current-state
continuity. Eleven existing offline owner regression tests also passed;
31/31 Python tests combined. Nine deterministic DOM/V8 groups passed:
closed wire, explicit opt-in, exact literal display ACK, sequential
progress, stale-panel retirement refusal, ordinary/mute/hidden/end retire,
local invalid input, timeout/no replay, and no direct transport/storage.
Ruff passed all changed files; mypy passed both isolated components.

Actual disposable Chromium, real authenticated loopback WebSocket and
synthetic SQLite (no owner credentials, provider resources, model inference,
or actual speech):

    $env:PYTHONPATH='prototype;prototype/tests;ops'
    .\.vance\activity-env\Scripts\python.exe -m unittest test_pilot_company_word_game test_pilot_company_game_session test_pilot_offline_owner
    .\.vance\activity-env\Scripts\python.exe -u ops/test_voice_studio_company_word_game.py --chrome 'C:/Program Files/Google/Chrome/Application/chrome.exe' --output .vance/studio-company-word-game-20261128-6

Final fixture process exit 0, all seven stages in the ignored evidence
folder `.vance/studio-company-word-game-20261128-6/report.json`:

1. Offline ordinary Short game navigation and real playable panel: moon,
   nest to Tiger, wrong starting letter rejected with unchanged rounds,
   rain to Needle; confirmed literal display; no game-specific SQLite row,
   model request, thread history or browser storage changed. Desktop 1440px
   and mobile 390px screenshots visually reviewed (no overflow or mojibake).
2. Clear/restart and stale panel retire isolation; hidden tab, collapsed
   panel and Stop retirement, no automatic replay. Stop fence checked before
   exact host generation acknowledgment.
3. Scope transition to drycrew disallows panel; habitat provides a fresh
   game; priority human mute and Resume, then End retire it.
4. Fresh credential-free offline session has no replay.
5. Connected Company retains its existing starter; no new panel, forged
   game start cannot return a game reply.
6. Separate synthetic crew profile has active Company, but no game lane;
   forged start cannot return a game reply.
7. Strict Windows-owned browser job closure: 20 total descendants, zero
   active after acknowledged close, root exit code 0, no forced termination.
   Zero provider/model calls, no raw game words persisted, peer grant epochs
   unchanged, $0.

Earlier fixture attempts are retained, not counted as passes: base run
readiness alias referenced before script load; second/third auth observer
misread a type-less auth frame (diagnostic proved this, no host session);
fourth captured two real stages and exposed a Stop/restart generation race
(now fenced) and label encoding problem (now corrected/visually reviewed);
fifth passed five stages but used the wrong expected Friend crew on-response
and attempted fixture Store cleanup before closing the crew socket (fixed
with profile-independent exact context phrase and explicit owned socket
close). Each run's browser job verified zero active descendants; final run
verified the complete journey. These are local synthetic functional bounds,
not real-user companionship, audio, wellbeing or live provider evidence.
