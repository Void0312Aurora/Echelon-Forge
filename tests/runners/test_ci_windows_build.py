"""Contracts for Windows measurement and explicit compiler-cache experiments."""
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from tools.runners import ci_windows_vs_cache as vs_cache
from tools.runners.ci_windows_build import (
    cache_counts, cache_environment, check_experiment_identity, cmake_cache_identity, launcher_arguments, main, measure,
    require_fixture_counts, require_uncached_configure, resources, settings,
)


class WindowsMeasurementTest(unittest.TestCase):
    def test_cli_passes_native_and_wheel_arguments_without_shell_separator(self):
        for phase, command in (
            ("native-configure", ["cmake", "-S", ".", "-B", "build directory", "-G", "Ninja Multi-Config"]),
            ("native-build", ["cmake", "--build", "build directory", "--parallel", "4"]),
            ("wheel-build", ["python", "-m", "pip", "wheel", "source folder", "--no-deps", "--wheel-dir", "wheel house"]),
        ):
            with self.subTest(phase=phase), patch("tools.runners.ci_windows_build.run_phase", return_value=3) as run:
                self.assertEqual(main(["measure", phase, "cache root", "receipt.json", *command]), 3)
                run.assert_called_once_with(phase, Path("receipt.json"), Path("cache root"), command)

    def test_uses_actual_elapsed_and_returncode_with_resource_samples(self):
        # Exercise an actual subprocess on every hosted platform. Inject the
        # Win32 system samples on Linux; this is not the MSVC/Windows proof.
        samples = iter([(1_000, 500, 100, 40), (1_000, 700, 200, 65)])
        result = measure([sys.executable, "-c", "raise SystemExit(3)"],
                         dict(os.environ), sample=lambda: next(samples, (1_000, 700, 200, 65)))
        self.assertEqual(result["returncode"], 3)
        self.assertGreaterEqual(result["elapsed_seconds"], 0)
        self.assertEqual(result["system_peak_used_ram_bytes_sampled"], 700)
        self.assertEqual(result["system_mean_cpu_busy_percent"], 75)

    def test_resource_average_is_weighted_by_cpu_ticks(self):
        result = resources([(1000, 500, 100, 25), (1000, 600, 120, 35), (1000, 800, 200, 35)])
        self.assertEqual(result["system_peak_used_ram_bytes_sampled"], 800)
        self.assertEqual(result["system_mean_cpu_busy_percent"], 90)
        self.assertEqual(result["system_peak_cpu_busy_percent_sampled"], 100)
        self.assertEqual(result["samples"], 3)


class WindowsCacheTest(unittest.TestCase):
    def test_default_and_explicit_benchmark_settings(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(settings(), (2, "visual-studio", False))
        for generator, cache in (("visual-studio", "false"), ("ninja", "false"), ("ninja", "true")):
            for parallel in ("2", "3", "4"):
                with patch.dict(os.environ, {"EF_CI_WINDOWS_GENERATOR": generator,
                                             "EF_CI_WINDOWS_COMPILER_CACHE": cache,
                                             "EF_CI_WINDOWS_PARALLELISM": parallel}, clear=True):
                    self.assertEqual(settings(), (int(parallel), generator, cache == "true"))
        for invalid in ({"EF_CI_WINDOWS_COMPILER_CACHE": "true"}, {"EF_CI_WINDOWS_PARALLELISM": "8"},
                        {"EF_CI_WINDOWS_GENERATOR": "unknown"}, {"EF_CI_WINDOWS_COMPILER_CACHE": "falsey"}):
            with patch.dict(os.environ, invalid, clear=True), self.assertRaises(ValueError):
                settings()

    def test_launcher_defines_do_not_leak_into_configure_probe_environment(self):
        self.assertEqual(cache_environment({"Path": "tools", "sccache_dir": "old",
                                           "CMAKE_C_COMPILER_LAUNCHER": "old",
                                           "cmake_cxx_compiler_launcher": "old",
                                           "CMAKE_GENERATOR": "Ninja"}),
                         {"Path": "tools", "CMAKE_GENERATOR": "Ninja"})
        launcher = Path("folder with spaces/sccache.exe").resolve()
        expected = [f"{key}={launcher.as_posix()}" for key in
                    ("CMAKE_C_COMPILER_LAUNCHER", "CMAKE_CXX_COMPILER_LAUNCHER")]
        self.assertEqual(launcher_arguments(launcher), ["-D" + arg for arg in expected])
        self.assertEqual(launcher_arguments(launcher, wheel=True),
                         ["--config-settings=cmake.define." + arg for arg in expected])

    def test_configure_requires_zero_cache_requests_and_errors(self):
        stats = {"use_preprocessor_cache_mode": False,
                 "stats": {"compile_requests": 0, "cache_read_errors": 0,
                           "cache_write_errors": 0, "cache_timeouts": 0,
                           **{name: {"counts": {}} for name in ("cache_hits", "cache_misses", "cache_errors")}}}
        require_uncached_configure(stats)
        for key, invalid in (("compile_requests", 1), ("compile_requests", False),
                             ("cache_errors", {"counts": {"C": 1}}),
                             ("cache_misses", {"counts": {"C": 1}}), ("cache_read_errors", 1)):
            with self.subTest(key=key), self.assertRaises(RuntimeError):
                require_uncached_configure({**stats, "stats": {**stats["stats"], key: invalid}})

    def test_actual_sccache_stats_require_cold_warm_and_mutation(self):
        def statistics(hits, misses, errors=0):
            return {"use_preprocessor_cache_mode": False,
                    "stats": {"cache_read_errors": 0, "cache_write_errors": 0, "cache_timeouts": 0,
                              **{name: {"counts": {"C/C++": value}} for name, value in
                                 (("cache_hits", hits), ("cache_misses", misses), ("cache_errors", errors))}}}

        cold = cache_counts(statistics(0, 2))
        warm = cache_counts(statistics(2, 0))
        require_fixture_counts(cold, warm=False)
        require_fixture_counts(warm, warm=True)
        for invalid in (statistics(1, 1), statistics(0, 0), statistics(2, 0, 1)):
            with self.assertRaises(RuntimeError):
                require_fixture_counts(cache_counts(invalid), warm=True)
        with self.assertRaises(ValueError):
            cache_counts(statistics(True, 2))
        with self.assertRaises(RuntimeError):
            cache_counts(dict(statistics(0, 2), use_preprocessor_cache_mode=True))
        stats = statistics(2, 0)
        stats["stats"]["cache_write_errors"] = 1
        with self.assertRaises(RuntimeError):
            require_fixture_counts(cache_counts(stats), warm=True)

    def test_actual_cmake_generator_and_launcher_must_match_request(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            launcher = root / "sccache.exe"
            document = ("CMAKE_GENERATOR:INTERNAL=Ninja Multi-Config\n"
                        "CMAKE_CONFIGURATION_TYPES:STRING=Release\n"
                        "CMAKE_TRY_COMPILE_CONFIGURATION:STRING=Release\n"
                        "CMAKE_C_COMPILER:FILEPATH=C:/tool/cl.exe\n"
                        "CMAKE_CXX_COMPILER:FILEPATH=C:/tool/cl.exe\n"
                        f"CMAKE_C_COMPILER_LAUNCHER:FILEPATH={launcher}\n"
                        f"CMAKE_CXX_COMPILER_LAUNCHER:FILEPATH={launcher}\n"
                        "NOT_RELEVANT:STRING=ignored\n")
            (root / "CMakeCache.txt").write_text(document, encoding="utf-8")
            identity = cmake_cache_identity(root)
            self.assertNotIn("NOT_RELEVANT", identity)
            check_experiment_identity(identity, wheel=False, launcher=launcher)
            for altered in (
                dict(identity, CMAKE_GENERATOR="Visual Studio 17 2022"),
                dict(identity, CMAKE_TRY_COMPILE_CONFIGURATION="Debug"),
                dict(identity, CMAKE_CONFIGURATION_TYPES="Debug;Release"),
                dict(identity, CMAKE_CXX_COMPILER="clang-cl.exe"),
                dict(identity, CMAKE_C_COMPILER_LAUNCHER=""),
            ):
                with self.assertRaises(RuntimeError):
                    check_experiment_identity(altered, wheel=False, launcher=launcher)
            with self.assertRaises(RuntimeError):
                check_experiment_identity(identity, wheel=True, launcher=launcher)
            with self.assertRaises(RuntimeError):
                check_experiment_identity(identity, wheel=False, launcher=None)
            with self.assertRaises(RuntimeError):
                cmake_cache_identity(root / "missing")


class VisualStudioCacheTest(unittest.TestCase):
    def test_pinned_ccache_omits_empty_assignments_but_verifies_all_effective_settings(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            launcher = root / "ccache.exe"
            launcher.write_bytes(b"ccache")
            wrapper = root / "wrapper" / "cl.exe"
            wrapper.parent.mkdir()
            wrapper.write_bytes(launcher.read_bytes())
            compiler = root / "compiler" / "cl.exe"
            compiler.parent.mkdir()
            compiler.write_bytes(b"real compiler")
            directory = root / "product-cache"
            strict = vs_cache.strict_configuration("ccache version 4.14.4")
            seen = set()

            def get_config(args, env):
                if args[-1] == "--version":
                    return "ccache version 4.14.4"
                self.assertEqual(args[1], "--get-config")
                key = args[-1]
                seen.add(key)
                self.assertEqual(env["CCACHE_DIR"], str(directory))
                self.assertNotIn("CCACHE_REMOTE_STORAGE", env)
                data = Path(env["CCACHE_CONFIGPATH"]).read_bytes()
                self.assertNotIn(b"\r\n", data)
                entries = dict(line.split(" = ", 1) for line in data.decode().splitlines())
                self.assertTrue(all(entries.values()))
                return "1.0 GB" if key == "max_size" else entries.get(key, "")

            with patch.object(vs_cache, "compiler_path", return_value=compiler), \
                    patch.object(vs_cache, "output", side_effect=get_config):
                with vs_cache.cache_env(launcher, directory, {"CCACHE_REMOTE_STORAGE": "bad"}):
                    self.assertTrue(set(strict) <= seen)
                    self.assertIn("cache_dir", seen)

            def unexpected_remote(args, env):
                return "unexpected" if args[-1] == "remote_storage" else get_config(args, env)

            with patch.object(vs_cache, "compiler_path", return_value=compiler), \
                    patch.object(vs_cache, "output", side_effect=unexpected_remote):
                with self.assertRaisesRegex(RuntimeError, "remote_storage"):
                    with vs_cache.cache_env(launcher, directory, {}):
                        self.fail("unexpected effective setting was accepted")

    def test_only_explicit_manual_same_generator_profile_can_prepare(self):
        env = {"GITHUB_EVENT_NAME": "workflow_dispatch",
               "EF_CI_WINDOWS_MEASURE": "true", "EF_CI_WINDOWS_VS_CACHE": "true"}
        for profile in vs_cache.MODES:
            with patch.dict(os.environ, env, clear=True):
                self.assertEqual(vs_cache.requested(profile), 2)
        for altered in ({"GITHUB_EVENT_NAME": "push"}, {"GITHUB_EVENT_NAME": "pull_request"},
                        {"EF_CI_WINDOWS_MEASURE": "false"}, {"EF_CI_WINDOWS_VS_CACHE": "false"},
                        {"EF_CI_WINDOWS_GENERATOR": "ninja"},
                        {"EF_CI_WINDOWS_COMPILER_CACHE": "true"}):
            with patch.dict(os.environ, {**env, **altered}, clear=True), self.assertRaises(ValueError):
                vs_cache.requested("native")

    def test_cltoolpath_is_build_only_and_does_not_change_tracking_or_flags(self):
        binary = Path("directory with spaces/ccache.exe").resolve()
        self.assertEqual(vs_cache.msbuild_args(binary),
                         [f"/p:CLToolPath={binary.parent / 'wrapper'}", "/p:UseMultiToolTask=true"])
        ambient = {"PATH": "real compiler", "ClToolPath": "bad", "TrackFileAccess": "false",
                   "CCACHE_DIR": "bad", "SCCACHE_BUCKET": "bad", "SKBUILD_BUILD_TOOL_ARGS": "bad",
                   "CMAKE_CXX_COMPILER_LAUNCHER": "bad", "CL": "/W4", "_CL_": "/O2"}
        self.assertEqual(vs_cache.clean_environment(ambient),
                         {"PATH": "real compiler", "CL": "/W4", "_CL_": "/O2"})

    def test_cache_statistics_fail_closed_but_preserve_explicit_option_passthrough(self):
        values = {key: 0 for key in (*vs_cache.CACHE_COUNTERS, *vs_cache.BYPASS, *vs_cache.FAILURES)}
        values["cache_miss"] = 3
        raw = "\n".join(f"{key}\t{value}" for key, value in values.items())
        self.assertEqual(vs_cache.parse_stats(raw), values)
        vs_cache.require_counts(values, hits=0, misses=3)
        # The pinned ccache emits cache-limit metadata even before a compile.
        vs_cache.require_counts({**values, "max_cache_size_kibibyte": 976562,
                                 "max_files_in_cache": 100}, hits=0, misses=3)
        with self.assertRaises(ValueError):
            vs_cache.parse_stats(raw + "\ncache_miss\t3")
        with self.assertRaises(ValueError):
            vs_cache.parse_stats("cache_miss\t3")
        for key in (*vs_cache.FAILURES, "direct_cache_hit", "direct_cache_miss"):
            with self.subTest(counter=key), self.assertRaises(RuntimeError):
                vs_cache.require_counts({**values, key: 1}, allow_bypass=True)
        for key in vs_cache.BYPASS:
            vs_cache.require_counts({**values, key: 1}, allow_bypass=True)
            with self.assertRaises(RuntimeError):
                vs_cache.require_counts({**values, key: 1}, hits=0, misses=3)
        with self.assertRaises(RuntimeError):
            vs_cache.require_counts(values, hits=3, misses=0)
        with self.assertRaises(RuntimeError):
            vs_cache.require_counts({**values, "unrecognized_outcome": 1}, allow_bypass=True)
        with self.assertRaises(RuntimeError):
            vs_cache.require_counts({**values, "remote_storage_read_hit": 1}, allow_bypass=True)

    def test_tracker_requires_individual_source_transitive_header_and_distinct_object(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            sources = ("main.cpp", "other.cpp", "fixture.c")
            headers = ("middle.h", "value.h")
            for name in ("read", "write", "command"):
                logs = []
                for unit in sources:
                    logs.append(f"^D:\\src\\{unit.upper()}")
                    if name == "read":
                        logs += [f"D:\\src\\{header.upper()}" for header in headers]
                    elif name == "write":
                        logs += [f"D:\\build\\{unit}.obj"]
                    else:
                        logs += [f"/c D:\\src\\{unit}"]
                (root / f"CL.{name}.1.tlog").write_text("\r\n".join(logs), encoding="utf-16")
            self.assertEqual(vs_cache.fixture_tracking(root, sources, headers)["distinct_objects"], 3)
            read = root / "CL.read.1.tlog"
            original = read.read_text(encoding="utf-16")
            read.write_text(original.replace("VALUE.H", "unrelated.h", 1), encoding="utf-16")
            with self.assertRaisesRegex(RuntimeError, "required header"):
                vs_cache.fixture_tracking(root, sources, headers)
            read.write_text(original, encoding="utf-16")
            write = root / "CL.write.1.tlog"
            write.write_text(write.read_text(encoding="utf-16").replace("other.cpp.obj", "main.cpp.obj"),
                             encoding="utf-16")
            with self.assertRaisesRegex(RuntimeError, "distinct /Fo object"):
                vs_cache.fixture_tracking(root, sources, headers)

    def test_mtt_tracker_uses_qualified_read_write_and_ordinary_command(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            sources = ("fixture.c", "main.cpp", "other.cpp")
            headers = ("middle.h", "value.h")
            for category in ("read", "write", "command"):
                lines = []
                for unit in sources:
                    lines.append(f"^D:/src/{unit.upper()}")
                    lines.extend({"read": ["D:/src/MIDDLE.H", "D:/src/VALUE.H"],
                                  "write": [f"//?/D:/build/{unit}.obj"],
                                  "command": [f"/c D:/src/{unit}"]}[category])
                prefix = "CL" if category == "command" else "Microsoft.Build.CPPTasks.CL"
                (root / f"{prefix}.{category}.1.tlog").write_text("\r\n".join(lines), encoding="utf-16")
            projected = vs_cache.fixture_tracking(root, sources, headers, multi_tool_task=True)
            self.assertEqual(projected["distinct_objects"], 3)
            self.assertEqual(projected["tracker_family"], "MultiToolTask")
            with self.assertRaisesRegex(RuntimeError, "missing MSBuild CL read"):
                vs_cache.fixture_tracking(root, sources, headers)
            read = root / "Microsoft.Build.CPPTasks.CL.read.1.tlog"
            correct = read.read_text(encoding="utf-16")
            # A conventional log with complete dependencies cannot patch a
            # missing dependency in the actual MTT tracker.
            (root / "CL.read.1.tlog").write_text(correct, encoding="utf-16")
            read.write_text(correct.replace("VALUE.H", "UNRELATED.H", 1), encoding="utf-16")
            with self.assertRaisesRegex(RuntimeError, "required header"):
                vs_cache.fixture_tracking(root, sources, headers, multi_tool_task=True)
            read.write_text(correct.replace("^D:/src/FIXTURE.C", "^D:/src/X.C|D:/src/FIXTURE.C"),
                            encoding="utf-16")
            with self.assertRaisesRegex(RuntimeError, "individual CL read tracker"):
                vs_cache.fixture_tracking(root, sources, headers, multi_tool_task=True)
            read.write_text(correct, encoding="utf-16")
            write = root / "Microsoft.Build.CPPTasks.CL.write.1.tlog"
            write.write_text(write.read_text(encoding="utf-16").replace("other.cpp.obj", "main.cpp.obj"),
                             encoding="utf-16")
            with self.assertRaisesRegex(RuntimeError, "distinct /Fo object"):
                vs_cache.fixture_tracking(root, sources, headers, multi_tool_task=True)

    def test_product_tracker_requires_mtt_read_write_and_real_command_flags(self):
        with TemporaryDirectory() as temp:
            build = Path(temp)
            target = build / "ef_core.dir" / "Release" / "ef_core.tlog"
            target.mkdir(parents=True)
            configure = build / "CMakeFiles" / "CompilerId.tlog"
            configure.mkdir(parents=True)
            command = "\n".join(f"^D:/src/{i}.cpp\n/c /FIforced.h /MP /Z7" for i in range(3))
            reads = "\n".join(f"^D:/src/{i}.cpp\nD:/src/header.h" for i in range(3))
            writes = "\n".join(f"^D:/src/{i}.cpp\nD:/build/{i}.obj" for i in range(3))
            for name, data in (
                ("CL.command.1.tlog", command),
                ("Microsoft.Build.CPPTasks.CL.read.1.tlog", reads),
                ("Microsoft.Build.CPPTasks.CL.write.1.tlog", writes),
            ):
                (target / name).write_text(data, encoding="utf-16")
                (configure / name).write_text(data, encoding="utf-16")
            result = vs_cache.product_tracking(build)
            self.assertEqual(result["records"], {"read": 3, "write": 3, "command": 3})
            self.assertEqual(result["flags"], {"forced_include": 3, "multiprocess": 3,
                                             "separate_pdb": 0, "embedded_debug": 3})
            self.assertEqual(result["tracker_family"], "MultiToolTask")
            # Conventional and configure-only read records may not make an
            # absent real product MTT tracker pass.
            (target / "Microsoft.Build.CPPTasks.CL.read.1.tlog").rename(target / "CL.read.1.tlog")
            with self.assertRaisesRegex(RuntimeError, "product MSBuild tracker evidence missing"):
                vs_cache.product_tracking(build)

    def test_tracker_diagnostics_preserve_inputs_when_individual_proof_rejects(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            build = root / "build"
            logs = build / "target" / "Release" / "target.tlog"
            logs.mkdir(parents=True)
            # Preserve the actual bytes of a grouped record; do not infer
            # individual dependencies from it or treat capture as validation.
            content = "^D:\\SRC\\A.CPP|D:\\SRC\\B.CPP\r\nD:\\SRC\\HEADER.H\r\n".encode("utf-16")
            for category in ("read", "write", "command"):
                (logs / f"CL.{category}.1.tlog").write_bytes(content)
            (logs / "link.read.1.tlog").write_bytes(b"other tracker")
            receipt = root / "verification-results" / "vs-cache-probe.json"
            vs_cache.retain_tracking(build, receipt, "cold")
            snapshot = receipt.parent / "vs-cache-tracking" / "cold"
            self.assertEqual(sum(path.is_file() for path in snapshot.rglob("*.tlog")), 4)
            self.assertEqual((snapshot / logs.relative_to(build) /
                              "link.read.1.tlog").read_bytes(), b"other tracker")
            for category in ("read", "write", "command"):
                self.assertEqual((snapshot / logs.relative_to(build) /
                                  f"CL.{category}.1.tlog").read_bytes(), content)
            with self.assertRaisesRegex(RuntimeError, "individual CL read tracker"):
                vs_cache.fixture_tracking(build, ("a.cpp", "b.cpp"), ("header.h",))

    def test_fixture_sources_require_workspace_outside_filetracker_exclusions(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            workspace = (root / "checkout").resolve()
            workspace.mkdir()
            with patch.dict(os.environ, {"GITHUB_WORKSPACE": str(workspace)}), \
                    patch.object(Path, "cwd", return_value=workspace):
                self.assertEqual(vs_cache.fixture_workspace({"TEMP": str(root / "temp")}), workspace)
                for key in ("TEMP", "TMP", "LOCALAPPDATA", "APPDATA", "PROGRAMDATA"):
                    with (self.subTest(key=key),
                          self.assertRaisesRegex(RuntimeError, "excluded from tracking")):
                        vs_cache.fixture_workspace({key: str(root)})
            with patch.dict(os.environ, {"GITHUB_WORKSPACE": str(workspace)}), \
                    patch.object(Path, "cwd", return_value=root.resolve()):
                with self.assertRaisesRegex(RuntimeError, "checked-out CI workspace"):
                    vs_cache.fixture_workspace({})

    def test_per_source_stats_must_correlate_and_exclude_configure(self):
        counts = {key: 0 for key in (*vs_cache.CACHE_COUNTERS, *vs_cache.BYPASS)}
        counts.update(cache_miss=2, preprocessed_cache_hit=1, unsupported_compiler_option=1)
        raw = ("# source/a.cpp\ncache_miss\npreprocessed_cache_miss\n"
               "# source/b.cpp\ncache_miss\n# source/c.c\npreprocessed_cache_hit\n"
               "# source/fence.cpp\nunsupported_compiler_option\n")
        self.assertEqual(vs_cache.request_summary(raw, counts)["cacheable_fraction"], 0.75)
        with self.assertRaisesRegex(RuntimeError, "probe reached"):
            vs_cache.request_summary(raw.replace("source/a.cpp", "C:/build/CMakeScratch/a.cpp"), counts)
        with self.assertRaisesRegex(RuntimeError, "disagree"):
            vs_cache.request_summary(raw, {**counts, "cache_miss": 3})
        with self.assertRaises(RuntimeError):
            vs_cache.request_summary(raw + "# source/invalid.cpp\ninternal_error\n", counts)

    def test_configured_real_compiler_and_generator_required(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            real = root / "cl.exe"
            real.write_bytes(b"real compiler")
            cache = root / "CMakeCache.txt"
            cache.write_text("CMAKE_GENERATOR:INTERNAL=Visual Studio 18 2026\n"
                             "CMAKE_CONFIGURATION_TYPES:STRING=Debug;Release\n", encoding="utf-8")
            config = root / "CMakeFiles" / "4.5.1"
            config.mkdir(parents=True)
            for lang in ("C", "CXX"):
                (config / f"CMake{lang}Compiler.cmake").write_text(
                    f'set(CMAKE_{lang}_COMPILER "{real.as_posix()}")\n', encoding="utf-8")
            with patch.object(vs_cache, "compiler_path", return_value=real):
                self.assertEqual(vs_cache.actual_compiler(root, {})["real_cl_sha256"], vs_cache.sha256(real))
                with self.assertRaises(RuntimeError):
                    vs_cache.actual_compiler(root, {}, "Ninja")
                (config / "CMakeCXXCompiler.cmake").write_text(
                    'set(CMAKE_CXX_COMPILER "masquerade/cl.exe")\n', encoding="utf-8")
                with self.assertRaisesRegex(RuntimeError, "differs from probed"):
                    vs_cache.actual_compiler(root, {})

    def test_fixture_covers_response_dependency_and_mandatory_forced_include(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            vs_cache.fixture(root)
            self.assertIn('#include "value.h"', (root / "middle.h").read_text())
            self.assertIn('#include "middle.h"', (root / "main.cpp").read_text())
            cmake = (root / "CMakeLists.txt").read_text()
            self.assertIn('"/showIncludes"', cmake)
            self.assertIn('"/FI${CMAKE_CURRENT_SOURCE_DIR}/fence.h"', cmake)
            self.assertIn("EXPECTED_NEGATIVE", cmake)
            self.assertIn("target_sources(cache_probe PRIVATE other.cpp)", cmake)
            self.assertIn("#error forced include required", (root / "fenced.cpp").read_text())



if __name__ == "__main__":
    unittest.main()
