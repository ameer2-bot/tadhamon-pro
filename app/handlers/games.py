from __future__ import annotations

import random
from datetime import datetime, timezone
from html import escape

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import Message, ReplyKeyboardMarkup, KeyboardButton

from app.keyboards import games_menu, main_menu
from app.services.db import (
    add_balance,
    deduct_balance,
    execute,
    fetch_all,
    fetch_one,
    get_setting,
    get_user,
)

router = Router()

ADMIN_ID = 6801424999

BACK_TEXTS = {"⬅️ رجوع", "⬅️ رجوع للقائمة الرئيسية", "رجوع"}
CANCEL_TEXTS = {"إلغاء", "الغاء", "❌ إلغاء", "❌ إلغاء العملية", "/cancel"}

GAMES_MENU_TEXTS = {"🎮 الألعاب", "/games", "الألعاب"}
COIN_TEXTS = {"🪙 عملة الحظ", "عملة الحظ", "🪙 لعبة عملة الحظ"}
DICE_TEXTS = {"🎲 النرد", "لعبة النرد", "🎲 لعبة النرد", "🎲 رمية النرد"}
BOX_TEXTS = {"🎁 صندوق الحظ", "صندوق الحظ", "🎁 صندوق الحظ اليومي"}
NUMBER_TEXTS = {"🎯 الرقم الذكي", "الرقم الذكي", "🎯 لعبة الرقم الذكي"}
LOG_TEXTS = {"📜 سجل الألعاب", "سجل الألعاب"}
SMART_TEXTS = {"🔥 التوصية الذكية", "التوصية الذكية", "🎯 اللعبة المقترحة"}

CHOICE_HEADS = {"وجه", "صورة", "هيد", "head", "heads"}
CHOICE_TAILS = {"كتابة", "ذيل", "تيل", "tail", "tails"}

VIP_LEVELS = [
    (0, "🥉 Bronze"),
    (10_000, "🥈 Silver"),
    (50_000, "🥇 Gold"),
    (150_000, "💎 VIP"),
    (400_000, "👑 Elite"),
]

VIP_BOX_BONUS = {
    "🥉 Bronze": 0,
    "🥈 Silver": 25,
    "🥇 Gold": 75,
    "💎 VIP": 150,
    "👑 Elite": 250,
}


class CoinGameStates(StatesGroup):
    waiting_amount = State()
    waiting_choice = State()


class DiceGameStates(StatesGroup):
    waiting_amount = State()


class NumberGameStates(StatesGroup):
    waiting_amount = State()
    waiting_number = State()


def _is_admin(user_id: int) -> bool:
    try:
        return int(user_id) == int(ADMIN_ID)
    except Exception:
        return False


def _to_int(value, default: int = 0) -> int:
    try:
        if isinstance(value, str):
            value = value.replace(",", "").replace(" ", "")
        return int(float(value or 0))
    except Exception:
        return default


def _to_float(value, default: float = 0.0) -> float:
    try:
        return float(value or 0)
    except Exception:
        return default


def _fmt_points(value: int) -> str:
    return f"{_to_int(value):,}"


def _safe_name(value: str | None, default: str = "عزيزي المستخدم") -> str:
    text = str(value or "").strip()
    if not text:
        return default
    return escape(text)


def _safe_get(row, key: str, default=None):
    try:
        return row[key]
    except Exception:
        try:
            return row.get(key, default)
        except Exception:
            return default


def _is_cancel_text(text: str) -> bool:
    value = (text or "").strip()
    return value in CANCEL_TEXTS


def _is_back_text(text: str) -> bool:
    value = (text or "").strip()
    return value in BACK_TEXTS


def _parse_amount(text: str) -> int | None:
    try:
        return int(str(text).replace(",", "").replace(" ", "").strip())
    except Exception:
        return None


def _normalize_coin_choice(text: str) -> str | None:
    value = str(text or "").strip().lower()
    if value in CHOICE_HEADS:
        return "heads"
    if value in CHOICE_TAILS:
        return "tails"
    return None


def _parse_number_choice(text: str) -> int | None:
    value = _parse_amount(text)
    if value is None:
        return None
    if 1 <= value <= 5:
        return value
    return None


def _now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _now_iso() -> str:
    return _now_utc().isoformat()


def _today_key_utc() -> str:
    return _now_utc().strftime("%Y-%m-%d")


async def _get_game_settings() -> dict:
    return {
        "games_enabled": _to_int(await get_setting("games_enabled", 1), 1),
        "coin_enabled": _to_int(await get_setting("coin_enabled", 1), 1),
        "dice_enabled": _to_int(await get_setting("dice_enabled", 1), 1),
        "box_enabled": _to_int(await get_setting("box_enabled", 1), 1),
        "number_enabled": _to_int(await get_setting("number_enabled", 1), 1),
        "min_bet": _to_int(await get_setting("min_bet", 100), 100),
        "max_bet": _to_int(await get_setting("max_bet", 100000), 100000),
        "coin_multiplier": _to_float(await get_setting("coin_multiplier", 1.9), 1.9),
        "dice_multiplier": _to_float(await get_setting("dice_multiplier", 2.0), 2.0),
        "number_multiplier": _to_float(await get_setting("number_multiplier", 4.0), 4.0),
        "number_near_refund_ratio": _to_float(await get_setting("number_near_refund_ratio", 0.5), 0.5),
        "box_min_reward": _to_int(await get_setting("box_min_reward", 50), 50),
        "box_max_reward": _to_int(await get_setting("box_max_reward", 500), 500),
        "games_daily_limit": _to_int(await get_setting("games_daily_limit", 1000000000), 1000000000),
    }


async def _ensure_games_tables():
    await execute(
        """
        CREATE TABLE IF NOT EXISTS game_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            game_type TEXT NOT NULL,
            amount INTEGER NOT NULL DEFAULT 0,
            reward INTEGER NOT NULL DEFAULT 0,
            result TEXT,
            details TEXT,
            created_at TEXT NOT NULL
        )
        """
    )

    await execute(
        """
        CREATE TABLE IF NOT EXISTS daily_boxes (
            user_id INTEGER PRIMARY KEY,
            last_claimed_at TEXT
        )
        """
    )


async def _log_game(
    user_id: int,
    game_type: str,
    amount: int,
    reward: int,
    result: str,
    details: str,
):
    await _ensure_games_tables()
    await execute(
        """
        INSERT INTO game_logs (user_id, game_type, amount, reward, result, details, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (user_id, game_type, amount, reward, result, details, _now_iso()),
    )


async def _has_claimed_box_today(user_id: int) -> bool:
    await _ensure_games_tables()
    row = await fetch_one(
        """
        SELECT last_claimed_at
        FROM daily_boxes
        WHERE user_id = ?
        """,
        (user_id,),
    )
    if not row:
        return False

    last_claimed_at = str(_safe_get(row, "last_claimed_at", "") or "").strip()
    if not last_claimed_at:
        return False

    try:
        last_dt = datetime.fromisoformat(last_claimed_at.replace("Z", "+00:00"))
        return last_dt.date() == _now_utc().date()
    except Exception:
        return False


async def _mark_box_claimed(user_id: int):
    await _ensure_games_tables()
    await execute(
        """
        INSERT INTO daily_boxes (user_id, last_claimed_at)
        VALUES (?, ?)
        ON CONFLICT(user_id) DO UPDATE SET last_claimed_at = excluded.last_claimed_at
        """,
        (user_id, _now_iso()),
    )


async def _get_recent_game_logs(user_id: int, limit: int = 10):
    await _ensure_games_tables()
    return await fetch_all(
        """
        SELECT game_type, amount, reward, result, details, created_at
        FROM game_logs
        WHERE user_id = ?
        ORDER BY id DESC
        LIMIT ?
        """,
        (user_id, limit),
    )


async def _get_today_total_bets(user_id: int) -> int:
    await _ensure_games_tables()
    row = await fetch_one(
        """
        SELECT COALESCE(SUM(amount), 0) AS total
        FROM game_logs
        WHERE user_id = ?
          AND substr(created_at, 1, 10) = ?
        """,
        (user_id, _today_key_utc()),
    )
    return _to_int(_safe_get(row, "total", 0))


def _get_vip_title(total_profit: int) -> str:
    current = VIP_LEVELS[0][1]
    for needed, title in VIP_LEVELS:
        if total_profit >= needed:
            current = title
    return current


def _get_next_vip_text(total_profit: int) -> str:
    for needed, title in VIP_LEVELS:
        if total_profit < needed:
            remain = needed - total_profit
            return f"المستوى القادم: <b>{title}</b> بعد <b>{_fmt_points(remain)}</b> نقطة ربح"
    return "وصلت إلى أعلى مستوى ألعاب حاليًا"


def _build_vip_section(total_profit: int) -> str:
    vip = _get_vip_title(total_profit)
    return (
        "👑 <b>مستوى اللاعب</b>\n"
        f"• مستواك الحالي: <b>{vip}</b>\n"
        f"• إجمالي أرباحك الصافية من الألعاب: <b>{_fmt_points(total_profit)}</b> نقطة\n"
        f"• {_get_next_vip_text(total_profit)}"
    )


def _build_smart_recommendation(balance: int, total_profit: int) -> str:
    if balance < 500:
        return (
            "🔥 <b>التوصية الذكية</b>\n\n"
            "• الأفضل لك الآن: <b>🎁 صندوق الحظ اليومي</b>\n"
            "• لأن رصيدك منخفض حالياً وتحتاج بداية آمنة.\n"
            "• بعدها جرّب <b>🪙 عملة الحظ</b> برهان صغير."
        )

    if balance < 5_000:
        return (
            "🔥 <b>التوصية الذكية</b>\n\n"
            "• الأفضل لك الآن: <b>🪙 عملة الحظ</b>\n"
            "• ابدأ بمبالغ صغيرة وراقب سجل نتائجك.\n"
            "• بعدها وسّع على <b>🎯 الرقم الذكي</b> إذا صار عندك رصيد أعلى."
        )

    if total_profit >= 50_000:
        return (
            "🔥 <b>التوصية الذكية</b>\n\n"
            "• بما أنك لاعب قوي، أفضل خيار لك الآن: <b>🎯 الرقم الذكي</b>\n"
            "• لأنه يمنحك عائد أعلى عند الإصابة الدقيقة.\n"
            "• واحتفظ بـ <b>🎁 صندوق الحظ</b> يومياً كمكافأة ثابتة."
        )

    return (
        "🔥 <b>التوصية الذكية</b>\n\n"
        "• الأفضل لك الآن: <b>🎲 لعبة النرد</b>\n"
        "• لأنها متوازنة بين المخاطرة والعائد.\n"
        "• ثم جرّب <b>🎯 الرقم الذكي</b> إذا تحب فرصة الربح الأعلى."
    )


def _build_games_intro(full_name: str, balance: int, total_profit: int) -> str:
    return (
        f"🎮 <b>مركز الألعاب الذكية</b>\n\n"
        f"أهلاً بك {full_name}\n"
        "هذا القسم يمنحك تجربة ترفيهية وربحية داخل التضامن بأسلوب واضح وسريع وممتع.\n\n"
        f"💳 <b>رصيدك الحالي:</b> {_fmt_points(balance)} نقطة\n\n"
        f"{_build_vip_section(total_profit)}\n\n"
        "🎯 <b>الألعاب المتاحة</b>\n"
        "• <b>🪙 عملة الحظ</b>\n"
        "• <b>🎲 لعبة النرد</b>\n"
        "• <b>🎯 الرقم الذكي</b>\n"
        "• <b>🎁 صندوق الحظ اليومي</b>\n"
        "• <b>📜 سجل الألعاب</b>\n\n"
        f"{_build_smart_recommendation(balance, total_profit)}\n\n"
        "اختر لعبتك من الأزرار بالأسفل."
    )


def _build_coin_intro(balance: int, min_bet: int, max_bet: int, multiplier: float) -> str:
    return (
        "🪙 <b>لعبة عملة الحظ</b>\n\n"
        "اختر جهة العملة، وإذا كان اختيارك صحيحاً تربح مباشرة.\n\n"
        f"💳 رصيدك الحالي: <b>{_fmt_points(balance)}</b> نقطة\n"
        f"📌 الحد الأدنى للرهان: <b>{_fmt_points(min_bet)}</b> نقطة\n"
        f"📌 الحد الأعلى للرهان: <b>{_fmt_points(max_bet)}</b> نقطة\n"
        f"💰 مضاعف الربح: <b>{multiplier:.2f}x</b>\n\n"
        "✍️ أرسل الآن <b>مبلغ الرهان</b> بالنقاط."
    )


def _coin_choice_kb() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="وجه"), KeyboardButton(text="كتابة")],
            [KeyboardButton(text="❌ إلغاء العملية"), KeyboardButton(text="⬅️ رجوع للقائمة الرئيسية")],
        ],
        resize_keyboard=True,
        one_time_keyboard=False,
        input_field_placeholder="اختر وجه أو كتابة",
    )


def _build_coin_choice_text(amount: int) -> str:
    return (
        "🪙 <b>اختيار جهة العملة</b>\n\n"
        f"• مبلغ الرهان: <b>{_fmt_points(amount)}</b> نقطة\n\n"
        "اختر الآن أحد الخيارين:\n"
        "• <b>وجه</b>\n"
        "• <b>كتابة</b>"
    )


def _build_dice_intro(balance: int, min_bet: int, max_bet: int, multiplier: float) -> str:
    return (
        "🎲 <b>لعبة النرد</b>\n\n"
        "سيتم رمي نرد لك ونرد للنظام، وإذا كانت نتيجتك أعلى تربح.\n\n"
        f"💳 رصيدك الحالي: <b>{_fmt_points(balance)}</b> نقطة\n"
        f"📌 الحد الأدنى للرهان: <b>{_fmt_points(min_bet)}</b> نقطة\n"
        f"📌 الحد الأعلى للرهان: <b>{_fmt_points(max_bet)}</b> نقطة\n"
        f"💰 مضاعف الربح عند الفوز: <b>{multiplier:.2f}x</b>\n\n"
        "✍️ أرسل الآن <b>مبلغ الرهان</b> بالنقاط."
    )


def _build_number_intro(balance: int, min_bet: int, max_bet: int, multiplier: float) -> str:
    return (
        "🎯 <b>لعبة الرقم الذكي</b>\n\n"
        "اختر رقماً من <b>1 إلى 5</b>.\n"
        "إذا طابق الرقم الناتج تربح ربحاً قوياً.\n"
        "وإذا كان قريباً بفارق رقم واحد تسترجع جزءاً من رهانك.\n\n"
        f"💳 رصيدك الحالي: <b>{_fmt_points(balance)}</b> نقطة\n"
        f"📌 الحد الأدنى للرهان: <b>{_fmt_points(min_bet)}</b> نقطة\n"
        f"📌 الحد الأعلى للرهان: <b>{_fmt_points(max_bet)}</b> نقطة\n"
        f"💰 مضاعف الربح عند الإصابة الدقيقة: <b>{multiplier:.2f}x</b>\n\n"
        "✍️ أرسل الآن <b>مبلغ الرهان</b> بالنقاط."
    )


def _build_number_choice_text(amount: int) -> str:
    return (
        "🎯 <b>اختيار الرقم</b>\n\n"
        f"• مبلغ الرهان: <b>{_fmt_points(amount)}</b> نقطة\n\n"
        "أرسل الآن رقمك من <b>1</b> إلى <b>5</b>."
    )


def _build_balance_error(balance: int, needed: int) -> str:
    shortage = max(needed - balance, 0)
    return (
        "❌ <b>رصيدك غير كافٍ</b>\n\n"
        f"• رصيدك الحالي: <b>{_fmt_points(balance)}</b> نقطة\n"
        f"• المطلوب: <b>{_fmt_points(needed)}</b> نقطة\n"
        f"• العجز: <b>{_fmt_points(shortage)}</b> نقطة\n\n"
        "📌 يمكنك زيادة رصيدك عبر الهدية اليومية أو الإحالة أو الاستثمار."
    )


def _build_daily_limit_error(today_total: int, daily_limit: int, amount: int) -> str:
    remaining = max(daily_limit - today_total, 0)
    return (
        "⛔ <b>تم تجاوز الحد اليومي للألعاب</b>\n\n"
        f"• لعبت اليوم بمجموع: <b>{_fmt_points(today_total)}</b> نقطة\n"
        f"• الحد اليومي الحالي: <b>{_fmt_points(daily_limit)}</b> نقطة\n"
        f"• المتبقي لك اليوم: <b>{_fmt_points(remaining)}</b> نقطة\n"
        f"• المبلغ المطلوب الآن: <b>{_fmt_points(amount)}</b> نقطة"
    )


def _build_coin_result_text(
    amount: int,
    user_choice: str,
    actual_choice: str,
    reward: int,
    won: bool,
    balance_after: int,
) -> str:
    choice_map = {"heads": "وجه", "tails": "كتابة"}
    result_word = "✅ <b>فوز</b>" if won else "❌ <b>خسارة</b>"

    extra = (
        f"💰 الجائزة: <b>{_fmt_points(reward)}</b> نقطة\n"
        if won else
        "💸 تم احتساب الخسارة على مبلغ الرهان فقط\n"
    )

    return (
        "🪙 <b>نتيجة عملة الحظ</b>\n\n"
        f"• مبلغ الرهان: <b>{_fmt_points(amount)}</b> نقطة\n"
        f"• اختيارك: <b>{choice_map.get(user_choice, user_choice)}</b>\n"
        f"• النتيجة الفعلية: <b>{choice_map.get(actual_choice, actual_choice)}</b>\n"
        f"• الحالة: {result_word}\n"
        f"{extra}"
        f"💳 رصيدك بعد اللعبة: <b>{_fmt_points(balance_after)}</b> نقطة"
    )


def _build_dice_result_text(
    amount: int,
    user_roll: int,
    bot_roll: int,
    reward: int,
    status: str,
    balance_after: int,
) -> str:
    return (
        "🎲 <b>نتيجة لعبة النرد</b>\n\n"
        f"• مبلغ الرهان: <b>{_fmt_points(amount)}</b> نقطة\n"
        f"• رميتك: <b>{user_roll}</b>\n"
        f"• رمية النظام: <b>{bot_roll}</b>\n"
        f"• النتيجة: <b>{status}</b>\n"
        f"• الجائزة/الإرجاع: <b>{_fmt_points(reward)}</b> نقطة\n"
        f"💳 رصيدك بعد اللعبة: <b>{_fmt_points(balance_after)}</b> نقطة"
    )


def _build_number_result_text(
    amount: int,
    user_number: int,
    actual_number: int,
    reward: int,
    status: str,
    balance_after: int,
) -> str:
    return (
        "🎯 <b>نتيجة الرقم الذكي</b>\n\n"
        f"• مبلغ الرهان: <b>{_fmt_points(amount)}</b> نقطة\n"
        f"• رقمك المختار: <b>{user_number}</b>\n"
        f"• الرقم الناتج: <b>{actual_number}</b>\n"
        f"• النتيجة: <b>{status}</b>\n"
        f"• الجائزة/الإرجاع: <b>{_fmt_points(reward)}</b> نقطة\n"
        f"💳 رصيدك بعد اللعبة: <b>{_fmt_points(balance_after)}</b> نقطة"
    )


def _build_box_claimed_text() -> str:
    return (
        "⏳ <b>صندوق الحظ اليومي</b>\n\n"
        "لقد استلمت صندوق الحظ لهذا اليوم بالفعل.\n"
        "📌 ارجع غداً للحصول على مكافأة مجانية جديدة."
    )


def _build_box_success_text(reward: int, balance_after: int, vip_title: str) -> str:
    return (
        "🎁 <b>تم فتح صندوق الحظ بنجاح</b>\n\n"
        f"✅ حصلت على <b>{_fmt_points(reward)}</b> نقطة مجاناً\n"
        f"👑 مستواك الحالي: <b>{vip_title}</b>\n"
        f"💳 رصيدك الحالي الآن: <b>{_fmt_points(balance_after)}</b> نقطة\n\n"
        "🔥 ارجع غداً وافتح صندوقك اليومي من جديد."
    )


def _build_logs_text(rows) -> str:
    if not rows:
        return (
            "📜 <b>سجل الألعاب</b>\n\n"
            "لا توجد لديك ألعاب مسجلة حتى الآن.\n"
            "🚀 ابدأ من قسم الألعاب وجرّب أول لعبة."
        )

    name_map = {
        "coin": "عملة الحظ",
        "dice": "النرد",
        "box": "صندوق الحظ",
        "number": "الرقم الذكي",
        "عملة الحظ": "عملة الحظ",
        "النرد": "النرد",
        "صندوق الحظ": "صندوق الحظ",
        "الرقم الذكي": "الرقم الذكي",
    }

    parts = ["📜 <b>آخر نتائجك في الألعاب</b>"]

    for row in rows:
        game_type_raw = str(_safe_get(row, "game_type", "غير معروف"))
        game_type = name_map.get(game_type_raw, game_type_raw)
        amount = _to_int(_safe_get(row, "amount", 0))
        reward = _to_int(_safe_get(row, "reward", 0))
        result = str(_safe_get(row, "result", "غير معروف"))
        created_at = str(_safe_get(row, "created_at", ""))

        parts.append(
            f"\n• <b>{escape(game_type)}</b>\n"
            f"  - الرهان: <b>{_fmt_points(amount)}</b>\n"
            f"  - العائد: <b>{_fmt_points(reward)}</b>\n"
            f"  - النتيجة: <b>{escape(result)}</b>\n"
            f"  - الوقت: <b>{escape(created_at[:19].replace('T', ' '))}</b>"
        )

    return "\n".join(parts)


async def _get_user_games_profit(user_id: int) -> int:
    await _ensure_games_tables()
    row = await fetch_one(
        """
        SELECT COALESCE(SUM(reward - amount), 0) AS p
        FROM game_logs
        WHERE user_id = ?
        """,
        (user_id,),
    )
    return _to_int(_safe_get(row, "p", 0))


async def _notify_admin_game(
    bot,
    user_id: int,
    full_name: str,
    username: str | None,
    game_name: str,
    amount: int,
    reward: int,
    result: str,
    balance_after: int,
):
    try:
        uname = f"@{username}" if username else "بدون"
        await bot.send_message(
            ADMIN_ID,
            (
                "🎮 <b>نتيجة لعبة جديدة</b>\n\n"
                f"• المستخدم: <b>{escape(full_name)}</b>\n"
                f"• اليوزر: <b>{escape(uname)}</b>\n"
                f"• ID: <code>{user_id}</code>\n"
                f"• اللعبة: <b>{escape(game_name)}</b>\n"
                f"• الرهان: <b>{_fmt_points(amount)}</b>\n"
                f"• العائد: <b>{_fmt_points(reward)}</b>\n"
                f"• النتيجة: <b>{escape(result)}</b>\n"
                f"• الرصيد بعد اللعبة: <b>{_fmt_points(balance_after)}</b>"
            ),
            parse_mode="HTML",
        )
    except Exception:
        pass


@router.message(lambda message: (message.text or "").strip() in BACK_TEXTS)
async def back_to_main_handler(message: Message, state: FSMContext):
    is_admin = _is_admin(message.from_user.id) if message.from_user else False
    await state.clear()
    await message.answer(
        "⬅️ تم الرجوع إلى القائمة الرئيسية.",
        reply_markup=main_menu(is_admin=is_admin),
    )


@router.message(Command("games"))
@router.message(lambda message: (message.text or "").strip() in GAMES_MENU_TEXTS)
async def games_menu_handler(message: Message, state: FSMContext):
    if not message.from_user:
        return

    await state.clear()

    s = await _get_game_settings()
    if not s["games_enabled"]:
        await message.answer("⛔ قسم الألعاب متوقف حالياً من الإدارة.")
        return

    user = await get_user(message.from_user.id)
    if not user:
        await message.answer("❌ لم يتم العثور على حسابك. اكتب /start أولاً.")
        return

    balance = _to_int(_safe_get(user, "balance", 0))
    full_name = _safe_name(message.from_user.full_name)
    is_admin = _is_admin(message.from_user.id)
    total_profit = await _get_user_games_profit(message.from_user.id)

    await message.answer(
        _build_games_intro(full_name, balance, total_profit),
        reply_markup=games_menu(is_admin=is_admin),
        parse_mode="HTML",
    )


@router.message(lambda message: (message.text or "").strip() in SMART_TEXTS)
async def smart_recommendation_handler(message: Message):
    if not message.from_user:
        return

    user = await get_user(message.from_user.id)
    if not user:
        await message.answer("❌ لم يتم العثور على حسابك. اكتب /start أولاً.")
        return

    balance = _to_int(_safe_get(user, "balance", 0))
    total_profit = await _get_user_games_profit(message.from_user.id)
    is_admin = _is_admin(message.from_user.id)

    await message.answer(
        _build_smart_recommendation(balance, total_profit),
        reply_markup=games_menu(is_admin=is_admin),
        parse_mode="HTML",
    )


@router.message(lambda message: (message.text or "").strip() in COIN_TEXTS)
async def coin_game_entry_handler(message: Message, state: FSMContext):
    if not message.from_user:
        return

    s = await _get_game_settings()
    if not s["games_enabled"] or not s["coin_enabled"]:
        await message.answer("⛔ لعبة عملة الحظ متوقفة حالياً من الإدارة.")
        return

    user = await get_user(message.from_user.id)
    if not user:
        await message.answer("❌ لم يتم العثور على حسابك. اكتب /start أولاً.")
        return

    await state.clear()
    await state.set_state(CoinGameStates.waiting_amount)

    balance = _to_int(_safe_get(user, "balance", 0))
    await message.answer(
        _build_coin_intro(balance, s["min_bet"], s["max_bet"], s["coin_multiplier"]),
        parse_mode="HTML",
    )


@router.message(CoinGameStates.waiting_amount)
async def coin_game_amount_handler(message: Message, state: FSMContext):
    text = (message.text or "").strip()
    is_admin = _is_admin(message.from_user.id) if message.from_user else False

    if _is_back_text(text):
        await state.clear()
        await message.answer("⬅️ رجعت إلى القائمة الرئيسية.", reply_markup=main_menu(is_admin=is_admin))
        return

    if _is_cancel_text(text):
        await state.clear()
        await message.answer("✅ تم إلغاء لعبة عملة الحظ.", reply_markup=games_menu(is_admin=is_admin))
        return

    s = await _get_game_settings()
    amount = _parse_amount(text)

    if amount is None:
        await message.answer("❌ أرسل مبلغ الرهان بالأرقام فقط.")
        return

    if amount < s["min_bet"] or amount > s["max_bet"]:
        await message.answer(
            f"❌ يجب أن يكون مبلغ الرهان بين <b>{_fmt_points(s['min_bet'])}</b> و<b>{_fmt_points(s['max_bet'])}</b> نقطة.",
            parse_mode="HTML",
        )
        return

    user = await get_user(message.from_user.id)
    balance = _to_int(_safe_get(user, "balance", 0))
    if balance < amount:
        await message.answer(_build_balance_error(balance, amount), parse_mode="HTML")
        return

    today_total = await _get_today_total_bets(message.from_user.id)
    if today_total + amount > s["games_daily_limit"]:
        await message.answer(
            _build_daily_limit_error(today_total, s["games_daily_limit"], amount),
            parse_mode="HTML",
        )
        return

    await state.update_data(amount=amount)
    await state.set_state(CoinGameStates.waiting_choice)

    await message.answer(
        _build_coin_choice_text(amount),
        parse_mode="HTML",
        reply_markup=_coin_choice_kb(),
    )


@router.message(CoinGameStates.waiting_choice)
async def coin_game_choice_handler(message: Message, state: FSMContext):
    text = (message.text or "").strip()
    is_admin = _is_admin(message.from_user.id) if message.from_user else False

    if _is_back_text(text):
        await state.clear()
        await message.answer("⬅️ رجعت إلى القائمة الرئيسية.", reply_markup=main_menu(is_admin=is_admin))
        return

    if _is_cancel_text(text):
        await state.clear()
        await message.answer("✅ تم إلغاء لعبة عملة الحظ.", reply_markup=games_menu(is_admin=is_admin))
        return

    choice = _normalize_coin_choice(text)
    if not choice:
        await message.answer("❌ اختر فقط: <b>وجه</b> أو <b>كتابة</b>.", parse_mode="HTML")
        return

    data = await state.get_data()
    amount = _to_int(data.get("amount", 0))
    user_id = message.from_user.id

    s = await _get_game_settings()
    user = await get_user(user_id)
    if not user:
        await state.clear()
        await message.answer("❌ لم يتم العثور على حسابك. اكتب /start أولاً.")
        return

    balance_before = _to_int(_safe_get(user, "balance", 0))
    if balance_before < amount:
        await state.clear()
        await message.answer(_build_balance_error(balance_before, amount), parse_mode="HTML")
        return

    actual_choice = random.choice(["heads", "tails"])
    won = choice == actual_choice

    ok, err_msg, _new_balance = await deduct_balance(
        user_id,
        amount,
        tx_type="game_coin_bet",
        note="رهان لعبة عملة الحظ",
        ref_type="game",
        ref_id=user_id,
    )
    if not ok:
        await state.clear()
        await message.answer(_build_balance_error(balance_before, amount), parse_mode="HTML")
        return

    reward = 0
    result = "خسارة"
    if won:
        reward = int(round(amount * s["coin_multiplier"]))
        await add_balance(
            user_id,
            reward,
            tx_type="game_coin_win",
            note="ربح لعبة عملة الحظ",
            ref_type="game",
            ref_id=user_id,
        )
        result = "فوز"

    balance_after = balance_before - amount + reward

    await _log_game(
        user_id=user_id,
        game_type="coin",
        amount=amount,
        reward=reward,
        result=result,
        details=f"user_choice={choice}, actual_choice={actual_choice}",
    )

    await _notify_admin_game(
        bot=message.bot,
        user_id=user_id,
        full_name=str(message.from_user.full_name or "مستخدم"),
        username=message.from_user.username,
        game_name="عملة الحظ",
        amount=amount,
        reward=reward,
        result=result,
        balance_after=balance_after,
    )

    await state.clear()
    await message.answer(
        _build_coin_result_text(
            amount=amount,
            user_choice=choice,
            actual_choice=actual_choice,
            reward=reward,
            won=won,
            balance_after=balance_after,
        ),
        reply_markup=games_menu(is_admin=is_admin),
        parse_mode="HTML",
    )


@router.message(lambda message: (message.text or "").strip() in DICE_TEXTS)
async def dice_game_entry_handler(message: Message, state: FSMContext):
    if not message.from_user:
        return

    s = await _get_game_settings()
    if not s["games_enabled"] or not s["dice_enabled"]:
        await message.answer("⛔ لعبة النرد متوقفة حالياً من الإدارة.")
        return

    user = await get_user(message.from_user.id)
    if not user:
        await message.answer("❌ لم يتم العثور على حسابك. اكتب /start أولاً.")
        return

    await state.clear()
    await state.set_state(DiceGameStates.waiting_amount)

    balance = _to_int(_safe_get(user, "balance", 0))
    await message.answer(
        _build_dice_intro(balance, s["min_bet"], s["max_bet"], s["dice_multiplier"]),
        parse_mode="HTML",
    )


@router.message(DiceGameStates.waiting_amount)
async def dice_game_amount_handler(message: Message, state: FSMContext):
    text = (message.text or "").strip()
    is_admin = _is_admin(message.from_user.id) if message.from_user else False

    if _is_back_text(text):
        await state.clear()
        await message.answer("⬅️ رجعت إلى القائمة الرئيسية.", reply_markup=main_menu(is_admin=is_admin))
        return

    if _is_cancel_text(text):
        await state.clear()
        await message.answer("✅ تم إلغاء لعبة النرد.", reply_markup=games_menu(is_admin=is_admin))
        return

    s = await _get_game_settings()
    amount = _parse_amount(text)

    if amount is None:
        await message.answer("❌ أرسل مبلغ الرهان بالأرقام فقط.")
        return

    if amount < s["min_bet"] or amount > s["max_bet"]:
        await message.answer(
            f"❌ يجب أن يكون مبلغ الرهان بين <b>{_fmt_points(s['min_bet'])}</b> و<b>{_fmt_points(s['max_bet'])}</b> نقطة.",
            parse_mode="HTML",
        )
        return

    user_id = message.from_user.id
    user = await get_user(user_id)
    if not user:
        await state.clear()
        await message.answer("❌ لم يتم العثور على حسابك. اكتب /start أولاً.")
        return

    balance_before = _to_int(_safe_get(user, "balance", 0))
    if balance_before < amount:
        await message.answer(_build_balance_error(balance_before, amount), parse_mode="HTML")
        return

    today_total = await _get_today_total_bets(user_id)
    if today_total + amount > s["games_daily_limit"]:
        await message.answer(
            _build_daily_limit_error(today_total, s["games_daily_limit"], amount),
            parse_mode="HTML",
        )
        return

    user_roll = random.randint(1, 6)
    bot_roll = random.randint(1, 6)

    ok, err_msg, _new_balance = await deduct_balance(
        user_id,
        amount,
        tx_type="game_dice_bet",
        note="رهان لعبة النرد",
        ref_type="game",
        ref_id=user_id,
    )
    if not ok:
        await state.clear()
        await message.answer(_build_balance_error(balance_before, amount), parse_mode="HTML")
        return

    reward = 0
    status = "خسارة"
    result = "خسارة"

    if user_roll > bot_roll:
        reward = int(round(amount * s["dice_multiplier"]))
        status = "فوز"
        result = "فوز"
        await add_balance(
            user_id,
            reward,
            tx_type="game_dice_win",
            note="ربح لعبة النرد",
            ref_type="game",
            ref_id=user_id,
        )
    elif user_roll == bot_roll:
        reward = amount
        status = "تعادل"
        result = "تعادل"
        await add_balance(
            user_id,
            reward,
            tx_type="game_dice_draw_refund",
            note="استرجاع تعادل لعبة النرد",
            ref_type="game",
            ref_id=user_id,
        )

    balance_after = balance_before - amount + reward

    await _log_game(
        user_id=user_id,
        game_type="dice",
        amount=amount,
        reward=reward,
        result=result,
        details=f"user_roll={user_roll}, bot_roll={bot_roll}",
    )

    await _notify_admin_game(
        bot=message.bot,
        user_id=user_id,
        full_name=str(message.from_user.full_name or "مستخدم"),
        username=message.from_user.username,
        game_name="النرد",
        amount=amount,
        reward=reward,
        result=result,
        balance_after=balance_after,
    )

    await state.clear()
    await message.answer(
        _build_dice_result_text(
            amount=amount,
            user_roll=user_roll,
            bot_roll=bot_roll,
            reward=reward,
            status=status,
            balance_after=balance_after,
        ),
        reply_markup=games_menu(is_admin=is_admin),
        parse_mode="HTML",
    )


@router.message(lambda message: (message.text or "").strip() in NUMBER_TEXTS)
async def number_game_entry_handler(message: Message, state: FSMContext):
    if not message.from_user:
        return

    s = await _get_game_settings()
    if not s["games_enabled"] or not s["number_enabled"]:
        await message.answer("⛔ لعبة الرقم الذكي متوقفة حالياً من الإدارة.")
        return

    user = await get_user(message.from_user.id)
    if not user:
        await message.answer("❌ لم يتم العثور على حسابك. اكتب /start أولاً.")
        return

    await state.clear()
    await state.set_state(NumberGameStates.waiting_amount)

    balance = _to_int(_safe_get(user, "balance", 0))
    await message.answer(
        _build_number_intro(balance, s["min_bet"], s["max_bet"], s["number_multiplier"]),
        parse_mode="HTML",
    )


@router.message(NumberGameStates.waiting_amount)
async def number_game_amount_handler(message: Message, state: FSMContext):
    text = (message.text or "").strip()
    is_admin = _is_admin(message.from_user.id) if message.from_user else False

    if _is_back_text(text):
        await state.clear()
        await message.answer("⬅️ رجعت إلى القائمة الرئيسية.", reply_markup=main_menu(is_admin=is_admin))
        return

    if _is_cancel_text(text):
        await state.clear()
        await message.answer("✅ تم إلغاء لعبة الرقم الذكي.", reply_markup=games_menu(is_admin=is_admin))
        return

    s = await _get_game_settings()
    amount = _parse_amount(text)

    if amount is None:
        await message.answer("❌ أرسل مبلغ الرهان بالأرقام فقط.")
        return

    if amount < s["min_bet"] or amount > s["max_bet"]:
        await message.answer(
            f"❌ يجب أن يكون مبلغ الرهان بين <b>{_fmt_points(s['min_bet'])}</b> و<b>{_fmt_points(s['max_bet'])}</b> نقطة.",
            parse_mode="HTML",
        )
        return

    user = await get_user(message.from_user.id)
    balance = _to_int(_safe_get(user, "balance", 0))
    if balance < amount:
        await message.answer(_build_balance_error(balance, amount), parse_mode="HTML")
        return

    today_total = await _get_today_total_bets(message.from_user.id)
    if today_total + amount > s["games_daily_limit"]:
        await message.answer(
            _build_daily_limit_error(today_total, s["games_daily_limit"], amount),
            parse_mode="HTML",
        )
        return

    await state.update_data(amount=amount)
    await state.set_state(NumberGameStates.waiting_number)
    await message.answer(_build_number_choice_text(amount), parse_mode="HTML")


@router.message(NumberGameStates.waiting_number)
async def number_game_choice_handler(message: Message, state: FSMContext):
    text = (message.text or "").strip()
    is_admin = _is_admin(message.from_user.id) if message.from_user else False

    if _is_back_text(text):
        await state.clear()
        await message.answer("⬅️ رجعت إلى القائمة الرئيسية.", reply_markup=main_menu(is_admin=is_admin))
        return

    if _is_cancel_text(text):
        await state.clear()
        await message.answer("✅ تم إلغاء لعبة الرقم الذكي.", reply_markup=games_menu(is_admin=is_admin))
        return

    user_number = _parse_number_choice(text)
    if user_number is None:
        await message.answer("❌ اختر رقماً صحيحاً من <b>1</b> إلى <b>5</b> فقط.", parse_mode="HTML")
        return

    data = await state.get_data()
    amount = _to_int(data.get("amount", 0))
    user_id = message.from_user.id
    s = await _get_game_settings()

    user = await get_user(user_id)
    if not user:
        await state.clear()
        await message.answer("❌ لم يتم العثور على حسابك. اكتب /start أولاً.")
        return

    balance_before = _to_int(_safe_get(user, "balance", 0))
    if balance_before < amount:
        await state.clear()
        await message.answer(_build_balance_error(balance_before, amount), parse_mode="HTML")
        return

    actual_number = random.randint(1, 5)

    ok, err_msg, _new_balance = await deduct_balance(
        user_id,
        amount,
        tx_type="game_number_bet",
        note="رهان لعبة الرقم الذكي",
        ref_type="game",
        ref_id=user_id,
    )
    if not ok:
        await state.clear()
        await message.answer(_build_balance_error(balance_before, amount), parse_mode="HTML")
        return

    reward = 0
    status = "خسارة"
    result = "خسارة"

    if user_number == actual_number:
        reward = int(round(amount * s["number_multiplier"]))
        status = "إصابة دقيقة"
        result = "فوز"
        await add_balance(
            user_id,
            reward,
            tx_type="game_number_win",
            note="ربح لعبة الرقم الذكي",
            ref_type="game",
            ref_id=user_id,
        )
    elif abs(user_number - actual_number) == 1:
        reward = int(round(amount * s["number_near_refund_ratio"]))
        status = "قريب جداً"
        result = "قريب"
        await add_balance(
            user_id,
            reward,
            tx_type="game_number_near_refund",
            note="استرجاع جزئي من لعبة الرقم الذكي",
            ref_type="game",
            ref_id=user_id,
        )

    balance_after = balance_before - amount + reward

    await _log_game(
        user_id=user_id,
        game_type="number",
        amount=amount,
        reward=reward,
        result=result,
        details=f"user_number={user_number}, actual_number={actual_number}",
    )

    await _notify_admin_game(
        bot=message.bot,
        user_id=user_id,
        full_name=str(message.from_user.full_name or "مستخدم"),
        username=message.from_user.username,
        game_name="الرقم الذكي",
        amount=amount,
        reward=reward,
        result=result,
        balance_after=balance_after,
    )

    await state.clear()
    await message.answer(
        _build_number_result_text(
            amount=amount,
            user_number=user_number,
            actual_number=actual_number,
            reward=reward,
            status=status,
            balance_after=balance_after,
        ),
        reply_markup=games_menu(is_admin=is_admin),
        parse_mode="HTML",
    )


@router.message(lambda message: (message.text or "").strip() in BOX_TEXTS)
async def daily_box_handler(message: Message):
    if not message.from_user:
        return

    s = await _get_game_settings()
    if not s["games_enabled"] or not s["box_enabled"]:
        await message.answer("⛔ صندوق الحظ متوقف حالياً من الإدارة.")
        return

    user = await get_user(message.from_user.id)
    if not user:
        await message.answer("❌ لم يتم العثور على حسابك. اكتب /start أولاً.")
        return

    user_id = message.from_user.id
    is_admin = _is_admin(user_id)

    total_profit = await _get_user_games_profit(user_id)
    vip_title = _get_vip_title(total_profit)
    vip_bonus = VIP_BOX_BONUS.get(vip_title, 0)

    if await _has_claimed_box_today(user_id):
        await message.answer(
            _build_box_claimed_text(),
            reply_markup=games_menu(is_admin=is_admin),
            parse_mode="HTML",
        )
        return

    base_reward = random.randint(s["box_min_reward"], s["box_max_reward"])
    reward = base_reward + vip_bonus

    balance_before = _to_int(_safe_get(user, "balance", 0))
    await add_balance(
        user_id,
        reward,
        tx_type="game_daily_box",
        note="مكافأة صندوق الحظ اليومي",
        ref_type="game",
        ref_id=user_id,
    )
    await _mark_box_claimed(user_id)
    await _log_game(
        user_id=user_id,
        game_type="box",
        amount=0,
        reward=reward,
        result="استلام",
        details=f"base_reward={base_reward}, vip_bonus={vip_bonus}, vip={vip_title}",
    )

    balance_after = balance_before + reward

    await _notify_admin_game(
        bot=message.bot,
        user_id=user_id,
        full_name=str(message.from_user.full_name or "مستخدم"),
        username=message.from_user.username,
        game_name="صندوق الحظ",
        amount=0,
        reward=reward,
        result="استلام",
        balance_after=balance_after,
    )

    await message.answer(
        _build_box_success_text(reward, balance_after, vip_title),
        reply_markup=games_menu(is_admin=is_admin),
        parse_mode="HTML",
    )


@router.message(lambda message: (message.text or "").strip() in LOG_TEXTS)
async def games_log_handler(message: Message):
    if not message.from_user:
        return

    user = await get_user(message.from_user.id)
    if not user:
        await message.answer("❌ لم يتم العثور على حسابك. اكتب /start أولاً.")
        return

    is_admin = _is_admin(message.from_user.id)
    rows = await _get_recent_game_logs(message.from_user.id, limit=10)

    await message.answer(
        _build_logs_text(rows),
        reply_markup=games_menu(is_admin=is_admin),
        parse_mode="HTML",
    )