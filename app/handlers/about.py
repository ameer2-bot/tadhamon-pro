from aiogram import Router
from aiogram.types import Message

router = Router()


@router.message(lambda message: (message.text or "") == "ℹ️ عن البوت")
async def about_handler(message: Message):
    text = (
        "ℹ️ عن بوت التضامن\n\n"
        "بوت التضامن مشروع ربحي ذكي يعتمد على:\n"
        "• النقاط\n"
        "• الهدية اليومية\n"
        "• الإحالات\n"
        "• الاستثمار\n"
        "• السحب\n\n"
        "هذا الإصدار يحتوي على الأساس الحقيقي للبوت، "
        "والمرحلة القادمة ستكون ربط الاستثمار والسحب بشكل كامل."
    )
    await message.answer(text)