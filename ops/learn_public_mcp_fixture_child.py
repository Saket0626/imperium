"""Disposable SDK child for test harnesses only: actual pinned SDK, no network."""

import importlib.util
import json
from pathlib import Path
import sys

module = Path(__file__).resolve().parents[1] / "prototype/imperium/pilot/learn_public_mcp_worker.py"
spec = importlib.util.spec_from_file_location("learn_worker_fixture", module)
worker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(worker)


def main():
    query = json.loads(sys.stdin.buffer.readline(4097))["query"]
    handle = worker.extracted_dependencies(Path(sys.argv[1]), Path(sys.argv[2]))
    try:
        import anyio
        import httpx

        schema = {"type": "object", "properties": {"query": {"type": "string"}}}
        worker.OBSERVED_SCHEMA = worker.digest(schema)
        verbs = []

        async def mock(request):
            assert str(request.url) == worker.ENDPOINT
            assert not any(
                key in request.headers for key in ["Authorization", "Cookie", "Proxy-Authorization"]
            )
            value = json.loads(await request.aread())
            verb = value["method"]
            verbs.append(verb)
            if verb == "initialize":
                result = {
                    "protocolVersion": "2025-06-18",
                    "capabilities": {"tools": {"listChanged": True}},
                    "serverInfo": {"name": "fixture", "version": "1"},
                }
            elif verb == "notifications/initialized":
                return httpx.Response(202)
            elif verb == "tools/list":
                result = {
                    "tools": [
                        {
                            "name": worker.ALLOWED_NAME,
                            "inputSchema": schema,
                            "annotations": {"readOnlyHint": True, "destructiveHint": False},
                        }
                    ]
                }
            elif verb == "tools/call":
                assert value["params"] == {"name": worker.ALLOWED_NAME, "arguments": {"query": query}}
                result = {
                    "content": [
                        {
                            "type": "text",
                            "text": json.dumps(
                                [
                                    {
                                        "title": "Synthetic <i>documentation</i>",
                                        "url": "https://learn.microsoft.com/dotnet/standard/garbage-collection/fundamentals#generations",
                                        "content": "Unrequested raw body",
                                    },
                                    {"title": "Untrusted", "url": "https://wrong.invalid/no"},
                                ]
                            ),
                        }
                    ],
                    "isError": False,
                }
            else:
                raise AssertionError("unexpected verb")
            return httpx.Response(
                200,
                json={"jsonrpc": "2.0", "id": value["id"], "result": result},
                headers={"Set-Cookie": "anonymous=fixture; Path=/; Secure"},
            )

        def permit():
            sys.stdout.buffer.write(b"READY\n")
            sys.stdout.buffer.flush()
            return sys.stdin.buffer.readline(16) == b"ALLOW\n"

        result = anyio.run(worker.search, query, lambda: httpx.MockTransport(mock), permit)
        assert verbs == ["initialize", "notifications/initialized", "tools/list", "tools/call"]
        sys.stdout.buffer.write(worker.canonical({"sources": result}) + b"\n")
        return 0
    finally:
        handle.close()


if __name__ == "__main__":
    raise SystemExit(main())
