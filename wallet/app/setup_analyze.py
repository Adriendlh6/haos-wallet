"""Heuristics for the post-create account setup wizard."""

from __future__ import annotations

import calendar
import re
import statistics
from collections import defaultdict
from datetime import date as date_type
from typing import Any

_REF_TOKEN_RE = re.compile(
    r"\b(?:ref|id|trx|vir|sepa)?[0-9][0-9A-Z/\-]{5,}\b",
    re.IGNORECASE,
)
_MULTISPACE_RE = re.compile(r"\s+")


def normalize_description(raw: str | None) -> str:
    """First line, strip long refs/numbers, collapse spaces."""
    text = (raw or "").strip()
    if not text:
        return ""
    first = text.splitlines()[0].strip()
    first = _REF_TOKEN_RE.sub(" ", first)
    first = _MULTISPACE_RE.sub(" ", first).strip(" -–—\t")
    return first[:80]


def _amount_bucket(amount: float) -> float:
    """Round amount for grouping (±~1%)."""
    magnitude = abs(amount)
    if magnitude < 1:
        return round(amount, 2)
    step = max(0.5, round(magnitude * 0.02, 2))
    return round(round(magnitude / step) * step, 2)


def analyze_recurring_payments(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Detect monthly-like expense/income patterns from account transactions."""
    groups: dict[tuple[str, float, str], list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        if row.get("transfer_id") is not None:
            continue
        amount = float(row["amount"])
        if amount == 0:
            continue
        key_desc = normalize_description(row.get("description"))
        if len(key_desc) < 3:
            continue
        direction = "expense" if amount < 0 else "income"
        bucket = _amount_bucket(amount)
        groups[(key_desc.casefold(), bucket, direction)].append(row)

    candidates: list[dict[str, Any]] = []
    for (desc_key, bucket, direction), items in groups.items():
        if len(items) < 3:
            continue
        dates = sorted({str(item["date"]) for item in items})
        months = {d[:7] for d in dates}
        if len(months) < 2:
            continue
        abs_amounts = [abs(float(item["amount"])) for item in items]
        days = [date_type.fromisoformat(d).day for d in dates]
        median_amount = round(float(statistics.median(abs_amounts)), 2)
        median_day = int(statistics.median(days))
        # Prefer a readable name from the most recent description.
        latest = max(items, key=lambda item: (str(item["date"]), int(item["id"])))
        name = normalize_description(latest.get("description")) or desc_key
        confidence = min(
            0.95,
            0.45 + 0.1 * len(items) + 0.08 * len(months),
        )
        # Next start: same day next month after last occurrence, clamped.
        last = date_type.fromisoformat(dates[-1])
        month = last.month + 1
        year = last.year
        if month > 12:
            month = 1
            year += 1
        start_day = min(median_day, calendar.monthrange(year, month)[1])
        start_date = date_type(year, month, start_day).isoformat()
        candidates.append(
            {
                "key": f"{desc_key}|{bucket}|{direction}",
                "name": name[:120],
                "type": direction,
                "amount": median_amount,
                "day_of_month": median_day,
                "frequency": "monthly",
                "occurrence_count": len(items),
                "month_count": len(months),
                "sample_dates": dates[-5:],
                "start_date": start_date,
                "confidence": round(confidence, 2),
                "transaction_ids": [int(item["id"]) for item in items],
            }
        )

    candidates.sort(
        key=lambda item: (-item["confidence"], -item["occurrence_count"], item["name"])
    )
    return candidates[:40]


def analyze_description_categories(
    rows: list[dict[str, Any]],
    *,
    global_category_votes: dict[str, dict[int, int]] | None = None,
) -> list[dict[str, Any]]:
    """Cluster descriptions and suggest a dominant category when possible."""
    clusters: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        if row.get("transfer_id") is not None:
            continue
        amount = float(row["amount"])
        if amount == 0:
            continue
        key = normalize_description(row.get("description")).casefold()
        if len(key) < 3:
            continue
        clusters[key].append(row)

    votes_global = global_category_votes or {}
    results: list[dict[str, Any]] = []
    for key, items in clusters.items():
        if len(items) < 2:
            continue
        local_votes: dict[int, int] = defaultdict(int)
        for item in items:
            cat = item.get("category_id")
            if cat is not None:
                local_votes[int(cat)] += 1
        suggested = None
        if local_votes:
            suggested = max(local_votes.items(), key=lambda pair: pair[1])[0]
        elif key in votes_global and votes_global[key]:
            suggested = max(votes_global[key].items(), key=lambda pair: pair[1])[0]

        latest = max(items, key=lambda item: (str(item["date"]), int(item["id"])))
        label = normalize_description(latest.get("description")) or key
        tx_type = "expense" if float(latest["amount"]) < 0 else "income"
        results.append(
            {
                "key": key,
                "pattern": label[:120],
                "type": tx_type,
                "count": len(items),
                "uncategorized_count": sum(
                    1 for item in items if item.get("category_id") is None
                ),
                "suggested_category_id": suggested,
                "transaction_ids": [int(item["id"]) for item in items],
            }
        )

    results.sort(key=lambda item: (-item["count"], item["pattern"]))
    return results[:50]
