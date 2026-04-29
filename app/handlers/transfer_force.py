from __future__ import annotations

from aiogram import Router, F
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import Message

from app.keyboards import main_menu, transfer_menu
from app.services.db import get_user, transfer_points

router = Router()
ADMIN_ID = 6801424999

class ForceTransferStates(StatesGroup):
    waiting_target = State()
    waiting_amount = State()

def _to_int(v, default=0):
    try:
        return int(str(v or "").replace(",", "").replace(" ", "").strip())
    except Exception:
        return default

BACK_TEXTS = {"⬅️ رجوع", "⬅️ رجوع للقائمة الرئيسية", "رجوع"}
CANCEL_TEXTS = {"إلغاء", "الغاء", "❌ إلغاء", "❌ إلغاء العملية", "/cancel"}

TRANSFER_OPEN_TEXTS = {"🔄 تحويل النقاط", "تحويل النقاط", "/transfer"}
TRANSFER_LOG_TEXTS = {"📜 سجل التحويلات", "سجل التحويلات"}
TRANSFER_RULES_TEXTS = {"📋 شروط التحويل", "شروط التحويل"}
TRANSFER_FEES_TEXTS = {"💸 رسوم التحويل", "رسوم التحويل"}

def _is_transfer(text: str) -> bool:
    return str(text or "").strip() in TRANSFER_OPEN_TEXTS

def _is_back_or_cancel(text: str) -> bool:
    return str(text or "").strip() in BACK_TEXTS or str(text or "").strip() in CANCEL_TEXTS

def _is_admin(uid: int) -> bool:
    return int(uid or 0) == ADMIN_ID

def _main(m: Message):
    return main_menu(user_id=m.from_user.id, is_admin=_is_admin(m.from_user.id))

def _menu(m: Message):
    return transfer_menu(user_id=m.from_user.id, is_admin=_is_admin(m.from_user.id))


@router.message(lambda m: bool(m.text) and (m.text or "").strip() in TRANSFER_LOG_TEXTS)
async def force_transfer_log(message: Message, state: FSMContext):
    await state.clear()
    await message.answer(
        "📜 <b>سجل التحويلات</b>\n\n"
        "حالياً افتح السجل من قاعدة البيانات لاحقاً، والتحويل الأساسي يعمل.\n"
        "إذا تريد، أضيف لك كشف آخر 10 تحويلات هنا.",
        parse_mode="HTML",
        reply_markup=_menu(message),
    )

@router.message(lambda m: bool(m.text) and (m.text or "").strip() in TRANSFER_RULES_TEXTS)
async def force_transfer_rules(message: Message, state: FSMContext):
    await state.clear()
    await message.answer(
        "📋 <b>شروط التحويل</b>\n\n"
        "• التحويل متاح حتى لو عندك قرض.\n"
        "• لا يمكن التحويل لنفس الحساب.\n"
        "• يجب أن يكون المستلم مسجل داخل البوت.\n"
        "• يتم احتساب رسوم التحويل حسب إعدادات النظام.",
        parse_mode="HTML",
        reply_markup=_menu(message),
    )

@router.message(lambda m: bool(m.text) and (m.text or "").strip() in TRANSFER_FEES_TEXTS)
async def force_transfer_fees(message: Message, state: FSMContext):
    await state.clear()
    await message.answer(
        "💸 <b>رسوم التحويل</b>\n\n"
        "الرسوم الحالية حسب إعدادات قاعدة البيانات.\n"
        "مثال النظام الافتراضي: 100 نقطة لكل 1000 نقطة تحويل.",
        parse_mode="HTML",
        reply_markup=_menu(message),
    )

@router.message(lambda m: bool(m.text) and _is_transfer(m.text))
async def force_transfer_open(message: Message, state: FSMContext):
    await state.clear()
    await state.set_state(ForceTransferStates.waiting_target)
    await message.answer(
        "🔄 <b>تحويل النقاط</b>\n\nأرسل ID المستخدم المستلم:",
        parse_mode="HTML",
        reply_markup=_menu(message),
    )

@router.message(ForceTransferStates.waiting_target, F.text)
async def force_transfer_target(message: Message, state: FSMContext):
    if _is_back_or_cancel(message.text):
        await state.clear()
        await message.answer("⬅️ تم الرجوع للقائمة الرئيسية.", reply_markup=_main(message))
        return

    target_id = _to_int(message.text)
    if target_id <= 0:
        await message.answer("❌ أرسل ID صحيح بالأرقام فقط.")
        return
    if target_id == message.from_user.id:
        await message.answer("❌ لا يمكن التحويل لنفسك.")
        return
    if not await get_user(target_id):
        await message.answer("❌ هذا المستخدم غير موجود داخل البوت.")
        return

    await state.update_data(target_id=target_id)
    await state.set_state(ForceTransferStates.waiting_amount)
    await message.answer("✅ تمام. أرسل الآن مبلغ النقاط المراد تحويله.")

@router.message(ForceTransferStates.waiting_amount, F.text)
async def force_transfer_amount(message: Message, state: FSMContext):
    if _is_back_or_cancel(message.text):
        await state.clear()
        await message.answer("⬅️ تم الرجوع للقائمة الرئيسية.", reply_markup=_main(message))
        return

    amount = _to_int(message.text)
    if amount <= 0:
        await message.answer("❌ أرسل مبلغ صحيح.")
        return

    data = await state.get_data()
    target_id = _to_int(data.get("target_id"))

    ok, msg, info = await transfer_points(message.from_user.id, target_id, amount, "تحويل مباشر")
    await state.clear()

    if not ok:
        await message.answer(f"❌ {msg}", reply_markup=_menu(message))
        return

    await message.answer(
        f"✅ تم التحويل بنجاح\n\n"
        f"• المستلم: {target_id}\n"
        f"• المبلغ: {amount:,} نقطة\n"
        f"• الرسوم: {_to_int(info.get('fee')):,} نقطة",
        reply_markup=_menu(message),
    )
