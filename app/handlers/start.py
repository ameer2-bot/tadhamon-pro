from __future__ import annotations

from html import escape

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


def _to_int(value) -> int:
    try:
        return int(value or 0)
    except Exception:
        return 0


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


def _section(title: str, body: str) -> str:
    return f"━━━━━━━━━━━━━━━\n<b>{title}</b>\n\n{body}"


def _build_banned_text(full_name: str) -> str:
    return (
        f"🚫 <b>مرحباً {full_name}</b>\n\n"
        "تم تقييد الوصول إلى حسابك حالياً.\n"
        "إذا كنت تعتقد أن هذا حصل بالخطأ، تواصل مع الدعم أو الإدارة."
    )


def _build_welcome_text(
    *,
    full_name: str,
    balance: int,
    welcome_bonus: int,
    referral_bonus: int,
    is_new_user: bool,
    is_admin: bool,
) -> str:
    admin_line = (
        "\n👑 <b>وضع الإدارة مفعل:</b> يمكنك فتح <b>لوحة الأدمن</b> من القائمة الرئيسية."
        if is_admin else ""
    )

    if is_new_user:
        header = (
            f"✨ <b>أهلاً بك {full_name}</b>\n\n"
            "🔥 <b>تم تفعيل حسابك داخل بوت التضامن بنجاح</b>\n"
            "من هذه اللحظة صار عندك دخول إلى نظام مالي ذكي مصمم للنمو، التحفيز، وكثرة الأرباح."
        )

        gift_body = (
            f"🎁 <b>هدية التسجيل الفورية:</b> {_fmt_points(welcome_bonus)} نقطة\n"
            f"👥 <b>مكافأة كل إحالة ناجحة:</b> {_fmt_points(referral_bonus)} نقطة\n"
            f"💰 <b>رصيدك الحالي الآن:</b> {_fmt_points(balance)} نقطة\n\n"
            "كل مستخدم جديد يدخل من رابطك ويرتبط بالنظام، تنضاف لك مكافأته مباشرة.\n"
            "يعني تقدر تبني رصيدك من البداية بذكاء، مو فقط بالاستثمار بل أيضاً بالنشاط والدعوات."
        )

        seduction_body = (
            "• ابدأ من <b>الهدية اليومية</b> حتى تجمع نقاط إضافية باستمرار\n"
            "• افتح <b>قسم الاستثمار</b> وشوف العدادات المناسبة لرصيدك\n"
            "• شارك <b>رابط الإحالة</b> حتى تربح على كل مستخدم جديد\n"
            "• تابع <b>المحفظة</b> حتى تعرف نمو رصيدك أول بأول\n\n"
            "🚀 البداية القوية هنا تصنع فرق كبير لاحقاً."
        )
    else:
        header = (
            f"✨ <b>مرحباً بعودتك {full_name}</b>\n\n"
            "💎 <b>رجوعك اليوم يعني فرصة جديدة لزيادة رصيدك والتقدم داخل النظام.</b>"
        )

        gift_body = (
            f"💰 <b>رصيدك الحالي:</b> {_fmt_points(balance)} نقطة\n"
            f"🎁 <b>هدية التسجيل الأصلية:</b> {_fmt_points(welcome_bonus)} نقطة\n"
            f"👥 <b>مكافأة كل إحالة:</b> {_fmt_points(referral_bonus)} نقطة\n\n"
            "كل دخول ذكي إلى البوت قد يفتح لك فرصة جديدة:\n"
            "استثمار، إحالة، سحب، شراء، أو ترقية مستواك داخل التضامن."
        )

        seduction_body = (
            "• راجع <b>استثمارك</b> وشوف أفضل خطوة تالية\n"
            "• ادخل <b>الإحالة</b> ووسّع أرباحك من الدعوات\n"
            "• تابع <b>المحفظة</b> حتى تبقى مسيطر على كل حركة\n"
            "• لا تترك <b>الهدية اليومية</b> لأنها تراكم فرق واضح مع الوقت\n\n"
            "⚡ المستخدم الذكي ما يترك الرصيد واقف، يخليه يشتغل لصالحه."
        )

    sections_body = (
        "👤 <b>حسابي</b> — بياناتك وملخص حالتك\n"
        "💼 <b>محفظتي</b> — رصيدك وحركاتك\n"
        "🏦 <b>استثماري</b> — العدادات والأرباح اليومية\n"
        "💳 <b>القروض</b> — التمويل والخطط المتاحة\n"
        "📊 <b>سوق النقاط</b> — بيع وشراء داخل السوق\n"
        "📤 <b>السحب</b> — طلبات سحب منظمة\n"
        "🔄 <b>تحويل النقاط</b> — إرسال واستلام النقاط\n"
        "🎮 <b>الألعاب</b> — نقاط إضافية وفرص يومية\n"
        "🛍 <b>المتجر</b> — خدمات ومنتجات النظام\n"
        "👥 <b>الإحالة</b> — التوسّع وكسب الدعوات\n"
        "🎁 <b>الهدية اليومية</b> — مكافأتك المستمرة\n"
        "🧠 <b>التحليلات</b> — نظرة أذكى على تقدمك\n"
        "🛟 <b>الدعم</b> — المساعدة والتواصل\n"
        "ℹ️ <b>حول البوت</b> — معلومات النظام"
    )

    footer = (
        "🚀 <b>اختر الآن القسم الذي يناسب خطوتك القادمة من الأزرار بالأسفل.</b>\n"
        "كل قسم داخل التضامن مبني حتى يخليك تتقدم بشكل أذكى وأقوى وأسرع."
        f"{admin_line}"
    )

    return "\n\n".join([
        header,
        _section("🎯 البداية الذكية", gift_body),
        _section("💡 كيف تستفيد بأقصى شكل؟", seduction_body),
        _section("📌 الأقسام الرئيسية", sections_body),
        footer,
    ])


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
            reply_markup=main_menu(user_id=user_id),
        )
        return

    if not await ensure_user_passed_force_join(message, message.bot):
        return

    welcome_bonus = await _get_welcome_bonus()
    referral_bonus = await _get_referral_bonus()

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
        is_new_user=is_new_user,
        is_admin=is_admin,
    )

    link_kb = await build_support_link_keyboard()

    await message.answer(
        text,
        reply_markup=main_menu(user_id=user_id),
    )

    if link_kb:
        await message.answer(
            "🔗 <b>روابط مهمة لك</b>",
            reply_markup=link_kb,
        )