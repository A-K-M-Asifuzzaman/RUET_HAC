"""Pytest gating for P06.1 max-score verification suite.

Runs when NIGHT_WATCH_MAX_SCORE=1 is set or when `max_score_audit` is passed
on the pytest command line, keeping ordinary `pytest -q` and P01-P05 gates clean.
"""

from __future__ import annotations

import os
from pathlib import Path
import pytest


def _requested(config: pytest.Config) -> bool:
    if os.environ.get("NIGHT_WATCH_MAX_SCORE") == "1":
        return True
    for arg in config.args:
        if "max_score_audit" in str(arg).replace("\\", "/"):
            return True
    return False


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    if _requested(config):
        return
    suite_dir = Path(__file__).resolve().parent
    marker = pytest.mark.skip(
        reason="P06.1 max-score suite: run with `python -m pytest tests/max_score_audit` or `NIGHT_WATCH_MAX_SCORE=1`."
    )
    for item in items:
        try:
            Path(str(item.fspath)).resolve().relative_to(suite_dir)
        except ValueError:
            continue
        item.add_marker(marker)
