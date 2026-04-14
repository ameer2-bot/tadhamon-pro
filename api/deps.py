from __future__ import annotations

from fastapi import Header, HTTPException
from app.config import settings


# =========================================================
# API KEY Verification
# =========================================================

async def verify_api_key(x_api_key: str = Header(default=None)):
    """
    تحقق من API KEY المرسل في الهيدر:
    x-api-key: your-key
    """

    # إذا ما موجود
    if not x_api_key:
        raise HTTPException(
            status_code=401,
            detail="API Key is missing",
        )

    # دعم أكثر من مفتاح (مستقبلاً)
    valid_keys = {settings.API_KEY}

    if x_api_key not in valid_keys:
        raise HTTPException(
            status_code=401,
            detail="Invalid API Key",
        )

    return True