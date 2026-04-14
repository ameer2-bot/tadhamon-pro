from __future__ import annotations

import asyncio
import contextlib
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI

from bot import bot, dp, startup, shutdown
from api.routes.payments import router as payments_router
from api.routes.payout import router as payout_router
from app.services.db import get_user, get_user_balance

logger = logging.getLogger("tadhamon.api")


# =========================================================
# تشغيل البوت + API سوه
# =========================================================
@asynccontextmanager
async def lifespan(app: FastAPI):
    scheduler_task = None
    polling_task = None

    try:
        # تشغيل أنظمة البداية الخاصة بالبوت
        scheduler_task = await startup(
            bot,
            dp,
            clear_webhook=True,
        )

        # تشغيل البوت بالخلفية
        polling_task = asyncio.create_task(
            dp.start_polling(
                bot,
                handle_signals=False,
                close_bot_session=False,
            )
        )

        logger.info("[OK] Bot + API started together")
        yield

    finally:
        logger.info("[INFO] Shutting down system...")

        # إيقاف polling
        if polling_task:
            polling_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await polling_task

        # إيقاف الـ scheduler وإغلاق جلسة البوت
        await shutdown(bot, scheduler_task)

        logger.info("[OK] System stopped cleanly")


# =========================================================
# إنشاء التطبيق
# =========================================================
app = FastAPI(
    title="Tadhamon API",
    version="1.0.0",
    lifespan=lifespan,
)


# =========================================================
# ربط الراوترات
# =========================================================
app.include_router(payments_router)
app.include_router(payout_router)


# =========================================================
# Routes
# =========================================================
@app.get("/")
async def root():
    return {
        "ok": True,
        "message": "Tadhamon API + Bot is running 🚀",
    }


@app.get("/health")
async def health():
    return {
        "ok": True,
        "service": "tadhamon-api",
        "bot_polling": True,
    }


# =========================
# جلب بيانات المستخدم
# =========================
@app.get("/user/{user_id}")
async def user_data(user_id: int):
    user = await get_user(user_id)

    if not user:
        return {
            "status": "error",
            "message": "User not found",
        }

    return {
        "status": "success",
        "data": dict(user),
    }


# =========================
# جلب الرصيد فقط
# =========================
@app.get("/balance/{user_id}")
async def user_balance(user_id: int):
    balance = await get_user_balance(user_id)

    return {
        "status": "success",
        "balance": int(balance or 0),
    }