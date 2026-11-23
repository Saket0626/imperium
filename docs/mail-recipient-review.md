# Recipient evidence for standing mail grants

## Confirm an unresolved named recipient before review

For a recognized named Gmail request with no confirmed contact, VANCE
asks the owner for the exact address. A single address in a saved note,
an address in the requested body and a standing send grant cannot resolve
the name. When the request already contains the exact subject and body,
the host can ask before it calls the model. For an open draft it checks
the model's proposed recipient against the contact binding before it saves
the review. It can still use the model to understand the request.

The subject and body carry over if the authenticated owner supplies an
address after the question arrives. The new draft still has a separate
exact review and approval. The bound voice follow-up also requires the
question's playback acknowledgment. Directly addressed requests and
Gmail replies keep their own existing review and source checks.

The `9bcdfde` package put a fixture note and body address into a review
for a different named recipient. The new signed RCS case produced no
draft and no Gmail calls. The exact RCS request accepted an address answer,
showed the original subject and body in the new review, and reached
fixture Sent once after a delivered review and separate approval. The
local voice case blocked a plausible address, acknowledged the question
and bound the spoken answer to the original request for a new review.

The same signed RCS request used the pinned Qwen3-4B startup snapshot on
both packages. The previous replay made one model call and asked in
17.28 seconds. The updated package asked in 0.11 seconds with zero model
calls. Both replays verified the one exact fixture message after separate
approval. Both local listeners closed. The matched reports are in
`.vance/mail-address-model-candidate` and `.vance/unconfirmed-named-mail-model`.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
$old = (Get-Item .vance/wheels/mail-destination-before-review/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$old;$parser;prototype/tests;ops"
& $python -m unittest -v -k unconfirmed_named_mail test_pilot_rbm test_pilot_draft_review

& ./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/confirmed-mail-address-final
$wheel = (Get-Item .vance/wheels/confirmed-mail-address-final/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& $python -m unittest -q -k unconfirmed_named_mail -k natural_mail_draft_cues test_pilot_rbm test_pilot_draft_review
& $python -m unittest -q test_pilot_rbm test_pilot_rbm_runtime test_pilot_draft_review test_pilot_google_review test_pilot_google test_pilot_policy test_pilot_profiles test_pilot_messages test_pilot_local_voice test_pilot_voice_service test_pilot_bandwidth_integration test_pilot_reply_evidence test_pilot_revisions test_pilot_service test_pilot_context_handoff test_pilot_leads
& $python -m unittest -q -k mail_recipient -k exact_review -k contact test_pilot_bandwidth_voice.BandwidthVoiceTests
& $python -u .vance/probe-unconfirmed-named-mail.py .vance/NEW-unconfirmed-named-mail-model --candidate
```

All 696 related packaged tests passed, including ten signed phone cases.
The four focused cases passed three packaged runs. All 160 packaged runtime
files matched source. Ruff, formatting, targeted Mypy, compilation and
dependency checks passed. Owner runtime disabled, $0. Live handset delivery
still depends on resolving the saved Bandwidth HTTP 403.

## Ask for a usable email address before review

The proposal transaction for text and voice applies Gmail's existing
single-address check before it creates a send or reply review. This catches
bare names, display-name forms and address lists. A named new-email request
can ask for the exact address, retain the original quoted fields and bind the
answer to the delivered question. The resulting draft gets its own exact
review and approval. A reply still needs its original Gmail source and asks
for a complete request with one address when the recipient is unusable.

The worker independently checks the destination before opening the connector.
The Google connector also checks it before token refresh or any Gmail request.
An invalid destination on an older queued task fails locally. None of these
checks establish that an otherwise supported mailbox exists or can receive mail.

The previous wheel opened a review with `To: "Chen"` in signed RCS and a
Gmail reply with `To: "Alex"` in the local voice session. The new RCS
replay requests the address, verifies that no action or Gmail request exists,
then delivers the exact review after the address answer. The approved
message reaches fixture Sent once across duplicate approval delivery. MIME
readback checks the exact destination, subject and body. Local voice makes
no action for the invalid reply. The older queued case never opens a
connector, and the direct connector cases never load credentials.

In a matched local Qwen3-4B replay with no confirmed alias, both packages
received `Chen` in the model's recipient field. The new package asked
“What's the email address for Chen?” and created no action on that turn.
After the delivered question, the address answer reached exact review in
0.11 s without another model call. The approval produced one exact fixture
Gmail send. Both local model listeners closed. Reports are in
`.vance/mail-address-model-baseline` and `.vance/mail-address-model-candidate`.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
$old = (Get-Item .vance/wheels/short-contact-draft-final/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$old;$parser;prototype/tests;ops"
& $python -m unittest -v -k invalid_mail test_pilot_rbm test_pilot_draft_review test_pilot_google
& $python -u .vance/probe-mail-destination-before-review.py .vance/NEW-mail-address-model-baseline

& ./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/mail-destination-before-review
$wheel = (Get-Item .vance/wheels/mail-destination-before-review/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& $python -m unittest -q -k invalid_mail test_pilot_rbm test_pilot_draft_review test_pilot_google
& $python -m unittest -q test_pilot_rbm test_pilot_rbm_runtime test_pilot_draft_review test_pilot_google_review test_pilot_google test_pilot_policy test_pilot_profiles test_pilot_messages test_pilot_local_voice test_pilot_voice_service test_pilot_bandwidth_integration
& $python -m unittest -q -k mail_recipient -k exact_review -k contact test_pilot_bandwidth_voice.BandwidthVoiceTests
& $python -u .vance/probe-mail-destination-before-review.py .vance/NEW-mail-address-model-candidate --candidate
```

All 528 related packaged tests passed, including ten signed phone tests.
The four regression cases passed three additional runs. All 160 runtime
files matched the wheel. Ruff, format, compile, dependency and five-file
Mypy checks passed. `engine.py` retained its existing `isinstance` typing
diagnostic on both versions. Owner runtime disabled, $0. The existing
Bandwidth HTTP 403 still gates the live handset acceptance run.

## Draft to the confirmed address for a unique short name

A supported request such as “Email Chen” can use an owner-confirmed
contact when the complete name fragment resolves to one address. Aliases
for the same address count as one contact. A competing address in a
saved note can still trigger clarification, and an unquoted competing
address in the request prevents the short-name binding. The proposal
stores the selected contact revision and requires exact approval even
when a standing grant covers that address.

A request with a supported exact subject and body forms a draft without
inference. An open request still lets the model write the draft. VANCE
binds the address before building either review. If the contact changes
or another address matches during inference, the draft transaction asks
for fresh confirmation. An expired contact blocks dispatch after approval.

Two signed local Qwen3-4B trials used the same restored startup cache.
The previous build proposed `Chen` as the literal draft recipient, then
asked about multiple contacts on the open request even though the fixture
had one confirmed Chen. The fixed literal draft reached review in 0.09 s
with zero model calls. The open draft used one model call and reached
review in 22.64 s. Both used the confirmed address and required a separate
approval. Each reached fixture Sent once, checked against its exact
recipient, subject and body. The first multiline comparison in the
benchmark treated SMTP line endings as content changes. The repeat checks
the MIME body using normalized line endings and the expected final newline.
All private model listeners closed.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
$old = (Get-Item .vance/wheels/contact-surname-review/*.whl).FullName
$wheel = (Get-Item .vance/wheels/short-contact-draft-final/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$old;$parser;prototype/tests;ops"
& $python -m unittest -v -k short_mail_name test_pilot_rbm.RbmTests test_pilot_draft_review.RecipientReviewTests
& $python -u .vance/probe-unique-short-contact.py .vance/NEW-short-contact-baseline
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& $python -u .vance/probe-unique-short-contact.py .vance/NEW-short-contact-current --candidate
& $python -m unittest -q test_pilot_rbm test_pilot_rbm_runtime test_pilot_draft_review test_pilot_google_review test_pilot_policy test_pilot_profiles test_pilot_messages test_pilot_local_voice test_pilot_voice_service
& $python -m unittest -q -k mail_recipient -k exact_review -k contact test_pilot_bandwidth_voice.BandwidthVoiceTests
```

The private reports are in `.vance/short-contact-baseline`,
`.vance/short-contact-current` and `.vance/short-contact-current-final`.
All 346 related packaged checks passed, including ten signed phone cases.
All 160 runtime files matched the wheel. Ruff, formatting, compilation,
dependencies and targeted typing passed, with the same existing engine
`isinstance` diagnostic on both builds.
The workflow uses signed local messaging, typed voice and fixture Gmail.
Live handset acceptance remains open. Owner runtime disabled, $0.

## Ask which person when a surname is shared

“Email Chen” now checks confirmed contacts whose saved names end in
the whole word `Chen`, as well as the existing exact and beginning-of-name
matches. Two distinct addresses trigger a question before inference
or proposal. A competing address in a saved note can trigger an exact
address question. The note supplies no selectable recipient. The submit
path repeats the ambiguity check before saving a model-proposed review.

On the previous wheel, the signed RCS fixture drafted to the first Chen
instead of asking. It could also draft to that address if a second Chen
was added while the model ran. The fixed fixture asks first in both
cases. Choosing Maya Chen after the delivery receipt opens a separate
review with the original quoted subject and body. Its exact approval
and a duplicate approval caused one fixture Gmail send to Maya Chen.
The voice fixture distinguished two Unicode display names, excluded a
different account and excluded `Achen` from a `Chen` match.

Two matched signed RCS threads used the pinned local Qwen3-4B and the
same restored startup cache. The previous Friend thread guessed Alex
Chen from a two-address note in 16.24 s. The previous Butler thread
asked which confirmed contact in 24.09 s. Updated Friend asked for
the exact address in 0.09 s and Butler offered both confirmed names in
0.06 s. Both updated questions used zero inference calls. Selection,
review delivery and fresh approval produced one exact fixture email
per thread. Ordinary questions still used Qwen and answered correctly
in all four runs. Their reply times were 8–10 s on the previous wheel
and 19–25 s on the new wheel, where they followed more turns. Both
private model listeners closed.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
$old = (Get-Item .vance/wheels/phone-backchannel-evidence/*.whl).FullName
$wheel = (Get-Item .vance/wheels/contact-surname-review/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$old;$parser;prototype/tests;ops"
& $python -m unittest -v -k surname test_pilot_rbm.RbmTests test_pilot_draft_review.RecipientReviewTests
& $python -u .vance/probe-surname-mail-review.py .vance/NEW-surname-mail-baseline
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& $python -u .vance/probe-surname-mail-review.py .vance/NEW-surname-mail-current --candidate
& $python -m unittest -q test_pilot_rbm test_pilot_rbm_runtime test_pilot_draft_review test_pilot_google_review test_pilot_policy test_pilot_profiles test_pilot_messages
& $python -m unittest -q -k mail_recipient test_pilot_bandwidth_voice.BandwidthVoiceTests
```

The two private model reports are in `.vance/surname-mail-baseline` and
`.vance/surname-mail-current`. All 247 related packaged tests passed,
including nine signed phone tests. All 160 runtime paths in the wheel
matched source. Ruff, formatting, typing, compilation and dependency
checks passed. The evidence uses signed local messaging, typed voice
and fixture Gmail. Live handset delivery remains open. Owner runtime
disabled, $0.

## Ask which recipient in ordinary email drafting requests

The existing contact check now covers requests like “Could you write Alex
an email?” and “Email Alex to ask if Thursday works.” When two saved
addresses match, VANCE asks which Alex before inference or draft creation.
A selection after the question was delivered can restore the original
request. A quoted subject and body stay exact. The resulting action still
needs review and approval. The standing send policy keeps its existing
recipient requirements.

The `4a471c8` package sent four proposed reviews for a guessed address when
the fixture model chose the first Alex. The updated signed RCS test asks
for clarification on all four phrasings with zero model calls or drafts.
The last request carries through selection of the second Alex and a
separately delivered review. The fixture mailbox records one exact recipient,
subject and body after approval, including on duplicate approval. The local
voice test asks about two saved Unicode names on the same drafting path.
The parser tests also exercise quoted references and an ordinary writing
request outside email.

Two matched signed RCS threads used the pinned Qwen3-4B with instruction
v23 and the same restored startup snapshot on both packages. The previous
Friend thread proposed Alex Chen from a two-address note in 19.38 s.
The previous Butler thread asked about the two confirmed names in 22.94 s.
The updated Friend and Butler requests asked in 0.11 s and 0.09 s with
zero proposal or inference. The Friend thread then used a supplied address.
The Butler thread used the selected confirmed alias. Each verified one
exact fixture Gmail message after the delivered review and fresh approval.
The underlying recipient check handles only recognized request forms.

The model answered the separate hexagon question correctly in all four
threads. Those turns took 12.50–14.64 s on the previous build and
31.75–32.11 s on the updated build, where they followed the longer
selection and approval exchange. Ordinary conversation latency remains
open. Both model listeners closed. The private reports are under
`.vance/natural-mail-prior` and `.vance/natural-mail-current`.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/natural-mail-recipient
$prior = (Get-Item .vance/wheels/private-home-voice-recheck/*.whl).FullName
$wheel = (Get-Item .vance/wheels/natural-mail-recipient/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$prior;$parser;prototype/tests;ops"
& $python -m unittest -q -k ambiguous_mail_recipient_in_natural test_pilot_rbm.RbmTests
& $python -u .vance/probe-natural-mail-recipient.py .vance/NEW-natural-mail-prior
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& $python -u .vance/probe-natural-mail-recipient.py .vance/NEW-natural-mail-current --candidate
& $python -m unittest -q -k natural_drafting -k natural_mail -k ambiguous_mail_recipient_on_voice test_pilot_rbm.RbmTests test_pilot_draft_review
& $python -m unittest -q test_pilot_bandwidth_integration test_pilot_rbm test_pilot_rbm_runtime test_pilot_messages test_pilot_sms_parts
& $python -m unittest -q test_pilot_policy test_pilot_draft_review test_pilot_revisions test_pilot_service test_pilot_profiles test_pilot_reasoning
& $python -m unittest -q test_pilot_google test_pilot_google_review test_pilot_local_voice test_pilot_voice_service test_pilot_context_handoff test_pilot_privacy
& $python -m unittest -q -k mail -k recipient -k exact_review test_pilot_bandwidth_voice.BandwidthVoiceTests
```

All 755 targeted packaged tests passed, including 11 signed phone tests.
Three focused cases passed in three runs. Ruff, formatting, targeted typing,
compilation and dependencies passed. All 160 packaged runtime files
matched source. The current owner's local readiness report still says
`unconfigured` for RCS. Live iPhone delivery and the Bandwidth outbound
403 remain open. No live Google or carrier writes occurred. The owner
runtime stayed disabled and spending was $0. The protected configuration
and owner journal matched their saved hashes.

## Carry an open email recipient question from a call to text

An authenticated caller can say “text me instead” after VANCE asks which
recipient they meant. VANCE texts that question through the configured
owner route. It keeps the original email request, contact revisions and
question deadline. If Bandwidth SMS would alter a name or split the list
across messages, the text asks for the exact address. A reply naming one
of the omitted options triggers an address read-back.

An answer needs the same authenticated text route and a recorded delivery
no later than the answer's provider timestamp and intake. A delayed callback
cannot turn an earlier answer into a choice. A fresh answer can resume the
same question after the wait notice. Changed contacts, superseded context
and expired questions no longer qualify. If delivery comes after expiry
while the call is waiting, VANCE asks for the email request again and keeps
the call open. Untimed SMS cannot carry a recipient answer for this handoff.

The selection reopens the draft for separate exact review. An explicit
subject and body survive the move between channels. Signed Bandwidth Gather
and RCS tests verified one Gmail fixture send after approval. Signed
streaming voice and SMS tests did the same without a playback receipt.
Both inspected the exact recipient, subject and body in fixture Sent.
The previous `44e4024` wheel sent a generic handoff and dropped the pending
recipient question in both a direct test and a delayed-answer test.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/mail-recipient-carrier-handoff
$wheel = (Get-Item .vance/wheels/mail-recipient-carrier-handoff/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& $python -m unittest -q -k handoff test_pilot_bandwidth_voice
& $python -m unittest -q -k mail_recipient_handoff test_pilot_bandwidth_voice
& $python -m unittest -q test_pilot_rbm test_pilot_draft_review test_pilot_messages test_pilot_bandwidth_integration test_pilot_voice_service test_pilot_local_voice test_pilot_context_handoff test_pilot_google_review test_pilot_privacy test_pilot_profiles test_pilot_profile_threads test_pilot_voice
```

All 500 distinct packaged tests passed, including 40 carrier handoff cases.
The nine focused cases passed in each of three repeat runs. All 160 packaged
runtime files match the source. Lint, formatting, compilation, dependency
checks and typing for six changed modules passed.
Both the previous and current `engine.py` report the same mypy error at
the existing `isinstance` call on line 85.

The isolated runs used simulated carrier and Google responses. No handset
delivery, physical speech playback or live Google write was tested. The
owner task stayed disabled and spending was $0. Bandwidth still needs to
diagnose free outbound SMS authorization using the saved 403 correlation.
After transport is available, repeat the handoff on an approved live call
and match the incoming and outgoing evidence with what the owner received.

## Ground generated subjects in the email request

`vance-mail-subject-v1` adds a host instruction when the current turn is a
recognized new-email request and `gmail.send` is available. It asks Qwen to
preserve a supplied subject and use the body's main topic when the subject
is open. The guidance covers a follow-up that reuses a confirmed recipient.
It uses the same inference call. Tool authority, exact approval and receipt
verification stay with the existing executor. Ordinary questions and actual
thread replies use their existing prompt path.

The matched local Qwen runs used signed RCS, a typed voice selection for the
running-late case, the same restored startup cache and isolated Gmail HTTP.
The grader checked topic words and inappropriate reply prefixes when the
subject was generated. It also checked the exact quoted body and recipient,
the literal subject control and the ordinary answer. Topic words are a bounded
rubric. The table preserves the actual phrasing for review.

| Case | Previous instructions | Subject guidance |
| --- | --- | --- |
| Running late after voice recipient selection | Late Notice | Late |
| Ask for an equipment quote | Request for Signed Equipment Quote | Signed equipment quote by Tuesday |
| Thank someone for demo notes | Re: Scooter Demo Notes | Scooter demo notes |
| Share photos | Lantern photos | Lantern photos ready to download |
| Owner's literal subject | Re: Radio log | Re: Radio log |
| Ordinary question | A hexagon has six sides. | A hexagon has six sides. |

The first paired sample passed five of six checks on the prior package and
six of six with the guidance. Both arms reached one fixture email per approved
draft. The fixture mailbox matched each exact reviewed subject, body and
recipient, including the literal `Re:` subject. The existing Gmail reply test
verified its genuine thread and approved recipient. Both startup checks reused
3,962 cached prompt tokens and closed their local listeners.

The two-case repeat ran the guidance package first and the previous package
second. The previous package again produced `Re: Scooter Demo Notes`.
The guidance again produced `Scooter demo notes` and used `Late arrival` for
the spoken-selection draft. Across both runs the previous package passed
six of eight checks and the guidance passed eight of eight. The first six
intake-to-reply medians were 14.86 and 24.65 s, with the guidance run sharing
the host with packaged tests. In the isolated two-case repeat the medians
were 19.51 and 22.45 s. These small samples leave the wider latency effect
open. The guidance stays scoped to new draft requests.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
$prior = (Get-Item .vance/wheels/mail-recipient-readback/*.whl).FullName
$env:PYTHONPATH = "$prior;prototype/tests;ops"
& $python -u .vance/probe-mail-draft-subject.py .vance/NEW-mail-draft-subject-prior
./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/mail-draft-subject-guidance
$wheel = (Get-Item .vance/wheels/mail-draft-subject-guidance/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& $python -u .vance/probe-mail-draft-subject.py .vance/NEW-mail-draft-subject-candidate
& $python -u .vance/probe-mail-draft-subject.py .vance/NEW-mail-draft-subject-candidate-repeat arrival-voice demo
$env:PYTHONPATH = "$prior;prototype/tests;ops"
& $python -u .vance/probe-mail-draft-subject.py .vance/NEW-mail-draft-subject-prior-repeat arrival-voice demo
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& $python -m unittest -q test_pilot_reasoning test_pilot_readiness test_pilot_model_supervision test_pilot_model_runtime test_pilot_rbm test_pilot_draft_review test_pilot_google test_pilot_google_review test_pilot_messages test_pilot_local_voice test_pilot_voice_service
```

The package passed 385 tests. Eight focused cases passed three repeats.
Lint, compilation, dependencies and two-module typing passed. All 160
runtime paths matched source. The four private reports are indexed in
`.vance/mail-draft-subject-evidence.json`. Owner runtime disabled, $0.
Live handset and carrier playback remain open.

## Read back uncertain recipient names by voice

With a current, observed recipient question, phrases such as “please use
Alex Rivera” and “I mean Alex Rivera” can select the exact displayed name.
An exact address can also be given with those cues. A close transcript can
trigger a read-back of the saved choices. Selection requires an exact match.
The read-back check limits candidates to short phrases and compares them with this
question's names. Unrelated questions still use normal reasoning.

The repeated question carries the original request, deadline and route
authority forward. It needs its own delivery or playback acknowledgment.
The next valid answer picks up the original draft. A changed address, expired
original request or replaced messaging grant stops the selection. The draft
still requires a separate exact approval before Gmail submission.

The matched audio replay used Windows SAPI, 8 kHz μ-law and the installed
Vosk decoder. The previous package passed “alec chin” to the fixture
reasoner, whose reply lost the question. The updated package repeated the saved
choices for both “alec chin” and “please use and alex rivera,” with zero
drafts or model requests. After simulated complete playback acknowledgments,
“please use alex rivera” restored the exact draft. The signed RCS review and
fresh approval produced one fixture Gmail message with the reviewed fields.
Duplicate approval produced zero extra sends. Selection and read-back each
took under 0.05 s after recognition in this isolated sample. The inputs were
synthetic audio, the browser acknowledgments were simulated, and provider
effects used fixtures.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
$prior = (Get-Item .vance/wheels/mail-recipient-channel-handoff/*.whl).FullName
$env:PYTHONPATH = "$prior;prototype/tests;ops"
& $python -u .vance/probe-recipient-readback-audio.py .vance/NEW-mail-recipient-audio-prior
./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/mail-recipient-readback
$wheel = (Get-Item .vance/wheels/mail-recipient-readback/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& $python -m unittest -q -k recipient_readback -k mail_recipient_answer -k ambiguous_mail_recipient test_pilot_rbm test_pilot_draft_review test_pilot_messages test_pilot_bandwidth_integration test_pilot_voice_service
& $python -m unittest -q test_pilot_rbm test_pilot_draft_review test_pilot_messages test_pilot_bandwidth_integration test_pilot_voice_service test_pilot_local_voice test_pilot_context_handoff test_pilot_google_review test_pilot_privacy test_pilot_profiles test_pilot_reply_evidence
& $python -u .vance/probe-recipient-readback-audio.py .vance/NEW-mail-recipient-audio-readback --fixed
```

The broad packaged run passed 467 checks. Twenty focused cases passed three
repeats. Ruff, compilation, dependencies and three-module typing passed.
All 160 runtime paths matched source. The private reports are indexed in
`.vance/mail-recipient-readback-evidence.json`. Owner runtime disabled, $0.

## Carry the recipient question between text and voice

An authenticated voice answer can resume a delivered text question.
The question's original text binding must still be current when saving
the draft. A browser voice question can resume through timed owner text
or through the same browser voice session. The host records the question
when the reply is ready, then records completion when the exact reply is
acknowledged as played. An interrupted prefix or an acknowledgment that
omits completion leaves the question unavailable. A played question stays
bound to its original account, content and context. The existing expiry and
separate approval check apply in every direction.

A queued text answer saved by `bf5726e` was restored from its original
fixture database under the updated worker. It reached one exact proposed
review with zero model or Google requests. Its original text proof format
still works across the upgrade.

The previous package sent these short answers to ordinary inference. The
updated fixtures include completed and partial browser playback, a second
browser session, a replaced RCS grant, and a signed Twilio speech callback
answering a delivered SMS question. All eligible cases kept the selected
recipient and original literal fields. Separate delivered reviews and explicit
approval governed fixture Google writes. Carrier-originated voice questions
still need playback evidence or a separately delivered text question for
this path. A signed callback and submitted audio leave actual hearing open.

Two complete rehearsals used signed RCS, the local voice session interface
and the real Gmail connector against fixture HTTP. For text-to-voice, the
typed transcript selected a confirmed contact. The exact review took 13.86 s.
Qwen generated “Re: Meeting” for the new message, a wording issue visible
in the review. For voice-to-text, a simulated browser
playback acknowledgment opened the short answer. The exact draft took
0.20 s with no inference. Both independently verified one fixture email with
the approved recipient, subject and body. Repeated approval caused zero
additional sends. This measures the local path, including fixture review
dispatch.

In a separate six-clip synthetic experiment, Windows SAPI and 8 kHz μ-law
fed the installed Vosk decoder. Both voices recognized the bare “Alex
Rivera.” One voice rendered “Alex Chen” as “alec chin” and added “and” to
“Please use Alex Rivera.” Four of six transcripts matched exactly. This
original short-answer contract used a whole saved name or exact address.
The [later read-back checks](#read-back-uncertain-recipient-names-by-voice)
cover exact names in short polite phrases and those uncertain transcripts.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/mail-recipient-channel-handoff
$wheel = (Get-Item .vance/wheels/mail-recipient-channel-handoff/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& $python -m unittest -q -k mail_recipient_answer -k ambiguous_mail_recipient test_pilot_rbm test_pilot_draft_review test_pilot_messages test_pilot_bandwidth_integration test_pilot_voice_service
& $python -m unittest -q test_pilot_rbm test_pilot_draft_review test_pilot_messages test_pilot_bandwidth_integration test_pilot_voice_service test_pilot_local_voice test_pilot_bandwidth_voice test_pilot_twilio_media test_pilot_context_handoff test_pilot_google_review test_pilot_privacy
& $python -u .vance/probe-voice-mail-recipient-handoff.py .vance/NEW-voice-mail-recipient-handoff
```

The broad packaged run passed 661 checks. Sixteen focused tests passed three
repeats. Ruff, compilation, dependency and four-module typing checks passed.
The voice service retains its pre-existing typing diagnostic. All 160 runtime
paths matched the package. The private reports are indexed in
`.vance/voice-mail-recipient-handoff-evidence.json`. Owner runtime disabled,
$0. Live handset and carrier playback verification remain open.

## Resume the email draft with a short recipient answer

After a delivered question, the next timed reply on the same text route
can name a displayed saved contact or supply an exact email address. The
intake transaction records proof of the selection against the original
request, delivery and current contact revision. The worker checks it again
before saving a review. The question is usable for 15 minutes. For split
Bandwidth text, every part must have been delivered before intake. An early
answer stays unavailable after a late delivery callback.

With complete quoted fields, the worker keeps the exact subject and body
and skips inference. Less structured requests go through Qwen with the
original wording and selected address. The model can only propose Gmail
send during that turn. A different proposed recipient is rejected. The
review still needs a separate exact approval. Removing either source turn
or changing the selected saved contact stops pending work at review or
dispatch. The original short-answer increment used the same timed text route.
The [channel handoff](#carry-the-recipient-question-between-text-and-voice)
extends that path using delivery or playback evidence.

The previous package passed the bare name to general inference and did not
recover the exact draft in the controlled test. The updated RCS fixture
recovered it after restart and confirmed one exact Gmail fixture POST after
approval. Tests also cover early and expired answers, a changed alias after
intake, wrong-route input, a wrong model recipient, source removal after
approval, multipart Bandwidth delivery and a strict iMessage GUID flow.

Two signed RCS replays used the pinned Qwen3-4B and preserved runtime catalog.
Friend used an address answer after an owner note revealed ambiguity. The
review took 25.03 s and used one inference for the missing subject. Butler
used a saved-name answer and a complete exact draft. Its review took 0.08 s
with zero model calls. Each reached one exact fixture send after approval.
Qwen generated the generic subject “Reminder” for Friend on both attempts.
The first grader expected different wording for the unspecified subject and
stopped at review. The rerun compared the exact reviewed subject with the
sent fixture message. Both reports are retained. These are local inference
and simulated provider effects. The live handset round trip remains open.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/mail-recipient-answer
$wheel = (Get-Item .vance/wheels/mail-recipient-answer/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& $python -m unittest -q -k short_mail_recipient_answer -k ambiguous_mail_recipient -k conditional_send test_pilot_draft_review test_pilot_rbm test_pilot_bandwidth_integration test_pilot_messages
& $python -m unittest -q test_pilot_policy test_pilot_draft_review test_pilot_google test_pilot_google_review test_pilot_service test_pilot_bandwidth_integration test_pilot_rbm test_pilot_rbm_runtime test_pilot_messages test_pilot_voice_service test_pilot_privacy test_pilot_revisions test_pilot_context_handoff
& $python -u .vance/probe-signed-ambiguous-mail.py .vance/NEW-mail-recipient-answer --candidate --short-answer
```

The broad packaged run passed 590 checks. Fourteen focused checks, including
the strict iMessage fixture, passed three repeats. Ruff, compilation,
dependency checks and targeted typing for contacts, store and policy passed.
All 160 runtime files matched the package. The reports are indexed in
`.vance/mail-recipient-answer-evidence.json`. Owner runtime disabled, $0.

## Ask which recipient the owner means

Supported named email requests check for multiple distinct addresses under
the requested name before calling the model. An exact owner-confirmed alias
keeps its existing meaning. Where two unexpired directory entries match,
VANCE can name their saved aliases in the question. A structured name/address
note can also reveal ambiguity. VANCE asks for the exact address in that case
and keeps the note's addresses out of the reply. These lookups give no send
authority. If new ambiguity appears during inference, the proposal transaction
asks the same question before saving a draft.

The old worker saved a wrong-recipient review when an injected model returned
the first Alex. It also saved that review when a second directory entry appeared
during inference. The new package produced zero proposals and zero Gmail
requests in those cases. Voice asked using two current Unicode aliases with no
model call. Another check covered account isolation, directory expiry and two
aliases for the same address. An explicit follow-up request naming the exact
address still supports drafting, delivery of the review and exact approval.
The [later short-answer path](#resume-the-email-draft-with-a-short-recipient-answer)
also binds a timed reply to the delivered question.

The pinned Qwen3-4B also ran two signed RCS replays with the production catalog.
The previous package's model asked the right question in both, taking 10.86 and
14.02 s from intake. The new worker asked in 0.08 and 0.05 s with zero model
calls and zero proposals on the ambiguous turn. The Friend replay used an
owner note and the Butler replay used confirmed aliases. A fresh request in
each specified the exact address. After review delivery and exact approval,
each sent one verified Gmail fixture message to that address. Replayed approval
caused zero extra sends. This is local inference and simulated carrier and Gmail
evidence. Both local model listeners closed.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
$prior = (Get-Item .vance/wheels/conditional-draft-review-final/*.whl).FullName
$env:PYTHONPATH = "$prior;prototype/tests;ops"
& $python -u .vance/probe-signed-ambiguous-mail.py .vance/NEW-ambiguous-mail-prior
./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/named-mail-ambiguity
$wheel = (Get-Item .vance/wheels/named-mail-ambiguity/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& $python -m unittest -q -k ambiguous_mail_recipient -k conditional_send -k matching_saved_alias -k contact_replaced_during test_pilot_draft_review test_pilot_rbm
& $python -m unittest -q test_pilot_policy test_pilot_draft_review test_pilot_google test_pilot_google_review test_pilot_service test_pilot_bandwidth_integration test_pilot_rbm test_pilot_rbm_runtime test_pilot_messages test_pilot_local_voice test_pilot_voice_service test_pilot_privacy test_pilot_revisions test_pilot_context_handoff test_pilot_profiles
& $python -u .vance/probe-signed-ambiguous-mail.py .vance/NEW-ambiguous-mail-fenced --candidate
```

All 637 targeted packaged tests passed. Eight focused cases passed three
repeated runs. Ruff, compilation, dependency and four-module typing checks
passed. The engine retains the same pre-existing typing diagnostic as the
baseline. All 160 runtime files matched the packaged bytes. The local reports
are indexed in `.vance/named-mail-ambiguity-evidence.json`. Owner runtime
disabled, $0. Live handset delivery remains gated by the outbound `403`.

## Hold a send while the owner decides

The existing exact approval policy now recognizes explicit holds such as
“only after”, “hold off”, and “wait for my go-ahead” in the authenticated
request. The task stays proposed even when a standing grant covers the
recipient. A legacy queued task is rechecked using its saved request before
dispatch. The owner can approve the exact review once ready. The hold does
not create a schedule or monitor the requested condition.

Quoted mail content stays literal. A single trailing hold keeps any exact
recipient, subject and body recognized in the original request. Compound
requests with a later instruction go through model interpretation and review
so the first quoted values cannot override that instruction.

The previous packaged worker sent through the Gmail fixture on a direct
SMS containing “only after I say yes” and on a reopened waiting task
containing “wait for my go-ahead.” A signed RCS test also showed that the
previous package lost the quoted body when a separate hold followed it.
The updated worker made zero Gmail requests until approval. Its RCS
review showed the literal body and rejected approval sent before delivery.
A fresh approval produced one verified fixture send. The tests compare the
actual fixture mailbox fields and replay the approval. The immediate-send
and quoted-text controls retain their existing behavior.

Two signed RCS threads used the pinned local Qwen3-4B and the current
runtime catalog with Butler and Friend. Both recalled the workshop's
corrected name. Qwen produced the exact requested draft in both threads.
Signed intake to review took 19.69 and 19.14 s. Each fixture recorded zero
Gmail writes after the hold and after a premature approval, then one exact
write after delivery and a fresh approval. A duplicate did not resend it.
The first harness attempt resolved the wrong task key after producing a
held Butler draft. It is preserved with zero fixture writes. The completed
rerun resolves the action from the actual RCS review. The local model
listener closed. Both RCS and Gmail effects were fixtures on this run.

```powershell
$python = './.vance/activity-env/Scripts/python.exe'
./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/conditional-draft-review-final
$wheel = (Get-Item .vance/wheels/conditional-draft-review-final/*.whl).FullName
$parser = (Get-Item .vance/mac-typedstream/*.whl).FullName
$env:PYTHONPATH = "$wheel;$parser;prototype/tests;ops"
& $python -m unittest -q -k conditional_send -k compound_hold -k restrictive_and_quoted test_pilot_draft_review test_pilot_rbm
& $python -m unittest -q test_pilot_policy test_pilot_draft_review test_pilot_google test_pilot_google_review test_pilot_service test_pilot_bandwidth_integration test_pilot_rbm test_pilot_rbm_runtime test_pilot_messages test_pilot_local_voice test_pilot_voice_service test_pilot_privacy test_pilot_revisions test_pilot_context_handoff
& $python -u .vance/probe-signed-conditional-draft.py .vance/NEW-signed-conditional-draft
```

Reports are indexed in `.vance/conditional-draft-review-evidence.json`.
All 623 targeted packaged tests passed and five focused cases passed three
repeated runs. Ruff, targeted typing, compilation and dependency checks
passed. All 160 packaged runtime files matched source. The owner database
and configuration matched their recorded digests. The owner runtime stayed
disabled and spending was $0. The actual handset round trip still depends
on Bandwidth send authorization.

A standing Gmail grant defines which addresses VANCE may use. The authenticated
request identifies the destination for the current message. A model proposal can
use a standing grant for a direct send when the proposed address matches the
recipient position in the same saved owner turn. For example, an authenticated
request beginning `Email alex@example.test saying …` can use an applicable
grant. The owner message is checked again at dispatch.
Locally confirmed aliases are described below.

Names, prior conversation and saved memory can inform a proposal. Draft
addresses and quoted source text stay data. For a recognized named request,
[an unresolved contact needs an address answer](#confirm-an-unresolved-named-recipient-before-review).
Other proposals whose current request lacks an explicit recipient require
exact review. A conflicting unquoted address can also require clarification.
The review shows the exact destination, subject and body. Conversational
replies need exact review because the source message also matters. Voice
proposals and destination-bound workflow actions continue through their
existing approval and configuration checks.

The same check applies to legacy queued conversation tasks without the newer
review flag. If the original message has been removed, the action fails before
submission under the standing grant. An exact owner approval still authorizes
the reviewed payload, subject to current account and provider checks. The
address check recognizes bounded direct-address wording. Other phrasing
remains available through normal conversation and exact approval.

## Evidence

The baseline let an in-scope model-selected address enter the queue after
an unrelated recipient was requested. The baseline also issued a Gmail
fixture POST for an older task after restart and for a task whose saved owner
message had been removed. The final tests use signed SMS fixtures, SQLite and
the real Google connector with an in-memory Gmail HTTP fixture. They compare
the independently stored recipient, subject and body. Replayed approval or
request events produce one accepted fixture message.

Six new cases cover a mismatched address, memory and quoted content, alternate
destinations, a correctly directed standing send, a legacy queued send after
reopen, source loss and a model-selected reply target. A different address
inside a clearly quoted body stays literal content on the verified direct-send
case. The 98 focused service, management, Google, lead and Messages checks
passed. The full pilot passed 763 tests with two existing scheduler skips.
All 16 draft review tests passed with the package imported from the built
wheel. Ruff, targeted mypy, compilation and dependency checks passed. This
is runtime contract evidence using synthetic providers.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest test_pilot_draft_review test_pilot_leads test_pilot_google test_pilot_messages test_pilot_management test_pilot_service -q
.\.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p 'test_pilot_*.py' -q
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/standing-mail-recipient
```

## Owner-confirmed contacts

The local account owner can confirm a unique alias for a single email address,
inspect its source and confirmation time, replace it or remove it. An optional
expiry makes the confirmation time-limited. These records come from explicit
local management. Mail messages, remembered facts and model replies cannot
create or update them.

```powershell
vance contact-set fixture "Riley Park" riley@example.test --hours 168
vance contacts fixture
vance contact-remove fixture "Riley Park"
```

For a supported request like `Email Riley Park saying the slides are ready`,
the shared reasoning path loads only the matching contact. The model drafts
the message and the host checks its exact recipient against the current
address before saving the proposal. A standing grant must still independently
authorize that action. Voice sends still need exact review. Use a distinct
alias for each person when names overlap.

The proposal carries the contact revision that was observed for that turn.
The host rechecks it during review and dispatch. Editing an address,
removing and re-adding it, or reaching expiry stops work tied to its old
revision. The destination in a saved proposal never silently changes.
Disconnecting Google cancels outstanding Google work and retains the
deliberately saved local contacts. Deleting a local contact removes its
current lookup entry. Existing request and action journals retain their own
retention rules.

Fixture tests cover signed text, voice review, an explicit standing grant,
replay, address changes across restart, removal during inference, expiry
after approval, Unicode aliases, account isolation and Google disconnect.
The local CLI test exercises confirm, inspect and remove on a temporary
account. The Gmail connector in these runs sends only to an in-memory
provider fixture.

The final pilot runtime passed 770 tests with two existing scheduler skips.
The 51 packaged draft, Messages and lead checks passed, followed by a
focused replay after extending the grant-revocation assertion. Ruff,
targeted mypy, compilation, dependencies and package byte checks passed.

The installed Qwen3-4B also drafted the exact email for voice review. That
turn used 19.58 seconds of model time and made zero fixture submissions.
The first signed-text trial produced no action. A separate instrumented
text trial hit the existing 60-second inference deadline before proposal.
In the counterbalanced trial, voice hit that deadline first. After the slot
returned to idle, the same signed-text request produced the exact action
in 13.36 seconds of model time. The server reported 3,727 cached prompt
tokens. The scoped grant allowed one exact fixture Gmail submission, which
the connector verified in the fixture sent mailbox. This is one successful
warm text run. It leaves cold inference reliability, real handset delivery
and acoustic timing open.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest test_pilot_draft_review test_pilot_messages test_pilot_leads -q
.\.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p 'test_pilot_*.py' -q
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/confirmed-mail-contacts
```

The actual local-model scripts and raw outcomes are retained under
`.vance/owner-contact-model-local.py`, `.vance/owner-contact-text-diagnostic.py`
and `.vance/owner-contact-voice-then-text.py` and their paired report directories.
They use fresh loopback credentials and synthetic fixtures. All three owned
processes closed their listener.

Live handset verification remains gated by Bandwidth's outbound 403. No
real message, owner account change or spending was needed for this increment.

## Preserve the address in an exact mail request

A direct request with a full literal recipient and quoted subject or
body now preserves that address alongside the quoted fields. Text and
voice still use the model for intent and drafting. The shared literal
parser supplies the explicit values before permission and review checks.
An address inside the quoted body stays part of the message. Requests
with named contacts, multiple possible destinations or other wording
continue through their existing contact and exact review policy.

Three checks failed against the previous package. A text review and a
voice review both carried the model's substituted recipient. A fixture
for an older approved action with a different recipient made a write
after restart. With the updated parser, the text fixture showed and
sent the owner-addressed payload once after fresh approval. A standing
grant for the model's proposed address yielded zero writes. The voice
review preserved the literal recipient. The restarted action with the
different address made zero provider calls. These runs use authenticated
text fixtures, a local voice transcript and a fixture Gmail mailbox.

```powershell
./.venv/Scripts/python.exe -m pip wheel . --no-deps --wheel-dir .vance/wheels/explicit-mail-recipient
$wheel = Get-Item .vance/wheels/explicit-mail-recipient/vance_pilot-0.1.0-py3-none-any.whl
$env:PYTHONPATH = $wheel.FullName + ';prototype/tests;ops'
./.vance/activity-env/Scripts/python.exe -c "import unittest, imperium.pilot.policy as policy; assert '.whl' in policy.__file__; unittest.main(module=None)" -q test_pilot_draft_review test_pilot_policy test_pilot_google_review test_pilot_google test_pilot_messages test_pilot_service test_pilot_revisions test_pilot_bandwidth_integration test_pilot_local_voice
```

Source passed 52 focused tests and the exact package passed 244.
All 158 packaged runtime paths matched source. Owner runtime disabled,
zero real provider writes and $0 spent. The next live milestone remains
the verified handset conversation through an authorized messaging route.
