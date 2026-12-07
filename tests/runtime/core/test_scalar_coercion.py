"""Behavior of the dependency-free scalar conversion owner."""

import pytest

from python.coercion import coerce_nonnegative_int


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
