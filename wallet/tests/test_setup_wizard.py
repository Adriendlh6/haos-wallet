from __future__ import annotations

from app.setup_analyze import (
    analyze_description_categories,
    analyze_recurring_payments,
    normalize_description,
)


def test_normalize_description_strips_refs_and_keeps_first_line():
    raw = "Netflix ABONNEMENT REF123456789\nSuite ignorée"
    assert normalize_description(raw).casefold().startswith("netflix")
    assert "123456789" not in normalize_description(raw)


def test_analyze_recurring_detects_monthly_pattern():
    rows = []
    for index, day in enumerate(
        ["2026-01-05", "2026-02-05", "2026-03-06", "2026-04-05"], start=1
    ):
        rows.append(
            {
                "id": index,
                "date": day,
                "amount": -15.99,
                "description": f"Netflix REF{100000 + index}",
                "category_id": None,
                "transfer_id": None,
            }
        )
    candidates = analyze_recurring_payments(rows)
    assert len(candidates) == 1
    item = candidates[0]
    assert item["type"] == "expense"
    assert item["frequency"] == "monthly"
    assert item["occurrence_count"] == 4
    assert item["month_count"] == 4
    assert abs(item["amount"] - 15.99) < 0.01
    assert 4 <= item["day_of_month"] <= 6


def test_analyze_recurring_ignores_transfers_and_sparse():
    rows = [
        {
            "id": 1,
            "date": "2026-01-01",
            "amount": -10,
            "description": "Once",
            "category_id": None,
            "transfer_id": None,
        },
        {
            "id": 2,
            "date": "2026-01-02",
            "amount": -50,
            "description": "Vir interne",
            "category_id": None,
            "transfer_id": 99,
        },
    ]
    assert analyze_recurring_payments(rows) == []


def test_analyze_categories_suggests_dominant_and_global():
    rows = [
        {
            "id": 1,
            "date": "2026-01-01",
            "amount": -12,
            "description": "Carrefour courses",
            "category_id": 3,
            "transfer_id": None,
        },
        {
            "id": 2,
            "date": "2026-02-01",
            "amount": -18,
            "description": "Carrefour courses REF880012",
            "category_id": None,
            "transfer_id": None,
        },
        {
            "id": 3,
            "date": "2026-01-10",
            "amount": -5,
            "description": "Spotify",
            "category_id": None,
            "transfer_id": None,
        },
        {
            "id": 4,
            "date": "2026-02-10",
            "amount": -5,
            "description": "Spotify",
            "category_id": None,
            "transfer_id": None,
        },
    ]
    global_votes = {"spotify": {7: 4}}
    clusters = analyze_description_categories(
        rows, global_category_votes=global_votes
    )
    by_key = {item["key"]: item for item in clusters}
    assert "carrefour courses" in by_key
    assert by_key["carrefour courses"]["suggested_category_id"] == 3
    assert by_key["spotify"]["suggested_category_id"] == 7


def _add_tx(client, account_id, description, *, amount=10, kind="expense", date="2026-01-05", **extra):
    body = {
        "type": kind,
        "account_id": account_id,
        "amount": amount,
        "description": description,
        "date": date,
        **extra,
    }
    response = client.post("/api/transactions", json=body)
    assert response.status_code == 201, response.text
    return response.json()


def test_setup_wizard_api_analyze_and_apply(client, accounts):
    account = accounts("Courant setup")
    cat = client.post(
        "/api/categories", json={"name": "Streaming test", "type": "expense"}
    ).json()["id"]

    for month in ("01", "02", "03"):
        _add_tx(
            client,
            account["id"],
            "Disney+ abo",
            amount=8.99,
            date=f"2026-{month}-12",
            category_id=cat if month == "01" else None,
        )

    recurring = client.post(f"/api/accounts/{account['id']}/analyze/recurring")
    assert recurring.status_code == 200, recurring.text
    candidates = recurring.json()["candidates"]
    assert len(candidates) >= 1
    pick = candidates[0]

    created = client.post(
        f"/api/accounts/{account['id']}/setup/scheduled",
        json={
            "items": [
                {
                    "name": pick["name"],
                    "type": pick["type"],
                    "amount": pick["amount"],
                    "start_date": pick["start_date"],
                }
            ]
        },
    )
    assert created.status_code == 201, created.text
    assert created.json()["created"] == 1

    categories = client.post(f"/api/accounts/{account['id']}/analyze/categories")
    assert categories.status_code == 200, categories.text
    clusters = categories.json()["clusters"]
    assert clusters
    cluster = next(item for item in clusters if "disney" in item["pattern"].casefold())
    assert cluster["suggested_category_id"] == cat

    applied = client.post(
        f"/api/accounts/{account['id']}/setup/categories",
        json={
            "assignments": [
                {
                    "category_id": cat,
                    "transaction_ids": cluster["transaction_ids"],
                }
            ]
        },
    )
    assert applied.status_code == 200, applied.text
    assert applied.json()["updated"] >= 2

    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["version"] == "1.18.12"
