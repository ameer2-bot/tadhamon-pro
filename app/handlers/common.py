from aiogram import Router
from aiogram.types import Message

from app.keyboards import main_menu

router = Router()


@router.message()
async def common_handler(message: Message):
    await message.answer(
        "اختر أحد الأقسام من القائمة بالأسفل.",
        reply_markup=main_menu(),
    )