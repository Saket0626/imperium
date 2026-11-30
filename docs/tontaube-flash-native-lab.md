# Alternative local streaming voice: Tontaube Flash admission

**Lab only — not a VANCE voice selection or quality claim.** The current
stock Pocket renderer remains unchanged. The previous actual clock-word
candidate failed; a different renderer with its own verbalizer and a
streaming API is the next credible independent comparison.

The official [release](https://github.com/craitech/tontaube/releases/tag/v1.2.1),
[Flash documentation](https://github.com/craitech/tontaube/tree/v1.2.1/flash)
and [model card](https://huggingface.co/TontaubeAI/TontaubeV1.1-Flash) were
reviewed. The public Apache-2.0 Flash model (single English Marcus stock
voice, no cloning/style controls) claims 133-ms frames, 24 kHz native CPU
output, built-in number/time verbalization and pitch-redraw handling. These
are provider descriptions, not measurements on this laptop, and do not
establish Hume-like expression or conversational comfort. Autoregressive
speech can omit, repeat or alter words; exact fact and interruption tests
are required.

Official release `v1.2.1`, peeled source commit
`1d62aee0470c625f6459b881fc5a86026a41af1e`, model revision `v1.1.0` at
`7f320ee371f27742afff24ad5216e28287ea5b50` (public and ungated). Actual
GitHub/Hugging Face public metadata saved under
`.vance/tontaube-public-assets-20261202/metadata.json`. The machine has
an i7-13620H and Intel UHD Graphics, Python 3.11 only, no existing `uv`,
and about 167 GiB free at inspection. No global install or execution-policy
change. The reference full CLI documents Python 3.12/uv, but the exact CPU
module uses NumPy, ctypes and local source; a separate admitted lab may test
that path with the existing interpreter without asserting official 3.11
support.

## Actual native artifact boundary

Downloaded official `libflash_cpu-windows-x86_64-0c1fbc64d3c62be2.dll`
(4,947,968 bytes, SHA256
`8c8f8734b2c9baf5babeb3183cce42ab9d3a733e40064567ee96e65bc8bb3863`)
and exact release `SHA256SUMS` (916 bytes, SHA256
`6da594a07cf913b79588caf208073ce6bdc9e7e6b34652d2e426fe03bbede7ed`).
GitHub release API and downloaded checksum agree. PE x86-64 checked.
Authenticode is **NotSigned**; no policy bypass, unblock, elevation, registry
change or install script. An isolated ordinary existing Python child using
the standard native loader loaded this exact official DLL and resolved all
three expected engine exports, exit0. It initialized no model and rendered no
audio. Actual report `.vance/tontaube-public-assets-20261202/native-admission-report.json`
SHA256 `7b7ad38180c206a89debce3fd1cb86e2ae68d26f043af66548d400e523e625fb`.
This is a local
loader admission for the next isolated lab only, not a claim about all
machines or deployable provenance. Do not bypass a future native failure.

## Pinned 24 kHz asset preparation

`ops/prepare_tontaube_flash_assets.py` downloads only the exact pinned public
24 kHz CPU `web/{lm,misc,vv,detector}.bin` files (approximately 671 MB),
configuration, license and notices, then clones the official release source
without submodules and verifies the exact peeled commit. It requires matching
LFS SHA256 or official Git blob ID and size before atomically publishing each
asset, keeps partial failure evidence, rejects arbitrary redirects, never
uses credentials or hosted inference, and does not execute downloaded code.
The 48 kHz upsampler is not needed for the first lab. Three focused fixture
tests passed (hash/size, no overwrite, redirect fence). Output directory
`.vance/tontaube-flash-pinned-20261202` is private; asset acquisition and
subsequent actual native synthesis are distinct gates.

Next: verify that the official CPU library-name derivation from the exact
source matches the admitted DLL; use the verified local weights and isolated
owned process, no automatic downloads/build fallback. Exercise actual 24 kHz
output, correct append/replace boundaries, first PCM, exact clock readback,
repeated synthetic turns and cancellation/slot recovery. Compare existing
Pocket on the same synthetic utterances. Reject any incorrect/truncated
critical readback or new interruption/receipt failure; human listening
remains separate. No new voice should be activated from this admission alone.

## Recovery after interrupted acquisition

The original acquisition exited nonzero with `ChunkedEncodingError` after a verified detector and some complete small assets; original `report.json` remains unchanged. `ops/resume_tontaube_flash_assets.py` requires a terminal failed report, reuses fully verified files, records the retained prefix digest, requests bounded immutable 8 MiB ranges with exact response validation, verifies the full published asset hash/blob and size, and emits a unique separate resume report. No unverified partial can be promoted. `ops/probe_tontaube_flash_native.py` accepts a verified completed resume report and rechecks all hashes before source import. Eight combined prepare/native/recovery fixture tests passed in the local activity environment. Actual resumed acquisition is a separate ongoing gate, not synthesis.

The first independent shallow clone failed with transfer EOF. A subsequent official repository partial clone over HTTP/1.1 completed all 394 checkout entries, exact peeled commit `1d62aee0470c625f6459b881fc5a86026a41af1e`, clean status. Its verified checkout was copied into the private pinned acquisition directory while weights were still incomplete. The isolated activity Python `-I -B` import of exact `flash.common.build` derived `libflash_cpu-windows-x86_64-0c1fbc64d3c62be2.dll`, matching the independently admitted DLL. No engine construction or synthesis. Resume has published verified `misc.bin`; remaining large assets still incomplete.

## Adaptive range recovery after second transport interruption

Resumed attempt `resume-20261202-b.json` exited terminal with `ChunkedEncodingError` on both large files after adding 50,331,648 bytes to `lm.bin.partial` (188,219,392 bytes retained); `vv.bin.partial` remains 105,906,176 bytes. Six assets are already exact verified. Preserve all original/failed/pause journals. Terminal report SHA256 `a19a60f1b69fbfe1fe62e62780f5329372cf9458b8b10e56e45579ba5807a49a`. Adaptive resumer starts a 2 MiB immutable exact range, halves the window on a network/short-body error (minimum 512 KiB), allows at most six attempts at one offset and two at the minimum, grows after eight successful ranges to at most 8 MiB. Wrong coordinates, encoding, header or full digest still fail closed; no incomplete range appended. Exact final pinned SHA/blob before publish. Combined 10/10 prepare/native/recovery fixture tests including same-offset reduction and bounded stop. Distinct actual attempt `resume-20261202-c.json` active; not evidence of completed weights or synthesis.
