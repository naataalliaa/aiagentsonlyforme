"""Shared helper for agents not yet built out (Milestone 4+ in spec Section 5.8).
Even a stub call is logged — spec Section 1.1 says nothing is held only in a chat
session, and that includes "this feature doesn't exist yet" as a fact worth recording.
"""
from db.queries import log_decision


def log_not_implemented(agent_name: str, decision_type: str, inputs: dict) -> None:
    log_decision(
        agent_name=agent_name,
        decision_type=decision_type,
        inputs=inputs,
        output={"status": "not_implemented"},
        reasoning="This agent is a structural skeleton (correct signature/schema) "
                  "pending real implementation in a later build milestone.",
    )
