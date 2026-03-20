from aiogram import Router
from aiogram.types import Message

from app.services.db import get_investments_summary

router = Router()


def fmt_points(value: int) -> str:
    return f"{int(value):,}"


@router.message(lambda message: (message.text or "") == "📈 الاستثمار")
async def invest_handler(message: Message):
    summary = await get_investments_summary(message.from_user.id)

    active_value = int(summary["active_value"] or 0)
    daily_profit = int(summary["daily_profit"] or 0)
    total_cost = int(summary["total_cost"] or 0)
    total_count = int(summary["total_count"] or 0)

    text = (
        "📈 الاستثمار\n\n"
        "الخطط المتوفرة حاليًا:\n"
        "• عداد 100\n"
        "• عداد 500\n"
        "• عداد 1000\n"
        "• عداد 5000\n\n"
        "ملخصك الحالي:\n"
        f"عدد العدادات: {total_count}\n"
        f"إجمالي القيمة النشطة: {fmt_points(active_value)} نقطة\n"
        f"الربح اليومي الحالي: {fmt_points(daily_profit)} نقطة\n"
        f"إجمالي تكلفة الشراء: {fmt_points(total_cost)} نقطة\n\n"
        "✅ واجهة الاستثمار جاهزة\n"
        "⏳ الشراء الفعلي سنربطه بالملف القادم."
    )
    await message.answer(text)