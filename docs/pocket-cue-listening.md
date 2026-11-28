# Current stock voice: blinded pacing comparison

The existing subjective comparison used Windows SAPI. This small new study
uses VANCE's current pinned Pocket stock voices instead: George for the
synthetic user input and Alba for the reply. One actual native rendering of
each input and reply per case is shared byte-for-byte by both alternatives.
The only difference in the four adapted cases is the browser reply playback
rate, 1.0 versus 0.9, with pitch preservation. The fixed 600 ms pause is the
same in both alternatives. It does not measure actual turn detection.

Seven synthetic cases, fourteen blinded alternatives: four existing scripted
confusion-cue cases using the current reversible delivery policy, and three
unchanged controls for hesitation (endpoint patience only), explicit speed
and lost analysis. A/B assignment is balanced for the four adapted cases;
the private key is kept outside the shareable listener directory. There is
no real Hume connection or claim that the synthetic cues were inferred from
the audio, no real owner speech, model, account, tool or provider task.

## Listen

On the configured owner machine use **VANCE - Compare speech pacing** in
the Start Menu, or open `.vance/pocket-cue-listening-20261128/listener/index.html`.
Play both alternatives, then optionally rate comfort, feeling heard, patience,
conversational fit, timing, agency, bad adaptation and honest work support.
Skip or stop at any time; ratings remain in the page unless you explicitly
download them after confirming you personally listened. The page is offline,
self-contained and has no microphone, provider, analytics or upload.

This is a delivery preference study, not proof of Hume benefit, actual
listening accuracy, clinical state or task completion. Human ratings: zero.

## Actual verification (Nov 28)

- `ops/build_pocket_cue_listening.py --out .vance/pocket-cue-listening-20261128`
  produced seven actual stock pairs and exact input/reply hashes. Four slower
  replies add 351–502 ms duration; the hesitation control retains normal
  playback while the existing scripted 200 ms endpoint allowance is recorded
  separately (not simulated as extra audio gap). Native renderer and bank
  ports closed. Listener SHA-256
  `61d543bee73dea336933eae8c6ec0eec86ac176df5599403f294ebf13499aa25`.
- Two source fixtures passed and Ruff clean. Actual owned muted Chrome through
  `ops/test_pocket_cue_listening.py --listener <listener/index.html> --out <fresh-output>`
  passed five gates: identical source sequences with actual playing rates,
  natural ended-only credit, Stop during gap without late reply/credit,
  unchanged hesitation and mobile. Strict job active12→0, no physical hearing
  or synthetic ratings. Both desktop/mobile screenshots inspected.
- Actual local Start Menu shortcut saved and target/arguments/hash verified;
  not opened on the owner's behalf. Sources, private key and test reports
  are local under `.vance/pocket-cue-listening-20261128/` and
  `.vance/pocket-cue-listening-browser-20261128/`.

The existing shared production voice reasoning/presentation contract remains
unchanged. Whole validated final plan and exact bound reply precede speech;
earlier audible model tokens would be speculative under that contract.
Keep the prior rejected prefetch, concise prompt, and model speed studies
unpromoted. A newer realtime protocol/model would need proven separately
admitted completed output units before changing real work speech.
