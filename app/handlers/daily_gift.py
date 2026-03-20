from aiogram import Router
from aiogram.types import Message

from app.services.db import claim_daily_gift

router = Router()


@router.message(lambda message: (message.text or "") == "🎁 الهدية اليومية")
async def daily_gift_handler(message: Message):
    ok, result = await claim_daily_gift(message.from_user.id, amount=250)

    if ok:
        streak_days = result
        text = (
            "🎁 تم استلام الهدية اليومية بنجاح\n\n"
            "✅ تمت إضافة 250 نقطة إلى رصيدك\n"
            f"🔥 الستريك الحالي: {streak_days} يوم"
        )
    else:
        text = f"🎁 الهدية اليومية\n\n{result}"

    await message.answer(text)