"""Shared raw-truth read extraction for the information-layer checks."""
from __future__ import annotations

import ast
import re


DIAGNOSTIC_ALLOW_MARKER = "diagnostic-truth-read"
_DIAGNOSTIC_ALLOW_PATTERN = re.compile(
    rf"(?<![\w-]){re.escape(DIAGNOSTIC_ALLOW_MARKER)}(?![\w-])"
)


def raw_truth_read_lines(source: str) -> list[int]:
    """Find truth attributes/getattr reads, exempting only marked source lines."""
    tree = ast.parse(source)
    source_lines = source.splitlines()
    flagged: set[int] = set()
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Attribute)
            and isinstance(node.value, ast.Name)
            and node.value.id == "truth"
        ):
            flagged.add(node.lineno)
        elif (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "getattr"
            and node.args
            and isinstance(node.args[0], ast.Name)
            and node.args[0].id == "truth"
        ):
            flagged.add(node.lineno)
    return sorted(
        lineno for lineno in flagged
        if not _DIAGNOSTIC_ALLOW_PATTERN.search(source_lines[lineno - 1])
    )
