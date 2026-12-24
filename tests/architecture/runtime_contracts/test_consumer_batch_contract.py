"""Stdlib-only, reusable numeric buffer validation independent of Native."""

from dataclasses import replace

import pytest

from echelon_forge_sdk.contracts.consumer_batch import NumericColumn, OwnedFloat64Rows


def test_independent_owned_cpu_shape_layout_and_missing_cells():
    columns = (NumericColumn("distance", "m"), NumericColumn("duration", "s"))
    batch = OwnedFloat64Rows.from_rows(columns, ((0.0, None), (-2.5, 1.0), (None, None)))
    assert batch.shape == (3, 2)
    assert batch.dtype == "<f8" and batch.layout == "row_major"
    assert type(batch.data) is bytes and type(batch.validity) is bytes
    assert batch.validity == b"\1\0\1\1\0\0"
    assert batch.row_values(0) == (0.0, None)
    assert batch.row_values(1) == (-2.5, 1.0)
    assert batch.row_values(2) == (None, None)
    assert OwnedFloat64Rows.from_rows(columns, ()).shape == (0, 2)
    for wrong in (-1, 3, True, 0.0):
        with pytest.raises(IndexError):
            batch.row_values(wrong)


def test_malformed_data_and_shape_are_not_interpreted_as_values():
    col = NumericColumn("x", "m")
    batch = OwnedFloat64Rows.from_rows((col,), ((None,),))
    for changes in (
        {"data": b"\1" * 8}, {"validity": b"\2"}, {"validity": b""},
        {"data": bytearray(8)}, {"row_count": True}, {"row_count": 4097},
        {"columns": (col, col)}, {"columns": (col,) * 65},
    ):
        with pytest.raises(ValueError):
            replace(batch, **changes)
    for bad in (float("nan"), float("inf"), 1, True, "1"):
        with pytest.raises(ValueError):
            OwnedFloat64Rows.from_rows((col,), ((bad,),))
    with pytest.raises(ValueError):
        OwnedFloat64Rows.from_rows((col,), ((1.0, 2.0),))
