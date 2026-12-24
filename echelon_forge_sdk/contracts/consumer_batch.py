"""Detached typed CPU batch observation contracts, with explicit cell validity.

No buffer is a live owner view, simulation clock barrier, device allocation,
training capability or execution grant. Generic numeric rows are independent
of the concrete observation source and do not require NumPy.
"""

from __future__ import annotations

import json
import math
import struct
from dataclasses import dataclass
from typing import ClassVar

from echelon_forge_sdk.composition.identity import canonical_v2_bytes, reject_duplicate_json_pairs, require_unicode_scalar

from .consumer_bytes import PinnedByteSelection
from .consumer_capabilities import ConsumerCapabilityFamily
from .consumer_host import ConsumerRefusalReason, ConsumerServiceSelection
from .consumer_publication import (
    ROOM_TEMPERATURE_PUBLICATION_SERVICE, PublicationSource, RoomTemperaturePublication,
)

MAX_BATCH_ROWS = 4096
MAX_BATCH_COLUMNS = 64
MAX_COLUMN_TEXT_BYTES = 256
MAX_BATCH_HEADER_BYTES = 327680
BATCH_BUFFER_PROFILE = "ef.consumer.owned_float64_rows.v1"
_BATCH_BUFFER_MAGIC = b"EFBR"
MAX_BATCH_BUFFER_BYTES = 8 + MAX_BATCH_HEADER_BYTES + MAX_BATCH_ROWS * MAX_BATCH_COLUMNS * 9

ROOM_TEMPERATURE_BATCH_SERVICE = ConsumerServiceSelection(
    ConsumerCapabilityFamily.BATCH_LEARNING,
    "ef.runtime.ordinary_room_temperature.selected_batch",
    "1",
)


@dataclass(frozen=True)
class NumericColumn:
    """A single ordered field and its explicit unit."""

    field_ref: str
    unit: str
    frame: str | None = None

    def __post_init__(self) -> None:
        if any(type(value) is not str or not value.strip() for value in (self.field_ref, self.unit)):
            raise ValueError("numeric columns require exact field and unit strings")
        if self.frame is not None and (type(self.frame) is not str or not self.frame.strip()):
            raise ValueError("numeric frame must be an exact nonempty string or absent")
        for value in (self.field_ref, self.unit) + ((self.frame,) if self.frame is not None else ()):
            require_unicode_scalar(value, "numeric column")
            if len(value.encode("utf-8")) > MAX_COLUMN_TEXT_BYTES:
                raise ValueError("numeric column text exceeds bound")


@dataclass(frozen=True)
class OwnedFloat64Rows:
    """Immutable bounded row-major IEEE 754 binary64 little-endian CPU buffer.

    One validity byte per cell (0 invalid, 1 valid). Invalid cells must use
    canonical positive zero padding, never interpreted as a measured zero.
    Valid cells must be finite. All storage is detached and owned by Python.
    """

    columns: tuple[NumericColumn, ...]
    row_count: int
    data: bytes
    validity: bytes

    dtype: ClassVar[str] = "<f8"
    layout: ClassVar[str] = "row_major"

    def __post_init__(self) -> None:
        if (type(self.columns) is not tuple or not 1 <= len(self.columns) <= MAX_BATCH_COLUMNS
                or any(type(column) is not NumericColumn for column in self.columns)):
            raise ValueError("expected bounded exact numeric columns")
        if len({column.field_ref for column in self.columns}) != len(self.columns):
            raise ValueError("duplicate numeric column")
        if type(self.row_count) is not int or not 0 <= self.row_count <= MAX_BATCH_ROWS:
            raise ValueError("expected bounded batch row count")
        cells = self.row_count * len(self.columns)
        if (type(self.data) is not bytes or len(self.data) != 8 * cells
                or type(self.validity) is not bytes or len(self.validity) != cells):
            raise ValueError("batch bytes or validity length mismatch")
        for index, valid in enumerate(self.validity):
            if valid == 0:
                if self.data[index * 8:(index + 1) * 8] != b"\0" * 8:
                    raise ValueError("invalid cell must use canonical padding")
            elif valid != 1 or not math.isfinite(struct.unpack_from("<d", self.data, index * 8)[0]):
                raise ValueError("invalid mask or non-finite valid cell")

    @classmethod
    def from_rows(cls, columns: tuple[NumericColumn, ...],
                  rows: tuple[tuple[float | None, ...], ...]) -> OwnedFloat64Rows:
        if type(rows) is not tuple or len(rows) > MAX_BATCH_ROWS:
            raise ValueError("expected bounded tuple of rows")
        if type(columns) is not tuple or not 1 <= len(columns) <= MAX_BATCH_COLUMNS:
            raise ValueError("expected bounded tuple of columns")
        data = bytearray()
        validity = bytearray()
        for row in rows:
            if type(row) is not tuple or len(row) != len(columns):
                raise ValueError("batch row width mismatch")
            for cell in row:
                if cell is None:
                    data.extend(b"\0" * 8)
                    validity.append(0)
                elif type(cell) is float and math.isfinite(cell):
                    data.extend(struct.pack("<d", cell))
                    validity.append(1)
                else:
                    raise ValueError("expected finite float or absent cell")
        return cls(columns, len(rows), bytes(data), bytes(validity))

    @property
    def shape(self) -> tuple[int, int]:
        return (self.row_count, len(self.columns))

    @property
    def strides_bytes(self) -> tuple[int, int]:
        return (len(self.columns) * 8, 8)

    @property
    def validity_strides_bytes(self) -> tuple[int, int]:
        return (len(self.columns), 1)

    def row_values(self, index: int) -> tuple[float | None, ...]:
        if type(index) is not int or not 0 <= index < self.row_count:
            raise IndexError("batch row out of bounds")
        start = index * len(self.columns)
        return tuple(
            struct.unpack_from("<d", self.data, cell * 8)[0] if self.validity[cell] else None
            for cell in range(start, start + len(self.columns))
        )


def encode_owned_float64_rows(rows: OwnedFloat64Rows) -> bytes:
    """Exact passive data-plane format for a detached CPU numeric buffer.

    Four magic bytes, a uint32 little-endian canonical JSON header length,
    the canonical header, then the row-major numeric bytes followed by the
    validity bytes. No padding offsets need guessing. The format does not
    encode owner source identities or prove any publication provenance.
    """
    if type(rows) is not OwnedFloat64Rows:
        raise TypeError("expected an exact owned buffer")
    header = canonical_v2_bytes({
        "profile": BATCH_BUFFER_PROFILE, "dtype": rows.dtype, "layout": rows.layout,
        "shape": list(rows.shape),
        "columns": [{"field_ref": column.field_ref, "unit": column.unit, "frame": column.frame} for column in rows.columns],
    })
    if not 0 < len(header) <= MAX_BATCH_HEADER_BYTES:
        raise ValueError("numeric batch descriptor exceeds bound")
    return _BATCH_BUFFER_MAGIC + struct.pack("<I", len(header)) + header + rows.data + rows.validity


def read_owned_float64_rows(data: bytes, *, selection: PinnedByteSelection) -> OwnedFloat64Rows:
    """Read independently pinned exact CPU buffer bytes; no Native required."""
    if (type(selection) is not PinnedByteSelection
            or not 8 < selection.size_bytes <= MAX_BATCH_BUFFER_BYTES):
        raise ValueError("expected independently pinned bounded numeric buffer")
    if not selection.matches(data):
        raise ValueError("numeric buffer does not match independent selection")
    if data[:4] != _BATCH_BUFFER_MAGIC:
        raise ValueError("unsupported numeric buffer magic")
    header_size, = struct.unpack_from("<I", data, 4)
    if not 0 < header_size <= MAX_BATCH_HEADER_BYTES or 8 + header_size > len(data):
        raise ValueError("numeric batch descriptor length mismatch")
    header_bytes = data[8:8 + header_size]
    try:
        header = json.loads(header_bytes.decode("utf-8"), object_pairs_hook=reject_duplicate_json_pairs)
        if (type(header) is not dict or set(header) != {"profile", "dtype", "layout", "shape", "columns"}
                or header["profile"] != BATCH_BUFFER_PROFILE
                or header["dtype"] != OwnedFloat64Rows.dtype or header["layout"] != OwnedFloat64Rows.layout):
            raise ValueError("unsupported numeric buffer descriptor")
        if canonical_v2_bytes(header) != header_bytes:
            raise ValueError("numeric buffer descriptor is not canonical")
        shape, columns = header["shape"], header["columns"]
        if (type(shape) is not list or len(shape) != 2 or any(type(value) is not int for value in shape)
                or not 0 <= shape[0] <= MAX_BATCH_ROWS or not 1 <= shape[1] <= MAX_BATCH_COLUMNS
                or type(columns) is not list or len(columns) != shape[1]):
            raise ValueError("invalid numeric batch shape")
        descriptors = []
        for column in columns:
            if type(column) is not dict or set(column) != {"field_ref", "unit", "frame"}:
                raise ValueError("invalid numeric column descriptor")
            descriptors.append(NumericColumn(column["field_ref"], column["unit"], column["frame"]))
        cells = shape[0] * shape[1]
        start = 8 + header_size
        end = start + 8 * cells
        if len(data) != end + cells:
            raise ValueError("numeric batch payload length mismatch")
        return OwnedFloat64Rows(tuple(descriptors), shape[0], data[start:end], data[end:])
    except (UnicodeError, RecursionError, TypeError) as error:
        raise ValueError("invalid numeric buffer descriptor") from error


ROOM_TEMPERATURE_BATCH_COLUMNS = (
    NumericColumn("temperature_kelvin", "K"),
    NumericColumn("source_publication_interval_seconds", "s"),
)


@dataclass(frozen=True)
class RoomTemperatureBatchMember:
    """Exact preselected source and mutually exclusive publication/refusal."""

    source: PublicationSource
    publication: RoomTemperaturePublication | None
    refusal: ConsumerRefusalReason | None

    def __post_init__(self) -> None:
        if (type(self.source) is not PublicationSource
                or self.source.selection != ROOM_TEMPERATURE_PUBLICATION_SERVICE
                or self.source.identity.kind != "runtime_entity_ref"):
            raise TypeError("expected exact room publication source")
        if self.publication is None:
            if self.refusal is not ConsumerRefusalReason.OWNER_REFUSED:
                raise ValueError("missing actual selected owner refusal")
        elif (type(self.publication) is not RoomTemperaturePublication or self.refusal is not None
              or self.publication.position.cursor.source != self.source):
            raise ValueError("publication/refusal or source mismatch")


@dataclass(frozen=True)
class RoomTemperatureBatchReading:
    """Ordered, individually current selected publications, not a global barrier."""

    members: tuple[RoomTemperatureBatchMember, ...]
    values: OwnedFloat64Rows

    def __post_init__(self) -> None:
        if (type(self.members) is not tuple or not 1 <= len(self.members) <= MAX_BATCH_ROWS
                or any(type(member) is not RoomTemperatureBatchMember for member in self.members)):
            raise ValueError("expected bounded ordered members")
        if len({member.source for member in self.members}) != len(self.members):
            raise ValueError("duplicate member source")
        if (type(self.values) is not OwnedFloat64Rows or self.values.columns != ROOM_TEMPERATURE_BATCH_COLUMNS
                or self.values.row_count != len(self.members)):
            raise ValueError("batch schema or member count mismatch")
        expected_rows = tuple(
            (member.publication.temperature_kelvin, member.publication.source_publication_interval_seconds)
            if member.publication is not None else (None, None) for member in self.members
        )
        if self.values != OwnedFloat64Rows.from_rows(ROOM_TEMPERATURE_BATCH_COLUMNS, expected_rows):
            raise ValueError("batch buffer does not match exact member publication bytes")

