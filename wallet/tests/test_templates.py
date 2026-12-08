from __future__ import annotations


def make_template(client, account_id, **overrides):
    body = {
        "name": "Cafe du matin",
        "type": "expense",
        "account_id": account_id,
        "amount": 2.5,
        "description": "Cafe",
    }
    body.update(overrides)
    response = client.post("/api/templates", json=body)
    assert response.status_code == 201, response.text
    return response.json()


def test_create_list_get(client, accounts):
    account = accounts("Courant")
    label = client.post("/api/labels", json={"name": "Quotidien"}).json()
    category = client.post(
        "/api/categories", json={"name": "Boissons test", "type": "expense"}
    ).json()
    template = make_template(
        client, account["id"], category_id=category["id"], label_ids=[label["id"]]
    )
    assert template["account_name"] == "Courant"
    assert template["category"] == "Boissons test"
    assert template["label_ids"] == [label["id"]]
    assert template["amount"] == 2.5

    assert [t["id"] for t in client.get("/api/templates").json()] == [template["id"]]
    assert client.get(f"/api/templates/{template['id']}").json()["name"] == "Cafe du matin"
    assert client.get("/api/templates/999").status_code == 404


def test_amount_is_optional_but_must_be_positive(client, accounts):
    account = accounts("Courant")
    template = make_template(client, account["id"], amount=None)
    assert template["amount"] is None
    response = client.post(
        "/api/templates",
        json={"name": "X", "type": "expense", "account_id": account["id"], "amount": 0},
    )
    assert response.status_code == 422


def test_validation_rules(client, accounts):
    account = accounts("Courant")
    income_category = client.post(
        "/api/categories", json={"name": "Prime test", "type": "income"}
    ).json()
    base = {"name": "T", "type": "expense", "account_id": account["id"]}

    assert client.post("/api/templates", json={**base, "account_id": 999}).status_code == 400
    assert (
        client.post("/api/templates", json={**base, "category_id": income_category["id"]}).status_code
        == 400
    )
    assert client.post("/api/templates", json={**base, "type": "transfer"}).status_code == 400
    assert (
        client.post(
            "/api/templates",
            json={**base, "type": "transfer", "to_account_id": account["id"]},
        ).status_code
        == 400
    )
    assert client.post("/api/templates", json={**base, "label_ids": [999]}).status_code == 400
    assert client.post("/api/templates", json={**base, "name": "  "}).status_code == 422


def test_transfer_template_drops_category_and_labels(client, accounts):
    source = accounts("Courant")
    target = accounts("Epargne")
    template = make_template(
        client,
        source["id"],
        type="transfer",
        to_account_id=target["id"],
        category_id=1,
        label_ids=[1],
    )
    assert template["to_account_name"] == "Epargne"
    assert template["category_id"] is None
    assert template["labels"] == []


def test_update_and_delete(client, accounts):
    account = accounts("Courant")
    other = accounts("Autre")
    template = make_template(client, account["id"])
    body = {
        "name": "Renomme",
        "type": "income",
        "account_id": other["id"],
        "amount": 40,
        "description": "Remboursement",
    }
    updated = client.put(f"/api/templates/{template['id']}", json=body).json()
    assert updated["name"] == "Renomme"
    assert updated["type"] == "income"
    assert updated["account_id"] == other["id"]
    assert client.put("/api/templates/999", json=body).status_code == 404

    assert client.delete(f"/api/templates/{template['id']}").status_code == 204
    assert client.delete(f"/api/templates/{template['id']}").status_code == 404


def test_cascade_on_account_and_category_deletion(client, accounts):
    keep = accounts("Garde")
    gone = accounts("Supprime")
    category = client.post(
        "/api/categories", json={"name": "Jetable test", "type": "expense"}
    ).json()
    on_gone = make_template(client, gone["id"], name="Sur compte supprime")
    on_keep = make_template(client, keep["id"], name="Avec categorie", category_id=category["id"])

    assert client.delete(f"/api/categories/{category['id']}").status_code == 204
    assert client.get(f"/api/templates/{on_keep['id']}").json()["category_id"] is None

    assert client.delete(f"/api/accounts/{gone['id']}").status_code == 204
    assert client.get(f"/api/templates/{on_gone['id']}").status_code == 404
    assert [t["id"] for t in client.get("/api/templates").json()] == [on_keep["id"]]


def test_closed_account_rules(client, accounts):
    account = accounts("Courant")
    template = make_template(client, account["id"])
    client.put(f"/api/accounts/{account['id']}", json={"archived": True})
    body = {
        "name": "Cafe du matin",
        "type": "expense",
        "account_id": account["id"],
        "amount": 3,
    }
    assert client.put(f"/api/templates/{template['id']}", json=body).status_code == 200
    assert client.post("/api/templates", json=body).status_code == 400
