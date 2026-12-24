"""Two fixed ordered-overlay copy profiles over one private merge walk.

Experiment uses Mapping/JSON-container adaptation. Contract specs use dict-only
recursion and the existing per-value deepcopy boundaries. Neither profile owns
domain admission, list append semantics, filesystem lookup or identity encoding.
"""

from __future__ import annotations

from copy import deepcopy
from typing import Any, Mapping

from .values import thaw_json_value


def _merge(base: Any, patch: Any, *, contract: bool) -> Any:
    mapping_type = dict if contract else Mapping
    copy_value = deepcopy if contract else thaw_json_value
    if not isinstance(base, mapping_type) or not isinstance(patch, mapping_type):
        return copy_value(patch)

    # Each value is a separate copy call. In the Contract profile this means a
    # separate deepcopy memo per value, not one memo for the whole result tree.
    result = {key: copy_value(value) for key, value in base.items()}
    for key, value in patch.items():
        if key in result and (
            contract or isinstance(result[key], dict) and isinstance(value, Mapping)
        ):
            # Dispatch on the copied base value. A Contract custom __deepcopy__
            # may itself produce a dict, and overlapping values get copied again.
            result[key] = _merge(result[key], value, contract=contract)
        else:
            result[key] = copy_value(value)
    return result


def merge_json_mapping(base: Mapping[str, Any], patch: Mapping[str, Any]) -> dict[str, Any]:
    """Overlay admitted mappings; lists/null/scalars replace, never concatenate.

    Existing key positions survive and new keys append in patch order. Values
    use the unchecked JSON thaw profile: tuples become lists, opaque leaves stay
    identical, and no new finite-number/key/Unicode admission is performed here.
    The Experiment adapter retains its root-input validation and error messages.
    """
    return _merge(base, patch, contract=False)


def merge_contract_spec(base: Any, patch: Any) -> Any:
    """Overlay dicts only, preserving Contract's deepcopy call boundaries.

    Base values are deep-copied separately before patch iteration. Every existing
    patch key is recursively considered against that copied value; replacements
    are independent deepcopy calls. Opaque leaves, subclasses, alias topology and
    deepcopy-compatible cyclic replacement values keep their existing behavior.
    """
    return _merge(base, patch, contract=True)
