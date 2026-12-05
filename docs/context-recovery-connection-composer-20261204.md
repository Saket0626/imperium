# Conversational continuity and chat-first connection discovery — 2026-12-04

This is a targeted release delta on `a456d03a`, not an acceptance of every
VANCE track. Prior working Google consent and messaging/voice boundaries are
preserved. No provider credential or paid resource is required.

## Reasoning context recovery

When the actual authenticated loopback model gateway refuses an oversized
context, or the current prefill safeguard reduces it, the bounded 2,048-byte
optional recovery selection now keeps a complete most recent exchange before
considering an earlier relevant exchange. Retrieval terms exclude common
English connective words, score the whole exchange, and use recency for ties.
A related latest exchange that cannot fit is omitted as a whole, rather than
resurrecting an earlier answer or a matching old optional saved fact. The
journal records and existing explicit planning/approval constraints are
preserved. Full ordinary inference, exact current turn and context budget,
closed schema, single retry, and scope rules are unchanged. The existing
omission instruction tells the model to ask when details are absent; this is
not proof of semantic model recall for every possible correction.

Matched actual loopback gateway fixture comparison, original selector from
`git show a456d03a:prototype/imperium/pilot/reasoning.py` vs new selector:
**0/3 to 3/3** (large old match displacing correction, an older answer-only
reference against a filler-word distractor, and partial latest exchange with
stale matching memory). This evaluates transmitted context, not real model
answer quality. Report `.vance/context-recovery-comparison-20261204/report.json`,
SHA-256 `4bdba26ff0c3b682791ad023231edeeffbfec90e11ca6dc057e90a5eb342f8e0`.
190 integrated source tests passed in 66.742s, covering the gateway, reasoning,
profile threads, local voice, draft review and reference extraction.

## Chat-first connection navigation

An idle authenticated normal owner can type `Show my connections`, or an
explicit standalone request like `Can you connect to Microsoft To Do?`.
Resolve against the already-visible directory's exact provider/app labels,
not a separate hardcoded list or an LLM. A unique non-Google match opens the
existing filtered directory and available inert guide. A saved grant shows
saved authorization, not live access. A blocked setup shows the documented
requirements. A local chat acknowledgment is clearly labeled Setup, is
session-ephemeral, and is not a model reply or an action receipt. No OAuth,
credential handling, provider call, dispatch, journaled work or new permission.
Google account/Gmail remains on the existing actual consent flow. Unknown,
ambiguous, mixed-work and multiline requests are not intercepted; private,
offline, hidden and ended sessions cannot reveal the directory. Setup for
non-Google providers still requires their actual prerequisites and consent.

The authenticated browser uncovered real drift: two server-blocked providers
(Outlook Contacts and Microsoft Teams) were incorrectly classified by the JS
metadata as ordinary setup-needed. Fixed their exact closed dependency map;
new test asserts exact host/renderer map equality for every provider.
Actual Chromium browser ran saved/not configured/blocked/all navigation,
private/offline rejection, search/filter/removal cancel, responsive 390px
coverage and session retirement against the real local host and synthetic
grants. 49 directory surfaces, five fixture saved grants, zero model or
provider calls. Report `.vance/connection-composer-scope-proof-20261204/report.json`,
SHA-256 `5257693ea073785c90bec4b0e5ee9049168c676f65c72760094c0ce289b06421`. Actual first-time Google consent/deny/cancel/retry and inbox
browser still passes, zero inbox model calls, 218.0/209.1 ms click-to-review,
three exact fixture GETs, zero actual provider calls or sends. Report
`.vance/google-connect-shortcut-regression-20261204/report.json`, SHA-256
`a8fdf238b55e69899a686af956d5ff12a6a2ac6bbf63769dc9e9ed651de18012`.

## Product-wide next gates (unchanged)

The target remains an exceptional real assistant across channels: ordinary
model-generated dialogue and correction, meaningful work with verified
receipts, frictionless provider onboarding, expressive interruption-aware
voice, private durable context, optional companionship, offline recovery and
reliable operations. This checkpoint does not substitute connector metadata
for completed work or local audio fixtures for an actual human conversation.
Native iMessage/RCS and the Bandwidth 403 require their independent permitted
transport/provider evidence; Hume requires independent entitlement, retention,
consent and $0 access; actual human voice and comfort require user/listener
evidence. The existing original uncertain SMS must not be retried. Full
system regression acceptance is still open until an exact run passes.

## Immutable release and measured navigation

Exact product commit `845610eaba657052f8e2ad56c2b6cb84d3420daf`:
**308/308** tests passed across 13 selected modules in 112.929s,
no failures, errors or skips. Offline wheel built in 4.062s, 570 runtime
files matched source bytes, actual fixtures imported the exact wheel.
Wheel SHA-256 `bdeefcfb9038323c14ac45fa11c10d839e6d604169b22ed377e9c1e72f96dc9f`;
report `.vance/continuity-connection-archive-20261204/report.json`, SHA-256
`4e19e9e48358f915c95e39f62a847a777c896b836ac1ce20e0f1f2abcaaad3bc`.
This is not the full 4,345-case regression rerun.

Final authenticated browser timing: 15.3ms from submitting the exact
Microsoft To Do setup request to visible guide, 15.7ms from submitting
Notion to its visible saved-authorization entry (one run each, local UI,
not provider connection/consent or network speed). Full private/offline
scope tests repeated, zero provider/model calls. Timed report
`.vance/connection-composer-timed-proof-20261204/report.json`, SHA-256
`aa3b144da6b4d2ff6ec68dd1e60ee29bb858c071d847b66bb1e82a27dae4ea4c`.
No actual provider writes, no spending; owner background scheduled task
remained Disabled.

Distinct cross-channel source regression (Telegram/Studio continuity, context
handoff, RCS runtime and Bandwidth integration): **204/204** tests in 99.986s.
This is local fixture transport, not carrier or handset verification.
