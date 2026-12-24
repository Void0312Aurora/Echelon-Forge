"""Stdlib-only, reusable numeric buffer validation independent of Native."""

from dataclasses import replace

import pytest

from echelon_forge_sdk.contracts.consumer_batch import NumericColumn, OwnedFloat64Rows


def test_independent_owned_cpu_shape_layout_and_missing_cells():
    columns = (NumericColumn("distance", "m"), NumericColumn("duration", "s"))
    batch = OwnedFloat64Rows.from_rows(columns, ((0.0, None), (-2.5, 1.0), (None, None)))
    assert batch.shape == (3, 2)
    assert batch.dtype == "<f8" and batch.layout == "row_major"
    assert batch.strides_bytes == (16, 8) and batch.validity_strides_bytes == (2, 1)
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


def test_detached_binary_buffer_independent_pin_exact_header_and_payload():
    import hashlib
    import struct

    from echelon_forge_sdk.composition.declarations import ContentPin
    from echelon_forge_sdk.contracts.consumer_batch import encode_owned_float64_rows, read_owned_float64_rows
    from echelon_forge_sdk.contracts.consumer_bytes import PinnedByteSelection

    def pin(raw):
        return PinnedByteSelection(ContentPin("raw-file-sha256.v1", hashlib.sha256(raw).hexdigest()), len(raw))

    columns = (NumericColumn("distance", "m", "local-frame"), NumericColumn("duration", "s"))
    buffer = OwnedFloat64Rows.from_rows(columns, ((2.5, None), (0.0, 1.25)))
    raw = encode_owned_float64_rows(buffer)
    selection = pin(raw)
    assert read_owned_float64_rows(raw, selection=selection) == buffer
    length, = struct.unpack_from("<I", raw, 4)
    assert raw[:4] == b"EFBR"
    assert raw[8 + length:] == buffer.data + buffer.validity
    for bad in (raw[:-1], raw + b"\0", b"Z" + raw[1:], raw[:-1] + b"\2"):
        with pytest.raises(ValueError):
            read_owned_float64_rows(bad, selection=selection)
        with pytest.raises(ValueError):
            read_owned_float64_rows(bad, selection=pin(bad))
    header = raw[8:8 + length]
    for bad_header in (
        header.replace(b'"shape":[2,2]', b'"shape":[true,2]'),
        header.replace(b'"dtype":"<f8"', b'"dtype":">f8"'),
        header.replace(b'"shape":[2,2]', b'"shape":[2,2],"shape":[2,2]'),
        b" " + header,
    ):
        bad = raw[:4] + struct.pack("<I", len(bad_header)) + bad_header + raw[8 + length:]
        with pytest.raises(ValueError):
            read_owned_float64_rows(bad, selection=pin(bad))
