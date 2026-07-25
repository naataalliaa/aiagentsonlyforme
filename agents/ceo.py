"""Agent 1 — CEO Agent.

Milestone 3 (spec Section 5.8): the CEO ranks scored opportunities and drafts a
recommendation, but does NOT auto-approve anything yet — every recommendation is routed
through the `approvals` table for a human decision (spec Section 5.5: no autonomous
approval of real-world actions until the system has a track record).
"""
import calendar
import os
from datetime import date

import yaml
from pydantic import BaseModel, Field

from core.llm import call_agent
from db.connection import get_conn
from db.queries import (
    approved_inflight_opportunities,
    comparable_opportunities,
    count_inflight_opportunities,
    count_inflight_opportunities_in_niche,
    create_approval,
    has_existing_approval,
    has_pending_cancel_recommendation,
    latest_forecast_for_opportunity,
    latest_score_for,
    list_opportunities,
    opportunity_has_blocked_downstream,
)

AGENT_NAME = "ceo"

_THRESHOLDS_PATH = os.path.join(os.path.dirname(__file__), "..", "config", "approval_thresholds.yaml")

SYSTEM_PROMPT = """You are the CEO Agent of a small autonomous digital publishing business.
You are given one already-scored opportunity (with its Market Intelligence scores), its
current rank against other pending opportunities, and the Financial Forecasting Agent's
conservative-case revenue/cost/margin projection (spec decision rule: default to the
conservative case unless your confidence in the opportunity is high). Decide whether to
recommend it for development, hold it for more evidence, or reject it. You never approve
anything yourself — your recommendation is routed to the human owner for the actual
go/no-go decision. Be explicit about the tradeoffs and cite the specific scores AND the
forecasted margin that drove your recommendation. If no forecast is available yet, say
so and weigh the decision more conservatively. If the opportunity is flagged URGENT due
to a closing seasonal window, that urgency should visibly factor into your reasoning —
a marginal opportunity with no time left may still be worth a quick approve-or-reject
call now rather than "hold," since holding effectively means missing the season."""


class CEORecommendation(BaseModel):
    recommendation: str = Field(description="approve | hold | reject")
    key_risks: str
    reasoning: str
    confidence: float = Field(ge=0, le=1)


def _load_thresholds() -> dict:
    if not os.path.exists(_THRESHOLDS_PATH):
        return {"min_opportunity_score": 60, "diversification_niche_share_cap": 0.35}
    with open(_THRESHOLDS_PATH) as f:
        return yaml.safe_load(f) or {}


def _at_development_capacity() -> bool:
    """Spec Section 2 (Agent 1 workflow step 3): "cross-check against... available
    'development capacity' (agent-hours / budget ceiling set by the owner)." Approximated
    as a cap on simultaneously-approved, in-flight opportunities (config
    `max_concurrent_in_development`) — checked once per pass, not per-candidate, since
    approving new work this pass doesn't free up capacity until a human actually decides
    on the resulting approval (count_inflight_opportunities only counts already-approved
    ones, not newly-created pending requests).
    """
    cap = _load_thresholds().get("max_concurrent_in_development", 5)
    return count_inflight_opportunities() >= cap


def _niche_over_concentrated(niche: str) -> bool:
    """Spec Section 2 (Agent 1 decision rule): "a minimum percentage of active
    development capacity is reserved for portfolio diversification... new opportunities
    in [an over-concentrated] niche are deprioritized in favor of diversification"
    (Agent 5's version of the same rule). Portfolio Management (Agent 5) isn't built yet
    — its real job is a proper category taxonomy — so this uses the same niche-text
    substring approximation as comparable_opportunities() until that exists.
    """
    total = count_inflight_opportunities()
    if total == 0:
        return False
    cap = _load_thresholds().get("diversification_niche_share_cap", 0.35)
    share = count_inflight_opportunities_in_niche(niche) / total
    return share >= cap


def composite_score(opportunity_score: float, profitability_score: float,
                     scalability_score: float, risk_score: float) -> float:
    """Section 2, Agent 1 decision rule: opportunity x profitability x scalability,
    weighted down by risk. All inputs are 0-100; output is 0-100.
    """
    base = (opportunity_score * profitability_score * scalability_score) ** (1 / 3)
    risk_multiplier = 1 - (risk_score / 100) * 0.6
    return round(base * risk_multiplier, 2)


_MONTH_NAME_TO_NUM = {name.lower(): i for i, name in enumerate(calendar.month_name) if name}
_SEASONAL_URGENCY_BOOST = 1.2  # applied when runway <= recommended lead time


def _weeks_until_month(month_name: str, today: date | None = None) -> int | None:
    """Weeks from today until the 1st of the next occurrence of `month_name`. None if
    the name doesn't parse — a malformed month from the LLM shouldn't crash ranking.
    """
    month_num = _MONTH_NAME_TO_NUM.get((month_name or "").strip().lower())
    if not month_num:
        return None
    today = today or date.today()
    target = date(today.year, month_num, 1)
    if target < today:
        target = date(today.year + 1, month_num, 1)
    return (target - today).days // 7


def rank_pending_opportunities() -> list[dict]:
    """Every 'scored' opportunity, ranked by composite score, highest first. Spec
    Section 2 (Agent 2 decision rule): a seasonal opportunity whose runway (weeks until
    its target month) has shrunk to at or below its recommended lead time gets a ranking
    boost — otherwise a good seasonal idea could sit unreviewed until the window closes.
    """
    ranked = []
    for opp in list_opportunities(status="scored"):
        score = latest_score_for(opp["id"])
        if not score:
            continue
        composite = composite_score(
            float(score["opportunity_score"]),
            float(score["profitability_score"]),
            float(score["scalability_score"]),
            float(score["risk_score"]),
        )

        weeks_remaining = None
        urgent = False
        if opp.get("seasonal_target_month") and opp.get("seasonal_lead_weeks"):
            weeks_remaining = _weeks_until_month(opp["seasonal_target_month"])
            if weeks_remaining is not None and weeks_remaining <= opp["seasonal_lead_weeks"]:
                urgent = True
                composite = round(composite * _SEASONAL_URGENCY_BOOST, 2)

        ranked.append({
            **opp, "score": score, "composite_score": composite,
            "seasonal_urgent": urgent, "seasonal_weeks_remaining": weeks_remaining,
        })
    ranked.sort(key=lambda r: r["composite_score"], reverse=True)
    return ranked


def _has_open_high_risk_flag(opportunity_id: int) -> bool:
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute(
            """SELECT 1 FROM risk_screenings
               WHERE related_table='opportunities' AND related_id=%s
                 AND severity='high' AND cleared=false LIMIT 1""",
            (opportunity_id,),
        )
        found = cur.fetchone() is not None
        cur.close()
        return found


def review_and_route(top_n: int = 5) -> list[dict]:
    """Reviews the top-ranked scored opportunities and creates approval requests for
    the human owner. Any opportunity with an open high-severity risk flag is a hard
    block per spec Section 2 (Agent 1 decision rules) — it is skipped, not routed.
    Returns one dict per opportunity actually reviewed by the CEO this pass, so the
    Orchestration Agent can advance each one's workflow_state accordingly.
    """
    thresholds = _load_thresholds()
    min_score = thresholds.get("min_opportunity_score", 60)
    reviewed = []
    at_capacity = _at_development_capacity()

    for ranked in rank_pending_opportunities()[:top_n]:
        opportunity = ranked
        score = ranked["score"]

        if float(score["opportunity_score"]) < min_score:
            continue
        if _has_open_high_risk_flag(opportunity["id"]):
            continue
        if has_existing_approval("opportunities", opportunity["id"]):
            # Already asked (pending) or already decided (approved) — re-reviewing every
            # pass would waste budget and spam the approvals queue with duplicates.
            continue
        if at_capacity:
            # Full development capacity (spec Section 2, Agent 1 workflow step 3) — don't
            # even spend a call proposing new work until something already approved
            # finishes or gets rejected/cancelled.
            reviewed.append({
                "opportunity_id": opportunity["id"],
                "recommendation": "hold_capacity",
                "approval_id": None,
            })
            continue
        if _niche_over_concentrated(opportunity["niche"]):
            reviewed.append({
                "opportunity_id": opportunity["id"],
                "recommendation": "hold_diversification",
                "approval_id": None,
            })
            continue

        comparables = comparable_opportunities(opportunity["niche"], limit=5)
        forecast = latest_forecast_for_opportunity(opportunity["id"], scenario="conservative")
        forecast_text = (
            f"revenue ${forecast['forecast_revenue']}, cost ${forecast['forecast_cost']}, "
            f"margin ${forecast['forecast_margin']}" if forecast else "not yet available"
        )
        seasonal_text = "Not seasonal."
        if opportunity.get("seasonal_target_month"):
            urgency_note = (
                f"URGENT — only {opportunity['seasonal_weeks_remaining']} week(s) of runway left "
                f"against a recommended {opportunity['seasonal_lead_weeks']}-week lead time."
                if opportunity.get("seasonal_urgent") else "runway is currently sufficient."
            )
            seasonal_text = (
                f"Seasonal: targets {opportunity['seasonal_target_month']}, recommended lead time "
                f"{opportunity.get('seasonal_lead_weeks', 'unknown')} week(s) — {urgency_note}"
            )
        user_message = (
            f"Opportunity: {opportunity['niche']} — {opportunity['customer_problem']}\n"
            f"Scores: {score}\n"
            f"Composite score: {ranked['composite_score']}\n"
            f"Seasonality: {seasonal_text}\n"
            f"Conservative-case financial forecast: {forecast_text}\n"
            f"Comparable historical opportunities: {comparables}"
        )

        rec = call_agent(
            agent_name=AGENT_NAME,
            decision_type="ceo_recommendation",
            system_prompt=SYSTEM_PROMPT,
            user_message=user_message,
            output_schema=CEORecommendation,
            related_table="opportunities",
            related_id=opportunity["id"],
        )

        approval_id = None
        if rec.recommendation.lower() == "approve":
            approval_id = create_approval(
                related_table="opportunities",
                related_id=opportunity["id"],
                requested_by_agent=AGENT_NAME,
                reason=f"{rec.reasoning}\n\nKey risks: {rec.key_risks}",
            )

        reviewed.append({
            "opportunity_id": opportunity["id"],
            "recommendation": rec.recommendation.lower(),
            "approval_id": approval_id,
        })

    return reviewed


IN_FLIGHT_SYSTEM_PROMPT = """You are the CEO Agent, periodically re-checking an
opportunity you already approved for development. Since approval, something downstream
(a risk screening or a QA review) is stuck waiting on a human decision. Given that
context, decide: "continue" (nothing here changes your original call — let the human
resolve the existing escalation through the normal approvals queue) or
"recommend_cancel" (the pattern of trouble suggests this project isn't worth pursuing
further and should be abandoned, pending human confirmation). Don't recommend
cancelling lightly — a single stuck item is normal friction, not evidence of failure."""


class InFlightReviewDecision(BaseModel):
    decision: str = Field(description="continue | recommend_cancel")
    reasoning: str
    confidence: float = Field(ge=0, le=1)


def review_in_flight_projects(top_n: int = 5) -> list[dict]:
    """Spec Section 2 (Agent 1), workflow step 6: "periodically review already-approved,
    in-flight projects against updated data and can pause or cancel if conditions
    change." Scoped honestly: with no live sales data yet, "updated data" here means a
    downstream blocker (risk hold, QA escalation) — real revenue-based re-review is
    Milestone 5+ once Analytics has something to report. "Pause" has no dedicated
    workflow status in the current schema, so a "continue" verdict just leaves the
    existing escalation for the human, logged but with no new action; "recommend_cancel"
    creates a new approval (spec Section 5.5: cancelling something a human already
    approved is itself a decision only a human should finalize).
    """
    reviewed = []
    for opportunity in approved_inflight_opportunities(limit=top_n * 4):
        if not opportunity_has_blocked_downstream(opportunity["id"]):
            continue
        if has_pending_cancel_recommendation(opportunity["id"]):
            continue
        if len(reviewed) >= top_n:
            break

        user_message = (
            f"Opportunity: {opportunity['niche']} — {opportunity['customer_problem']}\n"
            "A concept or product downstream of this opportunity currently has a pending "
            "human approval (risk hold or QA escalation)."
        )

        decision = call_agent(
            agent_name=AGENT_NAME,
            decision_type="in_flight_review",
            system_prompt=IN_FLIGHT_SYSTEM_PROMPT,
            user_message=user_message,
            output_schema=InFlightReviewDecision,
            related_table="opportunities",
            related_id=opportunity["id"],
        )

        approval_id = None
        if decision.decision.lower() == "recommend_cancel":
            approval_id = create_approval(
                related_table="opportunities",
                related_id=opportunity["id"],
                requested_by_agent=AGENT_NAME,
                reason=f"[CANCEL RECOMMENDATION] {decision.reasoning}",
            )

        reviewed.append({
            "opportunity_id": opportunity["id"],
            "decision": decision.decision.lower(),
            "approval_id": approval_id,
        })

    return reviewed
