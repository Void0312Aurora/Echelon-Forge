"""Every relative link in a tracked Markdown page leads to an existing file."""

import posixpath
import re
import subprocess
from pathlib import Path
from urllib.parse import unquote, urlsplit

import pytest


pytestmark = pytest.mark.static_check
ROOT = Path(__file__).resolve().parents[3]
INLINE_LINK = re.compile(r"\]\(\s*(?:<([^>\n]+)>|([^\s()]+))(?:\s+[^)]*)?\s*\)")
REFERENCE_LINK = re.compile(r"^\s{0,3}\[[^\]\n]+\]:\s*(?:<([^>\n]+)>|([^\s]+))")
FENCE = re.compile(r"^\s{0,3}(`{3,}|~{3,})(.*)$")


def page_errors(root: Path, page: str) -> list[str]:
    fence, targets = None, []
    for line in (root / page).read_text(encoding="utf-8").splitlines():
        match = FENCE.match(line)
        if fence:
            if match and match[1].startswith(fence) and not match[2].strip():
                fence = None
        elif match:
            fence = match[1]
        else:
            for pattern in (INLINE_LINK, REFERENCE_LINK):
                targets.extend(m[1] or m[2] for m in pattern.finditer(line))
    errors = [f"{page}: unclosed code block"] if fence else []
    for target in targets:
        url = urlsplit(target)
        if url.scheme or url.netloc or not url.path:
            continue
        path = posixpath.normpath(posixpath.join(posixpath.dirname(page), unquote(url.path)))
        if path.startswith("../") or not (root / path).exists():
            errors.append(f"{page}: broken link {target!r}")
    return errors


def test_links_in_tracked_pages_resolve() -> None:
    pages = subprocess.run(["git", "-C", str(ROOT), "ls-files", "-z", "*.md"], check=True, capture_output=True,
                           encoding="utf-8").stdout.split("\0")[:-1]
    assert pages
    assert [error for page in pages for error in page_errors(ROOT, page)] == []


@pytest.mark.parametrize("text, error", [
    ("[gone](missing.md)\n", "broken link"),
    ("[up](../../outside.md)\n", "broken link"),
    ("[gone]: missing.md\n", "broken link"),
    ("```sh\nls\n", "unclosed code block"),
    ("```md\n[example](missing.md)\n```\n[web](https://example.invalid/x) [here](#top) [code](../code.py#L1)\n", ""),
])
def test_what_counts_as_an_error(tmp_path: Path, text: str, error: str) -> None:
    (tmp_path / "docs").mkdir()
    (tmp_path / "code.py").touch()
    (tmp_path / "docs/page.md").write_text(text, encoding="utf-8")
    errors = page_errors(tmp_path, "docs/page.md")
    assert error in errors[0] if error else errors == []
