"""Drives the standard opportunity workflow one pass at a time (spec Section 2,
Agent 20 workflow). Each function here is one stage transition; scheduler.py calls
these on an interval. This is deliberately plain Python, not a separate LLM call per
tick (spec Section 5.1).
"""
import logging

from agents import (
    ceo,
    data_infrastructure,
    design_visual_production,
    financial_forecasting,
    innovation_ideation,
    market_intelligence,
    market_research,
    pricing_strategy,
    product_development,
    publishing_distribution,
    quality_assurance,
    risk_legal_compliance,
    seo_listing_optimization,
)
from agents.orchestration import AGENT_NAME as ORCH_AGENT_NAME
from agents.orchestration import (
    MAX_QA_REVISION_ATTEMPTS,
    MAX_STEP_RETRY_ATTEMPTS,
    OPPORTUNITY_WORKFLOW_STAGES,
    detect_stalled_workflows,
    throughput_report,
)
from core.guardrails import BudgetExceeded, KillSwitchEngaged
from db.queries import (
    advance_workflow,
    approved_listing_approvals_awaiting_attempt,
    approved_opportunities_without_concept,
    concepts_needing_risk_screening,
    concepts_without_product,
    count_qa_reports_for,
    create_approval,
    create_workflow,
    get_concept,
    get_opportunity,
    get_product,
    get_workflow_for,
    has_existing_approval,
    has_publish_attempt,
    latest_score_for,
    list_opportunities,
    listings_ready_to_request_publish,
    listings_without_price,
    log_decision,
    products_needing_qa,
    products_passed_qa_without_listing,
    products_without_design,
    scored_opportunities_without_forecast,
)

logger = logging.getLogger(__name__)


def _workflow_id_for(opportunity_id: int) -> int:
    wf = get_workflow_for("opportunity", opportunity_id)
    if wf:
        return wf["id"]
    return create_workflow("opportunity", opportunity_id, OPPORTUNITY_WORKFLOW_STAGES[0])


def _workflow_id_for_concept(concept: dict) -> int:
    return _workflow_id_for(concept["opportunity_id"])


def _workflow_id_for_product(product: dict) -> int:
    concept = get_concept(product["concept_id"])
    return _workflow_id_for(concept["opportunity_id"])


def _opportunity_for_product(product: dict) -> dict:
    concept = get_concept(product["concept_id"])
    return get_opportunity(concept["opportunity_id"])


def _attempt_with_retry(fn, step_name: str, item_id, max_attempts: int = MAX_STEP_RETRY_ATTEMPTS):
    """Spec Section 2 (Agent 20 decision rules): "a workflow step that fails is retried
    per a defined policy before being escalated." Kill switch / budget-cap exceptions are
    never retried — the condition they signal won't change mid-pass, so retrying is just
    wasted API calls. Returns (success, result_or_exception).
    """
    last_exc = None
    for attempt in range(1, max_attempts + 1):
        try:
            return True, fn()
        except (KillSwitchEngaged, BudgetExceeded):
            raise
        except Exception as e:
            last_exc = e
            logger.warning("%s attempt %d/%d failed for %s (%s: %s)",
                           step_name, attempt, max_attempts, item_id, type(e).__name__, e)
    return False, last_exc


def _escalate_step_failure(related_table: str, related_id: int, agent_name: str, step_name: str, error: Exception):
    """Deduplicated escalation (spec Section 5.5 dedup principle applied generally, not
    just to the CEO): only one open approval per record, even if it keeps failing across
    passes, so a systemic issue doesn't spam the approvals queue.
    """
    if has_existing_approval(related_table, related_id):
        return
    create_approval(
        related_table=related_table,
        related_id=related_id,
        requested_by_agent=agent_name,
        reason=f"{step_name} failed {MAX_STEP_RETRY_ATTEMPTS} times in a row "
               f"({type(error).__name__}: {error}). Needs a human look rather than another "
               "automated attempt (spec Section 2, Agent 20 retry policy).",
    )


def run_research_pass(limit_per_channel: int = 3) -> list[int]:
    try:
        new_ids = market_research.run_scan(limit_per_channel=limit_per_channel)
    except (KillSwitchEngaged, BudgetExceeded) as e:
        logger.warning("Research pass skipped: %s", e)
        return []
    except Exception as e:
        logger.error("Research pass failed unexpectedly (%s: %s) — skipping this tick, not crashing the scheduler.",
                     type(e).__name__, e)
        return []
    for opp_id in new_ids:
        _workflow_id_for(opp_id)  # creates workflow_state at 'discovered'
    return new_ids


def run_scoring_pass() -> list[int]:
    scored_ids = []
    for opp in list_opportunities(status="new"):
        try:
            success, _ = _attempt_with_retry(
                lambda: market_intelligence.score_opportunity(opp["id"]), "Scoring", opp["id"],
            )
        except (KillSwitchEngaged, BudgetExceeded) as e:
            logger.warning("Scoring pass stopped early: %s", e)
            break
        if not success:
            continue
        wf_id = _workflow_id_for(opp["id"])
        advance_workflow(wf_id, "scored")
        scored_ids.append(opp["id"])
    return scored_ids


def run_forecasting_pass(limit: int = 5) -> list[int]:
    """Spec Section 2 (Agent 1) lists financial projections as a CEO input — this runs
    right after scoring so the forecast exists before the CEO pass consults it.
    """
    forecasted_ids = []
    for opp in scored_opportunities_without_forecast(limit=limit):
        score = latest_score_for(opp["id"])
        try:
            success, _ = _attempt_with_retry(
                lambda: financial_forecasting.forecast_opportunity(opp, score), "Forecasting", opp["id"],
            )
        except (KillSwitchEngaged, BudgetExceeded) as e:
            logger.warning("Forecasting pass stopped early: %s", e)
            break
        if not success:
            continue
        advance_workflow(_workflow_id_for(opp["id"]), "forecasted")
        forecasted_ids.append(opp["id"])
    return forecasted_ids


def run_ceo_pass(top_n: int = 5) -> list[dict]:
    try:
        reviewed = ceo.review_and_route(top_n=top_n)
    except (KillSwitchEngaged, BudgetExceeded) as e:
        logger.warning("CEO pass skipped: %s", e)
        return []
    except Exception as e:
        logger.error("CEO pass failed unexpectedly (%s: %s) — skipping this tick, not crashing the scheduler.",
                     type(e).__name__, e)
        return []

    for item in reviewed:
        wf_id = _workflow_id_for(item["opportunity_id"])
        advance_workflow(wf_id, "ceo_review")
        if item["approval_id"] is not None:
            advance_workflow(wf_id, "waiting_approval", status="waiting_approval")
        elif item["recommendation"] == "reject":
            advance_workflow(wf_id, "rejected", status="completed")
        # "hold" leaves the workflow at ceo_review; it'll be picked up again next pass.
    return reviewed


def run_in_flight_review_pass(top_n: int = 5) -> list[dict]:
    """Spec Section 2 (Agent 1), workflow step 6: periodically review already-approved,
    in-flight projects against updated data and pause/cancel if conditions change.
    """
    try:
        reviewed = ceo.review_in_flight_projects(top_n=top_n)
    except (KillSwitchEngaged, BudgetExceeded) as e:
        logger.warning("In-flight review pass skipped: %s", e)
        return []
    except Exception as e:
        logger.error("In-flight review failed unexpectedly (%s: %s) — skipping this tick.",
                     type(e).__name__, e)
        return []
    return reviewed


def run_full_pipeline_pass() -> dict:
    """One tick of the Milestone 0-3 loop: research -> score -> forecast -> CEO review
    -> re-review already-approved in-flight projects.
    """
    research = run_research_pass()
    scoring = run_scoring_pass()
    forecasting = run_forecasting_pass()
    ceo_review = run_ceo_pass()
    in_flight_review = run_in_flight_review_pass()
    stalled = detect_stalled_workflows()

    log_decision(
        agent_name=ORCH_AGENT_NAME,
        decision_type="pipeline_pass",
        inputs={},
        output={
            "new_opportunities": research,
            "newly_scored": scoring,
            "newly_forecasted": forecasting,
            "ceo_reviewed": len(ceo_review),
            "in_flight_reviewed": len(in_flight_review),
            "stalled_workflows": len(stalled),
        },
        reasoning="Scheduled full pipeline pass: research -> intelligence scoring -> "
                  "financial forecasting -> CEO review -> in-flight re-review.",
    )
    data_infrastructure.integrity_check()
    return {
        "new_opportunities": research,
        "newly_scored": scoring,
        "newly_forecasted": forecasting,
        "ceo_reviewed": ceo_review,
        "in_flight_reviewed": in_flight_review,
        "stalled_workflows": stalled,
    }


# --- Milestone 4: approved opportunity -> finished, listing-ready product ----------------------

def run_ideation_pass(limit: int = 5) -> list[int]:
    new_concept_ids = []
    for opp in approved_opportunities_without_concept(limit=limit):
        try:
            success, result = _attempt_with_retry(
                lambda: innovation_ideation.generate_concept(opp), "Ideation", opp["id"],
            )
        except (KillSwitchEngaged, BudgetExceeded) as e:
            logger.warning("Ideation pass stopped early: %s", e)
            break
        if not success:
            _escalate_step_failure("opportunities", opp["id"], "innovation_ideation", "Ideation", result)
            continue
        advance_workflow(_workflow_id_for(opp["id"]), "concept_drafted")
        new_concept_ids.append(result)
    return new_concept_ids


def run_risk_screening_pass(limit: int = 5) -> dict:
    """Spec Section 2 (Agent 17): a high-severity finding is a hard block that only a
    human can override. Cleared concepts flip to status='approved' (inside screen_concept
    itself) and become visible to concepts_without_product(); blocked ones stay 'proposed'
    and get a human approval request instead of silently stalling.
    """
    cleared_ids, blocked_ids = [], []
    for concept in concepts_needing_risk_screening(limit=limit):
        try:
            success, result = _attempt_with_retry(
                lambda: risk_legal_compliance.screen_concept(concept), "Risk screening", concept["id"],
            )
        except (KillSwitchEngaged, BudgetExceeded) as e:
            logger.warning("Risk screening pass stopped early: %s", e)
            break
        if not success:
            _escalate_step_failure("concepts", concept["id"], "risk_legal_compliance", "Risk screening", result)
            continue

        wf_id = _workflow_id_for_concept(concept)
        if result.cleared:
            advance_workflow(wf_id, "risk_cleared")
            cleared_ids.append(concept["id"])
        else:
            advance_workflow(wf_id, "risk_blocked", status="waiting_approval")
            create_approval(
                related_table="concepts",
                related_id=concept["id"],
                requested_by_agent="risk_legal_compliance",
                reason=f"Risk & Legal Compliance flagged this concept as severity='{result.severity}' "
                       f"and did NOT clear it for development.\n\nFindings: {result.findings}\n\n"
                       "Approving this will clear it for Product Development to proceed anyway.",
            )
            blocked_ids.append(concept["id"])
    return {"cleared": cleared_ids, "blocked": blocked_ids}


def run_product_development_pass(limit: int = 5) -> list[int]:
    new_product_ids = []
    for concept in concepts_without_product(limit=limit):
        try:
            success, result = _attempt_with_retry(
                lambda: product_development.draft_content(concept), "Product drafting", concept["id"],
            )
        except (KillSwitchEngaged, BudgetExceeded) as e:
            logger.warning("Product development pass stopped early: %s", e)
            break
        if not success:
            _escalate_step_failure("concepts", concept["id"], "product_development", "Product drafting", result)
            continue
        advance_workflow(_workflow_id_for_concept(concept), "content_drafted")
        new_product_ids.append(result)
    return new_product_ids


def run_design_pass(limit: int = 5) -> list[int]:
    designed_ids = []
    for product in products_without_design(limit=limit):
        try:
            success, result = _attempt_with_retry(
                lambda: design_visual_production.produce_design_plan(product), "Design planning", product["id"],
            )
        except (KillSwitchEngaged, BudgetExceeded) as e:
            logger.warning("Design pass stopped early: %s", e)
            break
        if not success:
            _escalate_step_failure("products", product["id"], "design_visual_production", "Design planning", result)
            continue
        advance_workflow(_workflow_id_for_product(product), "design_drafted")
        designed_ids.append(product["id"])
    return designed_ids


def run_qa_pass(limit: int = 5) -> dict:
    """QA is a real gate (spec Section 2, Agent 15): failing products go back to Product
    Development for one bounded round of revision (MAX_QA_REVISION_ATTEMPTS), then escalate
    to a human approval rather than looping indefinitely (spec Section 5.0 guardrail concern).
    """
    passed_ids, escalated_ids = [], []
    for product in products_needing_qa(limit=limit):
        try:
            success, result = _attempt_with_retry(
                lambda: quality_assurance.review_product(product), "QA review", product["id"],
            )
        except (KillSwitchEngaged, BudgetExceeded) as e:
            logger.warning("QA pass stopped early: %s", e)
            break
        if not success:
            _escalate_step_failure("products", product["id"], "quality_assurance", "QA review", result)
            escalated_ids.append(product["id"])
            continue

        wf_id = _workflow_id_for_product(product)

        if result.passed:
            advance_workflow(wf_id, "qa_passed")
            passed_ids.append(product["id"])
            continue

        advance_workflow(wf_id, "qa_failed")
        attempts = count_qa_reports_for(product["id"])
        if attempts >= MAX_QA_REVISION_ATTEMPTS:
            create_approval(
                related_table="products",
                related_id=product["id"],
                requested_by_agent="quality_assurance",
                reason=f"Product failed QA {attempts} times running. Latest issues:\n{result.issues}\n\n"
                       "This looks like a concept-level problem, not something another automated "
                       "revision will fix (spec Section 2, Agent 15 failure handling). Needs a human look.",
            )
            escalated_ids.append(product["id"])
        else:
            try:
                revised_ok, revise_err = _attempt_with_retry(
                    lambda: product_development.revise_content(product["id"], result.issues),
                    "Revision", product["id"],
                )
            except (KillSwitchEngaged, BudgetExceeded) as e:
                logger.warning("Revision skipped: %s", e)
                continue
            if not revised_ok:
                # products_needing_qa() only re-selects a product once its content_version
                # changes — a revision that itself throws never bumps that version, so
                # without this the product would silently stall forever (never revisited,
                # never escalated). Escalate immediately instead of leaving it orphaned.
                logger.error("Revision failed for product %s after retries — escalating to a human "
                             "instead of leaving it stuck.", product["id"])
                _escalate_step_failure("products", product["id"], "product_development", "Revision", revise_err)
                escalated_ids.append(product["id"])

    return {"passed": passed_ids, "escalated": escalated_ids}


def run_seo_pass(limit: int = 5, marketplace: str = "etsy") -> list[int]:
    new_listing_ids = []
    for product in products_passed_qa_without_listing(marketplace=marketplace, limit=limit):
        try:
            success, result = _attempt_with_retry(
                lambda: seo_listing_optimization.draft_listing_copy(product, marketplace=marketplace),
                "Listing copy", product["id"],
            )
        except (KillSwitchEngaged, BudgetExceeded) as e:
            logger.warning("SEO pass stopped early: %s", e)
            break
        if not success:
            _escalate_step_failure("products", product["id"], "seo_listing_optimization", "Listing copy", result)
            continue
        advance_workflow(_workflow_id_for_product(product), "listing_drafted")
        new_listing_ids.append(result)
    return new_listing_ids


def run_pricing_pass(limit: int = 5) -> list[int]:
    """Spec Section 2 (Agent 12), workflow steps 1-2: recommend a launch price using the
    financial forecast and comparable historical prices. Runs after SEO drafts listing
    copy and before the publish approval request, so you see the recommended price
    alongside the listing itself when deciding whether to publish (spec workflow step 4:
    "Submit final copy to Publishing & Distribution").
    """
    priced_ids = []
    for listing in listings_without_price(limit=limit):
        product = get_product(listing["product_id"])
        opportunity = _opportunity_for_product(product)
        try:
            success, result = _attempt_with_retry(
                lambda: pricing_strategy.recommend_launch_price(
                    listing, product, opportunity["id"], opportunity["niche"]),
                "Pricing", listing["id"],
            )
        except (KillSwitchEngaged, BudgetExceeded) as e:
            logger.warning("Pricing pass stopped early: %s", e)
            break
        if not success:
            _escalate_step_failure("listings", listing["id"], "pricing_strategy", "Pricing", result)
            continue
        advance_workflow(_workflow_id_for_product(product), "price_set")
        priced_ids.append(listing["id"])
    return priced_ids


def run_publish_request_pass(limit: int = 5) -> list[int]:
    approval_ids = []
    for listing in listings_ready_to_request_publish(limit=limit):
        approval_id = publishing_distribution.request_publish_approval(listing)
        product = get_product(listing["product_id"])
        advance_workflow(_workflow_id_for_product(product), "waiting_publish_approval", status="waiting_approval")
        approval_ids.append(approval_id)
    return approval_ids


def run_attempt_publish_pass(limit: int = 5) -> list[dict]:
    """Runs exactly once per approved listing (spec Section 5.5: publish is approval-gated;
    this is the step that actually happens after you click Approve on a listing). If no
    marketplace OAuth is configured (or DRY_RUN_PUBLISHING=true), this logs
    "manual_publish_required"/"dry_run" and stops — it does not retry endlessly, since
    retrying a NotImplementedError forever teaches nothing new.
    """
    results = []
    for listing in approved_listing_approvals_awaiting_attempt(limit=limit):
        if has_publish_attempt(listing["id"]):
            continue
        result = publishing_distribution.attempt_publish(listing["id"])
        product = get_product(listing["product_id"])
        wf_id = _workflow_id_for_product(product)
        stage_for_status = {
            "live": "live",
            "dry_run": "dry_run_complete",
        }.get(result["status"], "manual_publish_required")
        advance_workflow(wf_id, stage_for_status, status="completed")
        results.append({"listing_id": listing["id"], **result})
    return results


def run_product_pipeline_pass() -> dict:
    """One tick of Milestone 4: ideation -> risk screening (hard gate) -> product dev ->
    design -> QA (gated, bounded revision) -> SEO listing copy -> pricing -> publish
    approval request -> publish attempt. Only ever reaches a real marketplace call once
    you approve the listing AND have OAuth configured (and DRY_RUN_PUBLISHING=false).
    """
    ideation = run_ideation_pass()
    risk = run_risk_screening_pass()
    product_dev = run_product_development_pass()
    design = run_design_pass()
    qa = run_qa_pass()
    seo = run_seo_pass()
    pricing = run_pricing_pass()
    publish_requests = run_publish_request_pass()
    publish_attempts = run_attempt_publish_pass()

    log_decision(
        agent_name=ORCH_AGENT_NAME,
        decision_type="product_pipeline_pass",
        inputs={},
        output={
            "new_concepts": ideation,
            "risk_cleared": risk["cleared"],
            "risk_blocked": risk["blocked"],
            "new_products": product_dev,
            "newly_designed": design,
            "qa_passed": qa["passed"],
            "qa_escalated": qa["escalated"],
            "new_listings": seo,
            "newly_priced": pricing,
            "publish_requests": publish_requests,
            "publish_attempts": publish_attempts,
        },
        reasoning="Scheduled Milestone 4 pass: ideation -> risk screening -> product dev -> "
                  "design -> QA -> SEO -> pricing -> publish request -> publish attempt.",
    )
    return {
        "new_concepts": ideation,
        "risk": risk,
        "new_products": product_dev,
        "newly_designed": design,
        "qa": qa,
        "new_listings": seo,
        "newly_priced": pricing,
        "publish_requests": publish_requests,
        "publish_attempts": publish_attempts,
    }


def run_daily_maintenance_pass() -> dict:
    """Spec Section 2 (Agent 18 + Agent 20): backup, collector health/repair, and a
    throughput report — run on a slower cadence than the main pipeline (see scheduler.py).
    """
    maintenance = data_infrastructure.run_maintenance()
    throughput = throughput_report(hours=24)
    log_decision(
        agent_name=ORCH_AGENT_NAME,
        decision_type="daily_maintenance_pass",
        inputs={},
        output={"maintenance": maintenance, "throughput": throughput},
        reasoning="Scheduled daily maintenance: backup, collector health/repair, throughput report.",
    )
    return {"maintenance": maintenance, "throughput": throughput}
