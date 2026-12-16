from typing import List, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.anomaly.detector import detect_anomalies

router = APIRouter(prefix="/anomaly", tags=["Anomaly Detection"])


class AnomalyItemRequest(BaseModel):
    ingredientId: int
    name: Optional[str] = None
    unit: Optional[str] = "unit"
    systemQty: float
    physicalQty: float
    diff: float
    avgDailyUsage: Optional[float] = Field(default=0.0, ge=0.0)
    historyDays: Optional[int] = Field(default=0, ge=0)
    rejectQty: Optional[float] = Field(default=0.0, ge=0.0)


class AnomalyDetectRequest(BaseModel):
    items: List[AnomalyItemRequest]


class AnomalyItemResult(BaseModel):
    ingredientId: int
    isAnomaly: bool
    score: float
    explanation: str


class AnomalyDetectResponse(BaseModel):
    results: List[AnomalyItemResult]


@router.post("/detect", response_model=AnomalyDetectResponse)
def detect_opname_anomalies(payload: AnomalyDetectRequest):
    if not payload.items:
        return AnomalyDetectResponse(results=[])

    try:
        items_dict = [item.model_dump() for item in payload.items]
        results = detect_anomalies(items_dict)
        return AnomalyDetectResponse(results=results)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Gagal memproses deteksi anomali: {exc}")