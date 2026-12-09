from decimal import Decimal
from typing import Any

import psycopg

from app.fees import calculate_fee

Connection = psycopg.Connection[dict[str, Any]]
Row = dict[str, Any]

STATUSES = ("PENDING", "PAID", "FAILED", "CANCELLED")


class NotFound(Exception):
    """The thing asked for does not exist (route maps this to 404)."""


class Conflict(Exception):
    """The thing exists but is in the wrong state (route maps this to 409)."""


class ValidationFailed(Exception):
    """Input is invalid (route maps this to 400). `field` names the bad input."""

    def __init__(self, message: str, field: str) -> None:
        super().__init__(message)
        self.field = field


def create_transfer(conn: Connection, customer_id: int, recipient_id: int, amount: Decimal) -> Row:
    """Save a new PENDING transfer and return it."""
    customer = conn.execute("SELECT id FROM customers WHERE id = %s", (customer_id,)).fetchone()
    if customer is None:
        raise ValidationFailed("Customer does not exist", "customerId")

    # Same message whether the recipient is missing or belongs to someone else,
    # so the API does not reveal other customers' recipients.
    recipient = conn.execute(
        "SELECT id FROM recipients WHERE id = %s AND customer_id = %s",
        (recipient_id, customer_id),
    ).fetchone()
    if recipient is None:
        raise ValidationFailed("Recipient not found for this customer", "recipientId")

    fee = calculate_fee(amount)
    total = amount + fee
    row = conn.execute(
        "INSERT INTO transfers (customer_id, recipient_id, amount, fee, total, status) "
        "VALUES (%s, %s, %s, %s, %s, 'PENDING') RETURNING *",
        (customer_id, recipient_id, amount, fee, total),
    ).fetchone()
    assert row is not None  # INSERT ... RETURNING always gives one row
    return row


def get_transfer(conn: Connection, transfer_id: int) -> Row | None:
    """Return one transfer, or None if it does not exist."""
    return conn.execute("SELECT * FROM transfers WHERE id = %s", (transfer_id,)).fetchone()


def cancel_transfer(conn: Connection, transfer_id: int) -> Row:
    """Cancel a PENDING transfer and return it.

    Race-safe because the check and the change are ONE statement. Postgres locks the row
    while updating it, so if two cancels (or a cancel and a payment) arrive together, only
    one sees status = 'PENDING' and wins; the other updates 0 rows. Reading the status first
    and updating afterwards would leave a gap where both could succeed.
    """
    row = conn.execute(
        "UPDATE transfers SET status = 'CANCELLED' "
        "WHERE id = %s AND status = 'PENDING' RETURNING *",
        (transfer_id,),
    ).fetchone()
    if row is not None:
        return row

    # Nothing was updated: either the transfer does not exist, or it is not PENDING.
    if get_transfer(conn, transfer_id) is None:
        raise NotFound("Transfer not found")
    raise Conflict("Only PENDING transfers can be cancelled")


def list_customers(conn: Connection) -> list[Row]:
    """Return every customer (id and name only), in name order."""
    return conn.execute("SELECT id, name FROM customers ORDER BY name, id").fetchall()


def list_recipients(conn: Connection, customer_id: int) -> list[Row]:
    """Return one customer's saved recipients (id and name only), in name order."""
    customer = conn.execute("SELECT id FROM customers WHERE id = %s", (customer_id,)).fetchone()
    if customer is None:
        raise NotFound("Customer not found")
    return conn.execute(
        "SELECT id, name FROM recipients WHERE customer_id = %s ORDER BY name, id",
        (customer_id,),
    ).fetchall()


def list_customer_transfers(
    conn: Connection, customer_id: int, status: str | None = None
) -> list[Row]:
    """Return a customer's transfers, newest first, optionally only one status."""
    if status is not None and status not in STATUSES:
        raise ValidationFailed(f"Status must be one of: {', '.join(STATUSES)}", "status")

    customer = conn.execute("SELECT id FROM customers WHERE id = %s", (customer_id,)).fetchone()
    if customer is None:
        raise NotFound("Customer not found")  # an empty list below means "no transfers"

    # One fixed SQL text for both cases: when status is NULL the filter is switched off.
    # id DESC breaks ties so transfers created at the same instant keep a stable order.
    return conn.execute(
        "SELECT * FROM transfers "
        "WHERE customer_id = %s AND (%s::text IS NULL OR status = %s) "
        "ORDER BY created_at DESC, id DESC",
        (customer_id, status, status),
    ).fetchall()
