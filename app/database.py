import os
import psycopg
from psycopg.rows import dict_row


def get_ro_connection() -> psycopg.Connection:
    database_url = os.getenv("DATABASE_URL")
    if not database_url:
        raise RuntimeError("DATABASE_URL belum diatur di environment.")
    return psycopg.connect(
        database_url,
        row_factory=dict_row,
        options="-c default_transaction_read_only=on",
    )


def get_rw_connection() -> psycopg.Connection:
    database_url = os.getenv("DATABASE_RW_URL") or os.getenv("DATABASE_URL")
    if not database_url:
        raise RuntimeError("DATABASE_URL belum diatur di environment.")
    return psycopg.connect(
        database_url,
        row_factory=dict_row,
    )