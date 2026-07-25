"""Agent 20 — Orchestration Agent.

Per spec Section 5.1, this agent *is* the scheduler/state-machine logic (see
orchestrator/scheduler.py and orchestrator/workflow.py), not a separate LLM call per
tick. This module holds the workflow definition every in-flight opportunity is tracked
against, and stall detection.
"""
from datetime import datetime, timedelta, timezone

from db.connection import get_cursor
from db.queries import log_decision

AGENT_NAME = "orchestration"

# Spec Section 2 (Agent 20): the standard opportunity workflow (Milestone 0-3).
OPPORTUNITY_WORKFLOW_STAGES = [
    "discovered",       # Market Research wrote the opportunity
    "scored",           # Market Intelligence scored it
    "forecasted",       # Financial Forecasting produced conservative/base/optimistic scenarios
    "ceo_review",       # CEO drafted a recommendation
    "waiting_approval", # Routed to the human owner via `approvals`
    "approved",
    "rejected",
]

# Milestone 4: what happens after an opportunity is approved — concept through listing.
PRODUCT_WORKFLOW_STAGES = [
    "concept_drafted",       # Innovation & Ideation
    "risk_cleared",          # Risk & Legal Compliance cleared it (or "risk_blocked" -> human approval)
    "risk_blocked",
    "content_drafted",       # Product Development
    "design_drafted",        # Design & Visual Production
    "qa_passed",             # Quality Assurance (or "qa_failed" -> revision loop)
    "qa_failed",
    "listing_drafted",       # SEO & Listing Optimization
    "price_set",             # Pricing Strategy
    "waiting_publish_approval",
    "live",
    "manual_publish_required",  # approved, but no OAuth wired up for that marketplace yet
    "dry_run_complete",         # approved, OAuth exists, but DRY_RUN_PUBLISHING=true stopped it short
]

MAX_QA_REVISION_ATTEMPTS = 2  # spec Section 5.0: bounded, not an infinite revision loop
MAX_STEP_RETRY_ATTEMPTS = 2   # spec Section 2 (Agent 20): "retried per a defined policy" before escalating

STALL_THRESHOLD = timedelta(hours=6)


def detect_stalled_workflows() -> list[dict]:
    with get_cursor() as cur:
        cur.execute(
            """SELECT * FROM workflow_state
               WHERE status = 'in_progress' AND updated_at < %s""",
            (datetime.now(timezone.utc) - STALL_THRESHOLD,),
        )
        stalled = cur.fetchall()

    for wf in stalled:
        log_decision(
            agent_name=AGENT_NAME,
            decision_type="stall_detected",
            inputs={"workflow_id": wf["id"], "current_stage": wf["current_stage"]},
            output={"status": "stalled"},
            reasoning=f"Workflow {wf['id']} has not advanced past '{wf['current_stage']}' in over "
                      f"{STALL_THRESHOLD}.",
        )
        with get_cursor() as cur:
            cur.execute("UPDATE workflow_state SET status='stalled' WHERE id=%s", (wf["id"],))
    return stalled


def throughput_report(hours: int = 24) -> dict:
    """Spec Section 2 (Agent 20 success metrics): "workflow throughput (opportunities
    processed end-to-end per period)." A snapshot of current status distribution plus how
    many workflows actually completed in the trailing window.
    """
    with get_cursor() as cur:
        cur.execute("SELECT status, COUNT(*) AS n FROM workflow_state GROUP BY status")
        status_distribution = {row["status"]: row["n"] for row in cur.fetchall()}

        cur.execute(
            "SELECT COUNT(*) AS n FROM workflow_state "
            "WHERE status='completed' AND updated_at > now() - make_interval(hours => %s)",
            (hours,),
        )
        completed_in_period = cur.fetchone()["n"]

        cur.execute(
            """SELECT workflow_type, current_stage, COUNT(*) AS n FROM workflow_state
               WHERE status IN ('in_progress','waiting_approval')
               GROUP BY workflow_type, current_stage
               ORDER BY workflow_type, current_stage"""
        )
        in_flight_by_stage = cur.fetchall()

    report = {
        "period_hours": hours,
        "completed_in_period": completed_in_period,
        "status_distribution": status_distribution,
        "in_flight_by_stage": [dict(row) for row in in_flight_by_stage],
    }
    log_decision(
        agent_name=AGENT_NAME,
        decision_type="throughput_report",
        inputs={"hours": hours},
        output=report,
        reasoning=f"{completed_in_period} workflow(s) completed in the last {hours}h. "
                  f"Status distribution: {status_distribution}.",
    )
    return report
