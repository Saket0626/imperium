# VANCE local companion

**Current direction (2026-11-15):** The active pilot is SMS first. Use the portable service in `imperium/pilot` and the [SMS pilot guide](../docs/SMS_PILOT.md). It replaces desktop-per-message approval with signed owner SMS and scoped task approvals. The remaining document records desktop and historical workflows, not proof of live pilot acceptance.

VANCE is the working product name for the existing Imperium implementation. The master checklist tracks the product direction across personal, school, and business workflows.

## Local regression checks

From the prototype directory, use an existing Python interpreter with
`-I -S -B -W error::ResourceWarning` and run
`evidence/run_worktree_regression.py`. By default it keeps the historical
native package test pins. To run the disposable native package tests on the
current candidate, pass `--disposable-native-test-pins`. The output names the
mode and records the test input fingerprint. Disposable hashes do not
establish independent release review or signed-app readiness.

## Morning briefing

In the local companion, “Hey Vance, what happened overnight?” opens the
read-only briefing from current reviewed planning inputs. It identifies
overnight news, markets, business records, and completed work as unchecked.
A source-backed overnight report and delivery through Apple Messages are
pending.

## Business call handoff

The development lead-call worker accepts authenticated events through an
injected adapter. For a waiting caller, the worker checks the answered owner
leg, requires the adapter to brief that isolated leg, and then waits for
explicit acceptance from the same leg with a fresh challenge before bridging. The adapter checks
authorization immediately before dialing, briefing, and joining. It may
release only an owner leg it can still prove is unjoined. The live phone
adapter and call setup are pending.

An authenticated terminal receipt can resolve an uncertain handoff if it
matches the recorded call attempt, owner, destination, grant revision, and
the owner leg for a join result. Reconciliation cannot redial or transfer.

The development lead-priority worker evaluates an exact business, role,
destination, record version, priority, and expiring grant. Priorities outside
the automatic grant require a one-use review when the role permits review.
The configured adapter must compare the record version and recheck the grant
before writing. No live CRM adapter is configured.

## Voice interruptions

A verified voice interrupt invalidates pending audio from the current turn
on the worker that owns the call. A media adapter can also stop submitted
audio through the exact call and turn sequence while preserving newer
audio. An authenticated hang-up closes the local call before requesting
media stop. The live media adapter remains pending.

The development paired application can opt into a Messages-to-voice handoff
using an explicit voice configuration. The owner supplies call verification,
call and handoff authorization, and audio transport. Before handing off a
task, the paired application also requires an owner to review and approve
the exact routes and expiry through its development API. Revocation retires
the saved approval and any stale open review. The paired worker uses a
dedicated local speech session and checks both routes before submission.
Ordinary launches leave voice ingress disabled.

## Apple Messages conversation (historical)

Live Apple Messages use is paused. The following describes the historical development plan. The local companion
provides setup, permission review, and diagnostics. The development-only
`MessagesConversation` worker accepts an authenticated event from a future
adapter, binds it to a single approved conversation, and calls the existing
local assistant. It preserves a short in-memory context and stores receipt
identifiers and fingerprints in a private database to suppress replay.
The receipt distinguishes adapter acceptance from an unknown outcome. A
replayed event reports the recorded outcome without invoking the model or
submitting a reply again. Adapter acceptance does not prove delivery.

Direct professor-email requests can create one in-memory local review handoff
with the original wording and a live check of the Messages grant. A trusted
consumer must claim the exact route and event. Replacing the request or
retiring the grant invalidates the handoff, including after it is claimed.
The handoff grants no Canvas access or Gmail send authority. A configured
development owner exposes **Review Messages request** in the local approval
interface. It loads the original wording and uses the existing professor
workflow for separate source and exact-message approval.

The private controller accepts the claimed handoff token when configured
with a trusted in-process checker. The checker ties later Canvas reads and
Gmail approval to the current Messages grant. The token is separate from
carrier SMS provenance and grants no additional source or send permissions.
When an outcome callback is configured, an approved Gmail attempt can return
a status-only reply to its originating Messages conversation. The worker
rechecks the grant, reserves one outcome per request, and suppresses retry
after uncertain submission. Gmail acceptance and Messages delivery are
separate observations.

An authenticated `STOP` in the configured conversation records opt-out for
that route without sending a reply. If its database write fails, the worker
blocks further replies locally and asks the adapter to redeliver the same
verified STOP. The adapter owns retry timing and event storage across restart.
For ordinary receipt failures, the verifier must supply the original grant
on the verified event to enable redelivery. Preserve the grant and source
order across retries. The worker checks it against the current grant before
reservation. STOP may take effect immediately.
An uncertain submission remains eligible for receipt reconciliation.
Once saved, opt-out persists across restart and blocks pending source work
and reply dispatch at their next authorization check.
A trusted local owner must explicitly confirm resumption with a valid
grant. If the stopped grant is known, the owner must use a different grant.
When route management is configured, the local permissions interface shows
the current status and can pause replies without connecting a school or email
account. The native resumption sheet binds approval to the exact
opt-out and available grant, so a newer stop or changed grant invalidates an
open sheet.

Live Apple Messages transport and action approvals are pending. A
sender-filtered Shortcuts automation on an explicitly configured Apple device
is a candidate for a personal-device test. That test must verify the trigger
payload, locked-device behavior, exact reply destination, and iMessage-only
delivery. Apple Messages for Business requires an approved messaging provider,
experience review, and human support during business hours.

### Personal-device pilot acceptance

The owned Python launch accepts an injected worker factory and requires proof
of the exact route on its inherited owner socket. The standalone pilot accepts
route proof alone. The combined launch uses its own initialization profile and
requires matching Canvas and Gmail configuration in the same packet. A
Workspace professor pilot can select one institution from a pinned Canvas
catalog in that packet. A missing, unknown, or courses-only school prevents
the professor pilot from starting. A Calendar-only Workspace pilot uses a
separate packet with the exact route, epoch, publisher, and Calendar purpose.
Direct Canvas publishers also require all instructor-discovery scopes. The worker
creates a local review only when its native owner supports that workflow.
Messages-only launches report professor and Calendar reviews as unavailable.
These pilots reject unrelated launch profiles, including carrier SMS. Source
reads and sends still require separate approval. The current signed connector
pilot can verify Canvas, Google and Discord independently. The default package
excludes the development Messages worker. The owned Python pilot can exercise
the worker with synthetic transport. Before an iMessage pilot can use a native
package, verify the device route and review the packaged transport factory and
its exact inputs.

The pilot ingress verifier checks the conversation, direction, iMessage
transport, one-to-one status, stable event ID and current configured grant
before invoking the text reader. The resolver must establish those facts
from the transport. The verifier discards text if the grant changes during the
read. The worker checks authorization again when admitting a request and before
preparing or dispatching a reply. An opted-out route can
still accept a verified STOP and retry its receipt write.

A professor request such as “Help me draft an email to my accounting
professor” opens the local review with the original wording. Canvas
access and approval of the exact Gmail message remain separate.

To exercise the owned worker with the existing pinned local model and synthetic
Messages events, run this from the prototype directory with the canonical
absolute paths to the reviewed assets and manifest:

```sh
python3 -B -m tools.probe_messages_local_model "$REVIEWED_ASSET_ROOT" "$REVIEWED_RUNTIME_MANIFEST"
```

The probe uses disposable state and checks follow-up context, exact event
redelivery, supersession, receipt reconciliation and pause across restart.

The outbound adapter validates the grant identifier, dispatch identifier,
and nonblank reply of up to 2,048 UTF-8 bytes before preparing the transport.
It requires an endpoint for the exact conversation and refuses carrier,
unknown, group, foreign-route and fallback-capable endpoints before releasing
reply text. A verified submission and a verified delivery receipt are
separate observations.

### Interpreting the transport test

Apple documents sender and text filters and a setting for running automations
when locked. Those controls alone do not establish a stable inbound message ID,
a one-to-one conversation, or the transport used for a reply. Record each
capability separately as observed, absent, or untested. A sender match or a
successful Send Message action is insufficient to enable the adapter.

Use a synthetic negative control from the same test sender in a group
conversation. If the automation cannot distinguish that event from the
one-to-one test, stop before forwarding the body to VANCE. With a separate
test case for unavailable iMessage, verify refusal before submission. Include
an iMessage-labelled reply endpoint that could fall back to a carrier. The
adapter must also refuse that endpoint before handing it the reply text.
A successful submission with no delivery signal remains unconfirmed.

Apple's Messages extension receive callback applies while the extension is
active and only to messages sent using that extension. This callback cannot
supply background ingress for ordinary personal texts. Direct extension sends
also require recent user interaction, so they do not establish unattended
delivery. [Apple Messages send interaction requirement](https://developer.apple.com/documentation/messages/msmessageerrorcode/sendwithoutrecentinteraction)
[Apple Messages extension receive callback](https://developer.apple.com/documentation/messages/msmessagesappviewcontroller/didreceive%28_%3Aconversation%3A%29)

- [Apple Shortcuts communication triggers](https://support.apple.com/en-bh/guide/shortcuts/apdd711f9dff/ios)
- [Apple Shortcuts automation behavior](https://support.apple.com/guide/shortcuts/add-automations-apdfbdbd7123/ios)
- [Apple Messages for Business policies](https://register.apple.com/resources/messages/messaging-documentation/policies)
- [Apple Messages transport and fallback behavior](https://support.apple.com/en-ca/118433)

Run the following checks on the designated devices before attaching a transport
to the owned runtime. Keep the test record free of addresses, message bodies,
tokens and device identifiers.

1. Send the same synthetic text twice in the exact one-to-one conversation.
   Record whether the trigger exposes two distinct stable event IDs and proves
   the receiving account, sender, conversation, direction and transport. Repeat
   the test with the receiver locked and after restarting it. Replay one
   verified event and confirm it produces no second reply.
2. Use the same sender in a group and exercise an outbound message on the
   receiving device. Both controls must be refused before any content reaches
   the worker. Apply the same check to a carrier message if the test setup can
   generate one without changing account permissions.
3. Send a synthetic reply and verify its exact one-to-one destination and
   iMessage transport. Check delivery independently of action completion. Then
   exercise the unavailable-iMessage case and confirm pre-submission refusal
   with zero carrier sends. A device setting alone does not prove the
   automation's behavior.
4. Submit STOP, restart the receiving worker, and verify that another ordinary
   request produces no reply. Check local status before configuring a fresh
   grant. Setup should report the pause and the need for a new grant for that
   conversation. With a fresh grant, explicitly approve resumption and verify
   that replaying the old request produces no reply and a new request can
   proceed.

Record the OS and adapter versions and an outcome of observed, absent or
untested for each capability. If the trigger cannot supply route and event
proof, leave the worker disconnected. If the reply can submit over an
unverified transport, leave dispatch disabled. A verified iMessage submission
without a receipt remains unconfirmed for delivery.

## Canvas, Gmail, Calendar, and Discord configuration check

From the prototype directory, check the four read-only connector configurations
against the reviewed release and the signed app’s entitlement export.

```sh
python3 -m tools.provider_readiness /ABSOLUTE/RELEASE REVIEWED_RELEASE_SHA256 \
  --require-connector-pilot --canvas-institution SCHOOL_KEY \
  --canvas-entitlements /ABSOLUTE/ENTITLEMENTS.plist --require-canvas-entitlements
```

For a catalog-backed release, pass the exact school key. For a release with
one directly configured institution, omit that option. Gmail inbox and Calendar
are checked separately. Exit 0 confirms configuration and matching entitlement
entries. If the pilot includes the signed Discord verification command, add
`--require-discord-installation` to the same preflight. This requires the
reviewed release setting. Live authorization still requires the provider flow.
If preflight reports `missing-selected-institution`, run it again with the
exact school key from the reviewed catalog. The callback entitlement check
can then identify the host that belongs to that school. For a strict
entitlement check, select the school before interpreting an empty host list
or comparing an entitlement export. This also applies to instructor-only
preflight.
Exit 2 reports missing configuration or entitlement coverage, and exit 1
means the inspection refused its inputs. Live account consent and the first
approved reads still require separate verification.

If all providers are configured but the entitlement check reports
`missing-entries`, compare the listed callback host with the entitlement
export from the reviewed app for that school. An export for another school
cannot satisfy this check.

For Canvas sign-in, use macOS 14.4 or later and verify the signed app and the
callback site's association for that app's exact identifier. The HTTPS authentication callback requires an exact
`webcredentials:<callback-host>` entry in the app’s associated domains.
Check the matching association published by the callback host over HTTPS, then
exercise the exact host and path through the signed app's browser return.
The local entitlement export only confirms the app-side entries.
[HTTPS authentication callback](https://developer.apple.com/documentation/authenticationservices/aswebauthenticationsession/callback/https(host:path:))
[Supporting associated domains](https://developer.apple.com/documentation/xcode/supporting-associated-domains)

### Connector pilot acceptance

Use the independently reviewed release and the corresponding signed app.
Record the release digest and one outcome per connector. Keep account names,
authorization URLs, callback data, and provider content out of the test log.

1. At first launch, verify that the configured Canvas, Google Workspace, and
   Discord controls are available and each opens its own provider consent
   flow. Decline each consent screen once. Verify the app reports the decline,
   allows a fresh attempt, and leaves other connectors in their existing state.
2. Authorize Canvas for the selected institution. Verify the institution and
   account shown before separately approving a course list read. Canceling
   that read should leave sign-in intact and return no course content.
3. Authorize the configured Gmail inbox and Calendar purposes. Check the
   account and granted purposes before each first preview. If only one purpose
   is granted, verify that the other preview stays unavailable. An inbox
   preview does not authorize Gmail sending.
4. Authorize Discord. Verify the exact setup reports provider approval.
   If the release also enables signed installation verification, check its
   receipt separately. Declining sign-in during installation verification
   should retire that attempt and offer Verify Discord installation again.
   Use matching publisher and desktop versions for this status. OAuth approval
   alone supplies no ongoing Discord feed.

Record any blocked step with the missing input or provider response category.
Keep live acceptance open wherever the signed app or provider behavior was
unavailable.

## Professor-email pilot configuration check

From the prototype directory, run the read-only preflight against the
independently reviewed release and an entitlement export from the signed app.

```sh
python3 -m tools.provider_readiness /ABSOLUTE/RELEASE REVIEWED_RELEASE_SHA256 \
  --require-professor-pilot --canvas-institution SCHOOL_KEY \
  --canvas-entitlements /ABSOLUTE/ENTITLEMENTS.plist --require-canvas-entitlements
```

For a catalog-backed release, use the exact school key. For a release with
one directly configured institution, omit `--canvas-institution`. Exit 0
means the release includes Canvas instructor discovery and Gmail sender
configuration, and the supplied export matches the expected callback host.
Exit 2 reports missing configuration or entitlement coverage. Exit 1
indicates that inspection refused the inputs. The report covers configuration
and entitlement entries. Signed app provenance, provider consent, and an
exact-message send still require their own verification.

## Paired Chrome navigation setup (uninstalled development stage)

The optional paired server now has a private fixed-path configuration publisher
and explicit startup entry point. This code does not install an extension,
register a native host, connect an account or request screen access. The default
`imperium.web` command still uses the earlier OS launcher.

From this directory, stage a fresh **uninstalled** review bundle:

```sh
/usr/bin/python3 -m imperium.native_setup --output /ABSOLUTE/NEW/BUNDLE --config-directory "/CANONICAL/PRIVATE/APP/AREA/native"
```

Only a fresh public development identity is stored. Its newly generated private
key passes through local subprocess pipes/memory without a private-key file;
physical memory erasure is not promised. The generator never reads existing
keys. `CHECKSUMS.json` covers the bundle; its README records exact setup and
rollback steps. A partial failure may leave an incomplete directory without a
checksum manifest; do not install it. Nothing is copied into Chrome's directories.

The bundle's `start-imperium` takes one fresh absolute synthetic state directory,
prints a loopback URL and publishes a rotating private transport token outside
the project. Parent directories must already exist; final private0700 creation,
symlink refusal and a single-publisher lock apply. Ctrl-C/SIGTERM normally clean
up; SIGKILL can leave stale files. The nonsecret lockfile persists across restarts.
`native-host` takes only Chrome's origin and quietly refuses mismatched origins.
Both wrappers use a fixed isolated interpreter and current Python-source hashes.
An added/changed package file requires a newly reviewed bundle. A stray file
(such as .DS_Store), compiled module or subpackage also makes the guard refuse;
only the unused __pycache__ directory is exempt. This is a source
change check, not protection against hostile code running as the same user.

Human approval is still needed before enabling Chrome Developer mode, loading
the unpacked navigation-only extension, registering its exact native host, and
performing any real browser validation. No page reading, accounts, screen capture,
reservation, order, payment or full personal-agent acceptance is implied.

A standard-library Python local typed companion with a single conversation and
message composer. Existing sources, permissions, evidence, profile, speech and
synthetic broker controls are preserved inside Tools & context. Local Qwen inference is connected to chat;
the model can select closed read-only context tools, while side effects use separate host controls. The explicitly requested
fixed DoorDash homepage launch uses a separate host-controlled action. The research gate closed
before implementation. Explicit typed-text speech clips use the installed system
voice; selected WAV files can be transcribed locally into an editable chat draft.
Explicitly selected small .ics snapshots can be parsed and reviewed in the chat.
Microphone capture has an explicit permission-gated prototype control; live hardware behavior remains unverified. Private
accounts, model-driven task execution, native automation and real bookings also
remain unimplemented. Use disposable synthetic
inputs for task/file experiments. Conversation history lasts only for this server
session; Stop and Clear discard it.

Run from this directory (the browser DOM regression test also uses the existing
`node` executable; the Python application itself uses the standard library):

```sh
python3 -m unittest discover -s tests -q
python3 -m imperium.cli status
python3 -m imperium.cli inspect --limit 50
python3 -m imperium.cli demo
python3 -m imperium.web --port 0 --state /path/to/empty-synthetic-directory
```

Open the printed loopback URL for the shell. CLI state defaults to `.state`;
choose a fresh directory with `--state` before the command when isolating runs.
`demo` creates a new synthetic booking intent each time, grants fixture
capabilities, stores canaries and records one simulated provider effect.

Individual CLI commands include grant, prepare, admit, issue, reconcile, show,
revoke, remember, recall, forget, load-syllabus, plan and check. Use
`python3 -m imperium.cli COMMAND --help` for fields. Prepare freezes an intent
without an effect. Admit and issue are explicit later transitions. The bundled
syllabus is a closed three-line conditional fixture, with an exact UTF-8 hash/span
citation. A selected token is fixture data, not a live course date or general NLP.
The scalar checker uses bounded exact arithmetic and a declared input profile.

`inspect --limit 1..100` returns bounded grant/task/memory/source metadata and
explicit truncation flags. It excludes source and memory text. Eligibility
reflects current generations and known restore quarantine. Task `stored_outcome`
is historical: use show/reconcile for selected-task evidence. Inspection does not
issue an operation or clear quarantine. The browser provides a fixed-limit
Inspect button and labels selected-task evidence separately from command results.

The broker persists grants, tasks, snapshots and synthetic memory in SQLite.
Provider witnesses occupy an independently committed database. A cooperating
advisory lock spans the short issue-to-publication path; it does not isolate a
hostile same-user process. Real network calls need a separate cancellation and
in-flight outcome protocol. A committed-witness is one matching simulated ledger
record, not a fulfilled reservation. Interrupted issued operations reconcile and
are never automatically submitted again. Historical receipts do not establish
current fulfillment. Forget filters retrieval and is not physical purge.

Known restore quarantine is explicit; arbitrary undetected database replacement
is outside this prototype's guarantee. Plaintext synthetic data, synchronous
settings and process-death tests do not establish encryption or power-loss
durability. No private file index or account connection is enabled.

The development server binds127.0.0.1 only. Its launch value stays in bootstrap
HTML, out of URLs/logs. Exact Host/Origin/Fetch Metadata/session checks, a bounded
closed JSON profile, canonical Content-Length and fixed command dispatch restrict
browser requests. Another local program can read bootstrap HTML: this is page
policy, not hostile-process authentication or a private capability. Do not expose
the fixture server externally. HTTP/2 is unsupported and refused. Accepted reads
have a one-second inactivity timeout and four-worker cap; these are not a total
request deadline or flood protection.

## Observed validation

All78tests passed on both installed runtimes: Python3.9.6 in20.634s and
Python3.14.7 in20.430s. Exact outputs are in evidence/tests-python39.txt and
tests-python314.txt. Coverage includes real child-process exits after returned
SQLite commits, separate-process lock contention, grant generations, revoke,
expiry, restore quarantine, receipt corruption, provider epochs, memory canaries,
metadata bounds and raw malformed HTTP. These are fixture checks, not live
provider, host power-loss or production security certification.

The primary agent opened the actual browser with disposable state: ungranted
Prepare refused; demo produced a matching witness; revoke preserved historical
evidence; empty/populated Inspect excluded memory values; typing .5 then Enter
returned equivalent. Selected task evidence remains explicitly labeled when a
checker result replaces the command status. evidence/ui-browser.png captures the
actual narrow viewport. Reduced-motion CSS was inspected; a changed preference
and formal contrast/responsive audit were not exercised. The test server stopped
and temporary state was disposed.

Earlier failed tests are retained in evidence/test-run-75-pending.txt as historical
failure evidence. The canonical length oracle, long header conversion, timeout
exception differences and client abort handling were corrected before the passing
runs above. See evidence/validation.md and the Obsidian Implementation Journal
for limitations, ownership and subsequent work.


## Selected synthetic file import

The CLI now exposes `import-fixture --directory DIR --name BASENAME --source ID
--revision LABEL --grant GRANT`. It reads one explicitly selected synthetic UTF-8
file, never a directory scan. The broker checks the current source-fixture grant
and restore quarantine before opening, retains cooperating ownership during the
bounded read, then rechecks the generation/store before atomically storing bytes
and acquisition metadata. No generic file-import endpoint was added to the web
server.

A receipt binds the selected basename, opened identity and raw SHA-256 to the
source ID. Its revision is a caller label, not a filesystem version. Metadata
stability does not prove a coherent instant snapshot; root ancestors are trusted
fixture configuration. Byte limits do not establish an I/O deadline. This is not
private-file indexing or an OS sandbox. The reader refuses multi-link files, invalid directory inputs and noncanonical
root spellings. Detected changes or replacements are rejected. Independent tests
verify that digest mismatch and acquisition write failure preserve the previous
source/receipt and that regrant does not reactivate stale imported data.

The integrated adapter suite passed all98tests on both installed interpreters,
with ResourceWarning enabled and no warnings: Python3.9.6/20.476s and
Python3.14.7/20.284s. See evidence/tests-import-python39.txt and
 tests-import-python314.txt. A disposable selected-file run is captured in
 evidence/selected-file-demo.json: source-driven Friday, ineligible after revoke,
and no booking effects. The temporary state was disposed. The78-test logs above
remain the historical pre-import baseline.

## Managed local chat checkpoint

Open the browser shell and click Start local AI. The runtime verifies the pinned
model and42extracted runtime payloads, uses fresh project-specific config/cache
and a disposable local request token, and checks that tools/proxy routes refuse.
No provider key is needed. No downloads, shell commands from model output or
cloud fallback are performed. Stop cancels current model work and clears chat;
Clear discards session history and late replies without changing broker memory.
The local token/loopback/config settings are not an OS sandbox.

Provisioned artifacts remain in ignored .runtime-review/; public pins/digests and
licenses are documented in evidence/model-artifact.json/runtime-archive.json. A
checkout without those artifacts fails closed; no automatic installer is shipped.
The server reads /etc/llama.cpp/config.ini metadata and refuses if present. It
uses fresh XDG_CONFIG_HOME/LLAMA_CACHE and does not repurpose HOME.

Previous companion checkpoint:117testsPASS on Python3.9.6/28.818s and3.14.7/28.513s, with
ResourceWarning enabled and no warnings. Logs tests-companion-python39.txt and
tests-companion-python314.txt. Independent framing review found a TE+CL prefix
admission bug; the fix rejects ambiguous framing and preserves valid purechunked
responses. Four review tests and all other tests now pass.

Actual managed model/chat pilot retained the synthetic name TestHarbor across
turns and declined a real-booking request. Browser validation independently
verified context across refresh, clearing excludes that name, in-flight Stop
discards late replies and restart answers again. Raw model replies remain data,
not proof of correctness or authority. evidence/managed-chat-pilot.json and
companion-browser.png preserve observations. Initial4case source-extraction
pilot remains separately recorded; do not add its cases to the117test count.


Current component checkpoint: 148 tests pass on both installed runtimes with
ResourceWarning enabled and no warnings: Python3.9.6/31.188s and3.14.7/30.664s.
See evidence/tests-source-speech-python39.txt and tests-source-speech-python314.txt.
This is component/integration evidence, not the deferred complete personal-agent
acceptance check. Gmail, Canvas, full day planning and live actions remain open.

Ask a study source loads only a bundled synthetic fixture and requires a current
source grant. The model reads the complete bounded source; answers include an
exact quote and UTF8-byte citation. Missing evidence yields an explicit refusal;
revocation/replacement during inference discards the result. A present quote is
not proof of correct interpretation. Source replies do not enter chat history.
Actual synthetic browser evidence: evidence/source-browser.png; longer-source
and missing-evidence failures/refinements remain in the source-model JSON files.

Native file-only speech is available as imperium.speech_output.render(text),
using the already installed Samantha voice. It returns validated mono PCM WAV
bytes and removes its temporary file. The suite generates one synthetic clip;
it does not play audio, open a microphone or prove absence of system networking.
Spoken conversation, transcription and wake word are not yet implemented.

Planning time foundation: `imperium.planning_time` preserves date-only values,
rejects missing local times, requires explicit resolution of repeated local
hours, and returns UTC instants for elapsed-time calculations. This strict
seconds-only profile is not an ICS parser or a day planner; fractional seconds
and other unsupported source forms must stay unparsed.154tests now pass on both
installed runtimes,3.9.6/31.495s and3.14.7/30.993s, without ResourceWarnings.
Independent review of the new boundary is pending. See the planning-time test
logs; the complete personal-assistant acceptance check remains deferred.


## Source-backed synthetic day proposal

The Day plan card builds a deterministic proposal from the bundled synthetic
December 3, 2030 note. Fixed commitments stay unchanged; splittable work fills
whole elapsed UTC minutes, earliest deadline then supplied priority. Unknown
durations/deadlines, blocked items, capacity deficits and fixed conflicts stay
visible. `all_placed` concerns flexible work; `feasible_day` additionally requires
no fixed conflict. Neither means work was performed or that the plan is optimal.
The source adapter checks the current grant and source revision before publication.
Revoke clears the browser view and refuses further proposals. No model, accounts,
calendar writes or applications are involved. See `tools/demo_day.py` and
`evidence/day-demo.json`; `evidence/day-browser.png` shows the actual browser result.

CLI: grant `day source-fixture`, then `load-day-fixture`, then `plan-day`; use
`revoke day` to invalidate it. Use a disposable `--state` directory for experiments.
The default demo preserves the historical class and quiet interval, places 300
accounting minutes and 140 essay minutes, leaves 100 essay minutes unmet, and
keeps the 450-minute internship goal blocked. Scheduling proves no fulfillment.

Latest full component/integration checkpoint:170tests PASS on Python3.9.6/31.843s
and3.14.7/31.351s with ResourceWarning enabled and no warnings. Exact logs are
`evidence/tests-day-python39.txt` and `evidence/tests-day-python314.txt`. Independent
planning-time review added historical second-offset coverage; no product failure
was found. Separate source/day/UI review is in progress. The complete final
personal-agent acceptance check is still deferred, and live connectors, persistent
personal context, spoken conversation and real action adapters remain unfinished.


## Inspectable obligation candidates

The Review obligations panel loads only its bundled synthetic course note and
uses the existing local AI to suggest separate exam-sitting, registration-deadline,
assignment-due, reply-needed or action-request candidates. Quotes bind exact UTF8
source bytes; the complete note is also inspectable. Each item remains unverified
and ineligible for scheduling. No account, normalized date, signup, submission or
action is inferred. No candidates returned does not prove no obligations exist.
Revoke clears candidates, the full source and evidence; stale inference is refused.
Stop discards pending results and stops the managed local model.

Three synthetic model cases exposed prompt-sensitive date and optional-reply
omissions; all baseline/refined evidence is retained. They are a small pilot,
not broad reading reliability. See evidence/obligation-model-*.json and
obligation-pilot-review.json. Full177component/integration tests PASS3.9.6/31.754s
and3.14.7/32.439s, ResourceWarning enabled/no warnings, after source-day error-path
publication fix and complete-source UI integration. See tests-obligation-ui logs.
Actual browser evidence: evidence/obligation-browser.png. Private Gmail/Canvas,
persistent personal context, confirmation/admission into plans and the complete
final personal-agent acceptance check remain unfinished.

## Persistent synthetic profile and bounded retrieval

The Saved preferences and goals panel stores explicit synthetic statements in
local SQLite, partitioned by a logical host/account tuple. Reopening active
storage preserves its grant generation. Updates require an explicit prior id;
forgetting excludes one row and revoking excludes that grant's generation.
Re-enabling after revocation does not revive old records. Inclusive date windows
use the date you supply. The browser defaults to a synthetic workspace, not an
OAuth-connected account. The development review server uses disposable state;
normal persistence requires retaining the selected state directory.

CLI commands `profile-author`, `profile-list`, and `profile-forget` support explicit
host/account partitions. `tools/demo_profile.py` verifies the lifecycle across
separate CLI processes. Metadata-only inspection and source-derived obligation
admission are not implemented. Profile text is plain local SQLite; logical
exclusion is not physical purge or an OS security boundary.

The new ProfileAnswers component is backend-only and currently returns model-
selected saved records with deterministic labels. A measured free-form pilot
incorrectly answered zero submissions from a goal saying no submissions were
confirmed. The revised path accepts only record ids, renders exact saved text,
and labels goals as completion untracked. Both pilot results are preserved.
Record relevance and human-authored statements remain unverified; this is not
complete personal-assistant reasoning or completed-action tracking. It reads the
whole bounded eligible snapshot and rechecks both content and store epoch after
inference, including inference failures. No profile context enters chat history.
The browser chat and day planner do not yet use these saved statements.

Latest working-tree checkpoint:193tests PASS Python3.9.6/34.016s and3.14.7/33.727s
with ResourceWarning enabled and no warnings, including the overlapping-open
regression. Exact logs: evidence/tests-profile-final-python39.txt and
 tests-profile-final-python314.txt. Snapshot/retrieval independent review remains
pending; the overall personal-agent build and final acceptance are unfinished.

## Source-quoted reviewed planning controls

The browser now lets an explicit reviewer choose a quoted obligation candidate,
read the complete synthetic source, and supply all planning fields. Model titles,
roles and time interpretations are not admitted automatically. Unknown conditions,
exam signup, time or work duration remain ineligible. The local store has no
account partition and does not authenticate who checked the acknowledgement.

The CLI has `review-admit --id UUID --citation JSON --quote TEXT --human JSON`,
`review-inspect --limit 50`, `review-read --id UUID`, `review-propose --id UUID
--now ISO --until ISO`, and `review-forget --id UUID`. Read/propose accept repeated
`--id` flags. Times require explicit seconds and a known UTC offset. See
`imperium/reviewed_inputs.py` for the closed fifteen-field human schema and
`tools/demo_reviewed_obligations.py` for a disposable synthetic example.

Admission rechecks exact current UTF-8 source bytes and grant generation inside
the same store transaction as insertion. Identical UUID retries reuse the row;
changed bodies require a new id. Forget excludes retrieval without purging bytes.
Metadata inspection is bounded and reports truncation. Related selected records
with the same work key and role require explicit selection rather than choosing
one automatically. Proposals cover selected current rows only; they perform no
calendar writes, registration, completion tracking or other actions.

Development evidence: 228 component/integration tests passed on Python 3.9.6
(40.225s) and 3.14.7 (39.613s); logs are
`evidence/tests-reviewed-controls-python39.txt` and
`evidence/tests-reviewed-controls-python314.txt`. The actual local-model/browser
synthetic trial is in `evidence/reviewed-browser-proposal.txt` and
`evidence/reviewed-browser-unknown-signup.txt`. A 15-minute preparation task was
placed using manually supplied year/timezone/duration. An exam with unknown signup
was retained but not scheduled. No Gmail/Canvas, personal files, real signup or
full final acceptance was exercised. Independent browser/control review remains
pending at this checkpoint.


## Companion workspace layout

Conversation, speech and day proposals now sit in the primary workspace, with
source/review/context cards alongside on wider screens and stacked on narrow
screens. Anchor navigation and a skip link preserve keyboard access. Current
control ids, labels and source events are retained. The lab stays a closed
advanced disclosure. This is an interface pass over existing capabilities, not
new account access or Hark's cloud execution.

An independent DOM-double review reproduced Admit staying visibly enabled after
Clear unchecked its acknowledgement. The submit guard already refused that
state. Repainting after reset fixes both Clear and candidate replacement; the
regression and the actual browser clear/revoke paths pass. Differential evidence
is in `evidence/reviewed-clear-regression-differential.json`.

Full development suite: 229 tests PASS Python3.9.6/40.853s and
3.14.7/40.076s; logs `evidence/tests-companion-layout-python39.txt` and
`tests-companion-layout-python314.txt`. The 528px browser view has no horizontal
overflow and all navigation targets exist; day build/revoke still works. The
rendered active button text/background contrast sample is 5.055:1. These are
limited checks, not full accessibility conformance or rendered desktop proof.
The independent layout review is pending. The full personal-agent build and final
acceptance remain incomplete.


## Current interaction: one chat

The human's latest instruction replaces the multi-card workspace as the main UI.
The main screen is a ChatGPT-style conversation and composer; Tools & context is a
closed nonmodal drawer. New chat and Stop stay visible. Enter sends, Shift+Enter
inserts a line break, and IME composition is not submitted on Enter.

A valid explicit Send starts the local model when stopped, waits for readiness,
and sends that message once. Opening the page still does not start inference.
Clear invalidates the message but may leave the local model loading/running;
Stop invalidates both message and model generations. A current model-status
response may update after Clear, while the cleared message is never submitted.
A response from before Stop cannot restore its status or reply.

Observed real browser: stopped → Send → loading → actual local reply; New chat
during startup discards that message after the model becomes ready; Stop during
a request discards the reply. All prior element ids remain, the drawer opens, and
the 528px view has no horizontal overflow. Exact screenshot:
`evidence/chat-only-response.png`. No general computer execution or account access
has been added merely by changing the interface. Those remain part of the build.

230 tests PASS Python3.9.6/40.193s and3.14.7/39.816s with ResourceWarnings enabled,
none reported, plus the final two scoped Node lifecycle regressions PASSboth
(.209s/.195s). The new isolated script driver checks empty-input/no-start,
Clear-before-start-response, Stop-before-start-response, normal one-start/one-chat,
late reply after Clear and Clear during loading. The first harness invocation
used the wrong cwd, then a missing CustomEvent mock was corrected; neither was a
product defect. Independent single-chat review is pending: Cursor's native input
surface stopped accepting dispatches with noWindowsAvailable, so no review use is
claimed for that unconfirmed instruction. Existing earlier reviews stay valid
within their recorded scopes. Full final acceptance remains pending.

### Read-only tools from the main chat

The main composer now uses `agent-chat`: one bounded local selector can read
currently granted reviewed obligations, propose the next 24 hours from those
inputs, read synthetic saved preferences/goals, or describe actual capabilities.
Host code formats tool replies with inspectable evidence. No browser, shell,
account, memory-write or transaction tool is exposed. Source-derived tool output
is excluded from subsequent model history; source/profile snapshots are rechecked
before publication. Ordinary generated prose is not guaranteed semantically true.

Full 247 tests pass on Python3.9.6/41.237s and3.14.7/41.732s, with ResourceWarnings
enabled and none reported (`tests-agent-chat-python*.txt`). Peer regression caught
a late Stop note after New chat; preserved failing logs and final passing logs
are separate. Live local-model trials include an initial wrong context-versus-day
selection, then two successful planning retries after prompt clarification, exact
saved statements, unsupported-action disclosure and revoke exclusion. These few
synthetic cases are not a routing benchmark or the final personal-agent acceptance.
See `evidence/agent-routing-failure-context-instead-of-day.txt` and
`agent-chat-day-after-refinement.txt`. All real account/computer adapters remain
unfinished; the complete final check has not run.

### Explicit public browser launch and measured selector formatting

Typing `Open DoorDash in Chrome` (or one of the other fixed supported phrases)
prepares and launches only `https://www.doordash.com/` in Google Chrome. This
bypasses inference and does not start the model. It accepts no arbitrary URL,
command, app or private browser read. Same-operation replay does not dispatch
again; Clear/Stop cancel unsent operations. A launch already dispatched cannot
be rolled back. Operations are bounded to 64 per server lifetime and old IDs
are refused after restart. Exit zero reports launch-requested, with page,
origin and session unverified. One actual chat trial returned that result while
local AI stayed stopped; `evidence/browser-chat-launch.png` is the observed UI.
This is not the final DoorDash/login/ordering scenario.

The local selector now uses a fixed host-owned JSON schema and stronger
negation/quotation/current-intent instructions. The host still validates output
independently, and native model tool execution stays off. Baseline 24 synthetic
cases produced 21 valid formats and 18 expected intent sets; six-case diagnostics
preserve malformed keys and wrong legal tools. Retesting after refinement gave
24/24 on that tuned set and 8/8 on a separately authored first-run sample. These
small intent-family samples execute zero tools and do not establish temporal
correctness, population accuracy or real fulfillment. Exact fixture/selector
hashes, raw outputs and exclusions are in `evidence/chat-intent-pilot-*.json`.
`tools/pilot_chat_intents.py` explicitly runs this local-only diagnostic.

Full 258 tests pass on Python3.9.6/43.171s and3.14.7/42.104s with ResourceWarnings
enabled and none reported; `tests-browser-selector-python*.txt`. Browser tests
use injected launcher children only. Independent browser review found no
concrete defect and did not run Chrome; selector-channel review also found no concrete defect and added no regression test; neither review reran the full suite or model pilots.
The full personal-agent build and complete final acceptance remain unfinished.


## Selected text in the single chat

Use **Attach text** to choose one small UTF-8 `.txt` or `.md` file, then read
and accept its per-file local-use disclosure. Choosing alone stores nothing.
The acknowledged bytes, hash, basename label and scoped source grant commit in
one local transaction. This grants no folder watch, account connection or path
access. Consent flags are cooperating UI assertions, not human authentication
or OS containment. Sources can contain instructions; those remain data.

Ask a question while the attachment is selected. The main response displays an
exact source quote; local model interpretation stays inside the closed evidence
section and is unverified. Matching a quote does not prove a complete or correct
interpretation. Complete-source Q&A currently accepts at most 5000 bytes; larger
stored texts are refused, never silently cropped. Stored payloads are at most
16 KiB in at most 16 codepoint-safe UTF-8 chunks. Some multibyte texts below that
byte cap still cannot fit those chunks and are refused whole. Rare Unicode
whitespace rules differ between the browser and server validators; no universal
parity claim is made. Only `.txt`/`.md` are supported, not PDF/email/account sync.

Type **show saved texts** to inspect metadata and choose **Use in chat** or
**Forget**. These commands do not start the model. Saved texts survive a server
restart. Forget excludes retrieval and clears this page's conversation, but does
not purge stored bytes or backups. New chat detaches; Clear/Stop invalidate
uncommitted transfers and pending replies, while committed sources remain saved.
Use the list to resolve an uncertain upload receipt before retrying.

Session24: **285 tests pass** on Python3.9.6/45.604s and3.14.7/45.073s with
ResourceWarnings promoted to errors. Includes isolated Node execution of real UI
scripts, HTTP framing/auth/caps, transaction rollback/replay/revoke/quarantine,
and cancellation/race checks. Live browser trial used only
`fixtures/selected-chat-note.txt`: explicit picker/acknowledgement, local answer
for due date and unconfirmed signup, restart/list/use, then forget with disabled
Use control. Model stopped at handoff. The complete final acceptance check has
not run, and the overall assistant is incomplete.


Selected-source obligation review: type **find obligations in this text** (or
**find deadlines in this text**, **review this text for planning**, **plan from
this text**) while a saved text is selected. **Organize my day** and **make a
study plan** with an active attachment also start this source-review step. This
shows up to six source-quoted candidate obligations and original date wording;
it does not admit or schedule them. Titles/roles/completeness are unverified.
A full reviewed date/timezone, applicability, signup requirement and work estimate
are still needed before a day plan. Conversational admission is available through the host-bound review flow below.
The general read-only selector schema gains no write capability. Complete source
and quotes stay out of its conversation history.

Session25: **295 tests pass** Python3.9.6/46.254s and3.14.7/45.692s with
ResourceWarnings promoted to errors. Eight injected-runtime candidate tests cover
success/error after Clear/forget, quote/time validation, source-size bounds,
no profile/planning writes, unresolved admission ineligible and stale-source
planning exclusion. HTTP and actual UI-script tests cover exact command fields,
no-selection/late-clear and selected planning routing. Actual synthetic local
model returned the essay's complete date/time quote plus separate unconfirmed
signup requirement. A partial component planning-route trial produced review
candidates, not a day plan. Full acceptance remains unrun. Both disposable selected
sources were excluded and model stopped at handoff.


## Conversational review and planning

After extraction type **review candidate 1** (or use its Review in chat button).
Answer the questions in chat. **Use suggested title and role** explicitly accepts
those displayed labels; the model does not approve them for you. Supply full
explicit dates and offsets when known, applicability, signup requirement and work
minutes. **Keep unresolved** retains unknowns and produces an ineligible review.
**Preview review** writes nothing; a separate **confirm review** saves the displayed
current version. A bare yes only answers the current question. Signup cannot be
marked confirmed through this conversational path.

**Show reviewed planning** inspects up to 50 current saved inputs without starting
the model. **Plan reviewed inputs** proposes the next 24 hours from current saved
reviews, without a model, calendar write or task execution. An open draft is excluded.
Missing facts, capacity conflicts and stale sources remain visible. Current batch,
version and source checks reject stale confirmation. Reopening an already saved
candidate in the latest extraction batch reuses its current receipt; this is not
global deduplication across extractions or sessions. Forget removes retrieval
eligibility rather than purging storage. Failed receipts require inspection before
retry. UI acknowledgement is not human authentication or OS containment.

Session26 core: **322 tests pass** Python3.9.6/48.097s and3.14.7/47.495s,
ResourceWarnings errors/none. Actual synthetic file review showed no new row before
confirm, then an unresolved saved row, followed by exclusion after source Forget.
Direct planning with the model stopped excluded all three stale synthetic sources.
This is component evidence, not a complete final acceptance run or live account proof.

## File speech recognition readiness

An isolated pinned whisper.cpp CPU CLI and tiny.en model were provisioned in the
ignored `.runtime-review` folder from original public sources, with size/digest
checks. Three generated synthetic speech files decoded in 0.341–0.346 seconds per
CLI run; one changed “Cancel the draft” into “cancelled the draft.” This is not a
human-speech/noise accuracy benchmark. Transcripts must remain editable data and
must never be automatically executed or sent. No microphone, private audio,
account, cloud ASR or OS egress containment was tested. The file adapter is implemented and tested, including cancellation, strict WAV
validation, pinned runtime readiness and cleanup. If a child cannot be reaped it
returns unavailable and preserves its temporary directory; no false cleanup
claim is made. At the Session26 checkpoint it was not yet connected to the
main chat; Session27 connected selected audio as described below.


Final Session26 tree: **339 tests pass** Python3.9.6/48.206s and3.14.7/47.880s,
ResourceWarnings errors/none. Includes two follow-up duplicate-review regressions
and15 file-ASR tests. A regression run against historical c9a6c97 fails as expected;
the corrected tree retains current saved receipts and invalidates old candidate
batches when preparing another attachment. Actual `file_asr.transcribe` on the
three generated files returned in0.352–0.384s, including the same wording error.
At Session26 there was no voice-input UI. Session27 added selected-WAV input;
automatic command execution and microphone capture remain unimplemented.


## Selected audio in the chat

Choose **Attach audio**, then **Transcribe this audio locally**. Picking alone
reads and uploads no contents. Only mono, 16-bit, uncompressed PCM WAV at22050Hz
is accepted, within2MiB (about47seconds). The browser posts only acknowledged
bytes to this local server; it does not transmit a filename/path, connect an
account, open a microphone, start the language model or press Send. A prepared
hostUUID/epoch binds one upload. Invalidated/replayed uploads and late results
are refused; cancellation requests do not attest that a child has exited.

The transcript goes into an empty, unchanged composer for review. Existing drafts
and typed edits win. It may contain mistakes: the synthetic trial changed “Cancel
the draft” to “cancelled the draft.” **Send remains a separate explicit action**.
Transcripts above the chat1024UTF8-byte limit require editing before sending.
Clear empties the composer and invalidates pending transcription. No audio
library is saved; temporary decoder files normally disappear after process exit,
while a cleanup/reap failure can retain a local temporary directory. This is not
OS egress containment, human identity authentication, or human speech accuracy
verification. No microphone capture or wake word is implemented yet.

Session27 actual UI trial used only the generated synthetic negation.wav, with
the language model stopped: selection/acknowledgement -> editable transcript,
no conversation/action -> Clear. A discovered Clear-retained-composer issue was
fixed and the repeated trial showed an empty composer. Component tests cover
session overlap, one-shot reservations, cancellation/close/late success/error,
UTF8 bounds, pinned model/inputhash, HTTP caps/auth/framing and UI edit races.
The complete final acceptance check remains unrun; overall assistant incomplete.


Session27 final integration: **351 tests pass** Python3.9.6/50.938s and
3.14.7/49.992s with ResourceWarnings promoted to errors, none observed. The first
351-test run failed one outdated scope-copy assertion; corrected assertions now
require microphone-unimplemented and selected-WAV-to-editable-text wording. Failed
logs are retained. The actual UI Clear issue has a regression and a repeated
successful browser check. The independent HTTP/UI review is still pending at
this checkpoint; no completed peer verdict or full acceptance is claimed.


## Fixed classes, meetings and appointments

In the review's role question, **class**, **meeting**, **appointment**, or
**fixed event** selects a distinct fixed-event role. Supply applicability,
signup requirement and full start/end times explicitly. It uses no work estimate
and is not an exam. Unknown signup/applicability/time, date-only timing or a
blocked/complete event stays outside timed planning. Other work is proposed only
around eligible fixed intervals. Preview writes nothing; confirmation saves a
reviewed input. Forgetting its source removes its block from later proposals.
This creates no calendar entry and proves no enrollment, registration or attendance.

Session28 actual synthetic source trial: the local model mislabeled a class as
a possible assignment. Explicit human role selection corrected it; a reviewed
preview was unwritten until confirmation, then the next24h proposal showed the
class at2026-10-24T15:00–16:00Z. Forget and Stop produced a later plan with no
blocks/four stale records. A separate context-listing defect was reproduced and
fixed: classes now display their interval rather than Available from: None and
unknown work. Evidence and regression are retained.

At the Session28 checkpoint, **356 accepted tests passed** Python3.9.6/50.864s and3.14.7/50.387s,
ResourceWarnings errors/none. This manifest includes tracked tests plus the five
new fixed-event tests and excludes the unaccepted calendar parser draft. At that checkpoint the calendar reader was still a draft. Selected .ics admission
was added in Session29 below; account sync remains unimplemented. Full final acceptance remains unrun and overall build incomplete.


## Selected calendar snapshots in chat — Session29

Choose **Attach calendar**, select one known `.ics` file (up to16KiB), and
acknowledge that specific snapshot for local storage. Type **show calendar
events** or **review this calendar**. This uses a bounded parser, without model
startup. **show saved calendars** lists metadata; **show saved files** lists both
text and calendar receipts. Select a source to reuse it; Forget excludes retrieval
and derived planning, but does not purge stored bytes.

The text decoder/route still accepts only `.txt`/`.md`. Calendar snapshots use a
separate route, table, capability, source prefix and revision. The shared session
binds prepared UUIDs to filename, kind and generation; cancel/clear invalidates
prepared requests and candidate batches, while already stored grants remain.
Raw UTF8 quote offsets are checked again at review and confirmation. Calendar
sources cannot enter generic source answering or model obligation extraction.

Supported candidates are nonrecurring unnested VEVENTs with explicit UTC basic
timestamps or DATE values. DTEND, if supplied, must have the same type and be later.
At most100 nonroot components, original event quote768bytes and UID256bytes.
Recurrence, DURATION, timezones/floating times/numeric offsets, nested alarms,
other component types, cancelled rows, duplicateUIDs and oversized quotes are
reported as unsupported. File bounds, malformed framing/nesting, invalid UTF8
and unsupported header cases refuse the whole file, without storing a prefix.
Strict rawUTF8 validation can refuse a fold splitting a multibyte character.
`complete` means no unsupported components in this narrow subset, not full RFC
validation, semantic interpretation of every property, calendar sync or enrollment.

The parser suggests only a bounded summary title. The person supplies a role,
applicability, signup and timing through the existing conversation. Accepting a
summary never invents a role. Preview writes nothing; separate confirmation
creates a proposal-only planning input. Dates alone remain outside timed planning.
No calendar writes, private accounts, background feeds or live fulfillment.

Actual synthetic browser trial: one UTC class plus one recurring event produced
one quoted candidate and partial coverage, with the model stopped. Reload and
metadata reuse worked. The preview's proposal had zero blocks; separate confirm
then yielded the class interval2026-10-24T15:00–16:00Z. Forget returned subsequent
proposals to zero blocks/five stale rows. An initial browser request-target
allowlist omission was observed, fixed and regression tested. Cursor independently
found ignored DURATION; primary verified RFC5545 and marks it unsupported. The
failing probes and corrected results are retained in evidence/calendar-*.

**377 accepted component/integration tests PASS** on Python3.9.6/51.919s and
3.14.7/51.188s (ResourceWarnings errors/none). After a small status metadata
correction,28 focused tests PASS9.813/10.214s. Manifest and logs are in evidence/.
A3000-case deterministic synthetic mutation probe found no uncaught exception or
quote mismatch; this does not prove RFC compliance or hostile-process isolation.
The broader integration peer review is still pending. Full build INCOMPLETE;
complete final acceptance has NOT been run.


## Bounded microphone input prototype — Session30

**Record audio** is an explicit browser permission request, never a page-load or
chat-triggered capture. Existing typed drafts prevent recording. A human must
handle the actual browser/OS prompt; no permission was granted during development.
Stop recording releases tracks and collects a volatile WAV. **Transcribe this
audio locally** is separate, and the transcript remains editable until the person
uses Send. Typed input during capture, Discard, Clear, Stop local AI and page hide
cancel this attempt. Late permission/results are released or discarded. Selected
WAV input and typed chat remain available without using the microphone control.

The controller bounds permission wait to30s, post-grant setup to10s and final
stop response to1s. The producer stops at1048554frames; a secondary48s watchdog
ends a stalled recording. Context, graph and MessagePort are closed on settlement.
One worklet holds one fixed Int16 output array; it posts one final WAV rather
than queueing sample buffers on the page. Actual context sample rate is used for
streaming linear conversion, averaging up to8channels into mono16-bit22050Hz.
Canonical WAV bytes are at most2MiB. Temporary finish copies and browser-internal
audio memory are additional; no whole-process memory or OS egress bound is claimed.
This linear resampler is a prototype, not an anti-aliased reference. Speech
accuracy remains unverified; prior tiny.en recognition errors still apply.

Hardware-free browser evidence: generated440Hz audio through the actual worklet
at48000Hz yielded22050frames/44144bytes with440positive crossings. A22050Hz
context yielded22144frames/44332bytes with440crossings (extra silent render
quanta before the Stop message). Neither check requested a microphone, invoked
ASR or started the model. The initial self export failed worklet registration;
original HTML worklet semantics and a VM without self confirmed the mismatch,
and globalThis export passed both browser checks. Evidence/capture-worklet-*.

A setup-stall regression led to the10s watchdog. A later Stop-during-resume probe
showed the continuation replacing the1s Stop deadline with48s; a stopping guard
now preserves the Stop deadline. JSON before/after probes are retained. The
idle Stop/Discard controls initially ignored hidden due to the actions CSS;
a targeted rule and repeated browser inspection now keep them hidden.

390acceptedtestsPASS Python3.9.6/52.388s and3.14.7/51.771s before the late
Stop/resume guard;15targetedtestsPASS0.817/0.809 afterward, plus the explicit
before/after race probe. ResourceWarnings were errors/none; Node syntax/diff
checks pass. Worklet bridge review closed with one additional dynamic test passing both runtimes;
controller/app review remains pending.
**Live microphone capture, permission handling on this device and human-speech
quality are unverified.** Full personal-agent build and final acceptance remain
incomplete. No private accounts, background listening, wake word, live booking
or general computer automation has been added by this change.

## Single chat email snapshots — Session34

The composer now keeps text/calendar/email/audio selection and recording in one
`+` menu beside Send. These controls keep their existing per-file local-use and
separate microphone/transcription/send boundaries.

Choose **Attach email** and select one Gmail API Message-resource `.json` snapshot
(up to16KiB in this upload profile), acknowledge its local use, then type **show
this message**. **show saved messages** lists prior supplied snapshots; **Use in
chat**, Detach and Forget remain available. This has been verified with the
bundled **synthetic** `fixtures/gmail-message.json`, not a private mailbox.

The current selected-message branch displays supported plain text and header
claims, part paths/hashes and partial/unread reasons. It does not answer arbitrary
email questions or infer obligations/replies/registration. HTML and attachments,
including attached multipart subtrees and uncertain header-overflow containers,
remain unread. No OAuth/token/account client, model call, draft, send, scheduling
admission or inbox synchronization occurs. Forget excludes future retrieval and
does not purge stored bytes. Stored resource bytes and decoded text are distinct;
decoded text is not quoted as a literal raw JSON slice.

The decoder accepts a deliberately narrow resource profile: exact outer braces
(no leading/trailing JSON whitespace currently), bounded identifiers/headers and
strict unpadded base64url UTF8/ASCII plain text. Unsupported fields/parts yield
partial coverage; malformed framing/identity/duplicate keys/bounds refuse the
resource. Whole-resource hashing preserves input bytes. A successful decode is
not message authenticity, complete inbox coverage or evidence of completed signup.

Local occurrence-provenance component `imperium/projection_candidates.py` now
binds exact raw master/UTC-override evidence to stable UID+original-start
identities. It is **not integrated with admission**. Named-zone override admission
needs a canonical pinned-host map; current read-only calendar preview is unchanged.
An actual reviewed-engine bridge tested a moved original outside the preview
window and EXDATE handling. No reviewed row was created by that component.

Final current code: **446 component tests PASS** Python3.9.6/58.151s and
3.14.7/57.261s, explicit86-module `evidence/message-chat-test-manifest.json`.
ResourceWarnings treated as errors; none observed. Source/test hashes stayed
unchanged during both runs (`message-chat-tested-hashes.json`). A later test-only
change made escaped-surrogate fixtures more explicit; all13 decoder/review tests
then passed both0.019s/0.011s, with product hashes unchanged. Cursor subsequently
restored the original456-line test bytes; all130 hashes again match the full-suite
record. Historical variant hash is `message-chat-interim-test-only-hashes.json`. Actual restarted
browser preview and known-disposable read-only SQLite witness saved under
`evidence/gmail-message-*`. Pending independent integration review may add further
tests; it is not included in this claim. Full assistant INCOMPLETE; full final
acceptance NOT RUN. No live accounts or transactions verified.

### Latest: decoded email review and calendar recovery (Session36)

**Attach email** accepts one explicitly selected Message-resource JSON snapshot.
After acknowledging local storage, type **find obligations in this email** to use
this Mac's existing local model on its decoded plain text. This does not connect
to Gmail, read recent mail, send a reply, or verify enrollment or registration.
Imports themselves do not start AI. The disclosure now explains the later local
analysis step.

Candidates carry decoded-part paths, resource and part hashes, and UTF-8 quote
offsets. The source JSON and its base64 are not the readable quote. A raw JSON or
snippet citation is refused for message planning. Model roles remain suggestions;
**review 1** opens the typed review, with human role, applicability, signup and
timing unset. A preview writes nothing; **confirm review** saves a current
source-bound planning input. Unknown or conditional details stay outside timed
planning. **show reviewed planning** inspects those records. This is a narrow
supported workflow, not the completed personal assistant.

The current profile requires complete decoded plain-text coverage. HTML and
attachments can therefore prevent extraction even when a plain sibling is
readable. They are not silently parsed or fetched. Sources above the bounded
model input are refused without a partial scan. Forget excludes retrieval and
planning; stored bytes are not purged. New account/OS grants and live actions
still require specific authority.

Calendar-instance replay now refuses missing or corrupt stored context before
reporting idempotent success. Malformed citation or human JSON is omitted from
planning instead of surfacing a parser error. Evidence is not silently repaired.

Validation: 494 component tests passed on Python3.9.6 and3.14.7 (61.400/60.224s),
101 explicit modules and148 stable source/UI/test hashes. Two additional,
independently reviewed tests passed on both (.111/.095s), with their own hash;
they are not represented as part of that full-suite run. Historical493 runs
failed the subsequently corrected citation-corruption regression.

An actual synthetic local-model/browser trial reached confirmation and an
independent read-only store witness: seven-to-eight reviews, one new composite
message record, zero simulated provider effects. Calibration improved after a
prompt refinement, but only **two of four fresh synthetic held-out cases met the
frozen rubric**. Another omitted context; one was refused for a nonliteral quote.
A separate diagnostic reproduced an added `>` marker. The first-run grade is
preserved. Exact byte citations do not establish complete semantic context.
Host-owned whole-part evidence selection is now used for plain parts up to768 UTF-8 bytes; larger parts use the earlier exact-span profile. It supplies the full source quote itself, leaves time_text null and refuses unknown IDs without a model retry. This avoids model rewriting within a selected part, but does not verify obligation selection, titles or roles. Profilev2 now permits separately labeled same-role candidates sharing a whole source part. Trivially repeated labels refuse; semantic paraphrase deduplication is unimplemented. Distinct labels are unverified proposals, and each task needs its own review/confirmation. Longer-part segmentation and partial MIME coverage remain work.

Current verification: **505 component tests PASS** Python3.9.6 (60.915s) and3.14.7 (60.411s),103 explicit modules and151 unchanged source/UI/test hashes. Known-case regression inference returned expected counts/roles on the four now-known inputs and preserved whole source context. This is not fresh held-out accuracy: time_text is deliberately null, so the old time-wording rubric is not satisfied or replaced. Original2/4 remains the recorded first-run score. The actual chat also returned the previously refused conditional harbor reply with full context (1.371s); no planning record or provider effect was written.

The full acceptance check remains pending until the complete prototype is ready.


Current shared-task verification: **507 full component tests PASS** Python3.9.6/60.378s and3.14.7/59.319s,103modules/151stablehashes. Three primary-authored local calibration cases met their declared count/role/context checks (two replies, two assignments, archived quoted example). These are not independent accuracy results; the original first-heldout2/4 remains unchanged. Actual synthetic chat returned two replies with full context in2.779s; no review/confirm was issued and read-only store evidence remains8historical/0selected/0provider effects. Composite source hashes do not verify distinct duties or make private accounts connected.


Canvas selected-snapshot chat: **+ → Attach Canvas assignment**, explicitly acknowledge one supported JSON file, then ask “show this assignment.” Read-only metadata distinguishes supplied due/unlock/lock claims, null/missing fields and unknown applicability. No model, school account, course sync, raw-JSON task admission or planning write. “show saved assignments” lists acknowledged snapshots; Forget excludes retrieval and clears pending context without purging bytes. Transfer<=16KiB/16UTF8chunks; pure decoder's64KiB cap is separate. Current-source field evidence, cancellation/revoke/replay and restart checks apply. **527 final tests PASS BOTH**3.9.6/63.464s3.14.7/62.563s,107modules/158stablehashes. Actual synthetic browser preview/forget and read-only SQL verification saved; first client-target allowlist miss corrected and preserved. Multi-field planning admission and independent review remain work.


Setup checkpoint: **820 full component tests PASS** pinned Python3.9.6/95.691s
and3.14.7/94.996s,137explicit modules213unchanged source/UI/test/package
files. Public uninstalled bundle `review-bundles/navigation-20261024` has9files,
8verified checksums,59pinned Python modules and independently reviewed id
`nigfmhgedeogagnpedoblbmhneifjmpg`. No real Chrome install/registration or
private runtime configuration was created. See evidence/native-setup-acceptance.json.
