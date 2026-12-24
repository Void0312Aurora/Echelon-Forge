"""Source-independent contracts for the explicit Linux cache experiment."""
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from tools.runners.ci_compiler_cache import (
    COVERAGE_COMPILE_FLAGS, STRICT_CONFIG, actual_counts, build_contract_fingerprint, cache_stats, require_counts,
    source_cache_counts, strict_configuration, verify_build, verify_configuration, write_configuration, write_fixture,
)


class CompilerCacheProbeTest(unittest.TestCase):
    def test_machine_readable_counters_and_required_controls(self):
        cold = cache_stats("cache_miss\t2\npreprocessed_cache_hit\t0\ndirect_cache_hit\t0\n")
        warm = cache_stats("cache_miss\t0\npreprocessed_cache_hit\t2\ndirect_cache_hit\t0\n")
        require_counts(cold, misses=2, hits=0)
        require_counts(warm, misses=0, hits=2)
        for invalid in ("cache_miss\t2\n", "cache_miss\tbogus\npreprocessed_cache_hit\t0\ndirect_cache_hit\t0\n",
                        "cache_miss\t0\ncache_miss\t2\npreprocessed_cache_hit\t0\ndirect_cache_hit\t0\n"):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                cache_stats(invalid)
        partial = dict(cold, cache_miss=1, preprocessed_cache_hit=1)
        require_counts(partial, misses=1, hits=1)
        for counts in (cold, dict(warm, direct_cache_hit=1), dict(warm, preprocessed_cache_hit=1)):
            with self.subTest(counts=counts), self.assertRaises(ValueError):
                require_counts(counts, misses=0, hits=2)
        actual_counts(partial)
        for counts in (dict(warm, direct_cache_hit=1), dict(cold, cache_miss=0)):
            with self.subTest(counts=counts), self.assertRaises(ValueError):
                actual_counts(counts)

    def test_strict_configuration_preserves_second_preprocessing_across_versions(self):
        for version, legacy in (("4.11.2", True), ("4.12.3", False), ("4.13", False)):
            version_text = f"ccache version {version}\nFeatures: file-storage"
            expected = dict(STRICT_CONFIG)
            if legacy:
                expected["run_second_cpp"] = "true"
            with self.subTest(version=version), TemporaryDirectory() as tmp:
                config = Path(tmp) / "ccache.conf"
                def get_config(args, env):
                    if args[-1] == "--version":
                        return version_text
                    return expected[args[-1]]
                with patch("tools.runners.ci_compiler_cache.output", side_effect=get_config):
                    write_configuration("ccache", {"CCACHE_CONFIGPATH": str(config)})
                    written = dict(line.split(" = ", 1) for line in config.read_text().splitlines())
                    self.assertEqual(written, {**expected, "max_size": "1G"})
                for field in expected:
                    def overridden(args, env):
                        return "unexpected" if args[-1] == field else get_config(args, env)
                    with patch("tools.runners.ci_compiler_cache.output", side_effect=overridden), \
                            self.assertRaisesRegex(ValueError, field):
                        verify_configuration("ccache", {})
        for version in ("ccache version 5.0", "unknown", "ccache version 3.7"):
            with self.subTest(version=version), self.assertRaises(ValueError):
                strict_configuration(version)

    def test_namespace_tracks_policy_not_generated_or_local_source_changes(self):
        with TemporaryDirectory() as tmp:
            repo = Path(tmp)
            def git(*args):
                subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)
            def commit():
                git("add", ".")
                git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
                    "-c", "commit.gpgsign=false", "commit", "-qm", "fixture")

            git("init", "-q")
            (repo / "CMakeLists.txt").write_text("project(cache LANGUAGES CXX)")
            (repo / "fixture.cpp").write_text("int a = 1;")
            commit()
            key = build_contract_fingerprint(repo)
            # Generated files from checkout/Wheel builds must not poison the key.
            (repo / "build").mkdir()
            (repo / "build" / "generated.cmake").write_text("generated")
            self.assertEqual(key, build_contract_fingerprint(repo))
            (repo / "build" / "generated.cmake").unlink()
            (repo / "fixture.cpp").write_text("int a = 2;")
            commit()
            self.assertEqual(key, build_contract_fingerprint(repo))
            (repo / "CMakeLists.txt").write_text("project(cache LANGUAGES CXX C)")
            commit()
            self.assertNotEqual(key, build_contract_fingerprint(repo))

    def test_wheel_cache_evidence_excludes_configure_and_external_sources(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "source"
            build = root / "build"
            log = root / "stats.log"
            log.write_text(f"# {build}/CMakeCXXCompilerABI.cpp\ncache_miss\n"
                           f"# {source}/src/native.cpp\npreprocessed_cache_hit\n"
                           f"# {source}/native/kernel.cpp\ncache_miss\n"
                           f"# {source}/src-other/file.cpp\ncache_miss\n"
                           f"# {root}/external/dep.cpp\ncache_miss\n")
            counts = source_cache_counts(log, source, build)
            self.assertEqual(counts, {"cache_miss": 1, "preprocessed_cache_hit": 1, "direct_cache_hit": 0})
            actual_counts(counts)
            log.write_text(f"# {build}/CMakeCXXCompilerABI.cpp\ncache_miss\n")
            with self.assertRaisesRegex(ValueError, "no cacheable compiler"):
                actual_counts(source_cache_counts(log, source, build))

    def test_coverage_cache_verifies_exact_atomic_flags_for_both_languages(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            for name in ("cc", "c++", "ccache"):
                (root / name).touch()
            (root / "fixture.gcno").touch()
            values = {
                "CMAKE_HOME_DIRECTORY": str(root),
                "CMAKE_C_COMPILER": str(root / "cc"),
                "CMAKE_CXX_COMPILER": str(root / "c++"),
                "CMAKE_C_COMPILER_LAUNCHER": str(root / "ccache"),
                "CMAKE_CXX_COMPILER_LAUNCHER": str(root / "ccache"),
                "CMAKE_BUILD_TYPE": "Debug",
                "CMAKE_C_FLAGS": COVERAGE_COMPILE_FLAGS,
                "CMAKE_CXX_FLAGS": COVERAGE_COMPILE_FLAGS,
                "CMAKE_EXE_LINKER_FLAGS": "--coverage",
                "CMAKE_SHARED_LINKER_FLAGS": "--coverage",
            }
            with patch("tools.runners.ci_compiler_cache.verify_configuration"), \
                    patch("tools.runners.ci_compiler_cache.compiler_path",
                          side_effect=lambda name: str(root / name)), \
                    patch("tools.runners.ci_compiler_cache.output",
                          return_value="cache_miss\t2\npreprocessed_cache_hit\t0\ndirect_cache_hit\t0\n"), \
                    patch("tools.runners.ci_compiler_cache.cmake_values", return_value=values):
                self.assertEqual(verify_build(root, root, "coverage", "cc", "c++")["cache_miss"], 2)
                for key in ("CMAKE_C_FLAGS", "CMAKE_CXX_FLAGS"):
                    values[key] = "--coverage -O0 -g"
                    with self.subTest(key=key), self.assertRaisesRegex(ValueError, key):
                        verify_build(root, root, "coverage", "cc", "c++")
                    values[key] = COVERAGE_COMPILE_FLAGS

    @unittest.skipUnless(shutil.which("cc") and shutil.which("c++"), "C/C++ compiler unavailable")
    def test_fixture_observes_header_from_both_languages(self):
        # This verifies the miniature fixture independently of ccache/CMake;
        # it is not the real warm-cache/dependency replay probe.
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_fixture(root)
            for expected, value in (("34", 17), ("46", 23)):
                (root / "value.h").write_text(f"#define VALUE {value}\n", encoding="utf-8")
                subprocess.run(["cc", "-c", "fixture.c", "-o", "fixture.o", "-MMD", "-MF", "fixture.d"],
                               cwd=root, check=True)
                subprocess.run(["c++", "-c", "main.cpp", "-o", "main.o", "-MMD", "-MF", "main.d"],
                               cwd=root, check=True)
                subprocess.run(["c++", "fixture.o", "main.o", "-o", "probe"], cwd=root, check=True)
                self.assertEqual(subprocess.check_output([str(root / "probe")], text=True).strip(), expected)
                for depfile in ("fixture.d", "main.d"):
                    self.assertIn("value.h", (root / depfile).read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
