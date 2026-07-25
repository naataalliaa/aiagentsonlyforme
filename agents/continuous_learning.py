"""Agent 19 — Continuous Learning Agent (skeleton).

Mission: run post-mortems comparing forecasts/decisions to realized outcomes, and
propose (never silently apply) adjustments to other agents' scoring/prompts. Deliberately
inert until Milestone 6 (spec Section 5.8) — activating it before 5-10 products have real
outcome data in Neon would leave it with nothing to learn from, per Section 4's phasing
rationale.
"""
from pydantic import BaseModel, Field

from agents._stub import log_not_implemented

AGENT_NAME = "continuous_learning"


class ProposedAdjustment(BaseModel):
    target_agent: str
    variance_summary: str
    proposed_adjustment: str
    reasoning: str
    confidence: float = Field(ge=0, le=1)


def run_post_mortem(product_id: int) -> None:
    log_not_implemented(AGENT_NAME, "proposed_adjustment", {"product_id": product_id})
    raise NotImplementedError(
        "Continuous Learning Agent is intentionally not yet active (see Milestone 6 — "
        "needs 5-10 products with real outcome data first)."
    )
