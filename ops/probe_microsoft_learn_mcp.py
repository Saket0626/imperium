"""One bounded public Microsoft Learn MCP documentation-only feasibility probe.

Uses the official MCP Python SDK, dynamic discovery, exact endpoint and
synthetic query. No model, private owner data, credentials or actions.
"""

from __future__ import annotations

import argparse
from datetime import timedelta
from hashlib import sha256
import importlib.metadata as metadata
import json
import logging
from pathlib import Path
import re
import sys
import time
from urllib.parse import urlsplit
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[1]
ENDPOINT = "https://learn.microsoft.com/api/mcp"
QUERY = "In .NET, what is a garbage collection generation and why does the managed heap use generations?"
SDK_VERSION = "1.30.0"
WHEEL_LOCK_SHA256 = "dc147f90917ae68a19f339eaa5128d6e38cd7235047ada31a8eacc6058ea45ba"
ALLOWED_NAME = "microsoft_docs_search"
MAX_RESPONSE = 192 * 1024
# Exact schema fingerprint from the first successful *live list only* probe.
# It advertises an optional query; the outgoing request remains one mandatory,
# fixed synthetic query and cannot gain another argument or tool capability.
OBSERVED_OPTIONAL_QUERY_SCHEMA = "b1d7589b4a6d00139f51ad373b19ce472452ff5a5f36fffa3af2217656600cc8"


def verified_dependencies(output):
    lock = json.loads((output / "wheel-lock.json").read_text(encoding="utf8"))
    if digest(lock) != WHEEL_LOCK_SHA256:
        raise RuntimeError("sdk-public-wheel-lock-drift")
    if len(lock) != 22 or len({row["name"].casefold() for row in lock}) != 22:
        raise RuntimeError("unexpected-sdk-dependency-lock")
    assets = []
    total = 0
    for row in lock:
        if (
            not re.fullmatch(r"[A-Za-z0-9_.-]+\.whl", row["filename"])
            or urlsplit(row["url"]).hostname != "files.pythonhosted.org"
            or urlsplit(row["url"]).scheme != "https"
        ):
            raise RuntimeError("unapproved-sdk-wheel-source")
        path = output / "wheels" / row["filename"]
        total += path.stat().st_size
        if total > 16 * 1024 * 1024 or sha256(path.read_bytes()).hexdigest() != row["sha256"]:
            raise RuntimeError("sdk-wheel-size-or-hash")
        dist = metadata.distribution(row["name"])
        if dist.version != row["version"] or not Path(dist.locate_file("")).resolve().is_relative_to(
            (output / "deps").resolve()
        ):
            raise RuntimeError("sdk-wheel-not-isolated")
        assets.append(
            {
                "name": row["name"],
                "version": row["version"],
                "wheel_sha256": row["sha256"],
                "size": path.stat().st_size,
            }
        )
    # pywin32's official wheel installs one .pth for its extension/DLL
    # layout. Verify it and the bootstrap before processing the private
    # target as a site directory; never alter the global interpreter.
    target = output / "deps"
    pths = list(target.glob("*.pth"))
    if {item.name for item in pths} != {"pywin32.pth"}:
        raise RuntimeError("unexpected-sdk-pth")
    pywin = next(row for row in lock if row["name"].casefold() == "pywin32")
    with ZipFile(output / "wheels" / pywin["filename"]) as wheel:
        for path in ("pywin32.pth", "win32/lib/pywin32_bootstrap.py"):
            if (target / path).read_bytes() != wheel.read(path):
                raise RuntimeError("sdk-bootstrap-file-mismatch")
    return {
        "wheel_count": len(assets),
        "bytes": total,
        "manifest_sha256": digest(assets),
        "all_hash_verified": True,
    }


def canonical(value):
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    ).encode("utf8")


def digest(value):
    return sha256(canonical(value)).hexdigest()


def safe_source(url):
    if not isinstance(url, str) or not 20 < len(url) <= 600 or any(ord(ch) < 32 for ch in url):
        return False
    try:
        parsed = urlsplit(url)
        return (
            parsed.scheme == "https"
            and parsed.hostname == "learn.microsoft.com"
            and parsed.netloc in {"learn.microsoft.com", "learn.microsoft.com:443"}
            and parsed.path.startswith("/")
        )
    except ValueError:
        return False


def sanitize_manifest(result):
    if result.nextCursor is not None or not 1 <= len(result.tools) <= 15:
        raise RuntimeError("unbounded-or-paged-tool-manifest")
    manifest = []
    seen = set()
    selected = None
    for tool in result.tools:
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", tool.name) or tool.name in seen:
            raise RuntimeError("invalid-tool-manifest")
        seen.add(tool.name)
        raw = tool.model_dump(mode="json", by_alias=True, exclude_none=True)
        if len(canonical(raw)) > 48 * 1024:
            raise RuntimeError("tool-manifest-size")
        annotations = raw.get("annotations", {})
        manifest.append(
            {
                "name": tool.name,
                "schema_sha256": digest(tool.inputSchema),
                "description_sha256": sha256((tool.description or "").encode()).hexdigest(),
                "read_only_hint": annotations.get("readOnlyHint"),
                "destructive_hint": annotations.get("destructiveHint"),
            }
        )
        if tool.name == ALLOWED_NAME:
            schema = tool.inputSchema
            properties = schema.get("properties", {})
            required = schema.get("required", [])
            fingerprint = digest(schema)
            required_query = type(required) is list and required == ["query"]
            observed_optional_query = (
                type(required) is list
                and not required
                and fingerprint == OBSERVED_OPTIONAL_QUERY_SCHEMA
                and annotations.get("readOnlyHint") is True
                and annotations.get("destructiveHint") is False
            )
            admitted = (
                schema.get("type") == "object"
                and set(properties) == {"query"}
                and (required_query or observed_optional_query)
                and properties.get("query", {}).get("type") == "string"
                and annotations.get("readOnlyHint") is not False
                and annotations.get("destructiveHint") is not True
            )
            # No raw server-written description or arbitrary instructions are
            # persisted. Preserve the exact closed relevant query schema hash
            # and its recognized structural contract.
            selected = {
                "name": tool.name,
                "input_schema_sha256": fingerprint,
                "contract_admitted": admitted,
                "schema_object": schema.get("type") == "object",
                "query_required": required_query,
                "query_type": properties.get("query", {}).get("type"),
                "only_query_property": set(properties) == {"query"},
                "admission": (
                    "pinned-observed-optional-query" if observed_optional_query else "required-query"
                )
                if admitted
                else None,
                "read_only_hint": annotations.get("readOnlyHint"),
                "destructive_hint": annotations.get("destructiveHint"),
            }
    return manifest, selected


def inspect_result(result):
    if result.isError is True or not 1 <= len(result.content) <= 16:
        raise RuntimeError("search-result-failed-or-empty")
    sources = {}
    total = 0
    text_hash = sha256()

    def add(url, title=None):
        if safe_source(url) and len(sources) < 20:
            title = (
                title
                if isinstance(title, str) and 0 < len(title) <= 180 and not any(ord(ch) < 32 for ch in title)
                else None
            )
            previous = sources.get(url)
            sources[url] = {"url": url, "title": title or (previous.get("title") if previous else None)}

    def parse(value, depth=0):
        if depth > 8:
            return
        if isinstance(value, dict):
            title = value.get("title")
            for key, child in value.items():
                if key.lower() in {"url", "contenturl", "sourceurl", "source_url", "link"}:
                    add(child, title)
                elif isinstance(child, (list, dict)):
                    parse(child, depth + 1)
        elif isinstance(value, list):
            for child in value[:50]:
                parse(child, depth + 1)

    for content in result.content:
        if content.type != "text" or not isinstance(content.text, str):
            raise RuntimeError("non-text-search-result")
        raw = content.text.encode("utf8")
        total += len(raw)
        if total > MAX_RESPONSE:
            raise RuntimeError("search-result-byte-bound")
        text_hash.update(len(raw).to_bytes(4, "big") + raw)
        try:
            parse(json.loads(content.text))
        except (ValueError, RecursionError):
            pass
        for url in re.findall(r"https://learn\.microsoft\.com/[^\s<>\"')\]}]+", content.text):
            add(url.rstrip(".,;"))
    if result.structuredContent is not None:
        raw = canonical(result.structuredContent)
        if total + len(raw) > MAX_RESPONSE:
            raise RuntimeError("structured-search-result-bound")
        parse(result.structuredContent)
    if not sources:
        raise RuntimeError("no-admitted-public-source-metadata")
    relevant = any(
        "/dotnet/" in urlsplit(url).path
        and ("garbage-collection" in urlsplit(url).path or "gc-" in urlsplit(url).path)
        for url in sources
    )
    if not relevant:
        raise RuntimeError("no-relevant-official-gc-source")
    return {
        "text_blocks": len(result.content),
        "text_bytes": total,
        "response_text_sha256": text_hash.hexdigest(),
        "sources": list(sources.values()),
        "relevant_public_source": relevant,
        "raw_content_retained": False,
    }


async def probe(output, report):
    import anyio
    import httpx
    from mcp import ClientSession, types
    from mcp.client.streamable_http import streamable_http_client

    class BoundedStream(httpx.AsyncByteStream):
        def __init__(self, original):
            self.original = original

        async def __aiter__(self):
            total = 0
            async for block in self.original:
                total += len(block)
                if total > MAX_RESPONSE:
                    raise RuntimeError("mcp-transport-response-bound")
                yield block

        async def aclose(self):
            await self.original.aclose()

    class ExactTransport(httpx.AsyncBaseTransport):
        """Let SDK handle protocol; fence only the permitted network effects."""

        def __init__(self):
            self.actual = httpx.AsyncHTTPTransport(retries=0, trust_env=False)
            self.seen = set()
            self.search_enabled = False

        def deny(self, reason):
            # Closed diagnostic literals only, never arbitrary HTTP error
            # text, header values, protocol bodies or session identifiers.
            report.setdefault("transport_block_reasons", []).append(reason)
            raise RuntimeError(reason)

        async def handle_async_request(self, request):
            if str(request.url) != ENDPOINT or any(
                key in request.headers for key in ("Authorization", "Cookie", "Proxy-Authorization")
            ):
                self.deny("mcp-exact-unauthenticated-endpoint-fence")
            method = request.method
            verb = method
            if method == "POST":
                body = await request.aread()
                if len(body) > 4096:
                    self.deny("mcp-request-bound")
                value = json.loads(body)
                verb = value.get("method")
                if verb not in {"initialize", "notifications/initialized", "tools/list", "tools/call"}:
                    self.deny("mcp-disallowed-protocol-verb")
                if verb == "tools/call" and (
                    not self.search_enabled
                    or value.get("params", {}).get("name") != ALLOWED_NAME
                    or value.get("params", {}).get("arguments") != {"query": QUERY}
                ):
                    self.deny("mcp-unreviewed-tool-or-arguments")
            elif method not in {"GET", "DELETE"}:
                self.deny("mcp-disallowed-http-method")
            if verb in self.seen:
                self.deny("mcp-retry-or-duplicate-fenced")
            self.seen.add(verb)
            row = {"verb": verb, "status": None}
            report["wire"].append(row)
            response = await self.actual.handle_async_request(request)
            row["status"] = response.status_code
            row["anonymous_set_cookie_discarded"] = "set-cookie" in response.headers
            # An unauthenticated endpoint may announce infrastructure cookies.
            # Do not allow httpx's cookie jar to retain or replay them. MCP
            # session protocol headers remain the SDK's responsibility.
            response.headers.pop("set-cookie", None)
            if 300 <= response.status_code < 400:
                await response.aclose()
                self.deny("mcp-redirect-fenced")
            if response.headers.get("Content-Encoding", "identity").lower() != "identity":
                await response.aclose()
                self.deny("mcp-unbounded-encoding-fenced")
            response.stream = BoundedStream(response.stream)
            return response

        async def aclose(self):
            await self.actual.aclose()

    changed = False
    transport = ExactTransport()

    async def notification(message):
        nonlocal changed
        if isinstance(message, types.ServerNotification) and isinstance(
            message.root, types.ToolListChangedNotification
        ):
            changed = True
            transport.search_enabled = False
        elif isinstance(message, Exception):
            changed = True
            transport.search_enabled = False

    with anyio.fail_after(45):
        async with httpx.AsyncClient(
            transport=transport,
            trust_env=False,
            follow_redirects=False,
            timeout=httpx.Timeout(12, connect=8),
            headers={"Accept-Encoding": "identity"},
        ) as http:
            async with streamable_http_client(ENDPOINT, http_client=http) as (read, write, _):
                async with ClientSession(
                    read,
                    write,
                    read_timeout_seconds=timedelta(seconds=14),
                    message_handler=notification,
                    client_info=types.Implementation(name="VANCE public docs feasibility", version="1.0"),
                ) as session:
                    report["stage"] = "initialize"
                    initialized = await session.initialize()
                    report["protocol_version"] = initialized.protocolVersion
                    report["server_name_sha256"] = sha256(initialized.serverInfo.name.encode()).hexdigest()
                    report["server_tools_advertised"] = initialized.capabilities.tools is not None
                    if not report["server_tools_advertised"]:
                        raise RuntimeError("mcp-no-tools-capability")
                    report["stage"] = "list"
                    listed = await session.list_tools()
                    manifest, selected = sanitize_manifest(listed)
                    report["manifest"] = manifest
                    report["selected"] = selected
                    report["manifest_sha256"] = digest(manifest)
                    (output / "manifest-observed.json").write_text(
                        json.dumps(
                            {
                                key: report[key]
                                for key in ("protocol_version", "manifest", "selected", "manifest_sha256")
                            },
                            indent=2,
                        ),
                        encoding="utf8",
                    )
                    if selected is None or selected.get("contract_admitted") is not True:
                        raise RuntimeError("mcp-search-contract-not-admitted")
                    if changed:
                        raise RuntimeError("mcp-live-list-change-or-transport-error")
                    report["stage"] = "search"
                    transport.search_enabled = True
                    result = await session.call_tool(
                        selected["name"], {"query": QUERY}, read_timeout_seconds=timedelta(seconds=15)
                    )
                    transport.search_enabled = False
                    if changed:
                        raise RuntimeError("mcp-manifest-retired-during-search")
                    report["result"] = inspect_result(result)
                    report["stage"] = "close"
    report["complete"] = True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    output = args.output.resolve()
    if not output.is_relative_to((ROOT / ".vance").resolve()) or not output.is_dir():
        raise ValueError("existing-private-output-required")
    if (output / "report.json").exists() or (output / "manifest-observed.json").exists():
        raise RuntimeError("prior-actual-probe-preserved")
    sys.path.insert(0, str(output / "deps"))
    report = {
        "complete": False,
        "spend": 0,
        "endpoint": ENDPOINT,
        "query": QUERY,
        "stage": "sdk-admission",
        "wire": [],
        "owner_data": False,
        "credentials_used": False,
        "model_calls": 0,
        "action_tools_called": 0,
    }
    started = time.perf_counter()
    logging.disable(logging.CRITICAL)
    try:
        report["dependency_admission"] = verified_dependencies(output)
        import site

        site.addsitedir(str(output / "deps"))
        if metadata.version("mcp") != SDK_VERSION:
            raise RuntimeError("mcp-sdk-version-mismatch")
        report["sdk_version"] = SDK_VERSION
        import anyio

        anyio.run(probe, output, report)
    except BaseException as error:
        report["failure_type"] = type(error).__name__

        def leaf_types(value):
            if isinstance(value, BaseExceptionGroup):
                return [kind for child in value.exceptions for kind in leaf_types(child)]
            return [type(value).__name__]

        report["failure_leaf_types"] = leaf_types(error)
        # Never persist provider error bodies, URLs with query tokens, stack
        # traces, cookies, arbitrary notifications or session identifiers.
        report["complete"] = False
    finally:
        report["elapsed_seconds"] = round(time.perf_counter() - started, 3)
        report["source_sha256"] = sha256(Path(__file__).read_bytes()).hexdigest()
        (output / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")
    print(
        json.dumps(
            {
                key: report.get(key)
                for key in ("complete", "stage", "failure_type", "wire", "elapsed_seconds")
            },
            indent=2,
        ),
        flush=True,
    )
    return 0 if report["complete"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
