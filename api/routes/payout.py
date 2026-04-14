from __future__ import annotations

from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel, Field

from api.deps import verify_api_key
from bot import bot

from app.services.db import (
    get_user,
    get_active_loan,
    get_pending_withdrawal,
    deduct_balance,
    get_payout_methods,
    save_zain_cash,
    save_mastercard,
    set_preferred_payout_method,
    get_preferred_payout_details,
    create_withdraw_order_with_payout,
)
from app.services.admin_notify import (
    notify_admin_payout_method_saved,
    notify_admin_preferred_method_changed,
    notify_admin_withdraw_created,
)

# =========================================================
# Router
# =========================================================

router = APIRouter(
    prefix="/payout",
    tags=["Payout"],
    dependencies=[Depends(verify_api_key)]
)


# =========================================================
# Models
# =========================================================

class ZainCashIn(BaseModel):
    user_id: int
    name: str = Field(min_length=2, max_length=100)
    number: str = Field(min_length=8, max_length=30)


class MasterCardIn(BaseModel):
    user_id: int
    name: str = Field(min_length=2, max_length=100)
    number: str = Field(min_length=8, max_length=40)
    bank: str = Field(min_length=2, max_length=100)


class PreferredMethodIn(BaseModel):
    user_id: int
    method: str


class WithdrawCreateIn(BaseModel):
    user_id: int
    amount: int = Field(gt=0)


# =========================================================
# Helpers
# =========================================================

def mask_number(value: str) -> str:
    text = str(value or "").strip()
    if len(text) <= 4:
        return text
    return "*" * (len(text) - 4) + text[-4:]


async def validate_user(user_id: int):
    user = await get_user(user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    return user


# =========================================================
# GET payout methods
# =========================================================

@router.get("/{user_id}")
async def get_methods(user_id: int):
    await validate_user(user_id)

    row = await get_payout_methods(user_id)
    if not row:
        return {
            "ok": True,
            "has_data": False,
            "data": None
        }

    return {
        "ok": True,
        "has_data": True,
        "data": {
            "preferred_method": row["preferred_method"],
            "zain_cash": {
                "name": row["zain_cash_name"],
                "number": mask_number(row["zain_cash_number"]),
            },
            "mastercard": {
                "name": row["mastercard_name"],
                "number": mask_number(row["mastercard_number"]),
                "bank": row["mastercard_bank"],
            },
            "updated_at": row["updated_at"],
        }
    }


# =========================================================
# Save Zain Cash
# =========================================================

@router.post("/zain-cash")
async def save_zain(payload: ZainCashIn):
    user = await validate_user(payload.user_id)

    await save_zain_cash(
        user_id=payload.user_id,
        name=payload.name,
        number=payload.number,
    )

    await notify_admin_payout_method_saved(
        bot,
        user_id=payload.user_id,
        full_name=user["full_name"],
        username=user["username"],
        method="zain_cash",
        name=payload.name,
        number=payload.number,
    )

    return {
        "ok": True,
        "message": "تم حفظ زين كاش بنجاح"
    }


# =========================================================
# Save MasterCard
# =========================================================

@router.post("/mastercard")
async def save_master(payload: MasterCardIn):
    user = await validate_user(payload.user_id)

    await save_mastercard(
        user_id=payload.user_id,
        name=payload.name,
        number=payload.number,
        bank=payload.bank,
    )

    await notify_admin_payout_method_saved(
        bot,
        user_id=payload.user_id,
        full_name=user["full_name"],
        username=user["username"],
        method="mastercard",
        name=payload.name,
        number=payload.number,
        bank=payload.bank,
    )

    return {
        "ok": True,
        "message": "تم حفظ الماستر كارد بنجاح"
    }


# =========================================================
# Set Preferred Method
# =========================================================

@router.post("/preferred")
async def set_preferred(payload: PreferredMethodIn):
    method = payload.method.strip().lower()

    if method not in {"zain_cash", "mastercard"}:
        raise HTTPException(
            status_code=400,
            detail="method must be zain_cash or mastercard"
        )

    user = await validate_user(payload.user_id)

    await set_preferred_payout_method(payload.user_id, method)

    await notify_admin_preferred_method_changed(
        bot,
        user_id=payload.user_id,
        full_name=user["full_name"],
        username=user["username"],
        method=method,
    )

    return {
        "ok": True,
        "message": "تم تحديث الوسيلة الافتراضية"
    }


# =========================================================
# Create Withdraw (🔥 أهم جزء)
# =========================================================

@router.post("/withdraw")
async def create_withdraw(payload: WithdrawCreateIn):
    user = await validate_user(payload.user_id)

    # =========================
    # منع الاحتيال
    # =========================

    # قرض نشط
    loan = await get_active_loan(payload.user_id)
    if loan:
        raise HTTPException(
            status_code=400,
            detail="يوجد قرض نشط - لا يمكن السحب"
        )

    # طلب سحب مفتوح
    pending = await get_pending_withdrawal(payload.user_id)
    if pending:
        raise HTTPException(
            status_code=400,
            detail="لديك طلب سحب قيد المعالجة"
        )

    # رصيد
    balance_before = int(user["balance"] or 0)
    if payload.amount > balance_before:
        raise HTTPException(
            status_code=400,
            detail="الرصيد غير كافي"
        )

    # =========================
    # جلب وسيلة السحب
    # =========================
    payout = await get_preferred_payout_details(payload.user_id)

    if not payout:
        raise HTTPException(
            status_code=400,
            detail="لا توجد وسيلة سحب محفوظة"
        )

    # =========================
    # خصم الرصيد
    # =========================
    await deduct_balance(payload.user_id, payload.amount)

    # =========================
    # إنشاء الطلب
    # =========================
    order_id = await create_withdraw_order_with_payout(
        user_id=payload.user_id,
        amount=payload.amount,
        payout_method=payout["method"],
        payout_name=payout["name"],
        payout_number=payout["number"],
        payout_bank=payout.get("bank", ""),
    )

    balance_after = balance_before - payload.amount

    await notify_admin_withdraw_created(
        bot,
        user_id=payload.user_id,
        full_name=user["full_name"],
        username=user["username"],
        balance_before=balance_before,
        balance_after=balance_after,
        amount=payload.amount,
        order_id=order_id,
        payout_method=payout["method"],
        payout_name=payout["name"],
        payout_number=payout["number"],
        payout_bank=payout.get("bank", ""),
    )

    return {
        "ok": True,
        "message": "تم إنشاء طلب السحب بنجاح",
        "order_id": order_id,
        "method": payout["method"],
    }