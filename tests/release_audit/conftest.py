"""Pytest configuration for the P05 final release verification suite.

Keeps ordinary `python -m pytest -q` usable while running the release audit
whenever NIGHT_WATCH_AUDIT=1, NIGHT_WATCH_RELEASE_AUDIT=1, or tests/release_audit
is explicitly passed on the pytest command line.
"""

from __future__ import annotations

import os
from pathlib import Path
import pytest


def _release_audit_requested(config: pytest.Config) -> bool:
    if os.environ.get("NIGHT_WATCH_RELEASE_AUDIT") == "1":
        return True
    for arg in config.args:
        norm = str(arg).replace("\\", "/")
        if "release_audit" in norm:
            return True
    return False


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    if _release_audit_requested(config):
        return
    suite_dir = Path(__file__).resolve().parent
    marker = pytest.mark.skip(
        reason="P05 release verification suite: run with `python -m pytest tests/release_audit` or `NIGHT_WATCH_RELEASE_AUDIT=1`."
    )
    for item in items:
        try:
            Path(str(item.fspath)).resolve().relative_to(suite_dir)
        except ValueError:
            continue
        item.add_marker(marker)
