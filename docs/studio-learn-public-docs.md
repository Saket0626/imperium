# Microsoft Learn public documentation search in Studio

The normal authenticated owner Studio now has **Microsoft Learn → Public documentation search**. The explicit composer request `Search Microsoft Learn public docs for "How does .NET garbage collection work?"` prepares the same form locally. It does not call the provider or model. The owner can also enter the public question directly. An exact local preview and separate unchecked public-data consent/confirmation are required before the reviewed question can be transmitted. The question is shown verbatim. The user must not enter personal data, private information or credentials; the bounded character/credential-pattern checks are a basic input gate, not proof that arbitrary text is public. The provider may log the exact reviewed question and network IP. No conversation context, personal profile, memory, connected account or model-generated query is sent.

The production capability is present only when `BrowserVoiceLab` has an admitted local SDK root, normal owner reviews, and online (not Offline, crew, or private Company) scope. A normal shared Studio launch reuses `.vance/microsoft-learn-mcp-20261201-pinned-query` if its exact pinned wheel lock is present; optionally set `VANCE_LEARN_PUBLIC_SDK_ROOT` to an existing approved wheel directory. Missing, modified, unsupported-platform or wrong wheel bytes leave this source unavailable. This is the existing Windows CPython 3.11 x64 pinned public asset set; no package download, global installation or ambient unpinned MCP SDK is admitted. The optional root requires `wheel-lock.json` plus its exact 22 wheel archives in `wheels/` (official wheel lock fingerprint `dc147f90917ae68a19f339eaa5128d6e38cd7235047ada31a8eacc6058ea45ba`). No setup authority or account permission is inferred from availability.

## Exact execution boundary

- The authenticated reviewer, scope, generation, one-use preview/confirmation nonces, expiry and digest bind the exact bounded question. New work, Stop, hidden windows, disconnect, context change and session end retire the request. Review and returned metadata are RAM-only; only the generic verified audit `{provider, operation, verified, retrieved_at, provider_metadata_persisted: false}` is persisted. No query, result, review ID, answer or source body is written to durable conversation/work/memory. On mid-flight retirement a transmitted query cannot be recalled; the result is not published and the owned child is terminated/reaped.
- A local process gate permits one operation per minute, at most one inflight. No automatic retries. A provider 429/403 blocks subsequent calls in the process. Child lifetime is bounded, with a 45-second SDK protocol deadline inside the 55-second host deadline. Only the already reviewed host sends an ALLOW line after SDK discovery and a fresh current review check; the child cannot call the search tool without that permit.
- A fresh temporary private extraction uses bytes verified against the pinned lock in the same read for extraction (no reopened mutable wheel or previous pip target). The worker runs `sys.executable -I -B` with fixed packaged script, explicit dependency directories, no arbitrary `.pth` or entry-point execution, no query in command line, no credentials/proxy env. A fixed OS-only environment is used. Temporary dependency directories are removed after owned process reaping; request/response stay in bounded pipes, no debugging/provider-body log.
- The official SDK performs bounded initialization, exact tool discovery and one `microsoft_docs_search` against `https://learn.microsoft.com/api/mcp`. It admits protocol `2025-06-18`, tools capability and the actual observed single query-object schema SHA-256 `b1d7589b4a6d00139f51ad373b19ce472452ff5a5f36fffa3af2217656600cc8`, positive readonly/non-destructive hints, exact tool and one reviewed query. No arbitrary MCP endpoint, tool, code-sample or fetch, credential, session cookie replay, retry, redirect or model authority. Unknown or changed manifests fail closed. Protocol GET/DELETE lifecycle does not admit another tool. No raw tool descriptions/body retained.
- Only up to eight unique official `https://learn.microsoft.com/...` source URLs with bounded literal optional titles are projected to the browser; no URL followed or interactive external links. Source references are not an independent verification of the contents or a synthesized answer. Up to 60 seconds of browser display and strict context binding. Expiry, late/corrupt replies, private/offline scopes, hidden, stale and closed sessions do not publish. URLs/markup are displayed as literal wrapping text.

Official service overview: <https://learn.microsoft.com/en-us/training/support/mcp>. The observed public SDK manifest and initial actual read are recorded separately in [Microsoft Learn MCP feasibility](microsoft-learn-mcp-feasibility.md). This new Studio workflow has **no actual live provider call in its fixture**; a later specifically reviewed synthetic product acceptance run may separately verify the current service. It is not a connected account or an additional supported app-count claim.

## Evidence

Actual authenticated Studio fixture `.vance/studio-learn-public-20261202/report.json`, SHA256 `8c0b904794c670fdda3c1eeea34bbd912c9d200ce2194e5f37085b991a8a994c`. Six stages complete: zero SDK child before review, exact composer suggestion and separate unchecked consent; one actual pinned SDK fixture child through fresh wheel extraction and host READY/ALLOW pipe, actual SDK MockTransport asserted exact initialize→initialized→list→one tools/call, no credential/cookie headers, exact query/tool; literal synthetic title and official URL only, no malicious URL/raw body; 60s display, no query/title or review nonce in journal, no model/task/memory changes, Stop clears and End, 390px mobile no overflow. Actual strict owned Chrome close and 14/14 exact source file hashes at the tested point. Visually inspected mobile references screenshot, clean literal markup wrapping. No live provider request or money. Browser record pins the integrated sources including the same SDK test child; subsequent disjoint work by other workers is not claimed covered by that run.

Focused/related source checks: 26/26 Python tests, including verified wheel child protocol fixture, exact query, one-use admission and transient audit, changed query/revoked review refusal, child retirement/reap, schema fingerprint drift, arbitrary tool denial, source projection, cooldown and existing public research/ISBN/Crossref/Wikipedia. The SDK fixture tests require the local private wheel lock; on clean source archives without those private assets they skip rather than silently substitute an ambient SDK.

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
.venv\Scripts\python.exe -m unittest -v test_pilot_learn_public_mcp_guards test_pilot_learn_public_mcp test_pilot_studio_public_research_intent test_pilot_studio_openlibrary_public test_pilot_studio_crossref_public test_pilot_studio_wikipedia_public
.venv\Scripts\python.exe ops/test_voice_studio_learn_public.py --chrome 'C:\Program Files\Google\Chrome\Application\chrome.exe' --output .vance/studio-learn-public-NEW
```
## Actual production connector public lookup

After the authenticated browser fixture passed, the exact production
`LearnPublicConnector` and pinned worker were exercised through a separate
one-use disposable review using the same synthetic public .NET question as
the previous feasibility trial. No owner Store, real account, model or
credentials were opened. Official [Microsoft Learn MCP availability and
pricing](https://learn.microsoft.com/en-us/training/support/mcp) document no
charge and no authentication. Actual private evidence:
`.vance/learn-public-product-live-20261202/report.json`, SHA-256
`03c7b39b8057c55aae51e2ba78907d06e2c5cf3f3caf97bbe38ec581f6156b36`.

One reviewed attempt, verified production connector result in **16.922s**
(including fresh isolated SDK extraction), eight exact projected official
source references including [garbage collection generations](https://learn.microsoft.com/dotnet/standard/garbage-collection/fundamentals#generations).
The exact admission/receipt match and temporary result passed; the generic
audit excludes the query, sources and raw provider text. Worker returned
through its owned IPC/cleanup boundary, source hashes unchanged, no retry,
action, owner data, credentials, model or spending. This is live production
connector evidence plus separately authenticated Studio browser **fixture**
evidence, not a live human browser session, actual connected account or
additional app count. Preserve the earlier research/list failures and exact
browser source commit separately. Reproduce only with a new output directory
and the same explicitly authorized public test; no automatic live retries:

```powershell
$env:PYTHONPATH='prototype;prototype/tests;ops'
.venv\Scripts\python.exe ops/probe_learn_public_product_live.py --output .vance/NEW-learn-product-live
```
