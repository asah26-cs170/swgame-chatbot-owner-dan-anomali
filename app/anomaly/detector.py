import os
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List

import joblib

# Default path: <root_project>/models/robust_zscore_opname.joblib
DEFAULT_MODEL_PATH = (
    Path(__file__).resolve().parents[2] / "models" / "robust_zscore_opname.joblib"
)


@lru_cache(maxsize=1)
def load_anomaly_model(model_path: str | None = None) -> Dict[str, Any]:
    path = Path(model_path or os.getenv("ANOMALY_MODEL_PATH", str(DEFAULT_MODEL_PATH)))
    if not path.exists():
        raise FileNotFoundError(
            f"Artefak model tidak ditemukan di: {path}. "
            "Jalankan skrip pelatihan terlebih dahulu."
        )
    return joblib.load(path)


def detect_anomalies(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    artifact = load_anomaly_model()

    z_thresh: float = float(artifact["z_threshold"])
    min_scale: float = float(artifact["min_scale"])
    global_med: float = float(artifact["global_median"])
    global_mad: float = float(artifact["global_mad"])
    per_ing: Dict[int, Dict[str, float]] = artifact["per_ingredient"]

    results: List[Dict[str, Any]] = []

    for item in items:
        ing_id = int(item["ingredientId"])
        unit = str(item.get("unit") or "unit").lower()
        diff = float(item["diff"])
        avg_usage = float(item.get("avgDailyUsage") or 0.0)
        sys_qty = float(item["systemQty"])
        phys_qty = float(item["physicalQty"])

        abs_diff = abs(diff)
        if avg_usage > 0.0:
            x_i = abs_diff / avg_usage
            basis_text = f"setara {x_i:.1f} hari pemakaian"
        else:
            stock_scale = max(abs(sys_qty), abs(phys_qty), 1.0)
            x_i = abs_diff / stock_scale
            basis_text = f"{x_i * 100:.1f}% dari skala stok"

        stats = per_ing.get(ing_id)
        if stats is not None:
            med = float(stats["median"])
            mad = float(stats["mad"])
            ref_source = "model historis bahan"
        else:
            med = global_med
            mad = global_mad
            ref_source = "baseline global"

        scale = max(1.4826 * mad, min_scale)
        z_score = max(0.0, (x_i - med) / scale)

        is_anomaly = bool(z_score >= z_thresh)
        conf_score = (
            round(float(z_score / (z_score + z_thresh)), 2) if z_score > 0.0 else 0.0
        )

        arah = "kurang" if diff < 0 else ("berlebih" if diff > 0 else "sesuai")
        status_text = "terdeteksi anomali" if is_anomaly else "masih dalam batas normal"

        explanation = (
            f"Selisih {abs_diff:g} {unit} ({arah}, {basis_text}) "
            f"{status_text} terhadap {ref_source} (Robust Z-Score {z_score:.2f})."
        )

        results.append(
            {
                "ingredientId": ing_id,
                "isAnomaly": is_anomaly,
                "score": conf_score,
                "explanation": explanation,
            }
        )

    return results