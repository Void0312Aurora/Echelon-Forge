"""Ground-owned location of the existing repository verification fixture.

No descriptor parsing, resource admission, or geometry policy lives here.
"""
from pathlib import Path


DEFAULT_FIXTURE_DIR = (
    Path(__file__).resolve().parents[3]
    / "tests"
    / "scenario"
    / "fixtures"
    / "environment_substrate"
    / "arnis_bundle_v1"
    / "eastern_plain_infantry_phase1"
)
