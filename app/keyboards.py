from __future__ import annotations

from aiogram.types import KeyboardButton, ReplyKeyboardMarkup


# =========================
# إعدادات الأدمن
# =========================
ADMIN_ID = 6801424999


# =========================
# أدوات مساعدة
# =========================
def _row(*texts: str) -> list[KeyboardButton]:
    return [KeyboardButton(text=text) for text in texts]


def _back_row() -> list[KeyboardButton]:
    return [KeyboardButton(text="⬅️ رجوع للقائمة الرئيسية")]


def _admin_row() -> list[KeyboardButton]:
    return [KeyboardButton(text="👑 الأدمن")]


def _menu(
    keyboard: list[list[KeyboardButton]],
    placeholder: str,
) -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=keyboard,
        resize_keyboard=True,
        one_time_keyboard=False,
        selective=False,
        input_field_placeholder=placeholder,
    )


def _is_admin_user(user_id: int | bool | None = None, is_admin: bool = False) -> bool:
    if is_admin:
        return True
    try:
        return int(user_id or 0) == int(ADMIN_ID)
    except Exception:
        return False


# =========================
# القائمة الرئيسية
# =========================
def main_menu(user_id: int | bool | None = None, is_admin: bool = False) -> ReplyKeyboardMarkup:
    admin_mode = _is_admin_user(user_id=user_id, is_admin=is_admin)

    keyboard = [
        _row("👤 حسابي", "💼 محفظتي"),
        _row("🏦 استثماري", "💳 القروض"),
        _row("📊 سوق النقاط", "📤 السحب"),
        _row("🔄 تحويل النقاط", "🛍 المتجر"),
        _row("🎮 الألعاب", "🎁 الهدية اليومية"),
        _row("👥 الإحالة", "🧠 التحليلات"),
        _row("🪪 التوثيق", "🛟 الدعم"),
        _row("ℹ️ حول البوت"),
    ]

    if admin_mode:
        keyboard.append(_admin_row())

    return _menu(
        keyboard,
        "اختر القسم الذي تريد فتحه...",
    )


# =========================
# قائمة الأدمن
# =========================
def admin_menu(user_id: int | bool | None = None, is_admin: bool = False) -> ReplyKeyboardMarkup:
    admin_mode = _is_admin_user(user_id=user_id, is_admin=is_admin)

    keyboard = [
        _row("📊 إحصائيات البوت", "👤 الدخول على مستخدم"),
        _row("➕ إضافة نقاط", "➖ خصم نقاط"),
        _row("🔒 حجز رصيد", "🔓 فك الحجز"),
        _row("🧊 تجميد", "🔥 فك التجميد"),
        _row("⛔ حظر مستخدم", "✅ إلغاء الحظر"),
        _row("📤 إدارة السحب", "💳 طلبات شراء النقاط"),
        _row("💳 عرض القروض", "🏦 عرض الاستثمار"),
        _row("🪪 طلبات التوثيق", "📊 إدارة سوق النقاط"),
        _row("📣 إذاعة جماعية", "📝 رسالة لمستخدم"),
        _row("🔗 تعديل رابط", "📡 القنوات الإجبارية"),
        _row("⚙️ تعديل إعداد"),
        _back_row(),
    ]

    if admin_mode:
        keyboard.append(_admin_row())

    return _menu(
        keyboard,
        "اختر من لوحة الأدمن...",
    )


# =========================
# قائمة الملف الشخصي
# =========================
def profile_menu(user_id: int | bool | None = None, is_admin: bool = False) -> ReplyKeyboardMarkup:
    admin_mode = _is_admin_user(user_id=user_id, is_admin=is_admin)

    keyboard = [
        _row("👤 ملفي الشخصي", "🪪 توثيق الحساب"),
        _row("📜 سجل الحركات", "📈 سجل الأرباح"),
        _row("🔔 إشعاراتي", "🛡 أمان الحساب"),
        _back_row(),
    ]

    if admin_mode:
        keyboard.append(_admin_row())

    return _menu(
        keyboard,
        "اختر من الملف الشخصي...",
    )


# =========================
# قائمة الاستثمار
# =========================
def invest_menu(user_id: int | bool | None = None, is_admin: bool = False) -> ReplyKeyboardMarkup:
    admin_mode = _is_admin_user(user_id=user_id, is_admin=is_admin)

    keyboard = [
        _row("🏦 عرض الخطط الاستثمارية", "📈 ملخص استثماري"),
        _row("💎 توصية استثمارية", "🚀 ترقية عدادي"),
        _row("📜 سجل الاستثمار", "🎯 أفضل خطة لي"),
        _back_row(),
    ]

    if admin_mode:
        keyboard.append(_admin_row())

    return _menu(
        keyboard,
        "اختر من مركز الاستثمار...",
    )


# =========================
# قائمة القروض
# =========================
def loans_menu(user_id: int | bool | None = None, is_admin: bool = False) -> ReplyKeyboardMarkup:
    admin_mode = _is_admin_user(user_id=user_id, is_admin=is_admin)

    keyboard = [
        _row("🏦 كشف أنظمة القروض", "🧮 احسب قرضي الآن"),
        _row("💸 طلب قرض مباشر", "📜 قرضي الحالي"),
        _row("📅 جدول الاستقطاع", "📊 تحليل القرض"),
        _row("💳 خطة 6 أشهر • 4%", "💳 خطة 8 أشهر • 5.5%"),
        _row("💳 خطة 10 أشهر • 7%", "💳 خطة 12 شهر • 9%"),
        _row("💳 خطة 15 شهر • 12%"),
        _back_row(),
    ]

    if admin_mode:
        keyboard.append(_admin_row())

    return _menu(
        keyboard,
        "اختر من قسم القروض...",
    )


# =========================
# قائمة المحفظة
# =========================
def wallet_menu(user_id: int | bool | None = None, is_admin: bool = False) -> ReplyKeyboardMarkup:
    admin_mode = _is_admin_user(user_id=user_id, is_admin=is_admin)

    keyboard = [
        _row("💼 عرض المحفظة", "📈 أرباحي"),
        _row("📤 طلب سحب", "🔄 تحويل النقاط"),
        _row("📜 سجل الحركات", "🎯 توصية مالية"),
        _back_row(),
    ]

    if admin_mode:
        keyboard.append(_admin_row())

    return _menu(
        keyboard,
        "اختر من مركز المحفظة...",
    )


# =========================
# قائمة شراء النقاط
# =========================
def payments_menu(user_id: int | bool | None = None, is_admin: bool = False) -> ReplyKeyboardMarkup:
    admin_mode = _is_admin_user(user_id=user_id, is_admin=is_admin)

    keyboard = [
        _row("💳 شراء عبر زين كاش", "💳 شراء عبر ماستر كارد"),
        _row("📤 رفع إثبات دفع", "📜 طلباتي"),
        _row("📘 تعليمات الشراء", "💲 أسعار النقاط"),
        _back_row(),
    ]

    if admin_mode:
        keyboard.append(_admin_row())

    return _menu(
        keyboard,
        "اختر وسيلة شراء النقاط...",
    )


# =========================
# قائمة الألعاب
# =========================
def games_menu(user_id: int | bool | None = None, is_admin: bool = False) -> ReplyKeyboardMarkup:
    admin_mode = _is_admin_user(user_id=user_id, is_admin=is_admin)

    keyboard = [
        _row("🎁 صندوق الحظ", "🎡 عجلة الربح"),
        _row("🎲 رمية النرد", "📜 سجل الألعاب"),
        _row("📊 إحصائيات الألعاب", "🏆 إنجازاتي"),
        _back_row(),
    ]

    if admin_mode:
        keyboard.append(_admin_row())

    return _menu(
        keyboard,
        "اختر من قسم الألعاب...",
    )


# =========================
# قائمة المتجر
# =========================
def shop_menu(user_id: int | bool | None = None, is_admin: bool = False) -> ReplyKeyboardMarkup:
    admin_mode = _is_admin_user(user_id=user_id, is_admin=is_admin)

    keyboard = [
        _row("📱 آسيا 5$", "📱 آسيا 10$"),
        _row("📡 أثير 5$", "📡 أثير 10$"),
        _row("📋 بطاقات آسيا", "📋 بطاقات أثير"),
        _row("🛒 مشترياتي", "📜 سجل المتجر"),
        _back_row(),
    ]

    if admin_mode:
        keyboard.append(_admin_row())

    return _menu(
        keyboard,
        "اختر من قسم المتجر...",
    )


# =========================
# قائمة الدعم
# =========================
def support_menu(user_id: int | bool | None = None, is_admin: bool = False) -> ReplyKeyboardMarkup:
    admin_mode = _is_admin_user(user_id=user_id, is_admin=is_admin)

    keyboard = [
        _row("🛟 التواصل مع الدعم", "ℹ️ حول البوت"),
        _row("📘 دليل الاستخدام", "❓ الأسئلة الشائعة"),
        _row("🔗 روابط مهمة"),
        _back_row(),
    ]

    if admin_mode:
        keyboard.append(_admin_row())

    return _menu(
        keyboard,
        "اختر من مركز الدعم...",
    )


# =========================
# قائمة التحليلات
# =========================
def analytics_menu(user_id: int | bool | None = None, is_admin: bool = False) -> ReplyKeyboardMarkup:
    admin_mode = _is_admin_user(user_id=user_id, is_admin=is_admin)

    keyboard = [
        _row("🧠 تحليلي المالي", "📈 أدائي الاستثماري"),
        _row("🎯 توصية اليوم", "📊 مقارنة الأرباح"),
        _row("🔥 مستوى النشاط", "🏆 إنجازاتي"),
        _back_row(),
    ]

    if admin_mode:
        keyboard.append(_admin_row())

    return _menu(
        keyboard,
        "اختر من مركز التحليلات...",
    )


# =========================
# قائمة الإحالة
# =========================
def referral_menu(user_id: int | bool | None = None, is_admin: bool = False) -> ReplyKeyboardMarkup:
    admin_mode = _is_admin_user(user_id=user_id, is_admin=is_admin)

    keyboard = [
        _row("👥 رابط الإحالة", "🎁 مكافآت الإحالة"),
        _row("📊 إحصائيات الإحالة", "🏆 أفضل المحيلين"),
        _back_row(),
    ]

    if admin_mode:
        keyboard.append(_admin_row())

    return _menu(
        keyboard,
        "اختر من قسم الإحالة...",
    )


# =========================
# قائمة السحب
# =========================
def withdraw_menu(user_id: int | bool | None = None, is_admin: bool = False) -> ReplyKeyboardMarkup:
    admin_mode = _is_admin_user(user_id=user_id, is_admin=is_admin)

    keyboard = [
        _row("📤 طلب سحب جديد", "📜 حالة السحب"),
        _row("💳 وسائل السحب", "📋 شروط السحب"),
        _back_row(),
    ]

    if admin_mode:
        keyboard.append(_admin_row())

    return _menu(
        keyboard,
        "اختر من قسم السحب...",
    )


# =========================
# قائمة التحويل
# =========================
def transfer_menu(user_id: int | bool | None = None, is_admin: bool = False) -> ReplyKeyboardMarkup:
    admin_mode = _is_admin_user(user_id=user_id, is_admin=is_admin)

    keyboard = [
        _row("🔄 تحويل النقاط", "📜 سجل التحويلات"),
        _row("📋 شروط التحويل", "💸 رسوم التحويل"),
        _back_row(),
    ]

    if admin_mode:
        keyboard.append(_admin_row())

    return _menu(
        keyboard,
        "اختر من قسم التحويل...",
    )


# =========================
# قائمة السوق
# =========================
def points_market_menu(user_id: int | bool | None = None, is_admin: bool = False) -> ReplyKeyboardMarkup:
    admin_mode = _is_admin_user(user_id=user_id, is_admin=is_admin)

    keyboard = [
        _row("💰 شراء النقاط", "📤 بيع النقاط"),
        _row("🛒 عروضي", "📜 سجل السوق"),
        _row("📈 سعر السوق", "📋 تعليمات السوق"),
        _back_row(),
    ]

    if admin_mode:
        keyboard.append(_admin_row())

    return _menu(
        keyboard,
        "اختر من سوق النقاط...",
    )


# =========================
# قائمة الهدية اليومية
# =========================
def daily_gift_menu(user_id: int | bool | None = None, is_admin: bool = False) -> ReplyKeyboardMarkup:
    admin_mode = _is_admin_user(user_id=user_id, is_admin=is_admin)

    keyboard = [
        _row("🎁 استلام الهدية اليومية", "📜 سجل الهدايا"),
        _row("🔥 مكافآت النشاط", "⏰ وقت الهدية القادمة"),
        _back_row(),
    ]

    if admin_mode:
        keyboard.append(_admin_row())

    return _menu(
        keyboard,
        "اختر من مركز الهدية اليومية...",
    )


# =========================
# قائمة التوثيق
# =========================
def kyc_menu(user_id: int | bool | None = None, is_admin: bool = False) -> ReplyKeyboardMarkup:
    admin_mode = _is_admin_user(user_id=user_id, is_admin=is_admin)

    keyboard = [
        _row("✅ ابدأ التوثيق", "📄 حالة التوثيق"),
        _row("📘 تعليمات التوثيق"),
        _back_row(),
    ]

    if admin_mode:
        keyboard.append(_admin_row())

    return _menu(
        keyboard,
        "اختر من قسم توثيق الحساب...",
    )


# =========================
# قائمة الإلغاء
# =========================
def cancel_menu(user_id: int | bool | None = None, is_admin: bool = False) -> ReplyKeyboardMarkup:
    admin_mode = _is_admin_user(user_id=user_id, is_admin=is_admin)

    keyboard = [
        _row("❌ إلغاء العملية"),
        _back_row(),
    ]

    if admin_mode:
        keyboard.append(_admin_row())

    return _menu(
        keyboard,
        "يمكنك الإلغاء أو الرجوع...",
    )