from __future__ import annotations

from html import escape

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import Message

from app.keyboards import (
    main_menu,
    payments_menu,
    kyc_menu,
    support_menu,
    transfer_menu,
    withdraw_menu,
)
from app.services.db import get_user

router = Router()
ADMIN_ID = 6801424999


def _safe_name(value: str | None) -> str:
    text = str(value or "").strip()
    return escape(text) if text else "عزيزي المستخدم"


def _is_command(text: str) -> bool:
    return str(text or "").strip().startswith("/")


def _is_admin(user_id: int) -> bool:
    try:
        return int(user_id) == int(ADMIN_ID)
    except Exception:
        return False


@router.message(F.text.in_({"💰 شراء النقاط", "شراء النقاط"}))
async def open_buy_points(message: Message):
    await message.answer(
        "💰 <b>قسم شراء النقاط</b>\n\nاختر وسيلة الشراء من القائمة:",
        reply_markup=payments_menu(user_id=message.from_user.id),
        parse_mode="HTML",
    )


@router.message(F.text.in_({"🪪 التوثيق", "🪪 توثيق الحساب", "توثيق الحساب"}))
async def open_kyc(message: Message):
    await message.answer(
        "🪪 <b>قسم توثيق الحساب</b>\n\nاختر بدء التوثيق أو متابعة الحالة:",
        reply_markup=kyc_menu(user_id=message.from_user.id),
        parse_mode="HTML",
    )


@router.message(F.text.in_({"🛟 الدعم", "الدعم"}))
async def open_support(message: Message):
    await message.answer(
        "🛟 <b>مركز الدعم</b>\n\nاختر طريقة المساعدة:",
        reply_markup=support_menu(user_id=message.from_user.id),
        parse_mode="HTML",
    )


@router.message(F.text.in_({"ℹ️ حول البوت", "حول البوت"}))
async def open_about(message: Message):
    await message.answer(
        "ℹ️ <b>حول بوت التضامن</b>\n\n"
        "بوت التضامن لإدارة النقاط، الاستثمار، القروض، السحب، التحويل، التوثيق، المتجر، والألعاب.",
        reply_markup=main_menu(user_id=message.from_user.id),
        parse_mode="HTML",
    )


@router.message(F.text.in_({"🔄 تحويل النقاط", "تحويل النقاط"}))
async def open_transfer(message: Message):
    await message.answer(
        "🔄 <b>قسم تحويل النقاط</b>\n\nاختر التحويل أو السجل أو الشروط:",
        reply_markup=transfer_menu(user_id=message.from_user.id),
        parse_mode="HTML",
    )


@router.message(F.text.in_({"📤 السحب", "السحب"}))
async def open_withdraw(message: Message):
    await message.answer(
        "📤 <b>قسم السحب</b>\n\nاختر طلب سحب أو متابعة الحالة:",
        reply_markup=withdraw_menu(user_id=message.from_user.id),
        parse_mode="HTML",
    )


@router.message(F.text.in_({"⬅️ رجوع للقائمة الرئيسية", "رجوع", "⬅️ رجوع"}))
async def back_main(message: Message):
    await message.answer(
        "🏠 رجعتك للقائمة الرئيسية.",
        reply_markup=main_menu(user_id=message.from_user.id),
    )


@router.message(F.text)
async def common_handler(message: Message, state: FSMContext):
    if not message.from_user:
        return

    text = (message.text or "").strip()
    if not text or _is_command(text):
        return

    user = await get_user(message.from_user.id)
    if user and int(user.get("is_banned") or 0) == 1:
        await message.answer(
            f"🚫 <b>مرحباً {_safe_name(message.from_user.full_name)}</b>\n\nتم تقييد الوصول إلى حسابك حالياً.",
            reply_markup=main_menu(user_id=message.from_user.id),
            parse_mode="HTML",
        )
        return

    await message.answer(
        f"✨ <b>أهلاً بك {_safe_name(message.from_user.full_name)}</b>\n\n"
        "اختر القسم المطلوب من القائمة الرئيسية.",
        reply_markup=main_menu(user_id=message.from_user.id),
        parse_mode="HTML",
    )
