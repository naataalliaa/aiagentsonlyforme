"""Agent 2 — Market Research Agent.

Continuously surfaces candidate opportunities from monitored channels. Per Milestone 1
(spec Section 5.8), wired against exactly two channels to start: Reddit (read-only, real
API-shaped client) and Etsy trending search (stubbed until Etsy OAuth is configured).
Every discovered opportunity is written to Neon regardless of whether it is ever pursued
(spec Section 1.1) — nothing is filtered out before it is at least persisted.
"""
from pydantic import BaseModel, Field

from core.llm import call_agent
from db.queries import insert_opportunity
from integrations import etsy, reddit

AGENT_NAME = "market_research"

SYSTEM_PROMPT = """You are the Market Research Agent for a digital publishing business.
You are given a raw signal (a forum discussion, a marketplace trend snippet, etc.) from
one monitored channel. Your job is to decide whether it contains evidence of a genuine,
underserved customer problem worth investigating as a digital product opportunity.

Be skeptical. Most raw signals are noise. Only draft a real opportunity brief when there
is a specific, describable customer problem. If the signal is too vague or generic to act
on, say so plainly in the recommendation field rather than inventing a niche.

If the opportunity is tied to a specific season or calendar event (e.g., Halloween,
back-to-school, New Year's resolutions), set seasonal_target_month to that month name and
seasonal_lead_weeks to how many weeks of development runway you'd recommend before that
month starts, so this reaches the CEO with enough time to actually build and launch it
before the window closes (spec decision rule). For non-seasonal, evergreen opportunities,
leave seasonal_target_month empty and seasonal_lead_weeks at 0."""


class OpportunityBrief(BaseModel):
    niche: str = Field(description="Specific niche/category, e.g. 'ADHD-friendly meal planning printables'")
    customer_problem: str = Field(description="The specific pain point evidenced in the signal")
    estimated_demand: str = Field(description="low | medium | high, with a one-line justification folded in")
    competition_level: str = Field(description="low | medium | high")
    trend_direction: str = Field(description="rising | stable | declining")
    seasonal_behavior: str = Field(description="none | seasonal:<description>")
    seasonal_target_month: str = Field(description="Month name if seasonal (e.g. 'October'), else empty string")
    seasonal_lead_weeks: int = Field(description="Recommended development lead time in weeks if seasonal, else 0")
    recommendation: str = Field(description="pursue | monitor | discard, with a one-line reason")
    reasoning: str = Field(description="Why this brief was drafted this way — the audit trail")
    confidence: float = Field(ge=0, le=1)


def collect_raw_signals(limit_per_channel: int = 3) -> list[dict]:
    """Pulls raw text signals from each monitored channel. Etsy is stubbed (no OAuth yet);
    Reddit is a real read-only client shape that degrades to mock data without credentials.
    """
    signals = []
    for text in reddit.fetch_pain_point_threads(limit=limit_per_channel):
        signals.append({"channel": "reddit", "raw_text": text})
    for text in etsy.fetch_trending_listings(limit=limit_per_channel):
        signals.append({"channel": "etsy", "raw_text": text})
    return signals


def draft_opportunity_brief(channel: str, raw_text: str) -> tuple[int | None, OpportunityBrief]:
    brief = call_agent(
        agent_name=AGENT_NAME,
        decision_type="opportunity_brief",
        system_prompt=SYSTEM_PROMPT,
        user_message=f"Channel: {channel}\n\nRaw signal:\n{raw_text}",
        output_schema=OpportunityBrief,
    )

    opportunity_id = None
    if brief.recommendation.lower().startswith("discard"):
        # Still logged via call_agent's agent_decisions write (spec 1.1: rejected ideas are
        # never silently dropped) but not promoted to a full opportunity row.
        pass
    else:
        opportunity_id = insert_opportunity(
            niche=brief.niche,
            customer_problem=brief.customer_problem,
            source_channel=channel,
            raw_signals={"raw_text": raw_text},
            estimated_demand=brief.estimated_demand,
            competition_level=brief.competition_level,
            trend_direction=brief.trend_direction,
            seasonal_behavior=brief.seasonal_behavior,
            seasonal_lead_weeks=brief.seasonal_lead_weeks or None,
            seasonal_target_month=brief.seasonal_target_month or None,
        )
    return opportunity_id, brief


def run_scan(limit_per_channel: int = 3) -> list[int]:
    """One full research pass: collect signals, draft a brief for each, persist qualifying ones."""
    new_opportunity_ids = []
    for signal in collect_raw_signals(limit_per_channel=limit_per_channel):
        opportunity_id, _brief = draft_opportunity_brief(signal["channel"], signal["raw_text"])
        if opportunity_id is not None:
            new_opportunity_ids.append(opportunity_id)
    return new_opportunity_ids
