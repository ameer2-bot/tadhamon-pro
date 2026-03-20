from aiogram import Router
from aiogram.types import Message

from app.services.db import get_user

router = Router()


MIN_WITHDRAW_POINTS = 50000
USD_PER_5000_POINTS = 1
IQD_PER_1_USD = 1320


def fmt_points(value: int) -> str:
    return f"{int(value):,}"


@router.message(lambda message: (message.text or "") == "📤 السحب")
async def withdraw_handler(message: Message):
    user = await get_user(message.from_user.id)
    if not user:
        await message.answer("لم يتم العثور على حسابك. اكتب /start أولًا.")
        return

    balance = int(user["balance"] or 0)
    usd = balance / 5000
    iqd = usd * IQD_PER_1_USD

    text = (
        "📤 السحب\n\n"
        f"رصيدك الحالي: {fmt_points(balance)} نقطة\n"
        f"ما يعادل تقريبًا: {usd:.2f}$\n"
        f"أو: {iqd:,.0f} د.ع\n\n"
        f"الحد الأدنى للسحب: {fmt_points(MIN_WITHDRAW_POINTS)} نقطة\n"
        "طرق السحب: زين كاش / ماستر\n\n"
        "⏳ نظام إنشاء الطلب الفعلي سنربطه بالملف القادم."
    )
    await message.answer(text)