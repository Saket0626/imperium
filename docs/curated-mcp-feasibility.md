# Curated MCP: one narrow feasibility and trust-boundary experiment

Reviewed November 28, 2026. VANCE needs a scalable path beyond direct REST
connectors, but discovering a server or its tool names does not establish
permission, correct behavior, price, data handling, or a working integration.
This experiment is an **operations-only synthetic loopback lab**, not a new
production provider, connection tile, model tool or live account. The current
23 implemented surfaces and their individual admission gates are unchanged.

## Official protocol and provider evidence

- The [2025-11-25 lifecycle](https://modelcontextprotocol.io/specification/2025-11-25/basic/lifecycle)
  defines capability and version negotiation followed by an initialization
  notification. The [transport specification](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports)
  allows both JSON and event-stream responses and optionally server sessions.
  The lab pins one version and accepts only stateless bounded JSON replies.
  Other conforming implementations may require sessions or streaming and are
  deliberately not admitted by this subset.
- The [tools specification](https://modelcontextprotocol.io/specification/2025-11-25/server/tools)
  defines list and call operations, advertised input/output schemas, and
  structured result data. A tool description, annotation or response is
  untrusted input, not an owner instruction or permission. An annotation
  suggesting read-only behavior is insufficient on its own.
- Remote credentials and audience/scopes need a separate admission reviewed
  against the [authorization specification](https://modelcontextprotocol.io/specification/2025-11-25/basic/authorization).
  The lab has no credential or remote endpoint and makes no claim about OAuth.
- GitHub, a plausible real provider pilot, documents explicit individual tool
  restriction and read-only controls in its [remote server instructions](https://github.com/github/github-mcp-server/blob/main/docs/remote-server.md)
  and [configuration guide](https://github.com/github/github-mcp-server/blob/main/docs/server-configuration.md).
  Its read-only configuration restricts exposed tools, not the underlying
  credential's own access. Use separately scoped owner authorization even
  when a provider promises read-only mode. Actual owner-account eligibility,
  pricing, permissions and retention are unverified. The existing direct
  GitHub adapter remains the accepted fixture route; MCP is not a shortcut
  around its identity, target selection and receipt checks.

## Actual fixed loopback experiment

`ops/mcp_curated_read_fixture.py` deliberately offers no server URL, user
configuration, tool name/arguments, remote credential, shell/subprocess,
sampling, elicitation or executable resource. The network destination is an
ephemeral literal 127.0.0.1 port supplied by a disposable test server at a
fixed path, not an arbitrary URL or a production connector. Four fixed
requests implement the reviewed protocol subset: initialize, initialized,
tools/list, then one exact synthetic reference metadata read. It pins version,
server information, capabilities and the complete tool input/output schema
with no extra fields, cursor or dynamic tool list. Canonical manifest SHA-256:
`400e386650ccdcea301213c69a9c4afbbee53340581db9eac222b4e73f099ee9`.

The current-authority test guard is checked before each request, at response
headers, each bounded body read and before returning a receipt. Typed exact
JSON-RPC request IDs, duplicate JSON keys, response status, content length,
type, encoding, session/streaming and version are checked. No retry, redirect,
pagination or alternative transport. Strict result key/title/revision shape
and a matching canonical text mirror are required. The result remains literal
fixture metadata, not action authority or a model instruction. The lab guard
is not actual authenticated owner authorization; future integration must use
the real session/account permission and revision boundary plus the trusted
provider identity, source and exact admitted target, and the durable or
transient receipt policy already used by VANCE.

Eight actual disposable HTTP test groups passed in 1.005 seconds (including
multiple negative subcases). They checked four exact POSTs, current guard
revocation before or after dispatch, name/version/capability/schema drift,
extra unknown or write tool, forged annotation, injected description, cursor,
incorrect/boolean response ID, duplicate JSON, oversized response,
redirect/SSE/session/compression refusal, notification acceptance, wrong
target/field type/range, injected mirror or resource, and invalid port/budget.
Ruff and mypy passed. All listeners closed. No actual MCP provider request,
model, private data, external effect, consent, or spend.

```powershell
$env:PYTHONPATH='ops'
.\.vance\activity-env\Scripts\python.exe -m unittest test_mcp_curated_read_fixture -q
.\.venv\Scripts\ruff.exe check ops/mcp_curated_read_fixture.py ops/test_mcp_curated_read_fixture.py
.\.venv\Scripts\mypy.exe --follow-imports=silent ops/mcp_curated_read_fixture.py
```

## Promotion criterion

For the first real curated MCP provider, choose one useful read and a pinned
first-party registration, verified $0 entitlement and independent scoped
consent/retention. Establish the exact identity and target proofs, reviewed
tool/schema version and custom output validation against a safe fixture and
the actual admitted operation. Bind the same VANCE permission and receipt
contract before any live dispatch. On drift, revoke/disconnect or unavailable
state, close and ask for a fresh reviewed operation rather than silently
expanding access. A conforming but unsupported transport is a dependency,
not a reason to relax the boundary. Do not count this experiment or MCP
directory entries as supported apps.
