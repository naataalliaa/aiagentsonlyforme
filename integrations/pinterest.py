"""Pinterest — official API, OAuth app (spec Section 5.3: use for pin analytics and
scheduled posting). Stubbed until PINTEREST_ACCESS_TOKEN is set and the Marketing &
Promotion Agent is built out.
"""
from integrations.base import has_credentials, pinterest_limiter


def fetch_pin_analytics() -> list[dict]:
    if not has_credentials("PINTEREST_ACCESS_TOKEN"):
        return []
    pinterest_limiter.before_call()
    raise NotImplementedError("Pinterest analytics fetch is not yet wired up.")


def schedule_pin(payload: dict) -> dict:
    raise NotImplementedError("Pinterest posting is not yet wired up.")
