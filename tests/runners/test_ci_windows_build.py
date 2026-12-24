"""Contracts for Windows measurement and explicit compiler-cache experiments."""
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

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


if __name__ == "__main__":
    unittest.main()
