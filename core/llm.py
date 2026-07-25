"""Shared entry point every agent uses to call Claude. Enforces the guardrails from
Section 5.5 (budget cap, kill switch) and the persistence rule from Section 1.1/5.2
(every call is logged to agent_decisions with its reasoning before being considered final).
"""
import os
from datetime import date
from typing import TypeVar

import anthropic
from dotenv import load_dotenv
from pydantic import BaseModel

from core.guardrails import BudgetExceeded, daily_cap_for, require_not_killed
from db.queries import get_budget_status, log_decision, record_spend

load_dotenv()

_client = None
DEFAULT_MODEL = "claude-sonnet-5"

# Approximate USD per token, blended, used only for the local spend guardrail —
# not a billing-accurate figure. Adjust in config/budget_limits.yaml economics as needed.
_USD_PER_INPUT_TOKEN = 3.0 / 1_000_000
_USD_PER_OUTPUT_TOKEN = 15.0 / 1_000_000

MAX_MALFORMED_RETRIES = 1  # bounded — a model that can't follow the schema twice needs a human, not a loop

T = TypeVar("T", bound=BaseModel)


class MalformedAgentResponse(Exception):
    """Raised when the model's response still doesn't match output_schema after retrying."""


def _get_client() -> anthropic.Anthropic:
    global _client
    if _client is None:
        api_key = os.getenv("ANTHROPIC_API_KEY")
        if not api_key:
            raise RuntimeError("ANTHROPIC_API_KEY is not set. Copy .env.example to .env and fill it in.")
        _client = anthropic.Anthropic(api_key=api_key)
    return _client


def _one_attempt(agent_name: str, decision_type: str, system_prompt: str, user_message: str,
                  output_schema: type[T], related_table: str | None, related_id: int | None,
                  model: str, max_tokens: int) -> T:
    """A single call-and-validate attempt. Raises on any failure; never swallows anything."""
    schema = output_schema.model_json_schema()
    tool_name = f"emit_{output_schema.__name__.lower()}"

    client = _get_client()
    response = client.messages.create(
        model=model,
        max_tokens=max_tokens,
        system=system_prompt,
        messages=[{"role": "user", "content": user_message}],
        tools=[{
            "name": tool_name,
            "description": f"Emit a structured {output_schema.__name__} response.",
            "input_schema": schema,
        }],
        tool_choice={"type": "tool", "name": tool_name},
    )

    # Record spend immediately — real tokens were spent regardless of whether the
    # response ends up parseable, and losing that record would violate spec Section 1.1's
    # "nothing is ever forgotten" even for a failed call.
    usage = response.usage
    tokens_used = usage.input_tokens + usage.output_tokens
    usd_spent = usage.input_tokens * _USD_PER_INPUT_TOKEN + usage.output_tokens * _USD_PER_OUTPUT_TOKEN
    record_spend(agent_name, tokens_used, usd_spent, period=date.today())

    tool_use_blocks = [b for b in response.content if b.type == "tool_use"]
    raw_input = tool_use_blocks[0].input if tool_use_blocks else None

    try:
        if raw_input is None:
            raise ValueError(f"Model did not return a tool_use block (stop_reason={response.stop_reason!r}).")
        return output_schema.model_validate(raw_input)
    except Exception as e:
        log_decision(
            agent_name=agent_name,
            decision_type=decision_type,
            inputs={"system_prompt": system_prompt, "user_message": user_message},
            output={"raw_input": raw_input, "stop_reason": response.stop_reason},
            reasoning=f"FAILED to parse/validate response: {e}. If stop_reason is 'max_tokens', "
                      f"increase max_tokens for this agent's call_agent() call.",
            related_table=related_table,
            related_id=related_id,
        )
        raise


def call_agent(
    agent_name: str,
    decision_type: str,
    system_prompt: str,
    user_message: str,
    output_schema: type[T],
    related_table: str | None = None,
    related_id: int | None = None,
    model: str = DEFAULT_MODEL,
    max_tokens: int = 4096,
) -> T:
    """Call Claude, force a structured response matching output_schema, and log the
    full input/output/reasoning to agent_decisions before returning it to the caller.
    Retries once (MAX_MALFORMED_RETRIES) on a malformed/incomplete response — occasional
    model quirks shouldn't need a human, but two bad responses in a row means something
    is actually wrong and should surface as MalformedAgentResponse rather than loop.
    """
    require_not_killed(f"an LLM call by {agent_name}")

    cap = daily_cap_for(agent_name)
    spent_today = float(get_budget_status(agent_name).get("usd_spent") or 0)
    if spent_today >= cap:
        raise BudgetExceeded(
            f"{agent_name} has spent ${spent_today:.2f} today, at or above its ${cap:.2f} daily cap. "
            "No further LLM calls will be made until tomorrow, or raise the cap in config/budget_limits.yaml."
        )

    attempt_message = user_message
    last_error: Exception | None = None

    for _attempt in range(MAX_MALFORMED_RETRIES + 1):
        try:
            parsed = _one_attempt(
                agent_name, decision_type, system_prompt, attempt_message,
                output_schema, related_table, related_id, model, max_tokens,
            )
            break
        except Exception as e:
            last_error = e
            attempt_message = (
                f"{user_message}\n\n---\nYour previous response did not match the required schema "
                f"({e}). Return ONLY the structured fields defined by the tool — do not nest another "
                f"tool call or JSON blob as a string value inside any field."
            )
    else:
        raise MalformedAgentResponse(
            f"{agent_name} failed to produce a valid {output_schema.__name__} after "
            f"{MAX_MALFORMED_RETRIES + 1} attempt(s). Last error: {last_error}"
        )

    log_decision(
        agent_name=agent_name,
        decision_type=decision_type,
        inputs={"system_prompt": system_prompt, "user_message": user_message},
        output=parsed.model_dump(mode="json"),
        reasoning=getattr(parsed, "reasoning", None),
        confidence=getattr(parsed, "confidence", None),
        related_table=related_table,
        related_id=related_id,
    )

    return parsed
