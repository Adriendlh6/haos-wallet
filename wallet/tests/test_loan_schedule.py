from __future__ import annotations

from datetime import date

from app.loan_schedule import (
    build_schedule,
    estimate_revolving_payoff,
    infer_monthly_rate,
    monthly_payment,
    next_installment,
    round_money,
)


def test_monthly_payment_zero_rate():
    assert monthly_payment(1200, 0, 12) == 100.0


def test_monthly_payment_with_rate():
    payment = monthly_payment(10000, 6, 12)
    assert payment == 860.66


def test_infer_rate_matches_annuity():
    r = infer_monthly_rate(10000, 12, 860.66)
    assert abs(monthly_payment(10000, r * 1200, 12) - 860.66) < 0.02


def test_schedule_pays_off_exactly():
    schedule = build_schedule(
        5000,
        18,
        annual_rate_percent=4.5,
        insurance_monthly=12,
        start_date="2026-01-01",
    )
    assert len(schedule) == 18
    assert schedule[-1]["remaining"] == 0
    assert schedule[0]["date"] == "2026-01-01"
    assert schedule[0]["insurance"] == 12
    total_principal = round_money(sum(row["principal"] for row in schedule))
    assert total_principal == 5000


def test_next_installment_last_month_clears_remaining():
    nxt = next_installment(
        123.45,
        months_left=1,
        annual_rate_percent=5,
        insurance_monthly=8,
    )
    assert nxt["principal"] == 123.45
    assert nxt["insurance"] == 8
    assert nxt["months_left"] == 1


def test_next_installment_none_when_settled():
    assert (
        next_installment(
            0,
            months_left=10,
            monthly_payment_ttc=100,
            insurance_monthly=0,
        )
        is None
    )


def test_younited_like_first_and_regular():
    """Regression against a real French personal-loan PDF pattern."""
    schedule = build_schedule(
        6000,
        84,
        monthly_payment_ttc=128.73,
        insurance_monthly=14.36,
        first_payment_ttc=160.32,
        start_date="2026-10-04",
    )
    assert len(schedule) == 84
    first = schedule[0]
    assert first["total"] == 160.32
    assert first["insurance"] == 14.36
    assert first["principal"] == 41.47
    assert first["interest"] == 104.49
    assert first["remaining"] == 5958.53

    second = schedule[1]
    assert second["total"] == 128.73
    assert abs(second["principal"] - 41.97) <= 0.05
    assert abs(second["interest"] - 72.40) <= 0.05

    # Regular rows keep the contractual total.
    assert all(row["total"] == 128.73 for row in schedule[1:-1])
    assert schedule[-1]["remaining"] == 0

    nxt = next_installment(
        6000,
        months_left=84,
        monthly_payment_ttc=128.73,
        insurance_monthly=14.36,
        first_payment_ttc=160.32,
        payments_made=0,
        original_principal=6000,
        original_months=84,
    )
    assert nxt["total"] == 160.32
    assert nxt["principal"] == 41.47

def test_estimate_revolving_payoff_simple():
    result = estimate_revolving_payoff(
        500,
        monthly_payment_ttc=50,
        from_date=date(2026, 3, 1),
    )
    assert result == {"months": 10, "estimated_end_date": "2026-12-01"}


def test_estimate_revolving_payoff_with_taeg():
    result = estimate_revolving_payoff(
        1200,
        monthly_payment_ttc=100,
        insurance_monthly=10,
        annual_rate_percent=12,
        from_date=date(2026, 7, 1),
    )
    assert result is not None
    assert result["months"] > 12
    assert result["estimated_end_date"] > "2026-07-01"


def test_estimate_revolving_payoff_impossible():
    assert (
        estimate_revolving_payoff(
            1000,
            monthly_payment_ttc=5,
            insurance_monthly=5,
            annual_rate_percent=20,
        )
        is None
    )
