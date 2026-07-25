"""Google Trends / YouTube trend research (spec Section 5.3: YouTube Data API is a real
read-only option; Google Trends has no official API and should go through a proper
library like pytrends rather than ad-hoc scraping). Both return mock data for now —
wire in real calls once this channel is prioritized (Milestone 7+, spec Section 5.8).
"""

_MOCK_TRENDS = [
    "[MOCK] Google Trends: 'digital planner 2026' — steady rise since November, no clear peak yet.",
]


def fetch_trend_signals(limit: int = 3) -> list[str]:
    return _MOCK_TRENDS[:limit]
