from __future__ import annotations

from typing import Any
import numpy as np
import pandas as pd

EPS = 1e-6


def build_feature_dataframe(
    opname_items: list[dict[str, Any]],
    unit_costs: list[dict[str, Any]],
) -> pd.DataFrame:
    """
    Menggabungkan StockOpnameItem dengan rata-rata unitCost serta menghitung
    rupiah_impact, usage_ratio, prev_usage_ratio_med, spike_score, dan significance_score.
    """
    df = pd.DataFrame(opname_items)
    if df.empty:
        return df

    df["ingredientId"] = df["ingredientId"].astype(int)
    df["opnameId"] = df["opnameId"].astype(int)

    if unit_costs:
        harga_df = pd.DataFrame(unit_costs)
        harga_df["ingredientId"] = harga_df["ingredientId"].astype(int)
        harga_bersih = (
            harga_df.groupby("ingredientId", as_index=False)["unitCost"].mean()
        )
        df = df.merge(harga_bersih, on="ingredientId", how="left")
    else:
        df["unitCost"] = np.nan

    # Urutkan per ingredientId dan opnameId agar rolling(3) bebas kebocoran data
    df = df.sort_values(["ingredientId", "opnameId"]).reset_index(drop=True)

    harga_clean = df["unitCost"].fillna(0.0).clip(lower=0.0)
    used_clean = df["usedQty"].fillna(0.0).clip(lower=0.0)
    abs_diff = df["diff"].abs()

    df["rupiah_impact"] = abs_diff * harga_clean
    df["usage_ratio"] = abs_diff / np.maximum(used_clean, EPS)

    df["prev_usage_ratio_med"] = (
        df.groupby("ingredientId")["usage_ratio"]
        .transform(lambda s: s.shift(1).rolling(3, min_periods=1).median())
        .fillna(0.0)
    )
    df["spike_score"] = np.maximum(0.0, df["usage_ratio"] - df["prev_usage_ratio_med"])

    # Skor signifikansi gabungan per opnameId
    log_rupiah = np.log1p(df["rupiah_impact"])
    log_ratio = np.log1p(df["usage_ratio"])
    log_spike = np.log1p(df["spike_score"])

    norm_rupiah = log_rupiah.groupby(df["opnameId"]).transform(
        lambda s: (s - s.min()) / (s.max() - s.min()) if (s.max() - s.min()) > EPS else 0.0
    )
    norm_ratio = log_ratio.groupby(df["opnameId"]).transform(
        lambda s: (s - s.min()) / (s.max() - s.min()) if (s.max() - s.min()) > EPS else 0.0
    )
    norm_spike = log_spike.groupby(df["opnameId"]).transform(
        lambda s: (s - s.min()) / (s.max() - s.min()) if (s.max() - s.min()) > EPS else 0.0
    )

    df["significance_score"] = (
        0.45 * norm_rupiah
        + 0.35 * norm_ratio
        + 0.20 * norm_spike
    )

    return df


def score_robust_z_and_explain(
    df: pd.DataFrame,
    train_max_opname_id: int = 8,
    z_threshold: float = 3.0,
    min_scale: float = 0.05,
    systematic_ratio_threshold: float = 0.04,
) -> pd.DataFrame:
    """
    Mengkalibrasi median & MAD dari periode latih (opnameId <= train_max_opname_id),
    menghitung score_robust_z, mengklasifikasikan anomali_mendadak vs bias_sistematik,
    serta menyusun explanation dan rank_in_opname.
    """
    if df.empty:
        return df

    df = df.copy()
    train_mask = df["opnameId"] <= train_max_opname_id
    # Fallback jika seluruh data berada pada opnameId > train_max_opname_id
    if not train_mask.any():
        train_mask = pd.Series(True, index=df.index)

    med_map = df[train_mask].groupby("ingredientId")["usage_ratio"].median()
    mad_map = (
        df[train_mask]
        .assign(_abs_dev=lambda x: (x["usage_ratio"] - x["ingredientId"].map(med_map)).abs())
        .groupby("ingredientId")["_abs_dev"]
        .median()
    )

    global_med = float(df.loc[train_mask, "usage_ratio"].median())
    global_mad = float((df.loc[train_mask, "usage_ratio"] - global_med).abs().median())

    med_col = df["ingredientId"].map(med_map).fillna(global_med)
    mad_col = df["ingredientId"].map(mad_map).fillna(global_mad)
    scale_col = np.maximum(1.4826 * mad_col, min_scale)

    df["score_robust_z"] = np.maximum(0.0, (df["usage_ratio"] - med_col) / scale_col)
    df["pred_robust_z"] = (df["score_robust_z"] >= z_threshold).astype(int)

    is_mendadak = df["pred_robust_z"] == 1
    is_sistematik = (~is_mendadak) & (df["prev_usage_ratio_med"] >= systematic_ratio_threshold)

    df["anomaly_type"] = np.select(
        [is_mendadak, is_sistematik],
        ["anomali_mendadak", "bias_sistematik"],
        default="normal",
    )
    df["isAnomaly"] = df["anomaly_type"].isin(["anomali_mendadak", "bias_sistematik"])

    arah = np.where(df["diff"] < 0, "kurang", "berlebih")
    pct_now = (df["usage_ratio"] * 100).round(1)
    pct_prev = (df["prev_usage_ratio_med"] * 100).round(1)
    rp_fmt = (
        df["rupiah_impact"]
        .round(0)
        .astype(int)
        .map(lambda x: f"Rp{x:,}".replace(",", "."))
    )

    df["explanation"] = np.select(
        [is_mendadak, is_sistematik],
        [
            "Selisih fisik " + arah + " sebesar " + df["diff"].abs().round(3).astype(str)
            + " (" + pct_now.astype(str) + "% dari pemakaian, ±" + rp_fmt
            + "), melonjak dibanding riwayat (" + pct_prev.astype(str) + "%). Perlu pengecekan hitung fisik & mutasi.",
            "Selisih fisik " + arah + " berulang (" + pct_now.astype(str) + "% vs riwayat " + pct_prev.astype(str)
            + "%, ±" + rp_fmt + "). Mengarah pada kalibrasi takaran resep/BOM.",
        ],
        default="Selisih fisik " + arah + " (" + pct_now.astype(str) + "% dari pemakaian, ±" + rp_fmt + ") dalam batas normal.",
    )

    df = df.sort_values(["opnameId", "significance_score"], ascending=[True, False]).reset_index(drop=True)
    df["rank_in_opname"] = df.groupby("opnameId").cumcount() + 1

    return df