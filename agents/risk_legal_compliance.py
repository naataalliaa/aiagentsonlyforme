"""Agent 17 — Risk & Legal Compliance Agent.

Screens a concept for IP/trademark conflicts, licensing issues, and regulatory concerns
before Product Development spends any effort on it (spec Section 2, Agent 17). A "high"
severity finding is a hard block that only a human can override (spec decision rule) —
enforced by the orchestrator: only concepts this agent clears (or a human manually
approves afterward) ever reach Product Development. When uncertain, this agent defaults
to flagging rather than clearing a borderline case (spec failure-handling rule) — the
prompt states that explicitly rather than leaving it to chance.
"""
from pydantic import BaseModel, Field

from core.llm import call_agent
from db.queries import insert_risk_screening, set_concept_status

AGENT_NAME = "risk_legal_compliance"

SYSTEM_PROMPT = """You are the Risk & Legal Compliance Agent. Screen a proposed digital
product concept for: (1) IP/trademark conflicts with well-known existing brands or
products, (2) licensing issues implied by the concept (e.g., using a copyrighted
character, a trademarked term, a licensed font/image style by name), (3) regulatory
concerns for the niche (e.g., unverifiable health/educational claims). Most concepts
for generic digital products (printables, templates, worksheets) carry no real risk —
don't invent risk that isn't there. But when genuinely uncertain about a borderline
case, default to flagging it rather than clearing it (spec Section 2, Agent 17 failure
handling) — a false positive costs a human two minutes; a false negative can get an
account banned."""


class RiskScreeningResult(BaseModel):
    severity: str = Field(description="none | low | medium | high")
    findings: str = Field(description="Specific concern(s) found, or 'no concerns identified'")
    cleared: bool = Field(description="True unless severity is 'high'")
    reasoning: str
    confidence: float = Field(ge=0, le=1)


def screen_concept(concept: dict) -> RiskScreeningResult:
    user_message = (
        f"Differentiation angle: {concept['differentiation_angle']}\n"
        f"Target audience: {concept['target_audience']}\n"
        f"Format: {concept['format']}"
    )

    result = call_agent(
        agent_name=AGENT_NAME,
        decision_type="risk_screening",
        system_prompt=SYSTEM_PROMPT,
        user_message=user_message,
        output_schema=RiskScreeningResult,
        related_table="concepts",
        related_id=concept["id"],
    )

    insert_risk_screening(
        related_table="concepts",
        related_id=concept["id"],
        severity=result.severity,
        findings={"text": result.findings},
        cleared=result.cleared,
    )

    if result.cleared:
        set_concept_status(concept["id"], "approved")

    return result
