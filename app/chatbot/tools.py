from datetime import date, datetime
from decimal import Decimal
import psycopg
from app.database import get_ro_connection


def _clean_val(val):
    """Konversi tipe khusus PostgreSQL (datetime, Decimal) agar aman diserialisasi ke JSON."""
    if isinstance(val, (datetime, date)):
        return val.isoformat()
    if isinstance(val, Decimal):
        return float(val)
    return val


def _clean_row(row: dict | None) -> dict | None:
    if row is None:
        return None
    return {k: _clean_val(v) for k, v in row.items()}


def _get_weighted_unit_costs(conn: psycopg.Connection) -> dict[int, float]:
    """Helper internal: menghitung rata-rata tertimbang harga beli (unitCost) per bahan."""
    rows = conn.execute("""
        SELECT "ingredientId",
               SUM("qty" * "unitCost") * 1.0 / NULLIF(SUM("qty"), 0) AS avg_cost
        FROM "StockInItem"
        WHERE "unitCost" IS NOT NULL
        GROUP BY "ingredientId"
    """).fetchall()
    return {row["ingredientId"]: round(float(row["avg_cost"]), 2) for row in rows}


def cek_stok_bahan(nama_bahan: str | None = None) -> dict:
    """Mengecek sisa stok bahan baku saat ini beserta batas stok minimumnya.

    Args:
        nama_bahan: Nama bahan yang ingin dicari (opsional, contoh: 'kopi',
          'susu'). Jika kosong/None, menampilkan seluruh daftar bahan.
    """
    conn = get_ro_connection()
    try:
        if nama_bahan:
            rows = conn.execute(
                """
                SELECT "name", "baseUnit", "currentStock", "minStock", "updatedAt"
                FROM "Ingredient"
                WHERE "name" ILIKE %s
                ORDER BY "name" ASC
                """,
                (f"%{nama_bahan.strip()}%",),
            ).fetchall()
        else:
            rows = conn.execute("""
                SELECT "name", "baseUnit", "currentStock", "minStock", "updatedAt"
                FROM "Ingredient"
                ORDER BY "name" ASC
            """).fetchall()

        latest = conn.execute(
            'SELECT MAX("updatedAt") AS ts FROM "Ingredient"'
        ).fetchone()["ts"]

        data = []
        for r in rows:
            status = "MENIPIS" if r["currentStock"] <= r["minStock"] else "AMAN"
            data.append({
                "nama_bahan": r["name"],
                "stok_saat_ini": _clean_val(r["currentStock"]),
                "stok_minimum": _clean_val(r["minStock"]),
                "satuan": r["baseUnit"],
                "status": status,
            })

        return {
            "data": data,
            "jumlah_ditemukan": len(data),
            "sumber_data": "Tabel Ingredient",
            "tanggal_data_terbaru": _clean_val(latest),
        }
    finally:
        conn.close()


def bahan_stok_menipis() -> dict:
    """Mengambil daftar bahan baku yang stoknya sudah menyentuh atau di bawah batas minimum (currentStock <= minStock)."""
    conn = get_ro_connection()
    try:
        rows = conn.execute("""
            SELECT "name", "baseUnit", "currentStock", "minStock", "updatedAt"
            FROM "Ingredient"
            WHERE "currentStock" <= "minStock"
            ORDER BY ("currentStock" - "minStock") ASC
        """).fetchall()

        latest = conn.execute(
            'SELECT MAX("updatedAt") AS ts FROM "Ingredient"'
        ).fetchone()["ts"]

        data = [
            {
                "nama_bahan": r["name"],
                "stok_saat_ini": _clean_val(r["currentStock"]),
                "stok_minimum": _clean_val(r["minStock"]),
                "satuan": r["baseUnit"],
                "kekurangan": round(max(0.0, float(r["minStock"] - r["currentStock"])), 2),
            }
            for r in rows
        ]

        return {
            "data": data,
            "total_bahan_menipis": len(data),
            "sumber_data": "Tabel Ingredient",
            "tanggal_data_terbaru": _clean_val(latest),
        }
    finally:
        conn.close()


def menu_terlaris(
    tanggal_mulai: str, tanggal_selesai: str, limit: int = 5
) -> dict:
    """Menampilkan daftar menu paling laris berdasarkan jumlah porsi terjual pada rentang tanggal tertentu.

    Args:
        tanggal_mulai: Tanggal awal periode dalam format 'YYYY-MM-DD'.
        tanggal_selesai: Tanggal akhir periode dalam format 'YYYY-MM-DD'.
        limit: Jumlah maksimal menu yang ditampilkan (default 5).
    """
    conn = get_ro_connection()
    try:
        rows = conn.execute(
            """
            SELECT m."name" AS nama_menu,
                   m."category" AS kategori,
                   SUM(si."qty") AS total_porsi,
                   SUM(si."qty" * m."price") AS total_omzet
            FROM "SaleItem" si
            JOIN "Sale" s ON si."saleId" = s."id"
            JOIN "Menu" m ON si."menuId" = m."id"
            WHERE s."createdAt"::date BETWEEN %s::date AND %s::date
            GROUP BY m."id", m."name", m."category"
            ORDER BY total_porsi DESC
            LIMIT %s
            """,
            (tanggal_mulai, tanggal_selesai, limit),
        ).fetchall()

        latest = conn.execute(
            'SELECT MAX("createdAt") AS ts FROM "Sale"'
        ).fetchone()["ts"]

        return {
            "periode": f"{tanggal_mulai} s.d. {tanggal_selesai}",
            "data": [_clean_row(r) for r in rows],
            "sumber_data": "Tabel Sale, SaleItem, Menu",
            "tanggal_data_terbaru": _clean_val(latest),
        }
    finally:
        conn.close()


def margin_menu(nama_menu: str | None = None) -> dict:
    """Menghitung harga jual, estimasi HPP (modal bahan dari resep/BOM), margin rupiah, dan persentase margin per menu.

    Args:
        nama_menu: Nama menu spesifik (opsional). Jika kosong/None, menghitung
          seluruh menu aktif.
    """
    conn = get_ro_connection()
    try:
        unit_costs = _get_weighted_unit_costs(conn)

        if nama_menu:
            menus = conn.execute(
                'SELECT "id", "name", "price", "category" FROM "Menu" WHERE "name" ILIKE %s',
                (f"%{nama_menu.strip()}%",),
            ).fetchall()
        else:
            menus = conn.execute(
                'SELECT "id", "name", "price", "category" FROM "Menu" WHERE "isActive" = TRUE'
            ).fetchall()

        hasil = []
        for m in menus:
            resep = conn.execute(
                """
                SELECT ri."ingredientId", ri."qty", i."name" AS ing_name
                FROM "RecipeItem" ri
                JOIN "Ingredient" i ON ri."ingredientId" = i."id"
                WHERE ri."menuId" = %s
                """,
                (m["id"],),
            ).fetchall()

            hpp = 0.0
            bahan_tanpa_harga = []
            for item in resep:
                cost = unit_costs.get(item["ingredientId"])
                if cost is None:
                    bahan_tanpa_harga.append(item["ing_name"])
                else:
                    hpp += float(item["qty"]) * cost

            harga_jual = float(m["price"])
            hpp = round(hpp, 2)
            margin_rp = round(harga_jual - hpp, 2)
            margin_persen = (
                round((margin_rp / harga_jual) * 100, 2) if harga_jual > 0 else 0.0
            )

            entry = {
                "nama_menu": m["name"],
                "kategori": m["category"],
                "harga_jual": harga_jual,
                "estimasi_hpp": hpp,
                "margin_rupiah": margin_rp,
                "margin_persen": margin_persen,
            }
            if not resep:
                entry["catatan"] = "Resep (BOM) belum diatur untuk menu ini."
            elif bahan_tanpa_harga:
                entry["catatan"] = (
                    "HPP belum lengkap karena harga beli belum tercatat untuk:"
                    f" {', '.join(bahan_tanpa_harga)}."
                )

            hasil.append(entry)

        latest = conn.execute(
            'SELECT MAX("updatedAt") AS ts FROM "Menu"'
        ).fetchone()["ts"]

        return {
            "data": hasil,
            "sumber_data": "Tabel Menu, RecipeItem, Ingredient, StockInItem",
            "tanggal_data_terbaru": _clean_val(latest),
        }
    finally:
        conn.close()


def menu_margin_terendah(limit: int = 5) -> dict:
    """Menampilkan daftar menu aktif dengan persentase margin keuntungan paling rendah.

    Args:
        limit: Jumlah menu yang ingin ditampilkan (default 5).
    """
    semua_margin = margin_menu(nama_menu=None)
    sorted_data = sorted(
        semua_margin["data"], key=lambda x: x["margin_persen"]
    )[:limit]
    return {
        "data": sorted_data,
        "sumber_data": semua_margin["sumber_data"],
        "tanggal_data_terbaru": semua_margin["tanggal_data_terbaru"],
    }


def laba_periode(tanggal_mulai: str, tanggal_selesai: str) -> dict:
    """Menghitung total pendapatan (omzet), estimasi total modal (HPP), dan laba kotor pada rentang tanggal tertentu.

    Args:
        tanggal_mulai: Tanggal awal periode dalam format 'YYYY-MM-DD'.
        tanggal_selesai: Tanggal akhir periode dalam format 'YYYY-MM-DD'.
    """
    conn = get_ro_connection()
    try:
        omzet_row = conn.execute(
            """
            SELECT COALESCE(SUM("total"), 0) AS total_omzet, COUNT("id") AS jumlah_transaksi
            FROM "Sale"
            WHERE "createdAt"::date BETWEEN %s::date AND %s::date
            """,
            (tanggal_mulai, tanggal_selesai),
        ).fetchone()

        hpp_per_menu = {}
        for m in margin_menu()["data"]:
            row_id = conn.execute(
                'SELECT "id" FROM "Menu" WHERE "name" = %s', (m["nama_menu"],)
            ).fetchone()
            if row_id:
                hpp_per_menu[row_id["id"]] = m["estimasi_hpp"]

        sold_items = conn.execute(
            """
            SELECT si."menuId", SUM(si."qty") AS total_qty
            FROM "SaleItem" si
            JOIN "Sale" s ON si."saleId" = s."id"
            WHERE s."createdAt"::date BETWEEN %s::date AND %s::date
            GROUP BY si."menuId"
            """,
            (tanggal_mulai, tanggal_selesai),
        ).fetchall()

        total_hpp = sum(
            float(row["total_qty"]) * hpp_per_menu.get(row["menuId"], 0.0)
            for row in sold_items
        )
        total_omzet = float(omzet_row["total_omzet"])
        laba_kotor = round(total_omzet - total_hpp, 2)

        latest = conn.execute(
            'SELECT MAX("createdAt") AS ts FROM "Sale"'
        ).fetchone()["ts"]

        return {
            "periode": f"{tanggal_mulai} s.d. {tanggal_selesai}",
            "jumlah_transaksi": omzet_row["jumlah_transaksi"],
            "total_omzet": total_omzet,
            "estimasi_total_hpp": round(total_hpp, 2),
            "estimasi_laba_kotor": laba_kotor,
            "sumber_data": "Tabel Sale, SaleItem, Menu, RecipeItem, StockInItem",
            "tanggal_data_terbaru": _clean_val(latest),
        }
    finally:
        conn.close()


def ringkasan_stok_mingguan(tanggal_opname: str | None = None) -> dict:
    """Menampilkan ringkasan hasil stok opname mingguan (jumlah bahan dicek, total selisih, dan jumlah anomali).

    Args:
        tanggal_opname: Tanggal minggu opname dalam format 'YYYY-MM-DD'
          (opsional). Jika kosong, mengambil sesi opname terbaru.
    """
    conn = get_ro_connection()
    try:
        if tanggal_opname:
            opname = conn.execute(
                'SELECT "id", "periodStart", "createdAt" FROM "StockOpname" WHERE'
                ' "periodStart"::date = %s::date ORDER BY "id" DESC LIMIT 1',
                (tanggal_opname,),
            ).fetchone()
        else:
            opname = conn.execute(
                'SELECT "id", "periodStart", "createdAt" FROM "StockOpname" ORDER BY'
                ' "periodStart" DESC, "id" DESC LIMIT 1'
            ).fetchone()

        if not opname:
            return {
                "pesan": "Data stok opname tidak ditemukan.",
                "sumber_data": "Tabel StockOpname",
                "tanggal_data_terbaru": None,
            }

        agg = conn.execute(
            """
            SELECT COUNT("id") AS total_bahan_dicek,
                   COALESCE(SUM(CASE WHEN "diff" < 0 THEN 1 ELSE 0 END), 0) AS jumlah_bahan_tekor,
                   COALESCE(SUM(CASE WHEN "diff" > 0 THEN 1 ELSE 0 END), 0) AS jumlah_bahan_berlebih,
                   COALESCE(SUM(CASE WHEN "isAnomaly" = TRUE THEN 1 ELSE 0 END), 0) AS jumlah_anomali
            FROM "StockOpnameItem"
            WHERE "opnameId" = %s
            """,
            (opname["id"],),
        ).fetchone()

        return {
            "opname_id": opname["id"],
            "minggu_opname": _clean_val(opname["periodStart"]),
            "ringkasan": _clean_row(agg),
            "sumber_data": "Tabel StockOpname, StockOpnameItem",
            "tanggal_data_terbaru": _clean_val(opname["createdAt"]),
        }
    finally:
        conn.close()


def daftar_perlu_dicek(tanggal_opname: str | None = None) -> dict:
    """Mengambil daftar bahan baku yang terdeteksi memiliki anomali selisih stok dan perlu dicek ulang oleh staf/owner.

    Args:
        tanggal_opname: Tanggal minggu opname dalam format 'YYYY-MM-DD'
          (opsional). Jika kosong, mengambil dari opname terbaru.
    """
    conn = get_ro_connection()
    try:
        if tanggal_opname:
            opname = conn.execute(
                'SELECT "id", "periodStart", "createdAt" FROM "StockOpname" WHERE'
                ' "periodStart"::date = %s::date ORDER BY "id" DESC LIMIT 1',
                (tanggal_opname,),
            ).fetchone()
        else:
            opname = conn.execute(
                'SELECT "id", "periodStart", "createdAt" FROM "StockOpname" ORDER BY'
                ' "periodStart" DESC, "id" DESC LIMIT 1'
            ).fetchone()

        if not opname:
            return {
                "data": [],
                "pesan": "Belum ada data stok opname.",
                "sumber_data": "Tabel StockOpname, StockOpnameItem",
                "tanggal_data_terbaru": None,
            }

        rows = conn.execute(
            """
            SELECT i."name" AS nama_bahan,
                   i."baseUnit" AS satuan,
                   soi."systemQty" AS stok_sistem,
                   soi."physicalQty" AS stok_fisik,
                   soi."diff" AS selisih,
                   soi."explanation" AS keterangan
            FROM "StockOpnameItem" soi
            JOIN "Ingredient" i ON soi."ingredientId" = i."id"
            WHERE soi."opnameId" = %s AND soi."isAnomaly" = TRUE
            ORDER BY ABS(soi."diff") DESC
            """,
            (opname["id"],),
        ).fetchall()

        return {
            "minggu_opname": _clean_val(opname["periodStart"]),
            "jumlah_perlu_dicek": len(rows),
            "data": [_clean_row(r) for r in rows],
            "sumber_data": "Tabel StockOpname, StockOpnameItem, Ingredient",
            "tanggal_data_terbaru": _clean_val(opname["createdAt"]),
        }
    finally:
        conn.close()