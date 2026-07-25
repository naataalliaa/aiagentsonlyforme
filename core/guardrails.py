"""Cost/safety guardrails — Section 5.5 of the spec.

Every LLM call and every external side-effecting action must pass through here first.
"""
import os
import time
from collections import deque

import yaml

_CONFIG_PATH = os.path.join(os.path.dirname(__file__), "..", "config", "budget_limits.yaml")


class KillSwitchEngaged(Exception):
    pass


class BudgetExceeded(Exception):
    pass


def kill_switch_active() -> bool:
    return os.getenv("KILL_SWITCH_ENGAGED", "false").strip().lower() == "true"


def require_not_killed(action: str = "this action"):
    if kill_switch_active():
        raise KillSwitchEngaged(
            f"Global kill switch is engaged (KILL_SWITCH_ENGAGED=true) — refusing to perform {action}."
        )


def dry_run_active() -> bool:
    """Spec Section 5.9: every action with real-world side effects (publishing, pricing
    changes, refunds) needs a dry-run toggle independent of whether credentials exist —
    otherwise adding a real API key later means the very next scheduled pass starts
    taking real-world action with no safety net. Defaults to true (safe) unless
    explicitly turned off.
    """
    return os.getenv("DRY_RUN_PUBLISHING", "true").strip().lower() == "true"


def _load_budget_limits() -> dict:
    if not os.path.exists(_CONFIG_PATH):
        return {"default_daily_usd_cap": 5.0, "agents": {}}
    with open(_CONFIG_PATH) as f:
        return yaml.safe_load(f) or {"default_daily_usd_cap": 5.0, "agents": {}}


def daily_cap_for(agent_name: str) -> float:
    limits = _load_budget_limits()
    return float(limits.get("agents", {}).get(agent_name, limits.get("default_daily_usd_cap", 5.0)))


class RateLimiter:
    """Simple sliding-window rate limiter + circuit breaker for external API wrappers (Section 5.5)."""

    def __init__(self, max_calls: int, per_seconds: float, breaker_threshold: int = 5,
                 breaker_cooldown: float = 60.0, name: str = "unnamed"):
        self.name = name
        self.max_calls = max_calls
        self.per_seconds = per_seconds
        self.breaker_threshold = breaker_threshold
        self.breaker_cooldown = breaker_cooldown
        self._calls = deque()
        self._consecutive_failures = 0
        self._breaker_open_until = 0.0

    def _breaker_is_open(self) -> bool:
        return time.monotonic() < self._breaker_open_until

    def before_call(self):
        if self._breaker_is_open():
            raise RuntimeError("Circuit breaker open — too many recent failures, backing off.")
        now = time.monotonic()
        while self._calls and now - self._calls[0] > self.per_seconds:
            self._calls.popleft()
        if len(self._calls) >= self.max_calls:
            sleep_for = self.per_seconds - (now - self._calls[0])
            if sleep_for > 0:
                time.sleep(sleep_for)
        self._calls.append(time.monotonic())

    def record_success(self):
        self._consecutive_failures = 0

    def record_failure(self):
        self._consecutive_failures += 1
        if self._consecutive_failures >= self.breaker_threshold:
            self._breaker_open_until = time.monotonic() + self.breaker_cooldown

    def is_healthy(self) -> bool:
        """Spec Section 2 (Agent 2 failure handling): a channel that's rate-limited,
        blocked, or structurally broken should be detectable rather than silently
        degrading. Unhealthy = circuit breaker currently open (too many recent failures).
        """
        return not self._breaker_is_open()

    def reset_breaker(self):
        """The 'repair' action Data & Infrastructure takes (spec Section 2, Agent 2:
        "alerts the Data & Infrastructure Agent to repair the collector"). For a stub/mock
        integration this just clears the breaker so the next call gets a fresh chance;
        for a real integration a genuine fix (new token, corrected endpoint) still has to
        happen upstream — this only stops a transient blip from permanently wedging it.
        """
        self._consecutive_failures = 0
        self._breaker_open_until = 0.0
