from __future__ import annotations

import logging
from html import escape
from typing import Any

from aiogram import Bot

from app.config import settings

logger = logging.getLogger("tadhamon.admin_notify")


def _safe(value: Any, default: str = "غير محدد") -> str:
    text = str(value or "").strip()
    return escape(text) if text else default


def _fmt_points(value: Any) -> str:
    try:
        return f"{int(value or 0):,}"
    except Exception:
        return "0"


def _username_line(username: str | None) -> str:
    username_text = str(username or "").strip()
    return f"@{escape(username_text)}" if username_text else "بدون معرف"


async def notify_admin(bot: Bot, text: str) -> bool:
    try:
        await bot.send_message(
            chat_id=settings.ADMIN_ID,
            text=text,
            parse_mode="HTML",
        )
        return True
    except Exception as e:
        logger.exception("Failed to notify admin: %s", e)
        return False


async def notify_user(bot: Bot, user_id: int, text: str) -> bool:
    try:
        await bot.send_message(
            chat_id=user_id,
            text=text,
            parse_mode="HTML",
        )
        return True
    except Exception as e:
        logger.exception("Failed to notify user %s: %s", user_id, e)
        return False


async def notify_admin_payout_method_saved(
    bot: Bot,
    *,
    user_id: int,
    full_name: str | None,
    username: str | None,
    method: str,
    name: str,
    number: str,
    bank: str | None = None,
) -> bool:
    method_title = "زين كاش" if method == "zain_cash" else "ماستر كارد"

    text = (
        "💳 <b>تم حفظ وسيلة سحب جديدة</b>\n\n"
        f"👤 <b>الاسم:</b> {_safe(full_name)}\n"
        f"🔖 <b>المعرف:</b> {_username_line(username)}\n"
        f"🆔 <b>ID:</b> <code>{user_id}</code>\n\n"
        f"🏦 <b>الوسيلة:</b> {method_title}\n"
        f"🙍 <b>الاسم المسجل:</b> {_safe(name)}\n"
        f"🔢 <b>الرقم:</b> <code>{_safe(number)}</code>\n"
    )

    if method == "mastercard":
        text += f"🏛 <b>البنك:</b> {_safe(bank)}\n"

    return await notify_admin(bot, text)


async def notify_admin_preferred_method_changed(
    bot: Bot,
    *,
    user_id: int,
    full_name: str | None,
    username: str | None,
    method: str,
) -> bool:
    method_title = "زين كاش" if method == "zain_cash" else "ماستر كارد"

    text = (
        "🔄 <b>تم تغيير وسيلة السحب الافتراضية</b>\n\n"
        f"👤 <b>الاسم:</b> {_safe(full_name)}\n"
        f"🔖 <b>المعرف:</b> {_username_line(username)}\n"
        f"🆔 <b>ID:</b> <code>{user_id}</code>\n"
        f"⭐ <b>الوسيلة الجديدة:</b> {method_title}"
    )

    return await notify_admin(bot, text)


async def notify_admin_withdraw_created(
    bot: Bot,
    *,
    user_id: int,
    full_name: str | None,
    username: str | None,
    balance_before: int,
    balance_after: int,
    amount: int,
    order_id: int,
    payout_method: str,
    payout_name: str,
    payout_number: str,
    payout_bank: str | None = None,
) -> bool:
    method_title = "زين كاش" if payout_method == "zain_cash" else "ماستر كارد"

    text = (
        "💸 <b>طلب سحب جديد</b>\n\n"
        f"👤 <b>الاسم:</b> {_safe(full_name)}\n"
        f"🔖 <b>المعرف:</b> {_username_line(username)}\n"
        f"🆔 <b>ID:</b> <code>{user_id}</code>\n\n"
        f"🧾 <b>رقم الطلب:</b> <code>{order_id}</code>\n"
        f"💰 <b>المبلغ:</b> {_fmt_points(amount)} نقطة\n"
        f"💼 <b>الرصيد قبل:</b> {_fmt_points(balance_before)} نقطة\n"
        f"💼 <b>الرصيد بعد:</b> {_fmt_points(balance_after)} نقطة\n\n"
        f"🏦 <b>الوسيلة:</b> {method_title}\n"
        f"🙍 <b>الاسم:</b> {_safe(payout_name)}\n"
        f"🔢 <b>الرقم:</b> <code>{_safe(payout_number)}</code>\n"
    )

    if payout_method == "mastercard":
        text += f"🏛 <b>البنك:</b> {_safe(payout_bank)}\n"

    return await notify_admin(bot, text)


async def notify_user_withdraw_paid(
    bot: Bot,
    *,
    user_id: int,
    order_id: int,
    amount: int,
) -> bool:
    text = (
        "✅ <b>تمت الموافقة على طلب السحب</b>\n\n"
        f"🧾 <b>رقم الطلب:</b> <code>{order_id}</code>\n"
        f"💰 <b>المبلغ:</b> {_fmt_points(amount)} نقطة\n\n"
        "تم تنفيذ طلبك بنجاح."
    )
    return await notify_user(bot, user_id, text)


async def notify_user_withdraw_failed(
    bot: Bot,
    *,
    user_id: int,
    order_id: int,
    amount: int,
    reason: str | None = None,
) -> bool:
    extra = f"\n📝 <b>السبب:</b> {_safe(reason)}\n" if reason else ""

    text = (
        "❌ <b>تم رفض طلب السحب</b>\n\n"
        f"🧾 <b>رقم الطلب:</b> <code>{order_id}</code>\n"
        f"💰 <b>المبلغ:</b> {_fmt_points(amount)} نقطة\n"
        f"{extra}\n"
        "تمت إعادة الرصيد إلى محفظتك."
    )
    return await notify_user(bot, user_id, text)


async def notify_admin_withdraw_paid(
    bot: Bot,
    *,
    order_id: int,
    user_id: int,
    full_name: str | None,
    username: str | None,
    amount: int,
) -> bool:
    text = (
        "✅ <b>تم قبول طلب السحب</b>\n\n"
        f"🧾 <b>رقم الطلب:</b> <code>{order_id}</code>\n"
        f"👤 <b>الاسم:</b> {_safe(full_name)}\n"
        f"🔖 <b>المعرف:</b> {_username_line(username)}\n"
        f"🆔 <b>ID:</b> <code>{user_id}</code>\n"
        f"💰 <b>المبلغ:</b> {_fmt_points(amount)} نقطة"
    )
    return await notify_admin(bot, text)


async def notify_admin_withdraw_failed(
    bot: Bot,
    *,
    order_id: int,
    user_id: int,
    full_name: str | None,
    username: str | None,
    amount: int,
    reason: str | None = None,
) -> bool:
    extra = f"\n📝 <b>السبب:</b> {_safe(reason)}" if reason else ""

    text = (
        "❌ <b>تم رفض طلب السحب</b>\n\n"
        f"🧾 <b>رقم الطلب:</b> <code>{order_id}</code>\n"
        f"👤 <b>الاسم:</b> {_safe(full_name)}\n"
        f"🔖 <b>المعرف:</b> {_username_line(username)}\n"
        f"🆔 <b>ID:</b> <code>{user_id}</code>\n"
        f"💰 <b>المبلغ:</b> {_fmt_points(amount)} نقطة"
        f"{extra}"
    )
    return await notify_admin(bot, text)