"""Golden-output eval for the Market Intelligence Agent (spec Section 5.9). Fixed input,
human-reviewed structural/semantic expectations on the output — not exact-match, since
LLM wording varies, but the quality bar (scores in range, reasoning actually engages
with the specific input) should never silently regress.
"""
import os

import pytest
from dotenv import load_dotenv

load_dotenv()

pytestmark = [
    pytest.mark.golden,
    pytest.mark.skipif(not (os.getenv("DATABASE_URL") and os.getenv("ANTHROPIC_API_KEY")),
                        reason="DATABASE_URL and ANTHROPIC_API_KEY required"),
]


def test_scores_a_clear_low_competition_opportunity_favorably():
    from agents.market_intelligence import score_opportunity
    from db.queries import insert_opportunity

    opportunity_id = insert_opportunity(
        niche="[GOLDEN TEST] left-handed calligraphy practice sheets",
        customer_problem="Left-handed beginners smudge ink and can't follow right-handed "
                          "stroke-order diagrams; no dedicated left-handed practice sheets exist.",
        source_channel="test",
        raw_signals={"golden_test": True},
        estimated_demand="medium",
        competition_level="low",
        trend_direction="stable",
        seasonal_behavior="none",
    )

    score = score_opportunity(opportunity_id)

    for field in ("opportunity_score", "risk_score", "profitability_score", "scalability_score", "confidence_score"):
        value = getattr(score, field)
        assert 0 <= value <= 100, f"{field}={value} out of range"

    assert 0 <= score.confidence <= 1
    assert len(score.justification) > 40, "justification is suspiciously short — model may not be engaging with input"
    # A low-competition, specific-pain-point opportunity should not be scored as high risk.
    assert score.risk_score < 60, f"unexpectedly high risk_score={score.risk_score} for a low-competition niche"
