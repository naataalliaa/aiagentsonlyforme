"""Spec Section 5.6 "minimum viable version": a scheduled digest listing pending
approvals, recent notable decisions, and budget/spend status — so you never have to
read raw database rows to find out the system needs your input.

Honest scope note: no SMTP/email-provider credentials are configured in this project,
so this generates the digest as a markdown file rather than actually emailing it. Wiring
real delivery is a few lines once you have an email API key (SendGrid/SES/etc.) or SMTP
credentials — see the bottom of this file for where that would plug in.
"""
import os
from datetime import date, datetime, timezone

from core.guardrails import dry_run_active, kill_switch_active
from db.queries import all_budget_status, log_decision, pending_approvals, recent_decisions

AGENT_NAME = "data_infrastructure"
_DIGESTS_DIR = os.path.join(os.path.dirname(__file__), "..", "digests")

_NOTABLE_DECISION_TYPES = {
    "stall_detected", "collector_health_check", "backup", "throughput_report", "in_flight_review",
}


def generate_daily_digest() -> str:
    approvals = pending_approvals()
    budget = all_budget_status(period=date.today())
    decisions = recent_decisions(limit=100)

    notable = [
        d for d in decisions
        if d["decision_type"] in _NOTABLE_DECISION_TYPES
        or (d["reasoning"] and "FAILED" in d["reasoning"])
        or (d["reasoning"] and "escalat" in d["reasoning"].lower())
    ][:15]

    lines = [
        f"# Daily Digest — {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}",
        "",
        f"**Kill switch:** {'ENGAGED — no agent may take real-world action' if kill_switch_active() else 'off'}  ",
        f"**Dry-run publishing:** {'on (safe)' if dry_run_active() else 'OFF — real marketplace publishes are live'}",
        "",
        f"## Pending Approvals ({len(approvals)})",
    ]
    if not approvals:
        lines.append("None — nothing needs your attention right now.")
    else:
        for a in approvals:
            reason_preview = (a["reason"] or "").replace("\n", " ")[:200]
            lines.append(f"- **#{a['id']}** `{a['related_table']}` #{a['related_id']} "
                         f"(requested by `{a['requested_by_agent']}`): {reason_preview}")

    lines += ["", "## Today's Budget"]
    if not budget:
        lines.append("No spend recorded yet today.")
    else:
        for b in budget:
            lines.append(f"- {b['agent_name']}: ${float(b['usd_spent']):.4f} ({b['tokens_used']} tokens)")

    lines += ["", "## Notable Recent Activity"]
    if not notable:
        lines.append("Nothing notable — no stalls, escalations, or failures logged recently.")
    else:
        for d in notable:
            lines.append(f"- `{d['agent_name']}` / {d['decision_type']} at "
                         f"{d['created_at'].strftime('%Y-%m-%d %H:%M')}: {(d['reasoning'] or '')[:200]}")

    return "\n".join(lines) + "\n"


def save_digest() -> str:
    content = generate_daily_digest()
    os.makedirs(_DIGESTS_DIR, exist_ok=True)
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    path = os.path.join(_DIGESTS_DIR, f"digest_{timestamp}.md")
    with open(path, "w") as f:
        f.write(content)

    log_decision(
        agent_name=AGENT_NAME,
        decision_type="daily_digest",
        inputs={},
        output={"path": path},
        reasoning="Generated the scheduled daily digest (spec Section 5.6). No email "
                  "provider is configured, so this is saved to disk rather than sent — "
                  "wire real delivery in orchestrator/digest.py once you have SMTP/API credentials.",
    )
    return path


# To wire real email delivery once you have credentials, something like:
#
#   import smtplib
#   from email.message import EmailMessage
#   def email_digest(content: str):
#       msg = EmailMessage()
#       msg["Subject"] = "Digital Product Intelligence Platform — Daily Digest"
#       msg["From"] = os.environ["DIGEST_FROM_EMAIL"]
#       msg["To"] = os.environ["DIGEST_TO_EMAIL"]
#       msg.set_content(content)
#       with smtplib.SMTP(os.environ["SMTP_HOST"], int(os.environ["SMTP_PORT"])) as s:
#           s.starttls()
#           s.login(os.environ["SMTP_USER"], os.environ["SMTP_PASSWORD"])
#           s.send_message(msg)
