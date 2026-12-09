import os
from collections.abc import Callable, Iterator
from typing import TYPE_CHECKING

import psycopg
import pytest
from dotenv import load_dotenv

if TYPE_CHECKING:
    # Only for type hints: this block is skipped at runtime (see the lazy import in `client`).
    from fastapi.testclient import TestClient

# Reads DATABASE_URL from .env. A real environment variable (for example in CI) wins over the file.
load_dotenv()


@pytest.fixture(scope="session")
def client() -> Iterator["TestClient"]:
    """A test client for the API. Skips the test if the database cannot be reached."""
    database_url = os.environ.get("DATABASE_URL")
    if not database_url:
        pytest.skip("DATABASE_URL is not set: copy .env.example to .env. API tests skipped.")
    try:
        with psycopg.connect(database_url, connect_timeout=3):
            pass
    except psycopg.Error as error:
        reason = str(error).splitlines()[0]
        pytest.skip(f"Database not reachable ({reason}). Run: docker compose up -d db")

    # Imported here, not at the top, so the fee tests still run if the API cannot be imported.
    from fastapi.testclient import TestClient

    from app.main import app

    yield TestClient(app)


@pytest.fixture
def make_customer(client: "TestClient") -> Iterator[Callable[[], dict[str, int]]]:
    """Returns a function that creates a customer with one recipient, and deletes them after."""
    from app.db import get_connection

    customer_ids: list[int] = []

    def make() -> dict[str, int]:
        with get_connection() as conn:
            customer = conn.execute(
                "INSERT INTO customers (name) VALUES (%s) RETURNING id", ("Test Customer",)
            ).fetchone()
            assert customer is not None
            recipient = conn.execute(
                "INSERT INTO recipients (customer_id, name) VALUES (%s, %s) RETURNING id",
                (customer["id"], "Test Recipient"),
            ).fetchone()
            assert recipient is not None
        customer_ids.append(customer["id"])
        return {"customer_id": customer["id"], "recipient_id": recipient["id"]}

    yield make

    # Clean up in foreign-key order so test data never shows up in the seed-data queries.
    with get_connection() as conn:
        for customer_id in customer_ids:
            conn.execute("DELETE FROM transfers WHERE customer_id = %s", (customer_id,))
            conn.execute("DELETE FROM recipients WHERE customer_id = %s", (customer_id,))
            conn.execute("DELETE FROM customers WHERE id = %s", (customer_id,))
