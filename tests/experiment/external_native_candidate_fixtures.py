"""Binding acquisition for explicit-only unsupported native specifications."""

import pytest

from python.experiment.runtime_candidate import (
    load_external_native_candidate,
    require_external_native_candidate,
)
from python.runtime_bootstrap import ensure_repo_imports


@pytest.fixture(scope="module")
def external_candidate_bindings():
    # An independently supplied artifact must be discoverable on the caller's
    # path already; a maintained checkout cannot build this dependency. Failure
    # is visible even if ef_py is also missing. Keep the original facade-before-
    # candidate initialization order when the external dependency is present.
    require_external_native_candidate()
    ensure_repo_imports()
    import ef_py

    return ef_py, load_external_native_candidate()
