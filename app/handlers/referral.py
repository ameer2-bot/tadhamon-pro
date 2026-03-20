from aiogram import Router
from aiogram.types import Message

from app.services.db import get_referrals_count

router = Router()


@router.message(lambda message: (message.text or "") == "👥 الإحالة")
async def referral_handler(message: Message):
    bot_info = await message.bot.get_me()
    username = bot_info.username or "your_bot"
    user_id = message.from_user.id
    referrals_count = await get_referrals_count(user_id)
    referral_link = f"https://t.me/{username}?start={user_id}"

    text = (
        "👥 نظام الإحالة\n\n"
        "احصل على 100 نقطة لكل مستخدم جديد يسجل من خلال رابطك.\n\n"
        f"عدد الإحالات: {referrals_count}\n\n"
        f"رابطك الخاص:\n{referral_link}"
    )
    await message.answer(text)