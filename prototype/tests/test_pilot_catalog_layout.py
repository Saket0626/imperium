"""Verify that the compact lab catalog preserves the actual operation contracts."""

from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest

from imperium.pilot.calendar_plan import NAME, model_capabilities
from imperium.pilot.google import CAPABILITIES

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "ops"))
from catalog_layout import (
    CATALOG_MARKER,
    expand_calendar_reference,
    factor_calendar_reference,
    prompt_with_factored_calendar,
)


class CatalogLayoutTests(unittest.TestCase):
    def test_full_and_scoped_catalogs_round_trip_without_reordering(self):
        full = model_capabilities(CAPABILITIES)[NAME]["catalog_parameters"]
        for count in (1, 2, 4):
            with self.subTest(count=count):
                source = dict(full, anyOf=full["anyOf"][:count])
                frozen = json.dumps(source)
                factored = factor_calendar_reference(source)
                self.assertEqual(json.dumps(expand_calendar_reference(factored)), frozen)
                self.assertEqual(json.dumps(source), frozen)
                if count == 4:
                    self.assertLess(len(json.dumps(factored)), len(frozen))

    def test_prompt_changes_only_calendar_reference(self):
        capabilities = model_capabilities(CAPABILITIES)
        catalog = {
            name: {
                "description": entry["description"],
                "parameters": entry.get("catalog_parameters", entry["parameters"]),
            }
            for name, entry in capabilities.items()
        }
        prefix = "Versioned instructions"
        suffix = "\nDelivery settings"
        compact = prompt_with_factored_calendar(prefix + CATALOG_MARKER + json.dumps(catalog) + suffix)
        observed_prefix, tail = compact.split(CATALOG_MARKER, 1)
        output, end = json.JSONDecoder().raw_decode(tail)
        self.assertEqual(observed_prefix, prefix)
        self.assertEqual(tail[end:], suffix)
        self.assertEqual(
            expand_calendar_reference(output.pop(NAME)["parameters"]), catalog.pop(NAME)["parameters"]
        )
        self.assertEqual(output, catalog)

    def test_different_definitions_and_branch_metadata_fail_closed(self):
        source = model_capabilities(CAPABILITIES)[NAME]["catalog_parameters"]
        different = deepcopy(source)
        different["anyOf"][1]["properties"]["start_time"]["description"] = "Different constraint"
        with self.assertRaisesRegex(ValueError, "different definitions"):
            factor_calendar_reference(different)
        changed = deepcopy(source)
        changed["anyOf"][1]["additionalProperties"] = True
        with self.assertRaisesRegex(ValueError, "unsupported calendar reference"):
            factor_calendar_reference(changed)
