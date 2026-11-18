# Avoid generating discarded proposal commentary

This continues the full updated VANCE goal from152be44/8a6cf00. The owner runtime
remains disabled, SMS allowance zero and public origin empty. All Batches A/B/C
remain open. This experiment uses only the existing signed CPU runtime, pinned
Qwen weights and synthetic accounts; no provider write, real audio or spending.

## Measured cost and contract

The retained v17 calendar correction fixture changes both date and clock time,
requiring inference instead of the deterministic date-only repair. Two scoped
requests took52.138/49.001 seconds. Provider-reported prompt evaluation took
22.247/21.891 seconds and output generation29.668/27.033 seconds. Each produced
115 tokens, including a description of the proposed event. These are complete
output totals, not a measurement of the description's token cost alone.

The SMS and shared voice handlers use plan.reply only when action is null. For a
non-null action they validate/compile the payload and render host-owned review,
clarification or saved status. Generating separate proposal commentary therefore
uses time and tokens without determining the owner's actual reply.

SYSTEM v18 asks the model to leave reply empty for a non-null action. Versioned
examples follow that contract. Ordinary conversation and missing-details questions
still require model-generated nonempty text; they do not become phrase tables.
The two-field envelope, action schema, payload, review, permissions, dispatch and
receipt renderer remain unchanged. There is no additional inference call.

The flat provider schema permits an empty reply string. The host parser accepts
it only with a valid listed non-null action, independently rejecting blank ordinary
replies, whitespace-only commentary, invalid text and malformed/unknown actions.
Nonempty legacy proposal commentary remains accepted and is still unused by the
host. This avoids adding a provider-specific conditional-schema requirement;
provider grammar alone is never treated as validation or execution authority.

## Evidence boundaries

Transport tests exercise empty commentary, malformed/unknown actions, invalid
text and exact wire action contracts. A shared voice-path fixture proves that
empty model commentary still yields a nonempty host review, cancellation of the
old proposal and a newly required approval. Existing nonempty-commentary tests
remain compatibility coverage.

The private comparison archives v17 request construction/parser and the exact
candidate sources. It uses the unchanged public calendar_scope_threads_v1 fixture,
60-second request budget and current shared host. The reference runs once; the
candidate repeats twice. Startup requests remain separate and counted. Ordinary
question, ambiguous contact, current uncertainty and mail-correction controls use
the existing voice fixture with its effective full Google capability envelope
recorded separately from the original. These are synthetic model/proposal checks,
not live sending, playback or handset evidence. Small sequential timing samples
cannot establish a general latency improvement or production acceptance.

Results, commands, source hashes and any harness failures are recorded in the
completed PROJECT_STATE checkpoint and private proposal-empty evidence index.
The original SMS journal, provider403, cold startup, voice-under-load failure,
physical listening, native channels, Hume, crew comfort and scale gates remain.

## Native results

Reference calendar2/2; candidate calendar4/4 across two runs. All four candidate
raw actions equal the corresponding reference actions, with the same wire tool
and variant lists. Initial output89→81 tokens; correction115→70. The reference
correction takes51.210 seconds versus41.068/40.345 for the candidate. Candidate
whole-turn reply-text median34.379/p9541.567 seconds,n4, versus reference
median40.514/p9551.667,n2. These small sequential samples include changed
instructions/examples and schema; they are not a general speed guarantee.

Candidate ordinary question, ambiguous-contact clarification, current uncertainty
and two-turn exact mail repair pass5/5 basic fixture checks. All non-null actions
have empty commentary; actionless replies remain generated text. The weather
reply honestly lacks access but adds an irrelevant scheduling offer. Basic fixture
success therefore does not establish cadence, personality or human acceptance.

The first driver then fails before status inference because its call omitted the
required suite argument. Preserve that source, exit1, report and audit. Its owned
model wrapper exits0/closes the port. A separate corrected driver explicitly
loads the unchanged changing-journal holdout:6/6 over two cycles, with two fixture
seeds separately counted. Saved proposed/uncertain/verified states beat stale
conversation history. No real provider receipt is created by these checks.

The two drivers make23 actual model requests: six warmup and17 evaluated.
Both prefixes initially hit the60-second budget; startup remains unaccepted.
Both model wrappers exit0/close their ports without forced stops. The candidate
source archive, raw-action equality audit, effective control envelope, original
fixture hash and status followup are preserved. No request deadline, permission,
provider access or owner configuration is relaxed.

## Final checks and unresolved voice failure

Focused53 pass before the fourth added regression. Four-file Ruff/format and
reasoning typing pass; whole-pilot typing retains the same57 old diagnostics.
The full suite was interrupted after601 completed IDs: its execution handle was
missing and no matching unittest process was live. The original log is retained
without a success summary. The36 exact remaining IDs then ran on unchanged
product sources. Combined coverage is637 unique IDs:634 passed, two existing
scheduler skips and one failed voice-watch case with its cleanup error. This is
not a green complete-run result.

The failing test_ignored_watch_is_bounded_and_has_no_transcript times out waiting
for voice-selected during120 synchronous control/audio exchanges. Handler cleanup
then misses its idle deadline and the test's temporary SQLite file stays locked.
Three isolated repeats pass with ChatReasoner.respond patched to raise if called;
zero calls occur. Those passes narrow the path but do not establish the cause,
remove the failure or accept voice reliability. It is distinct from the preserved
older analysis stale-media failure. Next trace control/Store/handler stages and
cleanup under bounded local load; do not relax timeouts, media freshness or fences.

Compile/dependency checks, established isolated wheel build,43 package byte
matches and actual ZIP parser/source/review/expiry smoke pass. An initial build
without isolation lacked bdist_wheel, so its missing-wheel smoke could not run;
both failures and the proper isolated rebuild are preserved. Owner environment
was not upgraded. No further unchanged-code broad model sweep is required.
