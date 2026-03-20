from aiogram.types import ReplyKeyboardMarkup, KeyboardButton


def main_menu() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="💼 المحفظة"), KeyboardButton(text="📈 الاستثمار")],
            [KeyboardButton(text="🎁 الهدية اليومية"), KeyboardButton(text="👥 الإحالة")],
            [KeyboardButton(text="📤 السحب"), KeyboardButton(text="🛟 الدعم")],
            [KeyboardButton(text="ℹ️ عن البوت")],
        ],
        resize_keyboard=True,
        input_field_placeholder="اختر من القائمة",
    )