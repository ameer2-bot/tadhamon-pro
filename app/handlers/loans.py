from __future__ import annotations

from html import escape
from typing import Any, Optional

from aiogram import F, Router
from aiogram.filters import Command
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
    get_active_counter_value,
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

BACK_TEXTS = {"⬅️ رجوع", "⬅️ رجوع للقائمة الرئيسية", "رجوع"}
LOANS_MENU_TEXTS = {"🏦 القروض", "💳 القروض", "القروض", "/loan"}


# =========================================================
# أدوات عامة
# =========================================================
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


# =========================================================
# الأزرار
# =========================================================
def _loan_home_buttons() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="💳 عرض القروض", callback_data="loan:show"),
                InlineKeyboardButton(text="📜 قرضي الحالي", callback_data="loan:current"),
            ],
            [
                InlineKeyboardButton(text="🔥 إطفاء القرض", callback_data="loan:fullpay"),
            ],
        ]
    )


def _loan_plans_buttons() -> InlineKeyboardMarkup:
    rows = []
    for months, rate in LOAN_PLANS.items():
        rows.append(
            [
                InlineKeyboardButton(
                    text=f"{months} أشهر - {rate:.1f}%",
                    callback_data=f"loan:plan:{months}",
                )
            ]
        )

    rows.append([InlineKeyboardButton(text="📜 قرضي الحالي", callback_data="loan:current")])
    rows.append([InlineKeyboardButton(text="🔥 إطفاء القرض", callback_data="loan:fullpay")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _plan_action_buttons(months: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="💰 مبلغ القرض", callback_data=f"loan:amount:{months}"),
                InlineKeyboardButton(text="📘 معلومات القرض", callback_data=f"loan:info:{months}"),
            ],
            [
                InlineKeyboardButton(text="✅ تأكيد القرض", callback_data=f"loan:confirm:{months}"),
            ],
            [
                InlineKeyboardButton(text="⬅️ رجوع", callback_data="loan:show"),
            ],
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


# =========================================================
# سياق المستخدم
# =========================================================
async def _get_user_loan_context(user_id: int) -> dict[str, Any]:
    min_counter = _to_int(await get_setting("loan_min_counter", 5000))
    loan_factor = _to_int(await get_setting("loan_factor", 90))
    active_counter = await get_active_counter_value(user_id)

    eligible = active_counter >= min_counter
    offer = calculate_loan_offer(active_counter, 6, loan_factor) if eligible else {
        "principal": 0,
        "counter_value": active_counter,
    }

    return {
        "eligible": eligible,
        "active_counter": active_counter,
        "min_counter": min_counter,
        "loan_factor": loan_factor,
        "estimated_principal": _to_int(offer.get("principal", 0)),
    }


async def _build_offer_text(user_id: int, months: int, detailed: bool = False) -> str:
    ctx = await _get_user_loan_context(user_id)

    if not ctx["eligible"]:
        return (
            "📘 <b>معلومات القرض</b>\n\n"
            f"• الحد الأدنى للتأهل: <b>{_fmt_points(ctx['min_counter'])}</b>\n"
            f"• عدادك الحالي: <b>{_fmt_points(ctx['active_counter'])}</b>\n\n"
            "❌ أنت غير مؤهل حالياً للحصول على قرض.\n"
            "قم بترقية العداد ثم أعد المحاولة."
        )

    offer = calculate_loan_offer(
        ctx["active_counter"],
        months,
        ctx["loan_factor"],
    )

    if detailed:
        return (
            f"📘 <b>معلومات قرض {months} أشهر</b>\n\n"
            f"• العداد المعتمد: <b>{_fmt_points(offer['counter_value'])}</b>\n"
            f"• مبلغ القرض: <b>{_fmt_points(offer['principal'])}</b>\n"
            f"• بالدولار: <b>{_fmt_usd_from_points(offer['principal'])}</b>\n"
            f"• بالدينار: <b>{_fmt_iqd_from_points(offer['principal'])}</b>\n"
            f"• نسبة الفائدة: <b>{_to_float(offer['interest_rate']):.1f}%</b>\n"
            f"• إجمالي السداد: <b>{_fmt_points(offer['total_repay'])}</b>\n"
            f"• القسط الشهري: <b>{_fmt_points(offer['monthly_installment'])}</b>\n"
            f"• عدد الأشهر: <b>{offer['months']}</b>\n"
            "• إرسال الطلب: <b>يتم للمالك أولاً</b>\n"
            "• الصرف: <b>يتم تلقائياً بعد الموافقة</b>\n"
            "• الاستقطاع: <b>تلقائي كل 30 يوم</b>\n"
            "• الإطفاء الكامل: <b>متوفر من زر إطفاء القرض</b>"
        )

    return (
        f"💰 <b>مبلغ القرض لخطة {months} أشهر</b>\n\n"
        f"• العداد الحالي: <b>{_fmt_points(offer['counter_value'])}</b>\n"
        f"• مبلغ القرض: <b>{_fmt_points(offer['principal'])}</b>\n"
        f"• بالدولار: <b>{_fmt_usd_from_points(offer['principal'])}</b>\n"
        f"• بالدينار: <b>{_fmt_iqd_from_points(offer['principal'])}</b>\n"
        f"• الفائدة: <b>{_to_float(offer['interest_rate']):.1f}%</b>\n"
        f"• القسط الشهري: <b>{_fmt_points(offer['monthly_installment'])}</b>"
    )


def _build_main_text(active_value: int, min_counter: int) -> str:
    text = [
        "🏦 <b>القروض البنكية</b>",
        "",
        "اختر الخطة المناسبة لك، ثم:",
        "• شاهد مبلغ القرض",
        "• اقرأ معلومات القرض",
        "• أكد طلب القرض",
        "",
        "بعدها يصل الطلب للمالك للموافقة أو الرفض.",
        "وعند الموافقة يتم صرف القرض تلقائيًا.",
        "",
        "الخطط المتاحة:",
        "• 6 أشهر — 4.0%",
        "• 8 أشهر — 5.5%",
        "• 10 أشهر — 7.0%",
        "• 12 شهر — 9.0%",
        "• 15 شهر — 12.0%",
    ]

    if active_value < min_counter:
        text += [
            "",
            "⚠️ <b>أنت غير مؤهل حالياً</b>",
            f"• الحد الأدنى للتأهل: <b>{_fmt_points(min_counter)}</b>",
            f"• عدادك الحالي: <b>{_fmt_points(active_value)}</b>",
        ]

    return "\n".join(text)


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
            (user_id,),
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
            "months": _to_int(_safe_get(loan, "plan_months", 0)),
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
        return (
            "📜 <b>قرضي الحالي</b>\n\n"
            "لا يوجد لديك قرض نشط أو طلب قرض حالياً."
        )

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
        extra_next = (
            f"\n• القسط القادم: <b>#{next_no}</b>"
            f"\n• قيمة القسط القادم: <b>{_fmt_points(next_amount)}</b>"
        )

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


# =========================================================
# إشعار المالك
# =========================================================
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
        f"• العداد: <b>{_fmt_points(_to_int(_safe_get(loan, 'counter_value', 0)))}</b>\n"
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


# =========================================================
# أوامر ورسائل
# =========================================================
@router.message(lambda message: (message.text or "").strip() in BACK_TEXTS)
async def back_to_main_handler(message: Message):
    is_admin = _is_admin(message.from_user.id) if message.from_user else False
    await message.answer(
        "⬅️ تم الرجوع.",
        reply_markup=main_menu(is_admin=is_admin),
    )


@router.message(Command("loan"))
@router.message(lambda message: (message.text or "").strip() in LOANS_MENU_TEXTS)
async def loans_handler(message: Message):
    if not message.from_user:
        return

    user = await get_user(message.from_user.id)
    if not user:
        await message.answer("❌ اكتب /start أولاً.")
        return

    ctx = await _get_user_loan_context(message.from_user.id)

    await message.answer(
        _build_main_text(ctx["active_counter"], ctx["min_counter"]),
        reply_markup=_loan_home_buttons(),
        parse_mode="HTML",
    )


# =========================================================
# الواجهة الرئيسية
# =========================================================
@router.callback_query(F.data == "loan:show")
async def loan_show_callback(callback: CallbackQuery):
    if callback.message:
        await callback.message.edit_text(
            "💳 <b>اختر خطة القرض</b>\n\nاختر النسبة التي تريدها:",
            parse_mode="HTML",
            reply_markup=_loan_plans_buttons(),
        )
    await callback.answer()


@router.callback_query(F.data == "loan:current")
async def loan_current_callback(callback: CallbackQuery):
    if not callback.from_user:
        await callback.answer()
        return

    statement = await get_loan_statement(callback.from_user.id)
    text = _build_current_loan_text(statement)

    if callback.message:
        await callback.message.answer(
            text,
            parse_mode="HTML",
            reply_markup=_loan_home_buttons(),
        )
    await callback.answer()


@router.callback_query(F.data.startswith("loan:plan:"))
async def loan_plan_callback(callback: CallbackQuery):
    if not callback.from_user:
        await callback.answer()
        return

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
            (
                f"💳 <b>خطة {months} أشهر</b>\n\n"
                f"• النسبة: <b>{rate:.1f}%</b>\n"
                "اختر الآن:"
            ),
            parse_mode="HTML",
            reply_markup=_plan_action_buttons(months),
        )
    await callback.answer()


@router.callback_query(F.data.startswith("loan:amount:"))
async def loan_amount_callback(callback: CallbackQuery):
    if not callback.from_user:
        await callback.answer()
        return

    try:
        months = int((callback.data or "").split(":")[-1])
    except Exception:
        await callback.answer("خطة غير صالحة", show_alert=True)
        return

    text = await _build_offer_text(callback.from_user.id, months, detailed=False)

    if callback.message:
        await callback.message.edit_text(
            text,
            parse_mode="HTML",
            reply_markup=_plan_action_buttons(months),
        )
    await callback.answer()


@router.callback_query(F.data.startswith("loan:info:"))
async def loan_info_callback(callback: CallbackQuery):
    if not callback.from_user:
        await callback.answer()
        return

    try:
        months = int((callback.data or "").split(":")[-1])
    except Exception:
        await callback.answer("خطة غير صالحة", show_alert=True)
        return

    text = await _build_offer_text(callback.from_user.id, months, detailed=True)

    if callback.message:
        await callback.message.edit_text(
            text,
            parse_mode="HTML",
            reply_markup=_plan_action_buttons(months),
        )
    await callback.answer()


@router.callback_query(F.data.startswith("loan:confirm:"))
async def loan_confirm_callback(callback: CallbackQuery):
    if not callback.from_user:
        await callback.answer()
        return

    try:
        months = int((callback.data or "").split(":")[-1])
    except Exception:
        await callback.answer("خطة غير صالحة", show_alert=True)
        return

    ok, msg, loan_id = await create_loan_request(callback.from_user.id, months)

    if not ok:
        await callback.answer(msg, show_alert=True)
        return

    if callback.message:
        await callback.message.edit_text(
            (
                "✅ <b>تم إرسال طلب القرض</b>\n\n"
                f"{escape(msg)}\n\n"
                "سيصل الطلب إلى المالك، وعند الموافقة يتم صرفه تلقائيًا."
            ),
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[
                    [InlineKeyboardButton(text="📜 قرضي الحالي", callback_data="loan:current")]
                ]
            ),
        )

    if loan_id:
        try:
            await add_loan_ledger(
                loan_id=loan_id,
                user_id=callback.from_user.id,
                event_type="loan_request_sent_from_ui",
                amount=0,
                note=f"إرسال طلب قرض من الواجهة - خطة {months} أشهر",
            )
        except Exception:
            pass

        await _notify_admin_loan_request(callback.bot, loan_id)

    await callback.answer("تم إرسال الطلب")


# =========================================================
# موافقة / رفض المالك
# =========================================================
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
                (
                    "✅ <b>تمت الموافقة على طلب قرضك</b>\n\n"
                    f"• مبلغ القرض: <b>{_fmt_points(_to_int(_safe_get(loan, 'principal', 0)))}</b>\n"
                    f"• المدة: <b>{_to_int(_safe_get(loan, 'plan_months', 0))}</b> شهر\n"
                    f"• النسبة: <b>{_to_float(_safe_get(loan, 'interest_rate', 0)):.1f}%</b>\n"
                    f"• القسط الشهري: <b>{_fmt_points(_to_int(_safe_get(loan, 'monthly_installment', 0)))}</b>\n\n"
                    "تم صرف القرض إلى رصيدك تلقائيًا."
                ),
                parse_mode="HTML",
            )
        except Exception:
            pass

    if callback.message:
        await callback.message.edit_text(
            f"✅ <b>{escape(msg)}</b>",
            parse_mode="HTML",
        )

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
        await callback.message.edit_text(
            f"❌ <b>{escape(msg)}</b>",
            parse_mode="HTML",
        )

    await callback.answer("تم الرفض")


# =========================================================
# إطفاء القرض
# =========================================================
@router.callback_query(F.data == "loan:fullpay")
async def loan_fullpay_callback(callback: CallbackQuery):
    if not callback.from_user:
        await callback.answer()
        return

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
            (user_id,),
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

    final_amount = remaining_amount
    if late_amount > 0 and late_amount > remaining_amount:
        final_amount = remaining_amount + late_amount

    ok, msg = await close_loan_fully(user_id, loan_id)
    if not ok:
        await callback.answer(msg or "تعذر إطفاء القرض حالياً", show_alert=True)
        return

    try:
        await callback.bot.send_message(
            ADMIN_ID,
            (
                "🔥 <b>تم إطفاء قرض بالكامل</b>\n\n"
                f"• المستخدم: <code>{user_id}</code>\n"
                f"• رقم القرض: <b>{loan_id}</b>\n"
                f"• المبلغ المسدد: <b>{_fmt_points(final_amount)}</b>"
            ),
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


# =========================================================
# رسائل نصية مباشرة
# =========================================================
@router.message(F.text == "📜 قرضي الحالي")
async def current_loan_message(message: Message):
    if not message.from_user:
        return

    statement = await get_loan_statement(message.from_user.id)
    await message.answer(
        _build_current_loan_text(statement),
        parse_mode="HTML",
        reply_markup=_loan_home_buttons(),
    )


# =========================================================
# المهام التلقائية
# =========================================================
async def _notify_admin_due_result(bot, item: dict):
    try:
        user_id = _to_int(item.get("user_id"))
        status = str(item.get("status") or "")
        amount = _to_int(item.get("amount"))
        installment_no = _to_int(item.get("installment_no"))
        loan_id = _to_int(item.get("loan_id"))

        text = (
            "📌 <b>تحديث قرض تلقائي</b>\n\n"
            f"• المستخدم: <code>{user_id}</code>\n"
            f"• القرض: <b>{loan_id}</b>\n"
            f"• القسط: <b>{installment_no}</b>\n"
            f"• الحالة: <b>{escape(status)}</b>\n"
            f"• المبلغ: <b>{_fmt_points(amount)}</b>"
        )
        await bot.send_message(ADMIN_ID, text, parse_mode="HTML")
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
                "✅ <b>تم خصم قسط القرض تلقائيًا</b>\n\n"
                f"• رقم القسط: <b>{installment_no}</b>\n"
                f"• المبلغ: <b>{_fmt_points(amount)}</b>"
            )
        elif status == "partial":
            text = (
                "⚠️ <b>تم خصم جزء من القسط تلقائيًا</b>\n\n"
                f"• رقم القسط: <b>{installment_no}</b>\n"
                f"• المبلغ المخصوم: <b>{_fmt_points(amount)}</b>\n"
                "• المتبقي تم تسجيله كمتأخرات."
            )
        else:
            text = (
                "🚨 <b>تعذر خصم القسط تلقائيًا</b>\n\n"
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
        due_at = _safe_text(_safe_get(loan_row, "next_due_at", "قريبًا"))
        loan_id = _to_int(_safe_get(loan_row, "id", 0))

        text = (
            "⏰ <b>تذكير بالقسط القادم</b>\n\n"
            f"• رقم القرض: <b>{loan_id}</b>\n"
            f"• قيمة القسط: <b>{_fmt_points(amount)}</b>\n"
            f"• موعد الاستحقاق: <b>{due_at}</b>"
        )
        await bot.send_message(user_id, text, parse_mode="HTML")
    except Exception:
        pass


async def process_due_loans(bot):
    results = await process_due_loans_system()

    if isinstance(results, list):
        for item in results:
            if isinstance(item, dict):
                await _notify_admin_due_result(bot, item)
                await _notify_user_due_result(bot, item)
        return results

    return results


async def process_due_reminders(bot):
    reminders = await get_due_reminders(days_before=1)

    if isinstance(reminders, list):
        for item in reminders:
            await _notify_user_reminder(bot, item)
        return reminders

    return reminders