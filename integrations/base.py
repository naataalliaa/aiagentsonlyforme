"""Shared plumbing for external API wrappers: one rate limiter/circuit breaker
instance per marketplace/channel (spec Section 5.5), and the "are real creds present"
check every wrapper uses to decide between a real call and mock data.
"""
import os

from core.guardrails import RateLimiter

# Conservative defaults; tune per platform's documented rate limits as real usage grows.
etsy_limiter = RateLimiter(max_calls=10, per_seconds=1.0, name="etsy")
gumroad_limiter = RateLimiter(max_calls=10, per_seconds=1.0, name="gumroad")
payhip_limiter = RateLimiter(max_calls=10, per_seconds=1.0, name="payhip")
reddit_limiter = RateLimiter(max_calls=1, per_seconds=1.0, name="reddit")
pinterest_limiter = RateLimiter(max_calls=5, per_seconds=1.0, name="pinterest")
stability_limiter = RateLimiter(max_calls=2, per_seconds=1.0, name="stability")

# Registry so Data & Infrastructure can monitor every collector without importing each
# integration module individually (spec Section 2, Agent 18: "monitor collector/
# integration health... and repair breakages").
ALL_LIMITERS = {
    "etsy": etsy_limiter,
    "gumroad": gumroad_limiter,
    "payhip": payhip_limiter,
    "reddit": reddit_limiter,
    "pinterest": pinterest_limiter,
    "stability": stability_limiter,
}


def has_credentials(*env_vars: str) -> bool:
    return all(os.getenv(v) for v in env_vars)
