from __future__ import annotations

from html import escape

from aiogram import F, Router
from aiogram.types import Message

from app.keyboards import main_menu

router = Router()

INFO_TEXTS = {
    "📘 المعلومات",
    "ℹ️ المعلومات",
    "معلومات",
    "الدليل",
    "🧭 الدليل",
}


def _safe_name(value: str | None) -> str:
    text = str(value or "").strip()
    if not text:
        return "عزيزي المستخدم"
    return escape(text)


def _section(title: str, body: str) -> str:
    return f"━━━━━━━━━━━━━━━\n<b>{title}</b>\n\n{body}"


def _build_intro(full_name: str) -> str:
    return (
        f"🧭 <b>دليل الاستخدام السريع</b>\n\n"
        f"أهلاً بك <b>{full_name}</b>\n"
        "هذا القسم يساعدك على فهم أقسام بوت التضامن بسرعة، "
        "حتى تعرف أين تذهب لكل خدمة أو عملية تحتاجها."
    )


def _build_sections_info() -> str:
    return (
        "• <b>💼 المحفظة</b>: لعرض الرصيد، الرصيد المحجوز، الأرباح، والحركات الأساسية\n"
        "• <b>📈 الاستثمار</b>: لمراجعة العدادات الاستثمارية والشراء أو الترقية بينها\n"
        "• <b>🎁 الهدية اليومية</b>: لاستلام الهدية اليومية وزيادة نشاطك\n"
        "• <b>👥 الإحالة</b>: للحصول على رابط الدعوة وكسب نقاط من المستخدمين الجدد\n"
        "• <b>🏧 السحب</b>: لتقديم طلبات سحب عند استيفاء الشروط المطلوبة\n"
        "• <b>🔄 التحويل</b>: لتحويل النقاط بين المستخدمين داخل البوت\n"
        "• <b>🛍 المتجر</b>: للخدمات أو المنتجات الرقمية المتوفرة\n"
        "• <b>🎮 الألعاب</b>: للأنشطة التفاعلية والمكافآت الإضافية\n"
        "• <b>🛟 الدعم</b>: للتواصل عند وجود مشكلة أو استفسار"
    )


def _build_how_to_start() -> str:
    return (
        "• إذا كنت مستخدمًا جديدًا: ابدأ من <b>الهدية اليومية</b> ثم راجع <b>المحفظة</b>\n"
        "• إذا تريد تنمية رصيدك: استخدم <b>الإحالة</b> واطّلع على <b>الاستثمار</b>\n"
        "• إذا تريد سحب أو تحويل: تأكد أولاً من <b>الرصيد المتاح</b>\n"
        "• إذا واجهت أي مشكلة: اذهب مباشرة إلى <b>قسم الدعم</b>"
    )


def _build_smart_notes() -> str:
    return (
        "• بعض الأقسام تعتمد على حالة حسابك الحالية\n"
        "• الرصيد المحجوز لا يكون متاحًا دائمًا للاستخدام\n"
        "• الترقية في الاستثمار تعتمد على <b>فرق السعر فقط</b>\n"
        "• النشاط اليومي يساعدك على بناء رصيدك بشكل أسرع"
    )


def _build_footer() -> str:
    return (
        "💎 <b>التضامن</b> مصمم ليكون واضحًا، مرتبًا، وسهل الاستخدام.\n"
        "استخدم الأزرار الرئيسية وانتقل بين الأقسام حسب حاجتك."
    )


def _build_info_text(full_name: str) -> str:
    parts = [
        _build_intro(full_name),
        _section("📚 أهم الأقسام داخل البوت", _build_sections_info()),
        _section("🚀 من أين تبدأ؟", _build_how_to_start()),
        _section("🧠 ملاحظات ذكية", _build_smart_notes()),
        _build_footer(),
    ]
    return "\n\n".join(parts)


@router.message(F.text.in_(INFO_TEXTS))
async def info_support_handler(message: Message):
    if not message.from_user:
        return

    full_name = _safe_name(message.from_user.full_name)

    await message.answer(
        _build_info_text(full_name),
        reply_markup=main_menu(),
        parse_mode="HTML",
    )