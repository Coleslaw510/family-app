"""API coverage for auth, isolation, budget, and the household features."""

import os
import sqlite3
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from app.main import create_app


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "slaw-budget.db"))
    monkeypatch.setenv("JOIN_MAX_ATTEMPTS", "3")
    monkeypatch.setenv("JOIN_WINDOW_SECONDS", "900")
    monkeypatch.setenv("CREATE_MAX_ATTEMPTS", "20")
    monkeypatch.setenv("JOIN_CODE_TTL_HOURS", "24")
    app = create_app()
    with TestClient(app) as test_client:
        yield test_client


def create_family(client, name="Cole", family="Cole & Partner"):
    response = client.post("/v1/families", json={"name": name, "family_name": family})
    assert response.status_code == 200, response.text
    data = response.json()
    headers = {"Authorization": f"Bearer {data['token']}"}
    return data, headers


def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["ok"] is True
    assert client.get("/v1/me").status_code == 401


def test_create_join_and_reuse(client):
    created, headers = create_family(client)
    assert len(created["join_code"]) == 6
    assert created["family"]["name"] == "Cole & Partner"
    me = client.get("/v1/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["member"]["name"] == "Cole"

    renamed = client.patch("/v1/me", json={"name": "Cole McClintock"}, headers=headers)
    assert renamed.json()["member"]["name"] == "Cole McClintock"

    joined = client.post("/v1/families/join", json={"code": created["join_code"].lower(), "name": "Partner"})
    assert joined.status_code == 200, joined.text
    assert len(joined.json()["members"]) == 2
    again = client.post("/v1/families/join", json={"code": created["join_code"], "name": "Someone"})
    assert again.status_code == 400

    fresh = client.post("/v1/join-codes", headers=headers)
    assert fresh.status_code == 200
    assert len(fresh.json()["join_code"]) == 6


def test_budget_app_pairing_code_is_one_use_and_expires(client):
    _created, headers = create_family(client)
    issued = client.post("/v1/budget-app/pairing-code", headers=headers)
    assert issued.status_code == 200, issued.text
    code = issued.json()["pairing_code"]
    redeemed = client.post("/v1/budget-app/redeem", json={"code": code})
    assert redeemed.status_code == 200, redeemed.text
    assert redeemed.json()["family"]["name"] == "Cole & Partner"
    assert client.get("/v1/me", headers={"Authorization": f"Bearer {redeemed.json()['token']}"}).status_code == 200
    assert client.post("/v1/budget-app/redeem", json={"code": code}).status_code == 400

    second = client.post("/v1/budget-app/pairing-code", headers=headers).json()["pairing_code"]
    conn = sqlite3.connect(os.environ["DB_PATH"])
    conn.execute("UPDATE budget_pairings SET expires_at = '2000-01-01T00:00:00Z' WHERE code_hash = ?", (__import__("hashlib").sha256(second.encode()).hexdigest(),))
    conn.commit()
    conn.close()
    assert client.post("/v1/budget-app/redeem", json={"code": second}).status_code == 400


def test_join_rate_limit_and_expiry(client):
    created, _headers = create_family(client)
    for _ in range(3):
        bad = client.post("/v1/families/join", json={"code": "ZZZZZZ", "name": "Nope"})
        assert bad.status_code == 400
    blocked = client.post("/v1/families/join", json={"code": "ZZZZZZ", "name": "Nope"})
    assert blocked.status_code == 429

    conn = sqlite3.connect(os.environ["DB_PATH"])
    conn.execute("UPDATE join_codes SET expires_at = '2000-01-01T00:00:00Z'")
    conn.commit()
    conn.close()
    # A new client IP is not available through TestClient, so use a fresh limiter via a second app
    # on the same database. Expiry must fail even when the rate limit has room.
    app = create_app()
    with TestClient(app) as other:
        expired = other.post("/v1/families/join", json={"code": created["join_code"], "name": "Late"})
        assert expired.status_code == 400


def test_family_isolation(client):
    _a, headers_a = create_family(client, "Cole", "Cole & Partner")
    _b, headers_b = create_family(client, "Other", "Other Family")
    categories = client.get("/v1/categories", headers=headers_a).json()["categories"]
    groceries = next(item for item in categories if item["name"] == "Groceries")
    created = client.post(
        "/v1/transactions",
        headers=headers_a,
        json={
            "merchant": "Market Fresh",
            "amount_cents": 8642,
            "occurred_on": "2026-11-20",
            "category_id": groceries["id"],
        },
    )
    assert created.status_code == 200, created.text
    txn_id = created.json()["id"]
    assert created.json()["member_name"] == "Cole"
    leaked = client.patch(
        f"/v1/transactions/{txn_id}",
        headers=headers_b,
        json={"merchant": "Stolen"},
    )
    assert leaked.status_code == 404
    other_budget = client.get("/v1/budget?month=2026-11&today=2026-11-21", headers=headers_b)
    assert other_budget.json()["spent_cents"] == 0
    mine = client.get("/v1/budget?month=2026-11&today=2026-11-21", headers=headers_a)
    assert mine.json()["spent_cents"] == 8642


def test_budget_math_import_and_suggest(client):
    _created, headers = create_family(client)
    categories = client.get("/v1/categories", headers=headers).json()["categories"]
    by_name = {item["name"]: item["id"] for item in categories}
    client.put(
        f"/v1/categories/{by_name['Groceries']}/budget",
        headers=headers,
        json={"month": "2026-11", "amount_cents": 10000, "set_default": True},
    )
    client.post(
        "/v1/transactions",
        headers=headers,
        json={"merchant": "Market", "amount_cents": 4000, "occurred_on": "2026-11-02", "category_id": by_name["Groceries"]},
    )
    client.post(
        "/v1/bills",
        headers=headers,
        json={"name": "Phone plan", "amount_cents": 1000, "due_on": "2026-11-24", "cadence": "once", "category_id": by_name["Bills / Utilities"]},
    )
    summary = client.get("/v1/budget?month=2026-11&today=2026-11-21", headers=headers).json()
    assert summary["budget_cents"] == 10000
    assert summary["remaining_cents"] == 6000
    assert summary["days_left"] == 10
    assert summary["safe_per_day_cents"] == 500
    assert summary["pace"] == "on_pace"
    assert summary["upcoming_bills_cents"] == 1000

    client.post(
        "/v1/transactions",
        headers=headers,
        json={"merchant": "Dinner", "amount_cents": 9000, "occurred_on": "2026-11-18", "category_id": by_name["Groceries"]},
    )
    over = client.get("/v1/budget?month=2026-11&today=2026-11-21", headers=headers).json()
    assert over["pace"] == "over"
    assert over["insights"][0]["level"] == "bad"
    assert "Groceries" in over["insights"][0]["title"] or "groceries" in over["insights"][0]["title"]

    imported = client.post(
        "/v1/transactions/import",
        headers=headers,
        json={
            "rows": [
                {"date": "2026-01-05", "merchant": "Market Fresh", "amount_cents": 10000, "category": "Groceries"},
                {"date": "2026-02-05", "merchant": "Market Fresh", "amount_cents": 30000, "category": "Groceries"},
                {"date": "2026-02-05", "merchant": "Market Fresh", "amount_cents": 30000, "category": "Groceries"},
            ]
        },
    )
    assert imported.status_code == 200, imported.text
    assert imported.json()["imported"] == 2
    assert imported.json()["skipped"] == 1

    suggested = client.post("/v1/budget/suggest", headers=headers, json={"month": "2026-03", "apply": True, "today": "2026-03-01"})
    assert suggested.status_code == 200, suggested.text
    groceries = next(item for item in suggested.json()["suggestions"] if item["name"] == "Groceries")
    # Jan 100, Feb 300, and November's 130 is excluded because it is not before March.
    assert groceries["average_cents"] == 20000
    march = client.get("/v1/budget?month=2026-03&today=2026-03-01", headers=headers).json()
    march_groceries = next(item for item in march["categories"] if item["name"] == "Groceries")
    assert march_groceries["budget_cents"] == 20000


def test_transfer_rows_do_not_count_as_spending_and_income_is_irregular(client):
    _created, headers = create_family(client)
    groceries = next(
        item for item in client.get("/v1/categories", headers=headers).json()["categories"]
        if item["name"] == "Groceries"
    )
    purchase = client.post(
        "/v1/transactions",
        headers=headers,
        json={"merchant": "Card purchase at Market", "amount_cents": 25000, "occurred_on": "2026-11-20", "kind": "expense", "category_id": groceries["id"]},
    )
    payment = client.post(
        "/v1/transactions",
        headers=headers,
        json={"merchant": "Pay credit card", "amount_cents": 25000, "occurred_on": "2026-11-21", "kind": "transfer", "direction": "outflow"},
    )
    venmo = client.post(
        "/v1/transactions",
        headers=headers,
        json={"merchant": "Venmo from friend", "amount_cents": 4000, "occurred_on": "2026-11-21", "kind": "income"},
    )
    assert (purchase.json()["kind"], payment.json()["kind"], venmo.json()["direction"]) == ("expense", "transfer", "inflow")
    summary = client.get("/v1/budget?month=2026-11&today=2026-11-21", headers=headers).json()
    assert summary["spent_cents"] == 25000
    assert summary["income_from_transactions_cents"] == 4000
    assert {row["kind"] for row in summary["transactions"]} >= {"expense", "transfer", "income"}


def test_income_bill_payment_and_account(client):
    _created, headers = create_family(client)
    created = client.post(
        "/v1/income",
        headers=headers,
        json={
            "label": "Paycheck",
            "month": "2026-11",
            "expected_cents": 370000,
            "received_cents": 185000,
            "expected_on": "2026-11-21",
            "received_on": "2026-11-07",
        },
    )
    assert created.status_code == 200
    summary = client.get("/v1/budget?month=2026-11&today=2026-11-21", headers=headers).json()
    assert summary["income_expected_cents"] == 370000
    assert summary["income_received_cents"] == 185000

    bill = client.post(
        "/v1/bills",
        headers=headers,
        json={"name": "Auto insurance", "amount_cents": 14200, "due_on": "2020-01-15", "cadence": "monthly"},
    )
    bill_id = bill.json()["id"]
    paid = client.patch(f"/v1/bills/{bill_id}", headers=headers, json={"paid": True})
    assert paid.status_code == 200
    bills = client.get("/v1/bills", headers=headers).json()["bills"]
    assert bills[0]["due_on"] == "2020-02-15"
    assert bills[0]["paid"] is False
    txns = client.get("/v1/transactions?month=2020-01", headers=headers).json()["transactions"]
    assert txns[0]["merchant"] == "Auto insurance"
    assert txns[0]["source"] == "bill"

    account = client.post(
        "/v1/accounts",
        headers=headers,
        json={"name": "Rewards credit card", "institution": "Northside Card", "balance_cents": -110245, "kind": "credit"},
    )
    assert account.status_code == 200
    accounts = client.get("/v1/accounts", headers=headers).json()["accounts"]
    assert accounts[0]["balance_cents"] == -110245
    client.delete(f"/v1/accounts/{account.json()['id']}", headers=headers)
    assert client.get("/v1/accounts", headers=headers).json()["accounts"] == []


def test_transaction_edit_and_delete(client):
    _created, headers = create_family(client)
    category = next(
        item for item in client.get("/v1/categories", headers=headers).json()["categories"]
        if item["name"] == "Groceries"
    )
    created = client.post(
        "/v1/transactions",
        headers=headers,
        json={"merchant": "City Fuel", "amount_cents": 5210, "occurred_on": "2026-11-19", "kind": "expense"},
    )
    txn_id = created.json()["id"]
    edited = client.patch(
        f"/v1/transactions/{txn_id}",
        headers=headers,
        json={"merchant": "City Fuel Co", "amount_cents": 5300, "category_id": category["id"]},
    )
    assert edited.json()["merchant"] == "City Fuel Co"
    assert edited.json()["amount_cents"] == 5300
    assert edited.json()["category_id"] == category["id"]
    assert client.delete(f"/v1/transactions/{txn_id}", headers=headers).status_code == 200
    assert client.delete(f"/v1/transactions/{txn_id}", headers=headers).status_code == 404


def test_transaction_list_filters_by_category_and_month(client):
    _created, headers = create_family(client)
    categories = client.get("/v1/categories", headers=headers).json()["categories"]
    groceries = next(item for item in categories if item["name"] == "Groceries")
    fuel = next(item for item in categories if item["name"] == "Fuel")
    for merchant, category, day in (
        ("Market", groceries, "2026-11-04"),
        ("Farm shop", groceries, "2026-11-20"),
        ("Gas station", fuel, "2026-11-12"),
        ("October market", groceries, "2026-10-31"),
    ):
        response = client.post(
            "/v1/transactions",
            headers=headers,
            json={
                "merchant": merchant,
                "amount_cents": 1000,
                "occurred_on": day,
                "kind": "expense",
                "category_id": category["id"],
            },
        )
        assert response.status_code == 200, response.text
    filtered = client.get(
        f"/v1/transactions?month=2026-11&category_id={groceries['id']}&limit=1000", headers=headers
    )
    assert [item["merchant"] for item in filtered.json()["transactions"]] == ["Farm shop", "Market"]
