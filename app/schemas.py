from typing import Any
from pydantic import BaseModel, Field


class ChatRequest(BaseModel):
  question: str = Field(
      ...,
      min_length=3,
      description="Pertanyaan operasional dari pemilik usaha SW Game",
      examples=["Menu apa yang paling laris dalam 7 hari terakhir?"],
  )


class ToolCallInfo(BaseModel):
  name: str
  args: dict[str, Any] = {}


class ChatResponse(BaseModel):
  answer: str
  tools_used: list[ToolCallInfo] = []
  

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