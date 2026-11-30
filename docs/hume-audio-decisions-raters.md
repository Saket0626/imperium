# Blinded Audio Decisions listening review

The original Voice Lab listening bundle remains unchanged. This is a **separate local, opt-in rater page** for the same existing sealed synthetic conversations and exact [Audio Decisions rubric](hume-audio-decisions-fixtures.md). It is usable independently of Hume, a microphone, model, external account or payment. It never claims that a browser playback event proves physical hearing or that simulated scores measure a real person's experience.

## Listen and rate

Open the generated page:

`.vance/phone-listening-source/listener/audio-decisions-rater.html`

If absent on this checkout, generate from the already built synthetic phone-listening-source bundle:

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
.venv/Scripts/python.exe ops/voice_audio_decisions_raters.py build
```

The source must be the independently verified previously authored caller-first synthetic Vosk/SAPI loopback bundle, not a user recording. The builder verifies the original player, audio hashes, exact samples and segment boundaries, then preserves its original public A/B labels and pair/clip IDs. It writes only a sibling HTML pointing to the existing opaque local WAV files; no second audio copy and no condition key in the page. The original player hash remains unchanged. Existing modified sibling pages are refused rather than silently overwritten. Missing or changed source has no alternate/live fallback.

Choose to participate; the page starts with audio and fields disabled. Play each entire version at normal speed. Seek-to-end or changed speed does not qualify as full playback. A/B contain the same stated synthetic task, may sound identical, and remain blind. Each version asks the four exact original Audio Decisions questions and label scales: interruption (yes/no), rush (five levels), patience (five levels), conversational timing fit (five levels). It separately asks felt listened to, comfort, audible bad adaptation, and honest useful work support. All eight fields allow **Cannot judge**; that is distinct from an unanswered field. The human experience scales are not provider ratings. No external action is verified by a positive work-support answer.

Skip any pair without finishing. To download, complete both versions of at least one pair, explicitly confirm you listened yourself, then choose **Download completed ratings**. Only the anonymous opaque rater ID, source bundle/manifest/rubric/clip hashes and selected numeric/NA responses are in that optional locally downloaded file. No recording, name, contact, private narrative or condition mapping. No autosave, browser storage, analytics, network, mic or model. Turning off participation clears all unfinished session ratings/playback; leaving clears transient page state. A user-requested download is a separate local evaluation artifact, never VANCE personal memory or routine logs. Keep it private and delete it when no longer wanted; no automatic deletion of the user's chosen file is claimed.

## Inspect before any unblinding

Import the rater's *actual* local download, only if supplied by that listener, using explicit source provenance:

```powershell
.venv/Scripts/python.exe ops/voice_audio_decisions_raters.py grade --source human-self-report --ratings <listener1-ratings.json> <listener2-ratings.json>
```

Automated test files must instead be imported with `--source fixture`; they never count toward human ratings. The CLI verifies the source bundle/page again, rejects unknown IDs/digests/rubric, altered pair/manifest, repeated rater IDs, partial pair, missing opt-in/listening self-report, invalid/extra values and duplicate keys. This is a self-report classification, not identity, independent hearing proof, or independently measured physiological state. Browser completion and self-report are both required, neither proves hearing.

The importer retains raw row values only in memory while producing a blind aggregate: rater count, complete rated pairs, unique rated clips, scorable/unscorable rows/clip coverage and mean of bounded scale indices (withheld when fewer than two distinct clips are scorable). Interruption/bad-adaptation lower index and patience/fit/comfort/work higher index have different meanings; do not combine them into a single score. No arm mapping, opaque IDs, per-clip or per-rater rows in the summary. The old private key/condition mapping remains a separate independent review, and this feature deliberately does not unblind either summary. A/B letters themselves are randomized labels within pairs, not experimental condition identities.

`audio_decisions_raters.compare_to_synthetic(panel, evaluations)` is the separate in-memory exact comparator for a listener panel and already supplied ephemeral `audio_decisions.EphemeralEvaluation` fixtures. It requires exactly the same rated clip identities (including digest/duration) and fixed rubric, no duplicate/missing/substituted clip. For the four shared provider-rubric questions only, it compares empirical listener ordinal shares against the separately supplied synthetic provider shares; reports aggregate total-variation distance and absolute expected-level error with missing/unscorable coverage, suppressing a numerical result below two matched scorable clips. No provider score for comfort/listening/work is invented. A comparison involving a self-reported human panel and synthetic provider responses still describes synthetic fixture agreement only, **not Hume accuracy or improvement**; no actual human or provider distributions are manufactured to fill missing input. The live product access, consent, $0 and retention gates remain independent. No runtime adaptation or action authority follows from these scores.

## Verification

- Existing authored source public manifest: 6 pairs / 12 exact clips, SHA-256 `8f05bea4721844fde1425e6872b8c7c7f4f80fe6a1d5a903e72547fa36e0d0cd`. Separate generated local rater HTML SHA-256 `968d7290d8154679fb5262409423e14e3a35f5fb85b11251d3438ab4d64bb645`. Same fixed rubric SHA-256 `ad5d4e2bcb9bea151f1de16acf85dc0eb9a63b78a338a32d338eb7b2ffd06ed3`. No new raw audio artifacts.
- **79/79** combined direct tests passed (5.631 s), including five new independent exact import/summary/comparison cases; nearby Audio Decisions opaque/multipart, existing voice evaluation, Hume readiness and Expression regression. Ruff, Mypy and scoped diff checks passed. Fixture comparison arithmetic is proven using only automated fixture rows and fixture responses, not human ratings.
- Actual owned muted Chromium A passed all six stages: optional consent off; seek-to-end refused; both original WAVs played all the way at normal speed separately; 390px mobile no overflow; explicit self-report check before actual local fixture download/import, two automated rows/one paired conversation with NA preserved; skip/withdraw clears; no external resource; strict owned Chrome closure and source pins unchanged. The test's automated raw fixture export was in a disposable download directory and retired. **Zero human ratings**, zero live provider calls, $0. Desktop/mobile screenshots depict actual untouched local rating forms, not fabricated human results. Local ignored sanitized report `.vance/audio-decisions-rater-20261202/report.json`, SHA-256 `5cd09a6e19d872f9c420162b9f6e15b9a5db4de6100c379988f89dfb0bb9ed3b`.

Reproduce:

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
.venv/Scripts/python.exe -m unittest test_pilot_audio_decisions_raters test_pilot_audio_decisions test_pilot_audio_decisions_multipart test_pilot_voice_evaluation test_pilot_hume_readiness test_pilot_expression test_pilot_expression_order -q
$out=Join-Path $env:TEMP ('vance-decision-rater-'+[guid]::NewGuid().ToString('N'))
.venv/Scripts/python.exe ops/test_audio_decisions_raters_browser.py --chrome 'C:\Program Files\Google\Chrome\Application\chrome.exe' --output $out
```

The next external evidence is actual willing listeners privately supplying their own paired exports. Do not fill in scores for them. No claim of real Hume evaluation, human listening quality, comfort, actual work success or clinical benefit follows from this local proof.
