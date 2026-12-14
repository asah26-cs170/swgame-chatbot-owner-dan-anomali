
import os
import hmac

from fastapi import Header, HTTPException, status


def verify_ai_service_key(
    x_api_key: str | None = Header(default=None, alias="X-API-Key")
):
    expected_key = os.getenv("AI_SERVICE_KEY")

    if not expected_key:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="AI Service authentication belum dikonfigurasi."
        )

    if not x_api_key or not hmac.compare_digest(x_api_key, expected_key):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="API Key tidak valid."
        )
