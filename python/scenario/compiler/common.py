from __future__ import annotations

import math
import os
from collections.abc import Iterator, Mapping
from typing import Any

import ef_py

from python.coercion import coerce_nonnegative_int


from python.scenario.identifiers import stable_ref_id as _stable_ref_id


REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
_SCALAR_TYPES = (str, int, float, bool, type(None))
VALID_SCENARIO_SIDES = ("Blue", "Red", "Neutral")


def require_scenario_side_name(value: Any, *, field: str = "side") -> str:
    if not isinstance(value, str) or value not in VALID_SCENARIO_SIDES:
        raise ValueError(f"{field} must be one of {VALID_SCENARIO_SIDES}, got {value!r}")
    return value


def require_scenario_time_step(value: Any) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("environment.time_step must be a finite positive number")
    result = float(value)
    if not math.isfinite(result) or result <= 0.0:
        raise ValueError("environment.time_step must be a finite positive number")
    return result

class _LazyEfEnumMap(Mapping[str, object]):
    def __init__(self, enum_owner_name: str, entries: dict[str, object]):
        self._enum_owner_name = str(enum_owner_name)
        self._entries = dict(entries)

    def _enum_owner(self) -> object:
        owner = getattr(ef_py, self._enum_owner_name, None)
        if owner is None:
            raise AttributeError(
                f"ef_py is missing {self._enum_owner_name}; "
                "scenario compiler objective metadata requires the maintained build binding"
            )
        return owner

    def _resolve_value(self, raw: object) -> object:
        if isinstance(raw, tuple):
            return tuple(self._resolve_value(item) for item in raw)
        if isinstance(raw, str):
            return getattr(self._enum_owner(), raw)
        return raw

    def __getitem__(self, key: str) -> object:
        return self._resolve_value(self._entries[key])

    def __iter__(self) -> Iterator[str]:
        return iter(self._entries)

    def __len__(self) -> int:
        return len(self._entries)

    def get(self, key: str, default: object = None) -> object:
        if key not in self._entries:
            return default
        return self[key]


_OBJECTIVE_PROPERTY_MAP = _LazyEfEnumMap(
    "ConditionalObjectiveProperty",
    {
        "altitude": "Altitude",
        "altitude_agl": "AltitudeAGL",
        "speed": "Speed",
        "ground_speed": "GroundSpeed",
        "gear": "Gear",
        "heading_error_deg": "HeadingErrorDeg",
        "command_code": "CommandCode",
        "ground_track_error_deg": "GroundTrackErrorDeg",
        "runway_cross_abs_m": "RunwayCrossAbsM",
        "runway_from_threshold_m": "RunwayFromThresholdM",
        "on_runway_geom": "OnRunwayGeom",
        "on_runway": "OnRunway",
        "on_ground": "OnGround",
        "sink_rate_abs_mps": "SinkRateAbsMps",
        "vertical_speed_abs_mps": "SinkRateAbsMps",
        "ils_localizer_abs": "IlsLocalizerAbs",
        "ils_glideslope_abs": "IlsGlideslopeAbs",
        "dme_m": "DmeM",
        "heading": "Heading",
        "x": "X",
        "y": "Y",
        "self_active": "SelfActive",
        "target_active": "TargetActive",
        "self_health": "SelfHealth",
        "target_health": "TargetHealth",
        "missiles_remaining": "MissilesRemaining",
        "target_range_m": "TargetRangeM",
    },
)

_OBJECTIVE_OP_MAP = _LazyEfEnumMap(
    "ConditionalObjectiveOp",
    {
        ">=": "GreaterEqual",
        ">": "GreaterThan",
        "<=": "LessEqual",
        "<": "LessThan",
    },
)

_OBJECTIVE_DYNAMIC_TARGET_MAP = _LazyEfEnumMap(
    "ConditionalObjectiveTargetKind",
    {
        "CMD_ALT": ("CommandAltitude", 0.95),
        "CMD_ALTITUDE": ("CommandAltitude", 0.95),
        "CMD_SPEED": ("CommandSpeed", 0.90),
        "CMD_HDG": ("CommandHeading", 1.0),
        "CMD_HEADING": ("CommandHeading", 1.0),
    },
)

_SURFACE_TYPE_MAP = {
    "Concrete": 0,
    "Asphalt": 1,
    "HardPacked": 2,
    "SoftDirt": 3,
    "Water": 4,
    "Obstacle": 5,
}


def resolve_scenario_surface_type(value: Any, *, field: str = "surface") -> int:
    if not isinstance(value, str) or value not in _SURFACE_TYPE_MAP:
        raise ValueError(f"{field} must be one of {tuple(_SURFACE_TYPE_MAP)}, got {value!r}")
    return _SURFACE_TYPE_MAP[value]

DEFAULT_TERRAIN_TYPE = "flat"
VALID_TERRAIN_TYPES = frozenset({"flat", "legacy", "hill", "gaussian_hill", "mountain"})
COMPATIBILITY_TERRAIN_TYPES = frozenset({"legacy", "hill", "gaussian_hill", "mountain"})
TERRAIN_TYPE_SOURCE_EXPLICIT = "explicit_schema"
TERRAIN_TYPE_SOURCE_DEFAULT = "default_mainline"
TERRAIN_TYPE_SOURCE_COMPATIBILITY = "explicit_legacy_compatibility"


def _normalize_terrain_type_value(
    terrain_type: Any,
    *,
    default: str = DEFAULT_TERRAIN_TYPE,
) -> str:
    normalized = str(default if terrain_type is None else terrain_type).strip().lower()
    if not normalized:
        normalized = str(default).strip().lower()
    if normalized not in VALID_TERRAIN_TYPES:
        expected = ", ".join(sorted(VALID_TERRAIN_TYPES))
        raise ValueError(f"Unknown terrain_type {terrain_type!r}; expected one of: {expected}")
    return normalized


def _terrain_type_source_for_value(terrain_type: str) -> str:
    normalized = str(terrain_type).strip().lower()
    if normalized in COMPATIBILITY_TERRAIN_TYPES:
        return TERRAIN_TYPE_SOURCE_COMPATIBILITY
    return TERRAIN_TYPE_SOURCE_EXPLICIT


def _mtime_ns(path: str) -> int:
    return int(os.stat(path).st_mtime_ns)


# Private name preserved as a thin alias; semantics owned by python.coercion.
_coerce_nonnegative_int = coerce_nonnegative_int


def _normalize_waypoint_mode(mode_value: Any) -> str:
    mode = str(mode_value if mode_value is not None else "flyby").strip().lower()
    if mode in ("fly-over", "fly_over", "overfly"):
        return "flyover"
    if mode in ("flyby", "flyover"):
        return mode
    return "flyby"


def _canonical_recovery_approach_name(value: Any, *, landing_mode: str = "") -> str:
    default_by_mode = {
        "ils": "ILS",
        "ils_final": "ILS",
        "visual": "Visual",
        "overhead": "Overhead",
        "tacan": "TACAN",
    }
    default_name = default_by_mode.get(str(landing_mode or "").strip().lower(), "StraightIn")
    if value is None:
        return default_name
    try:
        if hasattr(value, "name"):
            value = value.name
    except Exception:
        pass
    if isinstance(value, str):
        key = str(value).strip().lower()
        mapping = {
            "": default_name,
            "none": "None",
            "straightin": "StraightIn",
            "straight_in": "StraightIn",
            "ils": "ILS",
            "ils_final": "ILS",
            "visual": "Visual",
            "overhead": "Overhead",
            "tacan": "TACAN",
        }
        return mapping.get(key, default_name)
    mapping_by_int = {
        0: "None",
        1: "StraightIn",
        2: "ILS",
        3: "Visual",
        4: "Overhead",
        5: "TACAN",
    }
    return mapping_by_int.get(_coerce_nonnegative_int(value, 0), default_name)


def _resolve_environment_terrain_type(
    env_cfg: dict[str, Any] | None,
    *,
    default: str = DEFAULT_TERRAIN_TYPE,
) -> str:
    return resolve_environment_terrain_config(env_cfg, default=default)[0]


def resolve_environment_terrain_config(
    env_cfg: dict[str, Any] | None,
    *,
    default: str = DEFAULT_TERRAIN_TYPE,
) -> tuple[str, str]:
    if not isinstance(env_cfg, dict):
        env_cfg = {}
    if "terrain_type" not in env_cfg:
        return _normalize_terrain_type_value(default, default=default), TERRAIN_TYPE_SOURCE_DEFAULT
    terrain_type = _normalize_terrain_type_value(env_cfg.get("terrain_type"), default=default)
    return terrain_type, _terrain_type_source_for_value(terrain_type)


# Geodetic anchor of the local frame (Geodetic Frame P3-B). A scenario that does
# not declare `environment.geodetic_anchor` inherits this documented default,
# which mirrors `geodesy::kDefaultGeodeticAnchor` in
# src/components/physics/geodesy.h (the historical Nellis AFB EGI reference).
DEFAULT_GEODETIC_ANCHOR: tuple[float, float, float] = (36.24, -115.05, 0.0)
GEODETIC_ANCHOR_SOURCE_EXPLICIT = "explicit"
GEODETIC_ANCHOR_SOURCE_DEFAULT = "default"


def resolve_environment_geodetic_anchor(
    env_cfg: dict[str, Any] | None,
) -> tuple[tuple[float, float, float], str]:
    """Return ``((latitude_deg, longitude_deg, height_m), source)``.

    ``environment.geodetic_anchor`` must be an object with finite
    ``latitude_deg`` in (-90, 90) and finite ``longitude_deg``; ``height_m`` is
    optional (default 0). Anything else fails closed rather than silently
    falling back to the default anchor.
    """
    if not isinstance(env_cfg, dict) or "geodetic_anchor" not in env_cfg:
        return DEFAULT_GEODETIC_ANCHOR, GEODETIC_ANCHOR_SOURCE_DEFAULT
    raw = env_cfg.get("geodetic_anchor")
    if not isinstance(raw, dict):
        raise ValueError("environment.geodetic_anchor must be an object")
    unknown = sorted(set(raw) - {"latitude_deg", "longitude_deg", "height_m"})
    if unknown:
        raise ValueError(f"environment.geodetic_anchor has unknown keys: {unknown}")
    values: list[float] = []
    for key, default in (("latitude_deg", None), ("longitude_deg", None), ("height_m", 0.0)):
        if key not in raw:
            if default is None:
                raise ValueError(f"environment.geodetic_anchor.{key} is required")
            values.append(float(default))
            continue
        value = raw[key]
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(f"environment.geodetic_anchor.{key} must be a number")
        if not math.isfinite(float(value)):
            raise ValueError(f"environment.geodetic_anchor.{key} must be finite")
        values.append(float(value))
    latitude_deg, longitude_deg, height_m = values
    if not -90.0 < latitude_deg < 90.0:
        raise ValueError("environment.geodetic_anchor.latitude_deg must lie inside (-90, 90)")
    return (latitude_deg, longitude_deg, height_m), GEODETIC_ANCHOR_SOURCE_EXPLICIT


_CANONICAL_DOMAIN_ORDER = ("core", "air", "naval", "ground", "ew")
_ALL_DOMAIN_ALIASES = frozenset({"all", "joint", "default"})
_VALID_DOMAIN_TOKENS = frozenset(_CANONICAL_DOMAIN_ORDER) | _ALL_DOMAIN_ALIASES
_PHASE_POLICY_ALIASES = {
    "semantic": "semantic_causal_phases",
    "semantic_causal_phases": "semantic_causal_phases",
    "default": "semantic_causal_phases",
    "legacy": "legacy_registration_order",
    "legacy_registration_order": "legacy_registration_order",
}


def parse_domain_profile_tokens(value: Any) -> set[str]:
    tokens: list[str] = []
    if isinstance(value, str):
        raw = value.strip()
        if not raw:
            raise ValueError("domain_profile must not be empty")
        for part in raw.replace("|", ",").replace("+", ",").split(","):
            token = part.strip().lower()
            if not token:
                raise ValueError(f"domain_profile contains an empty domain token: {value!r}")
            tokens.append(token)
    elif isinstance(value, (list, tuple, set, frozenset)):
        if not value:
            raise ValueError("domain_profile sequence must not be empty")
        for item in value:
            if not isinstance(item, str) or not item.strip():
                raise ValueError(f"domain_profile entries must be non-empty strings, got {item!r}")
            tokens.append(item.strip().lower())
    else:
        raise ValueError(
            f"domain_profile must be a string or sequence of domain names, got {type(value).__name__}"
        )

    resolved: set[str] = {"core"}
    for token in tokens:
        if token not in _VALID_DOMAIN_TOKENS:
            raise ValueError(f"unknown domain_profile token: {token!r}")
        if token in _ALL_DOMAIN_ALIASES:
            resolved.update(_CANONICAL_DOMAIN_ORDER)
        else:
            resolved.add(token)
    return resolved


def format_domain_profile(domains: set[str]) -> str:
    effective = set(domains) | {"core"}
    if set(_CANONICAL_DOMAIN_ORDER).issubset(effective):
        return "all"
    return ",".join(name for name in _CANONICAL_DOMAIN_ORDER if name in effective)


def normalize_pipeline_phase_policy(value: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"pipeline_phase_policy must be a non-empty string, got {value!r}")
    normalized = _PHASE_POLICY_ALIASES.get(value.strip().lower())
    if normalized is None:
        raise ValueError(f"unknown pipeline_phase_policy: {value!r}")
    return normalized


def extract_declared_scenario_composition_options(
    scenario_data: dict[str, Any] | None,
) -> tuple[str | None, str | None]:
    """Return explicitly declared canonical ``(domain_profile, pipeline_phase_policy)`` or ``None``."""
    if scenario_data is None:
        return None, None
    if not isinstance(scenario_data, dict):
        raise TypeError("scenario_data must be a dict or None")

    domain_specs: list[Any] = []
    phase_specs: list[Any] = []
    for key in ("domain_profile", "composition_domains"):
        if key in scenario_data and scenario_data[key] is not None:
            domain_specs.append(scenario_data[key])
    if "pipeline_phase_policy" in scenario_data and scenario_data["pipeline_phase_policy"] is not None:
        phase_specs.append(scenario_data["pipeline_phase_policy"])

    composition = scenario_data.get("composition")
    if composition is not None:
        if not isinstance(composition, dict):
            raise ValueError("scenario composition section must be a dict")
        for key in ("domain_profile", "domains", "composition_domains"):
            if key in composition and composition[key] is not None:
                domain_specs.append(composition[key])
        if "pipeline_phase_policy" in composition and composition["pipeline_phase_policy"] is not None:
            phase_specs.append(composition["pipeline_phase_policy"])

    resolved_domain: str | None = None
    if domain_specs:
        parsed_domains = [parse_domain_profile_tokens(spec) for spec in domain_specs]
        first = parsed_domains[0]
        for other in parsed_domains[1:]:
            if other != first:
                raise ValueError(
                    "conflicting domain_profile declarations in scenario_data: "
                    f"{format_domain_profile(first)!r} vs {format_domain_profile(other)!r}"
                )
        resolved_domain = format_domain_profile(first)

    resolved_phase: str | None = None
    if phase_specs:
        parsed_phases = [normalize_pipeline_phase_policy(spec) for spec in phase_specs]
        first_phase = parsed_phases[0]
        for other_phase in parsed_phases[1:]:
            if other_phase != first_phase:
                raise ValueError(
                    "conflicting pipeline_phase_policy declarations in scenario_data: "
                    f"{first_phase!r} vs {other_phase!r}"
                )
        resolved_phase = first_phase

    return resolved_domain, resolved_phase


def resolve_scenario_composition_options(scenario_data: dict[str, Any] | None) -> tuple[str, str]:
    """Resolve canonical ``(domain_profile, pipeline_phase_policy)`` for a scenario dict."""
    domain_profile, phase_policy = extract_declared_scenario_composition_options(scenario_data)
    return (
        domain_profile if domain_profile is not None else "all",
        phase_policy if phase_policy is not None else "semantic_causal_phases",
    )


__all__ = [
    "REPO_ROOT",
    "DEFAULT_GEODETIC_ANCHOR",
    "GEODETIC_ANCHOR_SOURCE_DEFAULT",
    "GEODETIC_ANCHOR_SOURCE_EXPLICIT",
    "resolve_environment_geodetic_anchor",
    "parse_domain_profile_tokens",
    "format_domain_profile",
    "normalize_pipeline_phase_policy",
    "extract_declared_scenario_composition_options",
    "resolve_scenario_composition_options",
    "_SCALAR_TYPES",
    "_OBJECTIVE_PROPERTY_MAP",
    "_OBJECTIVE_OP_MAP",
    "_OBJECTIVE_DYNAMIC_TARGET_MAP",
    "_SURFACE_TYPE_MAP",
    "DEFAULT_TERRAIN_TYPE",
    "VALID_TERRAIN_TYPES",
    "COMPATIBILITY_TERRAIN_TYPES",
    "TERRAIN_TYPE_SOURCE_EXPLICIT",
    "TERRAIN_TYPE_SOURCE_DEFAULT",
    "TERRAIN_TYPE_SOURCE_COMPATIBILITY",
    "_normalize_terrain_type_value",
    "_terrain_type_source_for_value",
    "_mtime_ns",
    "_coerce_nonnegative_int",
    "_normalize_waypoint_mode",
    "_canonical_recovery_approach_name",
    "_stable_ref_id",
    "_resolve_environment_terrain_type",
    "resolve_environment_terrain_config",
]
