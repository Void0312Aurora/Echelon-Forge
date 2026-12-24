"""Selected, local, synchronous read-attempt access.

These are observations of one opted-in embedded Host route, not the
admission/progress/result of an authoritative Runtime operation. There is no
durable status, async dispatch, authenticated lease or wire encoding here.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Generic, Protocol, TypeVar, runtime_checkable
from uuid import UUID

from .consumer_host import ConsumerRefusalReason, ConsumerServiceSelection, SelectedReadService


def validate_read_attempt_label(label: object) -> None:
    """Bound the exact local key/correlation spelling without normalization."""
    if type(label) is not str or not label.strip() or len(label) > 128:
        raise ValueError("read attempt labels require nonblank text of at most 128 characters")


@dataclass(frozen=True)
class LocalReadAttemptRef:
    """A session-local reference to a parameterless read of one exact selection.

    The Host issues a fresh local session scope; the caller supplies an exact
    idempotency key. This reference is neither a RuntimeRequestRef, owner
    admission, identity/validity proof nor transferable access credential.
    """

    session_scope: UUID
    selection: ConsumerServiceSelection
    idempotency_key: str

    def __post_init__(self) -> None:
        if type(self.session_scope) is not UUID or type(self.selection) is not ConsumerServiceSelection:
            raise TypeError("read attempt requires exact local scope and service selection")
        validate_read_attempt_label(self.idempotency_key)


class LocalReadAttemptState(str, Enum):
    """Local request/bookkeeping observations, not owner commit classifications."""

    PREPARED = "prepared"
    INVOKING = "invoking"
    READ_RETURNED = "read_returned"
    READ_REFUSED = "read_refused"
    CANCELLED_BEFORE_READ = "cancelled_before_read"
    INDETERMINATE = "indeterminate"
    NOT_RETAINED = "not_retained"


_ReadingT = TypeVar("_ReadingT", covariant=True)


@dataclass(frozen=True)
class LocalReadAttemptStatus(Generic[_ReadingT]):
    """Historical result/refusal of the selected read attempt, not live truth.

    A successful read may itself return None; only state distinguishes that
    from an attempt with no observed reading. A retained correlation is the
    first caller label, not the namespace key or an outcome identity.
    """

    reference: LocalReadAttemptRef
    state: LocalReadAttemptState
    correlation: str | None
    reading: _ReadingT | None = None
    refusal_reason: ConsumerRefusalReason | None = None
    refusal_diagnostic: str = ""

    def __post_init__(self) -> None:
        if type(self.reference) is not LocalReadAttemptRef or type(self.state) is not LocalReadAttemptState:
            raise TypeError("read attempt status requires exact reference and state")
        if self.state is LocalReadAttemptState.NOT_RETAINED:
            if self.correlation is not None:
                raise ValueError("unretained attempt has no known correlation")
        else:
            validate_read_attempt_label(self.correlation)
        if self.state is not LocalReadAttemptState.READ_RETURNED and self.reading is not None:
            raise ValueError("only a returned read supplies a reading")
        if type(self.refusal_diagnostic) is not str:
            raise TypeError("local refusal diagnostic requires text")
        if self.state is LocalReadAttemptState.READ_REFUSED:
            if type(self.refusal_reason) is not ConsumerRefusalReason:
                raise ValueError("refused read requires a refusal reason")
        elif self.refusal_reason is not None or self.refusal_diagnostic != "":
            raise ValueError("only a refused read supplies refusal facts")


@runtime_checkable
class SelectedReadOperationAccess(SelectedReadService[_ReadingT], Protocol[_ReadingT]):
    """Optional tracked-read extension to an actual selected local reader.

    Only an explicitly opted-in Host route supplies this access. Every new
    execute uses the ordinary owner's read and its guard. Recovery or repeated
    execute only returns the historical status for the same prepared request,
    never a new invocation, freshness check or authoritatively admitted
    Runtime result. Cancellation is supported only before the read begins.
    """

    def prepare_read(
        self, idempotency_key: str, *, correlation: str,
    ) -> LocalReadAttemptStatus[_ReadingT]: ...

    def execute_read(self, reference: LocalReadAttemptRef) -> LocalReadAttemptStatus[_ReadingT]: ...

    def read_status(self, reference: LocalReadAttemptRef) -> LocalReadAttemptStatus[_ReadingT]: ...

    def cancel_read(self, reference: LocalReadAttemptRef) -> LocalReadAttemptStatus[_ReadingT]: ...
