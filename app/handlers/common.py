from __future__ import annotations

from html import escape

from aiogram import F, Router
from aiogram.types import Message

from app.handlers.admin import build_support_link_keyboard, ensure_user_passed_force_join
from app.keyboards import main_menu
from app.services.db import get_user

router = Router()

ADMIN_ID = 6801424999


# =========================================================
# نصوص وأزرار معروفة حتى common ما يتدخل بيها
# =========================================================
KNOWN_BUTTONS = {
    "👤 حسابي",
    "💼 محفظتي",
    "🏦 استثماري",
    "💳 القروض",
    "📊 سوق النقاط",
    "📤 السحب",
    "🔄 تحويل النقاط",
    "🛍 المتجر",
    "🎮 الألعاب",
    "🎁 الهدية اليومية",
    "👥 الإحالة",
    "🧠 التحليلات",
    "🛟 الدعم",
    "ℹ️ حول البوت",
    "💰 شراء النقاط",

    "📊 إحصائيات البوت",
    "👤 الدخول على مستخدم",
    "➕ إضافة نقاط",
    "➖ خصم نقاط",
    "📤 سحب نقاط",
    "🔒 حجز رصيد",
    "🔓 فك الحجز",
    "⛔ حظر مستخدم",
    "✅ إلغاء الحظر",
    "🧊 تجميد",
    "🔥 فك التجميد",
    "📤 إدارة السحب",
    "💳 طلبات شراء النقاط",
    "💳 عرض القروض",
    "🏦 عرض الاستثمار",
    "📝 رسالة لمستخدم",
    "🪪 طلبات التوثيق",
    "📣 إذاعة جماعية",
    "⚙️ تعديل إعداد",
    "🔗 تعديل رابط",
    "👑 الأدمن",
    "👑 لوحة الأدمن",

    "🏦 عرض الخطط الاستثمارية",
    "📈 ملخص استثماري",
    "💎 توصية استثمارية",
    "🚀 ترقية عدادي",
    "📜 سجل الاستثمار",
    "🎯 أفضل خطة لي",

    "🏦 كشف أنظمة القروض",
    "🧮 احسب قرضي الآن",
    "💸 طلب قرض مباشر",
    "📜 قرضي الحالي",
    "📅 جدول الاستقطاع",
    "📊 تحليل القرض",
    "💳 خطة 6 أشهر • 4%",
    "💳 خطة 8 أشهر • 5.5%",
    "💳 خطة 10 أشهر • 7%",
    "💳 خطة 12 شهر • 9%",
    "💳 خطة 15 شهر • 12%",

    "💼 عرض المحفظة",
    "📈 أرباحي",
    "📜 سجل الحركات",
    "🎯 توصية مالية",

    "💳 شراء عبر زين كاش",
    "💳 شراء عبر ماستر كارد",
    "📤 رفع إثبات دفع",
    "📜 طلباتي",
    "📘 تعليمات الشراء",
    "💲 أسعار النقاط",

    "🎁 صندوق الحظ",
    "🎡 عجلة الربح",
    "🎲 رمية النرد",
    "📜 سجل الألعاب",
    "📊 إحصائيات الألعاب",
    "🏆 إنجازاتي",

    "📱 آسيا 5$",
    "📱 آسيا 10$",
    "📡 أثير 5$",
    "📡 أثير 10$",
    "📋 بطاقات آسيا",
    "📋 بطاقات أثير",
    "🛒 مشترياتي",
    "📜 سجل المتجر",

    "🛟 التواصل مع الدعم",
    "📘 دليل الاستخدام",
    "❓ الأسئلة الشائعة",
    "🔗 روابط مهمة",

    "🧠 تحليلي المالي",
    "📈 أدائي الاستثماري",
    "🎯 توصية اليوم",
    "📊 مقارنة الأرباح",
    "🔥 مستوى النشاط",

    "👥 رابط الإحالة",
    "🎁 مكافآت الإحالة",
    "📊 إحصائيات الإحالة",
    "🏆 أفضل المحيلين",

    "📤 طلب سحب جديد",
    "📜 حالة السحب",
    "💳 وسائل السحب",
    "📋 شروط السحب",

    "🔄 تحويل النقاط",
    "📜 سجل التحويلات",
    "📋 شروط التحويل",
    "💸 رسوم التحويل",

    "💰 شراء النقاط",
    "📤 بيع النقاط",
    "🛒 عروضي",
    "📜 سجل السوق",
    "📈 سعر السوق",
    "📋 تعليمات السوق",

    "🎁 استلام الهدية اليومية",
    "📜 سجل الهدايا",
    "🔥 مكافآت النشاط",
    "⏰ وقت الهدية القادمة",

    "🪪 رفع هوية وطنية",
    "🪪 رفع بطاقة أحوال",
    "📜 حالة التوثيق",
    "📘 تعليمات التوثيق",

    "❌ إلغاء العملية",
    "⬅️ رجوع للقائمة الرئيسية",
    "رجوع",
    "⬅️ رجوع",
}


# =========================================================
# أدوات
# =========================================================
def _safe_name(value: str | None) -> str:
    text = str(value or "").strip()
    if not text:
        return "عزيزي المستخدم"
    return escape(text)


def _is_command(text: str) -> bool:
    return str(text or "").strip().startswith("/")


def _is_admin(user_id: int) -> bool:
    try:
        return int(user_id) == int(ADMIN_ID)
    except Exception:
        return False


def _section(title: str, body: str) -> str:
    return f"━━━━━━━━━━━━━━━\n<b>{title}</b>\n\n{body}"


def _build_banned_text(full_name: str) -> str:
    return (
        f"🚫 <b>مرحباً {full_name}</b>\n\n"
        "تم تقييد الوصول إلى حسابك حالياً.\n"
        "إذا كنت تعتقد أن هذا حصل بالخطأ، تواصل مع الدعم أو الإدارة."
    )


def _build_unknown_text(full_name: str, is_admin: bool = False) -> str:
    admin_hint = (
        "\n👑 <b>وصول إداري:</b> تقدر تدخل إلى <b>لوحة الأدمن</b> مباشرة من القائمة الرئيسية."
        if is_admin else ""
    )

    intro = (
        f"✨ <b>أهلاً بك {full_name}</b>\n\n"
        "الرسالة أو النص الذي أرسلته غير مرتبط حالياً بزر أو أمر مباشر داخل واجهة البوت."
    )

    sections_body = (
        "👤 حسابي\n"
        "💼 محفظتي\n"
        "🏦 استثماري\n"
        "💳 القروض\n"
        "💰 شراء النقاط\n"
        "📊 سوق النقاط\n"
        "📤 السحب\n"
        "🔄 تحويل النقاط\n"
        "🎮 الألعاب\n"
        "🛍 المتجر\n"
        "👥 الإحالة\n"
        "🎁 الهدية اليومية\n"
        "🧠 التحليلات\n"
        "🛟 الدعم\n"
        "ℹ️ حول البوت"
    )

    tips = (
        "• استخدم الأزرار الظاهرة أسفل المحادثة للتنقل\n"
        "• بعض الأقسام تعمل من خلال أزرار مباشرة فقط\n"
        "• إذا كنت تبحث عن خدمة معينة، ادخل من القائمة الرئيسية"
    )

    footer = (
        "📌 تم تصميم الواجهة لتكون واضحة، كلاسيكية، وسهلة الاستخدام."
        f"{admin_hint}"
    )

    parts = [
        intro,
        _section("📌 الأقسام الرئيسية", sections_body),
        _section("🧭 ملاحظات سريعة", tips),
        footer,
    ]
    return "\n\n".join(parts)


# =========================================================
# المعالج العام
# مهم: هذا الراوتر يجب أن يكون آخر واحد في bot.py
# =========================================================
@router.message(F.text)
async def common_handler(message: Message):
    if not message.from_user:
        return

    text = (message.text or "").strip()
    if not text:
        return

    # الأوامر لا يتدخل بيها common
    if _is_command(text):
        return

    # الأزرار المعروفة لا يتدخل بيها common
    if text in KNOWN_BUTTONS:
        return

    user = await get_user(message.from_user.id)
    if user and int(user["is_banned"] or 0) == 1:
        await message.answer(
            _build_banned_text(_safe_name(message.from_user.full_name)),
            reply_markup=main_menu(user_id=message.from_user.id),
            parse_mode="HTML",
        )
        return

    # فحص الاشتراك الإجباري
    if not await ensure_user_passed_force_join(message, message.bot):
        return

    full_name = _safe_name(message.from_user.full_name)
    is_admin = _is_admin(message.from_user.id)

    await message.answer(
        _build_unknown_text(full_name, is_admin=is_admin),
        reply_markup=main_menu(user_id=message.from_user.id),
        parse_mode="HTML",
    )

    # زر الرابط إذا كان مفعّل
    link_kb = await build_support_link_keyboard()
    if link_kb:
        await message.answer(
            "🔗 <b>روابط مهمة لك</b>",
            reply_markup=link_kb,
            parse_mode="HTML",
        )