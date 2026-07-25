"""Agent 4 — Financial Forecasting Agent.

Runs once an opportunity is scored, before the CEO decides — spec Section 2 (Agent 1)
lists financial projections as a CEO input, and Agent 4's own workflow says "submit to
CEO alongside Market Intelligence scores." Produces base/conservative/optimistic
scenarios per spec Section 2 (Agent 4 workflow step 3); the CEO's decision defaults to
the conservative case unless confidence is high (spec decision rule) — enforced in
agents/ceo.py, not here.
"""
from pydantic import BaseModel, Field

from core.llm import call_agent
from db.queries import comparable_opportunities, insert_financial_forecast

AGENT_NAME = "financial_forecasting"

SYSTEM_PROMPT = """You are the Financial Forecasting Agent for a small digital
publishing business (single-owner, no employees, marketplace fees ~5-10% of revenue,
near-zero marginal production cost per unit since it's a digital download). Given an
opportunity brief, its Market Intelligence scores, and any comparable historical
opportunities/outcomes, produce three revenue/cost/margin scenarios: conservative,
base, and optimistic. Ground unit-sales assumptions in the estimated demand and
competition level given — do not invent precision you don't have evidence for, and say
so plainly in the reasoning when an estimate is a rough order-of-magnitude guess."""


class ScenarioForecast(BaseModel):
    forecast_revenue: float = Field(description="First-90-days revenue estimate, USD")
    forecast_cost: float = Field(description="Total production+listing cost estimate, USD")
    forecast_margin: float = Field(description="forecast_revenue - forecast_cost")


class FinancialForecastSet(BaseModel):
    conservative: ScenarioForecast
    base: ScenarioForecast
    optimistic: ScenarioForecast
    reasoning: str
    confidence: float = Field(ge=0, le=1)


def forecast_opportunity(opportunity: dict, score: dict | None = None) -> FinancialForecastSet:
    comparables = comparable_opportunities(opportunity["niche"], limit=5)

    user_message = (
        f"Niche: {opportunity['niche']}\nCustomer problem: {opportunity['customer_problem']}\n"
        f"Estimated demand: {opportunity['estimated_demand']}, competition: {opportunity['competition_level']}\n"
        f"Market Intelligence scores: {score}\n"
        f"Comparable historical opportunities/outcomes: {comparables}"
    )

    forecast = call_agent(
        agent_name=AGENT_NAME,
        decision_type="financial_forecast",
        system_prompt=SYSTEM_PROMPT,
        user_message=user_message,
        output_schema=FinancialForecastSet,
        related_table="opportunities",
        related_id=opportunity["id"],
    )

    for scenario_name in ("conservative", "base", "optimistic"):
        scenario = getattr(forecast, scenario_name)
        insert_financial_forecast(
            opportunity_id=opportunity["id"],
            forecast_revenue=scenario.forecast_revenue,
            forecast_cost=scenario.forecast_cost,
            forecast_margin=scenario.forecast_margin,
            scenario=scenario_name,
        )

    return forecast
