"""Stop a test from depending on a document.

CI runs only the static checks when a change touches nothing but documents, so
any other test that opened one could break without CI noticing. Files that tests
or programs read belong outside docs/.
"""

import os
import sys

import pytest


_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))) + os.sep
_static_check_running = False


def _refuse_documents(event, args):
    if event != "open" or _static_check_running or not str(args[0]).endswith(".md"):
        return
    file = os.path.abspath(str(args[0]))
    if not file.startswith(_ROOT):
        return
    path = file[len(_ROOT):].replace(os.sep, "/")
    if path.startswith("docs/") or "/" not in path:
        raise AssertionError(f"{path} is a document; only a static_check test may read it")


sys.addaudithook(_refuse_documents)


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_protocol(item):
    global _static_check_running
    _static_check_running = item.get_closest_marker("static_check") is not None
    yield
    _static_check_running = False
