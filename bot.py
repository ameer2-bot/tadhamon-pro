from __future__ import annotations

import asyncio
import contextlib
import importlib
import logging
from typing import Optional

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode

from app.config import settings
from app.handlers.invest import process_daily_invest_profits
from app.handlers.loans import process_due_loans, process_due_reminders
from app.services.db import init_db


# =========================================================
# إعداد اللوق
# =========================================================
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)

logger = logging.getLogger("tadhamon")


# =========================================================
# الراوترات
# مهم:
# - admin قبل start لأن start يستورد منه دوال
# - common لازم يبقى آخر واحد دائمًا
# - buy_points بدل points_market
# =========================================================
ROUTER_MODULES = [
    "app.handlers.transfer_force",
    "app.handlers.open_redirect",

    "app.handlers.admin",
    "app.handlers.start",

    "app.handlers.profile",
    "app.handlers.referral",
    "app.handlers.daily_gift",

    "app.handlers.wallet",
    "app.handlers.invest",
    "app.handlers.loans",
    "app.handlers.withdraw",
    "app.handlers.transfer",

    "app.handlers.games",
    "app.handlers.shop",
    "app.handlers.buy_points",

    "app.handlers.kyc",

    "app.handlers.support",
    "app.handlers.about",
    "app.handlers.info_support",

    # common لازم يبقى آخر واحد
    "app.handlers.common",
]


# =========================================================
# إنشاء البوت والديباجر
# =========================================================
def create_bot() -> Bot:
    return Bot(
        token=settings.BOT_TOKEN,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )


def create_dispatcher() -> Dispatcher:
    return Dispatcher()


bot: Bot = create_bot()
dp: Dispatcher = create_dispatcher()

_ROUTERS_LOADED = False
_AUTO_PILOT_TASK: Optional[asyncio.Task] = None


# =========================================================
# تحميل الراوترات
# =========================================================
async def load_routers(dispatcher: Dispatcher) -> tuple[int, int]:
    global _ROUTERS_LOADED

    if _ROUTERS_LOADED:
        logger.info("Routers already loaded, skipping duplicate load")
        return 0, 0

    loaded_count = 0
    failed_count = 0

    for mod_name in ROUTER_MODULES:
        try:
            module = importlib.import_module(mod_name)
            router = getattr(module, "router", None)

            if router is None:
                logger.warning("No router found in: %s", mod_name)
                continue

            dispatcher.include_router(router)
            loaded_count += 1
            logger.info("Router loaded: %s", mod_name)

        except Exception as exc:
            failed_count += 1
            logger.exception("Failed loading router %s: %s", mod_name, exc)

    _ROUTERS_LOADED = True
    logger.info(
        "Routers loaded successfully: %s | failed: %s",
        loaded_count,
        failed_count,
    )
    return loaded_count, failed_count


# =========================================================
# المهام التلقائية
# =========================================================
async def run_auto_pilot(bot_instance: Bot) -> None:
    logger.info("Auto-Pilot started")

    while True:
        try:
            await process_due_loans(bot_instance)
            await process_due_reminders(bot_instance)
            await process_daily_invest_profits(bot_instance)

        except asyncio.CancelledError:
            logger.info("Auto-Pilot stop requested")
            raise

        except Exception as exc:
            logger.exception("Auto-Pilot error: %s", exc)

        await asyncio.sleep(60)


# =========================================================
# بدء التشغيل
# =========================================================
async def startup(
    bot_instance: Bot,
    dispatcher: Dispatcher,
    *,
    clear_webhook: bool = True,
) -> Optional[asyncio.Task]:
    global _AUTO_PILOT_TASK

    logger.info("Starting Tadhamon Bot...")

    await init_db()
    logger.info("Database initialized")

    loaded_count, failed_count = await load_routers(dispatcher)

    if loaded_count == 0:
        logger.error("No routers were loaded successfully. Bot cannot continue.")
        raise RuntimeError("No routers were loaded successfully")

    if failed_count > 0:
        logger.warning("Some routers failed to load, but bot will continue")

    if clear_webhook:
        await bot_instance.delete_webhook(drop_pending_updates=False)
        logger.info("Old webhook cleared")

    me = await bot_instance.get_me()
    logger.info("Connected as @%s", me.username)
    logger.info("Bot ID: %s", me.id)

    if _AUTO_PILOT_TASK and not _AUTO_PILOT_TASK.done():
        logger.info("Auto-Pilot already running")
        return _AUTO_PILOT_TASK

    _AUTO_PILOT_TASK = asyncio.create_task(
        run_auto_pilot(bot_instance),
        name="tadhamon_auto_pilot",
    )

    logger.info("Startup completed")
    return _AUTO_PILOT_TASK


# =========================================================
# إيقاف التشغيل
# =========================================================
async def shutdown(bot_instance: Bot, scheduler_task: Optional[asyncio.Task]) -> None:
    global _AUTO_PILOT_TASK

    task = scheduler_task or _AUTO_PILOT_TASK

    if task and not task.done():
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task
        logger.info("Auto-Pilot stopped")

    _AUTO_PILOT_TASK = None

    with contextlib.suppress(Exception):
        await bot_instance.session.close()

    logger.info("Bot session closed")


# =========================================================
# تشغيل polling
# =========================================================
async def run_polling() -> None:
    scheduler_task: Optional[asyncio.Task] = None

    try:
        scheduler_task = await startup(bot, dp, clear_webhook=True)

        used_updates = dp.resolve_used_update_types()
        logger.info("Bot is running...")
        logger.info("Allowed updates: %s", used_updates)

        await dp.start_polling(
            bot,
            allowed_updates=used_updates,
        )

    except Exception as exc:
        logger.exception("Bot crashed: %s", exc)
        raise

    finally:
        await shutdown(bot, scheduler_task)


# =========================================================
# التشغيل الرئيسي
# =========================================================
async def main() -> None:
    await run_polling()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logger.info("Bot stopped manually")