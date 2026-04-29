from __future__ import annotations

from html import escape

from aiogram import Router
from aiogram.types import Message

from app.keyboards import main_menu

router = Router()

BOT_NAME = "التضامن"
BOT_VERSION = "1.0"
SUPPORT_USERNAME = "@AmeerAliam"


def _is_admin(user_id: int) -> bool:
    try:
        return int(user_id) == 6801424999
    except Exception:
        return False


def _safe_name(value: str | None) -> str:
    text = str(value or "").strip()
    return escape(text) if text else "عزيزي المستخدم"


def _build_intro(full_name: str) -> str:
    return (
        f"ℹ️ <b>حول بوت {BOT_NAME}</b>\n\n"
        f"أهلاً بك {full_name}\n"
        f"<b>{BOT_NAME}</b> هو بوت ذكي ومتطور مصمم ليمنحك تجربة قوية في "
        f"<b>الربح</b> و<b>الاستثمار</b> و<b>المكافآت</b> و<b>الخدمات الرقمية</b> "
        f"ضمن نظام واضح وسهل الاستخدام."
    )


def _build_features() -> str:
    return (
        "💎 <b>أهم مزايا البوت</b>\n"
        "• هدية تسجيل للمستخدم الجديد\n"
        "• هدية يومية تعزز نشاطك داخل البوت\n"
        "• نظام إحالة يمنحك نقاطًا عند دعوة مستخدمين جدد\n"
        "• عدادات استثمارية متعددة المستويات حتى المليون\n"
        "• محفظة ذكية تعرض رصيدك وحركتك المالية بوضوح\n"
        "• خدمات سحب وتحويل داخلية منظمة\n"
        "• متجر وخدمات إضافية ضمن تجربة واحدة متكاملة"
    )


def _build_investment_info() -> str:
    return (
        "📈 <b>عن الاستثمار داخل التضامن</b>\n"
        "يعتمد البوت على نظام عدادات استثمارية واضح ومتصاعد، "
        "بحيث يحصل المستخدم على ربح يومي ثابت حسب قيمة العداد الذي يفعّله.\n\n"
        "كما أن الترقية بين العدادات تتم بآلية ذكية تعتمد على "
        "<b>فرق السعر فقط</b>، مما يجعل الصعود إلى المستويات الأعلى أكثر مرونة."
    )


def _build_confidence_text() -> str:
    return (
        "🔐 <b>الوضوح والثقة</b>\n"
        "تم تصميم أقسام البوت لتكون واضحة ومترابطة، بحيث يستطيع المستخدم "
        "فهم رصيده، استثماره، أرباحه، وسحوباته بسهولة.\n\n"
        "الهدف من التضامن هو تقديم تجربة منظمة، محفزة، وقابلة للتطوير بشكل مستمر."
    )


def _build_support_text() -> str:
    return (
        "🛟 <b>الدعم والمتابعة</b>\n"
        "للتواصل أو الاستفسار أو متابعة أي حالة خاصة، يمكنك الرجوع إلى قسم الدعم "
        f"أو مراسلة الإدارة عبر: <b>{escape(SUPPORT_USERNAME)}</b>"
    )


def _build_footer() -> str:
    return (
        f"🚀 <b>{BOT_NAME}</b> | الإصدار: <b>{BOT_VERSION}</b>\n"
        "ابدأ من الأقسام الرئيسية، واستفد من المزايا خطوة بخطوة حتى تبني رصيدك وتتقدم داخل النظام."
    )


@router.message(
    lambda message: (message.text or "").strip()
    in {"ℹ️ حول البوت", "📘 حول البوت", "حول البوت", "عن البوت"}
)
async def about_handler(message: Message):
    if not message.from_user:
        return

    full_name = _safe_name(message.from_user.full_name)
    is_admin = _is_admin(message.from_user.id)

    text = "\n\n".join(
        [
            _build_intro(full_name),
            _build_features(),
            _build_investment_info(),
            _build_confidence_text(),
            _build_support_text(),
            _build_footer(),
        ]
    )

    await message.answer(
        text,
        reply_markup=main_menu(is_admin=is_admin),
        parse_mode="HTML",
    )