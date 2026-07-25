"""Unit tests for pure scoring/decision-rule functions (spec Section 5.9)."""
from datetime import date

from agents.ceo import _weeks_until_month, composite_score


def test_composite_score_high_everything_no_risk():
    score = composite_score(opportunity_score=90, profitability_score=90, scalability_score=90, risk_score=0)
    assert score == 90.0


def test_composite_score_penalizes_high_risk():
    low_risk = composite_score(80, 80, 80, risk_score=0)
    high_risk = composite_score(80, 80, 80, risk_score=100)
    assert high_risk < low_risk
    # risk_score=100 applies the max 60% penalty defined in the decision rule.
    assert high_risk == round(low_risk * 0.4, 2)


def test_composite_score_zero_when_any_dimension_zero():
    assert composite_score(0, 80, 80, risk_score=0) == 0


def test_weeks_until_month_same_calendar_year():
    today = date(2026, 7, 25)
    assert _weeks_until_month("August", today) == 1
    assert _weeks_until_month("October", today) == 9


def test_weeks_until_month_wraps_to_next_year_when_already_passed():
    today = date(2026, 7, 25)
    # July 1 already passed this year, so this should wrap to July of next year
    # (~341 days out — roughly a year, not a small number).
    weeks = _weeks_until_month("July", today)
    assert weeks > 40


def test_weeks_until_month_returns_none_for_unparseable_input():
    assert _weeks_until_month("Not A Month", date(2026, 7, 25)) is None
    assert _weeks_until_month("", date(2026, 7, 25)) is None
