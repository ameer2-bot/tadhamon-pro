from __future__ import annotations

from html import escape
from typing import Any

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)

from app.keyboards import main_menu, withdraw_menu
from app.services.db import (
    deduct_balance,
    execute_return_id,
    fetch_one,
    get_pending_withdrawal,
    get_setting,
    get_user,
    get_user_kyc_status,
    get_locked_balance,
    set_locked_balance,
    now_iso,
    mark_withdraw_paid,
    mark_withdraw_failed,
)

router = Router()

ADMIN_ID = 6801424999
MIN_WITHDRAW_POINTS = 50_000
POINTS_PER_USD = 5_000
IQD_PER_USD = 1320

WITHDRAW_TEXTS = {"📤 السحب", "📤 طلب سحب", "📤 طلب سحب جديد"}
WITHDRAW_INFO_TEXTS = {"💳 وسائل السحب"}
WITHDRAW_STATUS_TEXTS = {"📜 حالة السحب"}
WITHDRAW_RULES_TEXTS = {"📋 شروط السحب"}

BACK_TEXTS = {"⬅️ رجوع", "⬅️ رجوع للقائمة الرئيسية", "رجوع"}
CANCEL_TEXTS = {"إلغاء", "الغاء", "❌ إلغاء", "❌ إلغاء العملية", "/cancel"}

METHOD_ZAIN_TEXTS = {"1", "زين", "زين كاش", "💚 زين كاش"}
METHOD_MASTER_TEXTS = {"2", "ماستر", "ماستر كارد", "💳 ماستر كارد"}
VALID_METHODS = {"ZainCash", "MasterCard"}


class WithdrawStates(StatesGroup):
    waiting_amount = State()
    waiting_method = State()
    waiting_details = State()


def _is_admin(user_id: int) -> bool:
    try:
        return int(user_id) == int(ADMIN_ID)
    except Exception:
        return False


def _to_int(value: Any, default: int = 0) -> int:
    try:
        if isinstance(value, str):
            value = value.replace(",", "").replace(" ", "").strip()
        return int(float(value or 0))
    except Exception:
        return default


def _fmt_points(value: int) -> str:
    return f"{_to_int(value):,}"


def _fmt_usd(points: int) -> str:
    try:
        return f"{float(_to_int(points)) / POINTS_PER_USD:,.2f}$"
    except Exception:
        return "0.00$"


def _fmt_iqd(points: int) -> str:
    try:
        usd = float(_to_int(points)) / POINTS_PER_USD
        return f"{usd * IQD_PER_USD:,.0f} د.ع"
    except Exception:
        return "0 د.ع"


def _safe_get(row: Any, key: str, default: Any = 0) -> Any:
    try:
        return row[key]
    except Exception:
        try:
            return row.get(key, default)
        except Exception:
            return default


def _safe_text(value: object, default: str = "غير محدد") -> str:
    text = str(value or "").strip()
    return escape(text) if text else default


def _available_balance(balance: int, locked_balance: int) -> int:
    return max(0, _to_int(balance) - _to_int(locked_balance))


def _is_back_text(text: str) -> bool:
    return str(text or "").strip() in BACK_TEXTS


def _is_cancel_text(text: str) -> bool:
    return str(text or "").strip() in CANCEL_TEXTS


def _main_menu_for(message: Message):
    is_admin = _is_admin(message.from_user.id) if message.from_user else False
    return main_menu(user_id=message.from_user.id, is_admin=is_admin)


def _withdraw_menu_for(message: Message):
    is_admin = _is_admin(message.from_user.id) if message.from_user else False
    return withdraw_menu(user_id=message.from_user.id, is_admin=is_admin)


def _admin_withdraw_buttons(order_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="✅ موافقة السحب", callback_data=f"withdraw_admin:paid:{order_id}"),
                InlineKeyboardButton(text="❌ رفض السحب", callback_data=f"withdraw_admin:fail:{order_id}"),
            ]
        ]
    )


async def _get_min_withdraw_points() -> int:
    value = await get_setting("withdraw_min_points", MIN_WITHDRAW_POINTS)
    points = _to_int(value, MIN_WITHDRAW_POINTS)
    return points if points > 0 else MIN_WITHDRAW_POINTS


async def _is_verified_for_withdraw(user_id: int) -> bool:
    status = await get_user_kyc_status(user_id)
    return str(status).strip() == "approved"


async def _loan_blocks_withdraw(user_id: int) -> tuple[bool, str]:
    row = await fetch_one(
        """
        SELECT id, status, late_amount
        FROM loans
        WHERE user_id=?
          AND (status='pending' OR status='late' OR COALESCE(late_amount, 0) > 0)
        ORDER BY id DESC
        LIMIT 1
        """,
        user_id,
    )

    if not row:
        return False, ""

    status = str(_safe_get(row, "status", "") or "")
    late_amount = _to_int(_safe_get(row, "late_amount", 0))

    if status == "pending":
        return True, "لديك طلب قرض قيد المراجعة، لا يمكن السحب حتى يتم قبوله أو رفضه."

    if status == "late" or late_amount > 0:
        return True, "عليك قسط أو متأخرات قرض. سدّد القسط أولاً حتى يتم تفعيل السحب."

    return False, ""


async def _create_withdraw_order_relaxed(
    *,
    user_id: int,
    amount: int,
    method: str,
    wallet_info: str,
) -> tuple[bool, str, int | None]:
    order_id = await execute_return_id(
        """
        INSERT INTO withdraw_orders (
            user_id, amount, points, method, wallet_info,
            status, created_at, updated_at
        )
        VALUES (?, ?, ?, ?, ?, 'pending', ?, ?)
        """,
        user_id,
        amount,
        amount,
        method,
        wallet_info,
        now_iso(),
        now_iso(),
    )

    ok, msg, _new_balance = await deduct_balance(
        user_id=user_id,
        amount=amount,
        tx_type="withdraw_hold",
        note=f"حجز مبلغ طلب سحب #{order_id}",
        ref_type="withdraw",
        ref_id=order_id,
    )

    if not ok:
        return False, msg, None

    locked = await get_locked_balance(user_id)
    await set_locked_balance(user_id, locked + amount)

    return True, "تم إنشاء طلب السحب بنجاح", order_id


def _build_admin_notify_text(
    user_id: int,
    full_name: str,
    username: str | None,
    amount: int,
    method: str,
    details: str,
    order_id: int | None,
) -> str:
    username_text = f"@{escape(username)}" if username else "بدون يوزر"
    method_text = "زين كاش" if method == "ZainCash" else "ماستر كارد"

    return (
        "📤 <b>طلب سحب جديد</b>\n\n"
        f"• رقم الطلب: <b>#{_to_int(order_id)}</b>\n"
        f"• الاسم: <b>{escape(full_name)}</b>\n"
        f"• اليوزر: <b>{username_text}</b>\n"
        f"• ID: <code>{user_id}</code>\n"
        f"• المبلغ: <b>{_fmt_points(amount)}</b> نقطة | {_fmt_usd(amount)} | {_fmt_iqd(amount)}\n"
        f"• الوسيلة: <b>{method_text}</b>\n"
        f"• البيانات: <code>{escape(details)}</code>"
    )


@router.message(F.text.in_(WITHDRAW_TEXTS))
async def withdraw_handler(message: Message, state: FSMContext):
    if not message.from_user:
        return

    user_id = message.from_user.id
    user = await get_user(user_id)
    if not user:
        await message.answer("❌ لم يتم العثور على حسابك. اكتب /start أولاً.")
        return

    min_points = await _get_min_withdraw_points()
    balance = _to_int(_safe_get(user, "balance", 0))
    locked = _to_int(_safe_get(user, "locked_balance", 0))
    available = _available_balance(balance, locked)

    pending = await get_pending_withdrawal(user_id)
    verified = await _is_verified_for_withdraw(user_id)
    loan_blocked, loan_msg = await _loan_blocks_withdraw(user_id)

    await message.answer(
        "📤 <b>مركز السحب</b>\n\n"
        f"• الرصيد الحالي: <b>{_fmt_points(balance)}</b>\n"
        f"• المحجوز: <b>{_fmt_points(locked)}</b>\n"
        f"• المتاح: <b>{_fmt_points(available)}</b>\n"
        f"• الحد الأدنى: <b>{_fmt_points(min_points)}</b>\n\n"
        "✅ القرض النشط لا يمنع السحب إذا لا توجد متأخرات.",
        reply_markup=_withdraw_menu_for(message),
        parse_mode="HTML",
    )

    if not verified:
        await message.answer("⛔ يجب توثيق حسابك أولاً قبل السحب من قسم 🪪 التوثيق.")
        return

    if pending:
        await message.answer("⛔ لديك طلب سحب مفتوح حالياً.")
        return

    if loan_blocked:
        await message.answer(f"⛔ {loan_msg}")
        return

    if available < min_points:
        await message.answer(f"⛔ الحد الأدنى للسحب هو {_fmt_points(min_points)} نقطة.")
        return

    await state.clear()
    await state.set_state(WithdrawStates.waiting_amount)
    await message.answer(
        f"💰 أرسل مبلغ السحب بالأرقام.\n\nالمتاح: <b>{_fmt_points(available)}</b>",
        parse_mode="HTML",
    )


@router.message(F.text.in_(WITHDRAW_INFO_TEXTS))
async def withdraw_methods_handler(message: Message):
    min_points = await _get_min_withdraw_points()
    await message.answer(
        "💳 <b>وسائل السحب</b>\n\n"
        "• زين كاش\n"
        "• ماستر كارد\n\n"
        f"الحد الأدنى: <b>{_fmt_points(min_points)}</b> نقطة.",
        reply_markup=_withdraw_menu_for(message),
        parse_mode="HTML",
    )


@router.message(F.text.in_(WITHDRAW_STATUS_TEXTS))
async def withdraw_status_handler(message: Message):
    pending = await get_pending_withdrawal(message.from_user.id)
    if not pending:
        await message.answer("📜 لا يوجد لديك طلب سحب مفتوح حالياً.", reply_markup=_withdraw_menu_for(message))
        return

    await message.answer(
        "📜 <b>حالة السحب</b>\n\n"
        f"• رقم الطلب: <b>#{_to_int(_safe_get(pending, 'id'))}</b>\n"
        f"• المبلغ: <b>{_fmt_points(_safe_get(pending, 'amount'))}</b>\n"
        f"• الحالة: <b>{_safe_text(_safe_get(pending, 'status', 'pending'))}</b>",
        reply_markup=_withdraw_menu_for(message),
        parse_mode="HTML",
    )


@router.message(F.text.in_(WITHDRAW_RULES_TEXTS))
async def withdraw_rules_handler(message: Message):
    min_points = await _get_min_withdraw_points()
    await message.answer(
        "📋 <b>شروط السحب</b>\n\n"
        f"• الحد الأدنى: <b>{_fmt_points(min_points)}</b> نقطة\n"
        "• يجب توثيق الحساب.\n"
        "• لا يمكن وجود طلب سحب مفتوح.\n"
        "• القرض النشط لا يمنع السحب إذا لا توجد متأخرات.\n"
        "• إذا عندك قسط متأخر يتوقف السحب حتى السداد.",
        reply_markup=_withdraw_menu_for(message),
        parse_mode="HTML",
    )


@router.message(F.text.in_(BACK_TEXTS))
async def back_to_main_handler(message: Message, state: FSMContext):
    await state.clear()
    await message.answer("⬅️ تم الرجوع إلى القائمة الرئيسية.", reply_markup=_main_menu_for(message))


@router.message(WithdrawStates.waiting_amount)
async def withdraw_amount_handler(message: Message, state: FSMContext):
    text = (message.text or "").strip()

    if _is_back_text(text) or _is_cancel_text(text):
        await state.clear()
        await message.answer("✅ تم إلغاء عملية السحب.", reply_markup=_withdraw_menu_for(message))
        return

    amount = _to_int(text, -1)
    if amount <= 0:
        await message.answer("❌ أرسل مبلغ السحب بالأرقام فقط.")
        return

    user_id = message.from_user.id
    user = await get_user(user_id)
    min_points = await _get_min_withdraw_points()

    balance = _to_int(_safe_get(user, "balance", 0))
    locked = _to_int(_safe_get(user, "locked_balance", 0))
    available = _available_balance(balance, locked)

    verified = await _is_verified_for_withdraw(user_id)
    loan_blocked, loan_msg = await _loan_blocks_withdraw(user_id)

    if not verified:
        await state.clear()
        await message.answer("⛔ يجب توثيق حسابك أولاً قبل السحب.", reply_markup=_withdraw_menu_for(message))
        return

    if loan_blocked:
        await state.clear()
        await message.answer(f"⛔ {loan_msg}", reply_markup=_withdraw_menu_for(message))
        return

    if await get_pending_withdrawal(user_id):
        await state.clear()
        await message.answer("⛔ لديك طلب سحب مفتوح بالفعل.", reply_markup=_withdraw_menu_for(message))
        return

    if amount < min_points:
        await message.answer(f"❌ أقل مبلغ للسحب هو <b>{_fmt_points(min_points)}</b> نقطة.", parse_mode="HTML")
        return

    if amount > available:
        await message.answer(
            f"❌ رصيدك المتاح لا يكفي.\n\nالمتاح: <b>{_fmt_points(available)}</b>\nالمطلوب: <b>{_fmt_points(amount)}</b>",
            parse_mode="HTML",
        )
        return

    await state.update_data(amount=amount)
    await state.set_state(WithdrawStates.waiting_method)
    await message.answer(
        "💳 اختر وسيلة السحب:\n\n1 أو زين كاش\n2 أو ماستر كارد",
        reply_markup=_withdraw_menu_for(message),
    )


@router.message(WithdrawStates.waiting_method)
async def withdraw_method_handler(message: Message, state: FSMContext):
    text = (message.text or "").strip()

    if _is_back_text(text) or _is_cancel_text(text):
        await state.clear()
        await message.answer("✅ تم إلغاء عملية السحب.", reply_markup=_withdraw_menu_for(message))
        return

    if text in METHOD_ZAIN_TEXTS:
        method = "ZainCash"
    elif text in METHOD_MASTER_TEXTS:
        method = "MasterCard"
    else:
        await message.answer("❌ اختر وسيلة صحيحة: زين كاش أو ماستر كارد، أو أرسل 1 / 2")
        return

    await state.update_data(method=method)
    await state.set_state(WithdrawStates.waiting_details)

    await message.answer(
        "✍️ أرسل بيانات السحب الآن.\n\n"
        "زين كاش: رقم الهاتف\n"
        "ماستر كارد: اسم صاحب البطاقة + آخر 4 أرقام",
        parse_mode="HTML",
    )


@router.message(WithdrawStates.waiting_details)
async def withdraw_details_handler(message: Message, state: FSMContext):
    text = (message.text or "").strip()

    if _is_back_text(text) or _is_cancel_text(text):
        await state.clear()
        await message.answer("✅ تم إلغاء عملية السحب.", reply_markup=_withdraw_menu_for(message))
        return

    if not text:
        await message.answer("❌ أرسل بيانات السحب بشكل صحيح.")
        return

    user_id = message.from_user.id
    data = await state.get_data()
    amount = _to_int(data.get("amount"))
    method = str(data.get("method") or "").strip()

    if amount <= 0 or method not in VALID_METHODS:
        await state.clear()
        await message.answer("❌ حدث خلل في بيانات الطلب. ابدأ من جديد.", reply_markup=_withdraw_menu_for(message))
        return

    verified = await _is_verified_for_withdraw(user_id)
    loan_blocked, loan_msg = await _loan_blocks_withdraw(user_id)

    if not verified:
        await state.clear()
        await message.answer("⛔ يجب توثيق حسابك أولاً قبل السحب.", reply_markup=_withdraw_menu_for(message))
        return

    if loan_blocked:
        await state.clear()
        await message.answer(f"⛔ {loan_msg}", reply_markup=_withdraw_menu_for(message))
        return

    if await get_pending_withdrawal(user_id):
        await state.clear()
        await message.answer("⛔ لديك طلب سحب مفتوح بالفعل.", reply_markup=_withdraw_menu_for(message))
        return

    ok, msg, order_id = await _create_withdraw_order_relaxed(
        user_id=user_id,
        amount=amount,
        method=method,
        wallet_info=text,
    )

    if not ok:
        await state.clear()
        await message.answer(f"❌ {msg}", reply_markup=_withdraw_menu_for(message))
        return

    await state.clear()

    await message.answer(
        "✅ <b>تم إنشاء طلب السحب بنجاح</b>\n\n"
        f"• رقم الطلب: <b>#{order_id}</b>\n"
        f"• المبلغ: <b>{_fmt_points(amount)}</b> نقطة | {_fmt_usd(amount)}\n\n"
        "تم إرسال الطلب إلى الإدارة للمراجعة.",
        reply_markup=_withdraw_menu_for(message),
        parse_mode="HTML",
    )

    try:
        await message.bot.send_message(
            ADMIN_ID,
            _build_admin_notify_text(
                user_id=user_id,
                full_name=str(message.from_user.full_name or "مستخدم"),
                username=message.from_user.username,
                amount=amount,
                method=method,
                details=text,
                order_id=order_id,
            ),
            parse_mode="HTML",
            reply_markup=_admin_withdraw_buttons(order_id),
        )
    except Exception:
        pass


@router.callback_query(F.data.startswith("withdraw_admin:paid:"))
async def withdraw_admin_paid_callback(callback: CallbackQuery):
    if not callback.from_user or not _is_admin(callback.from_user.id):
        await callback.answer("هذا الزر للمالك فقط", show_alert=True)
        return

    try:
        order_id = int((callback.data or "").split(":")[-1])
    except Exception:
        await callback.answer("رقم الطلب غير صحيح", show_alert=True)
        return

    ok, msg = await mark_withdraw_paid(order_id, callback.from_user.id, "تمت الموافقة على السحب من المالك")
    if not ok:
        await callback.answer(msg, show_alert=True)
        return

    order = await fetch_one("SELECT * FROM withdraw_orders WHERE id=?", order_id)

    if order:
        try:
            await callback.bot.send_message(
                _to_int(order["user_id"]),
                f"✅ تمت الموافقة على طلب السحب #{order_id}.",
            )
        except Exception:
            pass

    try:
        await callback.message.edit_text(f"✅ تم قبول طلب السحب #{order_id}", parse_mode="HTML")
    except Exception:
        pass

    await callback.answer("تمت الموافقة")


@router.callback_query(F.data.startswith("withdraw_admin:fail:"))
async def withdraw_admin_fail_callback(callback: CallbackQuery):
    if not callback.from_user or not _is_admin(callback.from_user.id):
        await callback.answer("هذا الزر للمالك فقط", show_alert=True)
        return

    try:
        order_id = int((callback.data or "").split(":")[-1])
    except Exception:
        await callback.answer("رقم الطلب غير صحيح", show_alert=True)
        return

    ok, msg = await mark_withdraw_failed(order_id, callback.from_user.id, "تم رفض السحب من المالك")
    if not ok:
        await callback.answer(msg, show_alert=True)
        return

    order = await fetch_one("SELECT * FROM withdraw_orders WHERE id=?", order_id)

    if order:
        try:
            await callback.bot.send_message(
                _to_int(order["user_id"]),
                f"❌ تم رفض طلب السحب #{order_id} وتم إرجاع المبلغ لرصيدك.",
            )
        except Exception:
            pass

    try:
        await callback.message.edit_text(f"❌ تم رفض طلب السحب #{order_id}", parse_mode="HTML")
    except Exception:
        pass

    await callback.answer("تم الرفض")