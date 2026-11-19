"""Experimental prompt-only Calendar layout for the local planner benchmark."""

from copy import deepcopy
import json


CATALOG_MARKER = "\nAvailable capabilities: "
LAYOUT_INSTRUCTION = " Choose operation, include its required fields, and use only its listed fields from the shared definitions."


def expand_calendar_reference(reference):
    """Recover the original branch order and field order from a factored reference."""
    branches = []
    for operation, variant in reference["select_operation"].items():
        properties = {
            "operation": {"type": "string", "const": operation, "description": variant["description"]}
        }
        properties.update({name: reference["fields"][name] for name in variant["fields"]})
        branches.append(
            {
                "type": reference["type"],
                "properties": properties,
                "required": variant["required"],
                "additionalProperties": reference["additionalProperties"],
            }
        )
    return {"anyOf": branches, "$defs": reference["$defs"]}


def factor_calendar_reference(schema):
    """Share literal duplicates without weakening any branch of the reference."""
    fields: dict[str, dict] = {}
    variants = {}
    for branch in schema["anyOf"]:
        properties = branch["properties"]
        operation = properties["operation"]
        name = operation["const"]
        if name in variants:
            raise ValueError("duplicate calendar operation")
        keys = []
        for key, definition in properties.items():
            if key == "operation":
                continue
            if fields.setdefault(key, definition) != definition:
                raise ValueError("different definitions for the same calendar field")
            keys.append(key)
        variants[name] = {
            "description": operation["description"],
            "fields": keys,
            "required": branch["required"],
        }
    reference = {
        "type": "object",
        "additionalProperties": False,
        "fields": fields,
        "select_operation": variants,
        "$defs": schema["$defs"],
    }
    if json.dumps(expand_calendar_reference(reference), allow_nan=False) != json.dumps(
        schema, allow_nan=False
    ):
        raise ValueError("unsupported calendar reference shape or order")
    return deepcopy(reference)


def prompt_with_factored_calendar(content):
    """Change only the trusted catalog text of a benchmark request."""
    prefix, suffix = content.split(CATALOG_MARKER, 1)
    catalog, end = json.JSONDecoder().raw_decode(suffix)
    calendar = catalog["calendar.plan"]
    calendar["parameters"] = factor_calendar_reference(calendar["parameters"])
    calendar["description"] += LAYOUT_INSTRUCTION
    rendered = json.dumps(catalog, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    return prefix + CATALOG_MARKER + rendered + suffix[end:]
