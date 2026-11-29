# Newer Kitten Nano 0.8 Sherpa export — acquisition blocked

This is a distinct newer model and native ABI experiment, separate from
the [original publisher 0.8 transport failure and actual rejected
Sherpa 0.2 study](local-kitten-nano-candidate.md). The 0.2 archive transfer
succeeded, but its strict Vosk word screen and robust complete-phrase
latency failed. The official Sherpa 0.8 export is a legitimate separate
candidate with different model/voice embeddings and 1.13.2 support, not
a repeat of the older runtime. No existing Kokoro/owner environments
were modified, no default changed and no real owner audio or paid access.

## Exact bounded acquisition contract

Official [Sherpa 0.8 int8 export](https://k2-fsa.github.io/sherpa/onnx/tts/all/English/kitten-nano-en-v0_8-int8.html)
uses English stock voices with 24 kHz native output. The upstream
[Kitten 0.8 int8 weights](https://huggingface.co/KittenML/kitten-tts-nano-0.8-int8)
are Apache-2.0; official Sherpa code is Apache-2.0 and adds 0.8 support in
[1.13.2](https://github.com/k2-fsa/sherpa-onnx/releases/tag/v1.13.2).
This repacked release is separately attributed, not byte-identical to
the original publisher's ONNX. The Windows CP311 x64
[wrapper](https://pypi.org/project/sherpa-onnx/1.13.2/) and
[core](https://pypi.org/project/sherpa-onnx-core/1.13.2/) have matching
exact versions. The wrapper declares only the exact core dependency;
the core declares none. Reuse existing NumPy 2.4.6, no dependency
resolution or global install. Verify all artifacts before any execution.

| Pinned public asset | Exact bytes | SHA256 | ETag from read-only HEAD |
| --- | ---: | --- | --- |
| `kitten-nano-en-v0_8-int8.tar.bz2` | 31,220,690 | `6fa5be852612ce761094ba74ee6123b4fc4acfefa79bf64dc63acae4a83af2fd` | `"0x8DEAFFE96442545"` |
| `sherpa_onnx-1.13.2-cp311-cp311-win_amd64.whl` | 2,183,415 | `38e3fb0ded228d46eecd3d34c78bf7ee200c0c2220a58ea621449cdcf606a819` | `"11051376b06ba4ba943dfeff2c80de1a"` |
| `sherpa_onnx_core-1.13.2-py3-none-win_amd64.whl` | 15,665,357 | `34a97701ce754a83cb9c3dee1fe760064e3b65b3c973c9eb51f6fda06f995659` | `"36d6db420d80b7c8b5383d0edec5a216"` |

Total new exact compressed artifact bytes **49,069,462**, below the
100 MiB ceiling. HEAD reported exact lengths and byte ranges for all
three assets; HEAD is not proof of sustained transport. One scoped
acquisition runs at most 20 minutes, one 1 MiB HTTPS request at a time,
two attempts per failed offset, exact final 206 `Content-Range`,
`Content-Length`, ETag and allowlisted delivery host. Preserve checkpoint
hashes, never execute incomplete bytes. Final publisher SHA is required
before closed model extraction and private wheel extraction; combined
expanded model+wheel target capped at 100 MiB. Tar allowlist rejects
traversal, links, executables and non-data; wheel allowlist requires exact
package layout, metadata version, Windows ABI and dependency closure,
without `.pth`/scripts or installation into the existing environment.

## Actual terminal outcome

The official alternate GitHub archive route initially transferred exact
chunks. It ended `range-blocked`, process exit 1, after 421.97 s:

- 23 exact 1 MiB chunks, **24,117,248 / 31,220,690** archive bytes
  (77.25%), rechecked individually against physical prefix after exit.
- At offset 23,068,672, one curl28 timeout left 458,752 unverified bytes;
  the bounded second attempt then completed that offset. The separate
  failed-range partial is preserved and not included in the checkpoint.
- At offset 24,117,248, both bounded range attempts were curl28 with zero
  received bytes; stop, no blind restart.
- No archive final digest, no dependency wheel body acquisition, no
  extraction/install or native synthesis. No owner/host runtime change,
  provider or spending. The exact 0.2 completed archive remains separate.

Private evidence `.vance/kitten-sherpa-nano-0_8-20261130/`:
`progress.json` SHA256
`671e66811401c20b18d7f1dd5c6a32ea61d9c3b8ea723eb4713453985e2fed80`;
`range-checkpoint.json` SHA256
`cc4984867569ab88214ecc6f151d816b0ee699165f29de7255b4fcfcccfed14c`;
the checkpointed partial file SHA256
`6e91b85b24c651185e8d0a0559a4f440fc16bd06b10c7eb506897da2584cc58e`.
None is the publisher's whole archive hash. All final flags remain false.

Two pure acquisition contract tests pass; Ruff and format checks pass.
The isolated native driver compiles but **was not executed**. Its
predeclared prospective gate is the same stock0 and exact four literals
as the 0.2 trial, repeated warm short-long-long-short, time/decimal heldout
and fresh process recovery; all exact local Vosk word screens, each warm
short/long faster than realtime with complete phrase ≤1.5 s/3 s respectively,
actual retired pre-complete worker, no late publication and strict child
closure. These are research gates, not true PCM streaming or human
listening claims. The actual model weights and package ABI behavior remain
unverified. **No promotion or automatic retry.**

Historical bounded acquisition command and source-only regression:

```powershell
$env:PYTHONPATH='prototype;ops'
.\.venv\Scripts\python.exe -m unittest ops.test_fetch_kitten_sherpa_nano_08
.\.venv\Scripts\python.exe ops/fetch_kitten_sherpa_nano_08.py --output .vance/<new-asset-folder> --budget-seconds 1200
# Native command is documentation for a future independently approved,
# fully verified asset acquisition, NOT executed by this trial:
.\.venv\Scripts\python.exe ops/probe_kitten_sherpa_nano_08.py --assets .vance/<verified-asset-folder> --output .vance/<new-probe-folder>
```
