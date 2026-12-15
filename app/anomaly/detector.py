from __future__ import annotations

from typing import Any
import numpy as np
import pandas as pd

from app.fs_client import FSClientError, get_fs_client


def _extract_list(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, dict) and isinstance(payload.get("data"), list):
        return payload["data"]
    if isinstance(payload, list):
        return payload
    return []


def _build_historical_baselines(
    min_history_sessions: int = 3,
    exclude_latest_opname: bool = True,
) -> tuple[dict[int, float], dict[int, float], np.ndarray]:
    """
    Mengkalibrasi baseline Median dan MAD dari riwayat /api/data/opnames.
    Jika /api/data/opnames belum memiliki cukup variasi (misal usedQty semua 0),
    menggunakan /api/data/ingredient-usage sebagai referensi variasi pemakaian harian.
    """
    fs_client = get_fs_client()
    med_map: dict[int, float] = {}
    mad_map: dict[int, float] = {}
    ref_ratios: list[float] = []

    # 1. Coba tarik riwayat dari /api/data/opnames
    try:
        opname_rows = _extract_list(fs_client.get("opnames"))
    except (FSClientError, ValueError):
        opname_rows = []

    if opname_rows:
        hist_df = pd.DataFrame(opname_rows)
        for col in ["opnameId", "ingredientId", "diff", "usedQty", "systemQty", "physicalQty"]:
            hist_df[col] = pd.to_numeric(hist_df.get(col, 0.0), errors="coerce").fillna(0.0)

        hist_df["opnameId"] = hist_df["opnameId"].astype(int)
        hist_df["ingredientId"] = hist_df["ingredientId"].astype(int)

        p_start = pd.to_datetime(hist_df.get("periodStart"), errors="coerce")
        p_end = pd.to_datetime(hist_df.get("periodEnd"), errors="coerce")
        period_days = (p_end - p_start).dt.days.fillna(30).clip(lower=1).to_numpy(dtype=float)

        unique_opnames = sorted(hist_df["opnameId"].unique())
        if exclude_latest_opname and len(unique_opnames) > 1:
            latest_id = unique_opnames[-1]
            mask = hist_df["opnameId"] < latest_id
            train_df = hist_df[mask].copy()
            period_days = period_days[mask.to_numpy()]
        else:
            train_df = hist_df.copy()

        # Gunakan daily usage jika usedQty > 0; jika usedQty == 0, gunakan skala stok sistem/fisik
        used_abs = train_df["usedQty"].abs().to_numpy(dtype=float)
        sys_abs = train_df["systemQty"].abs().to_numpy(dtype=float)
        phys_abs = train_df["physicalQty"].abs().to_numpy(dtype=float)
        est_daily = used_abs / period_days
        fallback_denom = np.maximum.reduce([sys_abs, phys_abs, np.ones(len(train_df))])
        denom = np.where(est_daily > 0, est_daily, fallback_denom)

        train_df["ratio"] = train_df["diff"].abs().to_numpy(dtype=float) / denom

        counts = train_df.groupby("ingredientId")["ratio"].count()
        valid_ings = counts[counts >= min_history_sessions].index

        if len(valid_ings) > 0:
            valid_df = train_df[train_df["ingredientId"].isin(valid_ings)]
            med_series = valid_df.groupby("ingredientId")["ratio"].median()
            mad_series = (
                valid_df.assign(_dev=lambda d: (d["ratio"] - d["ingredientId"].map(med_series)).abs())
                .groupby("ingredientId")["_dev"]
                .median()
            )
            med_map = {int(k): float(v) for k, v in med_series.items()}
            mad_map = {int(k): float(v) for k, v in mad_series.items()}

        # Hanya masukkan ke referensi global jika ada variasi sehat (tidak semua 0 atau semua >= 1.0)
        valid_global = train_df[train_df["usedQty"] > 0]["ratio"].to_numpy(dtype=float)
        if len(valid_global) > 0:
            ref_ratios.extend(valid_global.tolist())

    # 2. Jika referensi global dari opnames kosong (seperti saat opnameId=13 semua usedQty=0),
    # hitung variasi deviasi relatif harian dari /api/data/ingredient-usage
    if len(ref_ratios) < 5:
        try:
            usage_rows = _extract_list(fs_client.get("ingredient-usage"))
        except (FSClientError, ValueError):
            usage_rows = []

        if usage_rows:
            u_df = pd.DataFrame(usage_rows)
            u_df["usedQty"] = pd.to_numeric(u_df.get("usedQty", 0.0), errors="coerce").fillna(0.0)
            u_df = u_df[u_df["usedQty"] > 0]
            if not u_df.empty and "ingredientId" in u_df.columns:
                ing_med = u_df.groupby("ingredientId")["usedQty"].transform("median")
                rel_dev = (u_df["usedQty"] - ing_med).abs() / np.maximum(ing_med, 1.0)
                ref_ratios.extend(rel_dev.to_numpy(dtype=float).tolist())

    return med_map, mad_map, np.array(ref_ratios, dtype=float)


def evaluate_opname_items(
    items: list[dict[str, Any]],
    z_threshold: float = 3.0,
    min_scale: float = 0.05,
    min_history_sessions: int = 3,
) -> list[dict[str, Any]]:
    """
    Mengevaluasi daftar item opname menggunakan murni Robust Z-Score pada metrik
    rasio selisih terhadap pemakaian harian (days_equivalent = abs_diff / avgDailyUsage).
    """
    if not items:
        return []

    df = pd.DataFrame(items).copy()

    for col in ["systemQty", "physicalQty", "diff", "avgDailyUsage", "historyDays", "rejectQty"]:
        df[col] = pd.to_numeric(df.get(col, 0.0), errors="coerce").fillna(0.0)

    df["ingredientId"] = df["ingredientId"].astype(int)
    df["name"] = df.get("name", "").fillna("").astype(str)
    df["unit"] = df.get("unit", "").fillna("").astype(str).str.lower()

    abs_diff = df["diff"].abs()
    avg_usage = df["avgDailyUsage"].clip(lower=0.0)
    sys_abs = df["systemQty"].abs()
    phys_abs = df["physicalQty"].abs()

    # Gunakan avgDailyUsage sebagai penyebut utama agar konsisten dengan kalibrasi harian;
    # fallback ke skala stok hanya jika bahan belum punya pemakaian harian sama sekali.
    fallback_stock = np.maximum.reduce([sys_abs, phys_abs, np.ones(len(df))])
    denom = np.where(avg_usage > 0, avg_usage, fallback_stock)

    df["metric_ratio"] = abs_diff / denom
    df["days_equivalent"] = np.where(avg_usage > 0, abs_diff / avg_usage, np.nan)

    # 1. Ambil kalibrasi historis per bahan dari /api/data/opnames
    med_map, mad_map, hist_ratios = _build_historical_baselines(
        min_history_sessions=min_history_sessions,
        exclude_latest_opname=True,
    )

    # 2. Siapkan fallback baseline global jika bahan belum punya cukup riwayat sesi
    current_ratios = df["metric_ratio"].to_numpy(dtype=float)
    if len(current_ratios) >= 3:
        fallback_pop = current_ratios
    elif len(hist_ratios) > 0:
        fallback_pop = np.concatenate([current_ratios, hist_ratios])
    else:
        fallback_pop = current_ratios

    global_med = float(np.median(fallback_pop))
    global_mad = float(np.median(np.abs(fallback_pop - global_med)))

    med_col = df["ingredientId"].map(med_map).fillna(global_med)
    mad_col = df["ingredientId"].map(mad_map).fillna(global_mad)
    scale_col = np.maximum(1.4826 * mad_col, min_scale)

    # 3. Hitung murni Robust Z-Score
    df["z_score"] = np.maximum(0.0, (df["metric_ratio"] - med_col) / scale_col)
    df["isAnomaly"] = (abs_diff > 0) & (df["z_score"] >= z_threshold)

    raw_score = np.where(
        abs_diff == 0,
        0.0,
        df["z_score"] / (df["z_score"] + z_threshold),
    )
    df["score"] = np.round(np.clip(raw_score, 0.0, 1.0), 2)

    results: list[dict[str, Any]] = []
    for row in df.itertuples(index=False):
        diff_val = float(row.diff)
        abs_d = abs(diff_val)
        diff_str = f"{int(abs_d)}" if abs_d.is_integer() else f"{round(abs_d, 2)}"
        unit_str = f" {row.unit}" if row.unit else ""
        arah = "kurang" if diff_val < 0 else "berlebih"
        z_val = round(float(row.z_score), 2)
        basis_cal = "riwayat bahan" if int(row.ingredientId) in med_map else "distribusi sesi"

        if abs_d == 0:
            exp = "Stok fisik sesuai dengan stok sistem."
        elif row.isAnomaly:
            if not np.isnan(row.days_equivalent) and row.avgDailyUsage > 0:
                exp = (
                    f"Selisih {diff_str}{unit_str} ({arah}, setara {row.days_equivalent:.1f} hari pemakaian) "
                    f"terdeteksi anomali terhadap {basis_cal} (Robust Z-Score {z_val})."
                )
            else:
                pct = round(float(row.metric_ratio) * 100, 1)
                exp = (
                    f"Selisih {diff_str}{unit_str} ({arah}, {pct}% dari stok) "
                    f"terdeteksi anomali terhadap {basis_cal} (Robust Z-Score {z_val})."
                )
            if row.rejectQty > 0:
                rej_str = (
                    f"{int(row.rejectQty)}"
                    if float(row.rejectQty).is_integer()
                    else f"{round(float(row.rejectQty), 2)}"
                )
                exp += f" Tercatat reject {rej_str}{unit_str}."
        else:
            exp = f"Selisih {diff_str}{unit_str} ({arah}) dalam batas normal (Robust Z-Score {z_val})."

        results.append(
            {
                "ingredientId": int(row.ingredientId),
                "isAnomaly": bool(row.isAnomaly),
                "score": float(row.score),
                "explanation": exp,
            }
        )

    return results