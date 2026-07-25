"""Registers the 'golden' marker (spec Section 5.9: golden-output eval sets) and keeps
those tests out of the default `pytest` run, since each one makes a real, billed Claude
API call. Run them explicitly with `pytest --run-golden` or `RUN_GOLDEN_TESTS=1 pytest`
whenever an agent's prompt changes, to catch silent quality regressions.
"""
import os

import pytest


def pytest_addoption(parser):
    parser.addoption(
        "--run-golden", action="store_true", default=False,
        help="Run golden-output eval tests (spec Section 5.9) — these make real, billed Claude API calls.",
    )


def pytest_configure(config):
    config.addinivalue_line(
        "markers", "golden: costs real API tokens; run explicitly with --run-golden or RUN_GOLDEN_TESTS=1",
    )


def pytest_collection_modifyitems(config, items):
    if config.getoption("--run-golden") or os.getenv("RUN_GOLDEN_TESTS") == "1":
        return
    skip_golden = pytest.mark.skip(reason="golden eval tests cost real API tokens — pass --run-golden or set RUN_GOLDEN_TESTS=1")
    for item in items:
        if "golden" in item.keywords:
            item.add_marker(skip_golden)
