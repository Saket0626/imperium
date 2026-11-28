# VANCE Studio Quick start (optional preferred-warm launch)

**Status:** opt-in launch and shortcut planning verified with disposable
Windows fixtures. No Start Menu changes, live owner launch, native model,
provider consent, background service or spending occurred in these tests.
The existing cold, explicit warm, offline, recognition and reconnect
shortcut definitions and defaults remain unchanged.

Subsequent actual local installation used the existing per-user Start Menu
installer, explicit Vulkan recipe and `-PreferWarmModel`. Exactly the two
new Quick start names were added, all prior nine shortcut names remained
(eleven total), and the new links' preferred/Offline parameters and absence
of reconnect were verified. The installer re-saved matching default links;
warm-specific links were left in place. No shortcut was launched, no model
host/worker started, no account consent, and $0. This is actual local launch
entry-point installation, not a new native startup or provider run.

## User-facing entry points

You can explicitly choose a quicker launch when a matching model-only
warm host is already running, without having to remember which of the
existing cold and warm Studio shortcuts to choose:

```powershell
# Existing protected owner configuration, reviewed work remains separate.
& pwsh -NoProfile -File ops/vance-owner-studio.ps1 -Account YOUR_OWNER_ACCOUNT -Device vulkan -PreferWarmModel -OpenBrowser
# Existing local owner context and local reminders; no provider keys.
& pwsh -NoProfile -File ops/vance-owner-studio.ps1 -Account YOUR_OWNER_ACCOUNT -Device vulkan -PreferWarmModel -Offline -OpenBrowser
```

Device remains CPU by default. Set the same device, threads and context
size as the explicitly started warm host; the owner wrapper's defaults
are six threads and 4096 context, unchanged. The direct Python launcher
also supports `--prefer-warm-model` (its existing default context size is
8192; use `--context-size 4096` explicitly to match the standard warm
shortcuts). `-WarmModel` / `--warm-model` remains strict explicit warm-only
mode; it is mutually exclusive with the new preference.

Preview the exact optional new Start Menu shortcut definitions before
installation:

```powershell
& pwsh -NoProfile -File ops/install-vance-studio-shortcuts.ps1 -Account YOUR_OWNER_ACCOUNT -Device vulkan -PreferWarmModel -PlanOnly
```

The plan preserves existing entries and adds exactly two distinct names:

- **VANCE Studio - Quick start** (explicit reviewed owner mode)
- **VANCE Studio - Quick start Offline** (credential-free owner mode)

Both retain the same explicit selected device, six threads, 4096 context,
normal 30-minute default lifetime and private browser opening. Neither
contains a reconnect command or a model-host start/stop command. The
installer's existing `-WarmModel` switch can also be used to plan the four
independent warm-specific shortcuts described in
[Warm model host](studio-warm-model.md). `-PlanOnly` does not install or
launch anything. Omit it only when intentionally creating the verified
shortcut plan for the actual owner configuration; no installed shortcuts
were changed in this slice.

## Selection and failure contract

Quick start is optional, not new model infrastructure or a background
service. The launcher chooses **once** under the existing Studio startup
lock, which also serializes warm-host startup. It uses the exact same
recipe fingerprint as normal warm acquisition, including the pinned
native/model/backend artifacts, device, threads and context size.

| Current held warm host observation | Quick start result |
| --- | --- |
| No supervisor lock is held (including no model-host state) | Existing cold owned-model path; normal validated no-action inference probe and cleanup |
| Held, fresh `ready`, exact recipe, sufficient original host lifetime | Existing authenticated fresh lease, idle-slot preflight, existing gateway reset/release |
| Held but loading, leased or resetting | Explicit busy failure, no extra model process |
| Held but stale/invalid/unreadable/unsafe or lock unavailable | Explicit unverified failure, no extra model process |
| Held with mismatched recipe or insufficient lifetime | Explicit mismatch or lifetime failure, no recipe substitution or extra model |

The warm observation is not itself a lease, provider permission or proof
that a chat request succeeded. The ordinary exact `WarmLease` acquisition
and authenticated transport/idle slot preflight remain the final gate.
If that admission fails or the host disappears after being selected, the
same launch fails closed; it never retries by starting a second cold
model. There is no automatic warm startup, automatic stop, login startup,
provider sign-in, external worker or credential loading in offline mode.
Normal cold and explicit-warm launch behavior stays unchanged. In the
redacted launcher report, `model_preference` is `verified-warm-selected`
or `cold-no-warm-host`; the actual launched resource remains separately
recorded as `model_mode` and the existing lease cleanup evidence.

## Fixture verification

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
.\.vance\activity-env\Scripts\python.exe -m unittest test_run_shared_voice_studio test_pilot_studio_model_preference test_pilot_studio_warm_model test_pilot_warm_liveness -q
.\.vance\activity-env\Scripts\python.exe -m unittest test_vance_owner_studio_provider_keys -q
& .\ops\test_warm_studio_wrappers.ps1
```

- **48 combined tests passed (12.662 s):** six isolated choice tests,
  launcher fixtures including warm/absent-cold resource paths under the
  actual held exclusion lock, exact recipe fingerprint and no cold retry
  after warm acquisition race; prior explicit cold/warm and warm
  liveness/revocation/reset/DPAPI tests. Launcher processes and inference
  are fixture mocks, not a native runtime benchmark.
- **Six copied owner-wrapper provider-key tests passed (18.330 s):** real
  synthetic Windows CurrentUser DPAPI and stub child, including the
  independent configured Google Sheets key, all eight provider families,
  exact process-key precedence, missing/invalid key failure, no unrelated
  OAuth/model/carrier credentials, and offline bypass of protected keys.
  Preferred mode is forwarded only when explicit and adds no reconnect.
- **PowerShell copied wrapper/shortcut plan:** CPU and Vulkan plans
  pass (9.24 s): exact two preferred entries, four optional explicit-warm
  entries, six distinct when combined, unchanged base definitions, no
  default preference flag, preserved explicit offline/device/browser
  options and conflicting mode switches rejected before child launch.
  PowerShell parsed successfully; Ruff and Mypy passed for the affected
  Python policy/launcher sources. No actual installed shortcut was touched.

A real owner Quick start cold/warm timing and physical conversation are
separate evidence and were not part of these fixtures.

Owner-local follow-up: two optional Quick start shortcuts were actually
installed and independently reread from the Windows Start Menu; the prior
nine remained, for eleven total. Neither shortcut was launched. The combined
offline wheel from `a31dd3084046e7fc0ede261065d482edd853a61a` matched 224
runtime paths byte-for-byte; all 47 selected packaged tests passed, including
model preference, protected owner keys and the Sheets setup launcher. This
establishes installed entry-point definitions and packaged policy, not real
warm/cold launch timing or a heard conversation.
