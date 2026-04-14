from __future__ import annotations

from aiogram import F, Router
from aiogram.types import CallbackQuery

from app.keyboards import main_menu

router = Router()


@router.callback_query(F.data == "open:menu")
async def open_menu_redirect(callback: CallbackQuery):
    """
    تحويل من النظام القديم (open:menu)
    إلى القائمة الرئيسية بالنظام الجديد
    """

    if not callback.from_user:
        return

    is_admin = False
    try:
        is_admin = callback.from_user.id == 6801424999
    except Exception:
        pass

    text = "🏠 <b>تم تحويلك إلى القائمة الرئيسية</b>"

    try:
        await callback.message.edit_text(
            text,
            parse_mode="HTML",
            reply_markup=main_menu(is_admin=is_admin),
        )
    except Exception:
        await callback.message.answer(
            text,
            parse_mode="HTML",
            reply_markup=main_menu(is_admin=is_admin),
        )

    await callback.answer()