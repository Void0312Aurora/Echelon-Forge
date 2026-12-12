"""Shared JSON and CSV config/artifact file I/O helpers for repository tools."""

from __future__ import annotations

import csv
import json
import os
from collections.abc import Callable, Mapping, Sequence
from typing import Any


def load_json_config(path: str | os.PathLike[str]) -> dict[str, Any]:
    """Load a JSON object configuration file, failing closed on non-dict roots."""

    config_path = os.fspath(path)
    with open(config_path, "r", encoding="utf-8") as handle:
        data = json.load(handle)
    if not isinstance(data, dict):
        raise TypeError(f"expected dict JSON at {config_path!r}")
    return data


def write_json_output(
    path: str | os.PathLike[str],
    payload: dict[str, Any],
    *,
    indent: int = 2,
    sort_keys: bool = False,
    ensure_ascii: bool = True,
    allow_nan: bool = True,
    skip_empty_path: bool = True,
    transform: Callable[[Any], Any] | None = None,
) -> None:
    """Write a JSON report/artifact with parent-directory creation."""

    if skip_empty_path and not path:
        return
    out_path = os.path.abspath(os.fspath(path))
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    data: Any = transform(payload) if transform is not None else payload
    with open(out_path, "w", encoding="utf-8") as handle:
        json.dump(
            data,
            handle,
            indent=indent,
            sort_keys=sort_keys,
            ensure_ascii=ensure_ascii,
            allow_nan=allow_nan,
        )
        handle.write("\n")


def write_csv_rows(
    path: str | os.PathLike[str],
    rows: Sequence[Mapping[str, Any]],
) -> None:
    """Write row mappings to CSV using first-seen union column order.

    Empty row sequences are a no-op so callers only materialize CSV artifacts
    when rows were recorded.
    """

    if not rows:
        return
    out_path = os.path.abspath(os.fspath(path))
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    fieldnames: list[str] = []
    seen: set[str] = set()
    for row in rows:
        for key in row.keys():
            if key not in seen:
                seen.add(key)
                fieldnames.append(key)
    with open(out_path, "w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


__all__ = [
    "load_json_config",
    "write_csv_rows",
    "write_json_output",
]
