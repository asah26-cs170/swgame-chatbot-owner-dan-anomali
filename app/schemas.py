from typing import Any
from pydantic import BaseModel, Field


# ==========================================
# 1. Skema Chatbot (dipakai chatbot_router.py)
# ==========================================
class ChatRequest(BaseModel):
    question: str = Field(..., min_length=1, description="Pertanyaan dari pemilik usaha")


class ChatResponse(BaseModel):
    answer: str
    tools_used: list[dict[str, Any]] = Field(default_factory=list)


# ==========================================
# 2. Skema Anomaly Detection (dipakai anomaly_router.py)
# ==========================================
class AnomalyItemInput(BaseModel):
    ingredientId: int
    name: str
    unit: str = ""
    systemQty: float
    physicalQty: float
    diff: float
    avgDailyUsage: float = 0.0
    historyDays: int = 0
    rejectQty: float = 0.0


class AnomalyDetectRequest(BaseModel):
    items: list[AnomalyItemInput] = Field(default_factory=list)


class AnomalyItemResult(BaseModel):
    ingredientId: int
    isAnomaly: bool
    score: float
    explanation: str


class AnomalyDetectResponse(BaseModel):
    results: list[AnomalyItemResult]
    
class SupplierItem(BaseModel):
    name: str
    recommendedOrderQty: float = Field(gt=0)
    unit: str | None = None
    currentStock: float | None = None


class SupplierDraftRequest(BaseModel):
    branchName: str
    supplierName: str | None = None
    items: list[SupplierItem] = Field(default_factory=list)


class SupplierDraftResponse(BaseModel):
    message: str
