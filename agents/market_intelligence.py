"""Agent 3 — Market Intelligence Agent.

Turns a raw opportunity brief into an auditable score across five dimensions, pulling
comparable historical outcomes from Neon so the model isn't scoring from a blank slate
(spec Section 2, Agent 3). A high risk score routes automatically to a risk_screenings
row rather than reaching the CEO unflagged.
"""
import json
import os

import yaml
from pydantic import BaseModel, Field

from core.llm import call_agent
from db.connection import get_conn
from db.queries import comparable_opportunities, insert_intelligence_score

AGENT_NAME = "market_intelligence"
SCORING_MODEL_VERSION = "v1"

_THRESHOLDS_PATH = os.path.join(os.path.dirname(__file__), "..", "config", "approval_thresholds.yaml")

SYSTEM_PROMPT = """You are the Market Intelligence Agent. You score a candidate product
opportunity across five dimensions using the opportunity brief plus any comparable past
opportunities/outcomes provided. Replace intuition with evidence: cite what in the brief
or the comparables drove each score. If comparables are sparse or contradictory, lower
your confidence_score rather than guessing."""


class IntelligenceScore(BaseModel):
    opportunity_score: float = Field(ge=0, le=100)
    risk_score: float = Field(ge=0, le=100, description="Higher = riskier")
    profitability_score: float = Field(ge=0, le=100)
    scalability_score: float = Field(ge=0, le=100)
    confidence_score: float = Field(ge=0, le=100, description="Confidence in these scores given available data")
    justification: str = Field(description="Per-dimension justification, one line each")
    reasoning: str
    confidence: float = Field(ge=0, le=1)


def _load_thresholds() -> dict:
    if not os.path.exists(_THRESHOLDS_PATH):
        return {"min_opportunity_score": 60, "high_risk_score": 70}
    with open(_THRESHOLDS_PATH) as f:
        return yaml.safe_load(f) or {}


def score_opportunity(opportunity_id: int) -> IntelligenceScore:
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute("SELECT * FROM opportunities WHERE id=%s", (opportunity_id,))
        columns = [d.name for d in cur.description]
        row = cur.fetchone()
        cur.close()
    if row is None:
        raise ValueError(f"No opportunity with id={opportunity_id}")
    opportunity = dict(zip(columns, row))

    comparables = comparable_opportunities(opportunity["niche"], limit=5)

    user_message = (
        f"Opportunity brief:\n{opportunity}\n\n"
        f"Comparable historical opportunities/outcomes ({len(comparables)} found):\n{comparables}"
    )

    score = call_agent(
        agent_name=AGENT_NAME,
        decision_type="intelligence_score",
        system_prompt=SYSTEM_PROMPT,
        user_message=user_message,
        output_schema=IntelligenceScore,
        related_table="opportunities",
        related_id=opportunity_id,
    )

    insert_intelligence_score(
        opportunity_id=opportunity_id,
        scoring_model_version=SCORING_MODEL_VERSION,
        opportunity_score=score.opportunity_score,
        risk_score=score.risk_score,
        profitability_score=score.profitability_score,
        scalability_score=score.scalability_score,
        confidence_score=score.confidence_score,
        justification={"text": score.justification},
    )

    thresholds = _load_thresholds()
    if score.risk_score >= thresholds.get("high_risk_score", 70):
        _flag_high_risk(opportunity_id, score)

    return score


def _flag_high_risk(opportunity_id: int, score: IntelligenceScore):
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute(
            """INSERT INTO risk_screenings (related_table, related_id, severity, findings, cleared)
               VALUES ('opportunities', %s, 'high', %s, false)""",
            (opportunity_id, json.dumps({"reason": f"risk_score {score.risk_score} exceeded threshold"})),
        )
        cur.close()
