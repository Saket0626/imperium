# Post-drain lexical echo recovery (lab candidate)

Actual prior local browser digital render tests measured manual
Stop around 47 ms median, while recognized intentional speech took
about 932 ms to stop, so recognition—not the Stop button—dominates
the interruption path. Prior tested faster grammar, activity-only
pauses/attenuation and frame-size tweaks either produced false
controls or did not reliably reach the target. See
[process audio stop](process-audio-stop.md),
[recognition interruption](recognition-interruption.md) and
[reversible attenuation](reversible-voice-attenuation.md). The
saved patience setting intentionally establishes a minimum pause
with phrase-completion guards; this lab does not shorten it.

## Concrete lexical lifecycle gap

The current host's ordinary speech presentation retains its
generated lexical echo reference for the same generation after
the exact primary full playback ACK. The watch can renew at 12
seconds, yet the old reference still suppresses matching ASR words.
A user genuinely repeating VANCE's words may be lost even in a
fresh capture after a completed reply. The prior simultaneously
injected identical-waveform echo/repetition counterexample remains
indistinguishable and is not solved by classifying text or a pause.

The isolated default-off `BrowserVoiceLab(post_drain_echo_review_trial=True)`
candidate tested a narrower **manual review recovery**, not an
interruption detector. It derives eligibility from the existing
ordinary `RepeatSource` proof, the exact successfully committed
full primary speech playback ACK, the same generation/normal owner
scope and the same lexical reference. Status/receipt/review/action
replies, repeated presentations, failed/partial/late ACKs,
text-only presentation, crew/private/mute/listen-only and pending
or work-media contexts cannot establish eligibility. It rechecks
the current exact completed journal source and active session.

Only a NEW watch capture begun at least one second after that
receipt, and within 30 seconds of it, can recover a final exact
contiguous substantive token match. The capture existing at drain
never gains eligibility. A changed scope/generation/reference,
busy work/media or stale permit retires it. Fuzzy/truncated words,
partials, silence, isolated controls and backchannels are not
recovery signals. The ordinary gate remains unchanged for other
speech. The candidate permits one transcript review only, with
automatic submission explicitly disabled even if the capture was
automatic.

The browser's separate recovery branch accepts only the current
matching capture/generation with no active/pending playback or
work, and **does not** call Stop, emit another playback ACK, alter
completed reply metrics, or submit a user message. A conflicting
condition cancels only that stale capture; it does not stop
unrelated work/output. The actual recognized text is full manual
review data, not a command or an approval. The trial flag is not
exposed through the owner launcher, browser UI or production
default. Following the failed held-out gate below, the candidate
was removed from the shared runtime entirely.

## Verification

Six pure tests cover the timing/freshness/scope/nonce bounds,
partial and failed receipts, work/mute fence, exact lexical
matching and one-use behavior. Four actual loopback
WebSocket/Store tests with scripted recognition confirm the full
ordinary journal ACK, original default behavior, candidate
manual-only review even with auto enabled, unchanged durable
played turn, no interruption or extra user/model/work record,
and rejection of early/overlapping/partial/failed receipts,
backchannel and silence. Ordinary correction/question behavior
matches the existing gate. Twelve source-JS branches execute the
actual browser event path in V8 (including active output, pending
work, mute, stale capture/generation and ordinary stop controls).
These are not native ASR or human-listening evidence.

The exact candidate-only changes are preserved in
`ops/research/post_drain_echo_review.patch`, against the historical
source baseline `059021b`. The measured source hashes are in
`ops/research/post_drain_echo_review-source-sha256.json` (patch
SHA-256 `1431c8ba6f2d06d0a65eb657650da51b4ec91517cb02d003ef8291d794e4447e`).
Reproduce **only in a disposable isolated QA checkout**, with the
existing synthetic corpus and local Vosk asset, not an owner
runtime or its account/configuration. The research patch adds the
helper, host/browser hook and pure test:

```powershell
git apply --check ops/research/post_drain_echo_review.patch
git apply ops/research/post_drain_echo_review.patch
.\.venv\Scripts\python.exe -m unittest discover -s prototype/tests -p test_pilot_post_drain_echo_review.py
.\.venv\Scripts\python.exe ops/test_post_drain_echo_transport.py
node ops/test_post_drain_browser_review.mjs
```

The real Vosk harness uses the preserved seven-case synthetic
interruption corpus plus independent later ASR-quality source
recordings. It reconstructs and verifies the exact clean/noisy
variant hashes using the original build transformation; no
recording or durable PCM copy. Each of 11 input/phase cases is
matched against the default and candidate host. A disposable
authenticated owner fixture supplies the same ordinary reply and
injected exact full ACK; the grace offset is controlled on the
host clock, not physical echo decay. Inputs are paced through the
real local WS recognizer. The deliberate identical post-drain
waveform is evaluated both as a user repetition and as a delayed
echo counterexample: neither time nor transcript can establish
which produced the same samples. Independent clean and noisy
echo, backchannel, quiet, silence, hesitation and date-repair
cases are retained. The original overlapping and early fresh
captures are tested separately. The real ASR arms use manual
capture admission; auto-disabled-by-recovery is separately
verified by the scripted transport/JS tests.

```powershell
.\.venv\Scripts\python.exe ops/probe_post_drain_echo_review.py --out .vance/post-drain-echo-heldout-NEW
```

Any unwanted manual recovery on the held-out negative controls,
additional admission changes, failure to recover the post-drain
repetition, false completion/stop or new authority is grounds to
reject promotion. No results can prove real speaker identity,
physical echo, human comfort, better barge-in latency or a heard
conversation.

## Actual held-out result: rejected (2026-12-01)

The single coordinated native Vosk run completed all 22 matched
arms (11 input/phase cases), using preserved synthetic media
hashes, real authenticated local WebSocket and Store, and
controlled ordinary reply/complete receipt fixture. Private report:
`.vance/post-drain-echo-heldout-20261201/report.json`; exact
tested source copies and hashes accompany it. All disposable
rooms and recognition workers closed; the owning probe exited
zero. No browser or listening test was run.

| Input | Default | Candidate | Confirmation source position |
|---|---|---|---|
| Repeated prior reply, fresh post-drain capture | Ignored | Manual recovery | Candidate 4000 ms |
| Same echo in watch existing before drain | Ignored | Ignored | — |
| Same echo in new watch before grace | Ignored | Ignored | — |
| Continuous noise | Ignored | Ignored | — |
| Quiet question | Ordinary review | Ordinary review | 700 ms both |
| Silence | Ignored | Ignored | — |
| Independent clean echo | Ignored | **Unwanted manual recovery** | Candidate 3100 ms |
| Independent noisy echo | Ordinary false review | Ordinary false review | 1600 ms both |
| Independent backchannel | Ignored | Ignored | — |
| Independent hesitation | Ordinary review | Ordinary review | 1600 ms both |
| Independent date repair | Ordinary review | Ordinary review | 900 ms both |

All measured original primary turns retained exactly their full
81-character played receipt. Every arm had exactly one fixture
model call and one original user row, zero tasks and no
interrupted event. Recovered recognition remained manual
transcript review; no new user turn was submitted. The unchanged
ordinary-review issue on noisy echo is a pre-existing negative
case, not a candidate improvement.

The candidate restored the useful repeated phrase, but it also
surfaced a truly independent held-out clean echo as an unwanted
manual review. The same measured recovery of the relabeled
identical-waveform input is also an unavoidable delayed-echo
counterexample if that sound is playback, not the user. It is
one measured input used to expose indistinguishability, not
another independent native sample. Those two adverse review
outcomes explicitly fail the held-out gate. The measurement
does not establish physical echo decay or speaker identity.
No automatic action, false playback stop, receipt change or
new authority occurred.

**Decision:** reject the candidate, not merely keep it disabled.
The exact tested host/browser modification and added production
module/test were removed using the preserved candidate-only
reverse patch. The shared runtime normalized bytes were
verified equal to the prior committed source before later
unrelated provider work. The optional research harness now
refuses to run without its isolated patch; source tests skip
when the rejected candidate is absent. No voice, patience,
recognition, privacy or action behavior changed in the product.
Do not attempt to infer the speaker from lexical matching and
time alone.
