"""Agent 5 — Portfolio Management Agent (skeleton).

Mission: track catalog health, lifecycle stage, and revenue concentration across
products, recommending sunset/refresh/reinvest. Needs a real product catalog with
sales history to operate on — activates in Milestone 6 (spec Section 5.8).
"""
from pydantic import BaseModel, Field

from agents._stub import log_not_implemented

AGENT_NAME = "portfolio_management"


class PortfolioHealthReport(BaseModel):
    lifecycle_stage: str = Field(description="new | growing | mature | declining | sunset")
    revenue_concentration_index: float
    recommendation: str = Field(description="sunset | refresh | reinvest | hold")
    reasoning: str
    confidence: float = Field(ge=0, le=1)


def assess_portfolio() -> None:
    log_not_implemented(AGENT_NAME, "portfolio_health_report", {})
    raise NotImplementedError("Portfolio Management Agent is not yet implemented (see Milestone 6).")
