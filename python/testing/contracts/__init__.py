from __future__ import annotations

from typing import Callable

from .common import ContractSkipped, _load_spec

ContractHandler = Callable[[str], tuple[bool, str]]


def run_loader_command_chain_contract(spec_path: str) -> tuple[bool, str]:
    from .loader_command_chain import run_loader_command_chain_contract as run

    return run(spec_path)


def run_route_generator_contract(spec_path: str) -> tuple[bool, str]:
    from .route_generator import run_route_generator_contract as run

    return run(spec_path)


def run_unit_regression_contract(spec_path: str) -> tuple[bool, str]:
    from .unit import run_unit_regression_contract as run

    return run(spec_path)


_CONTRACT_HANDLERS: dict[str, ContractHandler] = {
    "loader_command_chain": run_loader_command_chain_contract,
    "route_generator": run_route_generator_contract,
    "unit_regression": run_unit_regression_contract,
}


def run_contract(spec_path: str) -> tuple[bool, str]:
    spec = _load_spec(spec_path)
    contract_type = str(spec.get("type", "")).strip().lower()
    try:
        handler = _CONTRACT_HANDLERS[contract_type]
    except KeyError as exc:
        raise ValueError(f"Unknown contract type: {contract_type}") from exc
    return handler(spec_path)


__all__ = [
    "ContractSkipped",
    "run_contract",
    "run_loader_command_chain_contract",
    "run_route_generator_contract",
    "run_unit_regression_contract",
]
