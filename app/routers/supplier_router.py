
from fastapi import APIRouter, Depends, HTTPException
from app.schemas import SupplierDraftRequest, SupplierDraftResponse
from app.suppliers.supplier_service import generate_supplier_draft
from app.security import verify_ai_service_key

router = APIRouter(
    prefix="/v1/suppliers",
    tags=["AI Supplier"]
)


@router.post(
    "/draft",
    response_model=SupplierDraftResponse,
    dependencies=[Depends(verify_ai_service_key)]
)
def create_supplier_draft(payload: SupplierDraftRequest):
    try:
        message = generate_supplier_draft(
            branch_name=payload.branchName,
            supplier_name=payload.supplierName,
            items=payload.items
        )

        return SupplierDraftResponse(message=message)

    except Exception:
        raise HTTPException(
            status_code=502,
            detail="Gagal membuat draf pemesanan supplier."
        )
