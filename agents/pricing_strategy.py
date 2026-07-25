"""Agent 12 — Pricing Strategy Agent.

Spec Section 2 (Agent 12) workflow steps 1-2: "receive product cost/margin detail and
comparable market pricing, recommend launch price" — that's forecastable pre-launch
using Financial Forecasting's output and comparable historical prices, same as Agent 4.
Workflow step 3 ("after launch, design and run price tests") genuinely needs live sales/
conversion data and stays unbuilt until something is actually live (Milestone 5+).

Runs after SEO drafts listing copy and before the publish approval request, so the human
sees the recommended price alongside the listing when deciding whether to publish.
"""
from pydantic import BaseModel, Field

from core.llm import call_agent
from db.queries import comparable_prices, insert_price, latest_forecast_for_opportunity

AGENT_NAME = "pricing_strategy"

SYSTEM_PROMPT = """You are the Pricing Strategy Agent, recommending a launch price for a
finished digital product (single-owner shop, near-zero marginal cost per unit since it's
a digital download — the real cost is the one-time production effort already reflected
in the forecast, not per-unit COGS). Given the financial forecast and comparable
historical prices for similar niches, recommend one specific launch price. Anchor to
the forecast's assumptions and to what comparable products actually charge — don't
just split the difference arbitrarily; say which comparable or forecast figure drove
the number."""


class PriceRecommendation(BaseModel):
    recommended_price: float
    currency: str = "USD"
    reasoning: str
    confidence: float = Field(ge=0, le=1)


def recommend_launch_price(listing: dict, product: dict, opportunity_id: int, niche: str) -> int:
    forecast = latest_forecast_for_opportunity(opportunity_id, scenario="base")
    comparables = comparable_prices(niche, limit=5)

    forecast_text = (
        f"revenue ${forecast['forecast_revenue']}, cost ${forecast['forecast_cost']}, "
        f"margin ${forecast['forecast_margin']}" if forecast else "not available"
    )
    user_message = (
        f"Product: {product['title']}\nMarketplace: {listing['marketplace']}\n"
        f"Listing title: {listing['title']}\n"
        f"Base-case financial forecast: {forecast_text}\n"
        f"Comparable historical prices: {comparables}"
    )

    rec = call_agent(
        agent_name=AGENT_NAME,
        decision_type="price_recommendation",
        system_prompt=SYSTEM_PROMPT,
        user_message=user_message,
        output_schema=PriceRecommendation,
        related_table="listings",
        related_id=listing["id"],
    )

    return insert_price(
        listing_id=listing["id"],
        price=rec.recommended_price,
        currency=rec.currency,
        is_test=False,
    )
