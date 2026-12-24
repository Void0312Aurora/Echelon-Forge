"""Selected, passive consumer of the actual resource-admitted neutral record."""

from __future__ import annotations

from echelon_forge_sdk.contracts.consumer_capabilities import ConsumerCapabilityFamily, ConsumerDeploymentMode
from echelon_forge_sdk.contracts.consumer_host import ConsumerRefusal, ConsumerRefusalReason
from python.simulation.neutral_record_transfer import (
    NEUTRAL_TEXT_RECORD_CONTRACT_REF,
    NEUTRAL_TEXT_RECORD_CONTRACT_VERSION,
    NativeRecordWorldSelection,
    NeutralRecordEndpoint,
    NeutralRecordTransferError,
    NeutralTextRecordReading,
    read_world_record,
)


class NeutralTextRecordConsumerService:
    """Trusted embedded read of one fixed record and World attachment.

    Assembly supplies an independently selected actual World and admitted
    record endpoint. Every read rechecks their original expectations/pins
    at the existing owner boundary. The caller serializes all access to
    these owners; this adapter is not an authorization, state-transfer,
    policy-control or general Information service.
    """

    def __init__(
        self,
        world: NativeRecordWorldSelection,
        endpoint: NeutralRecordEndpoint,
        *,
        contract_ref: str,
        contract_version: str,
    ) -> None:
        if (
            type(contract_ref) is not str
            or type(contract_version) is not str
            or contract_ref != self.contract_ref
            or contract_version != self.contract_version
        ):
            raise ConsumerRefusal(ConsumerRefusalReason.UNSUPPORTED_CONTRACT)
        # The existing owner checks actual resource/member/currentness and
        # World/attachment selection on each read, not the adapter.
        self._selection: tuple[NativeRecordWorldSelection, NeutralRecordEndpoint] | None = (world, endpoint)

    @property
    def family(self) -> ConsumerCapabilityFamily:
        return ConsumerCapabilityFamily.INFORMATION_VIEWS

    @property
    def deployment_mode(self) -> ConsumerDeploymentMode:
        return ConsumerDeploymentMode.EMBEDDED

    @property
    def contract_ref(self) -> str:
        return NEUTRAL_TEXT_RECORD_CONTRACT_REF

    @property
    def contract_version(self) -> str:
        return NEUTRAL_TEXT_RECORD_CONTRACT_VERSION

    @property
    def closed(self) -> bool:
        return self._selection is None

    def read(self) -> NeutralTextRecordReading:
        selection = self._selection
        if selection is None:
            raise ConsumerRefusal(ConsumerRefusalReason.LOCAL_ACCESS_CLOSED)
        try:
            return read_world_record(*selection)
        except NeutralRecordTransferError as error:
            raise ConsumerRefusal(ConsumerRefusalReason.OWNER_REFUSED, str(error)) from error

    def close(self) -> None:
        """Release only this local adapter's selections, not their owners."""
        self._selection = None
