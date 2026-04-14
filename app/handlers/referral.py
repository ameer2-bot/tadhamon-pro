from __future__ import annotations

from datetime import datetime, timedelta, timezone
from html import escape
from typing import Any

from aiogram import Router
from aiogram.types import Message

from app.keyboards import main_menu
from app.services.db import (
    add_balance,
    create_referral,
    fetch_all,
    get_referral_stats,
    get_user,
)

router = Router()

ADMIN_ID = 6801424999
POINTS_PER_REF = 100

REFERRAL_GOALS = [
    (5, 500),
    (10, 1200),
    (25, 4000),
    (50, 10000),
    (100, 25000),
]

VIP_LEVELS = [
    (1, "🥉 مبتدئ الإحالة"),
    (5, "🥈 محيل نشط"),
    (15, "🥇 سفير التضامن"),
    (30, "💎 شريك مميز"),
    (75, "👑 أسطورة الإحالة"),
]


def _to_int(value: Any, default: int = 0) -> int:
    try:
        return int(value or 0)
    except Exception:
        return default


def _fmt_points(value: int) -> str:
    return f"{_to_int(value):,}"


def _safe_text(value: str | None, default: str = "مستخدم") -> str:
    text = str(value or "").strip()
    return escape(text) if text else default


def _is_admin(user_id: int) -> bool:
    try:
        return int(user_id) == int(ADMIN_ID)
    except Exception:
        return False


def _week_start_utc_iso() -> str:
    now = datetime.now(timezone.utc)
    start = now - timedelta(days=now.weekday())
    start = start.replace(hour=0, minute=0, second=0, microsecond=0)
    return start.isoformat()


def _build_referral_link(bot_username: str | None, user_id: int) -> str:
    username = str(bot_username or "").strip()
    if not username:
        return f"ref_{user_id}"
    return f"https://t.me/{username}?start=ref_{user_id}"


def _current_vip_title(count: int) -> str:
    title = "عضو الإحالة"
    for needed, name in VIP_LEVELS:
        if count >= needed:
            title = name
    return title


def _next_vip_text(count: int) -> str:
    for needed, name in VIP_LEVELS:
        if count < needed:
            remain = needed - count
            return f"• المستوى القادم: <b>{name}</b> بعد <b>{_fmt_points(remain)}</b> إحالة"
    return "• وصلت إلى أعلى مستوى إحالة حاليًا"


def _build_goals_section(count: int) -> str:
    parts = ["🎯 <b>أهداف الإحالة</b>"]

    for goal, reward in REFERRAL_GOALS:
        if count >= goal:
            status = "✅ تم تحقيقه"
        else:
            remain = goal - count
            status = f"⏳ المتبقي: <b>{_fmt_points(remain)}</b>"

        parts.append(
            f"\n• <b>{_fmt_points(goal)}</b> إحالات ⟶ بونص <b>{_fmt_points(reward)}</b> نقطة\n{status}"
        )

    return "\n".join(parts)


def _goal_bonus_if_hit(count: int) -> int:
    for goal, reward in REFERRAL_GOALS:
        if count == goal:
            return reward
    return 0


def _build_top_section(rows: list[dict], title: str) -> str:
    if not rows:
        return f"{title}\nلا يوجد ترتيب متاح حالياً."

    parts = [title]
    for idx, row in enumerate(rows[:5], start=1):
        inviter_id = _to_int(row.get("user_id"))
        total = _to_int(row.get("c"))
        parts.append(f"{idx}. <code>{inviter_id}</code> — <b>{_fmt_points(total)}</b> إحالة")
    return "\n".join(parts)


def _build_intro(name: str) -> str:
    return (
        "🤝 <b>مركز الإحالة الذكي</b>\n\n"
        f"أهلاً بك {name}\n\n"
        "هذا القسم يمنحك أرباحاً مباشرة عند دعوة مستخدمين جدد إلى التضامن.\n"
        "كل مستخدم جديد يسجل من خلالك يمنحك نقاطاً فورية، ومع كثرة الإحالات "
        "تفتح بونصات أكبر ومستوى أعلى."
    )


def _build_stats_section(count: int, total_points: int) -> str:
    vip_title = _current_vip_title(count)
    return (
        "📊 <b>إحصائياتك الحالية</b>\n"
        f"• عدد الإحالات: <b>{_fmt_points(count)}</b>\n"
        f"• أرباح الإحالة المباشرة: <b>{_fmt_points(total_points)}</b> نقطة\n"
        f"• قيمة كل إحالة: <b>{_fmt_points(POINTS_PER_REF)}</b> نقطة\n"
        f"• مستواك الحالي: <b>{vip_title}</b>\n"
        f"{_next_vip_text(count)}"
    )


def _build_link_section(link: str) -> str:
    return (
        "🔗 <b>رابط الإحالة الخاص بك</b>\n\n"
        f"<code>{escape(link)}</code>\n\n"
        "📌 انسخ الرابط وشاركه مع أصدقائك، وعند تسجيلهم لأول مرة تحصل على نقاط مباشرة."
    )


def _build_smart_tip(count: int) -> str:
    if count == 0:
        return (
            "🧠 <b>توجيه ذكي</b>\n"
            "ابدأ بمشاركة رابطك مع أصدقائك المقربين أو في مجموعاتك النشطة حتى تحصل على أول إحالة بسرعة."
        )

    if count < 5:
        return (
            "🧠 <b>توجيه ذكي</b>\n"
            "بدايتك جيدة. ركّز على النشر الشخصي والشرح المختصر للبوت بدل مجرد إرسال الرابط وحده."
        )

    if count < 15:
        return (
            "🧠 <b>توجيه ذكي</b>\n"
            "أنت الآن في مرحلة نمو ممتازة. حاول تثبيت أسلوب دعوة واضح ومختصر لرفع معدل التسجيل."
        )

    if count < 50:
        return (
            "🧠 <b>توجيه ذكي</b>\n"
            "أنت من المستخدمين الأقوى في الإحالة. استمر بالنشر المنتظم وقد تدخل قائمة الصدارة بسهولة."
        )

    return (
        "🧠 <b>توجيه ذكي</b>\n"
        "أنت وصلت لمستوى قوي جداً في الإحالة. حافظ على نشاطك ونافس على الصدارة الأسبوعية والعامة."
    )


async def _get_top_referrers_all_time() -> list[dict]:
    rows = await fetch_all(
        """
        SELECT inviter_id AS user_id, COUNT(*) AS c
        FROM referrals
        GROUP BY inviter_id
        ORDER BY c DESC, inviter_id ASC
        LIMIT 5
        """
    )
    return rows or []


async def _get_top_referrers_weekly() -> list[dict]:
    rows = await fetch_all(
        """
        SELECT inviter_id AS user_id, COUNT(*) AS c
        FROM referrals
        WHERE created_at >= ?
        GROUP BY inviter_id
        ORDER BY c DESC, inviter_id ASC
        LIMIT 5
        """,
        (_week_start_utc_iso(),),
    )
    return rows or []


@router.message(lambda m: (m.text or "").strip() in {"👥 الإحالة", "🤝 الدعوات", "🔗 رابط الإحالة"})
async def referral_handler(message: Message):
    if not message.from_user:
        return

    user_id = int(message.from_user.id)
    user = await get_user(user_id)
    if not user:
        await message.answer("❌ اكتب /start أولاً.")
        return

    me = await message.bot.get_me()
    stats = await get_referral_stats(user_id) or {}

    count = _to_int(stats.get("count"))
    points = _to_int(stats.get("points"))

    link = _build_referral_link(getattr(me, "username", None), user_id)
    full_name = _safe_text(message.from_user.full_name, "عزيزي المستخدم")
    is_admin = _is_admin(user_id)

    top_all = await _get_top_referrers_all_time()
    top_week = await _get_top_referrers_weekly()

    text = "\n\n".join([
        _build_intro(full_name),
        _build_stats_section(count, points),
        _build_link_section(link),
        _build_goals_section(count),
        _build_top_section(top_week, "🔥 <b>الأفضل هذا الأسبوع</b>"),
        _build_top_section(top_all, "🏆 <b>الأفضل على مستوى البوت</b>"),
        _build_smart_tip(count),
    ])

    await message.answer(
        text,
        parse_mode="HTML",
        reply_markup=main_menu(is_admin=is_admin),
    )


async def process_referral_start(bot, new_user_id: int, full_start_text: str) -> None:
    """
    تُستدعى من start.py بعد إنشاء المستخدم الجديد.
    مثال start:
    /start ref_123456789
    """
    text = str(full_start_text or "").strip()
    if not text:
        return

    if "ref_" not in text:
        return

    try:
        ref_id = int(text.split("ref_", 1)[1].split()[0].strip())
    except Exception:
        return

    if ref_id <= 0 or ref_id == _to_int(new_user_id):
        return

    created = await create_referral(ref_id, new_user_id, POINTS_PER_REF)
    if not created:
        return

    stats = await get_referral_stats(ref_id) or {}
    count = _to_int(stats.get("count"))
    bonus = _goal_bonus_if_hit(count)

    if bonus > 0:
        await add_balance(ref_id, bonus)

        try:
            await bot.send_message(
                ref_id,
                "🎯 <b>تم تحقيق هدف إحالة جديد</b>\n\n"
                f"• عدد الإحالات الحالي: <b>{_fmt_points(count)}</b>\n"
                f"• البونص المضاف: <b>{_fmt_points(bonus)}</b> نقطة\n\n"
                "🚀 استمر، ما زالت هناك أهداف أكبر بانتظارك.",
                parse_mode="HTML",
            )
        except Exception:
            pass

    try:
        await bot.send_message(
            ref_id,
            "🎉 <b>إحالة جديدة ناجحة</b>\n\n"
            f"• مكافأة الإحالة: <b>{_fmt_points(POINTS_PER_REF)}</b> نقطة\n"
            f"• إجمالي إحالاتك الآن: <b>{_fmt_points(count)}</b>\n"
            f"• مستواك الحالي: <b>{_current_vip_title(count)}</b>",
            parse_mode="HTML",
        )
    except Exception:
        pass