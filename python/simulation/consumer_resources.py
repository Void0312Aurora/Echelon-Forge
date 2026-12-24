"""Selected exact Content-owned resource read through the embedded Host."""

from __future__ import annotations

from echelon_forge_sdk.contracts.consumer_capabilities import ConsumerCapabilityFamily, ConsumerDeploymentMode
from echelon_forge_sdk.contracts.consumer_host import ConsumerRefusal, ConsumerRefusalReason
from echelon_forge_sdk.contracts.consumer_resources import (
    PRESENTATION_RESOURCE_READ,
    PresentationResourceReading,
    PresentationResourceSelection,
)
from python.content.presentation_resource import (
    parse_presentation_resource,
    verify_presentation_resource,
)


class PresentationResourceConsumerService:
    """Verify the exact prebound descriptor/body through the maintained owner.

    The trusted assembly selects the bytes, expectations, and byte budgets.
    This service opens no paths/URLs and has no store, cache, registry,
    authorization, live World or rendering behavior.
    """

    def __init__(
        self,
        selection: PresentationResourceSelection,
        descriptor: bytes,
        data: bytes,
        *,
        contract_ref: str,
        contract_version: str,
        max_descriptor_bytes: int,
        max_content_bytes: int,
    ) -> None:
        if not PRESENTATION_RESOURCE_READ.matches(
            self.family, contract_ref=contract_ref, contract_version=contract_version,
        ):
            raise ConsumerRefusal(ConsumerRefusalReason.UNSUPPORTED_CONTRACT)
        if type(selection) is not PresentationResourceSelection:
            raise TypeError("presentation resource reader requires exact owner selection")
        if type(descriptor) is not bytes or type(data) is not bytes:
            raise TypeError("presentation resource reader requires prebound immutable bytes")
        if any(
            type(limit) is not int or limit <= 0 for limit in (max_descriptor_bytes, max_content_bytes)
        ):
            raise ValueError("positive local resource byte budgets are required")
        self._bound: tuple[PresentationResourceSelection, bytes, bytes] | None = (
            selection, descriptor, data,
        )
        self._max_descriptor_bytes = max_descriptor_bytes
        self._max_content_bytes = max_content_bytes

    @property
    def family(self) -> ConsumerCapabilityFamily:
        return PRESENTATION_RESOURCE_READ.family

    @property
    def deployment_mode(self) -> ConsumerDeploymentMode:
        return ConsumerDeploymentMode.EMBEDDED

    @property
    def contract_ref(self) -> str:
        return PRESENTATION_RESOURCE_READ.contract_ref

    @property
    def contract_version(self) -> str:
        return PRESENTATION_RESOURCE_READ.contract_version

    @property
    def closed(self) -> bool:
        return self._bound is None

    def read(self) -> PresentationResourceReading:
        bound = self._bound
        if bound is None:
            raise ConsumerRefusal(ConsumerRefusalReason.LOCAL_ACCESS_CLOSED)
        selection, descriptor, data = bound
        try:
            if (
                max(len(descriptor), selection.descriptor.size_bytes) > self._max_descriptor_bytes
                or max(len(data), selection.content.size_bytes) > self._max_content_bytes
            ):
                raise ValueError("selected resource exceeds local byte budget")
            if not selection.descriptor.matches(descriptor):
                raise ValueError("selected presentation descriptor bytes do not match pin/size")
            resource = parse_presentation_resource(descriptor)
            # An owner descriptor does not get to choose the independent
            # consumer expectation. Delegate body verification itself to Content.
            if (
                resource.declaration.content_pin != selection.content.pin
                or resource.size_bytes != selection.content.size_bytes
            ):
                raise ValueError("selected presentation content pin/size mismatch")
            verified = verify_presentation_resource(
                resource, data,
                expected_key=selection.key, expected_owner_ref=selection.owner_ref,
                expected_media_type=selection.media_type, expected_format_version=selection.format_version,
            )
        except ValueError as error:
            raise ConsumerRefusal(ConsumerRefusalReason.OWNER_REFUSED, str(error)) from error
        return PresentationResourceReading(
            selection, descriptor, verified.data,
            verified.resource.source_ref, verified.resource.license,
        )

    def close(self) -> None:
        """Revoke only this local reader; already delivered bytes remain immutable."""
        self._bound = None
