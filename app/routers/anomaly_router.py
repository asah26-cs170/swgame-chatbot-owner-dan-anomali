from fastapi import APIRouter, HTTPException
from app.schemas import AnomalyDetectRequest, AnomalyDetectResponse
from app.anomaly.service import detect_opname_anomalies

router = APIRouter(prefix="/anomaly", tags=["Anomaly Detection"])


@router.post("/detect", response_model=AnomalyDetectResponse)
def detect_anomaly_endpoint(payload: AnomalyDetectRequest) -> AnomalyDetectResponse:
    try:
        items_dict = [item.model_dump() for item in payload.items]
        results = detect_opname_anomalies(items_dict)
        return AnomalyDetectResponse(results=results)
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Gagal menjalankan deteksi anomali: {exc}",
        ) from exc