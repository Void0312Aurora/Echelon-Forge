"""Behavior of dependency-free scalar and timing conversions."""

import pytest

from python.coercion import coerce_nonnegative_int
from python.tasking_contracts.common.timing_utils import coerce_timing_dict


@pytest.mark.parametrize(
  ("value", "expected"),
  [(5, 5), ("7", 7), (3.9, 3), (True, 1), (False, 0), (0, 0),
   (-1, 0), (-7.5, 0), (None, 0), ("garbage", 0), (float("nan"), 0),
   (float("inf"), 0), ([], 0), ({}, 0)],
)
def test_coercion(value, expected) -> None:
  assert coerce_nonnegative_int(value) == expected


def test_explicit_default() -> None:
  assert coerce_nonnegative_int(-1, default=9) == 9
  assert coerce_nonnegative_int("garbage", default=4) == 4
  assert coerce_nonnegative_int(11, default=4) == 11


@pytest.mark.parametrize("error", [RuntimeError, AttributeError])
def test_unexpected_conversion_failure_propagates(error) -> None:
  class BrokenConversion:
    def __int__(self):
      raise error("conversion implementation failed")

  with pytest.raises(error, match="conversion implementation failed"):
    coerce_nonnegative_int(BrokenConversion())


def test_timing_conversion_keeps_convertible_entries() -> None:
  assert coerce_timing_dict(None) == {}
  raw = {1: "2.5", "bad": "not numeric", "none": None, "huge": 10**1000, "zero": 0}
  assert coerce_timing_dict(raw) == {"1": 2.5, "zero": 0.0}


def test_timing_conversion_exposes_unexpected_value_failure() -> None:
  class BrokenConversion:
    def __float__(self):
      raise RuntimeError("conversion implementation failed")

  with pytest.raises(RuntimeError, match="conversion implementation failed"):
    coerce_timing_dict({"time": BrokenConversion()})


def test_timing_conversion_exposes_key_format_failure() -> None:
  class BrokenKey:
    def __str__(self):
      raise ValueError("key formatting failed")

  with pytest.raises(ValueError, match="key formatting failed"):
    coerce_timing_dict({BrokenKey(): 1.0})
