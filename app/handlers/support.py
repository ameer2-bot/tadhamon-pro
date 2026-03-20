from aiogram import Router
from aiogram.types import Message

router = Router()


@router.message(lambda message: (message.text or "") == "🛟 الدعم")
async def support_handler(message: Message):
    text = (
        "🛟 الدعم الفني\n\n"
        "للتواصل مع الإدارة:\n"
        "@AmeerAliam\n\n"
        "يرجى إرسال وصف واضح للمشكلة."
    )
    await message.answer(text)