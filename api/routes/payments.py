from fastapi import APIRouter, Request, HTTPException
from fastapi.responses import RedirectResponse, JSONResponse

from app.services.payments.zaincash import (
    create_zaincash_payment,
    handle_redirect_token,
    handle_webhook_token,
    sync_payment_status_by_transaction_id,
)

router = APIRouter(prefix="/api/payments", tags=["payments"])


# =========================================================
# 🔹 إنشاء طلب دفع ZainCash
# =========================================================
@router.post("/zaincash/create")
async def create_payment(request: Request):
    body = await request.json()

    user_id = body.get("user_id")
    amount_iqd = body.get("amount_iqd")
    phone = body.get("phone")

    if not user_id or not amount_iqd:
        raise HTTPException(status_code=400, detail="Missing data")

    result = await create_zaincash_payment(
        user_id=int(user_id),
        amount_iqd=int(amount_iqd),
        customer_phone=phone,
    )

    return {
        "status": "success",
        "redirect_url": result.get("redirect_url"),
        "order_id": result.get("local_order_id"),
    }


# =========================================================
# 🔹 نجاح الدفع (Redirect)
# =========================================================
@router.get("/zaincash/callback/success")
async def payment_success(token: str):
    result = await handle_redirect_token(token)

    # تقدر تغير هذا لاحقًا لواجهة UI
    return JSONResponse({
        "status": "success",
        "message": "تم الدفع بنجاح 🎉",
        "data": result
    })


# =========================================================
# 🔹 فشل الدفع (Redirect)
# =========================================================
@router.get("/zaincash/callback/failure")
async def payment_failure(token: str = ""):
    return JSONResponse({
        "status": "failed",
        "message": "فشل الدفع ❌",
        "token": token
    })


# =========================================================
# 🔹 Webhook من ZainCash
# =========================================================
@router.post("/zaincash/webhook")
async def zaincash_webhook(request: Request):
    body = await request.json()

    webhook_token = body.get("webhook_token") or body.get("token")

    if not webhook_token:
        raise HTTPException(status_code=400, detail="Missing webhook token")

    result = await handle_webhook_token(webhook_token)

    return {
        "status": "received",
        "result": result
    }


# =========================================================
# 🔹 فحص حالة الدفع (للأدمن أو النظام)
# =========================================================
@router.get("/zaincash/check/{transaction_id}")
async def check_payment(transaction_id: str):
    result = await sync_payment_status_by_transaction_id(transaction_id)

    return {
        "status": "checked",
        "result": result
    }