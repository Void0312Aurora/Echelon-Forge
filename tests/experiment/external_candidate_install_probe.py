"""Installed-wheel consumer: external candidate unsupported absence, not execution.

Run via ``<wheel-venv-python> -I -B <absolute-path-to-this-file>`` from outside
this checkout, after installing the production wheel. No source import or
pytest/bootstrap fallback is allowed; the probe itself uses only the stdlib.
"""

from __future__ import annotations

from importlib.util import find_spec
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory


MODULE = "ef_runtime_candidate_py"
REPO_ROOT = Path(__file__).resolve().parents[2]


def main() -> None:
    assert sys.flags.isolated and sys.dont_write_bytecode, "use python -I -B"
    assert sys.prefix != sys.base_prefix, "use an isolated wheel virtual environment"
    assert not Path.cwd().resolve().is_relative_to(REPO_ROOT), "run outside the repository"
    assert not any(Path(p).resolve().is_relative_to(REPO_ROOT) for p in sys.path), sys.path
    prefix = Path(sys.prefix).resolve()

    # Check origins before importing project code, including the child CLI's
    # module. Presence in a clean installed environment is not a native claim.
    for name in (
        "python",
        "python.experiment",
        "python.experiment.runtime_candidate",
        "python.experiment.native_pilot_comparison",
    ):
        spec = find_spec(name)
        assert spec is not None and spec.origin is not None, name
        origin = Path(spec.origin).resolve()
        assert origin.is_relative_to(prefix), (name, origin, prefix)
        print(f"installed {name}: {origin}")

    assert find_spec(MODULE) is None, f"unexpected external module: {MODULE}"
    from python.experiment.runtime_candidate import (
        RuntimeCandidateUnavailableError,
        load_external_native_candidate,
    )

    try:
        load_external_native_candidate()
    except RuntimeCandidateUnavailableError as error:
        assert MODULE in str(error)
        assert "maintained build and wheel do not provide" in str(error)
        print(f"explicit unsupported absence: {error}")
    else:
        raise AssertionError("external candidate loader unexpectedly succeeded")
    assert MODULE not in sys.modules
    assert "ef_py" not in sys.modules, "unexpected maintained facade fallback"

    with TemporaryDirectory(prefix="external-candidate-wheel-") as directory:
        output = Path(directory) / "must-not-exist" / "report.json"
        result = subprocess.run(
            [
                sys.executable, "-I", "-B", "-m", "python.experiment.native_pilot_comparison",
                "--output", str(output),
            ],
            cwd=directory,
            capture_output=True,
            text=True,
            check=False,
        )
        assert result.returncode == 2, (result.returncode, result.stdout, result.stderr)
        assert result.stdout == "", result.stdout
        assert MODULE in result.stderr, result.stderr
        assert "maintained build and wheel do not provide" in result.stderr, result.stderr
        assert "Traceback" not in result.stderr, result.stderr
        assert not output.parent.exists(), "unsupported CLI created output"
        assert not any(Path(directory).iterdir()), "unsupported CLI created artifacts"
        print(f"unsupported CLI exit: {result.returncode}\n{result.stderr}", end="")
    print("Installed external-candidate absence verified; no native-candidate qualification.")


if __name__ == "__main__":
    main()
