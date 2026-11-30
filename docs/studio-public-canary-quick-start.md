# Verified public-canary Quick Start cache

The installed normal and Offline **VANCE Studio - Quick start** shortcuts
already prefer a matching idle warm model, then start a cold local model only
when no warm host is held. Their actual configured recipe is Vulkan, 6 threads,
4,096 context. The cold fallback now admits an exact locally verified *public
synthetic startup* cache for just this recipe. It does not cache owner prompts,
memories, provider data, credentials or real work. An absent, changed, stale or
incompatible seed/report leaves the normal cold path. A warm lease is unchanged.

## Actual evidence

The public synthetic preparation used `model_configuration` to make a fresh
credential-free local recipe, then the existing `benchmark_model_restart.py
--prepare-cache` to run one actual validated no-action canary, seal that slot,
restore it in a fresh native process and rerun full validation. It requires the
exact pinned executable, model, Vulkan backend and recipe binding. Neither
trial contacts a provider or uses owner state. The 8,192-context lab had
43.753→20.825 s model launch-to-proof, 2,522 reused tokens. The actual installed
4,096-context recipe had 39.248→22.908 s, 2,520 reused tokens; cold canary
28.567 s vs restored 8.557 s. Native ports closed. The 4,096 seed is 399,502,564
bytes, SHA256 `8c24565555a18fc76406ad19ced4ccbca5be8836cf2453652a52d218eea04faf`,
exact current public recipe binding `9ad6eb888d323900b9e7e470678d765c7c9a34883875e908ef59b658f16a88fc`.
The pinned report SHA256 is `335cf61f5b24bbf4db5cf53f48f0d347f5d361b09017c2c7aceaa1859e7d8921`.
Asset: `.vance/studio-public-startup-cache-4096-20261202/synthetic-slot/startup.bin`.
It remains private/ignored; no native snapshot is committed or uploaded.

Actual matched authenticated ephemeral Studio runs (`ops/probe_studio_public_startup.py`)
using the same 4,096 recipe, with real model and speech probes:

| Result | Cold normal | Quick public seed |
|---|---:|---:|
| Authenticated Studio ready | 44.719 s | 25.703 s |
| Validated startup inference | 27.469 s | 6.078 s |
| First actual ordinary reply | 6.953 s | 6.797 s |
| Startup tokens reused | 0 | 2,520 |

One matched pair on this Windows host: 19.016 seconds (42.5%) shorter observed
startup; both answered the same ordinary factual question correctly, not a
claim of general quality or a guaranteed speed. Both real speech probes passed,
all owned children/ports closed, and private session links removed. The copy
and verification took 766 ms; the actual authenticated native gateway reported
`restored`. Zero per-launch seed copy files remained afterward. No new physical
speech or listener evidence. Report
`.vance/studio-public-cache-quick-20261202/report.json`, SHA256
`960311ba05ba6c3543b4e4709c28b760cb3ed68a8e9b9fb204de4f476c2193ca`.

## Authority and fallback

The fixed report pin and exact seed digest/binding are checked before copying;
default cold and warm paths do not use this new seed. The per-launch copy stays
inside its owned ignored model-state directory, and the existing native wrapper
independently validates it, restores behind the private authenticated gateway,
and serves clients only after restore. A failed native restore falls back to
a new normal cold process. The launcher requires the unchanged full synthetic
no-action model proof and expressive speech proof before publishing a private
Studio link. Every owned copy retires at session exit/cancellation. No new
external route, access, or session data is introduced. Different machines or
future instruction/tool/model recipe changes fall back; a new candidate needs
its own genuine verified public-only preparation and reviewed pin. Four new
seed-admission tests plus 32 existing launcher tests passed (36/36).

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
.\.venv\Scripts\python.exe -m unittest -q test_studio_public_startup_seed test_run_shared_voice_studio
.\.vance\activity-env\Scripts\python.exe -B ops/probe_studio_public_startup.py .vance/studio-public-cache-quick-new
```

The earlier process-initialization overlap candidate was slower and was not
promoted. This is the separate validated cache approach. $0.
