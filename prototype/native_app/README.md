# Native lifecycle development shell — uninstalled

The active SMS-first pilot runs independently of this macOS shell. See [portable pilot setup](../../docs/SMS_PILOT.md). Native compilation, signing and AppKit acceptance remain Mac-only checks; they are not prerequisites for starting the portable webhook/worker.

## Current Canvas chat candidate

In a reviewed native bundle with publisher Canvas configuration, type “Connect Canvas” in chat to open the native sign-in confirmation. The renderer can request the confirmation. The native sheet and the provider determine the actual sign-in. The existing Canvas control also offers local disconnect. Its HTTPS callback presentation requires macOS 14.4 or later.

Type “Read Canvas assignment 11 in course 82” using the provider’s exact course and assignment IDs. The native sheet shows the current provider user ID, the request scope and the local attempt record. Approval applies to one read. The chat shows bounded inert instructions with the assignment IDs, description locator and source hash. Local AI use and persistent assignment storage require separate work. Stop, New chat and navigation retire pending results and request cancellation when the read has been dispatched. A request already sent to Canvas may still complete there.

The disposable Gmail inbox candidate has 116 native input pins. The default
release payload has 105 files, with one additional module for each configured
Google Calendar or Gmail inbox reader. The native executable includes the protected Canvas item driver. The preview has no driver route or provisioned owner identity. Its compiled shell and isolated controller have synthetic verification. The historical retained-release policy refuses the current payload. Positive retained-state tests use a separate exact policy restricted to their disposable fixtures. The sections below retain the earlier development checkpoints and their original scope.

This is a local AppKit/WKWebView main-app shell with a single existing chat and app-owned Start, Stop, Open chat, Refresh status and Quit controls. The app starts only its private inherited-pipe controller. The first Start displays the exact compiled release path/record SHA and state path with Cancel; retained existing state on a reconstructed owner is visibly refused, not adopted. The runtime starts only after that explicit local review; Open chat obtains a fresh status receipt before loading the reported loopback address. No automatic model/browser connection/read consent/login item is issued.

`tools.build_native_shell.build(destination, release, external_record_sha, fresh_state, source_pins)` requires a caller-supplied hash for every file in its fixed input list. The caller must obtain those pins from a separately reviewed artifact; generating fresh current-tree hashes is not review. The builder has no default pin source/generator, CLI or default destinations. It verifies bounded, owned, regular, single-link, non-writable-by-others files with no final symlink and stable descriptor metadata before making the app directory. It copies only those verified bytes into private resources and compiles the private C copy, not the mutable development path. Input pins remain separate from generated output hashes. It never registers, signs, installs, launches or changes the Chrome host. Current binaries are development artifacts tied to their exact release/state paths, not portable installers.

### Stage a connector pilot

Use the public configuration from the provider registration. For Gmail inbox previews, pass a `workspace_publisher` record with profile `workspace-desktop-publisher-v1`, the registered Desktop client ID and purposes `["gmail-inbox"]` to `imperium.source_release.build_source_release`. For Canvas, pass a reviewed `CanvasPublicClient` or a pinned institution catalog. For Discord, pass the registered application ID and the publisher origin and callback path. The Discord client secret belongs on the publisher server.

Gather these inputs from the people who manage each provider before staging the pilot.

A single-provider pilot can proceed as soon as its registration and reviewed
build are available. For Gmail and Calendar, enable the corresponding Google
API and list each intended purpose in the reviewed Workspace configuration.
Ask the pilot user to verify the account on Google's consent screen and again
in VANCE after returning. For a replacement test, disconnect the local session
first, reconnect with the second account, and verify the first account's
pending preview or send approval cannot proceed.

- **Gmail inbox.** Use a Google Cloud project with the Gmail API enabled, a Desktop OAuth client, and an eligible pilot account. For an external app in testing, add that account to the test-user list. The inbox pilot requests Google identity and Gmail metadata for the header preview. [Google OAuth testing requirements](https://developers.google.com/identity/protocols/oauth2/production-readiness/overview) · [Gmail API scopes](https://developers.google.com/workspace/gmail/api/auth/scopes)
- **Canvas courses.** Ask the Canvas administrator for the institution origin, enabled OAuth registration, registered HTTPS callback and course-list scope `url:GET|/api/v1/courses`. Verify the callback association with the signed app on macOS 14.4 or later. [Canvas developer keys](https://developerdocs.instructure.com/services/canvas/oauth2/file.developer_keys)
- **Discord.** Register the HTTPS publisher callback on the Discord application and enable user installation. Deploy the existing publisher factory with the Discord client secret held on the server. The desktop pilot verifies the OAuth receipt for the intended application, user and scopes. For signed installation verification, configure the publisher factory with an application-bound interaction session, register its HTTPS interaction endpoint and user-install verification command, and set `signed_installation: true` in the reviewed Discord publisher metadata. In the native setup, choose Verify Discord installation, approve the intended account, run the configured command with the displayed setup code, then check the result. A verified command establishes installation for that attempt. Discord messages and server data need a separate integration and acceptance check. [Discord user-installed commands](https://docs.discord.com/developers/docs/interactions/slash-commands)

Build the source release in a fresh absolute directory and record its independently reviewed manifest SHA-256. From the prototype directory, run:

```sh
python3 -m tools.provider_readiness "$RELEASE_DIR" "$REVIEWED_RELEASE_SHA256" --require-provider gmail_inbox
```

Use `--require-provider canvas` or `--require-provider discord` for those pilots. For professor email, require both `canvas_instructor` and `gmail_send`. Canvas instructor preflight requires course listing, course details, teacher enrollments and teacher users for the same school. Use `--require-provider calendar` or `--require-provider gmail_send` to inspect those Google purposes individually. For Canvas, an exit 0 with `canvas_callback_entitlement_check: export-not-supplied` verifies configuration only. A `matched-export` result verifies the entries in the supplied export. Add `--require-canvas-entitlements` to make a missing or unmatched export fail the preflight. A passing Gmail send preflight establishes configuration only. Sending still requires the connected sender and approval of the exact message. Canvas catalog releases also accept `--canvas-institution` with the reviewed school key. Exit 0 verifies the selected release configuration. Exit 2 identifies missing configuration. Exit 1 indicates the release could not be verified.

For the combined Canvas, Gmail inbox, Calendar, and Discord pilot, check the same reviewed release and entitlement export:

```sh
python3 -m tools.provider_readiness "$RELEASE_DIR" "$REVIEWED_RELEASE_SHA256" \
  --require-connector-pilot \
  --canvas-institution "$CANVAS_SCHOOL_KEY" --require-canvas-entitlements \
  --canvas-entitlements "$ENTITLEMENTS_PLIST"
```

Add `--require-discord-installation` when the pilot includes signed Discord
installation verification. After preflight, use the signed app’s Connect buttons
to approve each provider’s consent. Verify the Canvas school and account before
approving one course-list preview. Verify the Google account and each granted
purpose before approving an inbox header preview or one bounded Calendar read.
A Gmail-only grant leaves the Calendar preview disabled. Confirm the Discord
OAuth result for the intended test user and record any signed installation
receipt separately. Disconnect before testing a replacement account and verify
that any review opened under the previous account cannot submit. Record one
outcome per connector without copying provider data into the test log.

For Canvas, verify that the registered HTTPS callback host is associated with the signed app. The preflight reports this requirement from the release configuration. The disposable builder does not establish the association. For a static comparison, add `--canvas-entitlements /absolute/path/to/exported.plist` to Canvas preflight. It reports missing exact host entries. Verify the export provenance and server-side association separately. [Apple HTTPS authentication callbacks](https://developer.apple.com/documentation/authenticationservices/aswebauthenticationsession/callback/https(host:path:))

When a signed Canvas pilot bundle is available, verify it against the independently reviewed signing requirement before exporting its entitlements. Set `CANVAS_PILOT_APP` to the reviewed bundle path, `CANVAS_SIGNING_REQUIREMENT` to the reviewed code requirement, and `CANVAS_ENTITLEMENTS_EXPORT` to a new regular file in a private directory.

```sh
/usr/bin/codesign --verify --strict -R "$CANVAS_SIGNING_REQUIREMENT" "$CANVAS_PILOT_APP" &&
  /usr/bin/codesign -d --entitlements - --xml "$CANVAS_PILOT_APP" > "$CANVAS_ENTITLEMENTS_EXPORT" &&
  python3 -m tools.provider_readiness "$RELEASE_DIR" "$REVIEWED_RELEASE_SHA256" \
    --require-provider canvas --require-canvas-entitlements \
    --canvas-institution "$CANVAS_SCHOOL_KEY" --canvas-entitlements "$CANVAS_ENTITLEMENTS_EXPORT"
```

Set `CANVAS_SCHOOL_KEY` to the exact entry in the reviewed institution catalog.
Omit the `--canvas-institution` option for a release configured directly for one school.
Verify the server-side association and exercise the actual callback during the live pilot.
For the professor email pilot, use `--require-professor-pilot` in place of
`--require-provider canvas` in this command. This checks the instructor
discovery scopes and Gmail sender configuration against the same release.

Build the native app with the reviewed source pins and the same manifest hash. Have the user open the provider sign-in from the app and approve the intended access. Verify the displayed connection before requesting a bounded read. Record provider authorization and the read or Discord verification result separately from the configuration preflight.

Only after a bounded regular/private completion marker matches its compiled hash does the native app launch fixed `/usr/bin/python3 -I -S -B` and its fixed hash-checked bootstrap via NSTask. The bootstrap independently requires that completion hash before importing controller code. The marker is written last, after successful compilation, Info.plist and output verification; an incomplete build is retained for inspection but fails these launch gates. Completion is not signing, provenance, a durable-write guarantee or human approval. The bootstrap verifies the complete controller-file set and byte hashes before importing it. Inherited pipes carry bounded ASCII JSON, monotonically increasing process-local request IDs and only start/status/stop/close. No HTTP listener, executable/argv/path command or JavaScript-to-native control bridge exists. The controller handles Start asynchronously so Stop can cancel it. A caller-owned cancellation Event is registered before thread dispatch and checked by OwnedRuntime even if Stop wins before the worker enters start. EOF closes/reaps the owned child; forced process termination and cleanup failure remain uncertain, not OS containment.

The native app validates the complete current status before prose/buttons or navigation. Older request IDs cannot replace the current control owner; malformed current packets fail closed. Start is disabled during startup. Stop drops the app-owned WKWebView immediately (delegate cleared, loading cancelled, removed from its view tree, strong reference released), without depending on the stopped HTTP server. Explicit Open creates a fresh non-persistent view. Idle one-second polling observes only the owned process status and drops the view on observed exit; no automatic restart or account/context read. Quit waits for an acknowledged closed/no-owned-child state. If its controller becomes unavailable, or a current close receipt still reports an owned/live child or an unclosed controller, the pending Quit is cancelled and the UI shows unknown cleanup. The next Quit requires an explicit choice to leave with that uncertainty; a responding controller is not described as necessarily gone. A hanging controller or OS scheduling may leave Quit pending; no hard wall-clock guarantee or force-kill/recovery tool is supplied yet.

WKWebView uses a non-persistent website-data store and restricts navigation actions to the currently reported loopback origin. This is not a general network sandbox or server-authentication proof: subresource/fetch traffic is not comprehensively intercepted, the server address is not an authenticated health check, and same-user verify→exec substitution remains possible. The selected-text extension is not part of WebKit; its Chrome reconnect/read-consent states remain separate. Native file chooser, page alert/confirm/prompt and cancellation now have scoped synthetic verification; spoken interaction and complete product flows remain unvalidated. This is not a private-account or live task workflow.

This development shell refuses existing state on a reconstructed owner. Same-object explicit Stop/Start retains its state, but app relaunch cannot yet adopt it. The local first-run release/state review sheet now works; secure explicit adoption/recovery, authenticated health/version evidence, visible source revoke/reconnect integration, payload signing/distribution and separately authorized login registration remain unfinished. Do not mistake this for the always-available final agent.

The current uninstalled candidate adds a held advisory journal lease to fresh
runtime state. It writes active before attempting Popen and clean only after
waiting for its own returned child and closing stdout. Failed spawn or uncertain
transitions stay conservative; explicit close releases the lease without blessing
an active marker. New owners still refuse every existing directory. This wiring
and its new 85-input candidate manifest require independent review before use;
the historical 84-input manifest and installed snapshot remain unchanged.

The next uninstalled candidate additionally requires a launch-correlated loopback
proof before publishing the reported URL. A fresh32-byte key travels only through
the owned child's closed stdin pipe. The source-server wrapper accepts an exact
optional --owned-readiness selector; ordinary standalone startup remains unchanged.
The server's separate, default-disabled proof route binds a fresh nonce and its
actual bound port. The controller uses bounded nonblocking loopback IO and the
startup deadline/cancellation checks; it never obtains the UI session token.
This is point-in-time launch correlation, not signing, ongoing health, an account
or source grant, or same-user containment. Independent review is still required;
no installed release has been updated.

## Observed development verification

The current thirty-nine focused tests combine eleven native/controller tests, nine builder tests, nine native page-UI tests and ten OwnedRuntime tests; the earlier native-shell logs retain the preceding seventeen-test checkpoint. They compile actual native source, exercise its packet validator/late-reply dispatch in a small non-UI driver, verify packaged bytes before import, use real disposable controller/runtime processes, and test closed protocol/malformed/replay/EOF and Stop-before-worker-entry behavior. The initial unguarded controller was independently reconstructed in memory; a delayed Start ran after Stop and returned child_alive true. The permanent regression now refuses that late start. Initial accidental unittest discovery included nine imported old tests; the final module imports the fixture module rather than exposing its TestCase class.

An actual disposable native app was opened with CUA. It started a fresh synthetic runtime, displayed the one local chat, saved a synthetic preference, stopped while app controls remained available, explicitly restarted and listed the retained note, then Quit removed its app/controller/runtime PIDs and transport file. No model was started or actual browser/account/private source accessed. A post-Quit AX call automatically reopened an inert app copy; it was explicitly quit without Start. All five observed owned PIDs were absent and the disposable stage was removed. This behavior is documented as tooling behavior, not evidence that the original Quit failed. Saved AX/screenshot/transcribed stage JSON are evidence, not raw HTTP frames or peer-live observations.

The installed own-profile c76/d75 runtime/extension, current registrya66, private transport config and user servers were untouched. No final acceptance was run. Claude's existing session completed §80 over all eight lifecycle files and §80a over the failed-close repair. Independent focused checks passed; this is a scoped code review, not private-account, distribution or final-product acceptance. The new mandatory-input-pin builder/completion gate has PRIMARY verification and awaits independent review; the added native WebKit UI delegate also has PRIMARY-only verification and awaits independent review. The older §80/§80a reviews do not cover these packaging edits.

## First-run and retained-context follow-up

A disposable old/current comparison served a synthetic JavaScript timer from a separate owned loopback server, so killing the dummy child could not mask retained browser activity. The immutable d39305f native baseline made3 more /tick requests during3.205s AFTER Stop; the current view-discard path made0 additional requests during3.204s, and explicit reopen resumed activity in a fresh view. This is a bounded fixture observation, not proof of all network cancellation/OS memory erasure. In-flight requests/framework references can outlive application references; source-consent revoke and server identity remain separate. Cancel left the fresh state absent; explicit review/Start created it; app reconstruction visibly refused retained state with only Close setup available. No real page, account, capture, AI or installed runtime was involved.


## Failed-close follow-up

A compiled driver using the actual current `Shell.receive:` handler reproduced a pending-Quit wedge with a valid current cleanup-uncertain close receipt while the controller remained available. The permanent regression failed before the repair. The handler now routes a receipt lacking closed/no-owned-handle/no-live-child proof through the existing cancellation and explicit unknown-cleanup choice. Twenty focused tests passed on Python 3.9.6 and 3.14.7 with ResourceWarnings as errors. Independent §80a probes confirmed that clean close still approves, stale receipts are ignored, and current uncertain or future receipts cancel pending termination. These are compiled-handler/packet observations, not a real UI cleanup-failure or forced-termination demonstration. No automatic cleanup retry, kill, recovery, erasure or containment guarantee was added.


## Reviewed build inputs and partial-build gate

The preserved N3 candidate input artifact is `evidence/native-build-input-pins.json`, SHA-256 `bd2d66a3b8d685aa5683dac884c999656f2c3820727bc40a5e6e103a052e6691`. Tests check that literal digest rather than regenerating expectations from current sources. Its 82 runtime/controller pins equal the prior accepted manifest; the two changed native/bootstrap inputs are PRIMARY-reviewed/tested candidates pending independent review. This artifact is an explicit review assertion, not a cryptographic attestation of who approved it. Production callers remain responsible for the provenance and scope of their supplied pins.

Disposable tests refuse missing/extra/invalid pins, runtime/bootstrap/C drift, FIFO, symlink, hard link, writable or oversized sources and changed descriptor metadata. A real compile succeeds from verified private bytes after its disposable upstream C/bootstrap/controller sources are overwritten. Compiler failure and Info.plist write failure leave no completion marker; a partial completion write is rejected by the bootstrap even with the correct expected hash. The real compiled native gate accepts the proper marker and refuses missing, FIFO, symlink, corrupted or nonprivate markers before controller launch. These are component/compiled-gate observations; no partial app was launched in the UI. Source-check/copy/compile/execute races against same-user mutation remain possible; no OS containment or immutable execution claim. Output completion does not mean the app was installed, launched, signed, reviewed independently or approved for private access.


## Native page controls — candidate, independent review pending

The owned WebKit view now installs a WKUIDelegate. A current view and matching actual WKSecurityOrigin (protocol/host/port) are required for a page request; failed/quitting/stale/foreign requests receive default cancellation. Page-authored messages are explicitly labelled with the local origin and displayed with a2048-character bound. Confirm requires OK, prompt returns only the explicitly accepted≤4096UTF8-byte field, and an alert acknowledgement carries no authority. One pending sheet owns a one-shot reply. Stop, nonrunning status, failure, Quit and main-frame provisional navigation cancel that reply before any late affirmative result; both delegates are cleared when the view is discarded.

File inputs present a native file-only chooser starting at the compiled local state directory. Selection is explicit: no folder grants, directories refused, up to16 selected file URLs, no automatic choosing or account permission. WebKit can read the selected files after Open; existing HTTP intake limits and review remain separate. The picker can still show OS-maintained recent-location metadata in its Go To field; it is not an OS privacy sandbox. The first synthetic chooser test exposed unrelated recent-folder names, was cancelled without selecting/opening a file, and no such AX/screenshot was saved. The owned-state starting directory was then added and verified. No unrelated bytes were read, uploaded or indexed.

A same-origin main-frame user-activated new-window link loads in the existing view; scripted, foreign or other popup windows are not opened. This does not connect Chrome or confer general browser control. Page dialogs may temporarily block window buttons. The app's own Quit menu/action first cancels its page sheet before asking AppKit to terminate; the original system terminate menu action was observed leaving the synthetic sheet/child active, then this explicit route was verified with a fresh fixture.

The new candidate input artifact is `native-web-ui-input-pins.json`, SHA256 `4560cdbd0cbf7c50346adaf6417ef8d737c0b9db9349cb4c81a9d147675ca099`.83pins match the previous84-input N3 artifact, with ONLY native C changed. The prior `native-build-input-pins.json` is preserved unchanged for exact N3 review. Neither the new native source nor N3 packaging has independent acceptance yet.39focused tests pass on both pinned interpreters; synthetic UI observed alert acknowledgement, confirm true/false, exact prompt text and selected synthetic file bytes. A fresh final fixture confirmed CmdQ with a pending confirm yields false and reaps its owned child. Screenshots precede only the final Quit-route repair; current source was compiled/tested afterwards. No production task, actual private file/account/model, installed update or final acceptance claim.

## Uninstalled preflight packaging candidate (Session125)

The builder's closed external input set now has91entries: the historical85 plus
five reviewed isolated state helpers and the exact disposable schema catalog.
The catalog remains bound to its89component inputs; the outer91set independently
pins the preflight owner and the catalog bytes, avoiding circular self-hashing.
The controller resource inventory verifies every new file before import. The
catalog is placed under controller/evidence. Historical pin artifacts stay intact;
new packaging requires its own independent review and is not installation approval.

A permanent compiled-app/bootstrap test checks all six added resources against
both external pins and the review inventory. Untampered bootstrap with EOF emits
only the inert stopped controller status; no local state or service is created.
Tampering each added resource separately refuses before any controller packet.
This is packaging verification only: the native UI still offers Close setup for
existing state, and no inspection/adoption/clearing command is wired into it.

### Historical inspection backend snapshot (Session127; UI absence superseded below)

The inherited-pipe controller now accepts an explicit closed `inspect` command.
It verifies the configured reviewed release, temporarily acquires the exact clean
state marker lease (or borrows this owner's existing clean lease), and runs the
fixed catalog preflight read-only. It releases a temporary lease before its final
Stop/Close generation check. It never starts a launcher, adopts state for runtime
use, clears recovery, changes the journal, renews grants, or retains an inspection
ticket. The response excludes application content and compatibility table counts;
its closed profile is `owned-state-inspection-response-v1`, distinct from status.
No unsolicited inspection occurs on process creation, status, EOF or Stop.

**Native UI wiring is still absent.** The current native client does not send this
command or accept its response profile. A future explicit local-reading disclosure
and exact result display must be reviewed before UI use; existing Start still only
offers Close setup for existing state. The native client fails closed on this new
response if it is injected outside that future protocol. The private pipe is not
an account/OS identity boundary. Only disposable paired stores were exercised.

The inspection is point-in-time, not a start/adoption capability. SQLite and
filesystem operations are not hard-real-time cancellable; the parent waits for
owned inspection cleanup on Stop/Close. A final guard cannot recall already
returned bytes. Future UI must discard obsolete request IDs/results. Future
adoption must reacquire and re-inspect under the state lease and broker lock,
compare exact identity, apply reviewed row/authority policy, and obtain current
consents; no such mutation path is implemented here.


### Native inspection UI candidate (Session128)

The native shell now has a separate Inspect saved state button. A local disclosure
names the exact configured state/release and says it reads application data for
format/size checks. Only Inspect locally dispatches the pipe request; Cancel,
Stop, Quit and stale disclosure callbacks dispatch no inspection. This is separate
from Start. Existing state still cannot be started or adopted by this preview.

The result decoder requires the exact five-key response and twelve-key metadata
schema, strict boolean/UUID/hash types, the configured state path and release,
clean marker phase and false readiness/semantic/renewal flags. Both current request
id and command type must match; obsolete inspections after Stop/Close/status are
ignored and current command-type mismatches fail closed. Initial id-zero status
is retained as a distinct inert bootstrap packet. The exact metadata is selectable
in a read-only scrolling sheet with a Close button and no adoption/start action.
Stop/Quit/unavailable cancel inspection sheets. Nothing persists the result as a
start capability. This is an uninstalled candidate: compiled decoder/fence tests
are not an actual GUI rendering or final acceptance run. Production profile
approval, native visual verification, adoption and consent reset remain unfinished.

### Selected local context across service launches (Session130 candidate)

The CURRENT web/UI pair versions its local-memory and saved-window HTTP receipts
with launch-v2 profiles. Each selectable row carries a tuple-bound HMAC receipt
from a separate random per-server-launch in-memory key. Selected plan/window,
replace/forget, saved-window save/use/revoke requests must return the matching
receipt, verified before invoking the library or planner. A new HTTP auth token
cannot rebind an old row receipt after restart; explicitly reading current local
memory/preferences issues new receipts. Fields, row state, expiry and revocation
are still checked by the existing libraries. No schema, store epoch, row id,
local note bytes, retention, receipt/outcome or grant is changed by this binding.

The receipt is NOT human-consent proof, OS authentication, one-use authority,
semantic validation or an AI/account grant. Same-launch explicit reuse after
Clear/Stop remains supported, while in-flight responses retain the existing
planning cancellation fence. Direct library callers still own their explicit
selection/currentness contract. Older unbound HTTP selected requests fail closed;
internal library v1 receipts remain unchanged. New UI controls capture the row's
receipt when selected; no global current header silently rebinds a cached row.

ui/app.js is outside the native91 controller source inventory. Its separate
selection-launch-ui-source-pin.json and the complete source-release payload hashes
must be reviewed with web.py. Future retained adoption must launch the matching
current service/API/UI release, require a fresh child/session and reset appropriate
current consents. An older separately reviewed staged release is not upgraded by
these source edits, and this change alone does not enforce that future adoption
gate. No old release or installed frozen snapshot was regenerated or activated.

## Fixed payload prerequisite for future retained launch

`verified_retained_launcher` is a release-only prerequisite candidate. It loads a
fixed independently pinned 103-file payload policy and runs the full existing
release-record/file/wrapper verification with an exact payload-map comparison.
The policy includes both `imperium/web.py` and `ui/app.js`, all other application
files, UI assets, synthetic fixtures and extension sources. It is never learned
from a retained database or candidate release, and self-described capabilities
are not accepted. Ordinary `verified_launcher`, fresh Start and read-only Inspect
retain their existing contracts. No current path invokes this prerequisite to
adopt or start retained state; no startup/adoption/semantic-row/current-consent
approval follows from a matching payload.

The outer builder now has 92 inputs and packages a 90-file controller inventory.
Component89 still includes native/bootstrap and excludes the preflight owner,
versioned catalog and payload policy; the owner pins both catalog/component and
policy outside that component, avoiding a hash cycle. The fixed 103-file payload
policy is a different set from all native/controller/component inventories.
Historical 91-input artifacts are preserved and are incomplete for this builder.

The supplied external release-record SHA still asserts independent review of the
complete generated wrapper/configuration/files. Matching payload bytes alone do
not prove an arbitrary reviewed wrapper executes those bytes, authenticate the
OS, contain same-user replacement/import races or validate retained row meaning.
Future adoption must call this gate before retained-state access, require a fresh
child, recheck under held state/broker locks, reset current consents and maintain
actual journal/child cleanup obligations. No installed snapshot was changed.

## Backend-only empty-state reopen candidate

`OwnedRuntime.adopt_empty` is not exposed by RuntimeControl or the native GUI.
Only synthetic callers currently exercise it. It requires the fixed current
103-file payload prerequisite before touching state, the exact current inspection
with scalar types preserved, and two explicit acknowledgements. It reacquires
StateLease and reinspects while holding the broker flock through the returned
Popen handle. All non-meta rows in BOTH stores must be absent and recovery must
be false. Populated stores (including notes, grants, tasks and provider outcomes)
and recovery-required stores refuse without database mutation. This is not a
populated-state semantic policy, authority quarantine or recovery-clearing path.

The journal becomes active before spawn. The current verified native_web entry
point waits for the closed 32-byte stdin key BEFORE constructing Broker, allowing
the parent to release the broker flock after Popen and before that key is sent.
The state lease stays held. Fresh-child defaults, keys and in-memory consents are
used; no old local-context receipt is reused. Independently reviewed complete
wrapper/configuration semantics remain mandatory (W1); payload equality alone
cannot prove an arbitrary wrapper obeys this handshake.

Actual owned-child wait and stream closure permit clean journaling. A pre-spawn
failure after marking active remains active/cleanup-uncertain and cannot invent a
reaped child. A rejected request must not stop an already-running child. Trusted
current child constructors can create reviewed lazy schema tables while active;
retained meta rows and epoch remain, and all non-meta rows remain empty. No byte-
identical database claim is made across a running child. Normal Inspect still
releases the broker flock before returning; hold_closed_pair is the explicit
critical-section form and requires callers to own their mutation postconditions.

Native disclosure/acknowledgement/request fencing and adoption transport remain
unimplemented. No private or installed state was adopted or started, and this
narrow empty-state backend is not full product acceptance or a populated-state
adoption solution.

## Native empty-state reopen candidate (supersedes backend-only exposure above)

The new second-row Reopen empty state button requires a successful configured
read-only inspection with recovery false. Closing the result sheet leaves that
metadata available for a separate visible confirmation. That confirmation lists
exact path/release/hash/UUID/revision/marker/inspection metadata and says the
backend will reject EVERY populated non-meta table and recovery-required state;
it starts only the reviewed local service, with no renewed AI/browser/account
consent. It is not populated-state adoption or recovery clearing. Only the
current sheet's Reopen confirmation dispatches. Cancel sends nothing. Stop,
Refresh, Open chat, Quit and unavailable state invalidate the sheet/ticket;
normal automatic status polls retain the point-in-time ticket and pause while a
sheet is attached. Callback rechecks latest request, exact ticket object, enabled
state and not-awaiting. Backend reacquisition/reinspection remains authoritative.

Legacy id/command requests remain at most256 ASCII bytes including newline. A
separate reserved `@reopen ` prefix selects one closed UTF8 JSON acknowledgement
frame, at most8192 TOTAL bytes including prefix/newline. It permits ONLY the
adopt-empty command; plain legacy frames cannot carry it. Duplicate keys,
nonfinite JSON, invalid UTF8, extra keys, incorrect booleans and malformed closed
inspection shapes refuse before worker dispatch. All commands share the existing
single worker/cancellation/Stop/Close/EOF ownership rules. Bounds are on bytes,
not elapsed IO time. An unfinished private pipe frame is not hard-real-time
cancellable, as with the existing stream protocol.

The separate owned-empty-reopen-response-v1 profile is closed and checked against
BOTH latest id and command plus the pending reopen id. Old replies after Stop,
Close or status are dropped; a current wrong-command reply, duplicate settled
reply or plain status impersonating reopen fails closed. Reopening does not open
chat automatically. Same-owner ordinary Start continuity is enabled only after a
validated successful reopen reply. No stored metadata is OS authentication or a
standalone permission. W1's full wrapper/configuration review remains mandatory.

Actual native GUI launch/render/visual acceptance has NOT been performed for this
candidate. Tests compile real AppKit source with headless presentation, and run a
verified private bootstrap pipe against disposable current releases/state. Only
synthetic child services are launched in those tests; no private/installed state,
browser/account/model action, installation or final acceptance. Independent
review must precede primary synthetic GUI verification. Full populated semantic
policy, receipt/outcome preservation, quarantine, current consent reset and the
full personal-agent capabilities remain unfinished.


### Memory-only backend candidate (not exposed by this UI)
`OwnedRuntime.adopt_memory` requires the separate closed `owned-memory-state-adoption-v1` acknowledgement (`inspection`, literal True `acknowledge_memory_reopen` and `acknowledge_no_consent`). The original empty-only route/button still refuses populated rows. Memory mode accepts only validated local statements, replacement links and absolute UTC preferences; every other non-meta task/provider row and recovery-required state refuses unchanged. Fresh fixed-policy semantics run under the held state lease and broker lock before the journal is marked active and a child is spawned. Notes/windows confer no account, model, browser, scheduling or automatic reuse consent. Only an actual child wait and stream closure permit clean. Full wrapper/release review remains mandatory. No transport/native confirmation for this new route exists yet.

The new reviewed-input candidate is `memory-adoption-candidate-input-pins.json`:95 outer inputs/controller93. Separate component92 includes the3 semantic helpers and excludes the preflight owner/catalog/payload policy. Full release payload remains103 files. Historical92/89 artifacts remain preserved; their changed-file pins are not current. This is not installation, production profile, recovery clearing or general populated-state approval.


### Native memory-only reopen transport/UI candidate (supersedes backend-only exposure note)
A separate Reopen local memory button and separate exact current-ticket confirmation send ONLY an8192-total-byte UTF8 `@memory ` frame/`adopt-memory` command with the memory acknowledgement. Empty `@reopen ` and256-byte ASCII legacy frames retain their contracts. Memory replies have their own closed profile/reason vocabulary and latest-id/command/pending-id fences; neither mode can impersonate the other. Cancel sends nothing. Stop/Refresh/Open/Quit invalidate both buttons and the current sheet. After a validated owned lifecycle, both foreign-state reopen buttons stay disabled; ordinary Start preserves same-owner continuity. Notes/windows do not renew AI, model, browser, account or scheduling consent. No automatic chat. Actual GUI verification remains required after independent review.
Latest95-input candidate: memory-ui-candidate-input-pins.json; separatecomponent92/catalog memory-ui artifacts. All historical artifacts stay preserved; their changed-file pins are not current. This adds no installation, production, general populated-state, quarantine or recovery approval.

### Optional Gmail inbox preview

A reviewed source release can include a separate publisher client for inbox
metadata. It does not reuse a Gmail sender or Calendar client. The setup panel
shows this option only for a configured native release. The user reviews the
account connection before the browser opens, chooses an account in Google, and
returns to Imperium. Each preview requires a second review that names the
verified account. The app requests at most five inbox headers and displays the
sender, subject and receipt time in the current chat. Preview text stays out of
saved learning and the send workflow. Disconnect retires the local session.
Provider grant removal is handled in Google Account settings.

For a disposable local smoke, run
`python3 -B -m evidence.run_gmail_inbox_onboarding` from the prototype directory.
It compiles the uninstalled shell and verifies the owned bootstrap with synthetic
publisher IDs. It exercises inbox-only and combined releases without opening a
provider URL. It does not establish Google verification, signed GUI behavior, live
account access, or final acceptance.

For a narrower read, choose **Preview one Gmail label** in setup or chat.
The native sheet first asks to list names for the verified account. Choose one
user label and separately approve the preview. A stale choice, wrong account,
or changed label cannot fall back to the Inbox. The app shows at most five
headers, no bodies or attachments. Keep financial messages out of the label
you choose; the app does not classify the mailbox for this feature.

In chat, **Find in my Gmail label “Course work”: exam** keeps the term
on the Mac through first-time inbox connection. After sign-in, explicitly
review the label preview again. The term applies only to the returned headers
from the requested label. **Show pending chat reviews** can point to a ready
standalone or Workspace preview. Select the preview control separately to start
the account and scope review. After Workspace setup, the pending list can
take you to the resume control. Select it separately to recheck access
before the provider preview review opens.

When selected browser text already has an open preview, **Show pending chat
reviews** can point to that preview. The list leaves the selection and source
details in the original card. Choose **Use selected text** separately to
save the reviewed selection locally. When preview permission ends, the
card closes its controls. Check permission again before reviewing a new
selection.

The separate Google Calendar connection can read a chosen day in the Mac's
time zone or the original next 24 hours. The native review shows the verified
account, primary calendar and exact UTC window. With a current snapshot, select
**Compare with my reviewed plan** or ask in chat. This shows possible overlaps
with current local reviewed blocks and makes no changes to either source.
If a dated comparison or briefing needs first-time Calendar sign-in, return
to chat and review the original date. The selected day and the requested plan
follow-up are preserved. For an undated comparison or briefing without a
snapshot, choose **Review the next 24 hours for this request**. If sign-in is
needed, the comparison or briefing waits for the separate review when you
return. **Show pending chat reviews** can take you to the current read control.

For recurring availability, start in chat with **Start Calendar availability
refresh**. If both connectors are configured, choose one in chat or say
**Start Workspace Calendar availability refresh** or **Start standalone Calendar
availability refresh**. If access is disconnected, expired, or declined, open
the selected Account Setup section from chat. After connecting, request Start
again for a separate native review of
the account, cadence, and one-hour limit. Use **Check Calendar availability
refresh** or **Pause Calendar availability refresh** with the same connector
name when needed.

After a complete check, **Suggest 30 minutes from Calendar availability**
uses the in-memory snapshot. **Compare Calendar suggestion with my reviewed
plan** checks whether that suggested window overlaps reviewed blocks. **Find
30 minutes that fits Calendar and my reviewed plan** searches the shared
window around both sets of blocking intervals. These commands use existing
reviewed inputs, perform no extra Calendar read and create no event. Add
**Workspace** or **standalone** before **Calendar** when both are configured.

Local component probes: `python3 -I -S -B evidence/run_gmail_label_native_review.py`
and `python3 -I -S -B evidence/run_calendar_selected_day.py`. They use real
compiled review handlers with stub sheets and synthetic providers. They do
not verify production authorization, GUI interaction or live source access.

### Canvas school selection

A catalog-backed release asks for a school after the local runtime review and
before starting the service. School names include their exact domains, and the
menu starts with no school selected. Continue without Canvas starts the other
configured options. Selecting a school only chooses its publisher configuration.
Connect Canvas in chat then opens that school's sign-in review.

If a professor course lookup needs Canvas access, choose **Open Canvas
setup** from its chat card or use **Show pending chat reviews** to find the
control. After connecting and returning to chat, select
**Resume professor course lookup**, or type or dictate that command and
submit it. **Show pending chat reviews** can point to the current choice.
Review the fresh course read for the configured school. When Canvas returns
course dates, use them with the course ID to choose the intended listing.
The selected dates also appear beside the syllabus and draft evidence.
Current enrollment and the instructor still depend on the separate course
review. The subject and
message remain available for the draft's separate review. **Show pending
chat reviews** can point to the current draft review or to recovery after
that review closes. Unsent wording can enter a fresh local draft. An
uncertain Gmail outcome requires reselecting the original recipient for the
saved outcome check.

To use another configured school, stop the service and start again. A choice
cannot replace an active issuer. Existing Canvas sessions and pending source
operations retire on Stop. The Gmail sender, inbox and Calendar routes retain
their separate connection reviews. No account is selected from a school name
alone. The distributor provisions the catalog and associated callback domains.
The user selects an entry.

The uninstalled package smoke is
`python3 -B -m evidence.run_canvas_school_onboarding`. It exercises two synthetic
same-name schools, all three Google options, stopped-owner choice, stale refusal
and restart. Actual signed chooser UI, institutional enablement and account
access remain separate acceptance work.

### Optional app activity review

In the native source setup, choose one app and select **Review app activity
permission**, or ask in chat, for example, **Watch Chrome activity**. The
native sheet names the app and asks whether to observe up to ten minutes.
Declining performs no initial foreground lookup. A short session stores only
local whole-minute aggregates for the chosen app and the coverage that was
available. It is never used for saved learning, model input, or action grants.

Use **Review app activity session** to refresh the display, pause, or clear
the session. New Chat, Stop, and native page teardown discard it. Known
session or screen loss stops observation. A return or wake cannot restart it.
Workspace notifications are a coarse source and do not prove that the Mac is
unlocked, that anyone is present, or that any particular work was performed.
This does not read window titles, tab or screen contents, or keystrokes.

The local probe is
`python3 -I -S -B -W error::ResourceWarning evidence/run_foreground_context_candidate.py`.
It compiles the native handler and supplies synthetic workspace events, clock,
and sheet responses. It does not observe a running desktop or verify the
signed GUI and actual operating-system lifecycle.

### First-launch source setup

Choose a task in **Connect sources** to find the configured controls for
instructor email, day planning, Gmail headers, or texting. A shortcut moves
focus to the corresponding setup control. Use that control to open its
separate native review. **Continue to chat** skips setup. After native phone
verification and enable succeed, choose **Open SMS inbox** to make the first
inbox read. Enabling texting by itself leaves the inbox closed.

### SMS pilot readiness

The packaged synthetic entry point is
`PYTHONPATH=.:evidence python3.14 -B evidence/measure_packaged_sms_pilot.py`
from the prototype directory. It uses disposable state, a loopback webhook,
the existing local model and a synthetic carrier. It exercises the owned
child and protected reply approval. The default signed desktop launch constructs the owner without a pilot relay. Adding a pilot digest
to a source release alone does not enable SMS in that desktop. The protected
bootstrap now accepts an explicit SMS channel mode. In that mode it asks the
inherited local mailbox for one fresh connected relay per start and derives
the pilot digest from the reviewed release. For combined launches the
bootstrap accepts these fixed datagram offers:

- `--owned-storage-sms-channels` expects `imperium-owned-storage-sms-v1`
  with storage followed by the SMS mailbox.
- `--owned-pdf-sms-channels` expects `imperium-owned-pdf-sms-v1`
  with PDF followed by the SMS mailbox.
- `--owned-storage-pdf-sms-channels` expects
  `imperium-owned-storage-pdf-sms-v1` with storage, PDF, then SMS.

For an explicitly launched pilot, the presenter accepts
`--reviewed-sms-mailbox` with a connected Unix datagram endpoint inherited on
the diagnostic descriptor. It forwards the endpoint directly for SMS-only
launches or makes the matching fixed-role offer alongside storage or PDF.
The pilot launcher must supply that connected mailbox and serve fresh relay
requests. On the launcher side, `serve_sms_pilot_mailbox_once` in
`imperium.native_web` handles one bootstrap request on the connected mailbox.
It validates the reviewed binding, echoes the request nonce with a fresh
stream descriptor, and serves that connection until it closes. The launcher
retains the mailbox for the next start and supplies the bounded account-scoped
provider callback. The default app launch uses its existing channels.

A carrier pilot still needs all of the following:

- A reviewed native launch path that supplies the owner's exact pilot digest
  and an inherited relay socket. The release descriptor and private,
  credential-free binding must match. Keep provider credentials in the relay
  process. The binding names one provider account, one phone pair, and the
  exact HTTPS inbound and delivery callback endpoints.
- A provisioned provider account and sender approved for the intended pilot.
  The relay needs provider request validation and account-scoped submit and
  lookup access. Its webhook and desktop components need access to the same
  reviewed pilot state through the supported local binding. Verify endpoint
  routing and signature checks before enabling consent.
- The participating user verifies their phone and separately enables SMS.
  Use a synthetic message with no private information for the carrier check.
  The user reviews and approves the exact reply in the native sheet. Record
  provider acceptance and the terminal callback separately. Check that STOP
  turns consent off, then confirm the old proof cannot re-enable texting
  after a desktop restart.

The signed desktop route, provisioned carrier endpoints and actual delivery
remain pending. Existing local probe results cover synthetic transport only.

### Local messaging and professor email contracts

The renderer uses the loopback `POST /api` command endpoint with the current
`X-Imperium-Session` and same-origin request. For a configured SMS pilot:

- `texting-inbox` takes no fields. It returns the current scoped messages and
  available native actions. Opening the inbox does not start inference.
- `texting-request-draft` takes `inbound`, the exact retained receipt. The
  response echoes that receipt and the retained body if current consent permits.
- `texting-answer` takes `inbound`, the exact retained `body`, and the
  composer `text` the user submitted. It checks receipt and body before and
  after isolated local inference. The model receives no saved sources, tools, or
  prior conversation on this route. The result must explicitly contain a null
  `reply_status` for the renderer to offer a new reply.

The chat header shows an SMS inbox shortcut in a native window with an SMS
pilot configured. It opens the same local inbox as the typed command and
leaves the composer untouched. Launch does not read SMS. New Chat and a
confirmed native SMS disable retire a pending inbox read. A user-authored
inbox reply rechecks the current receipt, exact incoming body, reply status
and unchanged outgoing text before opening the protected native review.

The native inbox can start a professor email review, a dated Google Calendar
review, a Gmail inbox header preview, a reviewed deadline view, or a local
daily briefing from a recognized SMS. The user opens a local preview, then chooses to continue.
Both actions check the current receipt and exact retained body. The deadline
view uses the displayed date and time zone with current reviewed local inputs.
The briefing checks its original SMS again before showing the result.
When the chat observes SMS disable, it retires pending starts, SMS cards and
SMS-owned drafts. Unrelated desktop work stays.
Calendar review covers today through the next six days. The Gmail inbox
review names the current account before requesting up to five headers. The
normal provider approval steps apply. Workflow results stay in desktop chat.
Sending an SMS reply requires its own approval.

The owned native controller handles `sms-review`, `sms-send`, and
`sms-cancel`. `sms-review` accepts the current receipt and exact reply
wording. `sms-send` requires the native-confirmed review, which binds the
destination, exact body, current consent and approval. Browser reply approval
commands are available only to the explicitly configured synthetic sandbox.
Phone linking, enabling, and disabling are separate native actions. A proved
challenge stays current until enable, expiration or opt-out. A stale request
to start verification does not replace an unexpired proof. A configured
provider callback can reconcile a delivery outcome. Local inference
completion and submission acceptance alone do not establish delivery.

The native professor flow binds the recipient to current Canvas evidence and
uses `gmail-review`, `gmail-send`, and `gmail-cancel` for exact email
approval. The private `gmail-recorded-outcome` operation accepts Canvas
`generation`, `connection_id`, `user_id` and a `draft` with exact
`recipient`, `subject` and `body`. It uses the connected Gmail sender and
same journal fingerprint as submission. Its outcomes are
`gmail-already-accepted` with the original `receipt`,
`gmail-refused`, `outcome-unknown`, or `gmail-journal-missing`.
The shell separately reports an unavailable check. It does not create a send
attempt, obtain a mailbox read, renew authorization, or contact Gmail. A missing
record cannot establish whether an email was sent.

The tested evidence covers owned native control, a disposable generated
launcher, and synthetic provider transports. Signed desktop and live carrier
and Gmail acceptance are tracked separately.

For an uncertain send in the current chat, the renderer can reselect the
original Canvas recipient and use the same exact subject and message in a
`draft_outcome_only: true` request. This field is mutually exclusive with
`draft_local_only`. The protected outcome-only sheet offers Check and Cancel.
The check uses the current Gmail sender. The recovery state expires with the
chat and does not add any durable draft storage.
