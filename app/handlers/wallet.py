from aiogram import Router
from aiogram.types import Message

from app.services.db import get_user

router = Router()


def fmt_points(value: int) -> str:
    return f"{int(value):,}"


@router.message(lambda message: (message.text or "") == "💼 المحفظة")
async def wallet_menu_handler(message: Message):
    user = await get_user(message.from_user.id)
    if not user:
        await message.answer("لم يتم العثور على حسابك. اكتب /start أولًا.")
        return

    text = (
        "💼 المحفظة\n\n"
        f"الرصيد الحالي: {fmt_points(user['balance'])} نقطة\n"
        f"الرصيد المحجوز: {fmt_points(user['locked_balance'])} نقطة\n"
        f"إجمالي الاستثمار: {fmt_points(user['total_invested'])} نقطة\n"
        f"إجمالي الأرباح: {fmt_points(user['total_profit'])} نقطة\n"
        f"إجمالي السحوبات: {fmt_points(user['total_withdrawn'])} نقطة"
    )
    await message.answer(text)