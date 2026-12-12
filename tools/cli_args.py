"""Shared CLI argument registration and ``--mode`` dispatch helpers for repository tools."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Collection, Mapping, Sequence
from types import ModuleType
from typing import Any

# Canonical dest names for shared run/model CLI option groups (always underscore).
PROBE_RUN_ARG_NAMES: tuple[str, ...] = ("scenario", "episodes", "seed", "max_steps")
MODEL_LOAD_ARG_NAMES: tuple[str, ...] = ("train_config", "model", "algo", "device")
_DUAL_OPTION_DESTS: frozenset[str] = frozenset({"max_steps", "train_config", "json_out"})


def _option_strings(dest: str, *, primary: str = "underscore") -> tuple[str, str]:
    """Return (visible_primary, suppressed_alias) option strings for *dest*."""

    underscore = f"--{dest}"
    hyphen = f"--{dest.replace('_', '-')}"
    if primary == "hyphen":
        return hyphen, underscore
    if primary != "underscore":
        raise ValueError(f"primary must be 'underscore' or 'hyphen', got {primary!r}")
    return underscore, hyphen


def add_dual_option(
    parser: argparse.ArgumentParser,
    dest: str,
    *,
    primary: str = "underscore",
    **kwargs: Any,
) -> None:
    """Register one CLI option with underscore/hyphen aliases and a fixed dest.

    The *primary* option string is the one shown in ``--help``; the alternate
    form is suppressed from help. Both parse to the same underscore ``dest``;
    help wording and layout are not a byte-level compatibility contract.

    Argparse tracks required inputs per action, not per destination. A required
    dual option therefore uses a mutually exclusive group: either spelling
    satisfies the requirement, while supplying neither or both is an error.
    Non-required aliases retain last-provided-value behavior.
    """

    kwargs = dict(kwargs)
    kwargs["dest"] = dest
    if dest in _DUAL_OPTION_DESTS or "_" in dest:
        primary_opt, alias_opt = _option_strings(dest, primary=primary)
        alias_kwargs = dict(kwargs)
        alias_kwargs["help"] = argparse.SUPPRESS
        if kwargs.pop("required", False):
            alias_kwargs.pop("required", None)
            group = parser.add_mutually_exclusive_group(required=True)
            group.add_argument(primary_opt, **kwargs)
            group.add_argument(alias_opt, **alias_kwargs)
            return
        parser.add_argument(primary_opt, **kwargs)
        parser.add_argument(alias_opt, **alias_kwargs)
        return
    # Single-token names have identical underscore/hyphen spellings.
    parser.add_argument(f"--{dest}", **kwargs)


def _resolve_include(
    all_names: Sequence[str],
    *,
    include: Sequence[str] | None,
) -> tuple[str, ...]:
    names = tuple(all_names if include is None else include)
    unknown = [name for name in names if name not in all_names]
    if unknown:
        raise ValueError(
            f"unknown argument name(s): {unknown!r}; expected subset of {list(all_names)}"
        )
    return names


def add_probe_run_args(
    parser: argparse.ArgumentParser,
    *,
    include: Sequence[str] | None = None,
    defaults: Mapping[str, Any] | None = None,
    helps: Mapping[str, str | None] | None = None,
    required: Mapping[str, bool] | None = None,
    option_primary: Mapping[str, str] | None = None,
) -> None:
    """Add shared run options: scenario / episodes / seed / max_steps."""

    defaults = dict(defaults or {})
    helps = dict(helps or {})
    required = dict(required or {})
    option_primary = dict(option_primary or {})
    default_types: dict[str, Any] = {
        "episodes": int,
        "seed": int,
        "max_steps": int,
    }
    for name in _resolve_include(PROBE_RUN_ARG_NAMES, include=include):
        kwargs: dict[str, Any] = {}
        type_ = default_types.get(name)
        if type_ is not None:
            kwargs["type"] = type_
        if name in defaults:
            kwargs["default"] = defaults[name]
        if name in helps:
            kwargs["help"] = helps[name]
        if name in required:
            kwargs["required"] = bool(required[name])
        add_dual_option(
            parser,
            name,
            primary=option_primary.get(name, "underscore"),
            **kwargs,
        )


def add_model_load_args(
    parser: argparse.ArgumentParser,
    *,
    include: Sequence[str] | None = None,
    defaults: Mapping[str, Any] | None = None,
    helps: Mapping[str, str | None] | None = None,
    required: Mapping[str, bool] | None = None,
    choices: Mapping[str, Sequence[Any]] | None = None,
    option_primary: Mapping[str, str] | None = None,
) -> None:
    """Add shared model-load options: train_config / model / algo / device."""

    defaults = dict(defaults or {})
    helps = dict(helps or {})
    required = dict(required or {})
    choices = dict(choices or {})
    option_primary = dict(option_primary or {})
    for name in _resolve_include(MODEL_LOAD_ARG_NAMES, include=include):
        kwargs: dict[str, Any] = {}
        if name in defaults:
            kwargs["default"] = defaults[name]
        if name in helps:
            kwargs["help"] = helps[name]
        if name in required:
            kwargs["required"] = bool(required[name])
        if name in choices:
            kwargs["choices"] = choices[name]
        add_dual_option(
            parser,
            name,
            primary=option_primary.get(name, "underscore"),
            **kwargs,
        )


def add_json_out_arg(
    parser: argparse.ArgumentParser,
    *,
    default: str = "",
    help: str | None = None,
    required: bool = False,
    option_primary: str = "underscore",
) -> None:
    """Add ``--json_out`` / ``--json-out`` with canonical dest ``json_out``."""

    kwargs: dict[str, Any] = {"default": default}
    if help is not None:
        kwargs["help"] = help
    if required:
        kwargs["required"] = True
    add_dual_option(parser, "json_out", primary=option_primary, **kwargs)


def extract_mode(
    argv: Sequence[str],
    *,
    valid_modes: Collection[str],
    default: str | None = None,
    case_insensitive: bool = False,
) -> str | None:
    """Return the ``--mode`` value in *argv* when recognized, else *default*."""

    for index, arg in enumerate(argv):
        raw_value: str | None = None
        if arg == "--mode" and index + 1 < len(argv):
            raw_value = str(argv[index + 1]).strip()
        elif arg.startswith("--mode="):
            raw_value = str(arg.split("=", 1)[1]).strip()
        if raw_value is None:
            continue
        candidate = raw_value.lower() if case_insensitive else raw_value
        return candidate if candidate in valid_modes else default
    return default


def strip_mode_args(argv: Sequence[str]) -> list[str]:
    """Return *argv* without its ``--mode VALUE`` / ``--mode=VALUE`` tokens."""

    out: list[str] = []
    skip_next = False
    for arg in argv:
        if skip_next:
            skip_next = False
            continue
        if arg == "--mode":
            skip_next = True
            continue
        if arg.startswith("--mode="):
            continue
        out.append(arg)
    return out


def run_mode_module(module: ModuleType, argv: Sequence[str]) -> int:
    """Call *module*'s ``main`` under a temporarily swapped ``sys.argv``."""

    old_argv = sys.argv
    try:
        sys.argv = [old_argv[0], *argv]
        return int(module.main())
    finally:
        sys.argv = old_argv


def build_mode_dispatch_parser(
    *,
    description: str,
    valid_modes: Collection[str],
    default: str,
    epilog: str,
) -> argparse.ArgumentParser:
    """Build the ``--mode`` parser that advertises a router's accepted modes."""

    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--mode", choices=sorted(valid_modes), default=default)
    parser.epilog = epilog
    return parser


def dispatch_mode_module(
    argv: Sequence[str] | None,
    *,
    modules: Mapping[str, ModuleType],
    default: str,
) -> int:
    """Route ``--mode`` to its module in *modules* and run that module's ``main``."""

    raw_argv = list(sys.argv[1:] if argv is None else argv)
    mode = extract_mode(raw_argv, valid_modes=modules, default=default)
    assert mode is not None
    return run_mode_module(modules[mode], strip_mode_args(raw_argv))


__all__ = [
    "MODEL_LOAD_ARG_NAMES",
    "PROBE_RUN_ARG_NAMES",
    "add_dual_option",
    "add_json_out_arg",
    "add_model_load_args",
    "add_probe_run_args",
    "build_mode_dispatch_parser",
    "dispatch_mode_module",
    "extract_mode",
    "run_mode_module",
    "strip_mode_args",
]
