from __future__ import annotations

from typing import Literal
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from app.anomaly.service import detect_opname_anomalies

router = APIRouter(
    prefix="/anomaly",
    tags=["Anomaly Detection"],
)


class AnomalyDetectRequest(BaseModel):
    target_opname_id: int | None = Field(
        default=None,
        description="ID sesi stok opname yang akan dievaluasi. Kosongkan (null) untuk memproses seluruh sesi.",
        examples=[12],
    )
    train_max_opname_id: int = Field(
        default=8,
        ge=1,
        description="Batas atas opnameId yang digunakan sebagai periode latih kalibrasi median & MAD.",
    )
    z_threshold: float = Field(
        default=3.0,
        gt=0.0,
        description="Batas minimum score_robust_z untuk kategori anomali_mendadak.",
    )
    systematic_ratio_threshold: float = Field(
        default=0.04,
        ge=0.0,
        le=1.0,
        description="Batas minimum prev_usage_ratio_med untuk kategori bias_sistematik.",
    )
    save_to_db: bool = Field(
        default=True,
        description="Simpan hasil flag isAnomaly dan explanation ke Neon PostgreSQL.",
    )
    only_anomalies: bool = Field(
        default=False,
        description="Jika True, hanya mengembalikan item yang terdeteksi anomali (anomali_mendadak / bias_sistematik).",
    )


class AnomalyItemOut(BaseModel):
    id: int
    opnameId: int
    ingredientId: int
    rank_in_opname: int
    usedQty: float
    physicalQty: float
    systemQty: float
    diff: float
    rupiah_impact: float
    usage_ratio: float
    prev_usage_ratio_med: float
    significance_score: float
    score_robust_z: float
    anomaly_type: Literal["normal", "anomali_mendadak", "bias_sistematik"]
    isAnomaly: bool
    explanation: str


class AnomalyDetectResponse(BaseModel):
    status: str
    target_opname_id: int | None
    saved_to_db: bool
    total_evaluated: int
    total_anomalies: int
    sudden_spike_count: int
    systematic_bias_count: int
    items: list[AnomalyItemOut]


@router.post("/detect", response_model=AnomalyDetectResponse)
def run_anomaly_detection(payload: AnomalyDetectRequest) -> AnomalyDetectResponse:
    """
    Menjalankan deteksi anomali Robust Z-Score, memberi peringkat signifikansi,
    dan memperbarui kolom isAnomaly & explanation pada tabel StockOpnameItem.
    """
    try:
        records = detect_opname_anomalies(
        target_opname_id=payload.target_opname_id,
        train_max_opname_id=payload.train_max_opname_id,
        z_threshold=payload.z_threshold,
        systematic_ratio_threshold=payload.systematic_ratio_threshold,
        save_to_db=payload.save_to_db,
)
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Gagal menjalankan pipeline deteksi anomali: {exc}",
        ) from exc

    if not records:
        raise HTTPException(
            status_code=404,
            detail=(
                f"Data StockOpnameItem tidak ditemukan untuk opnameId={payload.target_opname_id}."
                if payload.target_opname_id is not None
                else "Tabel StockOpnameItem masih kosong."
            ),
        )

    total_evaluated = len(records)
    sudden_count = sum(1 for r in records if r["anomaly_type"] == "anomali_mendadak")
    systematic_count = sum(1 for r in records if r["anomaly_type"] == "bias_sistematik")
    total_anomalies = sudden_count + systematic_count
    non_zero_records = [r for r in records if abs(float(r["diff"])) > 1e-6]

    filtered_records = (
        [r for r in non_zero_records if r["isAnomaly"]]
        if payload.only_anomalies
        else non_zero_records
    )

    items_out = [
        AnomalyItemOut(
            id=int(r["id"]),
            opnameId=int(r["opnameId"]),
            ingredientId=int(r["ingredientId"]),
            rank_in_opname=int(r["rank_in_opname"]),
            usedQty=float(r["usedQty"]),
            physicalQty=float(r["physicalQty"]),
            systemQty=float(r["systemQty"]),
            diff=float(r["diff"]),
            rupiah_impact=round(float(r["rupiah_impact"]), 2),
            usage_ratio=round(float(r["usage_ratio"]), 6),
            prev_usage_ratio_med=round(float(r["prev_usage_ratio_med"]), 6),
            significance_score=round(float(r["significance_score"]), 6),
            score_robust_z=round(float(r["score_robust_z"]), 4),
            anomaly_type=r["anomaly_type"],
            isAnomaly=bool(r["isAnomaly"]),
            explanation=str(r["explanation"]),
        )
        for r in filtered_records
    ]

    return AnomalyDetectResponse(
        status="success",
        target_opname_id=payload.target_opname_id,
        saved_to_db=payload.save_to_db,
        total_evaluated=total_evaluated,
        total_anomalies=total_anomalies,
        sudden_spike_count=sudden_count,
        systematic_bias_count=systematic_count,
        items=items_out,
    )


@router.post("/detect/{opname_id}", response_model=AnomalyDetectResponse)
def detect_by_opname_id(
    opname_id: int,
    train_max_opname_id: int = Query(default=8, ge=1),
    save_to_db: bool = Query(default=True),
    only_anomalies: bool = Query(default=False),
) -> AnomalyDetectResponse:
    """
    Shortcut endpoint untuk memicu deteksi anomali langsung berdasarkan path opname_id
    (cocok dipanggil backend/FS setelah submit stok opname baru).
    """
    payload = AnomalyDetectRequest(
        target_opname_id=opname_id,
        train_max_opname_id=train_max_opname_id,
        save_to_db=save_to_db,
        only_anomalies=only_anomalies,
    )
    return run_anomaly_detection(payload)