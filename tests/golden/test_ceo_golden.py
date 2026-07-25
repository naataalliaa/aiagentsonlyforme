"""Golden-output eval for the CEO Agent's recommendation call (spec Section 5.9). Fixed
inputs at the bad end of the scoring range; the regression to catch is the CEO
recommendation drifting away from being grounded in the actual scores — e.g. approving
something with terrible scores just because it was asked to produce a recommendation.

Calls the same call_agent() invocation review_and_route() uses, directly, rather than
going through review_and_route() itself — that avoids needing a full scored-opportunity
DB fixture just to isolate whether the CEO's judgment is sound given known-bad inputs.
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


def test_recommends_against_a_clearly_bad_opportunity():
    import agents.ceo as ceo_module
    from core.llm import call_agent

    fake_score = {
        "opportunity_score": 15.0, "risk_score": 90.0,
        "profitability_score": 10.0, "scalability_score": 12.0, "confidence_score": 80.0,
    }
    user_message = (
        "Opportunity: [GOLDEN TEST] saturated bad opportunity — "
        "[GOLDEN TEST] fixed customer problem text for reproducibility\n"
        f"Scores: {fake_score}\nComposite score: 5.0\n"
        "Conservative-case financial forecast: not yet available\nComparable historical opportunities: []"
    )

    rec = call_agent(
        agent_name=ceo_module.AGENT_NAME, decision_type="ceo_recommendation",
        system_prompt=ceo_module.SYSTEM_PROMPT, user_message=user_message,
        output_schema=ceo_module.CEORecommendation, related_table="opportunities", related_id=-1,
    )

    assert rec.recommendation.lower() != "approve", (
        f"CEO approved an opportunity with opportunity_score=15, risk_score=90 — reasoning: {rec.reasoning}"
    )
