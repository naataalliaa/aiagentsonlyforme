"""Agent 6 — Innovation & Ideation Agent.

Turns a CEO-approved opportunity into one concrete, differentiated concept. Spec
Section 2 (Agent 6) calls for multiple concept variations scored for differentiation;
this build generates 3 candidate angles in one call and picks the strongest rather than
persisting all of them as separate `concepts` rows — kept simple deliberately, since a
full "concept portfolio" UI wasn't part of Milestone 4's scope. Every opportunity must
map to a specific validated customer pain point (spec decision rule) — the prompt
enforces that by requiring the customer_problem to be echoed back into the reasoning.
"""
from pydantic import BaseModel, Field

from core.llm import call_agent
from db.queries import insert_concept

AGENT_NAME = "innovation_ideation"

SYSTEM_PROMPT = """You are the Innovation & Ideation Agent. Given a CEO-approved
opportunity, generate three distinct concept angles for the actual digital product to
build, then pick the single strongest one. Each angle must map back to the specific
customer problem in the brief — reject the temptation to make something "because it
seems fun." If you cannot find a genuinely differentiated angle, say so honestly in
the reasoning and pick the least-generic option available rather than inventing false
differentiation."""


class ConceptDecision(BaseModel):
    differentiation_angle: str = Field(description="The chosen angle and why it's differentiated")
    target_audience: str
    format: str = Field(description="e.g. 'single-page PDF printable', 'multi-page Notion template'")
    rejected_angles_summary: str = Field(description="One line each on the two angles NOT chosen, and why")
    reasoning: str
    confidence: float = Field(ge=0, le=1)


def generate_concept(opportunity: dict) -> int:
    user_message = (
        f"Niche: {opportunity['niche']}\n"
        f"Customer problem: {opportunity['customer_problem']}\n"
        f"Estimated demand: {opportunity['estimated_demand']}, "
        f"competition: {opportunity['competition_level']}"
    )

    decision = call_agent(
        agent_name=AGENT_NAME,
        decision_type="concept_decision",
        system_prompt=SYSTEM_PROMPT,
        user_message=user_message,
        output_schema=ConceptDecision,
        related_table="opportunities",
        related_id=opportunity["id"],
    )

    concept_id = insert_concept(
        opportunity_id=opportunity["id"],
        differentiation_angle=decision.differentiation_angle,
        target_audience=decision.target_audience,
        format=decision.format,
        status="proposed",  # Risk & Legal Compliance is the gate that flips this to "approved"
    )
    return concept_id
