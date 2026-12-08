"""Frontend editor configuration must type-check without emitting build artifacts."""

from __future__ import annotations

import json

from pathlib import Path

WEB_VIZ_DIR = Path(__file__).resolve().parents[2] / "examples" / "viz" / "web_viz"


def test_jsconfig_exists_and_is_buildless() -> None:
    jsconfig_path = WEB_VIZ_DIR / "jsconfig.json"
    assert jsconfig_path.is_file()
    jsconfig = json.loads(jsconfig_path.read_text(encoding="utf-8"))
    options = jsconfig["compilerOptions"]
    assert options["noEmit"] is True
    # Vendored three.js resolves through paths, not a package manager.
    assert "three" in options["paths"]
    assert "static/vendor/**" in jsconfig["exclude"]
