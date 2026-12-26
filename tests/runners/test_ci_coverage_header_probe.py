from collections import Counter
import json
import shutil
import subprocess
import sys

import pytest

from tools.runners import ci_coverage_header_probe as probe
from tools.runners import ci_coverage_sharding as sharding
from tools.runners.ci_compiler_cache import COVERAGE_COMPILE_FLAGS


def test_exact_header_note_scope_rejects_project_and_new_functions():
    external = ("a.gcno", "_Zexternal", "<build>/" + probe.HEADER_ROOT + "/fixture.hpp", "1:1-1:2")
    project = ("a.gcno", "_Zproject", "/repo/src/local.cpp", "1:1-1:2")
    baseline = Counter([external, project])
    assert probe.check_notes(baseline, Counter([project]))["match"]
    assert not probe.check_notes(baseline, Counter([external]))["match"]
    assert not probe.check_notes(baseline, Counter([project, project]))["match"]


def test_canonical_commands_reject_unexpected_selector(tmp_path):
    root = tmp_path / "build"
    root.mkdir()
    record = {"directory": str(root), "file": "/repo/src/local.cpp",
              "command": f"c++ {COVERAGE_COMPILE_FLAGS} {probe.exclusion_flag(root)} -o main.o"}
    (root / "compile_commands.json").write_text(json.dumps([record]))
    assert probe.canonical_commands(root, True)
    with pytest.raises(RuntimeError, match="unexpected profile selector"):
        probe.canonical_commands(root, False)


@pytest.mark.skipif(sys.platform != "linux" or not all(shutil.which(x) for x in ("g++", "gcov-dump", "gcovr")),
                    reason="requires actual GNU coverage toolchain")
def test_actual_gcc_exact_header_filter_preserves_project_presence(tmp_path):
    source = tmp_path / "src"
    source.mkdir()
    (source / "main.cpp").write_text(
        '#include "nlohmann/fixture.hpp"\n#include <string>\n'
        'int local(int n) { int r=external(n); if(r==2) return FIXTURE_BR(r); '
        'return r+int(std::string("abc").size()); }\n'
        'int main(){return local(1)!=2 || local(3)!=9;}\n')
    output = tmp_path / "reports"
    output.mkdir()
    notes = []
    reports = []
    for name, filtered in (("control", False), ("experiment", True)):
        build = tmp_path / name
        header = build / probe.HEADER_ROOT
        header.mkdir(parents=True)
        (header / "fixture.hpp").write_text(
            '#pragma once\ntemplate<typename T> __attribute__((noinline)) T external(T x) '
            '{ if(x>T{2}) return x*2; return x+1; }\n'
            '#define FIXTURE_BR(x) ((x)>2 ? (x)+1 : (x))\n')
        flags = [probe.exclusion_flag(build)] if filtered else []
        subprocess.run(["g++", *COVERAGE_COMPILE_FLAGS.split(), *flags, "-I", str(header.parent),
                        "-c", str(source / "main.cpp"), "-o", str(build / "main.o")], check=True)
        subprocess.run(["g++", "--coverage", str(build / "main.o"), "-o", str(build / "probe")], check=True)
        subprocess.run([str(build / "probe")], check=True)
        notes.append(probe.note_functions(build))
        report = output / f"{name}.json"
        subprocess.run(["gcovr", "-r", str(tmp_path), "--object-directory", str(build),
                        "--filter", str(source) + "/", "--json", str(report), str(build)], check=True)
        reports.append(report)
    assert probe.check_notes(*notes)["match"]
    sharding.compare_coverage(*reports, output)
