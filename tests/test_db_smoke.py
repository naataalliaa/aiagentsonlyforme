"""Milestone 0 'done when' check (spec Section 5.8): a test row can be written and
read from a table. Skipped automatically if DATABASE_URL isn't configured yet.
"""
import os

import pytest
from dotenv import load_dotenv

load_dotenv()  # must run before the skipif below is evaluated at collection time

pytestmark = pytest.mark.skipif(not os.getenv("DATABASE_URL"), reason="DATABASE_URL not set")


def test_can_write_and_read_opportunity():
    from db.queries import insert_opportunity, list_opportunities

    new_id = insert_opportunity(
        niche="test-smoke-niche",
        customer_problem="smoke test row, safe to ignore/delete",
        source_channel="test",
        raw_signals={"smoke": True},
        estimated_demand="low",
        competition_level="low",
        trend_direction="stable",
        seasonal_behavior="none",
    )
    rows = list_opportunities(limit=200)
    assert any(r["id"] == new_id for r in rows)
