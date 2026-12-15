from __future__ import annotations

from typing import Any
from app.anomaly.detector import evaluate_opname_items


def detect_opname_anomalies(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return evaluate_opname_items(items)