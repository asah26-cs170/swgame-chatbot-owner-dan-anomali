from __future__ import annotations

from typing import Any

from app.anomaly.detector import build_feature_dataframe, score_robust_z_and_explain
from app.anomaly.repository import (
    fetch_average_unit_costs,
    fetch_opname_items,
    update_opname_anomalies,
)


def detect_opname_anomalies(
    target_opname_id: int | None = None,
    train_max_opname_id: int = 8,
    z_threshold: float = 3.0,                 # Diturunkan dari 3.5
    systematic_ratio_threshold: float = 0.04, # Diturunkan dari 0.06
    save_to_db: bool = True,
) -> list[dict[str, Any]]:
    opname_items = fetch_opname_items(max_opname_id=target_opname_id)
    if not opname_items:
        return []

    unit_costs = fetch_average_unit_costs()
    feat_df = build_feature_dataframe(opname_items, unit_costs)
    scored_df = score_robust_z_and_explain(
        feat_df,
        train_max_opname_id=train_max_opname_id,
        z_threshold=z_threshold,
        systematic_ratio_threshold=systematic_ratio_threshold,
    )

    if target_opname_id is not None:
        result_df = scored_df[scored_df["opnameId"] == target_opname_id].copy()
    else:
        result_df = scored_df

    records = result_df.to_dict(orient="records")

    if save_to_db and records:
        update_opname_anomalies(records)

    return records