from __future__ import annotations

from dataclasses import replace
from copy import deepcopy
import hashlib
import json
import math
from pathlib import Path

import pytest

from python.runtime_bootstrap import ensure_repo_imports, resolve_repo_path

ensure_repo_imports()

from python.scenario.force_package import (
    AssemblyReference,
    CompiledRelationship,
    ForcePackage,
    ForcePackageError,
    PackageMember,
    PackageRelationship,
    compile_force_package,
)
from python.scenario.force_package_csg_adapter import (
    CsgScenarioSnapshot,
    _digest,
    load_qualified_csg_scenario,
    qualify_force_package_against_csg,
)
from python.scenario.compiler import ScenarioCompiler, ScenarioDependency
from python.rl.runtime.csg_replay import _csg_replay_unit_frame, capture_csg_replay
from python.rl.runtime.simulation_provider import create_scenario_runtime_adapter


OOB_REF = "docs/domains/naval/reviews/csg_order_of_battle_20260928/csg_order_of_battle_ford_20260928.md"
SHIP_TYPE = "CSG_US_CVN-78_Gerald_R_Ford"


def _scenario() -> dict:
    return {
        "environment": {
            "geodetic_anchor": {"latitude_deg": 21.0, "longitude_deg": 125.0},
        },
        "groups": [
            {
                "group_id": "BLUE_CSG12",
                "side": "Blue",
                "oob_ref": OOB_REF,
                "guide": {
                    "geo": {"latitude_deg": 20.993905, "longitude_deg": 123.555086},
                    "axis_deg": 89.48,
                },
                "members": [
                    {
                        "member_id": "cvn78",
                        "oob_row": "cvn78_ford",
                        "type": SHIP_TYPE,
                        "role": "carrier",
                        "station": {"range_m": 0.0},
                        "provenance": {"count_basis": "sourced", "source_ids": ["fixture"]},
                        "hull": "CVN-78 Gerald R. Ford",
                    }
                ],
            }
        ],
    }


def _package() -> tuple[ForcePackage, dict[str, AssemblyReference]]:
    package = ForcePackage(
        "qualification.csg", "1", "Blue",
        (PackageMember("BLUE_CSG12__cvn78", "assembly", SHIP_TYPE, "carrier", "Blue"),),
        reference_frame="geodetic",
        anchor_ref="BLUE_CSG12",
    )
    assemblies = {
        SHIP_TYPE: AssemblyReference(SHIP_TYPE, "Blue", frozenset({"mobility"}))
    }
    return package, assemblies


def _compiled_scenario():
    return ScenarioCompiler.compile_data(_scenario())


def _full_package(group):
    gid, side = group["group_id"], group["side"]
    members = tuple(
        PackageMember(name, "assembly", row["type"], row["role"], side)
        for row in group["ships"]
        for name in row["entity_names"]
    )
    package = ForcePackage(
        f"qualification.{gid}", "1", side, members,
        reference_frame="geodetic", anchor_ref=gid, provenance_ref=group["oob_ref"],
    )
    assemblies = {
        member.ref: AssemblyReference(member.ref, side, frozenset({"mobility"}))
        for member in members
    }
    role_capabilities = {member.role: frozenset({"mobility"}) for member in members}
    bindings = {
        f"{package.package_id}/{member.member_id}": member.member_id
        for member in members
    }
    return package, assemblies, role_capabilities, bindings, {member.ref: member.ref for member in members}


def _nested_package(group):
    """Build one explicit nested package for the CSG migration seam."""
    gid, side = group["group_id"], group["side"]
    items = tuple(
        (row, name)
        for row in group["ships"]
        for name in row.get("entity_names", ())
    )
    nested_items, direct_items = items[:2], items[2:]

    child = ForcePackage(
        f"qualification.{gid}.screen",
        "1",
        side,
        tuple(
            PackageMember(name, "assembly", row["type"], row["role"], side)
            for row, name in nested_items
        ),
        relationships=(
            PackageRelationship(
                "membership", nested_items[0][1], nested_items[1][1]
            ),
        ),
        reference_frame="geodetic",
        anchor_ref=gid,
        provenance_ref=group["oob_ref"],
    )
    root = ForcePackage(
        f"qualification.{gid}",
        "1",
        side,
        (
            PackageMember("screen", "package", child.ref, "screen", side),
            *(
                PackageMember(name, "assembly", row["type"], row["role"], side)
                for row, name in direct_items
            ),
        ),
        relationships=(
            PackageRelationship("communication", "screen", direct_items[0][1]),
        ),
        reference_frame="geodetic",
        anchor_ref=gid,
        provenance_ref=group["oob_ref"],
    )
    assemblies = {
        row["type"]: AssemblyReference(row["type"], side, frozenset({"mobility"}))
        for row, _ in items
    }
    role_capabilities = {row["role"]: frozenset({"mobility"}) for row, _ in items}
    role_capabilities["screen"] = frozenset({"mobility"})
    return root, {child.ref: child}, assemblies, role_capabilities


def _compile_package(package, assemblies, role_capabilities, assembly_type_names=None):
    return compile_force_package(
        package,
        packages={},
        assemblies=assemblies,
        role_capabilities=role_capabilities,
        assembly_type_names=assembly_type_names,
    )


def test_force_package_projection_matches_existing_csg_entity_identity_and_geometry() -> None:
    package, assemblies = _package()
    scenario = _compiled_scenario()
    generic_id = "qualification.csg/BLUE_CSG12__cvn78"
    result = qualify_force_package_against_csg(
        package=package,
        packages={},
        assemblies=assemblies,
        role_capabilities={"carrier": frozenset({"mobility"})},
        scenario=scenario,
        group_id="BLUE_CSG12",
        entity_bindings={generic_id: "BLUE_CSG12__cvn78"},
        assembly_type_names={SHIP_TYPE: SHIP_TYPE},
    )
    assert result.entity_bindings == ((generic_id, "BLUE_CSG12__cvn78"),)
    assert result.csg_schema == "csg.group_composition.v2"
    assert len(result.geometry_digest) == 64
    assert result.relationship_edges == ()
    assert "scenario.csg.group_composition.v2" in result.evidence_refs


@pytest.mark.parametrize("stem", ["csg_s0_ford_vs_fujian_named_v1", "csg_s0_ford_mirror_v1"])
@pytest.mark.parametrize("seed", [3, 19])
def test_full_csg_qualification_preserves_native_geometry_inventory_and_replay(stem, seed) -> None:
    scenario_path = resolve_repo_path("scenarios", "naval", "csg", f"{stem}.json")
    scenario = ScenarioCompiler.compile_path(scenario_path)
    snapshot = scenario.instantiate()
    results = []
    compiled_packages = {}
    for group in snapshot["meta"]["csg"]["groups"]:
        package, assemblies, role_capabilities, bindings, type_names = _full_package(group)
        compiled = _compile_package(package, assemblies, role_capabilities, type_names)
        compiled_packages[compiled.package_ref] = compiled
        results.append(qualify_force_package_against_csg(
            package=package, packages={}, assemblies=assemblies, role_capabilities=role_capabilities,
            scenario=scenario, group_id=group["group_id"], entity_bindings=bindings,
            assembly_type_names=type_names,
        ))
        assert len(results[-1].entity_bindings) == 7
    reference = capture_csg_replay(scenario_path, seed=seed)
    adapter = create_scenario_runtime_adapter(1)
    assert adapter.load_database(resolve_repo_path("examples", "config", "database"))
    loader = adapter.make_scenario_loader(0)
    assert load_qualified_csg_scenario(
        loader,
        scenario=scenario,
        qualifications=results,
        compiled_packages=compiled_packages,
        seed=seed,
    ) is None
    assert {key: loader.scenario_data[key] for key in snapshot} == snapshot
    assert loader._compiled_runtime_metadata.meta_config["csg"] == snapshot["meta"]["csg"]

    # Bind the qualification result to the native materialization directly.
    # The replay helper is intentionally a separate spectator projection; its
    # equality alone would not prove that the qualified package names resolve
    # to the expected native entities and anchored coordinates.
    entity_config = {
        str(entity["name"]): entity
        for entity in snapshot["entities"]
        if isinstance(entity, dict) and str(entity.get("name", "")).strip()
    }
    assert set(loader.entities) == set(entity_config)
    assert all(result.snapshot.instantiate() == snapshot for result in results)
    groups = {str(group["group_id"]): group for group in snapshot["meta"]["csg"]["groups"]}
    initial_positions = {}
    for qualification in results:
        group = groups[qualification.group_id]
        inventory = group["embarked_inventory"]
        assert inventory
        assert sum(int(row["count"]) for row in inventory) > 0
        assert all(str(row["embarked_on"]).strip() for row in inventory)
        assert all(str(row["type"]).strip() for row in inventory)
        for _, name in qualification.entity_bindings:
            assert name in loader.entities
            expected = entity_config[name]
            runtime_id = int(loader.entities[name])
            native_position = tuple(float(value) for value in loader.sim.get_unit_position(runtime_id))
            assert native_position == pytest.approx(tuple(float(value) for value in expected["pos"]))
            assert all(math.isfinite(value) for value in native_position)
            initial_positions[runtime_id] = native_position

    for frame in reference["frames"]:
        if frame["tick"]:
            loader.sim.step()
        assert _csg_replay_unit_frame(loader.sim, loader) == frame["units"]
    assert len(reference["frames"]) == 241

    # The S0 scenarios are static.  A real native step must retain the
    # qualified hull layout while still advancing the native world.
    loader.sim.step()
    for runtime_id, expected in initial_positions.items():
        assert tuple(float(value) for value in loader.sim.get_unit_position(runtime_id)) == pytest.approx(expected)
    assert scenario.instantiate() == snapshot


@pytest.mark.parametrize("stem", ["csg_s0_ford_vs_fujian_named_v1", "csg_s0_ford_mirror_v1"])
def test_nested_force_package_qualification_reaches_existing_csg_loader(stem) -> None:
    scenario_path = resolve_repo_path("scenarios", "naval", "csg", f"{stem}.json")
    scenario = ScenarioCompiler.compile_path(scenario_path)
    snapshot = scenario.instantiate()
    qualifications = []
    compiled_packages = {}
    for index, group in enumerate(snapshot["meta"]["csg"]["groups"]):
        if index == 0:
            package, packages, assemblies, role_capabilities = _nested_package(group)
            bindings = None
            type_names = {assembly_id: assembly_id for assembly_id in assemblies}
        else:
            package, assemblies, role_capabilities, bindings, type_names = _full_package(group)
            packages = {}
        compiled = _compile_package(
            package,
            assemblies,
            role_capabilities,
            type_names,
        ) if not packages else compile_force_package(
            package,
            packages=packages,
            assemblies=assemblies,
            role_capabilities=role_capabilities,
            assembly_type_names=type_names,
        )
        if bindings is None:
            bindings = {
                entity.entity_id: entity.provenance[-1]
                for entity in compiled.entities
            }
        compiled_packages[compiled.package_ref] = compiled
        qualifications.append(
            qualify_force_package_against_csg(
                package=package,
                packages=packages,
                assemblies=assemblies,
                role_capabilities=role_capabilities,
                scenario=scenario,
                group_id=group["group_id"],
                entity_bindings=bindings,
                assembly_type_names=type_names,
            )
        )

    nested = qualifications[0]
    entity_names = [
        name
        for row in snapshot["meta"]["csg"]["groups"][0]["ships"]
        for name in row.get("entity_names", ())
    ]
    assert nested.relationship_edges == (
        (
            "communication",
            f"qualification.{snapshot['meta']['csg']['groups'][0]['group_id']}/screen",
            f"qualification.{snapshot['meta']['csg']['groups'][0]['group_id']}/{entity_names[2]}",
        ),
        (
            "membership",
            f"qualification.{snapshot['meta']['csg']['groups'][0]['group_id']}/screen/{entity_names[0]}",
            f"qualification.{snapshot['meta']['csg']['groups'][0]['group_id']}/screen/{entity_names[1]}",
        ),
    )
    adapter = create_scenario_runtime_adapter(1)
    assert adapter.load_database(resolve_repo_path("examples", "config", "database"))
    loader = adapter.make_scenario_loader(0)
    assert load_qualified_csg_scenario(
        loader,
        scenario=scenario,
        qualifications=qualifications,
        compiled_packages=compiled_packages,
        seed=3,
    ) is None
    assert {key: loader.scenario_data[key] for key in snapshot} == snapshot

    assert loader._compiled_runtime_metadata.meta_config["csg"] == snapshot["meta"]["csg"]
    reference = capture_csg_replay(scenario_path, seed=3, max_steps=2)
    for frame in reference["frames"]:
        if frame["tick"]:
            loader.sim.step()
        assert _csg_replay_unit_frame(loader.sim, loader) == frame["units"]


@pytest.mark.parametrize(
    "mutator, expected",
    [
        (lambda p, a: (p, {SHIP_TYPE: AssemblyReference(SHIP_TYPE, "Red", frozenset({"mobility"}))}), "side_conflict"),
        (lambda p, a: (p, {SHIP_TYPE: AssemblyReference(SHIP_TYPE, "Blue", frozenset({"escort"}))}), "role_capability_missing"),
        (lambda p, a: (replace(p, members=(PackageMember("wrong", "assembly", SHIP_TYPE, "carrier", "Blue"),)), a), "binding_scope_mismatch"),
        (lambda p, a: (replace(p, reference_frame="local_enu"), a), "frame_anchor_mismatch"),
        (lambda p, a: (replace(p, anchor_ref="other"), a), "frame_anchor_mismatch"),
    ],
)
def test_force_package_projection_rejects_identity_drift(mutator, expected) -> None:
    package, assemblies = _package()
    package, assemblies = mutator(package, assemblies)
    with pytest.raises(ForcePackageError, match=expected):
        qualify_force_package_against_csg(
            package=package,
            packages={},
            assemblies=assemblies,
            role_capabilities={"carrier": frozenset({"mobility"}), "escort": frozenset({"escort"})},
            scenario=_compiled_scenario(),
            group_id="BLUE_CSG12",
            entity_bindings={"qualification.csg/BLUE_CSG12__cvn78": "BLUE_CSG12__cvn78"},
            assembly_type_names={SHIP_TYPE: SHIP_TYPE},
        )


def _minimal_qualification(scenario):
    package, assemblies = _package()
    return qualify_force_package_against_csg(
        package=package, packages={}, assemblies=assemblies,
        role_capabilities={"carrier": frozenset({"mobility"})}, scenario=scenario,
        group_id="BLUE_CSG12", entity_bindings={"qualification.csg/BLUE_CSG12__cvn78": "BLUE_CSG12__cvn78"},
        assembly_type_names={SHIP_TYPE: SHIP_TYPE},
    )


def _minimal_compiled_package():
    package, assemblies = _package()
    return _compile_package(
        package, assemblies, {"carrier": frozenset({"mobility"})}, {SHIP_TYPE: SHIP_TYPE}
    )


class _RecordingLoader:
    def __init__(self):
        self.calls = []

    def load_compiled_scenario(self, scenario, seed=42):
        self.calls.append((scenario, seed))


@pytest.mark.parametrize("target", ["position", "inventory", "geometry", "runtime_metadata"])
def test_csg_snapshot_drift_rejects_before_loader_mutation(target) -> None:
    scenario = _compiled_scenario()
    qualification = _minimal_qualification(scenario)
    compiled = _minimal_compiled_package()
    loader = _RecordingLoader()
    if target == "position":
        scenario.merged_scenario_data["entities"][0]["pos"][0] += 100.0
    elif target == "inventory":
        scenario.merged_scenario_data["meta"]["csg"]["groups"][0]["embarked_inventory"].append({"count": 1})
    elif target == "geometry":
        scenario.merged_scenario_data["meta"]["csg"]["geometry"]["anchor"]["latitude_deg"] = 0.0
    else:
        scenario.runtime_metadata.meta_config["csg"]["groups"][0]["side"] = "Red"
    with pytest.raises(ForcePackageError, match="csg_scenario_stale|csg_runtime_metadata_mismatch"):
        load_qualified_csg_scenario(
            loader,
            scenario=scenario,
            qualifications=[qualification],
            compiled_packages={compiled.package_ref: compiled},
        )
    assert loader.calls == []


def test_csg_load_requires_complete_qualification_and_same_snapshot() -> None:
    scenario = _compiled_scenario()
    qualification = _minimal_qualification(scenario)
    compiled = _minimal_compiled_package()
    loader = _RecordingLoader()
    for results in ([], [qualification, qualification]):
        with pytest.raises(ForcePackageError, match="qualification_scope_mismatch"):
            load_qualified_csg_scenario(
                loader,
                scenario=scenario,
                qualifications=results,
                compiled_packages={compiled.package_ref: compiled},
            )
    with pytest.raises(ForcePackageError, match="qualification_receipt_mismatch"):
        load_qualified_csg_scenario(
            loader,
            scenario=scenario,
            qualifications=[replace(qualification, scenario_digest="0" * 64)],
            compiled_packages={compiled.package_ref: compiled},
        )
    assert loader.calls == []


def test_csg_load_rejects_compiled_package_identity_or_relationship_drift() -> None:
    scenario = _compiled_scenario()
    qualification = _minimal_qualification(scenario)
    compiled = _minimal_compiled_package()
    loader = _RecordingLoader()

    with pytest.raises(ForcePackageError, match="compiled_package_identity_mismatch"):
        load_qualified_csg_scenario(
            loader,
            scenario=scenario,
            qualifications=[qualification],
            compiled_packages={
                compiled.package_ref: replace(compiled, identity_digest="0" * 64)
            },
        )

    with pytest.raises(ForcePackageError, match="compiled_package_identity_mismatch"):
        load_qualified_csg_scenario(
            loader,
            scenario=scenario,
            qualifications=[qualification],
            compiled_packages={
                qualification.package_ref: replace(compiled, package_ref="other.package@1")
            },
        )

    relationship_drift = replace(
        compiled,
        relationships=(
            CompiledRelationship(
                "communication",
                "qualification.csg/BLUE_CSG12__cvn78",
                "qualification.csg/BLUE_CSG12__cvn78",
                compiled.package_ref,
            ),
        ),
    )
    with pytest.raises(ForcePackageError, match="compiled_package_identity_mismatch"):
        load_qualified_csg_scenario(
            loader,
            scenario=scenario,
            qualifications=[qualification],
            compiled_packages={compiled.package_ref: relationship_drift},
        )
    assert loader.calls == []


def test_csg_qualification_keeps_non_authoritative_relationship_edges_explicit() -> None:
    package, assemblies = _package()
    package = replace(
        package,
        relationships=(
            PackageRelationship(
                "communication",
                "BLUE_CSG12__cvn78",
                "BLUE_CSG12__cvn78",
            ),
        ),
    )
    scenario = _compiled_scenario()
    qualification = qualify_force_package_against_csg(
        package=package,
        packages={},
        assemblies=assemblies,
        role_capabilities={"carrier": frozenset({"mobility"})},
        scenario=scenario,
        group_id="BLUE_CSG12",
        entity_bindings={"qualification.csg/BLUE_CSG12__cvn78": "BLUE_CSG12__cvn78"},
        assembly_type_names={SHIP_TYPE: SHIP_TYPE},
    )
    assert qualification.relationship_edges == (
        ("communication", "qualification.csg/BLUE_CSG12__cvn78", "qualification.csg/BLUE_CSG12__cvn78"),
    )
    compiled = _compile_package(
        package, assemblies, {"carrier": frozenset({"mobility"})}, {SHIP_TYPE: SHIP_TYPE}
    )
    loader = _RecordingLoader()
    with pytest.raises(ForcePackageError, match="qualification_receipt_mismatch"):
        load_qualified_csg_scenario(
            loader,
            scenario=scenario,
            qualifications=[replace(qualification, relationship_edges=())],
            compiled_packages={compiled.package_ref: compiled},
        )
    assert loader.calls == []


def test_csg_binding_permutation_rejects_before_loader_mutation() -> None:
    scenario, qualifications, compiled_packages = _qualified_full_scenario()
    qualification = qualifications[0]
    pairs = list(qualification.entity_bindings)
    pairs[0], pairs[1] = (pairs[0][0], pairs[1][1]), (pairs[1][0], pairs[0][1])
    loader = _RecordingLoader()
    qualifications[0] = replace(qualification, entity_bindings=tuple(pairs))
    with pytest.raises(ForcePackageError, match="qualification_receipt_mismatch"):
        load_qualified_csg_scenario(
            loader,
            scenario=scenario,
            qualifications=qualifications,
            compiled_packages=compiled_packages,
            seed=3,
        )
    assert loader.calls == []


def test_csg_correlated_binding_tamper_rejects_against_compiled_package() -> None:
    scenario, qualifications, compiled_packages = _qualified_full_scenario()
    qualification = qualifications[0]
    pairs = list(qualification.entity_bindings)
    projection = list(qualification.entity_binding_projection)
    first, second = projection[0], projection[1]
    pairs[0], pairs[1] = (pairs[0][0], pairs[1][1]), (pairs[1][0], pairs[0][1])
    projection[0] = (first[0], second[1], second[2], second[3], second[4], first[5])
    projection[1] = (second[0], first[1], first[2], first[3], first[4], second[5])
    qualifications[0] = replace(
        qualification,
        entity_bindings=tuple(pairs),
        entity_bindings_digest=_digest(tuple(pairs)),
        entity_binding_projection=tuple(projection),
    )
    loader = _RecordingLoader()
    with pytest.raises(ForcePackageError, match="qualification_receipt_mismatch"):
        load_qualified_csg_scenario(
            loader,
            scenario=scenario,
            qualifications=qualifications,
            compiled_packages=compiled_packages,
            seed=3,
        )
    assert loader.calls == []


def test_csg_same_role_different_type_tamper_rejects_against_compiled_package() -> None:
    scenario_path = resolve_repo_path("scenarios", "naval", "csg", "csg_s0_ford_vs_fujian_named_v1.json")
    scenario = ScenarioCompiler.compile_path(scenario_path)
    snapshot = scenario.instantiate()
    qualifications = []
    compiled_packages = {}
    for group in snapshot["meta"]["csg"]["groups"]:
        package, assemblies, role_capabilities, bindings, type_names = _full_package(group)
        qualification = qualify_force_package_against_csg(
            package=package,
            packages={},
            assemblies=assemblies,
            role_capabilities=role_capabilities,
            scenario=scenario,
            group_id=group["group_id"],
            entity_bindings=bindings,
            assembly_type_names=type_names,
        )
        compiled = _compile_package(package, assemblies, role_capabilities, type_names)
        compiled_packages[compiled.package_ref] = compiled
        if group["group_id"] == "RED_CV18":
            projection = list(qualification.entity_binding_projection)
            first_index = next(i for i, row in enumerate(projection) if row[2] == "CSG_CN_Type055_Renhai")
            second_index = next(i for i, row in enumerate(projection) if row[2] == "CSG_CN_Type052D_Luyang3")
            first, second = projection[first_index], projection[second_index]
            pairs = dict(qualification.entity_bindings)
            pairs[first[0]] = second[1]
            pairs[second[0]] = first[1]
            projection[first_index] = (first[0], second[1], second[2], first[3], first[4], first[5])
            projection[second_index] = (second[0], first[1], first[2], second[3], second[4], second[5])
            qualification = replace(
                qualification,
                entity_bindings=tuple(sorted(pairs.items())),
                entity_bindings_digest=_digest(tuple(sorted(pairs.items()))),
                entity_binding_projection=tuple(projection),
            )
        qualifications.append(qualification)
    loader = _RecordingLoader()
    with pytest.raises(ForcePackageError, match="qualification_receipt_mismatch"):
        load_qualified_csg_scenario(
            loader,
            scenario=scenario,
            qualifications=qualifications,
            compiled_packages=compiled_packages,
            seed=3,
        )
    assert loader.calls == []


def test_csg_group_metadata_conflicts_reject_before_qualification() -> None:
    original = _compiled_scenario().instantiate()
    for mutator, expected in (
        (lambda data: data["meta"]["csg"]["groups"][0]["ships"][0]["entity_names"].clear(), "group_entity_metadata_mismatch"),
        (lambda data: data["meta"]["csg"]["groups"][0]["embarked_inventory"].append({"count": 1, "embarked_on": "missing"}), "inventory_host_unknown"),
    ):
        data = deepcopy(original)
        mutator(data)
        scenario = ScenarioCompiler.compile_data(data)
        with pytest.raises(ForcePackageError, match=expected):
            _minimal_qualification(scenario)


def test_csg_qualification_rejects_ambiguous_guide_frame() -> None:
    scenario = _compiled_scenario()
    scenario.merged_scenario_data["meta"]["csg"]["groups"][0]["guide"].clear()
    scenario.runtime_metadata.meta_config["csg"]["groups"][0]["guide"].clear()
    scenario = replace(scenario, semantic_digest="")
    with pytest.raises(ForcePackageError, match="csg_guide_frame_ambiguous"):
        _minimal_qualification(scenario)


def test_csg_qualification_rejects_malformed_group_container() -> None:
    scenario = _compiled_scenario()
    scenario.merged_scenario_data["meta"]["csg"]["groups"] = {}
    scenario.runtime_metadata.meta_config["csg"]["groups"] = {}
    scenario = replace(scenario, semantic_digest="")
    with pytest.raises(ForcePackageError, match="csg_groups_required"):
        _minimal_qualification(scenario)


def test_csg_loader_rejects_malformed_group_metadata_before_loader_mutation() -> None:
    scenario = _compiled_scenario()
    qualification = _minimal_qualification(scenario)
    compiled = _minimal_compiled_package()
    scenario.merged_scenario_data["meta"]["csg"]["groups"][0].pop("group_id")
    scenario.runtime_metadata.meta_config["csg"]["groups"][0].pop("group_id")
    scenario = replace(scenario, semantic_digest="")
    loader = _RecordingLoader()
    with pytest.raises(ForcePackageError, match="csg_group_metadata_invalid"):
        load_qualified_csg_scenario(
            loader,
            scenario=scenario,
            qualifications=[qualification],
            compiled_packages={compiled.package_ref: compiled},
        )
    assert loader.calls == []


def _qualified_full_scenario():
    source = ScenarioCompiler.compile_path(resolve_repo_path(
        "scenarios", "naval", "csg", "csg_s0_ford_vs_fujian_named_v1.json"
    ))
    # Do not mutate the compiler's cached path result in negative fixtures.
    scenario = ScenarioCompiler.compile_data(source.instantiate())
    qualifications = []
    compiled_packages = {}
    for group in scenario.instantiate()["meta"]["csg"]["groups"]:
        package, assemblies, roles, bindings, type_names = _full_package(group)
        compiled = _compile_package(package, assemblies, roles, type_names)
        compiled_packages[compiled.package_ref] = compiled
        qualifications.append(qualify_force_package_against_csg(
            package=package, packages={}, assemblies=assemblies, role_capabilities=roles,
            scenario=scenario, group_id=group["group_id"], entity_bindings=bindings,
            assembly_type_names=type_names,
        ))
    return scenario, qualifications, compiled_packages


@pytest.mark.parametrize("snapshot_mode", ["in_place", "without_semantic_digest", "recompiled"])
@pytest.mark.parametrize(
    "path, value",
    [
        (("entities", 0, "pos", 0), 999.0),
        (("meta", "csg", "geometry", "anchor", "latitude_deg"), 0.0),
        (("meta", "csg", "groups", 0, "guide", "axis_deg"), 45.0),
        (("meta", "csg", "groups", 0, "embarked_inventory", 0, "count"), 999),
        (("meta", "csg", "groups", 0, "embarked_inventory", 0, "embarked_on"), "missing"),
        (("meta", "csg", "groups", 0, "embarked_inventory", 0, "type"), "OtherAircraft"),
        (("entities", 0, "csg_member", "role"), "other_role"),
        (("entities", 0, "side"), "Red"),
        (("entities", 0, "csg_member", "member_id"), "other_member"),
        (("entities", 0, "csg_member", "group_id"), "other_group"),
        (("meta", "csg", "groups", 0, "ships", 0, "entity_names"), []),
        (("meta", "csg", "groups", 0, "side"), "Red"),
        (("meta", "qualification_note"), "changed after qualification"),
        (("environment", "max_steps"), 99),
    ],
    ids=[
        "position", "geometry", "guide", "inventory_count", "inventory_host", "inventory_type",
        "role", "side", "member_binding", "group_binding", "membership", "group_side",
        "scenario_metadata", "environment",
    ],
)
def test_between_phase_scenario_mutations_reject_even_with_fresh_replacement(
    snapshot_mode, path, value,
) -> None:
    scenario, qualifications, compiled_packages = _qualified_full_scenario()
    target = scenario.merged_scenario_data
    for key in path[:-1]:
        target = target[key]
    original = target.get(path[-1]) if isinstance(target, dict) else target[path[-1]]
    assert original != value
    target[path[-1]] = value
    if snapshot_mode == "without_semantic_digest":
        # Keep the duplicate CSG metadata coherent so the qualification snapshot
        # guard itself must detect drift, even on legacy compiler output.
        scenario.runtime_metadata.meta_config["csg"] = deepcopy(scenario.merged_scenario_data["meta"]["csg"])
        scenario = replace(scenario, semantic_digest="")
        assert scenario.is_fresh()
    elif snapshot_mode == "recompiled":
        scenario = ScenarioCompiler.compile_data(scenario.instantiate())
        assert scenario.is_fresh()
    else:
        assert not scenario.is_fresh()
    loader = _RecordingLoader()
    with pytest.raises(ForcePackageError):
        load_qualified_csg_scenario(
            loader, scenario=scenario, qualifications=qualifications,
            compiled_packages=compiled_packages,
        )
    assert loader.calls == []


@pytest.mark.parametrize(
    "mutator",
    [
        lambda c: replace(c, schema_version="other.schema"),
        lambda c: replace(c, entities=c.entities[:-1]),
        lambda c: replace(c, entities=(replace(c.entities[0], member_ref="other.assembly"), *c.entities[1:])),
        lambda c: replace(c, entities=(replace(c.entities[0], role="other_role"), *c.entities[1:])),
        lambda c: replace(c, entities=(replace(c.entities[0], side="Red"), *c.entities[1:])),
        lambda c: replace(c, entities=(replace(c.entities[0], provenance=("changed",)), *c.entities[1:])),
        lambda c: replace(c, entities=(replace(c.entities[0], package_ref="other@1"), *c.entities[1:])),
        lambda c: replace(c, package_instances=()),
        lambda c: replace(c, package_instances=(replace(c.package_instances[0], anchor_ref="other"),)),
        lambda c: replace(c, package_instances=(replace(c.package_instances[0], reference_frame="local_enu"),)),
        lambda c: replace(c, package_instances=(replace(c.package_instances[0], provenance_ref="changed"),)),
        lambda c: replace(c, assembly_type_bindings=()),
        lambda c: replace(c, relationships=(CompiledRelationship("communication", "a", "b", c.package_ref),)),
    ],
    ids=[
        "schema", "membership", "member_binding", "role", "side", "provenance", "package_owner",
        "package_graph", "anchor", "frame", "package_provenance", "native_type", "relationship",
    ],
)
def test_between_phase_package_mutations_reject_with_unchanged_identity(mutator) -> None:
    scenario, qualifications, compiled_packages = _qualified_full_scenario()
    compiled = compiled_packages[qualifications[0].package_ref]
    compiled_packages[compiled.package_ref] = mutator(compiled)
    loader = _RecordingLoader()
    with pytest.raises(ForcePackageError, match="compiled_package_identity_mismatch"):
        load_qualified_csg_scenario(
            loader, scenario=scenario, qualifications=qualifications,
            compiled_packages=compiled_packages,
        )
    assert loader.calls == []


@pytest.mark.parametrize(
    "field",
    [
        "package_identity_digest", "entity_bindings_digest", "scenario_digest",
        "embarked_inventory_digest", "geometry_digest", "compiled_relationships_digest",
    ],
)
def test_each_public_qualification_digest_remains_checked(field) -> None:
    scenario = _compiled_scenario()
    qualification = replace(_minimal_qualification(scenario), **{field: "0" * 64})
    compiled = _minimal_compiled_package()
    loader = _RecordingLoader()
    with pytest.raises(ForcePackageError):
        load_qualified_csg_scenario(
            loader, scenario=scenario, qualifications=[qualification],
            compiled_packages={compiled.package_ref: compiled},
        )
    assert loader.calls == []


@pytest.mark.parametrize("legacy", [False, True])
def test_csg_snapshot_digest_compatibility_and_loader_delegation(legacy) -> None:
    data = _scenario()
    data["meta"] = {"label": "海军资格"}
    scenario = ScenarioCompiler.compile_data(data)
    if legacy:
        scenario = replace(scenario, semantic_digest="")
    qualification = _minimal_qualification(scenario)
    assert qualification.scenario_digest == _digest(scenario.merged_scenario_data)
    assert qualification.entity_bindings_digest == _digest(qualification.entity_bindings)
    assert f"scenario.csg.geometry:{qualification.geometry_digest}" in qualification.evidence_refs
    compiled = _minimal_compiled_package()
    loader = _RecordingLoader()
    load_qualified_csg_scenario(
        loader, scenario=scenario, qualifications=[qualification],
        compiled_packages={compiled.package_ref: compiled}, seed=19,
    )
    assert loader.calls == [(scenario, 19)]
    published, _ = loader.calls[0]
    assert published is not scenario
    assert published.is_fresh()
    published.merged_scenario_data["entities"][0]["pos"][0] += 1
    assert qualification.snapshot.instantiate() == scenario.instantiate()


@pytest.mark.parametrize("phase", ["qualification", "publication"])
@pytest.mark.parametrize("dependency", ["mtime", "existence"])
def test_csg_freshness_dependency_checks_remain_required(phase, dependency) -> None:
    scenario = _compiled_scenario()
    qualification = _minimal_qualification(scenario)
    compiled = _minimal_compiled_package()
    if dependency == "mtime":
        scenario = replace(scenario, dependencies=(
            ScenarioDependency(resolve_repo_path(
                "scenarios", "naval", "csg", "csg_s0_ford_vs_fujian_named_v1.json"
            ), "source", -1),
            *(row for row in scenario.dependencies if row.role == "existence"),
        ))
    else:
        scenario = replace(scenario, dependencies=(
            *(row for row in scenario.dependencies if row.role != "existence"),
            ScenarioDependency(resolve_repo_path(
                "scenarios", "naval", "csg", "missing_oob_provenance.md"
            ), "existence"),
        ))
    loader = _RecordingLoader()
    with pytest.raises(ForcePackageError, match="csg_scenario_stale"):
        if phase == "qualification":
            _minimal_qualification(scenario)
        else:
            load_qualified_csg_scenario(
                loader, scenario=scenario, qualifications=[qualification],
                compiled_packages={compiled.package_ref: compiled},
            )
    assert loader.calls == []


@pytest.mark.parametrize(
    "path, value",
    [
        (("entities", 0, "pos", 0), 999.0),
        (("entities", 0, "csg_member", "group_id"), "other"),
        (("meta", "csg", "geometry", "anchor", "latitude_deg"), 0.0),
        (("meta", "csg", "groups", 0, "embarked_inventory", 0, "count"), 999),
        (("meta", "csg", "groups", 0, "ships", 0, "entity_names", 0), "other"),
        (("meta", "qualification_note"), "changed"),
        (("environment", "max_steps"), 99),
    ],
)
def test_issued_snapshot_rejects_direct_nested_mutation(path, value) -> None:
    scenario, qualifications, _ = _qualified_full_scenario()
    snapshot = qualifications[0].snapshot
    original = scenario.instantiate()
    target = snapshot.merged_scenario_data
    for key in path[:-1]:
        target = target[key]
    with pytest.raises(TypeError):
        target[path[-1]] = value
    exported = snapshot.instantiate()
    exported["entities"][0]["pos"][0] += 1
    assert snapshot.instantiate() == original
    assert snapshot.is_fresh() and scenario.is_fresh()
    assert ScenarioCompiler.compile_data(snapshot.instantiate()).is_fresh()


def test_qualification_groups_share_one_seal_and_require_owner_receipts() -> None:
    scenario, qualifications, compiled_packages = _qualified_full_scenario()
    snapshot = qualifications[0].snapshot
    assert all(q.snapshot is snapshot for q in qualifications)
    assert snapshot.is_fresh()
    # The seal has no writable state; a new facade has no owner receipt.
    with pytest.raises(AttributeError):
        object.__setattr__(snapshot, "scenario_digest", "0" * 64)
    forged = CsgScenarioSnapshot()
    assert not forged.is_fresh()
    loader = _RecordingLoader()
    with pytest.raises(ForcePackageError, match="qualification_snapshot_mismatch"):
        load_qualified_csg_scenario(
            loader, scenario=scenario,
            qualifications=[replace(q, snapshot=forged) for q in qualifications],
            compiled_packages=compiled_packages,
        )
    assert loader.calls == []


@pytest.mark.parametrize("dependency", ["source", "import", "provenance"])
def test_issued_snapshot_rejects_real_disk_drift_before_publication(tmp_path, dependency) -> None:
    import json
    import os

    source = tmp_path / "scenario.json"
    source.write_text(json.dumps(_scenario()), encoding="utf-8")
    scenario = ScenarioCompiler.compile_path(str(source))
    tracked = tmp_path / "dependency.json"
    tracked.write_text("{}", encoding="utf-8")
    if dependency == "import":
        scenario = replace(scenario, dependencies=(
            *scenario.dependencies, ScenarioDependency(str(tracked), "import", tracked.stat().st_mtime_ns),
        ))
    elif dependency == "provenance":
        scenario = replace(scenario, dependencies=(
            *scenario.dependencies, ScenarioDependency(str(tracked), "existence"),
        ))
    qualification = _minimal_qualification(scenario)
    compiled = _minimal_compiled_package()
    assert scenario.is_fresh() and qualification.snapshot.is_fresh()
    if dependency == "provenance":
        tracked.unlink()
    else:
        changed = source if dependency == "source" else tracked
        stat = changed.stat()
        os.utime(changed, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000_000))
    assert not scenario.is_fresh()
    assert not qualification.snapshot.is_fresh()
    loader = _RecordingLoader()
    with pytest.raises(ForcePackageError, match="csg_scenario_stale"):
        load_qualified_csg_scenario(
            loader, scenario=scenario, qualifications=[qualification],
            compiled_packages={compiled.package_ref: compiled},
        )
    assert loader.calls == []


def benchmark_csg_qualification(baseline_revision: str, samples: int = 30) -> dict:
    """Manual full native benchmark, alternating revisions without timed tracing.

    Counts are real SHA payload computations and positive net retained Python
    allocation blocks (not cumulative allocations); peak bytes exclude native
    allocations. Compilation, package fixtures and database loading are untimed.
    """
    import ast
    from collections import Counter
    import gc
    from pathlib import Path
    import statistics
    import subprocess
    import sys
    import time
    import tracemalloc
    from types import ModuleType
    from unittest.mock import patch

    import python.scenario.compiler.service as service
    import python.scenario.force_package_csg_adapter as current
    from python.scenario.force_package import CompiledForcePackage

    path = "python/scenario/force_package_csg_adapter.py"
    before_source = subprocess.check_output(
        ["git", "show", f"{baseline_revision}:{path}"], text=True, encoding="utf-8",
    )
    baseline = ModuleType("python.scenario._csg_benchmark_baseline")
    sys.modules[baseline.__name__] = baseline
    exec(compile(before_source, path, "exec"), baseline.__dict__)
    report = {}
    for stem in ("csg_s0_ford_vs_fujian_named_v1", "csg_s0_ford_mirror_v1"):
        scenario = ScenarioCompiler.compile_path(resolve_repo_path("scenarios", "naval", "csg", f"{stem}.json"))
        inputs, compiled_packages = [], {}
        for group in scenario.instantiate()["meta"]["csg"]["groups"]:
            package, assemblies, roles, bindings, types = _full_package(group)
            compiled = _compile_package(package, assemblies, roles, types)
            compiled_packages[compiled.package_ref] = compiled
            inputs.append(dict(
                package=package, packages={}, assemblies=assemblies, role_capabilities=roles,
                scenario=scenario, group_id=group["group_id"], entity_bindings=bindings,
                assembly_type_names=types,
            ))
        adapter = create_scenario_runtime_adapter(1)
        assert adapter.load_database(resolve_repo_path("examples", "config", "database"))

        def run(bridge, seed):
            loader = adapter.make_scenario_loader(0)
            qualifications = [bridge.qualify_force_package_against_csg(**kw) for kw in inputs]
            bridge.load_qualified_csg_scenario(
                loader, scenario=scenario, qualifications=qualifications,
                compiled_packages=compiled_packages, seed=seed,
            )
            return loader

        versions = {"mutable_pair": baseline, "sealed_snapshot": current}
        elapsed = {name: [] for name in versions}
        cpu = {name: [] for name in versions}
        for bridge in versions.values():
            for seed in (3, 19):
                run(bridge, seed)
        for i in range(samples):
            for name in tuple(versions)[::1 if i % 2 else -1]:
                start, cpu_start = time.perf_counter(), time.process_time()
                run(versions[name], (3, 19)[i % 2])
                cpu[name].append(time.process_time() - cpu_start)
                elapsed[name].append(time.perf_counter() - start)
        report[stem] = {}
        for name, bridge in versions.items():
            counts = Counter()

            def counted(fn, key):
                def call(*args, **kwargs):
                    counts[key] += 1
                    return fn(*args, **kwargs)
                return call

            with (
                patch.object(bridge, "_digest", counted(bridge._digest, "bridge_hash")),
                patch.object(service, "_scenario_semantic_digest", counted(service._scenario_semantic_digest, "scenario_hash")),
                patch.object(CompiledForcePackage, "_calculate_identity_digest", counted(CompiledForcePackage._calculate_identity_digest, "package_hash")),
            ):
                run(bridge, 3)
            gc.collect()
            tracemalloc.start()
            before = tracemalloc.take_snapshot()
            loaded = run(bridge, 19)
            after = tracemalloc.take_snapshot()
            _, peak = tracemalloc.get_traced_memory()
            tracemalloc.stop()
            assert loaded.entities
            report[stem][name] = dict(
                samples=samples, perf_counter_median_ms=statistics.median(elapsed[name]) * 1000,
                process_cpu_mean_ms=statistics.mean(cpu[name]) * 1000, hashes=dict(counts),
                retained_positive_blocks=sum(max(0, s.count_diff) for s in after.compare_to(before, "lineno")),
                traced_peak_bytes=peak,
            )
    for name, source in (("mutable_pair", before_source), ("sealed_snapshot", Path(current.__file__).read_text(encoding="utf-8"))):
        tree = ast.parse(source)
        load = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "load_qualified_csg_scenario")
        report[name] = dict(adapter_lines=len(source.splitlines()), publication_lines=load.end_lineno - load.lineno + 1)
    return report

# Independently authored organization: no rows are read from compiled CSG data.
_FORD_AUTHORED = (
    ("flagship", "cvn78", "CSG_US_CVN-78_Gerald_R_Ford", "carrier"),
    ("screen/alpha", "ddg96", "CSG_US_DDG-51_Flight_IIA", "escort_aaw"),
    ("screen/bravo", "ddg81", "CSG_US_DDG-51_Flight_IIA", "escort_aaw"),
    ("screen/charlie", "ddg72", "CSG_US_DDG-51_Flight_II", "escort_asw"),
    ("screen/delta", "ddg_fill", "CSG_US_DDG-51_Flight_IIA", "escort_aaw"),
    ("subsurface", "ssn", "CSG_US_SSN_Virginia_Block_III_IV", "ssn"),
    ("sustainment", "tao", "CSG_US_T-AO-205_John_Lewis", "logistics"),
)


def _authored_ford():
    import json
    from pathlib import Path

    from python.content.platform_blueprint import (
        LegacyUnitProjection, ModuleRecord, ModuleSelection, PlatformBlueprint,
        bind_native_platform_definition, resolve_platform_assembly,
    )

    from echelon_forge_sdk.composition.values import thaw_json_value

    records = {}
    for path in Path(resolve_repo_path("examples", "config", "database")).rglob("*.json"):
        data = json.loads(path.read_text(encoding="utf-8"))
        rows = data.get("units", [data]) if isinstance(data, dict) else data
        for row in rows:
            if isinstance(row, dict) and row.get("name") in {r[2] for r in _FORD_AUTHORED}:
                records[row["name"]] = row
    assemblies, types, refs = {}, {}, {}
    for name in sorted({row[2] for row in _FORD_AUTHORED}):
        definition = records[name]
        # Bounded unchanged-hull import. Native database/factory retain all
        # propulsion, sensors, weapons and physical validation responsibilities.
        module = ModuleRecord(
            f"rfc237.{name}.hull", "hull", frozenset({"mobility"}),
            content_digest=_digest(definition), native_ref=name,
            evidence_refs=(f"maintained-unit:{name}",),
        )
        blueprint = PlatformBlueprint(
            f"rfc237.{name}", "1", definition["type"], (("hull", "hull"),),
            required_capabilities=frozenset({"mobility"}),
        )
        plan = resolve_platform_assembly(
            assembly_id=f"rfc237.{name}@1:{_digest(definition)}",
            blueprint=blueprint, modules={"hull": module},
            selections=(ModuleSelection("hull", "hull"),),
        )
        bound = bind_native_platform_definition(
            plan=plan, blueprint=blueprint, modules={"hull": module},
            projection=LegacyUnitProjection(
                plan.blueprint_ref, definition, slot_paths=(("hull", "name"),),
            ),
        )
        assert thaw_json_value(bound.definition) == definition
        refs[name] = plan.assembly_id
        assemblies[plan.assembly_id] = AssemblyReference(
            plan.assembly_id, "Blue", frozenset(plan.capabilities),
        )
        types[plan.assembly_id] = name
    common = dict(reference_frame="geodetic", anchor_ref="BLUE_CSG12")
    screen = ForcePackage(
        "community.ford.screen", "1", "Blue",
        tuple(PackageMember(path.split("/")[1], "assembly", refs[name], role)
              for path, _, name, role in _FORD_AUTHORED if path.startswith("screen/")),
        **common,
    )
    root = ForcePackage(
        "community.ford.task_group", "1", "Blue",
        (PackageMember("screen", "package", screen.ref, "screen"),
         *(PackageMember(path, "assembly", refs[name], role)
           for path, _, name, role in _FORD_AUTHORED if "/" not in path)),
        relationships=(PackageRelationship("membership", "flagship", "screen"),),
        **common,
    )
    bindings = {f"{root.package_id}/{path}": f"BLUE_CSG12__{member}"
                for path, member, _, _ in _FORD_AUTHORED}
    roles = {role: frozenset({"mobility"}) for *_, role in _FORD_AUTHORED}
    roles["screen"] = frozenset({"mobility"})
    return root, {screen.ref: screen}, assemblies, roles, bindings, types


@pytest.mark.parametrize("seed", [3, 19])
def test_independent_authored_blueprint_package_converges_through_native_facade(seed) -> None:
    import json
    from pathlib import Path

    source = resolve_repo_path("scenarios", "naval", "csg", "csg_s0_ford_vs_fujian_named_v1.json")
    package, packages, assemblies, roles, bindings, types = _authored_ford()
    inputs = dict(packages=packages, assemblies=assemblies, role_capabilities=roles,
                  assembly_type_names=types)
    compiled = compile_force_package(package, **inputs)
    reordered = compile_force_package(
        replace(package, members=tuple(reversed(package.members))),
        **{**inputs, "packages": {ref: replace(child, members=tuple(reversed(child.members)))
                                  for ref, child in reversed(tuple(packages.items()))}},
    )
    assert reordered.as_dict() == compiled.as_dict()
    assert set(bindings) == {entity.entity_id for entity in compiled.entities}
    # Lower authored content references into the maintained Naval layout input.
    # The fixture supplies stations and inventory; ForcePackage supplies hulls.
    authored = json.loads(Path(source).read_text(encoding="utf-8"))
    by_name = {bindings[e.entity_id]: e for e in compiled.entities}
    for row in authored["groups"][0]["members"]:
        entity = by_name.get(f"BLUE_CSG12__{row['member_id']}")
        if entity is not None:
            row.update(type=types[entity.member_ref], role=entity.role)
    scenario = ScenarioCompiler.compile_data(authored)
    legacy = ScenarioCompiler.compile_path(source)
    assert scenario.instantiate() == legacy.instantiate()
    assert scenario.semantic_digest == legacy.semantic_digest
    qualifications = [qualify_force_package_against_csg(
        package=package, packages=packages, assemblies=assemblies, role_capabilities=roles,
        assembly_type_names=types, entity_bindings=bindings, scenario=scenario, group_id="BLUE_CSG12",
    )]
    assert qualifications[0] == qualify_force_package_against_csg(
        package=replace(package, members=tuple(reversed(package.members))),
        packages=packages, assemblies=assemblies, role_capabilities=roles,
        assembly_type_names=types, entity_bindings=dict(reversed(tuple(bindings.items()))),
        scenario=scenario, group_id="BLUE_CSG12",
    )
    compiled_packages = {compiled.package_ref: compiled}
    red = scenario.instantiate()["meta"]["csg"]["groups"][1]
    p, a, r, b, t = _full_package(red)
    red_compiled = _compile_package(p, a, r, t)
    compiled_packages[p.ref] = red_compiled
    qualifications.append(qualify_force_package_against_csg(
        package=p, packages={}, assemblies=a, role_capabilities=r,
        entity_bindings=b, assembly_type_names=t, scenario=scenario, group_id=red["group_id"],
    ))
    adapter = create_scenario_runtime_adapter(1)
    assert adapter.load_database(resolve_repo_path("examples", "config", "database"))
    loader = adapter.make_scenario_loader(0)
    load_qualified_csg_scenario(loader, scenario=scenario, qualifications=qualifications,
                                compiled_packages=compiled_packages, seed=seed)
    snapshot = scenario.instantiate()
    assert {key: loader.scenario_data[key] for key in snapshot} == snapshot
    assert loader._compiled_runtime_metadata.meta_config["csg"] == snapshot["meta"]["csg"]
    for entity in snapshot["entities"]:
        assert tuple(loader.sim.get_unit_position(int(loader.entities[entity["name"]]))) == pytest.approx(entity["pos"])
    # This is privileged spectator evidence, never an agent observation payload.
    reference = capture_csg_replay(source, seed=seed, max_steps=2)
    for frame in reference["frames"]:
        if frame["tick"]:
            loader.sim.step()
        assert _csg_replay_unit_frame(loader.sim, loader) == frame["units"]
    assert qualifications[0].relationship_edges == (
        ("membership", f"{package.package_id}/flagship", f"{package.package_id}/screen"),
    )
    assert snapshot.get("task_order") == legacy.instantiate().get("task_order")
    assert snapshot.get("mission_command") == legacy.instantiate().get("mission_command")
    assert "force_package" not in loader.scenario_data


@pytest.mark.parametrize("case, diagnostic", [
    ("duplicate", "force.member_id_duplicate:packages.qualification.csg@1.members.BLUE_CSG12__cvn78.member_id"),
    ("assembly", "force.assembly_unknown:members.qualification.csg.BLUE_CSG12__cvn78"),
    ("subpackage", "force.package_unknown:members.qualification.csg.BLUE_CSG12__cvn78"),
    ("cycle", "force.membership_cycle:packages.qualification.csg@1"),
    ("side", "force.side_conflict:members.qualification.csg.BLUE_CSG12__cvn78"),
    ("frame", "force.frame_anchor_conflict:members.qualification.csg.child"),
    ("capability", "force.role_capability_missing:members.qualification.csg.BLUE_CSG12__cvn78"),
    ("authority", "force.command_authority_unauthorized:relationships.qualification.csg/BLUE_CSG12__cvn78->qualification.csg/BLUE_CSG12__cvn78"),
])
def test_force_package_negative_controls_reject_before_publication(case, diagnostic) -> None:
    package, assemblies = _package()
    member = package.members[0]
    loader = _RecordingLoader()
    scenario = _compiled_scenario()
    packages = {}
    with pytest.raises(ForcePackageError) as rejected:
        if case == "duplicate":
            package = replace(package, members=(member, member))
        elif case in {"assembly", "subpackage", "cycle"}:
            kind = "assembly" if case == "assembly" else "package"
            ref = package.ref if case == "cycle" else "missing@1"
            package = replace(package, members=(replace(member, ref_kind=kind, ref=ref),))
        elif case == "side":
            package = replace(package, members=(replace(member, side="Red"),))
        elif case == "frame":
            child = replace(package, package_id="child", reference_frame="local_enu")
            packages[child.ref] = child
            package = replace(package, members=(PackageMember("child", "package", child.ref, "carrier"),))
        elif case == "capability":
            assemblies = {SHIP_TYPE: replace(assemblies[SHIP_TYPE], capabilities=frozenset())}
        elif case == "authority":
            package = replace(package, relationships=(PackageRelationship("task_authority", member.member_id, member.member_id),))
        qualification = qualify_force_package_against_csg(
            package=package, packages=packages, assemblies=assemblies,
            role_capabilities={"carrier": frozenset({"mobility"})}, scenario=scenario,
            group_id="BLUE_CSG12", assembly_type_names={SHIP_TYPE: SHIP_TYPE},
            entity_bindings={"qualification.csg/BLUE_CSG12__cvn78": "BLUE_CSG12__cvn78"},
        )
        loader.load_compiled_scenario(qualification.snapshot, seed=3)
    assert diagnostic in str(rejected.value).split("; ")
    assert loader.calls == []
    assert scenario.is_fresh()


def test_qualification_digest_values_preserve_pre_migration_owner_bytes() -> None:
    # Pin identical, already expanded identity input before checking the
    # historical owner-byte contract. Live fixture construction can depend on
    # platform floating-point evaluation. This fixture was captured from accepted
    # K4 9d75aa3b using the original test and independently verified against the
    # original 928e315 scenario digest. Do not regenerate it from the candidate.
    raw = (Path(__file__).parent / "fixtures" / "qualification_owner_identity_v1.json").read_bytes()
    expected_scenario_digest = "4e29a61761755e5db3e7051ff3dc912ac9ae9ef0e6cf3e37a3c5293e59fd2cb7"
    assert hashlib.sha256(raw).hexdigest() == expected_scenario_digest
    scenario = ScenarioCompiler.compile_data(json.loads(raw))
    actual_bytes = json.dumps(
        scenario.instantiate(), ensure_ascii=False, sort_keys=True,
        separators=(",", ":"), allow_nan=False,
    ).encode("utf-8")
    assert actual_bytes == raw
    qualification = _minimal_qualification(scenario)
    # All six pre-migration owner identities remain separately and exactly pinned
    # for the same admitted input; none is replaced by a platform allowlist.
    assert qualification.package_identity_digest == "ed2a00125eca191c631ce0e3c909aad0a9c7ded0a0638b29a07cb25e27b8003d"
    assert qualification.entity_bindings_digest == "3ca8c8f9873f0b61500318dff45c527676c7e22e15430c95bcb38520d707f50d"
    assert qualification.scenario_digest == expected_scenario_digest
    assert qualification.geometry_digest == "c503165616ea6bf2de058cee1bdea0b0669f3468a075b0023001e12f080fdaf6"
    assert qualification.embarked_inventory_digest == "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    assert qualification.compiled_relationships_digest == "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"


def test_qualification_live_scenario_digest_matches_independent_canonical_bytes(record_testsuite_property) -> None:
    # Keep the real live compile/qualification path under test in addition to
    # the literal historical input. Independently construct canonical bytes
    # rather than using either production digest helper as the oracle.
    scenario = _compiled_scenario()
    actual_bytes = json.dumps(
        scenario.instantiate(), ensure_ascii=False, sort_keys=True,
        separators=(",", ":"), allow_nan=False,
    ).encode("utf-8")
    expected = hashlib.sha256(actual_bytes).hexdigest()
    qualification = _minimal_qualification(scenario)
    record_testsuite_property("qualification_live_compiled_input_sha256", expected)
    assert scenario.semantic_digest == expected
    assert qualification.scenario_digest == expected
    assert scenario.is_fresh()

    # Independent live-input parity check: a platform-dependent floating-point
    # last-bit difference must not hide a structural or meaningful value drift.
    # This tolerance belongs ONLY to live numerical behavior, never to either
    # canonical encoding or the six exact historical identities above.
    frozen = json.loads(
        (Path(__file__).parent / "fixtures" / "qualification_owner_identity_v1.json").read_bytes()
    )
    float_pairs = []

    def compare_values(live, historical):
        assert type(live) is type(historical)
        if isinstance(live, dict):
            assert live.keys() == historical.keys()
            for key in live:
                compare_values(live[key], historical[key])
        elif isinstance(live, list):
            assert len(live) == len(historical)
            for actual, original in zip(live, historical):
                compare_values(actual, original)
        elif isinstance(live, float):
            assert math.isfinite(live) and math.isfinite(historical)
            float_pairs.append((live, historical))
        else:
            assert live == historical

    compare_values(scenario.instantiate(), frozen)
    record_testsuite_property(
        "qualification_live_changed_float_leaves", sum(actual != original for actual, original in float_pairs)
    )
    record_testsuite_property(
        "qualification_live_max_absolute_float_delta",
        max((abs(actual - original) for actual, original in float_pairs), default=0.0),
    )
    for actual, original in float_pairs:
        assert actual == pytest.approx(original, rel=1e-12, abs=1e-9)


def test_csg_binding_coverage_preserves_phase_order_and_injective_policy() -> None:
    scenario = ScenarioCompiler.compile_path(resolve_repo_path(
        "scenarios", "naval", "csg", "csg_s0_ford_vs_fujian_named_v1.json",
    ))
    group = next(row for row in scenario.merged_scenario_data["meta"]["csg"]["groups"] if len(row["ships"]) > 1)
    package, assemblies, roles, bindings, types = _full_package(group)
    first, second = tuple(bindings)[:2]
    cases = (
        ({**bindings, "extra_slot": "unknown"}, "force.csg_binding_scope_mismatch:entity_bindings"),
        ({**bindings, second: bindings[first]}, "force.csg_binding_duplicate:entity_bindings"),
        ({**bindings, first: "unknown"}, "force.csg_entity_set_mismatch:entity_bindings"),
        ({**bindings, first: "unknown", second: "unknown"}, "force.csg_binding_duplicate:entity_bindings"),
        ({**bindings, first: 1, second: 1}, "force.csg_binding_duplicate:entity_bindings"),
    )
    for invalid, expected in cases:
        with pytest.raises(ForcePackageError) as exc:
            qualify_force_package_against_csg(
                package=package, packages={}, assemblies=assemblies, role_capabilities=roles,
                scenario=scenario, group_id=group["group_id"], entity_bindings=invalid, assembly_type_names=types,
            )
        assert str(exc.value) == expected


def test_csg_duplicate_names_and_groups_preserve_owner_error_before_publication() -> None:
    for duplicate, expected in (
        ("entity", "force.csg_entity_name_duplicate"),
        ("group", "force.csg_group_unknown_or_duplicate:groups"),
    ):
        scenario = _compiled_scenario()
        data = scenario.merged_scenario_data
        if duplicate == "entity":
            data["entities"].append(deepcopy(data["entities"][0]))
        else:
            data["meta"]["csg"]["groups"].append(deepcopy(data["meta"]["csg"]["groups"][0]))
            scenario.runtime_metadata.meta_config["csg"] = deepcopy(data["meta"]["csg"])
        scenario = replace(scenario, semantic_digest="")
        with pytest.raises(ForcePackageError) as exc:
            _minimal_qualification(scenario)
        assert str(exc.value) == expected


def test_csg_compiled_package_coverage_rejects_wrong_or_extra_refs_without_mutating_loader() -> None:
    scenario = _compiled_scenario()
    qualification = _minimal_qualification(scenario)
    compiled = _minimal_compiled_package()
    loader = _RecordingLoader()
    for packages in ({"wrong@1": compiled}, {compiled.package_ref: compiled, "extra@1": compiled}):
        with pytest.raises(ForcePackageError) as exc:
            load_qualified_csg_scenario(
                loader, scenario=scenario, qualifications=[qualification], compiled_packages=packages,
            )
        assert str(exc.value) == "force.csg_compiled_package_scope_mismatch"
        assert loader.calls == []
