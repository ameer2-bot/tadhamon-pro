from __future__ import annotations

import math
from html import escape

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import Message

from app.keyboards import main_menu, transfer_menu
from app.services.db import (
    create_transfer,
    fetch_all,
    fetch_one,
    get_active_loan,
    get_setting,
    get_user,
    user_exists,
)

router = Router()

ADMIN_ID = 6801424999

DEFAULT_DAILY_LIMIT = 20_000
DEFAULT_FEE_PER_1000 = 100

TRANSFER_TEXTS = {"🔄 التحويل", "🔄 تحويل نقاط", "🔄 تحويل النقاط"}
TRANSFER_LOG_TEXTS = {"📜 سجل التحويلات"}
TRANSFER_RULES_TEXTS = {"📋 شروط التحويل"}
TRANSFER_FEES_TEXTS = {"💸 رسوم التحويل"}

BACK_TEXTS = {"⬅️ رجوع", "⬅️ رجوع للقائمة الرئيسية", "رجوع"}
CANCEL_TEXTS = {"إلغاء", "الغاء", "❌ إلغاء", "❌ إلغاء العملية", "/cancel"}


class TransferStates(StatesGroup):
    waiting_target_id = State()
    waiting_amount = State()


def _is_admin(user_id: int) -> bool:
    try:
        return int(user_id) == int(ADMIN_ID)
    except Exception:
        return False


def _to_int(value, default: int = 0) -> int:
    try:
        return int(value or 0)
    except Exception:
        return default


def _fmt_points(value: int) -> str:
    return f"{_to_int(value):,}"


def _safe_name(value: str | None, default: str = "مستخدم") -> str:
    text = str(value or "").strip()
    if not text:
        return default
    return escape(text)


def _username_text(username: str | None) -> str:
    text = str(username or "").strip()
    return f"@{escape(text)}" if text else "بدون يوزر"


def _safe_get(row, key: str, default=None):
    try:
        return row[key]
    except Exception:
        return default


def _is_cancel_text(text: str) -> bool:
    return (text or "").strip() in CANCEL_TEXTS


def _is_back_text(text: str) -> bool:
    return (text or "").strip() in BACK_TEXTS


def _calc_fee(amount: int, fee_per_1000: int) -> int:
    amount = max(_to_int(amount), 0)
    fee_per_1000 = max(_to_int(fee_per_1000), 0)
    if amount <= 0 or fee_per_1000 <= 0:
        return 0
    units = math.ceil(amount / 1000)
    return units * fee_per_1000


async def _get_transfer_daily_limit() -> int:
    try:
        value = await get_setting("transfer_daily_limit", DEFAULT_DAILY_LIMIT)
        return max(_to_int(value), 0)
    except Exception:
        return DEFAULT_DAILY_LIMIT


async def _get_fee_per_1000() -> int:
    try:
        value = await get_setting("transfer_fee_per_1000", DEFAULT_FEE_PER_1000)
        return max(_to_int(value), 0)
    except Exception:
        return DEFAULT_FEE_PER_1000


async def _get_today_sent_amount(user_id: int) -> int:
    try:
        row = await fetch_one(
            """
            SELECT COALESCE(SUM(amount), 0) AS total
            FROM transfers
            WHERE sender_id = ?
              AND date(created_at) = date('now', 'localtime')
            """,
            (user_id,),
        )
        if not row:
            return 0
        return _to_int(_safe_get(row, "total", 0))
    except Exception:
        return 0


def _main_menu_for(message: Message):
    is_admin = _is_admin(message.from_user.id) if message.from_user else False
    return main_menu(is_admin=is_admin)


def _transfer_menu_for(message: Message):
    is_admin = _is_admin(message.from_user.id) if message.from_user else False
    return transfer_menu(is_admin=is_admin)


def _build_intro_text(balance: int, daily_limit: int, today_sent: int, fee_per_1000: int) -> str:
    remaining = max(daily_limit - today_sent, 0)

    return (
        "🔄 <b>التحويل بين المستخدمين</b>\n\n"
        "مرحبًا بك في قسم التحويل داخل <b>التضامن</b>.\n"
        "هذا القسم يتيح لك إرسال النقاط إلى مستخدم آخر بشكل واضح، سريع، ومنظم.\n\n"
        "━━━━━━━━━━━━━━━\n"
        "<b>📌 نظام التحويل الحالي</b>\n\n"
        f"• <b>الحد اليومي للتحويل:</b> {_fmt_points(daily_limit)} نقطة\n"
        f"• <b>المحوّل اليوم:</b> {_fmt_points(today_sent)} نقطة\n"
        f"• <b>المتبقي اليوم:</b> {_fmt_points(remaining)} نقطة\n"
        f"• <b>الرسوم:</b> {_fmt_points(fee_per_1000)} نقطة لكل <b>1,000</b> نقطة تحويل\n\n"
        "━━━━━━━━━━━━━━━\n"
        "<b>💳 حسابك الحالي</b>\n\n"
        f"• <b>رصيدك الحالي:</b> {_fmt_points(balance)} نقطة\n\n"
        "━━━━━━━━━━━━━━━\n"
        "✍️ أرسل الآن <b>ID المستخدم</b> الذي تريد التحويل إليه.\n"
        "للإلغاء اكتب: <b>❌ إلغاء العملية</b>\n"
        "للرجوع اكتب: <b>⬅️ رجوع للقائمة الرئيسية</b>"
    )


def _build_target_confirm_text(target_user) -> str:
    full_name = _safe_name(_safe_get(target_user, "full_name"), "مستخدم")
    username = _username_text(_safe_get(target_user, "username"))
    user_id = _to_int(_safe_get(target_user, "user_id"))

    return (
        "✅ <b>تم العثور على المستلم</b>\n\n"
        f"• <b>الاسم:</b> {full_name}\n"
        f"• <b>اليوزر:</b> {username}\n"
        f"• <b>المعرّف:</b> <code>{user_id}</code>\n\n"
        "💸 أرسل الآن <b>مبلغ التحويل بالنقاط</b>.\n"
        "للإلغاء اكتب: <b>❌ إلغاء العملية</b>\n"
        "للرجوع اكتب: <b>⬅️ رجوع للقائمة الرئيسية</b>"
    )


def _build_preview_text(
    amount: int,
    fee: int,
    total_deduction: int,
    daily_limit: int,
    today_sent: int,
) -> str:
    remaining_after = max(daily_limit - (today_sent + amount), 0)

    return (
        "🧾 <b>مراجعة التحويل</b>\n\n"
        f"• <b>مبلغ التحويل:</b> {_fmt_points(amount)} نقطة\n"
        f"• <b>الرسوم:</b> {_fmt_points(fee)} نقطة\n"
        f"• <b>إجمالي الخصم من رصيدك:</b> {_fmt_points(total_deduction)} نقطة\n"
        f"• <b>المتبقي من حدك اليومي بعد العملية:</b> {_fmt_points(remaining_after)} نقطة\n\n"
        "⏳ جاري تنفيذ العملية..."
    )


def _build_success_text(
    target_user,
    amount: int,
    fee: int,
    total_deduction: int,
    sender_balance_after: int,
) -> str:
    full_name = _safe_name(_safe_get(target_user, "full_name"), "المستخدم")
    username = _username_text(_safe_get(target_user, "username"))

    return (
        "✅ <b>تم التحويل بنجاح</b>\n\n"
        f"🔹 <b>إلى:</b> {full_name} ({username})\n"
        f"🔹 <b>مبلغ التحويل:</b> {_fmt_points(amount)} نقطة\n"
        f"🔹 <b>الرسوم:</b> {_fmt_points(fee)} نقطة\n"
        f"🔹 <b>إجمالي الخصم:</b> {_fmt_points(total_deduction)} نقطة\n"
        f"🔹 <b>رصيدك بعد العملية:</b> {_fmt_points(sender_balance_after)} نقطة\n\n"
        "🚀 تمت العملية بنجاح داخل نظام التضامن."
    )


def _build_active_loan_text() -> str:
    return (
        "⛔ <b>التحويل غير متاح حاليًا</b>\n\n"
        "لديك قرض أو التزام نشط على الحساب، لذلك تم إيقاف التحويل مؤقتًا حسب نظام التضامن.\n"
        "📌 راجع حالة القرض أولًا ثم أعد المحاولة."
    )


def _build_transfer_rules_text(daily_limit: int) -> str:
    return (
        "📋 <b>شروط التحويل</b>\n\n"
        "• يجب أن يكون المستلم مستخدمًا مسجلًا داخل البوت\n"
        "• لا يمكن التحويل إلى نفس الحساب\n"
        "• يجب توفر رصيد كافٍ لتغطية مبلغ التحويل + الرسوم\n"
        f"• <b>الحد اليومي الحالي للتحويل:</b> {_fmt_points(daily_limit)} نقطة\n"
        "• في حال وجود قرض نشط قد يتم إيقاف التحويل مؤقتًا\n\n"
        "💡 الالتزام بهذه الشروط يضمن تنفيذ التحويل بسرعة وبدون مشاكل."
    )


def _build_transfer_fees_text(fee_per_1000: int) -> str:
    ex_1 = _calc_fee(1_000, fee_per_1000)
    ex_5 = _calc_fee(5_000, fee_per_1000)
    ex_20 = _calc_fee(20_000, fee_per_1000)

    return (
        "💸 <b>رسوم التحويل</b>\n\n"
        f"• <b>الرسم الحالي لكل 1,000 نقطة:</b> {_fmt_points(fee_per_1000)} نقطة\n\n"
        "📌 أمثلة:\n"
        f"• تحويل 1,000 نقطة ⟶ الرسوم: <b>{_fmt_points(ex_1)}</b>\n"
        f"• تحويل 5,000 نقطة ⟶ الرسوم: <b>{_fmt_points(ex_5)}</b>\n"
        f"• تحويل 20,000 نقطة ⟶ الرسوم: <b>{_fmt_points(ex_20)}</b>\n\n"
        "🧠 يتم احتساب الرسوم على أساس كل 1000 نقطة أو جزء منها."
    )


def _build_transfer_log_text(rows) -> str:
    if not rows:
        return (
            "📜 <b>سجل التحويلات</b>\n\n"
            "لا توجد تحويلات مسجلة لك حتى الآن."
        )

    parts = ["📜 <b>سجل التحويلات الأخير</b>"]

    for row in rows:
        target_id = _to_int(_safe_get(row, "target_id"))
        amount = _to_int(_safe_get(row, "amount"))
        fee = _to_int(_safe_get(row, "fee"))
        created_at = str(_safe_get(row, "created_at", "غير محدد") or "غير محدد")

        parts.append(
            f"\n• <b>إلى المستخدم:</b> <code>{target_id}</code>\n"
            f"  - <b>المبلغ:</b> {_fmt_points(amount)} نقطة\n"
            f"  - <b>الرسوم:</b> {_fmt_points(fee)} نقطة\n"
            f"  - <b>الوقت:</b> {escape(created_at)}"
        )

    return "\n".join(parts)


@router.message(F.text.in_(BACK_TEXTS))
async def back_to_main_handler(message: Message, state: FSMContext):
    await state.clear()
    await message.answer(
        "⬅️ تم الرجوع إلى القائمة الرئيسية.",
        reply_markup=_main_menu_for(message),
    )


@router.message(Command("transfer"))
@router.message(F.text.in_(TRANSFER_TEXTS))
async def transfer_entry_handler(message: Message, state: FSMContext):
    if not message.from_user:
        return

    user = await get_user(message.from_user.id)
    if not user:
        await message.answer("❌ لم يتم العثور على حسابك. اكتب /start أولاً.")
        return

    active_loan = await get_active_loan(message.from_user.id)
    if active_loan:
        await message.answer(
            _build_active_loan_text(),
            reply_markup=_transfer_menu_for(message),
            parse_mode="HTML",
        )
        return

    balance = _to_int(_safe_get(user, "balance", 0))
    daily_limit = await _get_transfer_daily_limit()
    today_sent = await _get_today_sent_amount(message.from_user.id)
    fee_per_1000 = await _get_fee_per_1000()

    await state.clear()
    await state.set_state(TransferStates.waiting_target_id)

    await message.answer(
        _build_intro_text(
            balance=balance,
            daily_limit=daily_limit,
            today_sent=today_sent,
            fee_per_1000=fee_per_1000,
        ),
        reply_markup=_transfer_menu_for(message),
        parse_mode="HTML",
    )


@router.message(F.text.in_(TRANSFER_RULES_TEXTS))
async def transfer_rules_handler(message: Message):
    if not message.from_user:
        return

    daily_limit = await _get_transfer_daily_limit()

    await message.answer(
        _build_transfer_rules_text(daily_limit),
        reply_markup=_transfer_menu_for(message),
        parse_mode="HTML",
    )


@router.message(F.text.in_(TRANSFER_FEES_TEXTS))
async def transfer_fees_handler(message: Message):
    if not message.from_user:
        return

    fee_per_1000 = await _get_fee_per_1000()

    await message.answer(
        _build_transfer_fees_text(fee_per_1000),
        reply_markup=_transfer_menu_for(message),
        parse_mode="HTML",
    )


@router.message(F.text.in_(TRANSFER_LOG_TEXTS))
async def transfer_log_handler(message: Message):
    if not message.from_user:
        return

    rows = await fetch_all(
        """
        SELECT target_id, amount, fee, created_at
        FROM transfers
        WHERE sender_id = ?
        ORDER BY id DESC
        LIMIT 10
        """,
        (message.from_user.id,),
    )

    await message.answer(
        _build_transfer_log_text(rows),
        reply_markup=_transfer_menu_for(message),
        parse_mode="HTML",
    )


@router.message(TransferStates.waiting_target_id)
async def transfer_target_handler(message: Message, state: FSMContext):
    if not message.from_user:
        return

    text = (message.text or "").strip()

    if _is_back_text(text):
        await state.clear()
        await message.answer(
            "⬅️ رجعت إلى القائمة الرئيسية.",
            reply_markup=_main_menu_for(message),
        )
        return

    if _is_cancel_text(text):
        await state.clear()
        await message.answer(
            "✅ تم إلغاء عملية التحويل.",
            reply_markup=_transfer_menu_for(message),
        )
        return

    try:
        target_id = int(text)
    except Exception:
        await message.answer(
            "❌ يرجى إرسال <b>ID صحيح</b> للمستخدم المستلم.\n"
            "مثال: <code>123456789</code>",
            parse_mode="HTML",
        )
        return

    sender_id = message.from_user.id

    if target_id == sender_id:
        await message.answer(
            "❌ لا يمكنك التحويل إلى نفس حسابك.\n"
            "أرسل <b>ID مستخدم آخر</b> أو استخدم الإلغاء.",
            parse_mode="HTML",
        )
        return

    exists = await user_exists(target_id)
    if not exists:
        await message.answer(
            "❌ هذا المستخدم غير موجود داخل البوت.\n"
            "تأكد من الـ ID ثم أعد المحاولة.",
            parse_mode="HTML",
        )
        return

    target_user = await get_user(target_id)
    if not target_user:
        await message.answer("❌ تعذر جلب بيانات المستلم. حاول مرة أخرى.")
        return

    await state.update_data(target_id=target_id)
    await state.set_state(TransferStates.waiting_amount)

    await message.answer(
        _build_target_confirm_text(target_user),
        reply_markup=_transfer_menu_for(message),
        parse_mode="HTML",
    )


@router.message(TransferStates.waiting_amount)
async def transfer_amount_handler(message: Message, state: FSMContext):
    if not message.from_user:
        return

    text = (message.text or "").strip()

    if _is_back_text(text):
        await state.clear()
        await message.answer(
            "⬅️ رجعت إلى القائمة الرئيسية.",
            reply_markup=_main_menu_for(message),
        )
        return

    if _is_cancel_text(text):
        await state.clear()
        await message.answer(
            "✅ تم إلغاء عملية التحويل.",
            reply_markup=_transfer_menu_for(message),
        )
        return

    try:
        amount = int(text.replace(",", "").replace(" ", ""))
    except Exception:
        await message.answer(
            "❌ أرسل مبلغ التحويل بالأرقام فقط.\n"
            "مثال: <code>5000</code>",
            parse_mode="HTML",
        )
        return

    if amount <= 0:
        await message.answer("❌ يجب أن يكون مبلغ التحويل أكبر من صفر.")
        return

    data = await state.get_data()
    target_id = _to_int(data.get("target_id"))
    sender_id = message.from_user.id

    sender = await get_user(sender_id)
    if not sender:
        await state.clear()
        await message.answer("❌ لم يتم العثور على حسابك. اكتب /start أولاً.")
        return

    active_loan = await get_active_loan(sender_id)
    if active_loan:
        await state.clear()
        await message.answer(
            _build_active_loan_text(),
            reply_markup=_transfer_menu_for(message),
            parse_mode="HTML",
        )
        return

    daily_limit = await _get_transfer_daily_limit()
    today_sent = await _get_today_sent_amount(sender_id)
    fee_per_1000 = await _get_fee_per_1000()

    if today_sent + amount > daily_limit:
        remaining = max(daily_limit - today_sent, 0)
        await message.answer(
            "⛔ <b>تم تجاوز الحد اليومي للتحويل</b>\n\n"
            f"• <b>الحد اليومي:</b> {_fmt_points(daily_limit)} نقطة\n"
            f"• <b>المحوّل اليوم:</b> {_fmt_points(today_sent)} نقطة\n"
            f"• <b>المتبقي اليوم:</b> {_fmt_points(remaining)} نقطة\n\n"
            "📌 قلل مبلغ التحويل أو أعد المحاولة في يوم جديد.",
            parse_mode="HTML",
        )
        return

    fee = _calc_fee(amount, fee_per_1000)
    total_deduction = amount + fee
    balance = _to_int(_safe_get(sender, "balance", 0))

    if balance < total_deduction:
        shortage = total_deduction - balance
        await message.answer(
            "❌ <b>رصيدك غير كافٍ لإتمام التحويل</b>\n\n"
            f"• <b>مبلغ التحويل:</b> {_fmt_points(amount)} نقطة\n"
            f"• <b>الرسوم:</b> {_fmt_points(fee)} نقطة\n"
            f"• <b>المطلوب إجمالًا:</b> {_fmt_points(total_deduction)} نقطة\n"
            f"• <b>رصيدك الحالي:</b> {_fmt_points(balance)} نقطة\n"
            f"• <b>العجز:</b> {_fmt_points(shortage)} نقطة",
            parse_mode="HTML",
        )
        return

    target_user = await get_user(target_id)
    if not target_user:
        await state.clear()
        await message.answer("❌ تعذر العثور على المستلم. أعد العملية من جديد.")
        return

    await message.answer(
        _build_preview_text(
            amount=amount,
            fee=fee,
            total_deduction=total_deduction,
            daily_limit=daily_limit,
            today_sent=today_sent,
        ),
        parse_mode="HTML",
    )

    result = await create_transfer(
        sender_id=sender_id,
        target_id=target_id,
        amount=amount,
        fee=fee,
    )

    if not result or not result.get("ok"):
        await state.clear()
        reason = (result or {}).get("reason", "unknown")

        if reason == "insufficient_balance":
            msg = "❌ رصيدك لم يعد كافيًا لإتمام التحويل."
        elif reason == "daily_limit_exceeded":
            msg = "⛔ تم تجاوز الحد اليومي للتحويل."
        elif reason == "same_user":
            msg = "❌ لا يمكنك التحويل إلى نفس حسابك."
        elif reason == "user_not_found":
            msg = "❌ المستلم غير موجود داخل البوت."
        else:
            msg = "❌ حدث خطأ أثناء تنفيذ التحويل، حاول مرة أخرى."

        await message.answer(
            msg,
            reply_markup=_transfer_menu_for(message),
        )
        return

    sender_balance_after = balance - total_deduction

    await state.clear()
    await message.answer(
        _build_success_text(
            target_user=target_user,
            amount=amount,
            fee=fee,
            total_deduction=total_deduction,
            sender_balance_after=sender_balance_after,
        ),
        reply_markup=_transfer_menu_for(message),
        parse_mode="HTML",
    )

    try:
        await message.bot.send_message(
            target_id,
            (
                "💸 <b>تم استلام تحويل جديد</b>\n\n"
                f"• <b>المبلغ المستلم:</b> {_fmt_points(amount)} نقطة\n"
                f"• <b>من المستخدم:</b> {_safe_name(message.from_user.full_name, 'مستخدم')}\n"
                f"• <b>المعرّف:</b> <code>{sender_id}</code>"
            ),
            parse_mode="HTML",
        )
    except Exception:
        pass