"""Loan schedule from contractual monthly payment (French bank PDFs)."""

from __future__ import annotations

import calendar
from datetime import date
from typing import Any


def round_money(value: float) -> float:
    return round(value + 1e-12, 2)


def add_months(start: date, months: int) -> date:
    year = start.year + (start.month - 1 + months) // 12
    month = (start.month - 1 + months) % 12 + 1
    day = min(start.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


def monthly_rate(annual_rate_percent: float) -> float:
    return float(annual_rate_percent or 0) / 100.0 / 12.0


def monthly_payment(
    principal: float, annual_rate_percent: float, months: int
) -> float:
    """Fixed monthly annuity excluding insurance."""
    if months <= 0 or principal <= 0:
        return 0.0
    r = monthly_rate(annual_rate_percent)
    if r <= 0:
        return round_money(principal / months)
    factor = (1 + r) ** months
    return round_money(principal * r * factor / (factor - 1))


def annuity_from_monthly_rate(principal: float, months: int, r: float) -> float:
    if months <= 0 or principal <= 0:
        return 0.0
    if r <= 0:
        return principal / months
    factor = (1 + r) ** months
    return principal * r * factor / (factor - 1)


def present_value_annuity(payment: float, months: int, r: float) -> float:
    if months <= 0 or payment <= 0:
        return 0.0
    if r <= 0:
        return payment * months
    return payment * (1 - (1 + r) ** (-months)) / r


def infer_monthly_rate(principal: float, months: int, payment: float) -> float:
    """Monthly rate such that the constant annuity equals ``payment``."""
    principal = float(principal)
    payment = float(payment)
    months = int(months)
    if principal <= 0 or months <= 0 or payment <= 0:
        return 0.0
    straight = principal / months
    # Zero interest if payment is the straight-line capital share.
    if abs(payment - straight) < 0.005:
        return 0.0
    if payment < straight:
        # Payment too low to repay with non-negative interest.
        return 0.0

    def f(r: float) -> float:
        return annuity_from_monthly_rate(principal, months, r) - payment

    # Annuity grows with r: f(0) < 0, seek high with f(high) > 0.
    low, high = 0.0, 0.01
    f_high = f(high)
    guards = 0
    while f_high < 0 and high < 2.0 and guards < 40:
        high *= 2
        f_high = f(high)
        guards += 1
    if f_high < 0:
        return high

    for _ in range(80):
        mid = (low + high) / 2
        if f(mid) < 0:
            low = mid
        else:
            high = mid
    return (low + high) / 2


def annual_rate_from_monthly(r: float) -> float:
    return round(float(r) * 12 * 100, 4)


def parse_start(start_date: str | date | None) -> date | None:
    if start_date is None or start_date == "":
        return None
    if isinstance(start_date, date):
        return start_date
    return date.fromisoformat(str(start_date))


def build_schedule(
    principal: float,
    months: int,
    *,
    monthly_payment_ttc: float | None = None,
    insurance_monthly: float = 0.0,
    first_payment_ttc: float | None = None,
    annual_rate_percent: float | None = None,
    start_date: str | date | None = None,
) -> list[dict[str, Any]]:
    """Amortization table from contractual monthly payment (TTC).

    ``monthly_payment_ttc`` includes insurance. If omitted, falls back to a
    rate-based annuity (legacy) when ``annual_rate_percent`` is provided.
    """
    principal = round_money(max(0.0, float(principal)))
    months = int(months or 0)
    if principal <= 0 or months <= 0:
        return []

    insurance = round_money(max(0.0, float(insurance_monthly or 0)))
    start = parse_start(start_date)

    if monthly_payment_ttc is not None and float(monthly_payment_ttc) > 0:
        total_reg = round_money(float(monthly_payment_ttc))
        payment_ex = round_money(max(0.0, total_reg - insurance))
        first_total = (
            round_money(float(first_payment_ttc))
            if first_payment_ttc is not None and float(first_payment_ttc) > 0
            else total_reg
        )
        first_ex = round_money(max(0.0, first_total - insurance))
        r = infer_monthly_rate(principal, months, payment_ex)
    else:
        # Legacy: derive fixed annuity from annual rate.
        rate = float(annual_rate_percent or 0)
        payment_ex = monthly_payment(principal, rate, months)
        total_reg = round_money(payment_ex + insurance)
        first_total = total_reg
        first_ex = payment_ex
        r = monthly_rate(rate)

    remaining = principal
    rows: list[dict[str, Any]] = []
    for n in range(1, months + 1):
        if n == 1:
            hors = first_ex
            total = first_total
            if months == 1:
                interest = round_money(remaining * r) if r > 0 else 0.0
                # Keep hors = capital + interest when possible.
                if hors >= remaining:
                    capital_part = remaining
                    interest = round_money(hors - capital_part)
                else:
                    capital_part = round_money(max(0.0, hors - interest))
            else:
                target_remaining = round_money(
                    present_value_annuity(payment_ex, months - 1, r)
                )
                capital_part = round_money(max(0.0, remaining - target_remaining))
                interest = round_money(hors - capital_part)
                if interest < 0:
                    interest = 0.0
                    capital_part = hors
        elif n == months:
            hors = round_money(remaining * (1 + r)) if r > 0 else remaining
            interest = round_money(remaining * r)
            capital_part = remaining
            total = round_money(capital_part + interest + insurance)
        else:
            hors = payment_ex
            total = total_reg
            interest = round_money(remaining * r)
            capital_part = round_money(hors - interest)
            if capital_part < 0:
                capital_part = 0.0
                interest = hors
            if capital_part > remaining:
                capital_part = remaining
                interest = round_money(hors - capital_part)

        remaining = round_money(max(0.0, remaining - capital_part))
        if n == months:
            remaining = 0.0
        row: dict[str, Any] = {
            "n": n,
            "principal": capital_part,
            "interest": interest,
            "insurance": insurance,
            "total": total,
            "remaining": remaining,
        }
        if start is not None:
            row["date"] = add_months(start, n - 1).isoformat()
        rows.append(row)
    return rows


def next_installment(
    remaining: float,
    *,
    months_left: int,
    monthly_payment_ttc: float | None = None,
    insurance_monthly: float = 0.0,
    first_payment_ttc: float | None = None,
    payments_made: int = 0,
    annual_rate_percent: float | None = None,
    original_principal: float | None = None,
    original_months: int | None = None,
) -> dict[str, Any] | None:
    """Next contractual installment (fixed mensualité, special first if needed)."""
    remaining = round_money(max(0.0, float(remaining)))
    months_left = int(months_left or 0)
    if remaining <= 0 or months_left <= 0:
        return None

    insurance = round_money(max(0.0, float(insurance_monthly or 0)))
    orig_principal = (
        float(original_principal)
        if original_principal is not None
        else remaining
    )
    orig_months = int(original_months) if original_months is not None else months_left
    payments_made = max(0, int(payments_made))

    # Prefer the contractual row when we still follow the original schedule.
    if (
        monthly_payment_ttc is not None
        and original_principal is not None
        and original_months is not None
    ):
        schedule = build_schedule(
            orig_principal,
            orig_months,
            monthly_payment_ttc=monthly_payment_ttc,
            insurance_monthly=insurance,
            first_payment_ttc=first_payment_ttc,
            annual_rate_percent=annual_rate_percent,
        )
        if payments_made < len(schedule):
            expected_remaining = (
                orig_principal
                if payments_made == 0
                else float(schedule[payments_made - 1]["remaining"])
            )
            if abs(expected_remaining - remaining) <= 0.05:
                row = schedule[payments_made]
                return {
                    "principal": float(row["principal"]),
                    "interest": float(row["interest"]),
                    "insurance": insurance,
                    "total": float(row["total"]),
                    "months_left": months_left,
                }

    payment_ex = None
    if monthly_payment_ttc is not None:
        total = round_money(float(monthly_payment_ttc))
        payment_ex = round_money(max(0.0, total - insurance))
        r = infer_monthly_rate(orig_principal, orig_months, payment_ex)
    else:
        r = monthly_rate(float(annual_rate_percent or 0))
        payment_ex = monthly_payment(
            remaining if months_left else orig_principal,
            float(annual_rate_percent or 0),
            months_left,
        )
        total = round_money(payment_ex + insurance)

    if (
        payments_made == 0
        and first_payment_ttc is not None
        and float(first_payment_ttc) > 0
        and abs(float(first_payment_ttc) - float(monthly_payment_ttc or 0)) > 0.005
    ):
        first_total = round_money(float(first_payment_ttc))
        first_ex = round_money(max(0.0, first_total - insurance))
        if months_left == 1:
            interest = round_money(remaining * r)
            principal = remaining
            total = round_money(principal + interest + insurance)
        else:
            target_remaining = round_money(
                present_value_annuity(payment_ex, months_left - 1, r)
            )
            principal = round_money(max(0.0, remaining - target_remaining))
            interest = round_money(first_ex - principal)
            total = first_total
        return {
            "principal": principal,
            "interest": max(0.0, interest),
            "insurance": insurance,
            "total": total,
            "months_left": months_left,
        }

    interest = round_money(remaining * r)
    if months_left == 1:
        principal = remaining
        total = round_money(principal + interest + insurance)
    else:
        principal = round_money(min(remaining, max(0.0, payment_ex - interest)))
        if monthly_payment_ttc is not None:
            total = round_money(float(monthly_payment_ttc))
        else:
            total = round_money(principal + interest + insurance)
    return {
        "principal": principal,
        "interest": interest,
        "insurance": insurance,
        "total": total,
        "months_left": months_left,
    }


def due_date_from_start(start_date: str | None, duration_months: int | None) -> str | None:
    if not start_date or not duration_months or duration_months <= 0:
        return None
    start = date.fromisoformat(start_date)
    return add_months(start, int(duration_months) - 1).isoformat()


def estimate_revolving_payoff(
    encours: float,
    *,
    monthly_payment_ttc: float,
    insurance_monthly: float = 0.0,
    annual_rate_percent: float | None = None,
    from_date: date | None = None,
    max_months: int = 600,
) -> dict[str, Any] | None:
    """Estimate months / end date if the current encours is paid with fixed mensualité.

    Interest each month ≈ encours × TAEG/12 (same approx as revolving Rembourser).
    Returns None when encours is already 0, payment cannot reduce capital, or
    the horizon exceeds ``max_months``.
    """
    remaining = round_money(max(0.0, float(encours)))
    total = float(monthly_payment_ttc or 0)
    if remaining <= 0 or total <= 0:
        return None
    insurance = max(0.0, float(insurance_monthly or 0))
    rate = float(annual_rate_percent or 0)
    start = from_date or date.today()
    months = 0
    while remaining > 0.005 and months < max_months:
        months += 1
        insurance_part = min(insurance, total)
        leftover = max(0.0, total - insurance_part)
        interest = 0.0
        if rate > 0:
            interest = round_money(remaining * rate / 100.0 / 12.0)
            interest = min(interest, leftover)
        principal = round_money(min(remaining, max(0.0, leftover - interest)))
        if principal <= 0.005:
            return None
        remaining = round_money(max(0.0, remaining - principal))
    if remaining > 0.005:
        return None
    end = add_months(start, months - 1)
    return {
        "months": months,
        "estimated_end_date": end.isoformat(),
    }


def estimate_total_cost(
    principal: float,
    months: int,
    *,
    monthly_payment_ttc: float | None = None,
    insurance_monthly: float = 0.0,
    first_payment_ttc: float | None = None,
    annual_rate_percent: float | None = None,
) -> dict[str, float]:
    schedule = build_schedule(
        principal,
        months,
        monthly_payment_ttc=monthly_payment_ttc,
        insurance_monthly=insurance_monthly,
        first_payment_ttc=first_payment_ttc,
        annual_rate_percent=annual_rate_percent,
    )
    interest = round_money(sum(row["interest"] for row in schedule))
    insurance = round_money(sum(row["insurance"] for row in schedule))
    return {
        "interest_total": interest,
        "insurance_total": insurance,
        "cost_total": round_money(interest + insurance),
        "paid_total": round_money(principal + interest + insurance),
    }


def resolve_terms(
    *,
    principal: float,
    months: int | None,
    monthly_payment_ttc: float | None,
    insurance_monthly: float | None,
    annual_rate_percent: float | None,
) -> tuple[float | None, float | None]:
    """Return (annual_rate_percent, monthly_payment_ttc) filling gaps when possible."""
    insurance = float(insurance_monthly or 0)
    rate = annual_rate_percent
    mensualite = monthly_payment_ttc
    if months and principal > 0:
        if mensualite is not None and float(mensualite) > 0 and rate is None:
            payment_ex = max(0.0, float(mensualite) - insurance)
            r = infer_monthly_rate(principal, int(months), payment_ex)
            rate = annual_rate_from_monthly(r)
        elif rate is not None and (mensualite is None or float(mensualite) <= 0):
            payment_ex = monthly_payment(principal, float(rate), int(months))
            mensualite = round_money(payment_ex + insurance)
    return rate, mensualite
