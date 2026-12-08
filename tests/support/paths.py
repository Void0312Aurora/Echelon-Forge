from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from python.runtime_bootstrap import repo_root as runtime_repo_root


REPO_ROOT = Path(runtime_repo_root()).resolve()


def repo_path(*parts: str | os.PathLike[str]) -> Path:
  path = REPO_ROOT
  for part in parts:
    path /= part
  return path


def read_json(path: str | os.PathLike[str]) -> Any:
  return json.loads(Path(path).read_text(encoding="utf-8"))
