from __future__ import annotations

import os
from typing import Any
from app.fs_client import get_fs_client

ENABLE_STOCK_IN_COST = os.getenv("ENABLE_STOCK_IN_COST", "false").lower() == "true"

def _clean_opt_str(val: str | None) -> str | None:
    """Mengubah string 'null'/'None' dari model LLM kecil menjadi None."""
    if not val or val.strip().lower() in {"null", "none", ""}:
        return None
    return val.strip()

def _extract_list(payload: Any) -> list[dict[str, Any]]:
    """Menangani respons JSON FS baik berbentuk list langsung maupun {'data': [...]}."""
    if isinstance(payload, dict) and isinstance(payload.get("data"), list):
        return payload["data"]
    if isinstance(payload, list):
        return payload
    return []


def _to_date_str(val: Any) -> str:
    """Mengambil potongan 'YYYY-MM-DD' dari string tanggal/ISO timestamp."""
    if not val:
        return ""
    return str(val)[:10]


def _get_weighted_unit_costs() -> dict[int, float]:
    """
    Helper internal: menghitung rata-rata tertimbang harga beli (unitCost) per bahan.
    Saat ENABLE_STOCK_IN_COST=false, mengembalikan dict kosong agar HPP fallback ke 0.0.
    """
    if not ENABLE_STOCK_IN_COST:
        return {}

    fs_client = get_fs_client()
    rows = _extract_list(fs_client.get("stock-ins"))

    totals_cost: dict[int, float] = {}
    totals_qty: dict[int, float] = {}

    for row in rows:
        ing_id = row.get("ingredientId")
        unit_cost = row.get("unitCost")
        qty = float(row.get("qty") or 0.0)
        if ing_id is not None and unit_cost is not None and qty > 0:
            ing_id = int(ing_id)
            totals_cost[ing_id] = totals_cost.get(ing_id, 0.0) + (qty * float(unit_cost))
            totals_qty[ing_id] = totals_qty.get(ing_id, 0.0) + qty

    return {
        ing_id: round(totals_cost[ing_id] / totals_qty[ing_id], 2)
        for ing_id in totals_cost
        if totals_qty.get(ing_id, 0.0) > 0
    }


def cek_stok_bahan(nama_bahan: str | None = None) -> dict:
    """Mengecek sisa stok bahan baku saat ini beserta batas stok minimumnya.

    Args:
        nama_bahan: Nama bahan yang ingin dicari (opsional, contoh: 'kopi',
          'susu'). Jika kosong/None, menampilkan seluruh daftar bahan.
    """
    fs_client = get_fs_client()
    rows = _extract_list(fs_client.get("stock"))

    keyword = nama_bahan.strip().lower() if nama_bahan else None
    if keyword:
        rows = [r for r in rows if keyword in str(r.get("name", "")).lower()]

    rows.sort(key=lambda r: str(r.get("name", "")).lower())

    data = []
    for r in rows:
        curr = float(r.get("currentStock") or 0.0)
        min_s = float(r.get("minStock") or 0.0)
        is_low = bool(r.get("isLow")) if "isLow" in r else (curr <= min_s)
        status = "MENIPIS" if is_low else "AMAN"
        data.append({
            "nama_bahan": r.get("name"),
            "stok_saat_ini": curr,
            "stok_minimum": min_s,
            "satuan": r.get("unit"),
            "status": status,
        })

    return {
        "data": data,
        "jumlah_ditemukan": len(data),
        "sumber_data": "API /api/data/stock",
        "tanggal_data_terbaru": None,
    }


def bahan_stok_menipis() -> dict:
    """Mengambil daftar bahan baku yang stoknya sudah menyentuh atau di bawah batas minimum (currentStock <= minStock)."""
    fs_client = get_fs_client()
    rows = _extract_list(fs_client.get("stock"))

    menipis = []
    for r in rows:
        curr = float(r.get("currentStock") or 0.0)
        min_s = float(r.get("minStock") or 0.0)
        is_low = bool(r.get("isLow")) if "isLow" in r else (curr <= min_s)
        if is_low:
            menipis.append({
                "nama_bahan": r.get("name"),
                "stok_saat_ini": curr,
                "stok_minimum": min_s,
                "satuan": r.get("unit"),
                "kekurangan": round(max(0.0, min_s - curr), 2),
                "_selisih": curr - min_s,
            })

    menipis.sort(key=lambda x: x["_selisih"])
    for item in menipis:
        item.pop("_selisih", None)

    return {
        "data": menipis,
        "total_bahan_menipis": len(menipis),
        "sumber_data": "API /api/data/stock",
        "tanggal_data_terbaru": None,
    }


def menu_terlaris(
    tanggal_mulai: str, tanggal_selesai: str, limit: int = 5
) -> dict:
    """Menampilkan daftar menu paling laris berdasarkan jumlah porsi terjual pada rentang tanggal tertentu.

    Args:
        tanggal_mulai: Tanggal awal periode dalam format 'YYYY-MM-DD'.
        tanggal_selesai: Tanggal akhir periode dalam format 'YYYY-MM-DD'.
        limit: Jumlah maksimal menu yang ditampilkan (default 5).
    """
    fs_client = get_fs_client()
    sales_rows = _extract_list(fs_client.get("sales"))

    agg: dict[tuple[Any, str, str], dict[str, Any]] = {}
    latest_ts: str | None = None

    for s in sales_rows:
        created_at = str(s.get("createdAt") or "")
        if created_at and (latest_ts is None or created_at > latest_ts):
            latest_ts = created_at

        tgl = _to_date_str(s.get("date") or s.get("businessDate") or created_at)
        if not (tanggal_mulai <= tgl <= tanggal_selesai):
            continue

        menu_id = s.get("menuId")
        menu_name = str(s.get("menuName") or "")
        category = str(s.get("category") or "")
        qty = float(s.get("qty") or 0.0)
        price = float(s.get("price") or 0.0)
        line_total = float(s.get("lineTotal") if s.get("lineTotal") is not None else (qty * price))

        key = (menu_id, menu_name, category)
        if key not in agg:
            agg[key] = {
                "nama_menu": menu_name,
                "kategori": category,
                "total_porsi": 0.0,
                "total_omzet": 0.0,
            }
        agg[key]["total_porsi"] += qty
        agg[key]["total_omzet"] += line_total

    sorted_rows = sorted(
        agg.values(), key=lambda x: x["total_porsi"], reverse=True
    )[:limit]

    for row in sorted_rows:
        row["total_porsi"] = int(row["total_porsi"]) if row["total_porsi"].is_integer() else round(row["total_porsi"], 2)
        row["total_omzet"] = round(row["total_omzet"], 2)

    return {
        "periode": f"{tanggal_mulai} s.d. {tanggal_selesai}",
        "data": sorted_rows,
        "sumber_data": "API /api/data/sales",
        "tanggal_data_terbaru": latest_ts,
    }


def margin_menu(nama_menu: str | None = None) -> dict:
    """Menghitung harga jual, estimasi HPP (modal bahan dari resep/BOM), margin rupiah, dan persentase margin per menu.

    Args:
        nama_menu: Nama menu spesifik (opsional). Jika kosong/None, menghitung
          seluruh menu aktif.
    """
    fs_client = get_fs_client()
    menus = _extract_list(fs_client.get("menu-catalog"))
    unit_costs = _get_weighted_unit_costs()

    keyword = nama_menu.strip().lower() if nama_menu else None
    if keyword:
        menus = [
            m for m in menus
            if keyword in str(m.get("name", "")).lower()
            or any(keyword in str(alias).lower() for alias in (m.get("aliases") or []))
        ]

    hasil = []
    for m in menus:
        resep = m.get("recipe") or []
        hpp = 0.0
        bahan_tanpa_harga = []

        for item in resep:
            ing_id = item.get("ingredientId")
            cost = unit_costs.get(int(ing_id)) if ing_id is not None else None
            if cost is None:
                bahan_tanpa_harga.append(str(item.get("ingredientName") or f"ID-{ing_id}"))
            else:
                hpp += float(item.get("qty") or 0.0) * cost

        harga_jual = float(m.get("price") or 0.0)
        hpp = round(hpp, 2)
        margin_rp = round(harga_jual - hpp, 2)
        margin_persen = round((margin_rp / harga_jual) * 100, 2) if harga_jual > 0 else 0.0

        entry: dict[str, Any] = {
            "nama_menu": m.get("name"),
            "kategori": m.get("category"),
            "harga_jual": harga_jual,
            "estimasi_hpp": hpp,
            "margin_rupiah": margin_rp,
            "margin_persen": margin_persen,
        }
        if not resep:
            entry["catatan"] = "Resep (BOM) belum diatur untuk menu ini."
        elif bahan_tanpa_harga:
            entry["catatan"] = (
                "HPP belum dapat dihitung penuh karena data harga beli (unitCost) belum tersedia untuk: "
                f"{', '.join(bahan_tanpa_harga)}."
            )

        hasil.append(entry)

    return {
        "data": hasil,
        "sumber_data": "API /api/data/menu-catalog",
        "tanggal_data_terbaru": None,
    }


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
    fs_client = get_fs_client()
    trx_rows = _extract_list(fs_client.get("transactions"))
    sales_rows = _extract_list(fs_client.get("sales"))
    menus = _extract_list(fs_client.get("menu-catalog"))
    unit_costs = _get_weighted_unit_costs()

    # Hitung HPP per menuId langsung dari katalog
    hpp_per_menu_id: dict[int, float] = {}
    for m in menus:
        if m.get("id") is None:
            continue
        hpp = 0.0
        for item in (m.get("recipe") or []):
            ing_id = item.get("ingredientId")
            cost = unit_costs.get(int(ing_id)) if ing_id is not None else None
            if cost is not None:
                hpp += float(item.get("qty") or 0.0) * cost
        hpp_per_menu_id[int(m["id"])] = hpp

    total_omzet = 0.0
    jumlah_transaksi = 0
    latest_ts: str | None = None

    for t in trx_rows:
        created_at = str(t.get("createdAt") or "")
        if created_at and (latest_ts is None or created_at > latest_ts):
            latest_ts = created_at

        tgl = _to_date_str(t.get("date") or t.get("businessDate") or created_at)
        if tanggal_mulai <= tgl <= tanggal_selesai:
            total_omzet += float(t.get("total") or 0.0)
            jumlah_transaksi += 1

    total_hpp = 0.0
    for s in sales_rows:
        tgl = _to_date_str(s.get("date") or s.get("businessDate") or s.get("createdAt"))
        if tanggal_mulai <= tgl <= tanggal_selesai:
            menu_id = int(s["menuId"]) if s.get("menuId") is not None else -1
            qty = float(s.get("qty") or 0.0)
            total_hpp += qty * hpp_per_menu_id.get(menu_id, 0.0)

    total_omzet = round(total_omzet, 2)
    total_hpp = round(total_hpp, 2)
    laba_kotor = round(total_omzet - total_hpp, 2)

    result: dict[str, Any] = {
        "periode": f"{tanggal_mulai} s.d. {tanggal_selesai}",
        "jumlah_transaksi": jumlah_transaksi,
        "total_omzet": total_omzet,
        "estimasi_total_hpp": total_hpp,
        "estimasi_laba_kotor": laba_kotor,
        "sumber_data": "API /api/data/transactions, /api/data/sales, /api/data/menu-catalog",
        "tanggal_data_terbaru": latest_ts,
    }
    if not unit_costs:
        result["catatan"] = (
            "Data harga beli bahan (unitCost) belum tersedia sehingga estimasi_total_hpp bernilai 0 "
            "dan estimasi_laba_kotor masih sama dengan total_omzet."
        )
    return result


def _select_opname_items(
    opname_rows: list[dict[str, Any]], tanggal_opname: str | None
) -> tuple[int | None, str | None, str | None, list[dict[str, Any]]]:
    """Helper internal untuk memilih sesi opname berdasarkan tanggal atau opnameId terbaru."""
    if not opname_rows:
        return None, None, None, []

    if tanggal_opname:
        matching = [
            r for r in opname_rows
            if _to_date_str(r.get("periodStart")) == tanggal_opname
            or _to_date_str(r.get("opnameDate")) == tanggal_opname
        ]
    else:
        matching = opname_rows

    if not matching:
        return None, None, None, []

    # Ambil sesi dengan periodStart terbaru lalu opnameId terbesar
    latest_session = max(
        matching,
        key=lambda r: (_to_date_str(r.get("periodStart")), int(r.get("opnameId") or 0)),
    )
    target_id = int(latest_session["opnameId"])
    period_start = latest_session.get("periodStart")
    opname_date = latest_session.get("opnameDate")

    session_items = [r for r in opname_rows if int(r.get("opnameId") or 0) == target_id]
    return target_id, period_start, opname_date, session_items


def ringkasan_stok_mingguan(tanggal_opname: str | None = None) -> dict:
    """Menampilkan ringkasan hasil stok opname mingguan (jumlah bahan dicek, total selisih, dan jumlah anomali).

    Args:
        tanggal_opname: Tanggal minggu opname dalam format 'YYYY-MM-DD'
          (opsional). Jika kosong, mengambil sesi opname terbaru.
    """
    fs_client = get_fs_client()
    opname_rows = _extract_list(fs_client.get("opnames"))

    target_id, period_start, opname_date, items = _select_opname_items(
        opname_rows, tanggal_opname
    )

    if target_id is None:
        return {
            "pesan": "Data stok opname tidak ditemukan.",
            "sumber_data": "API /api/data/opnames",
            "tanggal_data_terbaru": None,
        }

    total_dicek = len(items)
    jumlah_tekor = sum(1 for r in items if float(r.get("diff") or 0.0) < 0)
    jumlah_berlebih = sum(1 for r in items if float(r.get("diff") or 0.0) > 0)
    jumlah_anomali = sum(1 for r in items if bool(r.get("isAnomaly")))

    return {
        "opname_id": target_id,
        "minggu_opname": period_start,
        "ringkasan": {
            "total_bahan_dicek": total_dicek,
            "jumlah_bahan_tekor": jumlah_tekor,
            "jumlah_bahan_berlebih": jumlah_berlebih,
            "jumlah_anomali": jumlah_anomali,
        },
        "sumber_data": "API /api/data/opnames",
        "tanggal_data_terbaru": opname_date,
    }


def daftar_perlu_dicek(tanggal_opname: str | None = None) -> dict:
    """Mengambil daftar bahan baku yang terdeteksi memiliki anomali selisih stok dan perlu dicek ulang oleh staf/owner.

    Args:
        tanggal_opname: Tanggal minggu opname dalam format 'YYYY-MM-DD'
          (opsional). Jika kosong, mengambil dari opname terbaru.
    """
    fs_client = get_fs_client()
    opname_rows = _extract_list(fs_client.get("opnames"))

    target_id, period_start, opname_date, items = _select_opname_items(
        opname_rows, tanggal_opname
    )

    if target_id is None:
        return {
            "data": [],
            "pesan": "Belum ada data stok opname.",
            "sumber_data": "API /api/data/opnames",
            "tanggal_data_terbaru": None,
        }

    anomali_items = [r for r in items if bool(r.get("isAnomaly"))]
    anomali_items.sort(key=lambda r: abs(float(r.get("diff") or 0.0)), reverse=True)

    data = [
        {
            "nama_bahan": r.get("ingredientName"),
            "satuan": r.get("unit"),
            "stok_sistem": float(r.get("systemQty") or 0.0),
            "stok_fisik": float(r.get("physicalQty") or 0.0),
            "selisih": float(r.get("diff") or 0.0),
            "keterangan": r.get("explanation"),
        }
        for r in anomali_items
    ]

    # Fallback ke /api/data/business-snapshot jika hasil model AI belum tersimpan di opnames
    if not data and tanggal_opname is None:
        snapshot_rows = _extract_list(fs_client.get("business-snapshot"))
        if snapshot_rows:
            return {
                "minggu_opname": period_start,
                "jumlah_perlu_dicek": len(snapshot_rows),
                "data": [
                    {
                        "nama_bahan": s.get("ingredient"),
                        "satuan": s.get("unit"),
                        "selisih": float(s.get("diff") or 0.0),
                        "keterangan": s.get("explanation"),
                    }
                    for s in snapshot_rows
                ],
                "sumber_data": "API /api/data/business-snapshot (fallback)",
                "tanggal_data_terbaru": opname_date,
            }

    return {
        "minggu_opname": period_start,
        "jumlah_perlu_dicek": len(data),
        "data": data,
        "sumber_data": "API /api/data/opnames",
        "tanggal_data_terbaru": opname_date,
    }

ALL_TOOLS = [
    cek_stok_bahan,
    bahan_stok_menipis,
    menu_terlaris,
    margin_menu,
    menu_margin_terendah,
    laba_periode,
    ringkasan_stok_mingguan,
    daftar_perlu_dicek,
]