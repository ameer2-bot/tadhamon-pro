from __future__ import annotations

from html import escape
from typing import Any

from aiogram import F, Router
from aiogram.types import Message

from app.keyboards import main_menu, profile_menu
from app.services.db import (
    get_active_loan,
    get_investments_summary,
    get_pending_withdrawal,
    get_referrals_count,
    get_user,
)

router = Router()

ADMIN_ID = 6801424999

POINTS_PER_USD = 5000
IQD_PER_USD = 1320

PROFILE_TEXTS = {"👤 حسابي", "👤 ملفي الشخصي"}
KYC_TEXTS = {"🪪 توثيق الحساب"}
MOVEMENTS_TEXTS = {"📜 سجل الحركات"}
PROFITS_TEXTS = {"📈 سجل الأرباح"}
NOTIFICATIONS_TEXTS = {"🔔 إشعاراتي"}
SECURITY_TEXTS = {"🛡 أمان الحساب"}

BACK_TEXTS = {"⬅️ رجوع", "⬅️ رجوع للقائمة الرئيسية", "رجوع"}


# =========================================================
# أدوات عامة
# =========================================================
def _is_admin(user_id: int) -> bool:
    try:
        return int(user_id) == int(ADMIN_ID)
    except Exception:
        return False


def _to_int(value: Any, default: int = 0) -> int:
    try:
        if isinstance(value, str):
            value = value.replace(",", "").replace(" ", "")
        return int(float(value or 0))
    except Exception:
        return default


def _fmt_points(value: Any) -> str:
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


def _safe_get(row: Any, key: str, default: Any = 0):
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


def _username_text(username: str | None) -> str:
    text = str(username or "").strip()
    return f"@{escape(text)}" if text else "بدون يوزر"


def _section(title: str, body: str) -> str:
    return f"━━━━━━━━━━━━━━━\n<b>{title}</b>\n\n{body}"


def _available_balance(balance: int, locked_balance: int) -> int:
    value = _to_int(balance) - _to_int(locked_balance)
    return value if value > 0 else 0


# =========================================================
# حالات النصوص
# =========================================================
def _loan_status_text(active_loan) -> str:
    if not active_loan:
        return "لا يوجد قرض نشط"

    status = str(_safe_get(active_loan, "status", "active")).strip().lower()
    mapping = {
        "pending": "قيد الانتظار",
        "active": "نشط",
        "late": "متأخر",
        "closed": "مغلق",
        "rejected": "مرفوض",
    }
    return mapping.get(status, "غير معروف")


def _withdraw_status_text(pending_withdrawal) -> str:
    if not pending_withdrawal:
        return "لا يوجد طلب سحب مفتوح"

    status = str(_safe_get(pending_withdrawal, "status", "pending")).strip().lower()
    mapping = {
        "pending": "قيد الانتظار",
        "processing": "قيد المعالجة",
        "paid": "مدفوع",
        "failed": "مرفوض",
        "rejected": "مرفوض",
    }
    return mapping.get(status, "غير معروف")


# =========================================================
# بناء النصوص
# =========================================================
def _build_profile_text(
    *,
    full_name: str,
    username: str | None,
    user_id: int,
    balance: int,
    locked_balance: int,
    available_balance: int,
    total_invested: int,
    total_profit: int,
    total_withdrawn: int,
    active_value: int,
    referrals_count: int,
    active_loan,
    pending_withdrawal,
) -> str:
    intro = (
        f"👤 <b>الملف الشخصي | {escape(full_name)}</b>\n\n"
        "مرحباً بك في مركز حسابك داخل التضامن.\n"
        "هنا تجد ملخصاً احترافياً لحالتك المالية والاستثمارية داخل النظام."
    )

    basic_info = _section(
        "📌 بياناتك الأساسية",
        (
            f"• الاسم: <b>{escape(full_name)}</b>\n"
            f"• اليوزر: <b>{_username_text(username)}</b>\n"
            f"• ID: <code>{user_id}</code>"
        ),
    )

    balances = _section(
        "💳 الأرصدة الحالية",
        (
            f"• الرصيد الحالي: <b>{_fmt_points(balance)}</b> نقطة | <b>{_fmt_usd_from_points(balance)}</b> | <b>{_fmt_iqd_from_points(balance)}</b>\n"
            f"• الرصيد المحجوز: <b>{_fmt_points(locked_balance)}</b> نقطة | <b>{_fmt_usd_from_points(locked_balance)}</b>\n"
            f"• الرصيد المتاح: <b>{_fmt_points(available_balance)}</b> نقطة | <b>{_fmt_usd_from_points(available_balance)}</b>"
        ),
    )

    invest = _section(
        "🏦 وضعك الاستثماري",
        (
            f"• العداد النشط الحالي: <b>{_fmt_points(active_value)}</b> نقطة\n"
            f"• إجمالي الاستثمار: <b>{_fmt_points(total_invested)}</b> نقطة\n"
            f"• إجمالي الأرباح: <b>{_fmt_points(total_profit)}</b> نقطة\n"
            f"• عائد 30 يوم على عدادك الحالي: <b>{_fmt_points(active_value * 30)}</b> نقطة"
        ),
    )

    finance = _section(
        "📊 حالتك المالية",
        (
            f"• إجمالي السحوبات: <b>{_fmt_points(total_withdrawn)}</b> نقطة\n"
            f"• الإحالات المسجلة: <b>{_fmt_points(referrals_count)}</b>\n"
            f"• حالة القرض: <b>{_loan_status_text(active_loan)}</b>\n"
            f"• حالة السحب: <b>{_withdraw_status_text(pending_withdrawal)}</b>"
        ),
    )

    smart_tip = _build_smart_tip(
        balance=balance,
        available_balance=available_balance,
        active_value=active_value,
        total_profit=total_profit,
        referrals_count=referrals_count,
        active_loan=active_loan,
    )

    return "\n\n".join([intro, basic_info, balances, invest, finance, smart_tip])


def _build_smart_tip(
    *,
    balance: int,
    available_balance: int,
    active_value: int,
    total_profit: int,
    referrals_count: int,
    active_loan,
) -> str:
    if active_loan:
        return (
            "🧠 <b>توجيه ذكي</b>\n\n"
            "لديك قرض نشط حالياً، لذلك الأفضل متابعة التزاماتك أولاً والمحافظة على توازن الحساب."
        )

    if active_value <= 0 and balance < 10_000:
        return (
            "🧠 <b>توجيه ذكي</b>\n\n"
            "حسابك ما زال في مرحلة البناء الأولى. ركّز على الهدية اليومية والإحالات ثم ابدأ بأول عداد استثماري."
        )

    if active_value <= 0 and balance >= 10_000:
        return (
            "🧠 <b>توجيه ذكي</b>\n\n"
            "رصيدك بدأ يتحرك بشكل جيد. هذه مرحلة مناسبة للدخول إلى الاستثمار وبدء أول عداد."
        )

    if active_value > 0 and available_balance < 50_000:
        return (
            "🧠 <b>توجيه ذكي</b>\n\n"
            "أنت داخل المسار الصحيح. استمر بتجميع الأرباح وراجع الترقية القادمة لرفع عائدك اليومي."
        )

    if total_profit > 0 and referrals_count > 0:
        return (
            "🧠 <b>توجيه ذكي</b>\n\n"
            "حسابك نشط ماليًا وإحالياً. استمر بموازنة الأرباح مع التوسّع الذكي داخل النظام."
        )

    return (
        "🧠 <b>توجيه ذكي</b>\n\n"
        "تابع حسابك بشكل مستمر، ووازن بين الرصيد، الاستثمار، والسحب حتى تحافظ على نمو قوي ومتوازن."
    )


def _build_movements_text(
    *,
    balance: int,
    locked_balance: int,
    available_balance: int,
    total_invested: int,
    total_profit: int,
    total_withdrawn: int,
    referrals_count: int,
) -> str:
    return (
        "📜 <b>سجل الحركات المختصر</b>\n\n"
        f"• الرصيد الحالي: <b>{_fmt_points(balance)}</b> نقطة\n"
        f"• الرصيد المحجوز: <b>{_fmt_points(locked_balance)}</b> نقطة\n"
        f"• الرصيد المتاح: <b>{_fmt_points(available_balance)}</b> نقطة\n"
        f"• إجمالي الاستثمار: <b>{_fmt_points(total_invested)}</b> نقطة\n"
        f"• إجمالي الأرباح: <b>{_fmt_points(total_profit)}</b> نقطة\n"
        f"• إجمالي السحوبات: <b>{_fmt_points(total_withdrawn)}</b> نقطة\n"
        f"• إجمالي الإحالات: <b>{_fmt_points(referrals_count)}</b>\n\n"
        "📌 هذا عرض مختصر، ويمكن لاحقاً ربطه بسجل تفصيلي كامل للحساب."
    )


def _build_profits_text(
    *,
    active_value: int,
    total_profit: int,
    total_invested: int,
) -> str:
    monthly_current = active_value * 30
    ratio = 0.0
    try:
        if total_invested > 0:
            ratio = (float(total_profit) / float(total_invested)) * 100.0
    except Exception:
        ratio = 0.0

    return (
        "📈 <b>سجل الأرباح</b>\n\n"
        f"• الربح اليومي الحالي: <b>{_fmt_points(active_value)}</b> نقطة\n"
        f"• عائد 30 يوم على عدادك الحالي: <b>{_fmt_points(monthly_current)}</b> نقطة\n"
        f"• إجمالي الأرباح المسجلة: <b>{_fmt_points(total_profit)}</b> نقطة\n"
        f"• إجمالي الاستثمار المسجل: <b>{_fmt_points(total_invested)}</b> نقطة\n"
        f"• نسبة الأرباح إلى الاستثمار: <b>{ratio:.2f}%</b>\n\n"
        "💡 الأرباح داخل التضامن تتحسن كلما ارتفع عدادك الاستثماري."
    )


def _build_notifications_text() -> str:
    return (
        "🔔 <b>إشعاراتي</b>\n\n"
        "هذا القسم سيكون مخصصاً لعرض إشعاراتك المهمة داخل البوت، مثل:\n"
        "• إشعارات الاستثمار\n"
        "• إشعارات القروض\n"
        "• إشعارات السحب\n"
        "• إشعارات التوثيق\n"
        "• التحديثات المهمة من الإدارة\n\n"
        "📌 حالياً يتم تجهيز هذا القسم لربطه بنظام الإشعارات الكامل."
    )


def _build_security_text(username: str | None) -> str:
    return (
        "🛡 <b>أمان الحساب</b>\n\n"
        f"• اسم العرض الحالي: <b>{_username_text(username)}</b>\n"
        "• حسابك مرتبط بمعرف تيليجرام الخاص بك\n"
        "• لا تشارك بياناتك أو أي إثباتات خاصة مع أي جهة غير رسمية\n"
        "• عند تفعيل التوثيق، ستظهر حالة الحماية بشكل أوضح داخل هذا القسم\n\n"
        "🔐 الحفاظ على بياناتك بشكل صحيح يساعد على بقاء حسابك آمناً."
    )


def _build_kyc_text() -> str:
    return (
        "🪪 <b>توثيق الحساب</b>\n\n"
        "يمكنك من هذا القسم رفع بيانات التوثيق عند تفعيل النظام الكامل، مثل:\n"
        "• الهوية الوطنية\n"
        "• بطاقة الأحوال\n"
        "• مراجعة حالة الطلب\n\n"
        "📌 هذا القسم مهيأ الآن للربط النهائي مع نظام التوثيق داخل البوت."
    )


# =========================================================
# جلب البيانات
# =========================================================
async def _get_profile_context(user_id: int) -> dict[str, Any]:
    user = await get_user(user_id)
    summary = await get_investments_summary(user_id)
    active_loan = await get_active_loan(user_id)
    pending_withdrawal = await get_pending_withdrawal(user_id)
    referrals_count = await get_referrals_count(user_id)

    user = user or {}
    summary = summary or {}

    balance = _to_int(_safe_get(user, "balance", 0))
    locked_balance = _to_int(_safe_get(user, "locked_balance", 0))
    available_balance = _available_balance(balance, locked_balance)

    active_value = _to_int(_safe_get(summary, "active_value", 0))
    if active_value <= 0:
        active_value = _to_int(_safe_get(summary, "highest_counter", 0))

    total_invested = _to_int(_safe_get(user, "total_invested", 0))
    if total_invested <= 0:
        total_invested = _to_int(_safe_get(summary, "total_invested", 0))

    total_profit = _to_int(_safe_get(user, "total_profit", 0))
    total_withdrawn = _to_int(_safe_get(user, "total_withdrawn", 0))
    if total_withdrawn <= 0:
        total_withdrawn = _to_int(_safe_get(user, "total_withdraw", 0))

    return {
        "user": user,
        "summary": summary,
        "active_loan": active_loan,
        "pending_withdrawal": pending_withdrawal,
        "referrals_count": _to_int(referrals_count, 0),
        "balance": balance,
        "locked_balance": locked_balance,
        "available_balance": available_balance,
        "total_invested": total_invested,
        "total_profit": total_profit,
        "total_withdrawn": total_withdrawn,
        "active_value": active_value,
    }


# =========================================================
# المعالجات
# =========================================================
@router.message(lambda message: (message.text or "").strip() in BACK_TEXTS)
async def back_to_main_handler(message: Message):
    is_admin = _is_admin(message.from_user.id) if message.from_user else False
    await message.answer(
        "⬅️ تم الرجوع إلى القائمة الرئيسية.",
        reply_markup=main_menu(is_admin=is_admin),
    )


@router.message(lambda message: (message.text or "").strip() in PROFILE_TEXTS)
async def profile_handler(message: Message):
    if not message.from_user:
        return

    context = await _get_profile_context(message.from_user.id)
    user = context["user"]

    if not user:
        await message.answer("❌ لم يتم العثور على حسابك. اكتب /start أولاً.")
        return

    is_admin = _is_admin(message.from_user.id)

    await message.answer(
        _build_profile_text(
            full_name=str(message.from_user.full_name or "مستخدم"),
            username=message.from_user.username,
            user_id=message.from_user.id,
            balance=context["balance"],
            locked_balance=context["locked_balance"],
            available_balance=context["available_balance"],
            total_invested=context["total_invested"],
            total_profit=context["total_profit"],
            total_withdrawn=context["total_withdrawn"],
            active_value=context["active_value"],
            referrals_count=context["referrals_count"],
            active_loan=context["active_loan"],
            pending_withdrawal=context["pending_withdrawal"],
        ),
        reply_markup=profile_menu(is_admin=is_admin),
        parse_mode="HTML",
    )


@router.message(lambda message: (message.text or "").strip() in KYC_TEXTS)
async def profile_kyc_handler(message: Message):
    if not message.from_user:
        return

    is_admin = _is_admin(message.from_user.id)

    await message.answer(
        _build_kyc_text(),
        reply_markup=profile_menu(is_admin=is_admin),
        parse_mode="HTML",
    )


@router.message(lambda message: (message.text or "").strip() in MOVEMENTS_TEXTS)
async def profile_movements_handler(message: Message):
    if not message.from_user:
        return

    context = await _get_profile_context(message.from_user.id)
    user = context["user"]

    if not user:
        await message.answer("❌ لم يتم العثور على حسابك. اكتب /start أولاً.")
        return

    is_admin = _is_admin(message.from_user.id)

    await message.answer(
        _build_movements_text(
            balance=context["balance"],
            locked_balance=context["locked_balance"],
            available_balance=context["available_balance"],
            total_invested=context["total_invested"],
            total_profit=context["total_profit"],
            total_withdrawn=context["total_withdrawn"],
            referrals_count=context["referrals_count"],
        ),
        reply_markup=profile_menu(is_admin=is_admin),
        parse_mode="HTML",
    )


@router.message(lambda message: (message.text or "").strip() in PROFITS_TEXTS)
async def profile_profits_handler(message: Message):
    if not message.from_user:
        return

    context = await _get_profile_context(message.from_user.id)
    user = context["user"]

    if not user:
        await message.answer("❌ لم يتم العثور على حسابك. اكتب /start أولاً.")
        return

    is_admin = _is_admin(message.from_user.id)

    await message.answer(
        _build_profits_text(
            active_value=context["active_value"],
            total_profit=context["total_profit"],
            total_invested=context["total_invested"],
        ),
        reply_markup=profile_menu(is_admin=is_admin),
        parse_mode="HTML",
    )


@router.message(lambda message: (message.text or "").strip() in NOTIFICATIONS_TEXTS)
async def profile_notifications_handler(message: Message):
    if not message.from_user:
        return

    is_admin = _is_admin(message.from_user.id)

    await message.answer(
        _build_notifications_text(),
        reply_markup=profile_menu(is_admin=is_admin),
        parse_mode="HTML",
    )


@router.message(lambda message: (message.text or "").strip() in SECURITY_TEXTS)
async def profile_security_handler(message: Message):
    if not message.from_user:
        return

    is_admin = _is_admin(message.from_user.id)
    username = message.from_user.username

    await message.answer(
        _build_security_text(username),
        reply_markup=profile_menu(is_admin=is_admin),
        parse_mode="HTML",
    )