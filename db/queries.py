"""Thin data-access helpers shared by every agent. Every write here is what makes
the "nothing is ever forgotten" principle (spec Section 1.1) real rather than aspirational.
"""
import json
from datetime import date

from db.connection import get_conn, get_cursor


def log_decision(agent_name: str, decision_type: str, inputs: dict, output: dict,
                  reasoning: str | None = None, confidence: float | None = None,
                  related_table: str | None = None, related_id: int | None = None) -> int:
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute(
            """INSERT INTO agent_decisions
               (agent_name, decision_type, related_table, related_id, inputs, reasoning, output, confidence)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
            (agent_name, decision_type, related_table, related_id,
             json.dumps(inputs), reasoning, json.dumps(output), confidence),
        )
        new_id = cur.fetchone()[0]
        cur.close()
        return new_id


def recent_decisions(limit: int = 50) -> list[dict]:
    with get_cursor() as cur:
        cur.execute("SELECT * FROM agent_decisions ORDER BY created_at DESC LIMIT %s", (limit,))
        return cur.fetchall()


def insert_opportunity(niche: str, customer_problem: str, source_channel: str, raw_signals: dict,
                        estimated_demand: str, competition_level: str, trend_direction: str,
                        seasonal_behavior: str, seasonal_lead_weeks: int | None = None,
                        seasonal_target_month: str | None = None) -> int:
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute(
            """INSERT INTO opportunities
               (niche, customer_problem, source_channel, raw_signals, estimated_demand,
                competition_level, trend_direction, seasonal_behavior, seasonal_lead_weeks,
                seasonal_target_month)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
            (niche, customer_problem, source_channel, json.dumps(raw_signals), estimated_demand,
             competition_level, trend_direction, seasonal_behavior, seasonal_lead_weeks,
             seasonal_target_month),
        )
        new_id = cur.fetchone()[0]
        cur.close()
        return new_id


def get_opportunity(opportunity_id: int) -> dict | None:
    with get_cursor() as cur:
        cur.execute("SELECT * FROM opportunities WHERE id=%s", (opportunity_id,))
        return cur.fetchone()


def list_opportunities(status: str | None = None, limit: int = 100) -> list[dict]:
    with get_cursor() as cur:
        if status:
            cur.execute("SELECT * FROM opportunities WHERE status=%s ORDER BY created_at DESC LIMIT %s", (status, limit))
        else:
            cur.execute("SELECT * FROM opportunities ORDER BY created_at DESC LIMIT %s", (limit,))
        return cur.fetchall()


def set_opportunity_status(opportunity_id: int, status: str):
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute("UPDATE opportunities SET status=%s WHERE id=%s", (status, opportunity_id))
        cur.close()


def comparable_opportunities(niche: str, limit: int = 10) -> list[dict]:
    """Naive historical-comparable lookup by niche substring match, joined with any scores."""
    with get_cursor() as cur:
        cur.execute(
            """SELECT o.*, s.opportunity_score, s.risk_score, s.profitability_score,
                      s.scalability_score, s.confidence_score
               FROM opportunities o
               LEFT JOIN intelligence_scores s ON s.opportunity_id = o.id
               WHERE o.niche ILIKE %s AND o.status != 'new'
               ORDER BY o.created_at DESC LIMIT %s""",
            (f"%{niche}%", limit),
        )
        return cur.fetchall()


def insert_intelligence_score(opportunity_id: int, scoring_model_version: str, opportunity_score: float,
                               risk_score: float, profitability_score: float, scalability_score: float,
                               confidence_score: float, justification: dict) -> int:
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute(
            """INSERT INTO intelligence_scores
               (opportunity_id, scoring_model_version, opportunity_score, risk_score,
                profitability_score, scalability_score, confidence_score, justification)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
            (opportunity_id, scoring_model_version, opportunity_score, risk_score,
             profitability_score, scalability_score, confidence_score, json.dumps(justification)),
        )
        new_id = cur.fetchone()[0]
        cur.close()
    set_opportunity_status(opportunity_id, "scored")
    return new_id


def latest_score_for(opportunity_id: int) -> dict | None:
    with get_cursor() as cur:
        cur.execute(
            "SELECT * FROM intelligence_scores WHERE opportunity_id=%s ORDER BY created_at DESC LIMIT 1",
            (opportunity_id,),
        )
        return cur.fetchone()


def has_existing_approval(related_table: str, related_id: int) -> bool:
    """True if this record already has a pending or approved approval request — used to
    stop agents from re-asking the human the same question every pass (spec doesn't
    say this explicitly, but a CEO that re-litigates an already-decided or already-pending
    question every tick isn't "disciplined, evidence-based" decision-making, it's noise).
    """
    with get_cursor() as cur:
        cur.execute(
            """SELECT 1 FROM approvals
               WHERE related_table=%s AND related_id=%s AND status IN ('pending','approved')
               LIMIT 1""",
            (related_table, related_id),
        )
        return cur.fetchone() is not None


def create_approval(related_table: str, related_id: int, requested_by_agent: str, reason: str) -> int:
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute(
            """INSERT INTO approvals (related_table, related_id, requested_by_agent, reason)
               VALUES (%s,%s,%s,%s) RETURNING id""",
            (related_table, related_id, requested_by_agent, reason),
        )
        new_id = cur.fetchone()[0]
        cur.close()
        return new_id


def count_inflight_opportunities() -> int:
    with get_cursor() as cur:
        cur.execute(
            """SELECT COUNT(*) AS n FROM opportunities o
               JOIN approvals a ON a.related_table='opportunities' AND a.related_id=o.id AND a.status='approved'
               WHERE o.status != 'rejected'"""
        )
        return cur.fetchone()["n"]


def count_inflight_opportunities_in_niche(niche: str) -> int:
    """Substring match on niche text — the same approximation comparable_opportunities()
    already uses. A real category taxonomy is Portfolio Management's (Agent 5) job once
    that agent is built; this is a defensible stand-in until then, not precise semantics.
    """
    with get_cursor() as cur:
        cur.execute(
            """SELECT COUNT(*) AS n FROM opportunities o
               JOIN approvals a ON a.related_table='opportunities' AND a.related_id=o.id AND a.status='approved'
               WHERE o.status != 'rejected' AND o.niche ILIKE %s""",
            (f"%{niche}%",),
        )
        return cur.fetchone()["n"]


def approved_inflight_opportunities(limit: int = 100) -> list[dict]:
    with get_cursor() as cur:
        cur.execute(
            """SELECT o.* FROM opportunities o
               JOIN approvals a ON a.related_table='opportunities' AND a.related_id=o.id AND a.status='approved'
               WHERE o.status != 'rejected'
               ORDER BY o.created_at ASC LIMIT %s""",
            (limit,),
        )
        return cur.fetchall()


def opportunity_has_blocked_downstream(opportunity_id: int) -> bool:
    """True if this opportunity has a concept or product currently stuck on a pending
    human approval (risk block, QA escalation, failed-revision escalation) — the
    "updated data" that would make the CEO's original approval worth re-examining
    (spec Section 2, Agent 1 workflow step 6).
    """
    with get_cursor() as cur:
        cur.execute(
            """SELECT 1 FROM approvals a
               WHERE a.status='pending' AND (
                 (a.related_table='concepts' AND a.related_id IN
                    (SELECT id FROM concepts WHERE opportunity_id=%s))
                 OR
                 (a.related_table='products' AND a.related_id IN
                    (SELECT id FROM products WHERE concept_id IN
                        (SELECT id FROM concepts WHERE opportunity_id=%s)))
               )
               LIMIT 1""",
            (opportunity_id, opportunity_id),
        )
        return cur.fetchone() is not None


def has_pending_cancel_recommendation(opportunity_id: int) -> bool:
    with get_cursor() as cur:
        cur.execute(
            """SELECT 1 FROM approvals WHERE related_table='opportunities' AND related_id=%s
               AND status='pending' AND reason LIKE '[CANCEL RECOMMENDATION]%%' LIMIT 1""",
            (opportunity_id,),
        )
        return cur.fetchone() is not None


def list_expiring_credentials(within_hours: int = 48) -> list[dict]:
    with get_cursor() as cur:
        cur.execute(
            """SELECT id, service_name, expires_at FROM credentials
               WHERE expires_at IS NOT NULL
                 AND expires_at < now() + make_interval(hours => %s)
               ORDER BY expires_at ASC""",
            (within_hours,),
        )
        return cur.fetchall()


def get_approval(approval_id: int) -> dict | None:
    with get_cursor() as cur:
        cur.execute("SELECT * FROM approvals WHERE id=%s", (approval_id,))
        return cur.fetchone()


def pending_approvals() -> list[dict]:
    with get_cursor() as cur:
        cur.execute("SELECT * FROM approvals WHERE status='pending' ORDER BY created_at ASC")
        return cur.fetchall()


def decide_approval(approval_id: int, approved: bool):
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute(
            "UPDATE approvals SET status=%s, decided_at=now() WHERE id=%s",
            ("approved" if approved else "rejected", approval_id),
        )
        cur.close()


def get_budget_status(agent_name: str, period: date | None = None) -> dict:
    period = period or date.today()
    with get_cursor() as cur:
        cur.execute(
            "SELECT * FROM budget_ledger WHERE agent_name=%s AND period=%s",
            (agent_name, period),
        )
        row = cur.fetchone()
        return row or {"agent_name": agent_name, "period": period, "tokens_used": 0, "usd_spent": 0}


def record_spend(agent_name: str, tokens_used: int, usd_spent: float, period: date | None = None):
    period = period or date.today()
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute(
            """INSERT INTO budget_ledger (agent_name, period, tokens_used, usd_spent)
               VALUES (%s,%s,%s,%s)
               ON CONFLICT (agent_name, period)
               DO UPDATE SET tokens_used = budget_ledger.tokens_used + EXCLUDED.tokens_used,
                             usd_spent = budget_ledger.usd_spent + EXCLUDED.usd_spent""",
            (agent_name, period, tokens_used, usd_spent),
        )
        cur.close()


def all_budget_status(period: date | None = None) -> list[dict]:
    period = period or date.today()
    with get_cursor() as cur:
        cur.execute("SELECT * FROM budget_ledger WHERE period=%s ORDER BY usd_spent DESC", (period,))
        return cur.fetchall()


def create_workflow(workflow_type: str, related_id: int, first_stage: str) -> int:
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute(
            """INSERT INTO workflow_state (workflow_type, related_id, current_stage, stage_history)
               VALUES (%s,%s,%s,%s) RETURNING id""",
            (workflow_type, related_id, first_stage, json.dumps([{"stage": first_stage}])),
        )
        new_id = cur.fetchone()[0]
        cur.close()
        return new_id


def get_workflow_for(workflow_type: str, related_id: int) -> dict | None:
    with get_cursor() as cur:
        cur.execute(
            """SELECT * FROM workflow_state WHERE workflow_type=%s AND related_id=%s
               ORDER BY id DESC LIMIT 1""",
            (workflow_type, related_id),
        )
        return cur.fetchone()


def advance_workflow(workflow_id: int, next_stage: str, status: str = "in_progress"):
    with get_cursor() as cur:
        cur.execute("SELECT stage_history FROM workflow_state WHERE id=%s", (workflow_id,))
        row = cur.fetchone()
        history = row["stage_history"] if row else []
    history.append({"stage": next_stage})
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute(
            """UPDATE workflow_state SET current_stage=%s, status=%s, stage_history=%s, updated_at=now()
               WHERE id=%s""",
            (next_stage, status, json.dumps(history), workflow_id),
        )
        cur.close()


def insert_artifact(related_table: str, related_id: int, artifact_type: str, storage_path: str, metadata: dict) -> int:
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute(
            """INSERT INTO artifacts (related_table, related_id, artifact_type, storage_path, metadata)
               VALUES (%s,%s,%s,%s,%s) RETURNING id""",
            (related_table, related_id, artifact_type, storage_path, json.dumps(metadata)),
        )
        new_id = cur.fetchone()[0]
        cur.close()
        return new_id


def list_artifacts(limit: int = 100) -> list[dict]:
    with get_cursor() as cur:
        cur.execute("SELECT * FROM artifacts ORDER BY created_at DESC LIMIT %s", (limit,))
        return cur.fetchall()


def get_artifact(artifact_id: int) -> dict | None:
    with get_cursor() as cur:
        cur.execute("SELECT * FROM artifacts WHERE id=%s", (artifact_id,))
        return cur.fetchone()


def latest_artifact_for(related_table: str, related_id: int, artifact_type: str | None = None) -> dict | None:
    with get_cursor() as cur:
        if artifact_type:
            cur.execute(
                """SELECT * FROM artifacts WHERE related_table=%s AND related_id=%s AND artifact_type=%s
                   ORDER BY created_at DESC LIMIT 1""",
                (related_table, related_id, artifact_type),
            )
        else:
            cur.execute(
                "SELECT * FROM artifacts WHERE related_table=%s AND related_id=%s ORDER BY created_at DESC LIMIT 1",
                (related_table, related_id),
            )
        return cur.fetchone()


# --- Milestone 4: concepts / products / qa_reports / listings ---------------------------------

def insert_concept(opportunity_id: int, differentiation_angle: str, target_audience: str,
                    format: str, status: str = "approved") -> int:
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute(
            """INSERT INTO concepts (opportunity_id, differentiation_angle, target_audience, format, status)
               VALUES (%s,%s,%s,%s,%s) RETURNING id""",
            (opportunity_id, differentiation_angle, target_audience, format, status),
        )
        new_id = cur.fetchone()[0]
        cur.close()
        return new_id


def get_concept(concept_id: int) -> dict | None:
    with get_cursor() as cur:
        cur.execute("SELECT * FROM concepts WHERE id=%s", (concept_id,))
        return cur.fetchone()


def set_concept_status(concept_id: int, status: str):
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute("UPDATE concepts SET status=%s WHERE id=%s", (status, concept_id))
        cur.close()


def concepts_needing_risk_screening(limit: int = 20) -> list[dict]:
    with get_cursor() as cur:
        cur.execute(
            """SELECT c.* FROM concepts c
               WHERE c.status='proposed'
                 AND NOT EXISTS (
                       SELECT 1 FROM risk_screenings r
                       WHERE r.related_table='concepts' AND r.related_id=c.id
                     )
               ORDER BY c.created_at ASC LIMIT %s""",
            (limit,),
        )
        return cur.fetchall()


def insert_risk_screening(related_table: str, related_id: int, severity: str, findings: dict, cleared: bool) -> int:
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute(
            """INSERT INTO risk_screenings (related_table, related_id, severity, findings, cleared)
               VALUES (%s,%s,%s,%s,%s) RETURNING id""",
            (related_table, related_id, severity, json.dumps(findings), cleared),
        )
        new_id = cur.fetchone()[0]
        cur.close()
        return new_id


def approved_opportunities_without_concept(limit: int = 20) -> list[dict]:
    with get_cursor() as cur:
        cur.execute(
            """SELECT o.* FROM opportunities o
               JOIN approvals ap ON ap.related_table='opportunities' AND ap.related_id=o.id AND ap.status='approved'
               WHERE NOT EXISTS (SELECT 1 FROM concepts c WHERE c.opportunity_id=o.id)
               ORDER BY o.created_at ASC LIMIT %s""",
            (limit,),
        )
        return cur.fetchall()


def concepts_without_product(limit: int = 20) -> list[dict]:
    with get_cursor() as cur:
        cur.execute(
            """SELECT c.* FROM concepts c
               WHERE c.status='approved' AND NOT EXISTS (SELECT 1 FROM products p WHERE p.concept_id=c.id)
               ORDER BY c.created_at ASC LIMIT %s""",
            (limit,),
        )
        return cur.fetchall()


def insert_product(concept_id: int, title: str, content: dict) -> int:
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute(
            """INSERT INTO products (concept_id, title, content_version, content)
               VALUES (%s,%s,1,%s) RETURNING id""",
            (concept_id, title, json.dumps(content)),
        )
        new_id = cur.fetchone()[0]
        cur.close()
        return new_id


def get_product(product_id: int) -> dict | None:
    with get_cursor() as cur:
        cur.execute("SELECT * FROM products WHERE id=%s", (product_id,))
        return cur.fetchone()


def update_product_content(product_id: int, content: dict, bump_version: bool = True):
    with get_conn() as conn:
        cur = conn.cursor()
        if bump_version:
            cur.execute(
                """UPDATE products SET content=%s, content_version=content_version+1, updated_at=now()
                   WHERE id=%s""",
                (json.dumps(content), product_id),
            )
        else:
            cur.execute(
                "UPDATE products SET content=%s, updated_at=now() WHERE id=%s",
                (json.dumps(content), product_id),
            )
        cur.close()


def set_product_design(product_id: int, design_asset_refs: dict):
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute(
            "UPDATE products SET design_asset_refs=%s, updated_at=now() WHERE id=%s",
            (json.dumps(design_asset_refs), product_id),
        )
        cur.close()


def products_without_design(limit: int = 20) -> list[dict]:
    with get_cursor() as cur:
        cur.execute(
            "SELECT * FROM products WHERE design_asset_refs IS NULL ORDER BY created_at ASC LIMIT %s",
            (limit,),
        )
        return cur.fetchall()


def products_needing_qa(limit: int = 20) -> list[dict]:
    with get_cursor() as cur:
        cur.execute(
            """SELECT * FROM products p
               WHERE design_asset_refs IS NOT NULL
                 AND NOT EXISTS (SELECT 1 FROM qa_reports q WHERE q.product_id=p.id AND q.content_version=p.content_version)
               ORDER BY p.created_at ASC LIMIT %s""",
            (limit,),
        )
        return cur.fetchall()


def insert_qa_report(product_id: int, content_version: int, passed: bool, issues: dict) -> int:
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute(
            """INSERT INTO qa_reports (product_id, content_version, passed, issues)
               VALUES (%s,%s,%s,%s) RETURNING id""",
            (product_id, content_version, passed, json.dumps(issues)),
        )
        new_id = cur.fetchone()[0]
        cur.close()
        return new_id


def latest_qa_report_for(product_id: int) -> dict | None:
    with get_cursor() as cur:
        cur.execute(
            "SELECT * FROM qa_reports WHERE product_id=%s ORDER BY created_at DESC LIMIT 1",
            (product_id,),
        )
        return cur.fetchone()


def count_qa_reports_for(product_id: int) -> int:
    with get_cursor() as cur:
        cur.execute("SELECT COUNT(*) AS n FROM qa_reports WHERE product_id=%s", (product_id,))
        return cur.fetchone()["n"]


def products_passed_qa_without_listing(marketplace: str, limit: int = 20) -> list[dict]:
    with get_cursor() as cur:
        cur.execute(
            """SELECT p.* FROM products p
               WHERE EXISTS (
                       SELECT 1 FROM qa_reports q
                       WHERE q.product_id=p.id AND q.content_version=p.content_version AND q.passed=true
                     )
                 AND NOT EXISTS (
                       SELECT 1 FROM listings l WHERE l.product_id=p.id AND l.marketplace=%s
                     )
               ORDER BY p.created_at ASC LIMIT %s""",
            (marketplace, limit),
        )
        return cur.fetchall()


def products_failing_qa_needing_revision(limit: int = 20) -> list[dict]:
    with get_cursor() as cur:
        cur.execute(
            """SELECT p.* FROM products p
               WHERE EXISTS (
                       SELECT 1 FROM qa_reports q
                       WHERE q.product_id=p.id AND q.content_version=p.content_version AND q.passed=false
                     )
               ORDER BY p.created_at ASC LIMIT %s""",
            (limit,),
        )
        return cur.fetchall()


def insert_listing(product_id: int, marketplace: str, title: str, tags: list[str], description: str,
                    status: str = "draft") -> int:
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute(
            """INSERT INTO listings (product_id, marketplace, title, tags, description, status)
               VALUES (%s,%s,%s,%s,%s,%s) RETURNING id""",
            (product_id, marketplace, title, tags, description, status),
        )
        new_id = cur.fetchone()[0]
        cur.close()
        return new_id


def get_listing(listing_id: int) -> dict | None:
    with get_cursor() as cur:
        cur.execute("SELECT * FROM listings WHERE id=%s", (listing_id,))
        return cur.fetchone()


def update_listing_status(listing_id: int, status: str):
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute("UPDATE listings SET status=%s WHERE id=%s", (status, listing_id))
        cur.close()


def approved_listing_approvals_awaiting_attempt(limit: int = 20) -> list[dict]:
    with get_cursor() as cur:
        cur.execute(
            """SELECT l.* FROM listings l
               JOIN approvals a ON a.related_table='listings' AND a.related_id=l.id
               WHERE a.status='approved' AND l.status='pending_approval'
               ORDER BY l.created_at ASC LIMIT %s""",
            (limit,),
        )
        return cur.fetchall()


def has_publish_attempt(listing_id: int) -> bool:
    with get_cursor() as cur:
        cur.execute(
            """SELECT 1 FROM agent_decisions
               WHERE decision_type='publish_attempt' AND related_table='listings' AND related_id=%s
               LIMIT 1""",
            (listing_id,),
        )
        return cur.fetchone() is not None


def listings_without_price(limit: int = 20) -> list[dict]:
    with get_cursor() as cur:
        cur.execute(
            """SELECT l.* FROM listings l
               WHERE l.status='draft'
                 AND NOT EXISTS (SELECT 1 FROM pricing_history p WHERE p.listing_id=l.id)
               ORDER BY l.created_at ASC LIMIT %s""",
            (limit,),
        )
        return cur.fetchall()


def insert_price(listing_id: int, price: float, currency: str = "USD", is_test: bool = False,
                  test_result: dict | None = None) -> int:
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute(
            """INSERT INTO pricing_history (listing_id, price, currency, is_test, test_result)
               VALUES (%s,%s,%s,%s,%s) RETURNING id""",
            (listing_id, price, currency, is_test, json.dumps(test_result) if test_result else None),
        )
        new_id = cur.fetchone()[0]
        cur.close()
        return new_id


def latest_price_for_listing(listing_id: int) -> dict | None:
    with get_cursor() as cur:
        cur.execute(
            "SELECT * FROM pricing_history WHERE listing_id=%s ORDER BY effective_at DESC LIMIT 1",
            (listing_id,),
        )
        return cur.fetchone()


def comparable_prices(niche: str, limit: int = 5) -> list[dict]:
    """Same niche-text substring approximation used elsewhere (comparable_opportunities,
    the CEO's diversification gate) — a real category taxonomy is Portfolio Management's
    (Agent 5) job once that agent has live data to build one from.
    """
    with get_cursor() as cur:
        cur.execute(
            """SELECT ph.price, ph.currency, ph.is_test, l.marketplace, o.niche
               FROM pricing_history ph
               JOIN listings l ON l.id = ph.listing_id
               JOIN products p ON p.id = l.product_id
               JOIN concepts c ON c.id = p.concept_id
               JOIN opportunities o ON o.id = c.opportunity_id
               WHERE o.niche ILIKE %s
               ORDER BY ph.effective_at DESC LIMIT %s""",
            (f"%{niche}%", limit),
        )
        return cur.fetchall()


def listings_ready_to_request_publish(limit: int = 20) -> list[dict]:
    with get_cursor() as cur:
        cur.execute(
            """SELECT * FROM listings l
               WHERE l.status='draft'
                 AND EXISTS (SELECT 1 FROM pricing_history p WHERE p.listing_id=l.id)
                 AND NOT EXISTS (SELECT 1 FROM approvals a WHERE a.related_table='listings' AND a.related_id=l.id)
               ORDER BY l.created_at ASC LIMIT %s""",
            (limit,),
        )
        return cur.fetchall()


def insert_financial_forecast(forecast_revenue: float, forecast_cost: float, forecast_margin: float,
                               scenario: str, opportunity_id: int | None = None,
                               product_id: int | None = None) -> int:
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute(
            """INSERT INTO financial_forecasts
               (opportunity_id, product_id, forecast_revenue, forecast_cost, forecast_margin, scenario)
               VALUES (%s,%s,%s,%s,%s,%s) RETURNING id""",
            (opportunity_id, product_id, forecast_revenue, forecast_cost, forecast_margin, scenario),
        )
        new_id = cur.fetchone()[0]
        cur.close()
        return new_id


def latest_forecast_for_opportunity(opportunity_id: int, scenario: str = "base") -> dict | None:
    with get_cursor() as cur:
        cur.execute(
            """SELECT * FROM financial_forecasts WHERE opportunity_id=%s AND scenario=%s
               ORDER BY created_at DESC LIMIT 1""",
            (opportunity_id, scenario),
        )
        return cur.fetchone()


def scored_opportunities_without_forecast(limit: int = 20) -> list[dict]:
    with get_cursor() as cur:
        cur.execute(
            """SELECT o.* FROM opportunities o
               WHERE o.status='scored'
                 AND NOT EXISTS (SELECT 1 FROM financial_forecasts f WHERE f.opportunity_id=o.id)
               ORDER BY o.created_at ASC LIMIT %s""",
            (limit,),
        )
        return cur.fetchall()


def list_products(limit: int = 100) -> list[dict]:
    with get_cursor() as cur:
        cur.execute("SELECT * FROM products ORDER BY created_at DESC LIMIT %s", (limit,))
        return cur.fetchall()


def list_listings(limit: int = 100) -> list[dict]:
    with get_cursor() as cur:
        cur.execute("SELECT * FROM listings ORDER BY created_at DESC LIMIT %s", (limit,))
        return cur.fetchall()


def listings_for_product(product_id: int) -> list[dict]:
    with get_cursor() as cur:
        cur.execute("SELECT * FROM listings WHERE product_id=%s ORDER BY created_at DESC", (product_id,))
        return cur.fetchall()
