from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from app.db import get_connection
from app.main import app

MISSING = object()  # marks a field that must be left out of the request body
UNKNOWN_ID = 999_999_999  # an id that no test data will ever use


def transfer_body(ids, **changes):
    """A valid POST /transfers body, with `changes` applied (MISSING removes a field)."""
    body = {
        "customerId": ids["customer_id"],
        "recipientId": ids["recipient_id"],
        "amount": "100.00",
    }
    body.update(changes)
    return {key: value for key, value in body.items() if value is not MISSING}


def create_transfer(client, ids, amount="100.00"):
    response = client.post("/transfers", json=transfer_body(ids, amount=amount))
    assert response.status_code == 201
    return response.json()


def set_status(transfer_id, status):
    """Change a transfer's status directly in the database (the API cannot do this yet)."""
    with get_connection() as conn:
        conn.execute("UPDATE transfers SET status = %s WHERE id = %s", (status, transfer_id))


def assert_error(response, status_code, field):
    """Every error must have exactly the keys "error" and "field"."""
    assert response.status_code == status_code
    body = response.json()
    assert set(body) == {"error", "field"}
    assert isinstance(body["error"], str) and body["error"]
    assert body["field"] == field


def test_health_ok(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


@pytest.mark.parametrize(
    "amount, fee, total",
    [
        ("10.00", "2.00", "12.00"),  # 3% = 0.30, so the 2.00 minimum applies
        ("66.67", "2.00", "68.67"),  # 3% = 2.0001 rounds to 2.00
        ("100.00", "3.00", "103.00"),
        ("250.50", "7.52", "258.02"),  # 3% = 7.515 rounds half up
        ("1000.00", "30.00", "1030.00"),
    ],
)
def test_create_transfer_calculates_fee_and_total(client, make_customer, amount, fee, total):
    ids = make_customer()
    response = client.post("/transfers", json=transfer_body(ids, amount=amount))

    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "PENDING"
    assert body["customerId"] == ids["customer_id"]
    assert body["recipientId"] == ids["recipient_id"]
    # Money comes back as strings, never floats.
    assert (body["amount"], body["fee"], body["total"]) == (amount, fee, total)
    assert Decimal(body["total"]) == Decimal(body["amount"]) + Decimal(body["fee"])


@pytest.mark.parametrize(
    "changes, bad_field",
    [
        pytest.param({"amount": 5}, "amount", id="amount-below-10"),
        pytest.param({"amount": "1000.01"}, "amount", id="amount-above-1000"),
        pytest.param({"amount": "10.123"}, "amount", id="three-decimal-places"),
        pytest.param({"amount": "abc"}, "amount", id="amount-not-a-number"),
        pytest.param({"amount": MISSING}, "amount", id="missing-amount"),
        pytest.param({"note": "hello"}, "note", id="unknown-field"),
    ],
)
def test_create_transfer_rejects_invalid_input(client, make_customer, changes, bad_field):
    ids = make_customer()
    response = client.post("/transfers", json=transfer_body(ids, **changes))

    assert_error(response, 400, bad_field)
    # A rejected request must not leave a transfer behind.
    assert client.get(f"/customers/{ids['customer_id']}/transfers").json() == []


def test_create_transfer_rejects_recipient_of_another_customer(client, make_customer):
    sender = make_customer()
    other = make_customer()
    body = transfer_body(sender, recipientId=other["recipient_id"])

    response = client.post("/transfers", json=body)

    assert_error(response, 400, "recipientId")
    # Nothing was saved for either customer.
    assert client.get(f"/customers/{sender['customer_id']}/transfers").json() == []
    assert client.get(f"/customers/{other['customer_id']}/transfers").json() == []


def test_create_transfer_rejects_unknown_customer(client, make_customer):
    ids = make_customer()
    response = client.post("/transfers", json=transfer_body(ids, customerId=UNKNOWN_ID))

    assert_error(response, 400, "customerId")


def test_get_transfer_returns_it(client, make_customer):
    created = create_transfer(client, make_customer())

    response = client.get(f"/transfers/{created['id']}")

    assert response.status_code == 200
    assert response.json() == created


def test_get_transfer_unknown_id_is_404(client):
    response = client.get(f"/transfers/{UNKNOWN_ID}")

    assert_error(response, 404, None)


def test_cancel_transfer_then_second_cancel_is_409(client, make_customer):
    created = create_transfer(client, make_customer())
    url = f"/transfers/{created['id']}/cancel"

    first = client.patch(url)
    assert first.status_code == 200
    assert first.json() == {**created, "status": "CANCELLED"}  # money values unchanged

    second = client.patch(url)
    assert_error(second, 409, None)
    # The failed second cancel changed nothing.
    assert client.get(f"/transfers/{created['id']}").json()["status"] == "CANCELLED"


@pytest.mark.parametrize("status", ["PAID", "FAILED"])
def test_cancel_paid_or_failed_transfer_is_409(client, make_customer, status):
    created = create_transfer(client, make_customer())
    set_status(created["id"], status)

    response = client.patch(f"/transfers/{created['id']}/cancel")

    assert_error(response, 409, None)
    # The transfer keeps its status: a settled transfer is never silently cancelled.
    assert client.get(f"/transfers/{created['id']}").json()["status"] == status


def test_cancel_unknown_transfer_is_404(client):
    response = client.patch(f"/transfers/{UNKNOWN_ID}/cancel")

    assert_error(response, 404, None)


def test_list_transfers_newest_first(client, make_customer):
    ids = make_customer()
    created = [create_transfer(client, ids, amount) for amount in ("10.00", "20.00", "30.00")]

    response = client.get(f"/customers/{ids['customer_id']}/transfers")

    assert response.status_code == 200
    assert [t["id"] for t in response.json()] == [t["id"] for t in reversed(created)]


def test_list_transfers_filters_by_status(client, make_customer):
    ids = make_customer()
    first, second, third = [create_transfer(client, ids, a) for a in ("10.00", "20.00", "30.00")]
    client.patch(f"/transfers/{second['id']}/cancel")
    url = f"/customers/{ids['customer_id']}/transfers"

    cancelled = client.get(url, params={"status": "CANCELLED"})
    pending = client.get(url, params={"status": "PENDING"})

    assert [t["id"] for t in cancelled.json()] == [second["id"]]
    assert [t["id"] for t in pending.json()] == [third["id"], first["id"]]


def test_list_transfers_customer_without_transfers_is_empty_list(client, make_customer):
    ids = make_customer()

    response = client.get(f"/customers/{ids['customer_id']}/transfers")

    assert response.status_code == 200
    assert response.json() == []


def test_list_transfers_bad_status_is_400(client, make_customer):
    ids = make_customer()

    response = client.get(f"/customers/{ids['customer_id']}/transfers", params={"status": "DONE"})

    assert_error(response, 400, "status")


def test_list_transfers_unknown_customer_is_404(client):
    response = client.get(f"/customers/{UNKNOWN_ID}/transfers")

    assert_error(response, 404, None)


@pytest.mark.parametrize(
    "method, url, bad_field",
    [
        pytest.param("GET", "/transfers/0", "transfer_id", id="get-transfer"),
        pytest.param("PATCH", "/transfers/0/cancel", "transfer_id", id="cancel-transfer"),
        pytest.param("GET", "/customers/0/transfers", "customer_id", id="list-transfers"),
        pytest.param("GET", "/customers/0/recipients", "customer_id", id="list-recipients"),
    ],
)
def test_path_id_of_zero_is_400(client, method, url, bad_field):
    response = client.request(method, url)

    assert_error(response, 400, bad_field)


def test_list_customers_returns_id_and_name_only(client, make_customer):
    ids = make_customer()

    response = client.get("/customers")

    assert response.status_code == 200
    assert {"id": ids["customer_id"], "name": "Test Customer"} in response.json()
    assert all(set(customer) == {"id", "name"} for customer in response.json())


def test_list_recipients_returns_only_that_customers_recipients(client, make_customer):
    mine = make_customer()
    other = make_customer()

    response = client.get(f"/customers/{mine['customer_id']}/recipients")

    assert response.status_code == 200
    assert response.json() == [{"id": mine["recipient_id"], "name": "Test Recipient"}]
    assert other["recipient_id"] not in [r["id"] for r in response.json()]


def test_list_recipients_unknown_customer_is_404(client):
    response = client.get(f"/customers/{UNKNOWN_ID}/recipients")

    assert_error(response, 404, None)


def test_home_page_is_html_and_hidden_from_docs():
    # Needs no database, so it does not use the `client` fixture.
    web = TestClient(app)

    response = web.get("/")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert "<title>Transfers</title>" in response.text
    assert "/" not in web.get("/openapi.json").json()["paths"]
