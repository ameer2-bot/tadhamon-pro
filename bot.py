import asyncio
import logging
import os
import sys

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from aiogram import Bot, Dispatcher
from aiogram.exceptions import TelegramNetworkError

from app.config import settings
from app.services.db import init_db
from app.handlers.start import router as start_router
from app.handlers.wallet import router as wallet_router
from app.handlers.daily_gift import router as daily_gift_router
from app.handlers.referral import router as referral_router
from app.handlers.invest import router as invest_router
from app.handlers.withdraw import router as withdraw_router
from app.handlers.support import router as support_router
from app.handlers.about import router as about_router
from app.handlers.common import router as common_router


async def main():
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )

    await init_db()

    bot = Bot(token=settings.bot_token)
    dp = Dispatcher()

    dp.include_router(start_router)
    dp.include_router(wallet_router)
    dp.include_router(daily_gift_router)
    dp.include_router(referral_router)
    dp.include_router(invest_router)
    dp.include_router(withdraw_router)
    dp.include_router(support_router)
    dp.include_router(about_router)
    dp.include_router(common_router)

    try:
        me = await bot.get_me()
        logging.info(f"Connected as @{me.username}")
        logging.info("Bot is running...")
        await dp.start_polling(bot)
    except TelegramNetworkError as e:
        print("فشل الاتصال بسيرفرات تيليجرام.")
        print("تأكد من الإنترنت أو جرّب VPN.")
        print(f"تفاصيل الخطأ: {e}")


if __name__ == "__main__":
    asyncio.run(main())