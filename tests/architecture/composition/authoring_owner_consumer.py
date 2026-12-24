"""Outside-checkout production-wheel consumer of maintained authoring owners.

The source generator manifests are explicit data inputs, not imported code.
The installed package owns registration/plan resolution and document compilation.
The positional source root is the verified sdist extraction used for the wheel;
an OS-converted working checkout is not its byte-identity reference.
No domain execution or generated-output population is introduced here.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib
import importlib.util
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import zipfile


# Exact maintainer-adjudicated test expectation shared by the two artifact probes.
REPOSITORY_ONLY_RESOURCES = (
    "examples/config/training/active/air_combat/air_combat_1v1_f16c_scripted_red_tg_p7_target_geometry_proxy_world_batch_probe_32k_v1.json",
    "examples/config/training/active/air_combat/air_combat_1v1_f16c_scripted_red_tg_p7_target_geometry_proxy_world_batch_probe_v1.json",
    "docs/systems/effects/reviews/f16c_target_geometry_20260614/review_packets/f16c_20260611/target_geometry_training_proxy_database_20260613.json",
    # Individually adjudicated historical review-packet records; no broad directory rule.
    "docs/systems/effects/reviews/f16c_target_geometry_20260614/review_packets/f16c_20260611/target_geometry_training_proxy_database_20260613/aircraft/modules/engines/al_41f1s.json",
    "docs/systems/effects/reviews/f16c_target_geometry_20260614/review_packets/f16c_20260611/target_geometry_training_proxy_database_20260613/aircraft/modules/engines/f110_ge_129.json",
    "docs/systems/effects/reviews/f16c_target_geometry_20260614/review_packets/f16c_20260611/target_geometry_training_proxy_database_20260613/aircraft/modules/ew_suites/gen4_standard.json",
    "docs/systems/effects/reviews/f16c_target_geometry_20260614/review_packets/f16c_20260611/target_geometry_training_proxy_database_20260613/aircraft/modules/rcs_profiles/fighter_lo.json",
    "docs/systems/effects/reviews/f16c_target_geometry_20260614/review_packets/f16c_20260611/target_geometry_training_proxy_database_20260613/aircraft/modules/rcs_profiles/fighter_standard.json",
    "docs/systems/effects/reviews/f16c_target_geometry_20260614/review_packets/f16c_20260611/target_geometry_training_proxy_database_20260613/aircraft/modules/sensors/an_apg_68.json",
    "docs/systems/effects/reviews/f16c_target_geometry_20260614/review_packets/f16c_20260611/target_geometry_training_proxy_database_20260613/aircraft/modules/sensors/irbis_e.json",
    "docs/systems/effects/reviews/f16c_target_geometry_20260614/review_packets/f16c_20260611/target_geometry_training_proxy_database_20260613/aircraft/units/e3_sentry.json",
    "docs/systems/effects/reviews/f16c_target_geometry_20260614/review_packets/f16c_20260611/target_geometry_training_proxy_database_20260613/aircraft/units/f16c_block50.json",
    "docs/systems/effects/reviews/f16c_target_geometry_20260614/review_packets/f16c_20260611/target_geometry_training_proxy_database_20260613/aircraft/units/mh60r_mvp.json",
    "docs/systems/effects/reviews/f16c_target_geometry_20260614/review_packets/f16c_20260611/target_geometry_training_proxy_database_20260613/aircraft/units/mq9_reaper.json",
    "docs/systems/effects/reviews/f16c_target_geometry_20260614/review_packets/f16c_20260611/target_geometry_training_proxy_database_20260613/aircraft/units/su35s_flanker_e.json",
    "docs/systems/effects/reviews/f16c_target_geometry_20260614/review_packets/f16c_20260611/target_geometry_training_proxy_database_20260613/damage/vulnerability_evidence/a2_synthetic_f16_aim120_placeholder.json",
    "docs/systems/effects/reviews/f16c_target_geometry_20260614/review_packets/f16c_20260611/target_geometry_training_proxy_database_20260613/damage/vulnerability_evidence/a2_vulnerability_evidence_schema_fixture.json",
    "docs/systems/effects/reviews/f16c_target_geometry_20260614/review_packets/f16c_20260611/target_geometry_training_proxy_database_20260613/facilities/generic_airbase.json",
    "docs/systems/effects/reviews/f16c_target_geometry_20260614/review_packets/f16c_20260611/target_geometry_training_proxy_database_20260613/ground/units/ground_platoon_mvp.json",
    "docs/systems/effects/reviews/f16c_target_geometry_20260614/review_packets/f16c_20260611/target_geometry_training_proxy_database_20260613/ships/modules/sensors/an_sps_67_v_surface_search.json",
    "docs/systems/effects/reviews/f16c_target_geometry_20260614/review_packets/f16c_20260611/target_geometry_training_proxy_database_20260613/ships/modules/sensors/an_spy_1d_volume_search_mvp.json",
    "docs/systems/effects/reviews/f16c_target_geometry_20260614/review_packets/f16c_20260611/target_geometry_training_proxy_database_20260613/ships/modules/sensors/an_sqq_89_passive_hull_sonar_mvp.json",
    "docs/systems/effects/reviews/f16c_target_geometry_20260614/review_packets/f16c_20260611/target_geometry_training_proxy_database_20260613/ships/modules/sensors/civil_navigation_surface_radar.json",
    "docs/systems/effects/reviews/f16c_target_geometry_20260614/review_packets/f16c_20260611/target_geometry_training_proxy_database_20260613/ships/modules/sensors/slq_32_passive_esm_mvp.json",
    "docs/systems/effects/reviews/f16c_target_geometry_20260614/review_packets/f16c_20260611/target_geometry_training_proxy_database_20260613/ships/units/ddg51_flight_i_asw_helo_mvp.json",
    "docs/systems/effects/reviews/f16c_target_geometry_20260614/review_packets/f16c_20260611/target_geometry_training_proxy_database_20260613/ships/units/ddg51_flight_i_uss_arleigh_burke.json",
    "docs/systems/effects/reviews/f16c_target_geometry_20260614/review_packets/f16c_20260611/target_geometry_training_proxy_database_20260613/ships/units/kilo_class_mvp.json",
    "docs/systems/effects/reviews/f16c_target_geometry_20260614/review_packets/f16c_20260611/target_geometry_training_proxy_database_20260613/ships/units/red_surface_combatant_minimal.json",
    "docs/systems/effects/reviews/f16c_target_geometry_20260614/review_packets/f16c_20260611/target_geometry_training_proxy_database_20260613/ships/units/take1_usns_lewis_and_clark.json",
    "docs/systems/effects/reviews/f16c_target_geometry_20260614/review_packets/f16c_20260611/target_geometry_training_proxy_database_20260613/weapons/air_to_air/aim_120c.json",
    "docs/systems/effects/reviews/f16c_target_geometry_20260614/review_packets/f16c_20260611/target_geometry_training_proxy_database_20260613/weapons/air_to_air/aim_9x.json",
    "docs/systems/effects/reviews/f16c_target_geometry_20260614/review_packets/f16c_20260611/target_geometry_training_proxy_database_20260613/weapons/air_to_air/r77_1.json",
    # Joint owner/release disposition: preserved source verification fixture.
    "docs/domains/air/work/active/ew_completion/artifacts/ew_named_terminal_acceptance_20261007.json",
)


def _sha256(path: Path) -> str:
    from echelon_forge_sdk.composition.byte_facts import raw_file_facts

    return raw_file_facts(path)[0]


def _linux_backend_paths(maps: str) -> set[Path]:
    loaded = set()
    for line in maps.splitlines():
        # The five leading fields are fixed; the pathname may contain spaces.
        fields = line.split(maxsplit=5)
        if len(fields) != 6:
            continue
        mapped_path = fields[5]
        deleted = mapped_path.endswith(" (deleted)")
        path_text = mapped_path.removesuffix(" (deleted)") if deleted else mapped_path
        if Path(path_text).name != "libef_facade_backend.so":
            continue
        if deleted:
            raise ValueError(f"loaded backend mapping is deleted: {mapped_path}")
        loaded.add(Path(path_text).resolve())
    return loaded


def main(repo: Path, wheel: Path, manifests: Path, receipt: Path, *,
         sdk_wheel: Path, sdk_receipt: Path) -> None:
    from importlib.metadata import distribution
    import echelon_forge_sdk as sdk_package
    import python as installed_package
    import ef_py
    from echelon_forge_sdk.composition.byte_facts import raw_file_facts
    from python.content.platform_blueprint import (
        HardpointContract, LoadoutSelection, ModuleRecord, ModuleSelection,
        PlatformBlueprint, resolve_platform_assembly,
    )
    from python.content.unit_loadout import find_unit_record
    from python.experiment.resolved_input_lock import project_compiled_scenario_dependencies
    from python.scenario.compiler import ScenarioCompiler, ScenarioDependency, service
    from python.scenario.environment_substrate import (
        build_deterministic_environment_fixture, project_manifest_to_world_zone_projection,
        validate_environment_manifest,
    )
    from python.scenario.resource_paths import UnsafeResourcePath, portable_resource_path
    from python.tasking_contracts.common import decision_registry

    package_root = Path(installed_package.__file__).resolve().parent.parent
    sdk_root = Path(sdk_package.__file__).resolve().parent.parent
    sdk = json.loads(sdk_receipt.read_text(encoding="utf-8"))
    sdk_dist = distribution("echelon-forge-consumer-sdk")
    direct = json.loads(sdk_dist.read_text("direct_url.json") or "{}")
    assert sdk["sdk_archive_scope"] == "passed"
    assert sdk_root == package_root and sdk_dist.version == sdk["version"]
    assert _sha256(sdk_wheel) == sdk["wheel_sha256"] == direct["archive_info"]["hashes"]["sha256"]
    assert sys.flags.isolated, "invoke with python -I"
    assert package_root.is_relative_to(Path(sys.prefix).resolve()), package_root
    assert not package_root.is_relative_to(repo)
    assert not Path.cwd().resolve().is_relative_to(repo)
    extension = Path(ef_py.__file__).resolve()
    assert extension.is_relative_to(package_root), extension
    assert importlib.util.find_spec("ef_py_diagnostics") is None
    assert not hasattr(ef_py, "_replace_ground_terrain_for_testing")
    assert not hasattr(decision_registry, "LegacyPolicyAdapter")

    results: dict[str, object] = {}
    source_modules = (
        "echelon_forge_sdk.composition.byte_facts", "echelon_forge_sdk.composition.values",
        "python.content.platform_blueprint", "python.content.unit_loadout",
        "python.experiment.resolved_input_lock", "python.scenario.compiler.service",
        "python.scenario.compiler.merge", "python.scenario.resource_paths",
        "python.tasking_contracts.common.decision_registry",
        "python.experiment.air_combat_matrix", "python.experiment.cooperative_flight_matrix",
        "python.scenario.environment_substrate.derived_products",
        "python.scenario.environment_substrate.projection",
        "python.scenario.environment_substrate.projection_setup",
        "python.scenario.environment_substrate._eastern_plain_fixture_data",
    )
    with zipfile.ZipFile(wheel) as archive, zipfile.ZipFile(sdk_wheel) as sdk_archive:
        assert archive.testzip() is None
        assert archive.read(extension.relative_to(package_root).as_posix()) == extension.read_bytes()
        names = archive.namelist()
        assert len(names) == len(set(names))
        assert not any(n.startswith(("tools/", "tests/", "sdk/", "ef_py_diagnostics")) for n in names)
        # The source-only research files retain their original references; neither
        # the configurations nor the historical record are installed resources.
        assert not set(REPOSITORY_ONLY_RESOURCES).intersection(names)
        assert all(not (package_root / path).exists() for path in REPOSITORY_ONLY_RESOURCES)
        results["repository_only_resources_absent"] = list(REPOSITORY_ONLY_RESOURCES)
        observations = {}
        for module_name in source_modules:
            module = importlib.import_module(module_name)
            path = Path(module.__file__).resolve()
            assert path.is_relative_to(package_root), path
            relative = path.relative_to(package_root).as_posix()
            member_archive = sdk_archive if relative.startswith("echelon_forge_sdk/") else archive
            if member_archive is sdk_archive:
                assert sdk["exact_sdk_source_members"][relative] == _sha256(path)
                assert relative not in names
            assert member_archive.read(relative) == path.read_bytes() == (repo / relative).read_bytes(), relative
            observations[module_name] = {"path": relative, "sha256": _sha256(path)}
        results["installed_source_and_wheel_bytes"] = observations
        results["wheel_member_count"] = len(names)

        backends = [name for name in names if name in {
            "ef_facade_backend.dll", "lib/libef_facade_backend.so", "lib/libef_facade_backend.dylib",
        }]
        assert len(backends) == 1, backends
        backend_path = (package_root / backends[0]).resolve(strict=True)
        assert backend_path.is_relative_to(package_root)
        assert archive.read(backends[0]) == backend_path.read_bytes()
        if sys.platform.startswith("linux"):
            loaded = _linux_backend_paths(Path("/proc/self/maps").read_text())
            assert loaded == {backend_path}, loaded
        results["installed_native_backend"] = {"path": backends[0], "sha256": _sha256(backend_path)}

    from dataclasses import replace

    manifest = build_deterministic_environment_fixture()
    assert validate_environment_manifest(manifest).valid
    first_profile = manifest.projection_profiles[0]
    alternate = replace(
        first_profile, surface_code_mapping={**first_profile.surface_code_mapping, "Concrete": "Asphalt"},
    )
    baseline = project_manifest_to_world_zone_projection(manifest, profile_id=first_profile.profile_id)
    candidate = replace(manifest, projection_profiles=(first_profile, alternate))
    assert project_manifest_to_world_zone_projection(
        candidate, profile_id=first_profile.profile_id,
    ).to_metadata() == baseline.to_metadata()
    assert baseline.valid
    results["installed_environment_effective_profile_and_projection"] = "passed"

    matrix_counts = {}
    for name in ("air_combat", "cooperative_flight"):
        source = json.loads((manifests / f"matrix-{name}.json").read_text(encoding="utf-8-sig"))
        owner_name = source["owner_module"].removesuffix(".py").replace("/", ".")
        assert owner_name == f"python.experiment.{name}_matrix"
        owner = importlib.import_module(owner_name)
        actual = []
        for entry in owner.MATRIX_ENTRIES:
            plan = owner.resolve_entry(entry)
            actual.append((
                plan.experiment.experiment_id, entry.output_path,
                plan.experiment.config.base_id, plan.protocol.name,
            ))
        expected = [
            (item["experiment_id"], item["output"], item["config_base"], item["evaluation_protocol"])
            for item in source["entries"]
        ]
        assert sorted(actual) == sorted(expected), name
        matrix_counts[name] = len(actual)
    results["installed_matrix_registration_identity"] = matrix_counts

    with TemporaryDirectory() as temporary:
        root = Path(temporary).resolve()
        raw = root / "sample.bin"
        data = b"sample\r\n\x00" * 200_000
        raw.write_bytes(data)
        assert raw_file_facts(raw) == (hashlib.sha256(data).hexdigest(), len(data))
        assert str(portable_resource_path("data/item.json")) == "data/item.json"
        for unsafe in ("../item.json", "a\\b.json", "/root"):
            try:
                portable_resource_path(unsafe)
            except UnsafeResourcePath:
                pass
            else:
                raise AssertionError(unsafe)
        results["installed_raw_and_path_facts"] = "passed"

        service.REPO_ROOT = str(root)
        prefab = root / "prefab.json"
        prefab.write_text(json.dumps({"entities": [{"name": ""}], "zones": [{"name": "garden"}]}),
                          encoding="utf-8")
        source = root / "source.json"
        source.write_text(json.dumps({
            "entities": [{"name": "display"}],
            "environment": {"zones": [{"name": "base"}]},
            "imports": [{"file": "sub/../prefab.json"}, {"file": ""}, {"file": "prefab.json"}],
        }), encoding="utf-8")
        compiled = ScenarioCompiler.compile_path(str(source))
        assert compiled.imported_files == (str(prefab), str(prefab))
        assert compiled.dependencies == (
            ScenarioDependency(str(source), "source", source.stat().st_mtime_ns),
            ScenarioDependency(str(prefab), "import", prefab.stat().st_mtime_ns),
            ScenarioDependency(str(prefab), "import", prefab.stat().st_mtime_ns),
        )
        assert [item["name"] for item in compiled.instantiate()["entities"]] == ["display", "", ""]
        assert list(project_compiled_scenario_dependencies(compiled, repo_root=root)) == [
            "prefab.json", "source.json",
        ]
        ScenarioCompiler.clear_cache()
        results["installed_prefab_occurrences_and_input_lock"] = "passed"

        authored = root / "authored"
        authored.mkdir()
        doc = authored / "b.json"
        body = {"name": "sample", "metadata": {"note": "doc"}}
        doc.write_text(json.dumps({"units": [None, body]}), encoding="utf-8")
        (authored / "a.json").write_bytes(b"{")
        assert find_unit_record("sample", root=authored) == (doc, body)
        results["installed_authored_record_query"] = "passed"

    blueprint = PlatformBlueprint(
        "document", "1", "display",
        slots=(("secondary", "label"), ("primary", "label")),
        hardpoints=(HardpointContract("support", "stand", allowed_kinds=frozenset({"card"})),),
    )
    records = {
        "ref@opaque": ModuleRecord("label", "label", version="v@1", evidence_refs=("doc",)),
        "wrong": ModuleRecord("card", "card", evidence_refs=("doc",), mount_classes=frozenset({"stand"})),
    }
    plan = resolve_platform_assembly(
        assembly_id="test", blueprint=blueprint,
        selections=(ModuleSelection("primary", "ref@opaque"), ModuleSelection("secondary", "ref@opaque")),
        modules=records, loadout=(LoadoutSelection("support", "wrong"),),
    )
    assert plan.identity_digest == "712820518172419269b2f3916f52fd8f0e3cb711a7b108b6fcee58b0b346fd02"
    assert plan._resolution_digest == "f1c1f4feb38599ef46a400d8cf5a42d276c896ad7c17d1918d20c9beff8fa4a1"
    results["installed_neutral_assembly_identity"] = {
        "identity_digest": plan.identity_digest, "resolution_digest": plan._resolution_digest,
    }

    receipt.parent.mkdir(parents=True, exist_ok=True)
    receipt.write_text(json.dumps({
        "wheel": wheel.name, "wheel_sha256": _sha256(wheel),
        "sdk_wheel": sdk_wheel.name, "sdk_wheel_sha256": sdk["wheel_sha256"],
        "python_prefix": sys.prefix, "native_extension": str(extension),
        "results": results,
    }, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print("Installed authoring owner qualification passed:", receipt)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo", type=Path)
    parser.add_argument("--wheel", required=True, type=Path)
    parser.add_argument("--sdk-wheel", required=True, type=Path)
    parser.add_argument("--sdk-receipt", required=True, type=Path)
    parser.add_argument("--manifests", required=True, type=Path)
    parser.add_argument("--receipt", required=True, type=Path)
    args = parser.parse_args()
    main(args.repo.resolve(strict=True), args.wheel.resolve(strict=True),
         args.manifests.resolve(strict=True), args.receipt.resolve(),
         sdk_wheel=args.sdk_wheel.resolve(strict=True), sdk_receipt=args.sdk_receipt.resolve(strict=True))
