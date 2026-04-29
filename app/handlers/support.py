from __future__ import annotations

from html import escape

from aiogram import F, Router
from aiogram.types import Message

from app.keyboards import main_menu

router = Router()

ADMIN_ID = 6801424999
SUPPORT_USERNAME = "@AmeerAliam"
SUPPORT_HOURS = "متابعة يومية حسب توفر الإدارة"

SUPPORT_TEXTS = {
    "🛟 الدعم",
    "📞 الدعم",
    "الدعم",
    "🛟 التواصل مع الدعم",
}


# =========================================================
# أدوات عامة
# =========================================================
def _safe_name(value: str | None) -> str:
    text = str(value or "").strip()
    return escape(text) if text else "عزيزي المستخدم"


def _safe_text(value: object, default: str = "غير محدد") -> str:
    text = str(value or "").strip()
    return escape(text) if text else default


def _is_admin(user_id: int) -> bool:
    try:
        return int(user_id) == int(ADMIN_ID)
    except Exception:
        return False


def _section(title: str, body: str) -> str:
    return f"━━━━━━━━━━━━━━━\n<b>{title}</b>\n\n{body}"


def _main_menu_for(message: Message):
    is_admin = _is_admin(message.from_user.id) if message.from_user else False
    return main_menu(is_admin=is_admin)


# =========================================================
# النصوص
# =========================================================
def _build_intro(full_name: str) -> str:
    return (
        f"🛟 <b>الدعم الفني في التضامن</b>\n\n"
        f"أهلاً بك <b>{full_name}</b>\n"
        "هذا القسم مخصص لمساعدتك في كل ما يتعلق بحسابك، الاستثمار، السحب، التحويل، "
        "والمشاكل الفنية داخل البوت.\n\n"
        "💎 هدفنا هو تقديم تجربة واضحة، مستقرة، وسريعة داخل التضامن."
    )


def _build_topics() -> str:
    return (
        "• مشاكل السحب أو التحويل\n"
        "• الاستفسار عن الاستثمار والعدادات\n"
        "• مراجعة العمليات أو الرصيد\n"
        "• متابعة طلبات الشراء أو التوثيق\n"
        "• أي خلل أو تأخير داخل البوت\n"
        "• الاستفسارات العامة عن الخدمات"
    )


def _build_contact() -> str:
    return (
        f"• حساب الدعم: <b>{_safe_text(SUPPORT_USERNAME)}</b>\n"
        f"• أوقات المتابعة: <b>{_safe_text(SUPPORT_HOURS)}</b>"
    )


def _build_smart_tips() -> str:
    return (
        "• اكتب مشكلتك بشكل واضح ومختصر\n"
        "• إذا كانت المشكلة تخص السحب، اذكر المبلغ والوقت والوسيلة\n"
        "• إذا كانت تخص الاستثمار، اذكر اسم أو قيمة العداد\n"
        "• إذا كانت تخص الرصيد، وضّح ما الذي حدث بالضبط\n"
        "• إذا كانت تخص الشراء، اذكر رقم الطلب إن وجد\n"
        "• إرسال التفاصيل الصحيحة يسرّع المراجعة والحل"
    )


def _build_priority_note() -> str:
    return (
        "⚡ <b>ملاحظة مهمة</b>\n\n"
        "كلما كانت رسالتك أوضح، كانت المراجعة أسرع.\n"
        "الدعم يشتغل بشكل أفضل لما ترسل المشكلة مع التفاصيل الأساسية مباشرة بدون رسائل متفرقة."
    )


def _build_footer() -> str:
    return (
        "🚀 <b>جاهزون لمساعدتك</b>\n"
        f"راسل: <b>{_safe_text(SUPPORT_USERNAME)}</b>\n"
        "وسيتم متابعة طلبك بأفضل شكل ممكن."
    )


def _build_support_text(full_name: str) -> str:
    return "\n\n".join(
        [
            _build_intro(full_name),
            _section("📌 يمكنك التواصل معنا بخصوص", _build_topics()),
            _section("📞 طريقة التواصل", _build_contact()),
            _section("🧠 نصائح لتسريع المساعدة", _build_smart_tips()),
            _build_priority_note(),
            _build_footer(),
        ]
    )


# =========================================================
# المعالج
# =========================================================
@router.message(F.text.in_(SUPPORT_TEXTS))
async def support_handler(message: Message):
    if not message.from_user:
        return

    full_name = _safe_name(message.from_user.full_name)

    await message.answer(
        _build_support_text(full_name),
        reply_markup=_main_menu_for(message),
        parse_mode="HTML",
    )