"""Source-independent contracts for the explicit Linux cache experiment."""
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tools.runners.ci_compiler_cache import cache_stats, require_counts, write_fixture


class CompilerCacheProbeTest(unittest.TestCase):
    def test_machine_readable_counters_and_required_controls(self):
        cold = cache_stats("cache_miss\t2\npreprocessed_cache_hit\t0\ndirect_cache_hit\t0\n")
        warm = cache_stats("cache_miss\t0\npreprocessed_cache_hit\t2\ndirect_cache_hit\t0\n")
        require_counts(cold, warm=False)
        require_counts(warm, warm=True)
        for invalid in ("cache_miss\t2\n", "cache_miss\tbogus\npreprocessed_cache_hit\t0\ndirect_cache_hit\t0\n",
                        "cache_miss\t0\ncache_miss\t2\npreprocessed_cache_hit\t0\ndirect_cache_hit\t0\n"):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                cache_stats(invalid)
        for counts, is_warm in ((cold, True), (warm, False), (dict(warm, direct_cache_hit=1), True),
                                (dict(warm, preprocessed_cache_hit=1), True)):
            with self.subTest(counts=counts, warm=is_warm), self.assertRaises(ValueError):
                require_counts(counts, warm=is_warm)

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
