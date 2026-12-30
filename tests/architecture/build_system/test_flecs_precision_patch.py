from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest


PATCH = Path(__file__).resolve().parents[3] / "cmake/patches/flecs_exact_json_precision.cmake"
ORIGINAL = """flecs_strbuf_ftoa(b, flt, 10, nan_delim);
const char *result = flecs_parse_digit(json, token);
if (!strchr(token, '.')) {
}
void ecs_reset_clock(
    ecs_world_t *world)
{
    world->info.world_time_total = 0;
    world->info.world_time_total_raw = 0;
}
"""


def _apply(source: Path, output: Path) -> subprocess.CompletedProcess[str]:
    cmake = shutil.which("cmake")
    if cmake is None:
        pytest.skip("CMake is required to exercise the dependency patch")
    return subprocess.run(
        [cmake, f"-DFLECS_SOURCE_FILE={source.as_posix()}", f"-DFLECS_OUTPUT_FILE={output.as_posix()}",
         "-P", str(PATCH)],
        text=True,
        capture_output=True,
        check=False,
        timeout=30,
    )


def test_precision_patch_can_be_applied_repeatedly(tmp_path: Path) -> None:
    source = tmp_path / "flecs.c"
    source.write_text(ORIGINAL, encoding="utf-8")
    original = source.read_bytes()
    output = tmp_path / "patched.c"
    first = _apply(source, output)
    assert first.returncode == 0, first.stderr
    assert source.read_bytes() == original
    patched = output.read_bytes()
    assert patched.count(b"void ef_flecs_restore_clock(") == 1
    second = _apply(output, tmp_path / "repeated.c")
    assert second.returncode == 0, second.stderr
    assert (tmp_path / "repeated.c").read_bytes() == patched
    assert source.read_bytes() == original


@pytest.mark.parametrize("mode", ["missing", "duplicate_original", "duplicate_patched"])
def test_precision_patch_rejects_drift_without_writing(tmp_path: Path, mode: str) -> None:
    source = tmp_path / "flecs.c"
    contents = ORIGINAL
    if mode == "missing":
        contents = contents.replace("void ecs_reset_clock(", "void renamed_reset_clock(")
    elif mode == "duplicate_original":
        contents += ORIGINAL
    else:
        source.write_text(contents, encoding="utf-8")
        patched = tmp_path / "patched.c"
        assert _apply(source, patched).returncode == 0
        contents = patched.read_text(encoding="utf-8") * 2
    source.write_text(contents, encoding="utf-8")
    before = source.read_bytes()
    output = tmp_path / "rejected.c"
    result = _apply(source, output)
    assert not output.exists()
    assert result.returncode != 0
    assert "requires exactly one pinned" in result.stderr
    assert source.read_bytes() == before
