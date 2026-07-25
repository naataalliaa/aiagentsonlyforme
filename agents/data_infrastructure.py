"""Agent 18 — Data & Infrastructure Agent.

Owns artifact storage, integrity checks, backups, and collector health (spec Section 2,
Agent 18). Deliberately not an LLM caller for most of its work — its job is to be the
last, boring, reliable checkpoint that every other agent's output actually lands in Neon,
and to notice/repair the boring infrastructure problems before they become data loss.
"""
import glob
import os
import subprocess
import uuid
from datetime import datetime, timezone

from db.connection import get_cursor
from db.queries import create_approval, has_existing_approval, insert_artifact, list_expiring_credentials, log_decision
from integrations.base import ALL_LIMITERS

AGENT_NAME = "data_infrastructure"

_ARTIFACTS_DIR = os.path.join(os.path.dirname(__file__), "..", "artifacts")
_BACKUPS_DIR = os.path.join(os.path.dirname(__file__), "..", "backups")

_TRACKED_TABLES = [
    "opportunities", "intelligence_scores", "concepts", "products", "qa_reports",
    "listings", "pricing_history", "financial_forecasts", "financial_actuals",
    "marketing_campaigns", "customer_events", "risk_screenings", "workflow_state",
    "lessons_learned", "artifacts", "agent_decisions", "approvals", "budget_ledger",
]


def save_artifact(related_table: str, related_id: int, artifact_type: str,
                   content: str, filename_hint: str = "artifact") -> int:
    """Persists a generated artifact (report text, listing copy snapshot, etc.) to local
    disk with a reference row in Neon, per spec Section 3.3 ("large artifacts are stored
    with a reference link in the relational schema").
    """
    os.makedirs(_ARTIFACTS_DIR, exist_ok=True)
    safe_name = f"{related_table}_{related_id}_{filename_hint}_{uuid.uuid4().hex[:8]}.txt"
    path = os.path.join(_ARTIFACTS_DIR, safe_name)
    with open(path, "w") as f:
        f.write(content)

    return insert_artifact(
        related_table=related_table,
        related_id=related_id,
        artifact_type=artifact_type,
        storage_path=path,
        metadata={"filename_hint": filename_hint},
    )


def save_binary_artifact(related_table: str, related_id: int, artifact_type: str,
                          content_bytes: bytes, filename_hint: str = "file", ext: str = "png") -> int:
    """Same persistence guarantee as save_artifact(), but for binary data — generated
    images (Stability AI) or rendered PDFs (agents/pdf_rendering.py) — written in binary
    mode, referenced the same way in the `artifacts` table so nothing generated ever
    lives only in memory.
    """
    os.makedirs(_ARTIFACTS_DIR, exist_ok=True)
    safe_name = f"{related_table}_{related_id}_{filename_hint}_{uuid.uuid4().hex[:8]}.{ext}"
    path = os.path.join(_ARTIFACTS_DIR, safe_name)
    with open(path, "wb") as f:
        f.write(content_bytes)

    return insert_artifact(
        related_table=related_table,
        related_id=related_id,
        artifact_type=artifact_type,
        storage_path=path,
        metadata={"filename_hint": filename_hint, "ext": ext},
    )


def integrity_check() -> dict:
    """Scheduled health check (spec Section 2, Agent 18 workflow step 5): row counts per
    table, logged as a decision so drift/anomalies are visible in the decision log too.
    """
    counts = {}
    with get_cursor() as cur:
        for table in _TRACKED_TABLES:
            cur.execute(f"SELECT COUNT(*) AS n FROM {table}")
            counts[table] = cur.fetchone()["n"]

    log_decision(
        agent_name=AGENT_NAME,
        decision_type="integrity_check",
        inputs={},
        output=counts,
        reasoning="Scheduled row-count integrity check across all tracked tables.",
    )
    return counts


def run_backup(retain: int = 7) -> str:
    """Spec Section 2 (Agent 18): "enforce backup and data-integrity practices." Uses
    pg_dump against DATABASE_URL — works identically against local Postgres or Neon,
    since both speak the same wire protocol. Keeps the last `retain` backups locally;
    older ones are pruned as plain file housekeeping, not a business record, so this
    doesn't conflict with the "nothing is deleted" rule (which is about business data).
    """
    database_url = os.getenv("DATABASE_URL")
    if not database_url:
        raise RuntimeError("DATABASE_URL is not set — cannot back up.")

    os.makedirs(_BACKUPS_DIR, exist_ok=True)
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    path = os.path.join(_BACKUPS_DIR, f"backup_{timestamp}.sql")

    result = subprocess.run(["pg_dump", database_url, "-f", path], capture_output=True, text=True)
    if result.returncode != 0:
        log_decision(
            agent_name=AGENT_NAME, decision_type="backup",
            inputs={"retain": retain}, output={"status": "failed", "stderr": result.stderr[:2000]},
            reasoning="Scheduled pg_dump backup FAILED — this is the one failure mode that can "
                      "silently degrade the platform's memory over time (spec Section 2, Agent 18 "
                      "failure handling); surfacing it loudly here rather than swallowing it.",
        )
        raise RuntimeError(f"pg_dump failed (exit {result.returncode}): {result.stderr}")

    size_bytes = os.path.getsize(path)

    existing = sorted(glob.glob(os.path.join(_BACKUPS_DIR, "backup_*.sql")))
    pruned = []
    while len(existing) > retain:
        oldest = existing.pop(0)
        os.remove(oldest)
        pruned.append(oldest)

    log_decision(
        agent_name=AGENT_NAME, decision_type="backup",
        inputs={"retain": retain},
        output={"status": "success", "path": path, "size_bytes": size_bytes, "pruned": pruned},
        reasoning=f"Scheduled backup succeeded ({size_bytes} bytes). Pruned {len(pruned)} backup(s) "
                  f"beyond the retention window of {retain}.",
    )
    return path


def check_collector_health() -> dict:
    """Spec Section 2 (Agent 18): "monitor collector/integration health... and repair
    breakages." Health = whether each integration's circuit breaker is currently open
    (spec Section 2, Agent 2 failure handling: a channel that's rate-limited, blocked, or
    structurally broken triggers exactly this). "Repair" here means resetting the
    breaker so the next scheduled call gets a fresh attempt — a real credential/endpoint
    problem still needs a human, but a transient blip shouldn't permanently wedge a
    collector that would otherwise recover on its own.
    """
    health = {}
    repaired = []
    for name, limiter in ALL_LIMITERS.items():
        healthy = limiter.is_healthy()
        health[name] = healthy
        if not healthy:
            limiter.reset_breaker()
            repaired.append(name)

    log_decision(
        agent_name=AGENT_NAME, decision_type="collector_health_check",
        inputs={}, output={"health": health, "repaired": repaired},
        reasoning=(f"Reset circuit breaker on: {', '.join(repaired)}." if repaired
                   else "All collectors healthy — no repair needed."),
    )
    return {"health": health, "repaired": repaired}


def check_credential_expiry(warn_within_hours: int = 48) -> dict:
    """Spec Section 5.4: "a scheduled job that checks credentials.expires_at and
    refreshes before expiry." Actually *refreshing* a marketplace OAuth token needs that
    marketplace's specific refresh-token exchange flow, which isn't built (no marketplace
    OAuth authorization flow is wired up yet — see integrations/etsy.py). What's real and
    useful today: detecting an expiring token and alerting a human, same pattern as
    check_collector_health()'s "detect and repair what's automatable, alert on what isn't."
    """
    expiring = list_expiring_credentials(within_hours=warn_within_hours)
    alerted = []
    for cred in expiring:
        if has_existing_approval("credentials", cred["id"]):
            continue
        create_approval(
            related_table="credentials",
            related_id=cred["id"],
            requested_by_agent=AGENT_NAME,
            reason=f"Credential for '{cred['service_name']}' expires at {cred['expires_at']} "
                   f"(within {warn_within_hours}h). No automated refresh flow is wired up for "
                   "this marketplace yet — needs a human to re-authorize and store a fresh "
                   "token via scripts/store_credential.py.",
        )
        alerted.append(cred["service_name"])

    log_decision(
        agent_name=AGENT_NAME, decision_type="credential_expiry_check",
        inputs={"warn_within_hours": warn_within_hours},
        output={"expiring": [c["service_name"] for c in expiring], "alerted": alerted},
        reasoning=(f"Alerted on expiring credentials: {', '.join(alerted)}." if alerted
                   else "No credentials expiring soon."),
    )
    return {"expiring": [c["service_name"] for c in expiring], "alerted": alerted}


def run_maintenance() -> dict:
    """Bundles the non-negotiable Data & Infrastructure upkeep into one scheduled call:
    integrity check, collector health/repair, credential expiry check, and backup.
    """
    counts = integrity_check()
    collector_health = check_collector_health()
    credential_expiry = check_credential_expiry()
    try:
        backup_path = run_backup()
        backup_status = {"status": "success", "path": backup_path}
    except Exception as e:
        backup_status = {"status": "failed", "error": str(e)}
    return {
        "row_counts": counts,
        "collector_health": collector_health,
        "credential_expiry": credential_expiry,
        "backup": backup_status,
    }
