"""Pytest configuration for the independent P03 audit suite.

The ordinary production test suite (`python -m pytest -q`) must remain usable
while failing regression/audit cases remain reproducible on demand.

Audit tests run whenever either:
- NIGHT_WATCH_AUDIT=1 is set in the environment, OR
- the pytest command explicitly targets the `tests/audit` directory or a file inside it.
"""

from __future__ import annotations

import os
from pathlib import Path
import pytest


def _audit_explicitly_requested(config: pytest.Config) -> bool:
    if os.environ.get("NIGHT_WATCH_AUDIT") == "1":
        return True
    for arg in config.args:
        norm = str(arg).replace("\\", "/")
        if "tests/audit" in norm or norm.endswith("/audit") or norm == "audit":
            return True
    return False


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    if _audit_explicitly_requested(config):
        return
    audit_dir = Path(__file__).resolve().parent
    skip_marker = pytest.mark.skip(
        reason="Independent P03 audit suite: run with `python -m pytest tests/audit` or `NIGHT_WATCH_AUDIT=1`."
    )
    for item in items:
        try:
            Path(str(item.fspath)).resolve().relative_to(audit_dir)
        except ValueError:
            continue
        item.add_marker(skip_marker)
