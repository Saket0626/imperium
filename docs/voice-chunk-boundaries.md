# Natural word boundaries in local speech chunks

Studio's local renderer has a hard 180-Unicode-point spoken and original
range limit. Previously a long single sentence could cross that limit in
the middle of an ordinary word. The browser would speak each fragment using
a separate renderer request, an avoidable pronunciation/cadence defect.

The existing sentence segmentation now checks each literal word before
adding its individual Unicode characters. If the word would cross either
hard cap, it starts the next chunk rather than splitting midword. The
literal text and Unicode offset map remain exact. Intrinsically overlong
unbroken tokens retain the bounded point-wise fallback; the renderer's
size and duration limits do not change. Short sentences and normal sentence
breaks stay unchanged, and pronunciation aliases remain indivisible with
the same original-range acknowledgment fence.

`ops/test_voice_chunk_boundaries.mjs` runs the actual production planner
blocks without a model or renderer. It verifies long normal word boundaries,
short replies, accented and combining-mark words, supplementary Unicode,
pathological long tokens, the previous browser/host alias edge cases,
compressed aliases' original-range cap, and exact contiguous UTF-16/Unicode
offset conservation. The deterministic V8 execution passed; no Node runtime
was installed and no physical speech or provider call was used. Private
local report `.vance/voice-chunk-boundaries-20261128.json`.

```powershell
node ops/test_voice_chunk_boundaries.mjs
```

This is a narrow chunk-planning fix, not a solution for the separately
observed 140-character Pocket producer/stream underrun. Measure that with
the same native voice and matched arrival schedules, rather than claim an
acoustic naturalness or latency improvement from text fixtures.
