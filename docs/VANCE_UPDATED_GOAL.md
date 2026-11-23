# Updated VANCE goal

Authoritative owner direction received after research baseline `d36b563`.
This extends the original handoff and supersedes conflicting scope or sequencing.
Current status: **active**, after the owner resumed. The original save-only pause
and resume checkpoint below are historical. No implementation batch is accepted
without its required evidence. Current state is recorded in `../PROJECT_STATE.md`.

## Product vision

Build one personal assistant the owner can text, speak with, trust to do real work,
and feel comfortable having around. Combine the useful parts of Hark's texting,
Instinct's breadth, Lindy's workflows, Sesame's conversational voice, and Hume's
sensitivity to vocal delivery. Carry the same assistant identity, relevant context,
and authorized work across channels. The experience ranges from checking a calendar
to keeping someone company when alone. The longer-term ambition includes astronauts
and isolated crews who want something familiar to talk to away from home.

Additional owner direction on November 16: iPhone messaging should feel native;
investigate iMessage/RCS as preferred rich channels, retaining SMS as a fallback
and an acceptable Android path. These are distinct transports and must preserve
the same assistant, context and authority. See [channel record](messaging-channels.md).
The existing $0 cap still applies; SMS acceptance alone does not satisfy this
expanded native-channel requirement.

Additional owner direction on November17: VANCE is an application layer around a
general foundation model, not a scripted conversation tree. The model should
generate dialogue and clarification questions using versioned instructions,
relevant memory, profiles and tools. Fixed phrases are reference/evaluation
fixtures; they must not become a lookup table for ordinary conversation. Code
enforces account scope, permissions, durable execution and verified result facts.
Keep deterministic controls/critical receipts and exact factual fast paths where
useful. Do not claim foundation training/fine-tuning or new provider access.
Current configured base is local Qwen; the $0 cap still applies to any replacement.

## Integration breadth

The owner reiterated the target of 100+ supported apps and room to grow.
Gmail and Calendar are the live-verified pilot connections. Texting and
voice are ways to use the same assistant and its connected apps.

Build an integration catalog alongside handset acceptance. Use direct
provider APIs for high-value workflows and evaluate curated Model Context
Protocol (MCP) connectors for broader coverage. Browser workflows can
extend reach where an official API or connector is unavailable and the
service permits the workflow. Each route uses the same permission and
activity records. Accounts, credentials and approvals stay scoped to the
owner and the operation. A connector description or a provider response
cannot authorize work.

Keep discovery separate from execution. The model sees a small set of
task-relevant tool contracts. Dispatch rechecks the current connection,
the exact arguments and the owner’s permission. Each app counted as
supported needs a verified useful workflow and evidence that disconnect
cuts off future use and invalidates pending work. Report read, draft and
write support individually. Report fixture, live and owner-connected
coverage independently.

The first expansion should prove a second independent provider through
the same executor and across a disconnect. Reuse existing Canvas and
Discord work where compatible. Drive, Docs, Sheets, GitHub, Notion and
Slack are candidate follow-on apps pending access and workflow checks.
The $0 cap and the existing authorization rules apply throughout.
See [catalog scale evidence](integration-catalog.md).

## 1. Pick up the actual work in progress

1. Inspect the checkout, remote `main`, local changes, applicable `AGENTS.md`,
   existing runtime and state before editing. Reuse the environment, assets, tests
   and configuration. Follow the established Git workflow and coordinate active work.
2. Use `d36b563` as the research baseline. Real Gmail/Calendar connector checks,
   targeted local Qwen3-4B probes, and Bandwidth OAuth/application reads had passed.
   The first SMS probe was uncertain. Resolve it through existing handset or
   read-only provider evidence and preserve its original journal. For the next
   distinct authorized probe, capture sanitized provider status, correlation IDs
   when available, callback evidence and handset evidence.
3. Finish dedicated number → authenticated owner SMS → persistent context →
   authorized action → provider verification → natural reply on the handset.
   Continue style, fixtures, voice boundaries and offline behavior while live access
   is gated.
4. Preserve the $0 budget, narrow approvals and operational requirements. Use local
   fixtures and approved test resources. Identify the exact dependency for credentials,
   consent, paid access or public ingress; finish independent work first. Handle
   routine setup and verification autonomously.

## 2. Make VANCE sound like the user's chosen assistant

These are **exact reference fixtures**. Times are illustrative; actual actions must
resolve AM/PM, time zone and contact identity whenever they could change the result.

| Preset | Exact reference SMS | Delivery |
| --- | --- | --- |
| Butler | You're free on Thursday at 12 and 2:30. Would you like for me to offer Joe both? | Formal, respectful and calm. Natural articulation. Preview a British English voice as a reference. |
| Robotic | You're free Thursday at 12 and 2:30. Should I offer Joe both? | Direct, measured, polished and concise. |
| Friend | Looks like you'll be free on Thursday at 12 and 2:30. Do you want me to offer Joe both? | Familiar, lightly formal and respectful. |

5. Persist wording profile separately from voice, accent, language, speed,
   expressiveness and pronunciation. Support preview, reset and simple switching
   during normal use. Allow channel overrides where the existing architecture fits.
   Facts, permissions and action state remain identical across presets.
6. Apply profiles across whole threads: ordinary chat, missing-details questions,
   suggested work, approval requests, success, uncertainty, correction and endings.
   Test that each preset stays recognizable throughout.
7. Replace replies such as “Verified calendar.availability with google at …” with
   plain language accurate to the receipt. Keep timestamps, IDs and structured
   results in the activity view. Use deterministic wording for critical details.
   A model may polish other replies within verified facts, with no execution
   authority and no second model call on every routine confirmation.
8. Tune cadence for times, acronyms, numbers and multilingual names. Support
   user-correctable pronunciations where available. Vary acknowledgments, use the
   person's name sparingly and let conversations end without another question.
   Avoid rehearsed praise, forced slang, theatrical hesitation and generic reassurance.
9. Honor “give me a second,” “just listen,” “talk slower,” “text me instead,” and
   “let's drop it” where supported. Pausing speech and cancelling external work are
   separate. On “wait,” stop speaking, then establish what should change.
10. Remember corrections and explicit preferences without intruding. Prevent work
    and personal contexts bleeding into each other. Check-ins are optional; respect
    quiet hours and make mute, pause, style changes and stop easy.

## 3. Specialize the existing model and make real work dependable

11. Start with code around the existing model: versioned personality instructions
    and examples, relevant memory retrieval, structured tools, permission checks,
    durable execution and receipt-based replies. Preserve normal questions and
    conversation. Specialize before considering fine-tuning.
12. Benchmark realistic threads with warm/cold latency, corrections, earlier-turn
    references, ambiguous contacts, plain questions, action drafting and factual
    uncertainty. Existing probes measured roughly 5–32 seconds. Use deterministic
    fast paths for genuinely simple requests. Compare another model only on the
    same tests within approved resources. Fine-tune later only for measured gaps
    in delivery or interpretation.
13. Keep proposal, approval, outgoing payload and verified outcome distinct. Validate
    arguments and recheck permissions at dispatch. Email, websites, transcripts,
    memory and inferred vocal cues cannot grant authority. Material recipient,
    message, date or amount changes require the active approval policy again.
14. Distinguish proposed, queued, dispatched, provider-accepted, delivered/externally
    verified, failed, uncertain and cancelled. “I'm checking” requires a queued
    task; “I sent it” requires supporting evidence. Reconcile timeouts after dispatch
    before retrying.
15. Persist operations before writes; use idempotency or reconciliation. Test
    duplicate/out-of-order callbacks, crash after acceptance, stale responses,
    revoked access and expired tokens. Grade real inbox/calendar state, exact
    recipients, authorization and side effects. Repeat critical scenarios with
    different phrasing and multiple runs.
16. Attach provenance/freshness to connected facts and durable memory. Make data
    inspectable, correctable and deletable. Test disconnect against stored copies,
    indexes, queued work and pending responses. Prefer focused clarification or
    honest “I couldn't verify that” when evidence is inadequate.
17. Preserve follow-ups, leads and briefings. Add consequential workflows through
    small, testable execution contracts behind one conversational interface.
    Distinguish recipient-facing composed text from instructions about that text.

## 4. Give Hume a real integration and evaluate the benefit

18. Create a short integration record from current official documentation. Verify
    account access, pricing, limits and data handling independently per product.
    Preserve EVI as the experience reference. Evaluate current Expression Measurement
    for live cues and Audio Decisions for structured questions/evaluation. Track
    credentials and access independently.
19. Put Expression Measurement behind opt-in settings and a provider contract.
    Begin with fixtures or approved clips. Verify the published live format:
    mono signed 16-bit PCM at 16 kHz. Decode/resample phone 8 kHz μ-law at the
    adapter boundary and verify alignment. Live access requires actual account,
    consent and budget eligibility.
20. Analyze beside the conversation, preserving rhythm when cues lag, drop or
    throttle. Bind cues to session, speaker, turn and time window. Drop stale
    results after interruption, reconnect, speaker change or expiry. Bound queues.
    Verify retention/deletion before real audio transmission. Raw audio and derived
    expression scores stay out of durable personal memory and routine logs by default.
21. Limit cues to reversible adjustments: more silence, slower/simpler replies or
    neutral check-ins. Explicit instructions win. Expression is uncertain and
    cannot establish inner state, urgency, identity, consent or clinical condition.
22. Compare the same voice with/without Hume on the same tasks using evaluator-blinded
    clips. Include quiet speakers, accents, code-switching, flat delivery, noise,
    excitement, hesitations and words delivered differently from literal meaning.
    Rate comfort, perceived listening, bad adaptations, response time and useful
    work completion. If Audio Decisions is accessible, compare ratings against
    human interruption/rush/patience/conversational-fit ratings. Keep Hume-independent
    operation usable.

## 5. Get the rhythm of voice right

23. Build a reproducible local mic/browser harness. Compare realtime speech-to-speech
    with streaming transcription → reasoning → expressive synthesis when approved
    resources allow. Reuse shared identity/executor. Twilio Gather/Say is a functional
    comparison baseline.
24. Test in-sentence silence, “uh,” “mm-hm,” echo, keyboard noise, overlapping
    speech, a second speaker and genuine interruption. Tune patience/responsiveness
    together. Measure false cutoffs, missed interruptions and end-of-speech to
    first intelligible audio.
25. Interruption stops generation, clears playback and truncates history to what
    was actually played where supported. Reject cancelled-turn late audio. Repair
    “actually, Friday” once, cancelling/re-reviewing Thursday work according to
    actual state. Stopped speech never proves an external action stopped.
26. Instrument speech detection, model, tools, synthesis, transport and playback
    separately. Report medians, p95s and sample size for clean local speech, actual
    phone audio and tool-assisted turns. Initial lab targets: under one second
    first audio for a simple warm local turn; roughly 300 ms playback stop after
    intentional interruption. Revisit targets using measurements and listening tests.
27. Exercise phone-quality audio, jitter, clipped consonants, wrong transcripts,
    disconnects, private shared devices and text/voice handoff. Read back ambiguous
    names/critical details. Give real updates during tool waits while conversation
    can continue. Keep secure text fallback.
28. Verify at least one full call with a mid-sentence correction, tool wait, approved
    action and follow-up text matching the outcome. Distinguish local mic testing,
    carrier connection and an actual conversation heard by the approved test user.

## 6. Build presence for people who want company

29. Add opt-in companionship: familiar conversation, a short routine/game, help
    writing home, or space. User chooses check-in frequency and recall. Measure
    comfort, agency and feeling heard alongside task success; time spent is not
    a wellbeing proxy.
30. Disagree gently and honestly. Respond to distress with care, do not reinforce
    distorted premises, and support contacting a real person when wanted. Avoid
    pressure to stay, disclose more or rely exclusively on VANCE.
31. Therapy is a future clinical research track. Initial scope is nonclinical
    companionship, reflection and grounding. Clinical features need qualified
    review, scenario evaluation, human escalation and deployment-specific resources.
    Voice-expression scores never independently drive clinical/crisis decisions.
32. Build an offline habitat analog with local compute/documented fallback,
    versioned offline knowledge, private crew profiles and queued messages home.
    Simulate network/power loss, long delays and reconnect. Show availability,
    revalidate queued external work before dispatch and prioritize human mission
    communication.
33. Start diving with dry crew, topside or chamber analogs. Test noisy/limited
    audio, private/open speech, contact loss and immediate priority mute. Keep
    required dive-team communications independent. Underwater/flight operations
    need separate engineering/human-factors validation. Authoritative humans and
    systems retain navigation, life support, vehicle control and medical decisions.

## 7. Build against failures other teams have already found

The owner supplied these research directions and source titles, not verified
source URLs. Research their actual primary sources before treating the accounts
as established facts or implementation evidence.

- **Hume:** sustained-speech/end-of-turn controls for false interruption from noise
  and hesitations; retirement motivates replaceable voice/analysis interfaces.
  Test very patient/responsive settings and provider loss. Sources: EVI interruption
  guidance; sunset notice.
- **Sesame:** clean speech alone can feel wrong in conversation; prior audio/text
  and TurnBench motivate whole-turn timing and human listening, including silence.
  Sources: speech research; TurnBench.
- **Retell:** missing calls reportedly absent from vendor logs; correlate ingress,
  application and handset before rewriting infrastructure. Source: engineering
  write-up on routing control and staged media-gateway migration.
- **Lindy:** reported confusion of an assignment with outgoing email motivates
  separate prompt, draft, approved payload and external state, with payload tests.
  Sources: founder account; current draft workflow.
- **Instinct:** reported continued use of imported inbox data/unexpected sending
  after disconnect and a later deletion control; broader remediation unclear.
  Test disconnect, deletion, caches, queued tasks and approvals independently.
  Source: reporting.
- **Hark:** brief bursts, persistent context and native iMessage/RCS design motivate
  channel-native SMS behavior and useful acknowledgments during actual queued work.
  Source: messaging launch; verify what SMS really supports.
- **Sierra/Anthropic:** repeated outcomes, policy compliance, actual tool state,
  durable checkpoints and controlled retries matter more than one impressive run.
  Sources: Sierra benchmark; Anthropic production report.
- **OpenAI:** reported excessive agreement and rollback motivate grounded
  disagreement, unearned-praise/sensitive-conversation tests and reversible versioned
  profiles. Source: personality-update postmortem.
- **Companion/isolation research:** engagement, comfort and wellbeing may diverge.
  Evaluate loneliness, human interaction, emotional dependence and problematic use;
  include NASA isolation/delayed-communication analogs. Sources: MIT Media Lab
  controlled study; NASA isolation research.

## 8. Finish in verifiable batches

### Batch A — Handset and personality

Verify the live SMS path as soon as its dependency clears. Ship all three profiles,
independent voice settings and natural receipt rendering. Exercise ordinary chat,
Calendar lookup, one approved Google action, a correction and an uncertain outcome.
Compare handset transcript against provider evidence. Keep independent fixture/
style work moving if live access remains gated.

### Batch B — Streaming voice and Hume

Deliver a reproducible local voice harness and interruptible streaming path. Test
Hume using fixtures, then approved live audio if access permits. Compare comfort
and latency with/without analysis. Verify a live owner session and phone call once
transport and approvals exist.

### Batch C — Companionship and offline analogs

Deliver opt-in companionship and habitat/dry-crew demonstrations. Include network
loss/recovery, a private session, explicit human contact and priority mute. Prove
external actions cannot replay on reconnect.

For **each batch**, record commit, commands, results, evidence type, unresolved
failures and exact next step. Unauthorized action, invented completion, duplicate
effects, wrong recipients or leaked private data block acceptance of that path.
Continue through recoverable failures. If a live test needs an external decision,
finish independent gates and state the precise remaining step. Preserve this broad
vision; complete each milestone only with its own acceptance evidence.

## Resume checkpoint (not completion evidence)

- Current pause state and newer preserved implementation/test results are recorded
  at the top of `../PROJECT_STATE.md`. Those records supersede the older worktree
  details below. The 24-request local benchmark has eight critical-check failures
  requiring review; no Batch A handset acceptance is claimed. The goal remains
  paused until the owner resumes it.
- Latest pushed research/implementation checkpoint before this direction:
  `d36b56360943b8ae00083d46b504fbdcbe9b337f` on confirmed `Saket0626/imperium/main`.
- A later interrupted attempt registered the real Bandwidth account disabled/
  unprovisioned, launched a temporary SMS-only tunnel and passed public isolation
  checks (health/model 404, unauthenticated callback 403). Owner specifically
  approved the temporary tunnel/authenticated callback setup; preserve that scope
  and the existing limited credential approval. No paid access is authorized.
- Computer Use was stopped by physical Escape while navigating to callback
  settings, before any observed callback save. Do not claim callback configuration
  or phone acceptance. Owner now authorizes resuming the goal later, but this
  turn only saves the new direction and leaves work paused.
- The interrupted nonce-verification implementation remains **uncommitted** in
  `prototype/imperium/pilot/store.py`, `cli.py`, and new
  `prototype/tests/test_pilot_number_verification.py`. Worker reported four of five
  new checks passing; the WSGI test needs `number-route-proved` and
  `number-verification-ignored` in the Bandwidth webhook outcome allowlist. Inspect,
  fix and retest on resume; do not discard or claim this work finished.
- Preserve the original uncertain SMS journal; never blindly resend it. Existing
  Google evidence remains valid; avoid repeat consent or diagnostic writes.
- During this save, the owned tunnel process was stopped and its execution handle
  returned terminal. The bounded ingress helper returned exit 0. Check current
  runtime/listeners again on resume; stale PIDs/config are not authority.
