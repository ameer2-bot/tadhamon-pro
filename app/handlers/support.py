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
}


def _safe_name(value: str | None) -> str:
    text = str(value or "").strip()
    if not text:
        return "عزيزي المستخدم"
    return escape(text)


def _is_admin(user_id: int) -> bool:
    try:
        return int(user_id) == int(ADMIN_ID)
    except Exception:
        return False


def _section(title: str, body: str) -> str:
    return f"━━━━━━━━━━━━━━━\n<b>{title}</b>\n\n{body}"


def _build_intro(full_name: str) -> str:
    return (
        f"🛟 <b>الدعم الفني في التضامن</b>\n\n"
        f"أهلاً بك <b>{full_name}</b>\n"
        "نحن هنا لمساعدتك في كل ما يتعلق بحسابك، الاستثمار، السحب، والتحويل.\n\n"
        "💎 هدفنا هو تقديم تجربة واضحة، مستقرة، وسريعة داخل البوت."
    )


def _build_topics() -> str:
    return (
        "• مشاكل السحب أو التحويل\n"
        "• الاستفسار عن الاستثمار والعدادات\n"
        "• مراجعة العمليات أو الرصيد\n"
        "• أي خلل أو تأخير داخل البوت\n"
        "• الاستفسارات العامة عن الخدمات"
    )


def _build_contact() -> str:
    return (
        f"• حساب الدعم: <b>{SUPPORT_USERNAME}</b>\n"
        f"• أوقات المتابعة: <b>{SUPPORT_HOURS}</b>"
    )


def _build_smart_tips() -> str:
    return (
        "• اكتب مشكلتك بشكل واضح ومختصر\n"
        "• إذا كانت المشكلة تخص السحب، اذكر المبلغ والوقت\n"
        "• إذا كانت تخص الاستثمار، اذكر اسم أو قيمة العداد\n"
        "• إذا كانت تخص الرصيد، وضّح ما الذي حدث بالضبط\n"
        "• إرسال التفاصيل الصحيحة يسرّع المراجعة والحل"
    )


def _build_footer() -> str:
    return (
        "🚀 <b>جاهزون لمساعدتك</b>\n"
        f"راسل: <b>{SUPPORT_USERNAME}</b>\n"
        "وسيتم متابعة طلبك بأفضل شكل ممكن."
    )


def _build_support_text(full_name: str) -> str:
    parts = [
        _build_intro(full_name),
        _section("📌 يمكنك التواصل معنا بخصوص", _build_topics()),
        _section("📞 طريقة التواصل", _build_contact()),
        _section("🧠 نصائح لتسريع المساعدة", _build_smart_tips()),
        _build_footer(),
    ]
    return "\n\n".join(parts)


@router.message(F.text.in_(SUPPORT_TEXTS))
async def support_handler(message: Message):
    if not message.from_user:
        return

    full_name = _safe_name(message.from_user.full_name)
    is_admin = _is_admin(message.from_user.id)

    await message.answer(
        _build_support_text(full_name),
        reply_markup=main_menu(is_admin=is_admin),
        parse_mode="HTML",
    )