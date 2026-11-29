# Public Microsoft Learn MCP feasibility (research only)

**Not a connected account, production integration, or completed lookup.**
The single actual public protocol attempt initialized successfully but did
not discover or call a tool. No integration-count or owner data claim.

## Official contract and data boundary

Reviewed the current [Learn MCP overview](https://learn.microsoft.com/en-us/training/support/mcp),
[developer reference](https://learn.microsoft.com/en-us/training/support/mcp-developer-reference),
[FAQ](https://learn.microsoft.com/en-us/training/support/mcp-faq),
[official repository](https://github.com/microsoftdocs/mcp),
[Learn terms](https://learn.microsoft.com/en-us/legal/termsofuse) and
[Microsoft privacy statement](https://www.microsoft.com/en-us/privacy/privacystatement).
The documented public endpoint is `https://learn.microsoft.com/api/mcp`,
using Streamable HTTP, no authentication or fee for the MCP service. It
searches public Microsoft documentation, not learner profiles or connected
accounts. The official repository describes `microsoft_docs_search` as a
semantic documentation search with a string query. It is not permission
to call the fetch or code-sample tools. The endpoint, tool set and schema
may change; official guidance requires current discovery and notification/
failure refresh rather than a static REST implementation.

The FAQ permits agents to use the service subject to Learn's terms; the
general terms limit personal/noncommercial use unless specified otherwise
and the general privacy statement explains data collection and use. This
isolated personal research trial does not establish commercial redistribution
rights, a service-specific retention/deletion guarantee, or permission to
transmit private material. Only a synthetic public .NET concept question
is permitted. No credentials, owner data, model, provider action, arbitrary
server, code execution, source-page fetch, or use of remote content as
instructions. Output projection would preserve only bounded official source
URLs and titles plus a content hash/size; no raw documentation is retained.

## Isolated official client

Used the official [MCP Python SDK v1.30.0](https://github.com/modelcontextprotocol/python-sdk/tree/v1.30.0),
not a hand-coded REST request. Its Streamable HTTP transport and typed
`ClientSession.initialize`, `list_tools` and `call_tool` methods handle the
protocol. The lab adds only a closed transport fence: exact public HTTPS
endpoint; no authentication or cookies; no redirects, proxy credentials,
network retries, arbitrary methods or duplicated protocol requests; 192 KiB
response-stream bound, no independently compressed response; 45-second
global limit. A tool-list-change notification retires the permission to use
the observed schema. The current research allows one list and one query;
on drift/failure it ends, rather than becoming a persistent client. A real
product client would need the documented refresh/notification lifecycle.

The official package was absent on this Windows Python 3.11 host. A public
PyPI wheel-only resolver dry-run supplied exact dependency URLs/hashes.
Twenty-two required new wheels (11,104,863 bytes, including the official
Windows pywin32 dependency) were SHA-256 verified and installed using
`--no-index --no-deps --target` into ignored private state. SDK 1.30.0
wheel SHA-256:
`666edb5009503e1047c9d60346a756f94b261f05cc2625f23d41c728ffc484d0`.
The complete public lock is `ops/microsoft_learn_mcp_wheels.json`, canonical
SHA-256 `dc147f90917ae68a19f339eaa5128d6e38cd7235047ada31a8eacc6058ea45ba`.
The actual wheel/size manifest digest was
`35ed06f5a3a8b50b13a27fea27b56cb24fea97d13837d2d6947fdcd6236ba7ce`.
No global package change or model/provider API. `pip check` found no broken
requirements. The Windows pywin32 private `.pth`/bootstrap files required
activation as a verified private site directory; the exact installed SDK
then imported and exposed the documented Streamable HTTP interface.

## Actual public attempt and preserved limitation

The single owned subprocess used the existing sanitized runtime environment
and exited 1; no process remained. Its exact private report
`.vance/microsoft-learn-mcp-20261130/report.json` SHA-256
`c217e303c2e27edbc16ee9e4b54b64e935e6a4d48bd0c74a2641e3e1d8cc0f3c`
records:

| Boundary | Actual evidence |
| --- | --- |
| Initialize | HTTP 200; negotiated MCP `2025-06-18`, tools capability advertised |
| Dynamic tool list | Entered list stage; SDK ended with `ExceptionGroup`; no list or initialized-notification POST crossed the local transport fence |
| Search | **Not dispatched**; prepared concept question was not sent |
| Writes, auth, model, spend | Zero action tools, credentials, model calls and $0 |

The original exact source (SHA-256
`c2df67b068162abd56746b998b46a8ee3039da72db68b81df326880ccc352713`)
is additionally preserved in the private folder as `probe-attempt-source.py`.
The initial error report deliberately omitted all raw headers/error bodies
and did not capture the nested exception type or exact fence reason. Thus
the cause of the actual response's pre-list failure is **not established**,
and no tool schema or source result was observed. No live retry was made.

## Local actual SDK diagnosis and correction

Using the exact admitted SDK and a **no-network** mock HTTP transport, a
stateless anonymous initialize/list/search fixture completed with exactly
one call per allowed protocol verb. Adding an anonymous Set-Cookie to the
synthetic initialize response reproduced the observed wire boundary and
stage failure (only initialize reached transport, stage list): httpx's
cookie jar generated an outbound Cookie, which the deliberately anonymous
guard correctly rejected. This is a concrete local failure mode, not proof
the actual Microsoft server supplied a cookie.

The research transport now discards any received Set-Cookie before the
HTTP client cookie jar can retain it; the existing outgoing Cookie/Auth
fence remains. MCP session headers remain handled by the SDK, values never
recorded. Diagnostics retain only whether a cookie was announced/discarded,
closed fence-reason literals and nested exception *types*, not cookie values
or provider error text. Actual SDK fixtures with/without anonymous cookie
pass init→initialized→list→one exact search, a schema-drift fixture saves
observed manifest metadata but sends no search, and redirect fixture does
not follow its destination. Together with two pure projection/discovery
tests, all five pass; Ruff format/check passes. These are local synthetic
fixtures, not a second actual public lookup.

```powershell
$env:PYTHONPATH='prototype;ops'
.\.venv\Scripts\python.exe -m unittest -v ops.test_probe_microsoft_learn_mcp ops.test_probe_microsoft_learn_mcp_sdk
```

The SDK fixture tests require the already verified private dependency target;
they skip when it is not present. No actual call is made by either test.
Before any future separately coordinated public attempt, use the exact
public wheel lock and private target, a new output directory (no report
overwrite), sanitized child environment, fresh dynamic manifest, restrictive
read-only contract and the same one-query cap. A real successful list and
bounded relevant source metadata remain required. Keep this out of the
owner connection directory, action worker, model tool catalog and counts.
