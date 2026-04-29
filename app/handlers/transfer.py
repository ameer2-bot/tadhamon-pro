from __future__ import annotations

from html import escape
from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import Message

from app.keyboards import main_menu, transfer_menu
from app.services.db import get_user, transfer_points, get_user_transfers

router = Router()

ADMIN_ID = 6801424999

OPEN_TEXTS = {"🔄 تحويل النقاط", "تحويل النقاط", "🔄 تحويل", "/transfer"}
LOG_TEXTS = {"📜 سجل التحويلات"}
RULES_TEXTS = {"📋 شروط التحويل", "💸 رسوم التحويل"}
BACK_TEXTS = {"⬅️ رجوع", "⬅️ رجوع للقائمة الرئيسية", "رجوع"}
CANCEL_TEXTS = {"إلغاء", "الغاء", "❌ إلغاء", "❌ إلغاء العملية", "/cancel"}


class TransferStates(StatesGroup):
    waiting_target = State()
    waiting_amount = State()


def _is_admin(user_id: int) -> bool:
    try:
        return int(user_id) == int(ADMIN_ID)
    except Exception:
        return False


def _to_int(v, default=0):
    try:
        return int(str(v or "").replace(",", "").replace(" ", ""))
    except Exception:
        return default


def _menu(message: Message):
    return transfer_menu(user_id=message.from_user.id, is_admin=_is_admin(message.from_user.id))


def _main(message: Message):
    return main_menu(user_id=message.from_user.id, is_admin=_is_admin(message.from_user.id))


@router.message(F.text.in_(BACK_TEXTS))
async def back(message: Message, state: FSMContext):
    await state.clear()
    await message.answer("⬅️ تم الرجوع للقائمة الرئيسية.", reply_markup=_main(message))


@router.message(F.text.in_(OPEN_TEXTS))
async def open_transfer(message: Message, state: FSMContext):
    if not message.from_user:
        return

    user = await get_user(message.from_user.id)
    if not user:
        await message.answer("❌ اكتب /start أولاً.")
        return

    await state.clear()
    await state.set_state(TransferStates.waiting_target)

    await message.answer(
        "🔄 <b>تحويل النقاط</b>\n\n"
        "أرسل الآن <b>ID المستخدم</b> الذي تريد التحويل له.\n\n"
        "مثال:\n<code>123456789</code>",
        parse_mode="HTML",
        reply_markup=_menu(message),
    )


@router.message(TransferStates.waiting_target, F.text)
async def get_target(message: Message, state: FSMContext):
    text = (message.text or "").strip()

    if text in CANCEL_TEXTS or text in BACK_TEXTS:
        await state.clear()
        await message.answer("✅ تم إلغاء التحويل.", reply_markup=_main(message))
        return

    target_id = _to_int(text)
    if target_id <= 0:
        await message.answer("❌ أرسل ID صحيح بالأرقام فقط.")
        return

    if target_id == message.from_user.id:
        await message.answer("❌ لا يمكن التحويل لنفس حسابك.")
        return

    target = await get_user(target_id)
    if not target:
        await message.answer("❌ هذا المستخدم غير موجود داخل البوت.")
        return

    await state.update_data(target_id=target_id)
    await state.set_state(TransferStates.waiting_amount)

    await message.answer(
        f"✅ تم تحديد المستلم: <code>{target_id}</code>\n\n"
        "أرسل الآن مبلغ النقاط المراد تحويله.",
        parse_mode="HTML",
        reply_markup=_menu(message),
    )


@router.message(TransferStates.waiting_amount, F.text)
async def get_amount(message: Message, state: FSMContext):
    text = (message.text or "").strip()

    if text in CANCEL_TEXTS or text in BACK_TEXTS:
        await state.clear()
        await message.answer("✅ تم إلغاء التحويل.", reply_markup=_main(message))
        return

    amount = _to_int(text)
    if amount <= 0:
        await message.answer("❌ أرسل مبلغ صحيح بالأرقام فقط.")
        return

    data = await state.get_data()
    target_id = _to_int(data.get("target_id"))

    ok, msg, info = await transfer_points(
        sender_id=message.from_user.id,
        target_id=target_id,
        amount=amount,
        note="تحويل من واجهة البوت",
    )

    await state.clear()

    if not ok:
        await message.answer(f"❌ {escape(str(msg))}", reply_markup=_menu(message), parse_mode="HTML")
        return

    await message.answer(
        "✅ <b>تم تحويل النقاط بنجاح</b>\n\n"
        f"• المستلم: <code>{target_id}</code>\n"
        f"• المبلغ: <b>{amount:,}</b> نقطة\n"
        f"• الرسوم: <b>{_to_int(info.get('fee')):,}</b> نقطة\n"
        f"• رصيدك بعد التحويل: <b>{_to_int(info.get('sender_balance')):,}</b> نقطة",
        parse_mode="HTML",
        reply_markup=_menu(message),
    )

    try:
        await message.bot.send_message(
            target_id,
            f"✅ وصلك تحويل نقاط\n\n• من: <code>{message.from_user.id}</code>\n• المبلغ: <b>{amount:,}</b> نقطة",
            parse_mode="HTML",
        )
    except Exception:
        pass


@router.message(F.text.in_(LOG_TEXTS))
async def transfer_logs(message: Message):
    rows = await get_user_transfers(message.from_user.id, 10)

    if not rows:
        await message.answer("📜 لا توجد تحويلات حالياً.", reply_markup=_menu(message))
        return

    text = "📜 <b>آخر التحويلات</b>\n\n"
    for r in rows:
        text += (
            f"• #{_to_int(r.get('id'))} | "
            f"من <code>{_to_int(r.get('sender_id'))}</code> "
            f"إلى <code>{_to_int(r.get('target_id') or r.get('to_user_id') or r.get('receiver_id'))}</code>\n"
            f"  المبلغ: <b>{_to_int(r.get('amount')):,}</b> | الرسوم: <b>{_to_int(r.get('fee')):,}</b>\n\n"
        )

    await message.answer(text, parse_mode="HTML", reply_markup=_menu(message))


@router.message(F.text.in_(RULES_TEXTS))
async def transfer_rules(message: Message):
    await message.answer(
        "📋 <b>شروط التحويل</b>\n\n"
        "• التحويل متاح حتى لو عندك قرض.\n"
        "• يجب توفر رصيد كافٍ للمبلغ والرسوم.\n"
        "• لا يمكن التحويل لنفس حسابك.\n"
        "• الحد اليومي والرسوم من إعدادات النظام.",
        parse_mode="HTML",
        reply_markup=_menu(message),
    )
