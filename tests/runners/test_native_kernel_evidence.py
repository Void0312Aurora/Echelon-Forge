from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tools.runners import native_kernel_evidence as evidence


class NativeKernelEvidenceTest(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory(prefix="kernel-evidence-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.repo = self.root / "private-checkout"
        self.source = self.root / "copied-consumer"
        self.build = self.root / "private-build"
        self.results = self.root / "results"
        for directory in (self.repo, self.source, self.build, self.results):
            directory.mkdir()

    def _json(self, name: str, value: dict) -> None:
        reply = self.build / ".cmake/api/v1/reply"
        reply.mkdir(parents=True, exist_ok=True)
        (reply / name).write_text(json.dumps(value), encoding="utf-8")

    def _fixture(self, configuration: str, *, optional_json: bool = False) -> None:
        self._json("index-fixture.json", {"reply": {
            "codemodel-v2": {"jsonFile": "codemodel.json"},
            "toolchains-v1": {"jsonFile": "toolchains.json"},
        }})
        target_names = ["ef_kernel", "ef_kernel_consumer"]
        if optional_json:
            target_names.append("ef_kernel_json")
        targets = [{"id": f"{name}::fixture", "name": name, "jsonFile": f"{name}.json"} for name in target_names]
        self._json("codemodel.json", {
            "paths": {"source": str(self.source), "build": str(self.build)},
            "configurations": [{"name": configuration, "targets": targets}],
        })
        self._json("toolchains.json", {"toolchains": [{"language": "CXX", "compiler": {
            "id": "GNU", "version": "13.0", "path": "/private/runner/compiler",
        }}]})
        dependency = self.build / "_deps/nlohmann_json-src"
        if optional_json:
            dependency.mkdir(parents=True)
            subprocess.run(["git", "init", "-q", str(dependency)], check=True)
            subprocess.run(["git", "-C", str(dependency), "-c", "user.email=ci@example.org", "-c", "user.name=CI",
                            "commit", "--allow-empty", "-qm", "fixture"], check=True)
        (self.build / "CMakeCache.txt").write_text(
            "CMAKE_GENERATOR:INTERNAL=Unix Makefiles\n"
            "EF_KERNEL_WITH_JSON:BOOL=" + ("ON" if optional_json else "OFF") + "\n"
            "SECRET_TOKEN:STRING=must-not-appear\n"
            f"FETCHCONTENT_BASE_DIR:PATH={self.build / '_deps'}\n", encoding="utf-8",
        )
        kernel_build = self.build / "kernel"
        kernel_build.mkdir()
        (kernel_build / "cmake_install.cmake").write_text(
            '# generated example\nfile(INSTALL DESTINATION "${CMAKE_INSTALL_PREFIX}/lib" TYPE FILE FILES "private")\n',
            encoding="utf-8",
        )
        for name in target_names:
            kernel = name != "ef_kernel_consumer"
            self._json(f"{name}.json", {
                "type": "STATIC_LIBRARY" if kernel else "EXECUTABLE",
                "paths": {"build": "kernel" if kernel else "."},
                "dependencies": [] if kernel else [{"id": "ef_kernel::fixture"}],
                "compileGroups": [{"language": "CXX", "languageStandard": {"standard": "20"}, "includes": [
                    {"path": str(self.repo / "native/kernel/include")},
                    {"path": "/private/runner/sdk/include", "isSystem": True},
                ]}],
                "link": {"commandFragments": [] if kernel else [
                    {"role": "flags", "fragment": "-DSECRET=must-not-appear"},
                    {"role": "libraries", "fragment": 'kernel/libef_kernel.a "C:\\Private\\runner\\lib\\external.lib"'},
                ]},
            })
            if not kernel:
                continue
            (kernel_build / f"{name}_boundary_manifest.txt").write_text(
                "type=STATIC_LIBRARY\nsources=src/hash.cpp\n"
                f"includes={self.repo / 'native/kernel/include'}|C:/Private/SDK\n"
                "interface_links=$<LINK_ONLY:nlohmann_json::nlohmann_json>\n", encoding="utf-8",
            )
            (kernel_build / f"{name}_compile_options_{configuration}_CXX.txt").write_text(
                "compile_options=-Wall|-DSECRET=must-not-appear\n", encoding="utf-8",
            )

    def test_generated_record_retains_configured_evidence_without_private_paths_or_flags(self) -> None:
        self._fixture("Release", optional_json=True)
        record = evidence._collect_build(self.build, self.repo, "Release")
        self.assertEqual(record["configuration"], "Release")
        self.assertEqual(record["toolchains"], [{"language": "CXX", "compiler_id": "GNU", "compiler_version": "13.0"}])
        pin = subprocess.check_output(["git", "-C", str(self.build / "_deps/nlohmann_json-src"), "rev-parse", "HEAD"], text=True).strip()
        self.assertEqual(record["observed_dependency_revisions"], {"nlohmann_json": pin, "doctest": "not requested"})
        consumer = record["configured_targets"]["ef_kernel_consumer"]
        self.assertEqual(consumer["configured_dependencies"], ["ef_kernel"])
        self.assertEqual(consumer["generated_link_libraries"], ["kernel/libef_kernel.a", "<external-or-omitted-path>"])
        self.assertEqual(consumer["compile_groups"][0]["includes"][0]["path"], "<source>/native/kernel/include")
        kernel = record["configured_targets"]["ef_kernel"]
        self.assertEqual(kernel["local_install_file_commands"], 1)
        self.assertIn("sources=src/hash.cpp", kernel["generated_manifests"]["ef_kernel_boundary_manifest.txt"])
        self.assertIn("compile_options=-Wall|<omitted-option>", kernel["generated_manifests"]["ef_kernel_compile_options_Release_CXX.txt"])
        serialized = json.dumps(record)
        for value in (str(self.root), "Private/runner", "private/runner", "Private/SDK", "must-not-appear", "SECRET_TOKEN"):
            self.assertNotIn(value, serialized)

    def test_unconfigured_single_config_and_missing_evidence(self) -> None:
        self._fixture("")
        self.assertEqual(evidence._collect_build(self.build, self.repo, "Release")["configuration"], "")
        config = evidence._configuration({"configurations": [{"name": "Debug"}, {"name": "Release"}]}, "Release")
        self.assertEqual(config["name"], "Release")
        with self.assertRaises(ValueError):
            evidence._configuration({"configurations": [{"name": "Debug"}]}, "Release")
        (self.build / "kernel/ef_kernel_boundary_manifest.txt").unlink()
        (self.results / "checkout.txt").write_text("a" * 40 + "\n" + "b" * 40 + "\n", encoding="utf-8")
        with mock.patch("sys.argv", ["collector", "--build", str(self.build), "--results", str(self.results),
                                     "--prior-status", "success"]):
            self.assertEqual(evidence.main(), 1)
        summary = json.loads((self.results / "kernel-build-evidence.json").read_text(encoding="utf-8"))
        self.assertEqual(summary["checkout"], {"commit": "a" * 40, "tree": "b" * 40})
        self.assertEqual(summary["builds"][self.build.name]["evidence"], "unavailable")

    def test_msvc_auxiliary_toolchain_identity_fields_are_optional(self) -> None:
        self._fixture("Release")
        # CMake File API toolchains-v1 allows id/version to be omitted. A
        # Visual Studio resource toolchain may provide only the compiler path.
        # Exercise the full collector with that shape and a partially known
        # auxiliary toolchain; the MSVC CXX identity must remain present.
        self._json("toolchains.json", {"toolchains": [
            {"language": "CXX", "compiler": {"id": "MSVC", "version": "19.44.0"}},
            {"language": "RC", "compiler": {"path": "C:/Private/runner/rc.exe"}},
            {"language": "ASM_MASM", "compiler": {"id": "MSVC", "path": "C:/Private/runner/ml64.exe"}},
        ]})
        record = evidence._collect_build(self.build, self.repo, "Release")
        self.assertEqual(record["toolchains"], [
            {"language": "CXX", "compiler_id": "MSVC", "compiler_version": "19.44.0"},
            {"language": "RC", "compiler_id": None, "compiler_version": None},
            {"language": "ASM_MASM", "compiler_id": "MSVC", "compiler_version": None},
        ])
        self.assertNotIn("Private/runner", json.dumps(record))

    def test_missing_primary_compiler_identity_still_fails_closed(self) -> None:
        self._fixture("Release")
        (self.results / "checkout.txt").write_text("a" * 40 + "\n" + "b" * 40 + "\n", encoding="utf-8")
        for compiler, field in (({"version": "19.44.0"}, "id"), ({"id": "MSVC"}, "version")):
            with self.subTest(field=field):
                self._json("toolchains.json", {"toolchains": [{"language": "CXX", "compiler": compiler}]})
                with mock.patch("sys.argv", ["collector", "--build", str(self.build), "--results", str(self.results),
                                             "--prior-status", "success"]):
                    self.assertEqual(evidence.main(), 1)
                summary = json.loads((self.results / "kernel-build-evidence.json").read_text(encoding="utf-8"))
                self.assertEqual(summary["builds"][self.build.name], {
                    "evidence": "unavailable", "reason": "KeyError",
                    "missing_field": f"toolchains.CXX.compiler.{field}",
                })
        with self.assertRaises(KeyError) as ctx:
            evidence._toolchain_records([{"language": "RC", "compiler": {}}])
        self.assertEqual(ctx.exception.args, ("toolchains.CXX",))

    def test_key_error_diagnostic_never_emits_arbitrary_record_keys(self) -> None:
        (self.results / "checkout.txt").write_text("a" * 40 + "\n" + "b" * 40 + "\n", encoding="utf-8")
        for key, expected in (("jsonFile", "jsonFile"), ("C:/Private/runner/unknown-target", "<unclassified-key>")):
            with self.subTest(key=key), mock.patch.object(evidence, "_collect_build", side_effect=KeyError(key)), mock.patch(
                "sys.argv", ["collector", "--build", str(self.build), "--results", str(self.results), "--prior-status", "success"]
            ):
                self.assertEqual(evidence.main(), 1)
                summary = json.loads((self.results / "kernel-build-evidence.json").read_text(encoding="utf-8"))
                self.assertEqual(summary["builds"][self.build.name]["missing_field"], expected)
                self.assertNotIn("Private/runner", json.dumps(summary))

    def test_failed_row_retains_available_evidence_and_distinguishes_missing_configuration(self) -> None:
        self._fixture("Release")
        (self.results / "checkout.txt").write_text("a" * 40 + "\n" + "b" * 40 + "\n", encoding="utf-8")
        (self.results / "kernel-native.xml").write_text("<testsuite/>", encoding="utf-8")
        missing = self.root / "not-configured"
        with mock.patch("sys.argv", ["collector", "--build", str(self.build), "--build", str(missing),
                                     "--results", str(self.results), "--prior-status", "failure"]):
            self.assertEqual(evidence.main(), 1)
        summary = json.loads((self.results / "kernel-build-evidence.json").read_text(encoding="utf-8"))
        self.assertEqual(summary["prior_step_status"], "failure")
        self.assertEqual(summary["junit_reports"], ["kernel-native.xml"])
        self.assertEqual(summary["builds"][self.build.name]["configuration"], "Release")
        self.assertEqual(summary["builds"][missing.name]["evidence"], "unavailable")


if __name__ == "__main__":
    unittest.main()
