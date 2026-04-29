from __future__ import annotations

from html import escape
from typing import Any, Optional

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from app.keyboards import main_menu
from app.services.db import (
    LOAN_PLANS,
    add_loan_ledger,
    approve_loan_request,
    calculate_loan_offer,
    close_loan_fully,
    create_loan_request,
    fetch_one,
    get_active_loan,
    get_due_reminders,
    get_loan_by_id,
    get_loan_installments,
    get_loan_with_user,
    get_setting,
    get_user,
    process_due_loans_system,
)

router = Router()

ADMIN_ID = 6801424999
POINTS_PER_USD = 5000
IQD_PER_USD = 1320
MIN_LOAN_REQUEST_AMOUNT = 1000

BACK_TEXTS = {"⬅️ رجوع", "⬅️ رجوع للقائمة الرئيسية", "رجوع"}
LOANS_MENU_TEXTS = {"🏦 القروض", "💳 القروض", "القروض", "/loan"}


class LoanAmountStates(StatesGroup):
    waiting_custom_amount = State()


def _is_admin(user_id: int) -> bool:
    try:
        return int(user_id) == int(ADMIN_ID)
    except Exception:
        return False


def _to_int(value, default: int = 0) -> int:
    try:
        if isinstance(value, str):
            value = value.replace(",", "").replace(" ", "")
        return int(float(value or 0))
    except Exception:
        return default


def _to_float(value, default: float = 0.0) -> float:
    try:
        return float(value or 0)
    except Exception:
        return default


def _fmt_points(value: int) -> str:
    return f"{_to_int(value):,}"


def _fmt_usd_from_points(points: int) -> str:
    try:
        usd = float(_to_int(points)) / float(POINTS_PER_USD)
        return f"{usd:,.2f}$"
    except Exception:
        return "0.00$"


def _fmt_iqd_from_points(points: int) -> str:
    try:
        usd = float(_to_int(points)) / float(POINTS_PER_USD)
        iqd = usd * float(IQD_PER_USD)
        return f"{iqd:,.0f} د.ع"
    except Exception:
        return "0 د.ع"


def _safe_get(row, key: str, default=None):
    try:
        return row[key]
    except Exception:
        try:
            return row.get(key, default)
        except Exception:
            return default


def _safe_name(value: str | None, default: str = "المستخدم") -> str:
    text = str(value or "").strip()
    return escape(text) if text else default


def _safe_text(value: str | None, default: str = "غير محدد") -> str:
    text = str(value or "").strip()
    return escape(text) if text else default


async def _ban_user_if_supported(user_id: int) -> bool:
    try:
        from app.services.db import ban_user
        result = ban_user(user_id)
        if hasattr(result, "__await__"):
            await result
        return True
    except Exception:
        return False


async def _get_investment_context(user_id: int) -> dict[str, Any]:
    """
    القرض يعتمد على مجموع كل العدادات الاستثمارية.
    يدعم investment_positions وإذا غير موجود يرجع إلى counters.
    """
    active_positions = 0
    total_counter_value = 0
    highest_counter = 0
    total_daily_profit = 0
    total_invested = 0

    try:
        row = await fetch_one(
            """
            SELECT
                COUNT(*) AS active_positions,
                COALESCE(SUM(counter_value), 0) AS total_counter_value,
                COALESCE(MAX(counter_value), 0) AS highest_counter,
                COALESCE(SUM(daily_profit), 0) AS total_daily_profit,
                COALESCE(SUM(buy_price), 0) AS total_invested
            FROM investment_positions
            WHERE user_id = ?
              AND status = 'active'
            """,
            user_id,
        )

        active_positions += _to_int(_safe_get(row or {}, "active_positions", 0))
        total_counter_value += _to_int(_safe_get(row or {}, "total_counter_value", 0))
        highest_counter = max(highest_counter, _to_int(_safe_get(row or {}, "highest_counter", 0)))
        total_daily_profit += _to_int(_safe_get(row or {}, "total_daily_profit", 0))
        total_invested += _to_int(_safe_get(row or {}, "total_invested", 0))
    except Exception:
        pass

    try:
        row2 = await fetch_one(
            """
            SELECT
                COUNT(*) AS active_positions,
                COALESCE(SUM(active_value), 0) AS total_counter_value,
                COALESCE(MAX(active_value), 0) AS highest_counter
            FROM counters
            WHERE user_id = ?
              AND active_value > 0
            """,
            user_id,
        )

        c_total = _to_int(_safe_get(row2 or {}, "total_counter_value", 0))
        if total_counter_value <= 0 and c_total > 0:
            active_positions += _to_int(_safe_get(row2 or {}, "active_positions", 0))
            total_counter_value += c_total
            highest_counter = max(highest_counter, _to_int(_safe_get(row2 or {}, "highest_counter", 0)))
            total_daily_profit += c_total
    except Exception:
        pass

    return {
        "has_investment": total_counter_value > 0,
        "active_positions": active_positions,
        "total_counter_value": total_counter_value,
        "highest_counter": highest_counter,
        "total_daily_profit": total_daily_profit,
        "total_invested": total_invested,
    }


def _loan_home_buttons() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="💳 عرض القروض", callback_data="loan:show"),
                InlineKeyboardButton(text="📜 قرضي الحالي", callback_data="loan:current"),
            ],
            [InlineKeyboardButton(text="🔥 إطفاء القرض", callback_data="loan:fullpay")],
        ]
    )


def _loan_plans_buttons() -> InlineKeyboardMarkup:
    rows = []
    for months, rate in LOAN_PLANS.items():
        rows.append([InlineKeyboardButton(text=f"{months} أشهر - {rate:.1f}%", callback_data=f"loan:plan:{months}")])

    rows.append([InlineKeyboardButton(text="📜 قرضي الحالي", callback_data="loan:current")])
    rows.append([InlineKeyboardButton(text="🔥 إطفاء القرض", callback_data="loan:fullpay")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _plan_action_buttons(months: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="💰 مبلغ القرض", callback_data=f"loan:amount:{months}"),
                InlineKeyboardButton(text="✍️ تحديد مبلغ", callback_data=f"loan:pickamount:{months}"),
            ],
            [InlineKeyboardButton(text="📘 معلومات القرض", callback_data=f"loan:info:{months}")],
            [InlineKeyboardButton(text="💸 سحب الحد الأعلى", callback_data=f"loan:confirm:{months}")],
            [InlineKeyboardButton(text="⬅️ رجوع", callback_data="loan:show")],
        ]
    )


def _owner_review_buttons(loan_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="✅ قبول", callback_data=f"loanadmin:approve:{loan_id}"),
                InlineKeyboardButton(text="❌ رفض", callback_data=f"loanadmin:reject:{loan_id}"),
            ]
        ]
    )


def _custom_amount_confirm_buttons(months: int, amount: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="💸 سحب هذا القرض", callback_data=f"loan:submitamount:{months}:{amount}")],
            [InlineKeyboardButton(text="🔄 تغيير المبلغ", callback_data=f"loan:pickamount:{months}")],
            [InlineKeyboardButton(text="⬅️ رجوع", callback_data=f"loan:plan:{months}")],
        ]
    )


async def _get_user_loan_context(user_id: int) -> dict[str, Any]:
    min_counter = _to_int(await get_setting("loan_min_counter", 5000))
    loan_factor = _to_int(await get_setting("loan_factor", 90))

    invest_ctx = await _get_investment_context(user_id)

    total_counter_value = _to_int(invest_ctx["total_counter_value"])
    has_investment = bool(invest_ctx["has_investment"])

    eligible = has_investment and total_counter_value >= min_counter

    estimated_principal = total_counter_value * loan_factor if eligible else 0
    min_request_amount = MIN_LOAN_REQUEST_AMOUNT

    return {
        "eligible": eligible,
        "has_investment": has_investment,
        "active_positions": _to_int(invest_ctx["active_positions"]),
        "total_counter_value": total_counter_value,
        "highest_counter": _to_int(invest_ctx["highest_counter"]),
        "total_daily_profit": _to_int(invest_ctx["total_daily_profit"]),
        "total_invested": _to_int(invest_ctx["total_invested"]),
        "min_counter": min_counter,
        "loan_factor": loan_factor,
        "estimated_principal": estimated_principal,
        "min_request_amount": min_request_amount,
    }


async def _build_offer_text(user_id: int, months: int, detailed: bool = False) -> str:
    ctx = await _get_user_loan_context(user_id)

    if not ctx["has_investment"]:
        return (
            f"📘 <b>تفاصيل قرض {months} أشهر</b>\n\n"
            f"• النسبة: <b>{_to_float(LOAN_PLANS.get(months, 0.0)):.1f}%</b>\n"
            f"• عامل القرض: <b>{_fmt_points(ctx['loan_factor'])}</b>\n"
            f"• أقل مجموع عدادات للتأهل: <b>{_fmt_points(ctx['min_counter'])}</b>\n\n"
            "❌ لا يمكنك سحب قرض حالياً لأنك لا تملك أي عداد استثماري مفتوح."
        )

    if not ctx["eligible"]:
        return (
            f"📘 <b>تفاصيل قرض {months} أشهر</b>\n\n"
            f"• مجموع عداداتك: <b>{_fmt_points(ctx['total_counter_value'])}</b>\n"
            f"• أقل مجموع عدادات للتأهل: <b>{_fmt_points(ctx['min_counter'])}</b>\n"
            f"• عدد استثماراتك المفتوحة: <b>{_fmt_points(ctx['active_positions'])}</b>\n\n"
            "❌ مجموع عداداتك أقل من الحد المطلوب للقرض."
        )

    max_loan = _to_int(ctx["estimated_principal"])
    min_loan = _to_int(ctx["min_request_amount"])
    rate = _to_float(LOAN_PLANS.get(months, 0.0))
    total_repay = int(round(max_loan * (1 + rate / 100.0)))
    monthly_installment = int(round(total_repay / months)) if months > 0 else 0

    if detailed:
        return (
            f"📘 <b>معلومات قرض {months} أشهر</b>\n\n"
            f"• مجموع عداداتك المعتمد: <b>{_fmt_points(ctx['total_counter_value'])}</b>\n"
            f"• عدد استثماراتك المفتوحة: <b>{_fmt_points(ctx['active_positions'])}</b>\n"
            f"• أعلى قرض مسموح: <b>{_fmt_points(max_loan)}</b>\n"
            f"• أقل قرض مسموح: <b>{_fmt_points(min_loan)}</b>\n"
            f"• بالدولار الأعلى: <b>{_fmt_usd_from_points(max_loan)}</b>\n"
            f"• بالدينار الأعلى: <b>{_fmt_iqd_from_points(max_loan)}</b>\n"
            f"• نسبة الفائدة: <b>{rate:.1f}%</b>\n"
            f"• إجمالي السداد عند الحد الأعلى: <b>{_fmt_points(total_repay)}</b>\n"
            f"• القسط الشهري عند الحد الأعلى: <b>{_fmt_points(monthly_installment)}</b>\n"
            f"• عدد الأشهر: <b>{months}</b>\n\n"
            "يمكنك اختيار أي مبلغ من 1,000 نقطة فما فوق بشرط ألا يتجاوز الحد الأعلى."
        )

    return (
        f"💰 <b>مبلغ القرض لخطة {months} أشهر</b>\n\n"
        f"• مجموع عداداتك المعتمد: <b>{_fmt_points(ctx['total_counter_value'])}</b>\n"
        f"• أعلى قرض مسموح: <b>{_fmt_points(max_loan)}</b>\n"
        f"• أقل قرض مسموح: <b>{_fmt_points(min_loan)}</b>\n"
        f"• بالدولار الأعلى: <b>{_fmt_usd_from_points(max_loan)}</b>\n"
        f"• بالدينار الأعلى: <b>{_fmt_iqd_from_points(max_loan)}</b>\n"
        f"• الفائدة: <b>{rate:.1f}%</b>\n"
        f"• القسط الشهري عند الحد الأعلى: <b>{_fmt_points(monthly_installment)}</b>\n\n"
        "اضغط <b>تحديد مبلغ</b> لاختيار المبلغ الذي تريده."
    )


def _build_main_text(ctx: dict[str, Any]) -> str:
    if not ctx["has_investment"]:
        eligibility_text = (
            "⚠️ <b>أنت غير مؤهل حالياً للسحب</b>\n"
            "• السبب: لا يوجد لديك أي عداد استثماري مفتوح\n"
            f"• أقل مجموع عدادات للتأهل: <b>{_fmt_points(ctx['min_counter'])}</b>"
        )
    elif not ctx["eligible"]:
        eligibility_text = (
            "⚠️ <b>أنت غير مؤهل حالياً للسحب</b>\n"
            f"• مجموع عداداتك: <b>{_fmt_points(ctx['total_counter_value'])}</b>\n"
            f"• أقل مجموع عدادات للتأهل: <b>{_fmt_points(ctx['min_counter'])}</b>\n"
            f"• عدد استثماراتك المفتوحة: <b>{_fmt_points(ctx['active_positions'])}</b>"
        )
    else:
        eligibility_text = (
            "✅ <b>أنت مؤهل حالياً لطلب قرض</b>\n"
            f"• مجموع عداداتك المعتمد: <b>{_fmt_points(ctx['total_counter_value'])}</b>\n"
            f"• عدد استثماراتك المفتوحة: <b>{_fmt_points(ctx['active_positions'])}</b>\n"
            f"• أعلى قرض مسموح: <b>{_fmt_points(ctx['estimated_principal'])}</b>\n"
            f"• أقل قرض مسموح: <b>{_fmt_points(ctx['min_request_amount'])}</b>"
        )

    return (
        "🏦 <b>القروض البنكية</b>\n\n"
        "القرض يعتمد على <b>مجموع كل عدادات الاستثمار</b> وليس عداد واحد.\n"
        "تقدر تختار المبلغ الذي تريده من 1,000 نقطة فما فوق، بشرط ألا يتجاوز أعلى مبلغ مسموح لك.\n\n"
        "الخطط المتاحة:\n"
        "• 6 أشهر — 4.0%\n"
        "• 8 أشهر — 5.5%\n"
        "• 10 أشهر — 7.0%\n"
        "• 12 شهر — 9.0%\n"
        "• 15 شهر — 12.0%\n\n"
        f"{eligibility_text}"
    )


async def get_loan_statement(user_id: int) -> Optional[dict[str, Any]]:
    loan = await get_active_loan(user_id)

    if not loan:
        loan = await fetch_one(
            """
            SELECT *
            FROM loans
            WHERE user_id = ?
              AND status IN ('active', 'late', 'pending')
            ORDER BY id DESC
            LIMIT 1
            """,
            user_id,
        )

    if not loan:
        return None

    installments = await get_loan_installments(_to_int(_safe_get(loan, "id", 0)))
    next_installment = None
    paid_count = 0
    late_count = 0
    partial_count = 0

    for item in installments:
        status = str(_safe_get(item, "status", "")).strip().lower()
        if status == "paid":
            paid_count += 1
        elif status == "late":
            late_count += 1
        elif status == "partial":
            partial_count += 1

        if next_installment is None and status != "paid":
            next_installment = item

    principal = _to_int(_safe_get(loan, "principal", 0))
    total_repay = _to_int(_safe_get(loan, "total_repay", 0))
    paid_amount = _to_int(_safe_get(loan, "paid_amount", 0))
    late_amount = _to_int(_safe_get(loan, "late_amount", 0))
    remaining_amount = _to_int(_safe_get(loan, "remaining_amount", max(0, total_repay - paid_amount)))
    contract_no = f"LN-{_to_int(_safe_get(loan, 'id', 0)):06d}"

    return {
        "loan": {
            "id": _to_int(_safe_get(loan, "id", 0)),
            "amount": principal,
            "total_repayment": total_repay,
            "monthly_installment": _to_int(_safe_get(loan, "monthly_installment", 0)),
            "remaining_amount": remaining_amount,
            "late_amount": late_amount,
            "months": _to_int(_safe_get(loan, "plan_months", _safe_get(loan, "months", 0))),
            "status": _safe_get(loan, "status", "active"),
            "contract_no": contract_no,
            "next_due_at": _safe_get(loan, "next_due_at", "غير محدد"),
        },
        "next_installment": next_installment,
        "paid_count": paid_count,
        "late_count": late_count,
        "partial_count": partial_count,
        "installments_count": len(installments),
    }


def _build_current_loan_text(statement: dict | None) -> str:
    if not statement:
        return "📜 <b>قرضي الحالي</b>\n\nلا يوجد لديك قرض نشط أو طلب قرض حالياً."

    loan = statement.get("loan") or {}
    next_installment = statement.get("next_installment") or {}

    amount = _to_int(_safe_get(loan, "amount", 0))
    total_repayment = _to_int(_safe_get(loan, "total_repayment", 0))
    monthly_installment = _to_int(_safe_get(loan, "monthly_installment", 0))
    remaining_amount = _to_int(_safe_get(loan, "remaining_amount", 0))
    late_amount = _to_int(_safe_get(loan, "late_amount", 0))
    months = _to_int(_safe_get(loan, "months", 0))
    status = _safe_text(_safe_get(loan, "status", "active"))
    contract_no = _safe_text(_safe_get(loan, "contract_no", "غير محدد"))
    next_due_at = _safe_text(_safe_get(loan, "next_due_at", "غير محدد"))

    next_no = _to_int(_safe_get(next_installment, "installment_no", 0))
    next_amount = _to_int(_safe_get(next_installment, "amount", 0))
    paid_count = _to_int(statement.get("paid_count", 0))
    late_count = _to_int(statement.get("late_count", 0))
    partial_count = _to_int(statement.get("partial_count", 0))
    installments_count = _to_int(statement.get("installments_count", 0))

    extra_next = ""
    if next_no > 0:
        extra_next = f"\n• القسط القادم: <b>#{next_no}</b>\n• قيمة القسط القادم: <b>{_fmt_points(next_amount)}</b>"

    return (
        "📜 <b>قرضي الحالي</b>\n\n"
        f"• العقد: <b>{contract_no}</b>\n"
        f"• الحالة: <b>{status}</b>\n"
        f"• مبلغ القرض: <b>{_fmt_points(amount)}</b>\n"
        f"• إجمالي السداد: <b>{_fmt_points(total_repayment)}</b>\n"
        f"• القسط الشهري: <b>{_fmt_points(monthly_installment)}</b>\n"
        f"• المدة: <b>{months}</b> شهر\n"
        f"• المتبقي: <b>{_fmt_points(remaining_amount)}</b>\n"
        f"• المتأخرات: <b>{_fmt_points(late_amount)}</b>\n"
        f"• الاستحقاق القادم: <b>{next_due_at}</b>"
        f"{extra_next}\n"
        f"• الأقساط المسددة: <b>{paid_count}/{installments_count}</b>\n"
        f"• الأقساط المتأخرة: <b>{late_count}</b>\n"
        f"• الأقساط الجزئية: <b>{partial_count}</b>"
    )


async def _notify_admin_loan_request(bot, loan_id: int) -> None:
    loan = await get_loan_with_user(loan_id)
    if not loan:
        return

    username = str(_safe_get(loan, "username", "") or "").strip()
    username_text = f"@{escape(username)}" if username else "بدون"

    text = (
        "🔔 <b>طلب قرض جديد</b>\n\n"
        f"• رقم القرض: <b>{_to_int(_safe_get(loan, 'id', 0))}</b>\n"
        f"• الاسم: <b>{_safe_name(_safe_get(loan, 'full_name', 'مستخدم'))}</b>\n"
        f"• اليوزر: <b>{username_text}</b>\n"
        f"• ID: <code>{_to_int(_safe_get(loan, 'user_id', 0))}</code>\n"
        f"• مجموع العدادات: <b>{_fmt_points(_to_int(_safe_get(loan, 'counter_value', 0)))}</b>\n"
        f"• مبلغ القرض: <b>{_fmt_points(_to_int(_safe_get(loan, 'principal', 0)))}</b>\n"
        f"• المدة: <b>{_to_int(_safe_get(loan, 'plan_months', 0))}</b> شهر\n"
        f"• النسبة: <b>{_to_float(_safe_get(loan, 'interest_rate', 0)):.1f}%</b>\n"
        f"• إجمالي السداد: <b>{_fmt_points(_to_int(_safe_get(loan, 'total_repay', 0)))}</b>\n"
        f"• القسط الشهري: <b>{_fmt_points(_to_int(_safe_get(loan, 'monthly_installment', 0)))}</b>"
    )

    await bot.send_message(
        ADMIN_ID,
        text,
        parse_mode="HTML",
        reply_markup=_owner_review_buttons(_to_int(_safe_get(loan, "id", 0))),
    )


@router.message(lambda message: (message.text or "").strip() in BACK_TEXTS)
async def back_to_main_handler(message: Message, state: FSMContext):
    await state.clear()
    is_admin = _is_admin(message.from_user.id) if message.from_user else False
    await message.answer("⬅️ تم الرجوع.", reply_markup=main_menu(is_admin=is_admin))


@router.message(Command("loan"))
@router.message(lambda message: (message.text or "").strip() in LOANS_MENU_TEXTS)
async def loans_handler(message: Message, state: FSMContext):
    if not message.from_user:
        return

    await state.clear()

    user = await get_user(message.from_user.id)
    if not user:
        await message.answer("❌ اكتب /start أولاً.")
        return

    ctx = await _get_user_loan_context(message.from_user.id)

    await message.answer(
        _build_main_text(ctx),
        reply_markup=_loan_home_buttons(),
        parse_mode="HTML",
    )


@router.callback_query(F.data == "loan:show")
async def loan_show_callback(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    if callback.message:
        await callback.message.edit_text(
            "💳 <b>اختر خطة القرض</b>\n\nاختر الخطة ثم شاهد التفاصيل أو حدد المبلغ:",
            parse_mode="HTML",
            reply_markup=_loan_plans_buttons(),
        )
    await callback.answer()


@router.callback_query(F.data == "loan:current")
async def loan_current_callback(callback: CallbackQuery):
    statement = await get_loan_statement(callback.from_user.id)
    text = _build_current_loan_text(statement)

    if callback.message:
        await callback.message.answer(text, parse_mode="HTML", reply_markup=_loan_home_buttons())
    await callback.answer()


@router.callback_query(F.data.startswith("loan:plan:"))
async def loan_plan_callback(callback: CallbackQuery):
    try:
        months = int((callback.data or "").split(":")[-1])
    except Exception:
        await callback.answer("خطة غير صالحة", show_alert=True)
        return

    if months not in LOAN_PLANS:
        await callback.answer("الخطة غير موجودة", show_alert=True)
        return

    rate = _to_float(LOAN_PLANS.get(months, 0.0))

    if callback.message:
        await callback.message.edit_text(
            f"💳 <b>خطة {months} أشهر</b>\n\n• النسبة: <b>{rate:.1f}%</b>\nاختر الآن:",
            parse_mode="HTML",
            reply_markup=_plan_action_buttons(months),
        )
    await callback.answer()


@router.callback_query(F.data.startswith("loan:amount:"))
async def loan_amount_callback(callback: CallbackQuery):
    try:
        months = int((callback.data or "").split(":")[-1])
    except Exception:
        await callback.answer("خطة غير صالحة", show_alert=True)
        return

    text = await _build_offer_text(callback.from_user.id, months, detailed=False)

    if callback.message:
        await callback.message.edit_text(text, parse_mode="HTML", reply_markup=_plan_action_buttons(months))
    await callback.answer()


@router.callback_query(F.data.startswith("loan:info:"))
async def loan_info_callback(callback: CallbackQuery):
    try:
        months = int((callback.data or "").split(":")[-1])
    except Exception:
        await callback.answer("خطة غير صالحة", show_alert=True)
        return

    text = await _build_offer_text(callback.from_user.id, months, detailed=True)

    if callback.message:
        await callback.message.edit_text(text, parse_mode="HTML", reply_markup=_plan_action_buttons(months))
    await callback.answer()


@router.callback_query(F.data.startswith("loan:pickamount:"))
async def loan_pick_amount_callback(callback: CallbackQuery, state: FSMContext):
    try:
        months = int((callback.data or "").split(":")[-1])
    except Exception:
        await callback.answer("خطة غير صالحة", show_alert=True)
        return

    ctx = await _get_user_loan_context(callback.from_user.id)

    if not ctx["has_investment"]:
        await callback.answer("لا يمكنك طلب قرض لأنك لا تملك أي عداد استثماري مفتوح", show_alert=True)
        return

    if not ctx["eligible"]:
        await callback.answer("مجموع عداداتك أقل من الحد المطلوب للقرض", show_alert=True)
        return

    max_amount = _to_int(ctx["estimated_principal"])
    min_amount = MIN_LOAN_REQUEST_AMOUNT

    await state.set_state(LoanAmountStates.waiting_custom_amount)
    await state.update_data(loan_months=months, loan_min_amount=min_amount, loan_max_amount=max_amount)

    if callback.message:
        await callback.message.answer(
            f"✍️ <b>تحديد مبلغ القرض - خطة {months} أشهر</b>\n\n"
            f"• أعلى مبلغ مسموح: <b>{_fmt_points(max_amount)}</b>\n"
            f"• أقل مبلغ مسموح: <b>{_fmt_points(min_amount)}</b>\n\n"
            "أرسل الآن المبلغ الذي تريده بالأرقام فقط.\n"
            "مثال: <code>50000</code>",
            parse_mode="HTML",
        )

    await callback.answer("أرسل المبلغ الذي تريده")


@router.message(LoanAmountStates.waiting_custom_amount)
async def custom_loan_amount_message(message: Message, state: FSMContext):
    if not message.from_user:
        return

    data = await state.get_data()
    months = _to_int(data.get("loan_months", 0))
    min_amount = _to_int(data.get("loan_min_amount", MIN_LOAN_REQUEST_AMOUNT))
    max_amount = _to_int(data.get("loan_max_amount", 0))

    amount = _to_int(message.text, -1)
    if amount <= 0:
        await message.answer("❌ أرسل مبلغ صحيح بالأرقام فقط.")
        return

    if amount < min_amount:
        await message.answer(f"❌ أقل مبلغ للقرض هو <b>{_fmt_points(min_amount)}</b> نقطة.", parse_mode="HTML")
        return

    if amount > max_amount:
        await message.answer(f"❌ أعلى مبلغ مسموح هو <b>{_fmt_points(max_amount)}</b> نقطة.", parse_mode="HTML")
        return

    rate = _to_float(LOAN_PLANS.get(months, 0.0))
    total_repay = int(round(amount * (1 + (rate / 100.0))))
    monthly_installment = int(round(total_repay / months)) if months > 0 else 0

    await state.update_data(selected_amount=amount)

    await message.answer(
        f"✅ <b>مراجعة المبلغ المطلوب</b>\n\n"
        f"• الخطة: <b>{months}</b> أشهر\n"
        f"• مبلغ القرض المطلوب: <b>{_fmt_points(amount)}</b>\n"
        f"• بالدولار: <b>{_fmt_usd_from_points(amount)}</b>\n"
        f"• بالدينار: <b>{_fmt_iqd_from_points(amount)}</b>\n"
        f"• نسبة الفائدة: <b>{rate:.1f}%</b>\n"
        f"• إجمالي السداد: <b>{_fmt_points(total_repay)}</b>\n"
        f"• القسط الشهري: <b>{_fmt_points(monthly_installment)}</b>\n\n"
        "إذا مناسب، اضغط سحب هذا القرض.",
        parse_mode="HTML",
        reply_markup=_custom_amount_confirm_buttons(months, amount),
    )


@router.callback_query(F.data.startswith("loan:submitamount:"))
async def loan_submit_custom_amount_callback(callback: CallbackQuery, state: FSMContext):
    try:
        _, _, months_str, amount_str = (callback.data or "").split(":")
        months = int(months_str)
        requested_amount = int(amount_str)
    except Exception:
        await callback.answer("بيانات غير صالحة", show_alert=True)
        return

    ctx = await _get_user_loan_context(callback.from_user.id)
    if not ctx["has_investment"]:
        await callback.answer("لا يمكنك طلب قرض لأنك لا تملك أي عداد استثماري مفتوح", show_alert=True)
        return

    if not ctx["eligible"]:
        await callback.answer("مجموع عداداتك أقل من الحد المطلوب للقرض", show_alert=True)
        return

    ok, msg, loan_id = await create_loan_request(
        callback.from_user.id,
        months,
        requested_amount=requested_amount,
    )

    await state.clear()

    if not ok:
        await callback.answer(msg, show_alert=True)
        return

    if callback.message:
        await callback.message.edit_text(
            "✅ <b>تم إرسال طلب القرض بالمبلغ المحدد</b>\n\n"
            f"• المبلغ المطلوب: <b>{_fmt_points(requested_amount)}</b>\n"
            f"{escape(msg)}\n\n"
            "سيصل الطلب إلى المالك، وعند الموافقة يتم صرفه تلقائياً.",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[[InlineKeyboardButton(text="📜 قرضي الحالي", callback_data="loan:current")]]
            ),
        )

    if loan_id:
        try:
            await add_loan_ledger(
                loan_id=loan_id,
                user_id=callback.from_user.id,
                event_type="loan_request_sent_custom_amount",
                amount=requested_amount,
                note=f"إرسال طلب قرض من الواجهة - خطة {months} أشهر - مبلغ محدد",
            )
        except Exception:
            pass

        await _notify_admin_loan_request(callback.bot, loan_id)

    await callback.answer("تم إرسال الطلب")


@router.callback_query(F.data.startswith("loan:confirm:"))
async def loan_confirm_callback(callback: CallbackQuery, state: FSMContext):
    await state.clear()

    try:
        months = int((callback.data or "").split(":")[-1])
    except Exception:
        await callback.answer("خطة غير صالحة", show_alert=True)
        return

    ctx = await _get_user_loan_context(callback.from_user.id)

    if not ctx["has_investment"]:
        await callback.answer("لا يمكنك سحب قرض لأنك لا تملك أي عداد استثماري مفتوح", show_alert=True)
        return

    if not ctx["eligible"]:
        await callback.answer("مجموع عداداتك أقل من الحد المطلوب للقرض", show_alert=True)
        return

    ok, msg, loan_id = await create_loan_request(
        callback.from_user.id,
        months,
        requested_amount=_to_int(ctx["estimated_principal"]),
    )

    if not ok:
        await callback.answer(msg, show_alert=True)
        return

    if callback.message:
        await callback.message.edit_text(
            "✅ <b>تم إرسال طلب القرض</b>\n\n"
            f"{escape(msg)}\n\n"
            "سيصل الطلب إلى المالك، وعند الموافقة يتم صرفه تلقائياً.",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[[InlineKeyboardButton(text="📜 قرضي الحالي", callback_data="loan:current")]]
            ),
        )

    if loan_id:
        try:
            await add_loan_ledger(
                loan_id=loan_id,
                user_id=callback.from_user.id,
                event_type="loan_request_sent_from_ui",
                amount=_to_int(ctx["estimated_principal"]),
                note=f"إرسال طلب قرض من الواجهة - خطة {months} أشهر",
            )
        except Exception:
            pass

        await _notify_admin_loan_request(callback.bot, loan_id)

    await callback.answer("تم إرسال الطلب")


@router.callback_query(F.data.startswith("loanadmin:approve:"))
async def admin_approve_loan_callback(callback: CallbackQuery):
    if not callback.from_user or not _is_admin(callback.from_user.id):
        await callback.answer("هذا الزر للمالك فقط", show_alert=True)
        return

    try:
        loan_id = int((callback.data or "").split(":")[-1])
    except Exception:
        await callback.answer("رقم القرض غير صالح", show_alert=True)
        return

    ok, msg = await approve_loan_request(loan_id, callback.from_user.id)
    loan = await get_loan_by_id(loan_id)

    if ok and loan:
        try:
            await callback.bot.send_message(
                _to_int(_safe_get(loan, "user_id", 0)),
                "✅ <b>تمت الموافقة على طلب قرضك</b>\n\n"
                f"• مبلغ القرض: <b>{_fmt_points(_to_int(_safe_get(loan, 'principal', 0)))}</b>\n"
                f"• المدة: <b>{_to_int(_safe_get(loan, 'plan_months', 0))}</b> شهر\n"
                f"• النسبة: <b>{_to_float(_safe_get(loan, 'interest_rate', 0)):.1f}%</b>\n"
                f"• القسط الشهري: <b>{_fmt_points(_to_int(_safe_get(loan, 'monthly_installment', 0)))}</b>\n\n"
                "تم صرف القرض إلى رصيدك تلقائياً.",
                parse_mode="HTML",
            )
        except Exception:
            pass

    if callback.message:
        await callback.message.edit_text(f"✅ <b>{escape(msg)}</b>", parse_mode="HTML")

    await callback.answer("تمت الموافقة")


@router.callback_query(F.data.startswith("loanadmin:reject:"))
async def admin_reject_loan_callback(callback: CallbackQuery):
    if not callback.from_user or not _is_admin(callback.from_user.id):
        await callback.answer("هذا الزر للمالك فقط", show_alert=True)
        return

    try:
        loan_id = int((callback.data or "").split(":")[-1])
    except Exception:
        await callback.answer("رقم القرض غير صالح", show_alert=True)
        return

    from app.services.db import reject_loan_request

    ok, msg = await reject_loan_request(loan_id, callback.from_user.id, "تم رفض القرض من قبل المالك")
    loan = await get_loan_by_id(loan_id)

    if ok and loan:
        try:
            await callback.bot.send_message(
                _to_int(_safe_get(loan, "user_id", 0)),
                "❌ <b>تم رفض طلب قرضك من قبل المالك.</b>",
                parse_mode="HTML",
            )
        except Exception:
            pass

    if callback.message:
        await callback.message.edit_text(f"❌ <b>{escape(msg)}</b>", parse_mode="HTML")

    await callback.answer("تم الرفض")


@router.callback_query(F.data == "loan:fullpay")
async def loan_fullpay_callback(callback: CallbackQuery):
    user_id = callback.from_user.id

    loan = await get_active_loan(user_id)
    if not loan:
        loan = await fetch_one(
            """
            SELECT *
            FROM loans
            WHERE user_id = ?
              AND status IN ('active', 'late')
            ORDER BY id DESC
            LIMIT 1
            """,
            user_id,
        )

    if not loan:
        await callback.answer("لا يوجد قرض نشط أو متأخر حالياً", show_alert=True)
        return

    loan_id = _to_int(_safe_get(loan, "id", 0))
    status = str(_safe_get(loan, "status", "") or "").strip().lower()

    if status not in {"active", "late"}:
        await callback.answer("هذا القرض غير قابل للإطفاء حالياً", show_alert=True)
        return

    total_repay = _to_int(_safe_get(loan, "total_repay", 0))
    paid_amount = _to_int(_safe_get(loan, "paid_amount", 0))
    late_amount = _to_int(_safe_get(loan, "late_amount", 0))
    remaining_amount = _to_int(_safe_get(loan, "remaining_amount", 0))

    if remaining_amount <= 0:
        remaining_amount = max(0, total_repay - paid_amount)

    final_amount = max(remaining_amount, remaining_amount + late_amount if late_amount > 0 else remaining_amount)

    ok, msg = await close_loan_fully(user_id, loan_id)
    if not ok:
        await callback.answer(msg or "تعذر إطفاء القرض حالياً", show_alert=True)
        return

    try:
        await callback.bot.send_message(
            ADMIN_ID,
            "🔥 <b>تم إطفاء قرض بالكامل</b>\n\n"
            f"• المستخدم: <code>{user_id}</code>\n"
            f"• رقم القرض: <b>{loan_id}</b>\n"
            f"• المبلغ المسدد: <b>{_fmt_points(final_amount)}</b>",
            parse_mode="HTML",
        )
    except Exception:
        pass

    if callback.message:
        await callback.message.edit_text(
            "✅ <b>تم إطفاء القرض بالكامل بنجاح.</b>\n\n"
            f"• رقم القرض: <b>{loan_id}</b>\n"
            f"• المبلغ المسدد: <b>{_fmt_points(final_amount)}</b>",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[
                    [InlineKeyboardButton(text="📜 قرضي الحالي", callback_data="loan:current")],
                    [InlineKeyboardButton(text="💳 عرض القروض", callback_data="loan:show")],
                ]
            ),
        )

    await callback.answer("تم الإطفاء")


@router.message(F.text == "📜 قرضي الحالي")
async def current_loan_message(message: Message):
    statement = await get_loan_statement(message.from_user.id)
    await message.answer(_build_current_loan_text(statement), parse_mode="HTML", reply_markup=_loan_home_buttons())


async def _notify_admin_due_result(bot, item: dict):
    try:
        user_id = _to_int(item.get("user_id"))
        status = str(item.get("status") or "")
        amount = _to_int(item.get("amount"))
        installment_no = _to_int(item.get("installment_no"))
        loan_id = _to_int(item.get("loan_id"))

        await bot.send_message(
            ADMIN_ID,
            "📌 <b>تحديث قرض تلقائي</b>\n\n"
            f"• المستخدم: <code>{user_id}</code>\n"
            f"• القرض: <b>{loan_id}</b>\n"
            f"• القسط: <b>{installment_no}</b>\n"
            f"• الحالة: <b>{escape(status)}</b>\n"
            f"• المبلغ: <b>{_fmt_points(amount)}</b>",
            parse_mode="HTML",
        )
    except Exception:
        pass


async def _notify_user_due_result(bot, item: dict):
    try:
        user_id = _to_int(item.get("user_id"))
        status = str(item.get("status") or "")
        amount = _to_int(item.get("amount"))
        installment_no = _to_int(item.get("installment_no"))

        if status == "paid":
            text = (
                "✅ <b>تم خصم قسط القرض تلقائياً</b>\n\n"
                f"• رقم القسط: <b>{installment_no}</b>\n"
                f"• المبلغ: <b>{_fmt_points(amount)}</b>"
            )
        elif status == "partial":
            text = (
                "⚠️ <b>تم خصم جزء من القسط تلقائياً</b>\n\n"
                f"• رقم القسط: <b>{installment_no}</b>\n"
                f"• المبلغ المخصوم: <b>{_fmt_points(amount)}</b>\n"
                "• المتبقي تم تسجيله كمتأخرات."
            )
        else:
            text = (
                "🚨 <b>تعذر خصم القسط تلقائياً</b>\n\n"
                f"• رقم القسط: <b>{installment_no}</b>\n"
                "• لا يوجد رصيد كافٍ وتم تسجيله كمتأخر."
            )

        await bot.send_message(user_id, text, parse_mode="HTML")
    except Exception:
        pass


async def _notify_user_reminder(bot, loan_row):
    try:
        user_id = _to_int(_safe_get(loan_row, "user_id", 0))
        amount = _to_int(_safe_get(loan_row, "monthly_installment", 0))
        due_at = _safe_text(_safe_get(loan_row, "next_due_at", "قريباً"))
        loan_id = _to_int(_safe_get(loan_row, "id", 0))

        await bot.send_message(
            user_id,
            "⏰ <b>تذكير بالقسط القادم</b>\n\n"
            f"• رقم القرض: <b>{loan_id}</b>\n"
            f"• قيمة القسط: <b>{_fmt_points(amount)}</b>\n"
            f"• موعد الاستحقاق: <b>{due_at}</b>",
            parse_mode="HTML",
        )
    except Exception:
        pass


async def _handle_default_and_ban(bot, item: dict):
    try:
        status = str(item.get("status") or "").strip().lower()
        if status not in {"late", "failed", "unpaid", "missed"}:
            return

        user_id = _to_int(item.get("user_id"))
        loan_id = _to_int(item.get("loan_id"))
        installment_no = _to_int(item.get("installment_no"))
        amount = _to_int(item.get("amount"))

        banned = await _ban_user_if_supported(user_id)

        await bot.send_message(
            ADMIN_ID,
            "🚫 <b>تعثر في سداد القرض</b>\n\n"
            f"• المستخدم: <code>{user_id}</code>\n"
            f"• القرض: <b>{loan_id}</b>\n"
            f"• القسط: <b>{installment_no}</b>\n"
            f"• المبلغ المتعثر: <b>{_fmt_points(amount)}</b>\n"
            f"• الحظر: <b>{'تم' if banned else 'غير متاح حالياً من db.py'}</b>",
            parse_mode="HTML",
        )
    except Exception:
        pass


async def process_due_loans(bot):
    results = await process_due_loans_system()

    if isinstance(results, list):
        for item in results:
            if isinstance(item, dict):
                await _notify_admin_due_result(bot, item)
                await _notify_user_due_result(bot, item)
                await _handle_default_and_ban(bot, item)
        return results

    return results


async def process_due_reminders(bot):
    reminders = await get_due_reminders(days_before=1)

    if isinstance(reminders, list):
        for item in reminders:
            await _notify_user_reminder(bot, item)
        return reminders

    return reminders