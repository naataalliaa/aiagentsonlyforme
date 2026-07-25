"""Seeds clearly-labeled demo data so the dashboard is viewable without spending any
LLM tokens. Not part of the platform's runtime — purely for a first look at the UI.

Usage: python scripts/seed_demo_data.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db.queries import (
    create_approval,
    insert_intelligence_score,
    insert_opportunity,
    log_decision,
    record_spend,
)


def seed():
    opp1 = insert_opportunity(
        niche="[DEMO] ADHD-friendly reading tracker printables",
        customer_problem="Parents on r/homeschool want a reading-minutes tracker their ADHD kid "
                          "will actually use — existing options are too babyish or too text-heavy.",
        source_channel="reddit",
        raw_signals={"demo": True, "source": "seed script"},
        estimated_demand="medium",
        competition_level="low",
        trend_direction="rising",
        seasonal_behavior="none",
    )
    insert_intelligence_score(
        opportunity_id=opp1,
        scoring_model_version="v1",
        opportunity_score=78,
        risk_score=12,
        profitability_score=71,
        scalability_score=64,
        confidence_score=68,
        justification={"text": "[DEMO] Low competition, clear pain point, but demand evidence "
                                "comes from a single thread so far."},
    )

    opp2 = insert_opportunity(
        niche="[DEMO] Freelancer invoice template with deposit tracking",
        customer_problem="Freelancers on r/smallbusiness hacking together spreadsheets to handle "
                          "partial deposits — no clean template exists for this specific workflow.",
        source_channel="reddit",
        raw_signals={"demo": True, "source": "seed script"},
        estimated_demand="medium",
        competition_level="medium",
        trend_direction="stable",
        seasonal_behavior="none",
    )
    insert_intelligence_score(
        opportunity_id=opp2,
        scoring_model_version="v1",
        opportunity_score=82,
        risk_score=8,
        profitability_score=75,
        scalability_score=70,
        confidence_score=74,
        justification={"text": "[DEMO] Strong, specific pain point with a clear willingness-to-pay signal."},
    )

    opp3 = insert_opportunity(
        niche="[DEMO] Boho nursery wall art bundle",
        customer_problem="Generic decor niche — signal is mostly competitor-volume noise, not a "
                          "distinct customer problem.",
        source_channel="etsy",
        raw_signals={"demo": True, "source": "seed script"},
        estimated_demand="high",
        competition_level="high",
        trend_direction="stable",
        seasonal_behavior="none",
    )
    insert_intelligence_score(
        opportunity_id=opp3,
        scoring_model_version="v1",
        opportunity_score=41,
        risk_score=25,
        profitability_score=38,
        scalability_score=45,
        confidence_score=60,
        justification={"text": "[DEMO] Market is saturated; below the CEO's minimum opportunity "
                                "score threshold, archived rather than routed for approval."},
    )

    create_approval(
        related_table="opportunities",
        related_id=opp1,
        requested_by_agent="ceo",
        reason="[DEMO] Strong composite score, low risk, clear underserved niche. Recommend "
               "approving for concept development.\n\nKey risks: demand evidence is currently "
               "single-source; worth a second research pass before committing design budget.",
    )
    create_approval(
        related_table="opportunities",
        related_id=opp2,
        requested_by_agent="ceo",
        reason="[DEMO] Highest composite score in this batch — specific pain point, plausible "
               "willingness to pay, low risk. Recommend approving.\n\nKey risks: moderate "
               "competition means differentiation in Innovation & Ideation matters here.",
    )

    record_spend("market_research", tokens_used=4200, usd_spent=0.038)
    record_spend("market_intelligence", tokens_used=3100, usd_spent=0.041)
    record_spend("ceo", tokens_used=1800, usd_spent=0.019)

    log_decision(
        agent_name="market_research",
        decision_type="opportunity_brief",
        inputs={"demo": True, "note": "seeded for UI preview, not a real agent call"},
        output={"niches_drafted": 3},
        reasoning="[DEMO] Seed script populated 3 sample opportunity briefs to preview the dashboard.",
    )
    log_decision(
        agent_name="orchestration",
        decision_type="pipeline_pass",
        inputs={},
        output={"new_opportunities": [opp1, opp2, opp3], "newly_scored": [opp1, opp2, opp3], "ceo_reviewed": 3},
        reasoning="[DEMO] Simulated one full pipeline pass for preview purposes.",
    )

    print(f"Seeded demo opportunities: {opp1}, {opp2}, {opp3}")


if __name__ == "__main__":
    seed()
