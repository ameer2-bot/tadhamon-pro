from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

from aiogram import F, Router
from aiogram.types import Message

from app.keyboards import daily_gift_menu, main_menu
from app.services.db import can_claim_daily_gift, claim_daily_gift, get_daily_gift, get_setting

router = Router()

ADMIN_ID = 6801424999
DEFAULT_DAILY_GIFT_POINTS = 250

DAILY_GIFT_TEXTS = {
    "🎁 الهدية اليومية",
    "🎁 استلام الهدية اليومية",
}

GIFT_LOG_TEXTS = {
    "📜 سجل الهدايا",
}

ACTIVITY_BONUS_TEXTS = {
    "🔥 مكافآت النشاط",
}

NEXT_GIFT_TIME_TEXTS = {
    "⏰ وقت الهدية القادمة",
}

BACK_TEXTS = {
    "⬅️ رجوع",
    "⬅️ رجوع للقائمة الرئيسية",
    "رجوع",
}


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


async def _gift_points() -> int:
    try:
        value = await get_setting("daily_gift_points", DEFAULT_DAILY_GIFT_POINTS)
        amount = _to_int(value, DEFAULT_DAILY_GIFT_POINTS)
        return amount if amount > 0 else DEFAULT_DAILY_GIFT_POINTS
    except Exception:
        return DEFAULT_DAILY_GIFT_POINTS


def _parse_datetime(value):
    if not value:
        return None

    if isinstance(value, datetime):
        return value

    try:
        text = str(value).strip()
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        return datetime.fromisoformat(text)
    except Exception:
        return None


def _format_seconds(total_seconds: int) -> str:
    total_seconds = max(int(total_seconds or 0), 0)

    hours = total_seconds // 3600
    minutes = (total_seconds % 3600) // 60
    seconds = total_seconds % 60

    return f"{hours:02d}:{minutes:02d}:{seconds:02d}"


def _format_remaining_from_datetime(next_claim_at) -> str:
    dt = _parse_datetime(next_claim_at)

    if not dt:
        return "غير محدد"

    try:
        if dt.tzinfo:
            now = datetime.now(dt.tzinfo)
        else:
            now = datetime.now()

        delta = dt - now
        return _format_seconds(int(delta.total_seconds()))
    except Exception:
        return "غير محدد"


def _remaining_from_gift_row(gift_row, hours: int = 24) -> str:
    if not gift_row:
        return "جاهزة الآن ✅"

    last_claim = None

    try:
        last_claim = gift_row["last_claim_at"]
    except Exception:
        try:
            last_claim = gift_row.get("last_claim_at")
        except Exception:
            last_claim = None

    dt = _parse_datetime(last_claim)
    if not dt:
        return "جاهزة الآن ✅"

    next_time = dt + timedelta(hours=hours)
    return _format_remaining_from_datetime(next_time)


def _clean_wait_text(text: str) -> str:
    value = str(text or "").strip()
    if not value:
        return "غير محدد"

    replacements = [
        "يمكنك المحاولة لاحقًا.",
        "يمكنك الاستلام بعد",
        "يمكنك المطالبة بعد",
        "الوقت المتبقي:",
    ]

    for item in replacements:
        value = value.replace(item, "")

    value = value.strip(" :.-\n\t")
    return value or "غير محدد"


def _extract_time_parts(wait_text: str) -> tuple[int, int, int] | None:
    text = str(wait_text or "").strip()

    patterns = [
        r"(?P<h>\d+)\s*ساعة.*?(?P<m>\d+)\s*دقيقة.*?(?P<s>\d+)\s*ثانية",
        r"(?P<h>\d+)\s*ساع(?:ة|ات).*?(?P<m>\d+)\s*دقيق(?:ة|تان|ات).*?(?P<s>\d+)\s*ثاني(?:ة|تان|ات)",
        r"(?P<h>\d+)\s*h.*?(?P<m>\d+)\s*m.*?(?P<s>\d+)\s*s",
        r"(?P<h>\d+):(?P<m>\d+):(?P<s>\d+)",
    ]

    for pattern in patterns:
        match = re.search(pattern, text, flags=re.IGNORECASE)
        if match:
            try:
                return (
                    int(match.group("h")),
                    int(match.group("m")),
                    int(match.group("s")),
                )
            except Exception:
                return None

    return None


def _format_wait_time(wait_text: str) -> str:
    cleaned = _clean_wait_text(wait_text)
    parts = _extract_time_parts(cleaned)

    if not parts:
        return cleaned

    hours, minutes, seconds = parts
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}"


def _build_success_text(gift_points: int, streak_days: int) -> str:
    return (
        "🎁 <b>تم استلام الهدية اليومية بنجاح</b>\n\n"
        f"✅ تمت إضافة <b>{_fmt_points(gift_points)}</b> نقطة إلى رصيدك\n"
        f"🔥 الستريك الحالي: <b>{_fmt_points(streak_days)}</b> يوم\n\n"
        "💎 استمرارك بالدخول اليومي يحافظ على نشاطك ويرفع فرصك في التقدّم داخل التضامن.\n"
        "🚀 ارجع غداً وخذ هديتك التالية بدون ما يضيع عليك التسلسل."
    )


def _build_wait_text(time_text: str, gift_points: int, streak_days: int = 0) -> str:
    streak_line = f"🔥 الستريك الحالي: <b>{_fmt_points(streak_days)}</b> يوم\n" if streak_days > 0 else ""

    return (
        "🎁 <b>الهدية اليومية</b>\n\n"
        "⏳ هديتك اليومية ليست جاهزة بعد\n"
        f"🕒 الوقت المتبقي: <b>{time_text}</b>\n"
        f"{streak_line}\n"
        f"📌 بعد انتهاء الوقت تقدر تستلم <b>{_fmt_points(gift_points)}</b> نقطة مباشرة.\n"
        "🔥 حافظ على دخولك اليومي حتى يبقى نشاطك مستمر داخل البوت."
    )


def _build_next_gift_time_text(gift_points: int, remaining_time: str, streak_days: int = 0) -> str:
    streak_line = f"🔥 الستريك الحالي: <b>{_fmt_points(streak_days)}</b> يوم\n" if streak_days > 0 else ""

    return (
        "⏰ <b>وقت الهدية القادمة</b>\n\n"
        f"🕒 الوقت المتبقي: <b>{remaining_time}</b>\n"
        f"{streak_line}\n"
        f"🎁 قيمة الهدية اليومية الحالية: <b>{_fmt_points(gift_points)}</b> نقطة\n\n"
        "💡 عند انتهاء الوقت تقدر تستلمها مباشرة."
    )


def _build_activity_bonus_text(gift_points: int) -> str:
    return (
        "🔥 <b>مكافآت النشاط</b>\n\n"
        "الدخول اليومي يمنحك استمرارية أقوى داخل البوت ويحافظ على تقدمك.\n\n"
        "📌 مزايا النشاط اليومي:\n"
        f"• هدية يومية ثابتة: <b>{_fmt_points(gift_points)}</b> نقطة\n"
        "• الحفاظ على الستريك اليومي\n"
        "• دعم الرصيد للاستثمار والترقية\n"
        "• زيادة الحركة والنشاط داخل الحساب\n\n"
        "🧠 المستخدم النشط يومياً يبني تقدّمه أسرع من المستخدم المتقطع."
    )


def _build_gift_log_text(gift_points: int, streak_days: int) -> str:
    return (
        "📜 <b>سجل الهدايا المختصر</b>\n\n"
        f"• قيمة الهدية اليومية الحالية: <b>{_fmt_points(gift_points)}</b> نقطة\n"
        f"• الستريك الحالي: <b>{_fmt_points(streak_days)}</b> يوم\n"
        "• يتم تحديث الستريك عند كل استلام ناجح\n"
        "• التأخر الطويل قد يقطع التسلسل اليومي\n\n"
        "📌 لاحقاً يمكن تطوير هذا القسم إلى سجل تفصيلي كامل للهدايا المستلمة."
    )


def _back_to_main_text() -> str:
    return "⬅️ تم الرجوع إلى القائمة الرئيسية."


@router.message(F.text.in_(BACK_TEXTS))
async def back_to_main_handler(message: Message):
    is_admin = _is_admin(message.from_user.id) if message.from_user else False
    await message.answer(
        _back_to_main_text(),
        reply_markup=main_menu(is_admin=is_admin),
    )


@router.message(F.text.in_(DAILY_GIFT_TEXTS))
async def daily_gift_handler(message: Message):
    if not message.from_user:
        return

    is_admin = _is_admin(message.from_user.id)
    gift_points = await _gift_points()

    can_claim, next_claim = await can_claim_daily_gift(message.from_user.id, 24)

    if can_claim:
        ok, result_message, streak_days = await claim_daily_gift(
            user_id=message.from_user.id,
            amount=gift_points,
        )

        if ok:
            text = _build_success_text(gift_points, streak_days)
        else:
            wait_text = _format_wait_time(str(result_message))
            text = _build_wait_text(wait_text, gift_points, streak_days)
    else:
        gift_row = await get_daily_gift(message.from_user.id)
        streak_days = _to_int(gift_row["streak_days"]) if gift_row else 0
        remaining_time = _format_remaining_from_datetime(next_claim)
        if remaining_time == "غير محدد":
            remaining_time = _remaining_from_gift_row(gift_row, 24)
        text = _build_wait_text(remaining_time, gift_points, streak_days)

    await message.answer(
        text,
        reply_markup=daily_gift_menu(is_admin=is_admin),
        parse_mode="HTML",
    )


@router.message(F.text.in_(NEXT_GIFT_TIME_TEXTS))
async def next_gift_time_handler(message: Message):
    if not message.from_user:
        return

    is_admin = _is_admin(message.from_user.id)
    gift_points = await _gift_points()

    can_claim, next_claim = await can_claim_daily_gift(message.from_user.id, 24)
    gift_row = await get_daily_gift(message.from_user.id)
    streak_days = _to_int(gift_row["streak_days"]) if gift_row else 0

    if can_claim:
        remaining_time = "جاهزة الآن ✅"
    else:
        remaining_time = _format_remaining_from_datetime(next_claim)
        if remaining_time == "غير محدد":
            remaining_time = _remaining_from_gift_row(gift_row, 24)

    await message.answer(
        _build_next_gift_time_text(gift_points, remaining_time, streak_days),
        reply_markup=daily_gift_menu(is_admin=is_admin),
        parse_mode="HTML",
    )


@router.message(F.text.in_(ACTIVITY_BONUS_TEXTS))
async def activity_bonus_handler(message: Message):
    is_admin = _is_admin(message.from_user.id) if message.from_user else False
    gift_points = await _gift_points()

    await message.answer(
        _build_activity_bonus_text(gift_points),
        reply_markup=daily_gift_menu(is_admin=is_admin),
        parse_mode="HTML",
    )


@router.message(F.text.in_(GIFT_LOG_TEXTS))
async def gift_log_handler(message: Message):
    if not message.from_user:
        return

    is_admin = _is_admin(message.from_user.id)
    gift_points = await _gift_points()
    gift_row = await get_daily_gift(message.from_user.id)
    streak_days = _to_int(gift_row["streak_days"]) if gift_row else 0

    await message.answer(
        _build_gift_log_text(gift_points, streak_days),
        reply_markup=daily_gift_menu(is_admin=is_admin),
        parse_mode="HTML",
    )