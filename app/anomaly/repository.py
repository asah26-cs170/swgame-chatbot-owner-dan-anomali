from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any

from app.database import get_ro_connection, get_rw_connection


def _to_native(val: Any) -> Any:
    """Konversi Decimal dan datetime/date dari Psycopg agar aman diproses Pandas/JSON."""
    if isinstance(val, Decimal):
        return float(val)
    if isinstance(val, (datetime, date)):
        return val.isoformat()
    return val


def fetch_opname_items(max_opname_id: int | None = None) -> list[dict[str, Any]]:
    """
    Mengambil data StockOpnameItem dari Neon PostgreSQL (read-only).
    Jika max_opname_id diisi, hanya mengambil data hingga periode tersebut
    agar tidak ada kebocoran data dari periode masa depan.
    """
    query = """
        SELECT
            "id",
            "opnameId",
            "ingredientId",
            "grossQty",
            "usedQty",
            "systemQty",
            "physicalQty",
            "diff",
            "isAnomaly",
            "explanation",
            "adjustedAt"
        FROM "StockOpnameItem"
        WHERE (%s::int IS NULL OR "opnameId" <= %s)
        ORDER BY "ingredientId" ASC, "opnameId" ASC;
    """

    with get_ro_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(query, (max_opname_id, max_opname_id))
            rows = cur.fetchall()

    return [{k: _to_native(v) for k, v in dict(r).items()} for r in rows]


def fetch_average_unit_costs() -> list[dict[str, Any]]:
    """
    Menghitung rata-rata unitCost per ingredientId dari tabel StockInItem
    (ekuivalen dengan file_harga.groupby('ingredientId')['unitCost'].mean()).
    """
    query = """
        SELECT
            "ingredientId",
            AVG("unitCost") AS "unitCost"
        FROM "StockInItem"
        WHERE "unitCost" IS NOT NULL
        GROUP BY "ingredientId";
    """

    with get_ro_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(query)
            rows = cur.fetchall()

    return [{k: _to_native(v) for k, v in dict(r).items()} for r in rows]


def update_opname_anomalies(records: list[dict[str, Any]]) -> int:
    """
    Memperbarui kolom isAnomaly dan explanation pada StockOpnameItem
    menggunakan koneksi read-write agar langsung terbaca oleh tools.py chatbot.
    """
    if not records:
        return 0

    query = """
        UPDATE "StockOpnameItem"
        SET
            "isAnomaly" = %s,
            "explanation" = %s
        WHERE "id" = %s;
    """

    params = [
        (bool(row["isAnomaly"]), str(row["explanation"]), int(row["id"]))
        for row in records
    ]

    with get_rw_connection() as conn:
        with conn.cursor() as cur:
            cur.executemany(query, params)
        conn.commit()

    return len(params)