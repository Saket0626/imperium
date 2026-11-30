"""Isolated official SDK worker for one reviewed Microsoft Learn public query.

No credentials, arbitrary endpoints/tool names, owner database or persistent output.
The host owns the review, authorization, timeout and projected result validation.
"""

from __future__ import annotations
from datetime import timedelta
from hashlib import sha256
from io import BytesIO
import json
import logging
import os
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit
from zipfile import ZipFile

ENDPOINT = "https://learn.microsoft.com/api/mcp"
SDK_VERSION = "1.30.0"
WHEEL_LOCK_SHA256 = "dc147f90917ae68a19f339eaa5128d6e38cd7235047ada31a8eacc6058ea45ba"
ALLOWED_NAME = "microsoft_docs_search"
MAX_RESPONSE = 192 * 1024
OBSERVED_SCHEMA = "b1d7589b4a6d00139f51ad373b19ce472452ff5a5f36fffa3af2217656600cc8"


def canonical(value):
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    ).encode("utf8")


def digest(value):
    return sha256(canonical(value)).hexdigest()


def safe_source(url):
    if (
        not isinstance(url, str)
        or not 20 < len(url) <= 600
        or any(ord(ch) <= 32 or 127 <= ord(ch) <= 159 for ch in url)
    ):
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


def approved_wheels(root):
    """Admit the exact existing public wheel lock; never install or use ambient SDKs."""
    if os.name != "nt" or sys.version_info[:2] != (3, 11) or sys.maxsize <= 2**32:
        raise RuntimeError("unsupported-sdk-platform")
    root = Path(root).resolve()
    lock_path = root / "wheel-lock.json"
    if lock_path.stat().st_size > 65536:
        raise RuntimeError("sdk-lock-bound")
    lock = json.loads(lock_path.read_text(encoding="utf8"))
    if digest(lock) != WHEEL_LOCK_SHA256 or len(lock) != 22:
        raise RuntimeError("sdk-lock-drift")
    total, wheels = 0, []
    for row in lock:
        path = root / "wheels" / row["filename"]
        if not re.fullmatch(r"[A-Za-z0-9_.-]+\.whl", path.name):
            raise RuntimeError("sdk-wheel-name")
        size = path.stat().st_size
        if total + size > 16 * 1024 * 1024:
            raise RuntimeError("sdk-wheel-bound")
        with path.open("rb") as stream:
            content = stream.read(size + 1)
        total += len(content)
        if len(content) != size or sha256(content).hexdigest() != row["sha256"]:
            raise RuntimeError("sdk-wheel-drift")
        wheels.append(content)
    return wheels


def extracted_dependencies(root, target):
    # Fresh private extraction from pinned wheel bytes, not the mutable former
    # pip --target directory. No arbitrary .pth, entry point or setup execution.
    total = 0
    seen = set()
    for wheel in approved_wheels(root):
        with ZipFile(BytesIO(wheel)) as archive:
            for info in archive.infolist():
                if info.is_dir():
                    continue
                name = info.filename
                relative = Path(name)
                if relative.is_absolute() or relative.drive or ".." in relative.parts or "\\" in name:
                    raise RuntimeError("sdk-wheel-path")
                if ".data/" in name or name.endswith(".pth"):
                    continue
                total += info.file_size
                if total > 88 * 1024 * 1024 or name in seen:
                    raise RuntimeError("sdk-extraction-bound")
                seen.add(name)
                path = target / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(archive.read(info))
    # Exact pinned pywin32 wheel directories; do not execute its .pth/bootstrap.
    sys.path[:0] = [str(target), str(target / "win32"), str(target / "win32/lib"), str(target / "pythonwin")]
    return os.add_dll_directory(str(target / "pywin32_system32"))


def manifest_admitted(result):
    if result.nextCursor is not None or not 1 <= len(result.tools) <= 15:
        return False
    seen, found = set(), False
    for tool in result.tools:
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", tool.name) or tool.name in seen:
            return False
        seen.add(tool.name)
        raw = tool.model_dump(mode="json", by_alias=True, exclude_none=True)
        if len(canonical(raw)) > 48 * 1024:
            return False
        if tool.name == ALLOWED_NAME:
            schema = tool.inputSchema
            props = schema.get("properties", {})
            hints = raw.get("annotations", {})
            found = (
                digest(schema) == OBSERVED_SCHEMA
                and schema.get("type") == "object"
                and set(props) == {"query"}
                and props["query"].get("type") == "string"
                and hints.get("readOnlyHint") is True
                and hints.get("destructiveHint") is False
            )
    return found


def inspect_result(result):
    if result.isError is True or not 1 <= len(result.content) <= 16:
        raise RuntimeError("search-result-failed-or-empty")
    sources = {}
    total = 0

    def add(url, title=None):
        if safe_source(url) and len(sources) < 8:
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
    return list(sources.values())


class RateLimited(RuntimeError):
    pass


async def search(query, transport_factory=None, permit=lambda: True):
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
            self.actual = (
                transport_factory or (lambda: httpx.AsyncHTTPTransport(retries=0, trust_env=False))
            )()
            self.seen = set()
            self.search_enabled = False

        def deny(self, reason):
            # Closed diagnostic literals only, never arbitrary HTTP error
            # text, header values, protocol bodies or session identifiers.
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
                    or value.get("params", {}).get("arguments") != {"query": query}
                ):
                    self.deny("mcp-unreviewed-tool-or-arguments")
            elif method not in {"GET", "DELETE"}:
                self.deny("mcp-disallowed-http-method")
            if verb in self.seen:
                self.deny("mcp-retry-or-duplicate-fenced")
            self.seen.add(verb)
            response = await self.actual.handle_async_request(request)
            # An unauthenticated endpoint may announce infrastructure cookies.
            # Do not allow httpx's cookie jar to retain or replay them. MCP
            # session protocol headers remain the SDK's responsibility.
            response.headers.pop("set-cookie", None)
            if response.status_code in {429, 403}:
                await response.aclose()
                raise RateLimited("mcp-rate-or-access-limited")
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
                    initialized = await session.initialize()
                    if initialized.protocolVersion != "2025-06-18" or initialized.capabilities.tools is None:
                        raise RuntimeError("mcp-protocol-drift")
                    listed = await session.list_tools()
                    if not manifest_admitted(listed) or changed:
                        raise RuntimeError("mcp-search-contract-not-admitted")
                    if permit() is not True:
                        raise RuntimeError("mcp-review-retired-before-search")
                    transport.search_enabled = True
                    result = await session.call_tool(
                        ALLOWED_NAME, {"query": query}, read_timeout_seconds=timedelta(seconds=15)
                    )
                    transport.search_enabled = False
                    if changed:
                        raise RuntimeError("mcp-manifest-retired-during-search")
                    sources = inspect_result(result)
    return sources


def main():
    logging.disable(logging.CRITICAL)
    try:
        if len(sys.argv) != 3:
            raise RuntimeError("sdk-root-required")
        raw = sys.stdin.buffer.readline(4097)
        if len(raw) > 4096:
            raise RuntimeError("request-bound")
        body = json.loads(raw.decode("utf8"))
        if (
            type(body) is not dict
            or set(body) != {"query"}
            or type(body["query"]) is not str
            or not 8 <= len(body["query"]) <= 240
        ):
            raise RuntimeError("query-contract")
        target = Path(sys.argv[2])
        if not target.is_dir() or any(target.iterdir()):
            raise RuntimeError("fresh-private-target-required")
        handle = extracted_dependencies(Path(sys.argv[1]), target)
        try:
            import importlib.metadata as metadata
            import anyio

            if metadata.version("mcp") != SDK_VERSION:
                raise RuntimeError("sdk-version")

            def permit():
                sys.stdout.buffer.write(b"READY\n")
                sys.stdout.buffer.flush()
                return sys.stdin.buffer.readline(16) == b"ALLOW\n"

            result = anyio.run(search, body["query"], None, permit)
        finally:
            handle.close()
        sys.stdout.buffer.write(canonical({"sources": result}) + b"\n")
        return 0
    except BaseException as error:

        def limited(value):
            return isinstance(value, RateLimited) or (
                isinstance(value, BaseExceptionGroup) and any(limited(v) for v in value.exceptions)
            )

        return 2 if limited(error) else 1


if __name__ == "__main__":
    raise SystemExit(main())
