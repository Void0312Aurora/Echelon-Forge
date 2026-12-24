"""Consumer client for the maintained detached identity artifact profile."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from echelon_forge_sdk.contracts.consumer_capabilities import (
    RUNTIME_IDENTITY_READ_OPERATION,
    ConsumerCapabilityFamily,
    ConsumerDeploymentMode,
    negotiate_detached_identity_capability,
)
from echelon_forge_sdk.contracts.runtime_identity_artifact_files import read_identity_artifact_files
from echelon_forge_sdk.contracts.runtime_identity_projection import (
    RuntimeIdentityArtifactSelection,
    RuntimeIdentityProjectionError,
    VerifiedRuntimeIdentityArtifact,
)


@dataclass(frozen=True)
class OfflineIdentityClient:
    """An immutable, explicitly selected local-file consumer.

    The selection includes the independently obtained expected digest. No
    implicit profile choice, path discovery, cache, trust bootstrap, live
    owner admission or historical replay is performed. Every read verifies
    both files and returns the existing contract owner's detached value.
    """

    selection: RuntimeIdentityArtifactSelection

    def __post_init__(self) -> None:
        if not isinstance(self.selection, RuntimeIdentityArtifactSelection):
            raise RuntimeIdentityProjectionError("expected identity artifact selection")
        # Refuse the selected capability/profile before opening any path. The
        # projection owner retains validation of the actual selection and pin.
        self.selection.validate()
        negotiate_detached_identity_capability(
            family=ConsumerCapabilityFamily.REPLAY_OFFLINE,
            operation=RUNTIME_IDENTITY_READ_OPERATION,
            mode=ConsumerDeploymentMode.OFFLINE,
            kind=self.selection.kind,
            schema_version=self.selection.schema_version,
            digest_profile=self.selection.pin.profile,
        )

    def read(self, artifact_dir: Path) -> VerifiedRuntimeIdentityArtifact:
        """Read the selected caller-owned pair through the canonical owner."""
        return read_identity_artifact_files(artifact_dir, selection=self.selection)
