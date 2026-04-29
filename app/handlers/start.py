from __future__ import annotations

from html import escape
from typing import Any

from aiogram import Router
from aiogram.filters import CommandStart
from aiogram.types import Message

from app.handlers.admin import build_support_link_keyboard, ensure_user_passed_force_join
from app.handlers.referral import process_referral_start
from app.keyboards import main_menu
from app.services.db import ensure_user, get_setting, get_user

router = Router()

ADMIN_ID = 6801424999
DEFAULT_WELCOME_BONUS = 1000
DEFAULT_REFERRAL_BONUS = 100
DEFAULT_DAILY_GIFT = 250


# =========================================================
# أدوات عامة
# =========================================================
def _to_int(value: Any, default: int = 0) -> int:
    try:
        if isinstance(value, str):
            value = value.replace(",", "").replace(" ", "")
        return int(float(value or 0))
    except Exception:
        return default


def _safe_text(value: object, default: str = "غير محدد") -> str:
    text = str(value or "").strip()
    return escape(text) if text else default


def _fmt_points(value: int) -> str:
    return f"{_to_int(value):,}"


def _is_admin(user_id: int) -> bool:
    try:
        return int(user_id) == int(ADMIN_ID)
    except Exception:
        return False


async def _get_welcome_bonus() -> int:
    try:
        value = await get_setting("welcome_bonus", str(DEFAULT_WELCOME_BONUS))
        bonus = _to_int(value)
        return bonus if bonus > 0 else DEFAULT_WELCOME_BONUS
    except Exception:
        return DEFAULT_WELCOME_BONUS


async def _get_referral_bonus() -> int:
    try:
        value = await get_setting("referral_reward_points", str(DEFAULT_REFERRAL_BONUS))
        bonus = _to_int(value)
        return bonus if bonus > 0 else DEFAULT_REFERRAL_BONUS
    except Exception:
        return DEFAULT_REFERRAL_BONUS


async def _get_daily_gift_points() -> int:
    try:
        value = await get_setting("daily_gift_points", str(DEFAULT_DAILY_GIFT))
        amount = _to_int(value)
        return amount if amount > 0 else DEFAULT_DAILY_GIFT
    except Exception:
        return DEFAULT_DAILY_GIFT


def _section(title: str, body: str) -> str:
    return f"━━━━━━━━━━━━━━━\n<b>{title}</b>\n\n{body}"


# =========================================================
# النصوص
# =========================================================
def _build_banned_text(full_name: str) -> str:
    return (
        f"🚫 <b>مرحباً {full_name}</b>\n\n"
        "تم تقييد الوصول إلى حسابك حالياً.\n"
        "إذا كنت تعتقد أن هذا الإجراء حصل بالخطأ، تواصل مع الدعم أو الإدارة."
    )


def _build_new_user_header(full_name: str) -> str:
    return (
        f"🔥 <b>أهلاً بك {full_name}</b>\n\n"
        "مرحباً بك في <b>بوت التضامن</b> — النظام الذكي الذي يجمع بين:\n"
        "الربح، الاستثمار، الإحالة، الألعاب، والمحفظة في مكان واحد.\n\n"
        "هنا ما تدخل فقط حتى تشاهد، هنا تدخل حتى <b>تبني رصيدك</b> وتبدأ تتقدم خطوة بخطوة."
    )


def _build_returning_user_header(full_name: str) -> str:
    return (
        f"✨ <b>مرحباً بعودتك {full_name}</b>\n\n"
        "رجوعك اليوم معناه فرصة جديدة حتى تكبر رصيدك، تراجع استثماراتك، وتستفيد من كل باب ربحي داخل التضامن.\n\n"
        "كل دخول ذكي للبوت ممكن يفتح لك:\n"
        "<b>هدية، ربح، إحالة، استثمار، لعبة، أو خطوة مالية أقوى</b>."
    )


def _build_rewards_section(
    *,
    balance: int,
    welcome_bonus: int,
    referral_bonus: int,
    daily_gift_points: int,
    is_new_user: bool,
) -> str:
    first_line = (
        f"🎁 <b>هدية التسجيل الفورية:</b> {_fmt_points(welcome_bonus)} نقطة\n"
        if is_new_user
        else f"🎁 <b>هدية التسجيل الأساسية:</b> {_fmt_points(welcome_bonus)} نقطة\n"
    )

    return (
        f"{first_line}"
        f"🎉 <b>الهدية اليومية:</b> {_fmt_points(daily_gift_points)} نقطة كل 24 ساعة\n"
        f"👥 <b>مكافأة كل إحالة ناجحة:</b> {_fmt_points(referral_bonus)} نقطة\n"
        f"💰 <b>رصيدك الحالي الآن:</b> {_fmt_points(balance)} نقطة\n\n"
        "يعني من أول دخول عندك أكثر من باب حتى تزيد نقاطك:\n"
        "• هدية تسجيل\n"
        "• هدية يومية\n"
        "• إحالات\n"
        "• ألعاب\n"
        "• استثمار\n"
        "• ترقيات وحركة داخل النظام"
    )


def _build_seduction_section(is_new_user: bool) -> str:
    if is_new_user:
        return (
            "• ابدأ أولاً من <b>الهدية اليومية</b> حتى تضيف نقاط مجانية إلى رصيدك\n"
            "• بعدها ادخل <b>قسم الاستثمار</b> وشوف العدادات المناسبة حتى تبدأ أرباح يومية\n"
            "• افتح <b>الألعاب</b> وجرّب فرص الربح السريع\n"
            "• انشر <b>رابط الإحالة</b> حتى تربح على كل مستخدم جديد يدخل من طرفك\n"
            "• تابع <b>المحفظة</b> حتى تشوف نمو رصيدك وحركتك المالية\n\n"
            "🚀 البداية القوية تصنع الفرق، وأول ألف نقطة ممكن تكون مجرد الخطوة الأولى."
        )

    return (
        "• لا تترك <b>الهدية اليومية</b> لأنها تراكم فرق واضح مع الوقت\n"
        "• راجع <b>استثماراتك</b> وشوف إذا وقت فتح عداد جديد أو توسيع ربحك اليومي\n"
        "• ادخل <b>الألعاب</b> بذكاء حتى تضيف نشاط وربح إضافي\n"
        "• فعّل <b>الإحالة</b> ووسّع أرباحك من المستخدمين الجدد\n"
        "• راقب <b>المحفظة</b> حتى تبقى مسيطر على كل حركة دخول وخروج\n\n"
        "⚡ المستخدم الذكي داخل التضامن ما يخلّي رصيده واقف، يخليه يشتغل لصالحه."
    )


def _build_sections_body() -> str:
    return (
        "👤 <b>حسابي</b> — معلوماتك وبياناتك داخل النظام\n"
        "💼 <b>محفظتي</b> — رصيدك، الحركات، والمتابعة المالية\n"
        "🏦 <b>استثماري</b> — عدادات متعددة وربح يومي مستمر\n"
        "💳 <b>القروض</b> — تمويل ذكي وخطط منظمة\n"
        "💰 <b>شراء النقاط</b> — شحن مباشر ومنظم\n"
        "📤 <b>السحب</b> — طلبات سحب مرتبة وواضحة\n"
        "🔄 <b>تحويل النقاط</b> — إرسال واستلام بين المستخدمين\n"
        "🎮 <b>الألعاب</b> — فرص ترفيه وربح ونشاط يومي\n"
        "🛍 <b>المتجر</b> — خدمات ومحتوى إضافي\n"
        "👥 <b>الإحالة</b> — كسب من الدعوات والتوسع\n"
        "🎁 <b>الهدية اليومية</b> — مكافأتك المجانية المستمرة\n"
        "🧠 <b>التحليلات</b> — قراءة أذكى لتقدمك داخل البوت\n"
        "🛟 <b>الدعم</b> — المساعدة والتواصل\n"
        "ℹ️ <b>حول البوت</b> — نبذة ومعلومات عامة"
    )


def _build_power_section() -> str:
    return (
        "🔥 <b>ما الذي يميز التضامن؟</b>\n\n"
        "• تبدأ بهدية مباشرة من أول دخول\n"
        "• تكسب يومياً من الهدية والاستثمار\n"
        "• تقدر توسّع أرباحك من الإحالات\n"
        "• عندك ألعاب ونشاط مستمر داخل البوت\n"
        "• عندك محفظة، سحب، تحويل، شراء نقاط، وقروض\n"
        "• كل شيء مرتب داخل واجهة واحدة سهلة وقوية\n\n"
        "يعني البوت مو مجرد قائمة أزرار... بل <b>منظومة ربح ونمو كاملة</b>."
    )


def _build_footer(is_admin: bool) -> str:
    admin_line = (
        "\n\n👑 <b>وضع الإدارة مفعل:</b> يمكنك الوصول إلى <b>لوحة الأدمن</b> من القائمة الرئيسية."
        if is_admin
        else ""
    )

    return (
        "🚀 <b>اختر الآن القسم الذي يناسب خطوتك القادمة من الأزرار بالأسفل.</b>\n"
        "كل زر هنا ممكن يفتح لك باب ربح أو تقدم جديد داخل التضامن."
        f"{admin_line}"
    )


def _build_welcome_text(
    *,
    full_name: str,
    balance: int,
    welcome_bonus: int,
    referral_bonus: int,
    daily_gift_points: int,
    is_new_user: bool,
    is_admin: bool,
) -> str:
    header = _build_new_user_header(full_name) if is_new_user else _build_returning_user_header(full_name)

    return "\n\n".join(
        [
            header,
            _section(
                "🎁 المكافآت والفرص الأولى",
                _build_rewards_section(
                    balance=balance,
                    welcome_bonus=welcome_bonus,
                    referral_bonus=referral_bonus,
                    daily_gift_points=daily_gift_points,
                    is_new_user=is_new_user,
                ),
            ),
            _section("💡 كيف تبدأ بأقوى شكل؟", _build_seduction_section(is_new_user)),
            _section("📌 الأقسام الرئيسية", _build_sections_body()),
            _section("⚔️ قوة النظام", _build_power_section()),
            _build_footer(is_admin),
        ]
    )


# =========================================================
# /start
# =========================================================
@router.message(CommandStart())
async def start_handler(message: Message) -> None:
    if not message.from_user:
        return

    user_id = int(message.from_user.id)
    full_name_raw = str(message.from_user.full_name or "").strip()
    username_raw = str(message.from_user.username or "").strip()
    full_name = _safe_text(full_name_raw, "عزيزي المستخدم")
    is_admin = _is_admin(user_id)

    old_user = await get_user(user_id)
    is_new_user = old_user is None

    await ensure_user(
        user_id=user_id,
        full_name=full_name_raw,
        username=username_raw,
    )

    user = await get_user(user_id)
    if user and _to_int(user["is_banned"]):
        await message.answer(
            _build_banned_text(full_name),
            reply_markup=main_menu(user_id=user_id, is_admin=is_admin),
            parse_mode="HTML",
        )
        return

    if not await ensure_user_passed_force_join(message, message.bot):
        return

    welcome_bonus = await _get_welcome_bonus()
    referral_bonus = await _get_referral_bonus()
    daily_gift_points = await _get_daily_gift_points()

    if is_new_user:
        try:
            await process_referral_start(
                bot=message.bot,
                new_user_id=user_id,
                full_start_text=message.text or "",
            )
        except Exception:
            pass

    user = await get_user(user_id)
    balance = _to_int(user["balance"]) if user else 0

    text = _build_welcome_text(
        full_name=full_name,
        balance=balance,
        welcome_bonus=welcome_bonus,
        referral_bonus=referral_bonus,
        daily_gift_points=daily_gift_points,
        is_new_user=is_new_user,
        is_admin=is_admin,
    )

    link_kb = await build_support_link_keyboard()

    await message.answer(
        text,
        parse_mode="HTML",
        reply_markup=main_menu(user_id=user_id, is_admin=is_admin),
    )

    if link_kb:
        await message.answer(
            "🔗 <b>روابط مهمة لك</b>",
            parse_mode="HTML",
            reply_markup=link_kb,
        )
