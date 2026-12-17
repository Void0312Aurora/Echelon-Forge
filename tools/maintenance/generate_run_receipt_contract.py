"""Render the checked-in RunReceipt schema from its Runtime declarations."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from python.runtime_contracts.run_receipt_specifications import run_receipt_schema

ROOT = Path(__file__).resolve().parents[2]
OUTPUT = Path("src/runtime/contracts/ledger/run_receipt.v1.schema.json")


def _pairs(value: dict[str, Any]) -> str:
    return json.dumps(value, ensure_ascii=False)[1:-1]


def _group(value: dict[str, Any], widths: tuple[int, ...]) -> list[str]:
    """Retain the historical compact grouping of the existing v1 schema."""
    items = list(value.items())
    groups = []
    start = 0
    for width in widths:
        groups.append(_pairs(dict(items[start:start + width])))
        start += width
    if start < len(items):
        groups.append(_pairs(dict(items[start:])))
    return groups


def render_schema() -> str:
    """Render exact historical schema formatting from normative fields."""
    schema = run_receipt_schema()
    envelope = schema["properties"]
    payload = envelope["payload"]
    lines = ["{"]
    lines.extend("  " + _pairs({name: value}) + ","
                 for name, value in schema.items() if name not in {"properties", "$defs"})
    lines.append('  "properties": {')
    lines.extend("    " + _pairs({name: value}) + ","
                 for name, value in envelope.items() if name != "payload")
    lines += ['    "payload": {',
              "      " + _pairs({name: payload[name] for name in ("type", "additionalProperties")}) + ",",
              "      " + _pairs({"required": payload["required"]}) + ",",
              "      " + _pairs({"allOf": payload["allOf"]}) + ",",
              '      "properties": {']
    groups = _group(payload["properties"], (5, 5, 10))
    lines += ["        " + row + ("," if i != len(groups) - 1 else "")
              for i, row in enumerate(groups)]
    lines += ['      }', '    }', '  },', '  "$defs": {']
    defs = schema["$defs"]
    groups = _group(defs, (6,) + (1,) * (len(defs) - 6))
    lines += [("    " + row + ("," if i != len(groups) - 1 else ""))
              for i, row in enumerate(groups)]
    lines += ["  }", "}", ""]
    return "\n".join(lines)


if __name__ == "__main__":
    raise SystemExit(
        "Standalone renderer retired. Use python -m tools.maintenance.runtime_composition_artifacts generate or check."
    )
