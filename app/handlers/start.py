from aiogram import Router
from aiogram.filters import CommandStart
from aiogram.types import Message

from app.keyboards import main_menu
from app.services.db import ensure_user, create_referral

router = Router()


def extract_referral_id(start_param: str | None) -> int | None:
    if not start_param:
        return None
    try:
        return int(start_param)
    except Exception:
        return None


@router.message(CommandStart(deep_link=True))
async def start_with_ref(message: Message, command: CommandStart):
    user_id = message.from_user.id
    full_name = message.from_user.full_name
    username = message.from_user.username
    invited_by = extract_referral_id(command.args)

    is_new = await ensure_user(
        user_id=user_id,
        full_name=full_name,
        username=username,
        invited_by=invited_by if invited_by and invited_by != user_id else None,
    )

    if is_new and invited_by and invited_by != user_id:
        await create_referral(invited_by, user_id, reward_points=100)

    text = (
        f"👋 أهلاً بك {full_name}\n\n"
        "🌟 مرحبًا بك في بوت التضامن\n\n"
        "✅ تم تسجيلك بنجاح\n"
        "🎁 حصلت على 1000 نقطة هدية تسجيل\n"
        "🎁 الهدية اليومية: 250 نقطة كل 24 ساعة\n"
        "👥 نظام الإحالة: 100 نقطة لكل مستخدم جديد\n"
        "📈 يمكنك البدء من الأقسام بالأسفل\n\n"
        "اختر من القائمة:"
    )
    await message.answer(text, reply_markup=main_menu())


@router.message(CommandStart())
async def start_handler(message: Message):
    user_id = message.from_user.id
    full_name = message.from_user.full_name
    username = message.from_user.username

    is_new = await ensure_user(
        user_id=user_id,
        full_name=full_name,
        username=username,
    )

    if is_new:
        text = (
            f"👋 أهلاً بك {full_name}\n\n"
            "🌟 مرحبًا بك في بوت التضامن\n\n"
            "✅ تم تسجيلك بنجاح\n"
            "🎁 حصلت على 1000 نقطة هدية تسجيل\n"
            "📈 ابدأ رحلتك من القائمة بالأسفل:"
        )
    else:
        text = (
            f"👋 أهلاً بعودتك {full_name}\n\n"
            "🌟 بوت التضامن جاهز لخدمتك\n"
            "اختر من القائمة بالأسفل:"
        )

    await message.answer(text, reply_markup=main_menu())