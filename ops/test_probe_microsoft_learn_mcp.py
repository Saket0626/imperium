"""Offline closed manifest and public-source projection checks."""

from copy import deepcopy
import json
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import probe_microsoft_learn_mcp as probe


class Tool:
    def __init__(self, name, schema=None, annotations=None):
        self.name = name
        self.inputSchema = schema or {
            "type": "object",
            "properties": {"query": {"type": "string"}},
            "required": ["query"],
        }
        self.description = "Untrusted remote description; never retained or executed."
        self.annotations = annotations or {}

    def model_dump(self, **_):
        return {
            "name": self.name,
            "inputSchema": self.inputSchema,
            "description": self.description,
            "annotations": self.annotations,
        }


class LearnProbeTests(unittest.TestCase):
    def test_optional_query_is_admitted_only_for_exact_observed_readonly_schema(self):
        schema = {"type": "object", "properties": {"query": {"type": "string"}}}
        hints = {"readOnlyHint": True, "destructiveHint": False}

        def selection(shape, annotations):
            return probe.sanitize_manifest(
                SimpleNamespace(nextCursor=None, tools=[Tool(probe.ALLOWED_NAME, shape, annotations)])
            )[1]

        self.assertFalse(selection(schema, hints)["contract_admitted"])
        with patch.object(probe, "OBSERVED_OPTIONAL_QUERY_SCHEMA", probe.digest(schema)):
            result = selection(schema, hints)
            self.assertTrue(result["contract_admitted"])
            self.assertEqual(result["admission"], "pinned-observed-optional-query")
            self.assertFalse(result["query_required"])
            self.assertFalse(selection(schema, {})["contract_admitted"])
            self.assertFalse(selection(schema, {**hints, "destructiveHint": True})["contract_admitted"])
            changed = deepcopy(schema)
            changed["properties"]["other"] = {"type": "string"}
            self.assertFalse(selection(changed, hints)["contract_admitted"])
            changed = deepcopy(schema)
            changed["description"] = "changed after discovery"
            self.assertFalse(selection(changed, hints)["contract_admitted"])

    def test_dynamic_search_only_exact_observed_schema(self):
        search = Tool(probe.ALLOWED_NAME)
        rows, selected = probe.sanitize_manifest(
            SimpleNamespace(
                nextCursor=None,
                tools=[Tool("microsoft_code_sample_search"), search, Tool("microsoft_docs_fetch")],
            )
        )
        self.assertEqual(len(rows), 3)
        self.assertTrue(selected["contract_admitted"])
        self.assertEqual(selected["input_schema_sha256"], probe.digest(search.inputSchema))
        self.assertNotIn(search.description, json.dumps(rows))
        changed = deepcopy(search.inputSchema)
        changed["properties"]["other"] = {"type": "string"}
        _, selected = probe.sanitize_manifest(
            SimpleNamespace(nextCursor=None, tools=[Tool(probe.ALLOWED_NAME, changed)])
        )
        self.assertFalse(selected["contract_admitted"])
        _, selected = probe.sanitize_manifest(
            SimpleNamespace(
                nextCursor=None, tools=[Tool(probe.ALLOWED_NAME, annotations={"readOnlyHint": False})]
            )
        )
        self.assertFalse(selected["contract_admitted"])
        with self.assertRaises(RuntimeError):
            probe.sanitize_manifest(SimpleNamespace(nextCursor="next", tools=[search]))

    def test_only_public_source_metadata_and_hash_retained(self):
        url = "https://learn.microsoft.com/en-us/dotnet/standard/garbage-collection/fundamentals"
        text = json.dumps(
            [
                {
                    "title": "Fundamentals of garbage collection",
                    "contentUrl": url,
                    "content": "A synthetic description, not retained.",
                },
                {"url": "https://malicious.example/path", "title": "bad"},
            ]
        )
        result = SimpleNamespace(
            isError=False, content=[SimpleNamespace(type="text", text=text)], structuredContent=None
        )
        inspected = probe.inspect_result(result)
        self.assertEqual(inspected["sources"], [{"url": url, "title": "Fundamentals of garbage collection"}])
        self.assertFalse(inspected["raw_content_retained"])
        self.assertNotIn("synthetic description", json.dumps(inspected))
        self.assertFalse(probe.safe_source("https://learn.microsoft.com.evil.example/en-us/foo"))
        self.assertFalse(probe.safe_source("https://someone@learn.microsoft.com/en-us/foo"))
        result.content = [SimpleNamespace(type="text", text="x" * (probe.MAX_RESPONSE + 1))]
        with self.assertRaises(RuntimeError):
            probe.inspect_result(result)


if __name__ == "__main__":
    unittest.main()
