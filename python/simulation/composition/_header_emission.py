"""Deterministic C++ raw-string framing for Runtime's generated value headers.

This is text framing, not an identity encoder. Callers select the retained
payload representation and historical chunk size. A delimiter collision
changes only the C++ literal's framing, never the reconstructed payload.
"""

from __future__ import annotations

import re


def cpp_raw_string_chunks(
  payload: str,
  *,
  chunk_size: int,
  delimiter: str,
  trailing_comma: bool = False,
) -> tuple[str, ...]:
  """Emit indented raw literal rows, selecting safe delimiters per chunk.

  The stem is restricted to a portable subset of the C++ d-char alphabet.
  Raw strings permit at most sixteen delimiter characters. Keep the selected
  stem when possible for exact historical output, and append a deterministic
  collision suffix only when needed.
  """
  if type(chunk_size) is not int or chunk_size <= 0:
    raise ValueError("chunk_size must be a positive integer")
  if not re.fullmatch(r"[A-Za-z0-9_]{1,16}", delimiter):
    raise ValueError("delimiter must be 1–16 ASCII letters, digits or underscores")
  chunks = tuple(payload[offset:offset + chunk_size] for offset in range(0, len(payload), chunk_size)) or ("",)
  rows = []
  for chunk in chunks:
    selected = delimiter
    attempt = 0
    while f'){selected}"' in chunk:
      attempt += 1
      suffix = f"_{attempt}"
      selected = delimiter[:16 - len(suffix)] + suffix
    comma = "," if trailing_comma else ""
    rows.append(f'    R"{selected}({chunk}){selected}"{comma}')
  return tuple(rows)
