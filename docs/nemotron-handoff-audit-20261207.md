# Experimental voice handoff recovery — 2026-12-07

The supplied handoff reported three RunPod-trained models and successful ONNX exports. Those are **unverified reported results**, not accepted VANCE runtime capabilities. The experimental source is outside the `imperium` Git checkout. The existing verified VANCE architecture, scoped provider registry, local voice and action executor remain authoritative.

## Actual initial findings

- The stated `voice/training/models/` directory is absent. No expected `.safetensors` checkpoints or ONNX files are present in the stated model locations. The expected aggregate train/validation/test JSONL files are also absent. No model or dataset was imported, downloaded or sent to a provider.
- Each local training branch had a nine-class configured head and a ten-label mapping, including anticipation at index 9. Unknown labels were silently mapped to neutral. Regression targets were passed as ordinary Python numbers; audio was manually padded before requesting a processor mask. The reported RunPod fixes are not present in the local source as supplied.
- The reported F1s (0.0571 prosody, 0.1778 lexical, 0.0571 fusion) do not establish useful accuracy. For illustration, a ten-label constant majority classifier with 40% support for its predicted class has macro F1 0.05714. This does not prove that the actual models collapsed; the true split support, confusion matrices and held-out predictions are missing. Fusion's reported result is no improvement over prosody.
- Static AST inspection of `inference_service/main.py` found 24 decorated route definitions but only four distinct routes, each repeated six times. None of the three promised inference endpoints is registered. The fusion method performs fixed 60/40 probability mixing rather than calling the learned fusion session. Startup sets initialized even if ONNX loading fails. Artifacts expected by the service and exporter are in different directory layouts; prior exporter loads `best.pt` although the training code saves Accelerator state directories.
- Direct plugin tool endpoints have no owner/review admission checks and take provider credentials from environment variables. Dynamic loading imports code from a filesystem directory. The new service cannot be exposed as an alternate executor. Existing VANCE GitHub and Linear scoped read contracts remain available independently; the experimental plugin implementations are not accepted integrations.
- The separate code has no reproducible local training environment in the existing activity interpreter: ONNX Runtime and NumPy present, FastAPI, Torch, Transformers, librosa and httpx absent. No package installation or RunPod action was attempted.

Initial offline aggregate audit `.vance/nemotron-handoff-audit-20261207.json`, SHA-256 `9f6f470d6d767a80971ae6d2daca4c6ffc2087e2672277867bad32aa63d98260`.

## Local source repair and quarantine

- The separate local `voice/training/` files now declare one consistent ten-label order, reject incompatible heads, invalid labels/targets, missing or duplicate input identities and missing/empty usable data before model download or GPU allocation. Fixed-class F1 includes all ten labels and per-class support; no evidence is invented for unavailable classes. Float32 regression targets, processor-owned padding/attention mask, deterministic validation/test cropping, and feature-vector mask alignment were repaired in source.
- Fusion config references now match the actual training config and Accelerator safetensors directory names. Fusion and export use strict safetensors state loading, not the prior implicit `best.pt` pickle. Export refuses missing branch files; fabricated default speaker IDs are no longer emitted. These are source repairs, not a claim of successful Torch training, export parity, human voice quality or compatibility with any earlier nine-class weights. Do not resume old checkpoints into the new head by silently skipping mismatches.
- The local experimental `inference_service/main.py` and `start.sh` are deliberately blocked before imports, provider calls or package installation. Original research handlers are preserved below the guard, not deployed or enabled. Do not remove the guard merely to make a health check green. The production VANCE runtime was not changed.
- `ops/audit_voice_handoff.py` inspects source AST, basic safetensors headers, exact known artifact locations and optional aggregate dataset quality without training, network, pickle loading or revealing transcript/identity values. It always distinguishes research intake from model admission. Four audit fixtures and four separate CPU label/preprocessing fixtures passed; all 11 training/legacy entry Python sources parsed without loading models; direct legacy startup returned exit 1 at the guard. Ruff on tracked audit/tests passed. Corrected aggregate audit `.vance/nemotron-handoff-source-corrected-20261207.json`, SHA-256 `1415f1cd7aa919bdd2adc19034d5b690bd225e66000ea2f9321fa9dcb7e2427c`, confirms corrected class counts and still missing artifacts/data/routes. No actual retraining, export or model inference; $0.

## Next admission gate

Recover the exact existing three checkpoint directories, original configuration, safe ONNX exports (including external weight files, if any), original training logs and exact permitted evaluation splits from the previous run. Do not start another paid pod, upload private data or retrain just to resolve a missing local file. For any recovered model, verify identity/hash, schema/output dimensions, input dtype/mask semantics, held-out support/leakage, majority and single-modality baselines, confusion matrices, quantized/full-model parity and CPU latency. Require a measured improvement beyond baselines and human-rated reversible listening/pacing value, with explicit abstention. Scores are uncertain expressive cues, not identity, clinical state, consent or action authority. Only then consider a distinct read-only sidecar adapter within the existing VANCE session/turn/expiry/opt-in boundaries. Keep plugin work in the existing reviewed executor rather than authorizing this experimental FastAPI route. No live audio, spend, credential request, deployment or user data handling is implied by this audit.

Reproduce locally from `imperium`:

```powershell
$env:PYTHONPATH='ops'
.\.vance\activity-env\Scripts\python.exe -B -m unittest test_audit_voice_handoff
.\.vance\activity-env\Scripts\python.exe -B ops/audit_voice_handoff.py --workspace ..
```
