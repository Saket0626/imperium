# Expanding the VANCE integration catalog

The portable pilot uses a single provider factory. Production routes
Gmail and Calendar through the Google connector and shared OAuth grant.
It already has closed action schemas, permissions, durable execution
and verified receipts. The desktop project has Canvas and Discord
components with separate consent and acceptance instructions. They have
no live portable-pilot evidence.
[Desktop preflight](../prototype/README.md#canvas-gmail-calendar-and-discord-configuration-check)
· [Google live checks](google-live-evidence.md).

Hark describes direct APIs, MCP and browser workflows. Instinct uses
Plaid for read-only financial access alongside email and calendar. Those
are examples of different routes to coverage. Each app and operation
still needs its own verified support in VANCE.
[Hark Pro](https://hark.com/articles/introducing-hark-pro)
· [Instinct and Plaid](https://plaid.com/blog/plaid-powers-instinct-ai-assistant/).

## Catalog size probe

The planner's current reference catalog goes in the prompt as tool
descriptions and argument schemas. Allowed operations also go in its
output schema. The benchmark used four existing Gmail and Calendar
schemas per synthetic app and captured the existing planner's actual
JSON request through the reasoning test transport. It made zero
network, model or connector calls.

| Apps in inventory | Offered tools | Reference tools | Planner result |
| --- | ---: | ---: | --- |
| 1 | 4 | 4 | 15,553 bytes |
| 25 | 100 | 100 | 116,617 bytes |
| 100 | 400 | 400 | Rejected before transport |
| 100 | 4 | 400 | 224,734 bytes |
| 100 | 4 | 4 | 15,553 bytes |

The full 400-tool request hit the current planner input guard.
Narrowing the output schema left most of the reference catalog in the
request. A bounded reference slice kept the wire size equal to the
one-app request. These are serialized byte counts, using the same JSON
encoding as the planner's guard. They do not measure inference accuracy
or imply that a request below the byte limit fits the local model's
token window.

```powershell
$env:PYTHONPATH = 'prototype;prototype/tests'
.\.venv\Scripts\python.exe ops/benchmark_connector_catalog.py
.\.venv\Scripts\python.exe -m unittest -q test_pilot_reasoning test_pilot_readiness
```

The probe reproduced the same byte counts against source and the
existing wheel. All 75 reasoning and readiness tests passed. The
benchmark also passed lint, formatting and targeted type checks.

## Next integration work

Add an explicit catalog of app and operation contracts outside the
model prompt. Each registered operation needs its own provider identity,
arguments, account access requirement, permission classification and
receipt contract. Select the relevant contracts before submitting a model
request. Ask the owner when two apps or accounts are plausible. Preserve
the existing startup and Google review paths in the comparison.

Prove registration and routing with a second independently authenticated
provider and measure the actual shortlist on a 100-app fixture. Verify
that it rejects out-of-scope operations and that disconnect stops reads,
clears app-derived data and withholds pending work. Keep live evidence
per app and operation. This probe changes no provider access, runtime
tools or permissions. Owner runtime disabled, $0.
