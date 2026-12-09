from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import psycopg
from psycopg.rows import dict_row

from app.config import get_settings


@contextmanager
def get_connection() -> Iterator[psycopg.Connection[dict[str, Any]]]:
    """Open a connection for one request. Rows come back as dicts.

    On success the transaction is committed, on error it is rolled back,
    and the connection is always closed.
    """
    # connect_timeout: fail fast (5 s) if the database is unreachable, so /health can report it.
    with psycopg.connect(
        get_settings().database_url, row_factory=dict_row, connect_timeout=5
    ) as connection:
        yield connection
