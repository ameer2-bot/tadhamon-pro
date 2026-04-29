from __future__ import annotations

from datetime import datetime, timezone
from html import escape
from typing import Any, Optional

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from app.keyboards import invest_menu, main_menu
from app.services.db import add_balance, execute, fetch_all, fetch_one, get_db, get_user

router = Router()

ADMIN_ID = 6801424999

POINTS_PER_USD = 5000
IQD_PER_USD = 1320
PRICE_MULTIPLIER = 240
PAYBACK_DAYS = 240

INVEST_TEXTS = {"🏦 استثماري", "🏦 عرض الخطط الاستثمارية", "/invest"}
SUMMARY_TEXTS = {"📈 ملخص استثماري", "📊 إحصائياتي"}
RECOMMEND_TEXTS = {"💎 توصية استثمارية", "🎯 أفضل خطة لي"}
INVEST_LOG_TEXTS = {"📜 سجل الاستثمار"}
BACK_TEXTS = {"⬅️ رجوع", "⬅️ رجوع للقائمة الرئيسية", "رجوع"}
CONTRACT_TEXTS = {"📜 عقدي الاستثماري", "📑 عقد الاستثمار"}
PORTFOLIO_TEXTS = {"💼 محفظتي الاستثمارية", "💼 استثماراتي المفتوحة"}

INVESTMENT_PLANS = [
    {"value": 100, "name": "🌱 عداد الانطلاقة"},
    {"value": 200, "name": "✨ عداد البداية الذهبية"},
    {"value": 300, "name": "🔹 عداد الخطوة الذكية"},
    {"value": 500, "name": "🚀 عداد الانطلاق السريع"},
    {"value": 1_000, "name": "💠 عداد النخبة الأولى"},
    {"value": 2_000, "name": "🔥 عداد القوة المتصاعدة"},
    {"value": 5_000, "name": "🏆 عداد التمكين"},
    {"value": 10_000, "name": "👑 عداد السيادة"},
    {"value": 20_000, "name": "💎 عداد الهيبة"},
    {"value": 50_000, "name": "🦅 عداد الصقور"},
    {"value": 100_000, "name": "🌟 عداد القمة"},
    {"value": 200_000, "name": "⚡ عداد الجبّار"},
    {"value": 300_000, "name": "🛡️ عداد الحصن"},
    {"value": 500_000, "name": "🌌 عداد الأسطورة"},
    {"value": 1_000_000, "name": "🪙 عداد الملوك"},
]


# =========================================================
# أدوات عامة
# =========================================================
def _is_admin(user_id: int) -> bool:
    try:
        return int(user_id) == int(ADMIN_ID)
    except Exception:
        return False


def _now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _now_iso() -> str:
    return _now_utc().isoformat()


def _today_key() -> str:
    return _now_utc().strftime("%Y-%m-%d")


def _to_int(value: Any, default: int = 0) -> int:
    try:
        if isinstance(value, str):
            value = value.replace(",", "").replace(" ", "")
        return int(float(value or 0))
    except Exception:
        return default


def _fmt_points(value: Any) -> str:
    return f"{_to_int(value):,}"


def _fmt_usd_from_points(points: int) -> str:
    try:
        usd = float(_to_int(points)) / float(POINTS_PER_USD)
        return f"{usd:,.2f}$"
    except Exception:
        return "0.00$"


def _fmt_iqd_from_points(points: int) -> str:
    try:
        usd = float(_to_int(points)) / float(POINTS_PER_USD)
        iqd = usd * float(IQD_PER_USD)
        return f"{iqd:,.0f} د.ع"
    except Exception:
        return "0 د.ع"


def _safe_get(row: Any, key: str, default: Any = 0):
    try:
        return row[key]
    except Exception:
        try:
            return row.get(key, default)
        except Exception:
            return default


def _price_points(counter_value: int) -> int:
    return _to_int(counter_value) * PRICE_MULTIPLIER


def _daily_profit(counter_value: int) -> int:
    return _to_int(counter_value)


def _monthly_profit(counter_value: int) -> int:
    return _daily_profit(counter_value) * 30


def _find_plan_by_value(value: int) -> Optional[dict]:
    value = _to_int(value)
    for plan in INVESTMENT_PLANS:
        if _to_int(plan["value"]) == value:
            return plan
    return None


def _find_best_plan_by_balance(balance: int) -> Optional[dict]:
    balance = _to_int(balance)
    suitable = None
    for plan in sorted(INVESTMENT_PLANS, key=lambda x: _to_int(x["value"])):
        if _price_points(_to_int(plan["value"])) <= balance:
            suitable = plan
        else:
            break
    return suitable


def _sorted_plans() -> list[dict]:
    return sorted(INVESTMENT_PLANS, key=lambda x: _to_int(x["value"]))


# =========================================================
# النصوص
# =========================================================
def _build_overview_text(full_name: str, balance: int, summary: dict[str, Any]) -> str:
    active_positions = _to_int(summary.get("active_positions", 0))
    active_counters_total = _to_int(summary.get("active_counters_total", 0))
    total_daily_profit = _to_int(summary.get("daily_profit", 0))
    total_invested = _to_int(summary.get("total_invested", 0))
    highest_counter = _to_int(summary.get("highest_counter", 0))

    highest_name = "لا يوجد"
    if highest_counter > 0:
        plan = _find_plan_by_value(highest_counter)
        highest_name = plan["name"] if plan else f"عداد {_fmt_points(highest_counter)}"

    return (
        "🏦 <b>المركز الاستثماري الذكي</b>\n\n"
        f"• المستخدم: <b>{escape(full_name or 'مستخدم')}</b>\n"
        f"• رصيدك الحالي: <b>{_fmt_points(balance)}</b> نقطة\n"
        f"• الاستثمارات المفتوحة: <b>{_fmt_points(active_positions)}</b>\n"
        f"• مجموع قيم العدادات المفتوحة: <b>{_fmt_points(active_counters_total)}</b> نقطة\n"
        f"• أعلى عداد لديك: <b>{escape(highest_name)}</b>\n"
        f"• الربح اليومي الكلي: <b>{_fmt_points(total_daily_profit)}</b> نقطة\n"
        f"• إجمالي ما دفعته بالاستثمار: <b>{_fmt_points(total_invested)}</b> نقطة\n"
        f"• الاسترجاع التقريبي: <b>{PAYBACK_DAYS}</b> يوم\n\n"
        "✅ يمكنك شراء أي عداد مهما كان أقل أو أعلى من عداداتك الحالية.\n"
        "✅ يمكنك تكرار شراء نفس العداد أكثر من مرة.\n"
        "✅ لا يوجد حد لعدد الاستثمارات المفتوحة ما دام رصيدك كافي."
    )


def _build_plan_info_text(plan: dict, balance: int, owned_count: int) -> str:
    value = _to_int(plan["value"])
    price = _price_points(value)
    daily = _daily_profit(value)
    monthly = _monthly_profit(value)

    availability = "✅ متاح لك الآن" if balance >= price else "⚠️ تحتاج رصيد أعلى"

    return (
        f"📘 <b>{escape(str(plan['name']))}</b>\n\n"
        f"• قيمة العداد: <b>{_fmt_points(value)}</b> نقطة\n"
        f"• سعر الشراء: <b>{_fmt_points(price)}</b> نقطة\n"
        f"• الربح اليومي: <b>{_fmt_points(daily)}</b> نقطة\n"
        f"• عائد 7 أيام: <b>{_fmt_points(daily * 7)}</b> نقطة\n"
        f"• عائد 30 يوم: <b>{_fmt_points(monthly)}</b> نقطة\n"
        f"• بالدولار: <b>{_fmt_usd_from_points(price)}</b>\n"
        f"• بالدينار: <b>{_fmt_iqd_from_points(price)}</b>\n"
        f"• رصيدك الحالي: <b>{_fmt_points(balance)}</b> نقطة\n"
        f"• عدد مرات امتلاكك لهذا العداد: <b>{_fmt_points(owned_count)}</b>\n"
        f"• الحالة: <b>{availability}</b>\n\n"
        "ℹ️ هذا النظام يسمح لك بشراء هذا العداد مهما كان أقل أو أعلى من عداداتك الحالية."
    )


def _build_summary_text(summary: dict[str, Any]) -> str:
    active_positions = _to_int(summary.get("active_positions", 0))
    active_counters_total = _to_int(summary.get("active_counters_total", 0))
    daily_profit = _to_int(summary.get("daily_profit", 0))
    total_invested = _to_int(summary.get("total_invested", 0))
    highest_counter = _to_int(summary.get("highest_counter", 0))

    highest_name = "لا يوجد"
    if highest_counter > 0:
        highest_plan = _find_plan_by_value(highest_counter)
        highest_name = highest_plan["name"] if highest_plan else f"عداد {_fmt_points(highest_counter)}"

    return (
        "📈 <b>ملخصك الاستثماري</b>\n\n"
        f"• عدد الاستثمارات المفتوحة: <b>{_fmt_points(active_positions)}</b>\n"
        f"• مجموع قيم العدادات: <b>{_fmt_points(active_counters_total)}</b> نقطة\n"
        f"• أعلى عداد تملكه: <b>{escape(highest_name)}</b>\n"
        f"• الربح اليومي الكلي: <b>{_fmt_points(daily_profit)}</b> نقطة\n"
        f"• عائد 30 يوم: <b>{_fmt_points(daily_profit * 30)}</b> نقطة\n"
        f"• إجمالي ما دُفع في الاستثمار: <b>{_fmt_points(total_invested)}</b> نقطة"
    )


def _build_recommend_text(balance: int, summary: dict[str, Any]) -> str:
    best_plan = _find_best_plan_by_balance(balance)
    active_positions = _to_int(summary.get("active_positions", 0))
    daily_profit = _to_int(summary.get("daily_profit", 0))

    if not best_plan:
        smallest = _sorted_plans()[0]
        smallest_price = _price_points(_to_int(smallest["value"]))
        shortage = max(smallest_price - balance, 0)
        return (
            "💎 <b>التوصية الذكية الحالية</b>\n\n"
            f"• أقرب عداد مناسب لك: <b>{smallest['name']}</b>\n"
            f"• سعره: <b>{_fmt_points(smallest_price)}</b> نقطة\n"
            f"• المتبقي عليك: <b>{_fmt_points(shortage)}</b> نقطة\n"
            f"• رصيدك الحالي: <b>{_fmt_points(balance)}</b> نقطة\n\n"
            "🎯 حاول رفع رصيدك لفتح أول استثمار."
        )

    best_value = _to_int(best_plan["value"])
    best_price = _price_points(best_value)

    return (
        "💎 <b>التوصية الذكية الحالية</b>\n\n"
        f"• أفضل عداد يناسب رصيدك الآن: <b>{best_plan['name']}</b>\n"
        f"• السعر: <b>{_fmt_points(best_price)}</b> نقطة\n"
        f"• الربح اليومي: <b>{_fmt_points(best_value)}</b> نقطة\n"
        f"• رصيدك الحالي: <b>{_fmt_points(balance)}</b> نقطة\n"
        f"• استثماراتك المفتوحة الآن: <b>{_fmt_points(active_positions)}</b>\n"
        f"• ربحك اليومي الحالي: <b>{_fmt_points(daily_profit)}</b> نقطة\n\n"
        "🚀 هذه أفضل صفقة يمكنك فتحها الآن حسب رصيدك الحالي."
    )


def _build_contract_text(
    full_name: str,
    user_id: int,
    plan: dict,
    pay_amount: int,
    owned_count: int,
) -> str:
    value = _to_int(plan["value"])

    return (
        "📜 <b>العقد الاستثماري المفتوح</b>\n\n"
        f"• المستخدم: <b>{escape(full_name or 'مستخدم')}</b>\n"
        f"• ID: <code>{user_id}</code>\n"
        f"• اسم العداد: <b>{escape(str(plan['name']))}</b>\n"
        f"• قيمة العداد: <b>{_fmt_points(value)}</b> نقطة\n"
        f"• سعر الشراء: <b>{_fmt_points(pay_amount)}</b> نقطة\n"
        f"• الربح اليومي: <b>{_fmt_points(value)}</b> نقطة\n"
        f"• عائد 30 يوم: <b>{_fmt_points(_monthly_profit(value))}</b> نقطة\n"
        f"• الاسترجاع التقريبي: <b>{PAYBACK_DAYS}</b> يوم\n"
        f"• عدد مرات امتلاكك لهذا العداد حاليًا: <b>{_fmt_points(owned_count)}</b>\n\n"
        "⚖️ <b>شروط العقد:</b>\n"
        "1) يحق للمستخدم شراء أي عداد أقل أو أعلى من عداداته الحالية.\n"
        "2) يمكن شراء نفس العداد عدة مرات.\n"
        "3) لا يوجد حد لعدد الاستثمارات المفتوحة.\n"
        "4) الأرباح اليومية تُحسب لكل استثمار مفتوح بشكل مستقل.\n"
        "5) تنفيذ الاستثمار يتم فور التوقيع وتوفر الرصيد.\n\n"
        "✅ بالضغط على <b>أوافق وأوقع</b> يتم تنفيذ الاستثمار مباشرة."
    )


def _format_contract_row(contract) -> str:
    signed = _to_int(_safe_get(contract, "is_signed", 0))
    status = str(_safe_get(contract, "status", "pending") or "pending")
    created_at = str(_safe_get(contract, "created_at", "") or "").replace("T", " ").split(".")[0]
    signed_at = str(_safe_get(contract, "signed_at", "") or "").replace("T", " ").split(".")[0]
    signed_text = "✅ موقع" if signed else "🕓 غير موقع"

    return (
        "📑 <b>آخر عقد استثماري</b>\n\n"
        f"• اسم العداد: <b>{escape(str(_safe_get(contract, 'counter_name', '—')))}</b>\n"
        f"• قيمة العداد: <b>{_fmt_points(_safe_get(contract, 'counter_value', 0))}</b> نقطة\n"
        f"• السعر: <b>{_fmt_points(_safe_get(contract, 'pay_amount', 0))}</b> نقطة\n"
        f"• الحالة: <b>{escape(status)}</b>\n"
        f"• التوقيع: <b>{signed_text}</b>\n"
        f"• وقت الإنشاء: <b>{escape(created_at) if created_at else '—'}</b>\n"
        f"• وقت التوقيع: <b>{escape(signed_at) if signed_at else '—'}</b>"
    )


def _build_portfolio_text(rows: list[dict]) -> str:
    if not rows:
        return "💼 <b>محفظتك الاستثمارية</b>\n\nلا توجد لديك استثمارات مفتوحة حالياً."

    total_daily = 0
    total_invested = 0
    lines = ["💼 <b>محفظتك الاستثمارية المفتوحة</b>\n"]

    for idx, row in enumerate(rows, start=1):
        counter_value = _to_int(_safe_get(row, "counter_value", 0))
        buy_price = _to_int(_safe_get(row, "buy_price", 0))
        daily_profit = _to_int(_safe_get(row, "daily_profit", 0))
        created_at = str(_safe_get(row, "created_at", "") or "").replace("T", " ").split(".")[0]
        counter_name = str(_safe_get(row, "counter_name", "") or f"عداد {_fmt_points(counter_value)}")

        total_daily += daily_profit
        total_invested += buy_price

        lines.append(
            f"{idx}) <b>{escape(counter_name)}</b>\n"
            f"• قيمة العداد: <b>{_fmt_points(counter_value)}</b> نقطة\n"
            f"• سعر الشراء: <b>{_fmt_points(buy_price)}</b> نقطة\n"
            f"• الربح اليومي: <b>{_fmt_points(daily_profit)}</b> نقطة\n"
            f"• تاريخ الفتح: <b>{escape(created_at)}</b>\n"
        )

    lines.append(f"• عدد الاستثمارات المفتوحة: <b>{_fmt_points(len(rows))}</b>")
    lines.append(f"• إجمالي الربح اليومي: <b>{_fmt_points(total_daily)}</b> نقطة")
    lines.append(f"• إجمالي ما دُفع: <b>{_fmt_points(total_invested)}</b> نقطة")

    return "\n".join(lines)


# =========================================================
# الكيبوردات
# =========================================================
def _plans_kb(balance: int) -> InlineKeyboardMarkup:
    rows = []
    row = []

    for plan in _sorted_plans():
        value = _to_int(plan["value"])
        price = _price_points(value)
        affordable_mark = "🟢" if balance >= price else "⚪"
        row.append(
            InlineKeyboardButton(
                text=f"{affordable_mark} {plan['name']}",
                callback_data=f"invest:view:{value}",
            )
        )
        if len(row) == 2:
            rows.append(row)
            row = []

    if row:
        rows.append(row)

    rows.append([InlineKeyboardButton(text="💼 محفظتي الاستثمارية", callback_data="invest:portfolio")])
    rows.append([InlineKeyboardButton(text="📈 ملخص استثماري", callback_data="invest:summary")])
    rows.append([InlineKeyboardButton(text="💎 التوصية الذكية", callback_data="invest:recommend")])
    rows.append([InlineKeyboardButton(text="📜 سجل الاستثمار", callback_data="invest:log")])
    rows.append([InlineKeyboardButton(text="📑 آخر عقد", callback_data="invest:last_contract")])

    return InlineKeyboardMarkup(inline_keyboard=rows)


def _plan_actions_kb(plan_value: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="📜 عرض العقد", callback_data=f"invest:preview_contract:{plan_value}")],
            [InlineKeyboardButton(text="🛒 شراء هذا العداد", callback_data=f"invest:buy:{plan_value}")],
            [InlineKeyboardButton(text="⬅️ رجوع إلى العدادات", callback_data="invest:menu")],
        ]
    )


def _portfolio_back_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="📋 العودة إلى العدادات", callback_data="invest:menu")]]
    )


def _contract_confirm_kb(contract_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="✅ أوافق وأوقع", callback_data=f"invest:sign_contract:{contract_id}")],
            [InlineKeyboardButton(text="❌ إلغاء", callback_data=f"invest:cancel_contract:{contract_id}")],
        ]
    )


def _preview_contract_kb(plan_value: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🛒 متابعة الشراء", callback_data=f"invest:buy:{plan_value}")],
            [InlineKeyboardButton(text="⬅️ رجوع إلى العدادات", callback_data="invest:menu")],
        ]
    )


# =========================================================
# الجداول
# =========================================================
async def _ensure_investment_tables() -> None:
    await execute(
        """
        CREATE TABLE IF NOT EXISTS investment_contracts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            counter_value INTEGER NOT NULL DEFAULT 0,
            counter_name TEXT,
            pay_amount INTEGER NOT NULL DEFAULT 0,
            daily_profit INTEGER NOT NULL DEFAULT 0,
            payback_days INTEGER NOT NULL DEFAULT 240,
            contract_text TEXT,
            is_signed INTEGER NOT NULL DEFAULT 0,
            status TEXT NOT NULL DEFAULT 'pending',
            created_at TEXT NOT NULL,
            signed_at TEXT
        )
        """
    )

    await execute(
        """
        CREATE TABLE IF NOT EXISTS investment_positions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            counter_value INTEGER NOT NULL DEFAULT 0,
            counter_name TEXT,
            buy_price INTEGER NOT NULL DEFAULT 0,
            daily_profit INTEGER NOT NULL DEFAULT 0,
            status TEXT NOT NULL DEFAULT 'active',
            created_at TEXT NOT NULL,
            closed_at TEXT
        )
        """
    )

    await execute(
        """
        CREATE TABLE IF NOT EXISTS investment_profit_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            position_id INTEGER NOT NULL,
            profit_amount INTEGER NOT NULL DEFAULT 0,
            profit_date TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """
    )

    await execute(
        """
        CREATE UNIQUE INDEX IF NOT EXISTS idx_investment_profit_unique
        ON investment_profit_logs(position_id, profit_date)
        """
    )

    await execute(
        """
        CREATE INDEX IF NOT EXISTS idx_investment_positions_user_status
        ON investment_positions(user_id, status)
        """
    )


# =========================================================
# القراءة
# =========================================================
async def _get_balance(user_id: int) -> int:
    user = await get_user(user_id)
    return _to_int(_safe_get(user or {}, "balance", 0))


async def _count_owned_plan(user_id: int, plan_value: int) -> int:
    await _ensure_investment_tables()
    row = await fetch_one(
        """
        SELECT COUNT(*) AS cnt
        FROM investment_positions
        WHERE user_id = ? AND counter_value = ? AND status = 'active'
        """,
        _to_int(user_id),
        _to_int(plan_value),
    )
    return _to_int(_safe_get(row or {}, "cnt", 0))


async def _get_summary_by_user(user_id: int) -> dict[str, int]:
    await _ensure_investment_tables()

    row = await fetch_one(
        """
        SELECT
            COUNT(*) AS active_positions,
            COALESCE(SUM(counter_value), 0) AS active_counters_total,
            COALESCE(SUM(daily_profit), 0) AS daily_profit,
            COALESCE(SUM(buy_price), 0) AS total_invested,
            COALESCE(MAX(counter_value), 0) AS highest_counter
        FROM investment_positions
        WHERE user_id = ? AND status = 'active'
        """,
        _to_int(user_id),
    ) or {}

    return {
        "active_positions": _to_int(_safe_get(row, "active_positions", 0)),
        "active_counters_total": _to_int(_safe_get(row, "active_counters_total", 0)),
        "daily_profit": _to_int(_safe_get(row, "daily_profit", 0)),
        "total_invested": _to_int(_safe_get(row, "total_invested", 0)),
        "highest_counter": _to_int(_safe_get(row, "highest_counter", 0)),
    }


async def _get_portfolio_rows(user_id: int):
    await _ensure_investment_tables()
    return await fetch_all(
        """
        SELECT id, counter_value, counter_name, buy_price, daily_profit, created_at
        FROM investment_positions
        WHERE user_id = ? AND status = 'active'
        ORDER BY counter_value DESC, id DESC
        LIMIT 50
        """,
        _to_int(user_id),
    )


async def _get_contract_by_id(contract_id: int):
    await _ensure_investment_tables()
    return await fetch_one(
        "SELECT * FROM investment_contracts WHERE id = ? LIMIT 1",
        _to_int(contract_id),
    )


async def _get_last_user_contract(user_id: int):
    await _ensure_investment_tables()
    return await fetch_one(
        """
        SELECT *
        FROM investment_contracts
        WHERE user_id = ?
        ORDER BY id DESC
        LIMIT 1
        """,
        _to_int(user_id),
    )


# =========================================================
# الكتابة
# =========================================================
async def _create_investment_contract(
    user_id: int,
    full_name: str,
    plan: dict,
    pay_amount: int,
    owned_count: int,
) -> int | None:
    await _ensure_investment_tables()

    contract_text = _build_contract_text(
        full_name=full_name,
        user_id=user_id,
        plan=plan,
        pay_amount=pay_amount,
        owned_count=owned_count,
    )

    async with get_db() as db:
        cur = await db.execute(
            """
            INSERT INTO investment_contracts (
                user_id, counter_value, counter_name, pay_amount, daily_profit,
                payback_days, contract_text, is_signed, status, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, 0, 'pending', ?)
            """,
            (
                _to_int(user_id),
                _to_int(plan["value"]),
                str(plan["name"]),
                _to_int(pay_amount),
                _to_int(plan["value"]),
                PAYBACK_DAYS,
                contract_text,
                _now_iso(),
            ),
        )
        contract_id = cur.lastrowid
        await db.commit()
        return contract_id


async def _mark_contract_cancelled(contract_id: int) -> None:
    await execute(
        """
        UPDATE investment_contracts
        SET status = 'cancelled'
        WHERE id = ? AND COALESCE(is_signed, 0) = 0
        """,
        _to_int(contract_id),
    )


async def _sign_contract(contract_id: int) -> None:
    await execute(
        """
        UPDATE investment_contracts
        SET is_signed = 1,
            status = 'signed',
            signed_at = ?
        WHERE id = ?
        """,
        _now_iso(),
        _to_int(contract_id),
    )


async def _mark_contract_completed(contract_id: int) -> None:
    await execute(
        """
        UPDATE investment_contracts
        SET status = 'completed'
        WHERE id = ?
        """,
        _to_int(contract_id),
    )


async def _create_position_from_contract(contract) -> int | None:
    await _ensure_investment_tables()

    async with get_db() as db:
        cur = await db.execute(
            """
            INSERT INTO investment_positions (
                user_id, counter_value, counter_name, buy_price, daily_profit,
                status, created_at, closed_at
            )
            VALUES (?, ?, ?, ?, ?, 'active', ?, NULL)
            """,
            (
                _to_int(_safe_get(contract, "user_id", 0)),
                _to_int(_safe_get(contract, "counter_value", 0)),
                str(_safe_get(contract, "counter_name", "")),
                _to_int(_safe_get(contract, "pay_amount", 0)),
                _to_int(_safe_get(contract, "daily_profit", 0)),
                _now_iso(),
            ),
        )
        position_id = cur.lastrowid
        await db.commit()
        return position_id


async def _deduct_balance_direct(user_id: int, amount: int) -> None:
    await execute(
        """
        UPDATE users
        SET balance = balance - ?,
            updated_at = ?,
            last_seen_at = ?
        WHERE user_id = ?
        """,
        _to_int(amount),
        _now_iso(),
        _now_iso(),
        _to_int(user_id),
    )


async def _log_investment(user_id: int, counter_value: int, price: int, action: str) -> None:
    await execute(
        """
        INSERT INTO invest_log (user_id, counter_value, price, action, created_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        _to_int(user_id),
        _to_int(counter_value),
        _to_int(price),
        str(action),
        _now_iso(),
    )


# =========================================================
# إشعارات
# =========================================================
async def _notify_purchase(
    bot,
    user_id: int,
    full_name: str,
    username: str | None,
    plan: dict,
    cost: int,
    balance_after: int,
    total_positions_after: int,
    total_daily_after: int,
) -> None:
    try:
        await bot.send_message(
            user_id,
            (
                "✅ <b>تم فتح استثمار جديد بنجاح</b>\n\n"
                f"• العداد: <b>{escape(str(plan['name']))}</b>\n"
                f"• قيمة العداد: <b>{_fmt_points(_to_int(plan['value']))}</b> نقطة\n"
                f"• المبلغ المدفوع: <b>{_fmt_points(cost)}</b> نقطة\n"
                f"• رصيدك الحالي: <b>{_fmt_points(balance_after)}</b> نقطة\n"
                f"• عدد استثماراتك المفتوحة: <b>{_fmt_points(total_positions_after)}</b>\n"
                f"• ربحك اليومي الكلي الآن: <b>{_fmt_points(total_daily_after)}</b> نقطة"
            ),
            parse_mode="HTML",
        )
    except Exception:
        pass

    try:
        user_username = f"@{username}" if username else "بدون يوزر"
        await bot.send_message(
            ADMIN_ID,
            (
                "🔔 <b>عملية استثمار جديدة</b>\n\n"
                f"• المستخدم: <b>{escape(full_name)}</b>\n"
                f"• اليوزر: <b>{escape(user_username)}</b>\n"
                f"• ID: <code>{user_id}</code>\n"
                f"• العداد: <b>{escape(str(plan['name']))}</b>\n"
                f"• القيمة: <b>{_fmt_points(_to_int(plan['value']))}</b>\n"
                f"• المدفوع: <b>{_fmt_points(cost)}</b> نقطة\n"
                f"• عدد الاستثمارات المفتوحة بعد العملية: <b>{_fmt_points(total_positions_after)}</b>\n"
                f"• الربح اليومي الكلي بعد العملية: <b>{_fmt_points(total_daily_after)}</b> نقطة\n"
                f"• الرصيد بعد العملية: <b>{_fmt_points(balance_after)}</b> نقطة"
            ),
            parse_mode="HTML",
        )
    except Exception:
        pass


async def _notify_daily_profit(bot, user_id: int, positions_count: int, profit: int) -> None:
    try:
        await bot.send_message(
            user_id,
            (
                "💸 <b>تمت إضافة الأرباح اليومية</b>\n\n"
                f"• عدد الاستثمارات التي ربحت اليوم: <b>{_fmt_points(positions_count)}</b>\n"
                f"• الربح المضاف اليوم: <b>{_fmt_points(profit)}</b> نقطة"
            ),
            parse_mode="HTML",
        )
    except Exception:
        pass

    try:
        await bot.send_message(
            ADMIN_ID,
            (
                "🔔 <b>إضافة أرباح استثمار يومية</b>\n\n"
                f"• المستخدم: <code>{user_id}</code>\n"
                f"• عدد الاستثمارات: <b>{_fmt_points(positions_count)}</b>\n"
                f"• الربح الكلي: <b>{_fmt_points(profit)}</b> نقطة"
            ),
            parse_mode="HTML",
        )
    except Exception:
        pass


# =========================================================
# الأرباح اليومية
# =========================================================
async def _apply_profit_if_due(bot, user_id: int) -> bool:
    await _ensure_investment_tables()
    today = _today_key()

    rows = await fetch_all(
        """
        SELECT id, counter_value, daily_profit
        FROM investment_positions
        WHERE user_id = ? AND status = 'active'
        """,
        _to_int(user_id),
    )

    if not rows:
        return False

    due_positions: list[int] = []
    total_profit = 0

    for row in rows:
        position_id = _to_int(_safe_get(row, "id", 0))
        daily_profit = _to_int(_safe_get(row, "daily_profit", 0))
        if position_id <= 0 or daily_profit <= 0:
            continue

        exists = await fetch_one(
            """
            SELECT id
            FROM investment_profit_logs
            WHERE position_id = ? AND profit_date = ?
            LIMIT 1
            """,
            position_id,
            today,
        )
        if exists:
            continue

        due_positions.append(position_id)
        total_profit += daily_profit

    if total_profit <= 0:
        return False

    await add_balance(
        user_id,
        total_profit,
        note="ربح الاستثمار اليومي المفتوح",
        tx_type="invest_daily_profit",
        ref_type="investment_positions",
        ref_id=_to_int(user_id),
    )

    await execute(
        """
        UPDATE users
        SET total_profit = COALESCE(total_profit, 0) + ?,
            updated_at = ?,
            last_seen_at = ?
        WHERE user_id = ?
        """,
        _to_int(total_profit),
        _now_iso(),
        _now_iso(),
        _to_int(user_id),
    )

    for position_id in due_positions:
        pos = await fetch_one(
            "SELECT daily_profit FROM investment_positions WHERE id = ? LIMIT 1",
            position_id,
        )
        pos_profit = _to_int(_safe_get(pos or {}, "daily_profit", 0))

        await execute(
            """
            INSERT OR IGNORE INTO investment_profit_logs (
                user_id, position_id, profit_amount, profit_date, created_at
            )
            VALUES (?, ?, ?, ?, ?)
            """,
            _to_int(user_id),
            position_id,
            pos_profit,
            today,
            _now_iso(),
        )

    await _notify_daily_profit(bot, user_id, len(due_positions), total_profit)
    return True


async def process_daily_invest_profits(bot):
    await _ensure_investment_tables()

    users = await fetch_all(
        """
        SELECT DISTINCT user_id
        FROM investment_positions
        WHERE status = 'active'
        """
    )

    results = []

    for row in users or []:
        try:
            user_id = _to_int(_safe_get(row, "user_id", 0))
            if user_id <= 0:
                continue

            before_logs = await fetch_all(
                """
                SELECT id
                FROM investment_profit_logs
                WHERE user_id = ? AND profit_date = ?
                """,
                user_id,
                _today_key(),
            )
            before_count = len(before_logs or [])

            paid = await _apply_profit_if_due(bot, user_id)
            if not paid:
                continue

            summary = await _get_summary_by_user(user_id)
            after_logs = await fetch_all(
                """
                SELECT COALESCE(SUM(profit_amount), 0) AS total_profit, COUNT(*) AS cnt
                FROM investment_profit_logs
                WHERE user_id = ? AND profit_date = ?
                """,
                user_id,
                _today_key(),
            )
            day_total = 0
            positions_paid = 0
            if after_logs:
                day_total = _to_int(_safe_get(after_logs[0], "total_profit", 0))
                positions_paid = _to_int(_safe_get(after_logs[0], "cnt", 0))

            if positions_paid <= before_count:
                continue

            results.append(
                {
                    "user_id": user_id,
                    "profit": day_total,
                    "positions_paid": positions_paid,
                    "active_positions": _to_int(summary.get("active_positions", 0)),
                    "daily_profit": _to_int(summary.get("daily_profit", 0)),
                }
            )
        except Exception:
            continue

    return results


# =========================================================
# المعالجات النصية
# =========================================================
@router.message(lambda message: (message.text or "").strip() in BACK_TEXTS)
async def back_to_main_handler(message: Message):
    is_admin = _is_admin(message.from_user.id) if message.from_user else False
    await message.answer(
        "⬅️ تم الرجوع إلى القائمة الرئيسية.",
        reply_markup=main_menu(is_admin=is_admin),
    )


@router.message(Command("invest"))
@router.message(lambda message: (message.text or "").strip() in INVEST_TEXTS)
async def invest_handler(message: Message):
    if not message.from_user:
        return

    is_admin = _is_admin(message.from_user.id)
    await _ensure_investment_tables()
    await _apply_profit_if_due(message.bot, message.from_user.id)

    balance = await _get_balance(message.from_user.id)
    summary = await _get_summary_by_user(message.from_user.id)

    await message.answer(
        _build_overview_text(str(message.from_user.full_name or "مستخدم"), balance, summary),
        reply_markup=invest_menu(is_admin=is_admin),
        parse_mode="HTML",
    )

    await message.answer(
        "📋 <b>كل العدادات متاحة للشراء الحر</b>\n\nاضغط على أي عداد لعرض معلوماته أو شراءه مباشرة.",
        reply_markup=_plans_kb(balance),
        parse_mode="HTML",
    )


@router.message(lambda message: (message.text or "").strip() in SUMMARY_TEXTS)
async def invest_summary_handler(message: Message):
    if not message.from_user:
        return

    is_admin = _is_admin(message.from_user.id)
    await _ensure_investment_tables()
    summary = await _get_summary_by_user(message.from_user.id)

    await message.answer(
        _build_summary_text(summary),
        reply_markup=invest_menu(is_admin=is_admin),
        parse_mode="HTML",
    )


@router.message(lambda message: (message.text or "").strip() in RECOMMEND_TEXTS)
async def invest_recommendation_handler(message: Message):
    if not message.from_user:
        return

    is_admin = _is_admin(message.from_user.id)
    await _ensure_investment_tables()

    balance = await _get_balance(message.from_user.id)
    summary = await _get_summary_by_user(message.from_user.id)

    await message.answer(
        _build_recommend_text(balance, summary),
        reply_markup=invest_menu(is_admin=is_admin),
        parse_mode="HTML",
    )


@router.message(lambda message: (message.text or "").strip() in PORTFOLIO_TEXTS)
async def invest_portfolio_handler(message: Message):
    if not message.from_user:
        return

    is_admin = _is_admin(message.from_user.id)
    await _ensure_investment_tables()
    rows = await _get_portfolio_rows(message.from_user.id)

    await message.answer(
        _build_portfolio_text(rows),
        reply_markup=invest_menu(is_admin=is_admin),
        parse_mode="HTML",
    )


@router.message(lambda message: (message.text or "").strip() in INVEST_LOG_TEXTS)
async def invest_log_handler(message: Message):
    if not message.from_user:
        return

    is_admin = _is_admin(message.from_user.id)
    await _ensure_investment_tables()

    rows = await fetch_all(
        """
        SELECT counter_value, price, action, created_at
        FROM invest_log
        WHERE user_id = ?
        ORDER BY id DESC
        LIMIT 20
        """,
        _to_int(message.from_user.id),
    )

    if not rows:
        text = "📜 <b>سجل الاستثمار</b>\n\nلا توجد عمليات استثمار مسجلة لك حتى الآن."
    else:
        lines = ["📜 <b>آخر عملياتك الاستثمارية</b>\n"]
        for idx, row in enumerate(rows, start=1):
            value = _to_int(_safe_get(row, "counter_value", 0))
            price = _to_int(_safe_get(row, "price", 0))
            action = str(_safe_get(row, "action", "buy") or "buy")
            created_at = str(_safe_get(row, "created_at", "") or "").replace("T", " ").split(".")[0]
            action_text = "شراء عداد" if action == "buy" else escape(action)

            lines.append(
                f"{idx}) <b>{action_text}</b>\n"
                f"• قيمة العداد: <b>{_fmt_points(value)}</b> نقطة\n"
                f"• المبلغ المدفوع: <b>{_fmt_points(price)}</b> نقطة\n"
                f"• الوقت: <b>{escape(created_at)}</b>\n"
            )
        text = "\n".join(lines)

    await message.answer(
        text,
        reply_markup=invest_menu(is_admin=is_admin),
        parse_mode="HTML",
    )


@router.message(lambda message: (message.text or "").strip() in CONTRACT_TEXTS)
async def last_contract_handler(message: Message):
    if not message.from_user:
        return

    is_admin = _is_admin(message.from_user.id)
    await _ensure_investment_tables()
    contract = await _get_last_user_contract(message.from_user.id)

    text = (
        "📑 <b>العقد الاستثماري</b>\n\nلا يوجد لديك أي عقد استثماري مسجل حتى الآن."
        if not contract
        else _format_contract_row(contract)
    )

    await message.answer(
        text,
        reply_markup=invest_menu(is_admin=is_admin),
        parse_mode="HTML",
    )


# =========================================================
# المعالجات التفاعلية
# =========================================================
@router.callback_query(F.data == "invest:menu")
async def invest_menu_callback(callback: CallbackQuery):
    if not callback.from_user:
        await callback.answer()
        return

    await _ensure_investment_tables()
    balance = await _get_balance(callback.from_user.id)

    await callback.message.answer(
        "📋 <b>كل العدادات متاحة للشراء الحر</b>\n\nاضغط على أي عداد لعرض معلوماته أو شراءه.",
        reply_markup=_plans_kb(balance),
        parse_mode="HTML",
    )
    await callback.answer()


@router.callback_query(F.data.startswith("invest:view:"))
async def invest_view_callback(callback: CallbackQuery):
    if not callback.from_user:
        await callback.answer()
        return

    await _ensure_investment_tables()

    try:
        value = int((callback.data or "").split(":")[-1])
    except Exception:
        await callback.answer("عداد غير صالح", show_alert=True)
        return

    plan = _find_plan_by_value(value)
    if not plan:
        await callback.answer("العداد غير موجود", show_alert=True)
        return

    balance = await _get_balance(callback.from_user.id)
    owned_count = await _count_owned_plan(callback.from_user.id, value)

    await callback.message.answer(
        _build_plan_info_text(plan, balance, owned_count),
        reply_markup=_plan_actions_kb(value),
        parse_mode="HTML",
    )
    await callback.answer()


@router.callback_query(F.data == "invest:summary")
async def invest_summary_callback(callback: CallbackQuery):
    if not callback.from_user:
        await callback.answer()
        return

    await _ensure_investment_tables()
    summary = await _get_summary_by_user(callback.from_user.id)

    await callback.message.answer(_build_summary_text(summary), parse_mode="HTML")
    await callback.answer()


@router.callback_query(F.data == "invest:recommend")
async def invest_recommend_callback(callback: CallbackQuery):
    if not callback.from_user:
        await callback.answer()
        return

    await _ensure_investment_tables()
    balance = await _get_balance(callback.from_user.id)
    summary = await _get_summary_by_user(callback.from_user.id)

    await callback.message.answer(_build_recommend_text(balance, summary), parse_mode="HTML")
    await callback.answer()


@router.callback_query(F.data == "invest:portfolio")
async def invest_portfolio_callback(callback: CallbackQuery):
    if not callback.from_user:
        await callback.answer()
        return

    await _ensure_investment_tables()
    rows = await _get_portfolio_rows(callback.from_user.id)

    await callback.message.answer(
        _build_portfolio_text(rows),
        reply_markup=_portfolio_back_kb(),
        parse_mode="HTML",
    )
    await callback.answer()


@router.callback_query(F.data == "invest:log")
async def invest_log_callback(callback: CallbackQuery):
    if not callback.from_user:
        await callback.answer()
        return

    await _ensure_investment_tables()
    rows = await fetch_all(
        """
        SELECT counter_value, price, action, created_at
        FROM invest_log
        WHERE user_id = ?
        ORDER BY id DESC
        LIMIT 20
        """,
        _to_int(callback.from_user.id),
    )

    if not rows:
        text = "📜 <b>سجل الاستثمار</b>\n\nلا توجد عمليات استثمار مسجلة لك حتى الآن."
    else:
        lines = ["📜 <b>آخر عملياتك الاستثمارية</b>\n"]
        for idx, row in enumerate(rows, start=1):
            value = _to_int(_safe_get(row, "counter_value", 0))
            price = _to_int(_safe_get(row, "price", 0))
            action = str(_safe_get(row, "action", "buy") or "buy")
            created_at = str(_safe_get(row, "created_at", "") or "").replace("T", " ").split(".")[0]
            action_text = "شراء عداد" if action == "buy" else escape(action)

            lines.append(
                f"{idx}) <b>{action_text}</b>\n"
                f"• قيمة العداد: <b>{_fmt_points(value)}</b> نقطة\n"
                f"• المبلغ المدفوع: <b>{_fmt_points(price)}</b> نقطة\n"
                f"• الوقت: <b>{escape(created_at)}</b>\n"
            )
        text = "\n".join(lines)

    await callback.message.answer(text, parse_mode="HTML")
    await callback.answer()


@router.callback_query(F.data == "invest:last_contract")
async def invest_last_contract_callback(callback: CallbackQuery):
    if not callback.from_user:
        await callback.answer()
        return

    await _ensure_investment_tables()
    contract = await _get_last_user_contract(callback.from_user.id)
    text = (
        "📑 <b>العقد الاستثماري</b>\n\nلا يوجد لديك أي عقد استثماري مسجل حتى الآن."
        if not contract
        else _format_contract_row(contract)
    )
    await callback.message.answer(text, parse_mode="HTML")
    await callback.answer()


@router.callback_query(F.data.startswith("invest:preview_contract:"))
async def preview_contract_callback(callback: CallbackQuery):
    if not callback.from_user:
        await callback.answer()
        return

    await _ensure_investment_tables()
    user_id = _to_int(callback.from_user.id)

    try:
        target_value = int((callback.data or "").split(":")[-1])
    except Exception:
        await callback.answer("عداد غير صالح", show_alert=True)
        return

    plan = _find_plan_by_value(target_value)
    if not plan:
        await callback.answer("العداد غير موجود", show_alert=True)
        return

    cost = _price_points(target_value)
    owned_count = await _count_owned_plan(user_id, target_value)

    await callback.message.answer(
        _build_contract_text(
            full_name=str(callback.from_user.full_name or "مستخدم"),
            user_id=user_id,
            plan=plan,
            pay_amount=cost,
            owned_count=owned_count,
        ),
        reply_markup=_preview_contract_kb(target_value),
        parse_mode="HTML",
    )
    await callback.answer()


@router.callback_query(F.data.startswith("invest:buy:"))
async def invest_buy_callback(callback: CallbackQuery):
    if not callback.from_user:
        await callback.answer()
        return

    await _ensure_investment_tables()
    user_id = _to_int(callback.from_user.id)

    try:
        target_value = int((callback.data or "").split(":")[-1])
    except Exception:
        await callback.answer("عداد غير صالح", show_alert=True)
        return

    plan = _find_plan_by_value(target_value)
    if not plan:
        await callback.answer("العداد غير موجود", show_alert=True)
        return

    cost = _price_points(target_value)
    balance = await _get_balance(user_id)
    if balance < cost:
        shortage = max(cost - balance, 0)
        await callback.answer(
            f"رصيدك غير كافٍ. المتبقي عليك {_fmt_points(shortage)} نقطة.",
            show_alert=True,
        )
        return

    owned_count = await _count_owned_plan(user_id, target_value)
    contract_id = await _create_investment_contract(
        user_id=user_id,
        full_name=str(callback.from_user.full_name or "مستخدم"),
        plan=plan,
        pay_amount=cost,
        owned_count=owned_count,
    )

    if not contract_id:
        await callback.answer("تعذر إنشاء العقد حالياً.", show_alert=True)
        return

    contract = await _get_contract_by_id(contract_id)
    if not contract:
        await callback.answer("تعذر تحميل العقد.", show_alert=True)
        return

    await callback.message.answer(
        _safe_get(contract, "contract_text", "تعذر عرض العقد."),
        reply_markup=_contract_confirm_kb(contract_id),
        parse_mode="HTML",
    )
    await callback.answer("تم تجهيز العقد، راجعه ووقّع للمواصلة.", show_alert=True)


@router.callback_query(F.data.startswith("invest:cancel_contract:"))
async def cancel_contract_callback(callback: CallbackQuery):
    if not callback.from_user:
        await callback.answer()
        return

    try:
        contract_id = int((callback.data or "").split(":")[-1])
    except Exception:
        await callback.answer("عقد غير صالح", show_alert=True)
        return

    contract = await _get_contract_by_id(contract_id)
    if not contract:
        await callback.answer("العقد غير موجود", show_alert=True)
        return

    if _to_int(_safe_get(contract, "user_id", 0)) != _to_int(callback.from_user.id):
        await callback.answer("هذا العقد لا يخصك", show_alert=True)
        return

    if _to_int(_safe_get(contract, "is_signed", 0)) == 1:
        await callback.answer("لا يمكن إلغاء عقد تم توقيعه.", show_alert=True)
        return

    await _mark_contract_cancelled(contract_id)

    await callback.message.answer(
        "❌ <b>تم إلغاء العملية</b>\n\nلم يتم تنفيذ أي استثمار.",
        parse_mode="HTML",
    )
    await callback.answer("تم إلغاء العقد", show_alert=True)


@router.callback_query(F.data.startswith("invest:sign_contract:"))
async def sign_contract_callback(callback: CallbackQuery):
    if not callback.from_user:
        await callback.answer()
        return

    try:
        contract_id = int((callback.data or "").split(":")[-1])
    except Exception:
        await callback.answer("عقد غير صالح", show_alert=True)
        return

    await _ensure_investment_tables()
    contract = await _get_contract_by_id(contract_id)
    if not contract:
        await callback.answer("العقد غير موجود", show_alert=True)
        return

    user_id = _to_int(callback.from_user.id)
    contract_user_id = _to_int(_safe_get(contract, "user_id", 0))
    if contract_user_id != user_id:
        await callback.answer("هذا العقد لا يخصك", show_alert=True)
        return

    if _to_int(_safe_get(contract, "is_signed", 0)) == 1:
        await callback.answer("هذا العقد تم توقيعه مسبقاً.", show_alert=True)
        return

    target_value = _to_int(_safe_get(contract, "counter_value", 0))
    cost = _to_int(_safe_get(contract, "pay_amount", 0))

    plan = _find_plan_by_value(target_value)
    if not plan:
        await callback.answer("العداد المرتبط بالعقد غير موجود.", show_alert=True)
        return

    current_balance = await _get_balance(user_id)
    if current_balance < cost:
        shortage = max(cost - current_balance, 0)
        await callback.answer(
            f"رصيدك الحالي لم يعد يكفي. المتبقي عليك {_fmt_points(shortage)} نقطة.",
            show_alert=True,
        )
        return

    await _sign_contract(contract_id)
    await _deduct_balance_direct(user_id, cost)
    await _create_position_from_contract(contract)
    await _log_investment(user_id, target_value, cost, "buy")
    await _mark_contract_completed(contract_id)

    updated_user = await get_user(user_id)
    new_balance = _to_int(_safe_get(updated_user or {}, "balance", 0))
    summary_after = await _get_summary_by_user(user_id)

    await callback.message.answer(
        (
            "✅ <b>تم فتح استثمار جديد بنجاح</b>\n\n"
            f"• العداد: <b>{escape(str(plan['name']))}</b>\n"
            f"• قيمة العداد: <b>{_fmt_points(target_value)}</b> نقطة\n"
            f"• المبلغ المدفوع: <b>{_fmt_points(cost)}</b> نقطة\n"
            f"• رصيدك الحالي: <b>{_fmt_points(new_balance)}</b> نقطة\n"
            f"• عدد استثماراتك المفتوحة الآن: <b>{_fmt_points(summary_after.get('active_positions', 0))}</b>\n"
            f"• الربح اليومي الكلي الجديد: <b>{_fmt_points(summary_after.get('daily_profit', 0))}</b> نقطة"
        ),
        parse_mode="HTML",
    )

    await _notify_purchase(
        bot=callback.bot,
        user_id=user_id,
        full_name=str(callback.from_user.full_name or "مستخدم"),
        username=callback.from_user.username,
        plan=plan,
        cost=cost,
        balance_after=new_balance,
        total_positions_after=_to_int(summary_after.get("active_positions", 0)),
        total_daily_after=_to_int(summary_after.get("daily_profit", 0)),
    )

    await callback.answer("تم توقيع العقد وتنفيذ الاستثمار بنجاح", show_alert=True)