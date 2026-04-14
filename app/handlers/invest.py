from __future__ import annotations

from datetime import datetime, timedelta, timezone
from html import escape

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from app.keyboards import invest_menu, main_menu
from app.services.db import (
    add_balance,
    execute,
    fetch_all,
    fetch_one,
    get_investments_summary,
    get_user,
)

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
UPGRADE_TEXTS = {"🚀 ترقية عدادي"}
BACK_TEXTS = {"⬅️ رجوع", "⬅️ رجوع للقائمة الرئيسية", "رجوع"}
CONTRACT_TEXTS = {"📜 عقدي الاستثماري", "📑 عقد الاستثمار"}

INVESTMENT_PLANS = [
    {"value": 100, "name": "عداد 100"},
    {"value": 200, "name": "عداد 200"},
    {"value": 300, "name": "عداد 300"},
    {"value": 500, "name": "عداد 500"},
    {"value": 1_000, "name": "عداد 1000"},
    {"value": 2_000, "name": "عداد 2000"},
    {"value": 5_000, "name": "عداد 5000"},
    {"value": 10_000, "name": "عداد 10000"},
    {"value": 20_000, "name": "عداد 20000"},
    {"value": 50_000, "name": "عداد 50000"},
    {"value": 100_000, "name": "عداد 100000"},
    {"value": 200_000, "name": "عداد 200000"},
    {"value": 300_000, "name": "عداد 300000"},
    {"value": 500_000, "name": "عداد 500000"},
    {"value": 1_000_000, "name": "عداد 1000000"},
]


def _is_admin(user_id: int) -> bool:
    try:
        return int(user_id) == int(ADMIN_ID)
    except Exception:
        return False


def _now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _now_iso() -> str:
    return _now_utc().isoformat()


def _to_int(value, default: int = 0) -> int:
    try:
        return int(value or 0)
    except Exception:
        return default


def _fmt_points(value: int) -> str:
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


def _safe_get(row, key: str, default=0):
    try:
        return row.get(key, default)
    except Exception:
        try:
            return row[key]
        except Exception:
            return default


def _price_points(counter_value: int) -> int:
    return _to_int(counter_value) * PRICE_MULTIPLIER


def _daily_profit(counter_value: int) -> int:
    return _to_int(counter_value)


def _monthly_profit(counter_value: int) -> int:
    return _daily_profit(counter_value) * 30


def _find_plan_by_value(value: int) -> dict | None:
    value = _to_int(value)
    for plan in INVESTMENT_PLANS:
        if _to_int(plan["value"]) == value:
            return plan
    return None


def _find_next_plan(current_value: int) -> dict | None:
    current_value = _to_int(current_value)
    for plan in INVESTMENT_PLANS:
        if _to_int(plan["value"]) > current_value:
            return plan
    return None


def _buy_button_text(plan_value: int, active_value: int) -> str:
    if active_value <= 0:
        return "🛒 شراء هذا العداد"
    if plan_value == active_value:
        return "✅ هذا عدادك الحالي"
    if plan_value < active_value:
        return "⛔ أقل من عدادك الحالي"
    return "🚀 ترقية لهذا العداد"


def _build_overview_text(full_name: str, active_value: int, balance: int) -> str:
    if active_value <= 0:
        current = "لا يوجد عداد نشط"
        daily = 0
    else:
        plan = _find_plan_by_value(active_value)
        current = plan["name"] if plan else f"عداد {_fmt_points(active_value)}"
        daily = active_value

    return (
        "🏦 <b>قسم الاستثمار</b>\n\n"
        f"• المستخدم: <b>{escape(full_name or 'مستخدم')}</b>\n"
        f"• رصيدك الحالي: <b>{_fmt_points(balance)}</b> نقطة\n"
        f"• عدادك الحالي: <b>{current}</b>\n"
        f"• الربح اليومي الحالي: <b>{_fmt_points(daily)}</b> نقطة\n"
        f"• الاسترجاع التقريبي: <b>{PAYBACK_DAYS}</b> يوم\n\n"
        "اختر أي عداد من القائمة أدناه لعرض معلوماته أو الشراء أو الترقية."
    )


def _plans_kb(active_value: int) -> InlineKeyboardMarkup:
    rows = []
    row = []
    for plan in INVESTMENT_PLANS:
        value = _to_int(plan["value"])
        text = f"{plan['name']}"
        if value == _to_int(active_value):
            text = f"✅ {text}"
        row.append(
            InlineKeyboardButton(
                text=text,
                callback_data=f"invest:view:{value}",
            )
        )
        if len(row) == 2:
            rows.append(row)
            row = []

    if row:
        rows.append(row)

    rows.append([InlineKeyboardButton(text="📈 ملخص استثماري", callback_data="invest:summary")])
    rows.append([InlineKeyboardButton(text="💎 الترقية المقترحة", callback_data="invest:upgrade")])
    rows.append([InlineKeyboardButton(text="📜 سجل الاستثمار", callback_data="invest:log")])
    rows.append([InlineKeyboardButton(text="📑 آخر عقد", callback_data="invest:last_contract")])

    return InlineKeyboardMarkup(inline_keyboard=rows)


def _plan_actions_kb(plan_value: int, active_value: int) -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(text="📜 عرض العقد", callback_data=f"invest:preview_contract:{plan_value}")]
    ]

    if _to_int(plan_value) > _to_int(active_value):
        rows.append([
            InlineKeyboardButton(
                text=_buy_button_text(plan_value, active_value),
                callback_data=f"invest:buy:{plan_value}",
            )
        ])
    else:
        rows.append([
            InlineKeyboardButton(
                text=_buy_button_text(plan_value, active_value),
                callback_data="invest:noop",
            )
        ])

    rows.append([InlineKeyboardButton(text="⬅️ رجوع إلى العدادات", callback_data="invest:menu")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _build_plan_info_text(plan: dict, active_value: int, balance: int) -> str:
    value = _to_int(plan["value"])
    price = _price_points(value)
    daily = _daily_profit(value)
    monthly = _monthly_profit(value)
    active_price = _price_points(active_value)
    payable = price if active_value <= 0 else max(price - active_price, 0)

    if value == active_value:
        status = "هذا هو عدادك الحالي"
    elif value < active_value:
        status = "هذا العداد أقل من عدادك الحالي"
    elif active_value <= 0:
        status = "هذا العداد متاح لك كأول شراء"
    else:
        status = "هذا العداد متاح لك كترقية بفرق السعر فقط"

    return (
        f"📘 <b>{escape(str(plan['name']))}</b>\n\n"
        f"• قيمة العداد: <b>{_fmt_points(value)}</b> نقطة\n"
        f"• السعر الكامل: <b>{_fmt_points(price)}</b> نقطة\n"
        f"• المطلوب منك الآن: <b>{_fmt_points(payable)}</b> نقطة\n"
        f"• الربح اليومي: <b>{_fmt_points(daily)}</b> نقطة\n"
        f"• عائد 7 أيام: <b>{_fmt_points(daily * 7)}</b> نقطة\n"
        f"• عائد 30 يوم: <b>{_fmt_points(monthly)}</b> نقطة\n"
        f"• بالدولار: <b>{_fmt_usd_from_points(price)}</b>\n"
        f"• بالدينار: <b>{_fmt_iqd_from_points(price)}</b>\n"
        f"• رصيدك الحالي: <b>{_fmt_points(balance)}</b> نقطة\n"
        f"• حالتك: <b>{status}</b>\n\n"
        "ℹ️ وجود قرض نشط لا يمنعك من الاستثمار، ويُحسب عليك فقط توفر الرصيد اللازم للعملية."
    )


def _build_summary_text(summary: dict) -> str:
    active_value = _to_int(summary.get("active_counter"))
    daily_profit = _to_int(summary.get("daily_profit"))
    total_invested = _to_int(summary.get("total_invested"))
    current_plan = _find_plan_by_value(active_value)

    current_name = (
        current_plan["name"]
        if current_plan
        else ("لا يوجد عداد نشط" if active_value <= 0 else f"عداد {_fmt_points(active_value)}")
    )

    return (
        "📈 <b>ملخصك الاستثماري</b>\n\n"
        f"• العداد الحالي: <b>{current_name}</b>\n"
        f"• قيمة العداد الحالي: <b>{_fmt_points(active_value)}</b> نقطة\n"
        f"• الربح اليومي: <b>{_fmt_points(daily_profit)}</b> نقطة\n"
        f"• عائد 30 يوم: <b>{_fmt_points(daily_profit * 30)}</b> نقطة\n"
        f"• إجمالي ما دُفع في الاستثمار: <b>{_fmt_points(total_invested)}</b> نقطة"
    )


def _build_upgrade_text(active_value: int, balance: int) -> str:
    if active_value <= 0:
        plan = INVESTMENT_PLANS[0]
        price = _price_points(_to_int(plan["value"]))
        return (
            "🚀 <b>أفضل بداية لك الآن</b>\n\n"
            f"• العداد المقترح: <b>{plan['name']}</b>\n"
            f"• السعر: <b>{_fmt_points(price)}</b> نقطة\n"
            f"• الربح اليومي: <b>{_fmt_points(_to_int(plan['value']))}</b> نقطة\n"
            f"• رصيدك الحالي: <b>{_fmt_points(balance)}</b> نقطة"
        )

    next_plan = _find_next_plan(active_value)
    if not next_plan:
        return "🏆 <b>أنت حالياً في أعلى عداد متاح داخل النظام.</b>"

    next_value = _to_int(next_plan["value"])
    diff = max(_price_points(next_value) - _price_points(active_value), 0)

    return (
        "🚀 <b>الترقية المقترحة</b>\n\n"
        f"• العداد التالي: <b>{next_plan['name']}</b>\n"
        f"• فرق الترقية: <b>{_fmt_points(diff)}</b> نقطة\n"
        f"• الربح اليومي بعد الترقية: <b>{_fmt_points(next_value)}</b> نقطة\n"
        f"• رصيدك الحالي: <b>{_fmt_points(balance)}</b> نقطة"
    )


def _build_contract_text(
    full_name: str,
    user_id: int,
    plan: dict,
    action: str,
    old_active: int,
    pay_amount: int,
) -> str:
    value = _to_int(plan["value"])
    full_price = _price_points(value)

    previous_line = ""
    if old_active > 0:
        previous_line = f"• العداد السابق: <b>{_fmt_points(old_active)}</b> نقطة\n"

    return (
        "📜 <b>العقد الاستثماري</b>\n\n"
        f"• المستخدم: <b>{escape(full_name or 'مستخدم')}</b>\n"
        f"• ID: <code>{user_id}</code>\n"
        f"• نوع العملية: <b>{action}</b>\n"
        f"{previous_line}"
        f"• اسم العداد: <b>{escape(str(plan['name']))}</b>\n"
        f"• قيمة العداد: <b>{_fmt_points(value)}</b> نقطة\n"
        f"• السعر الكامل: <b>{_fmt_points(full_price)}</b> نقطة\n"
        f"• المطلوب الآن: <b>{_fmt_points(pay_amount)}</b> نقطة\n"
        f"• الربح اليومي: <b>{_fmt_points(value)}</b> نقطة\n"
        f"• عائد 30 يوم: <b>{_fmt_points(_monthly_profit(value))}</b> نقطة\n"
        f"• الاسترجاع التقريبي: <b>{PAYBACK_DAYS}</b> يوم\n\n"
        "⚖️ <b>شروط العقد:</b>\n"
        "1) المستخدم اختار العملية بموافقته الكاملة.\n"
        "2) الترقية تتم بفرق السعر فقط.\n"
        "3) الأرباح اليومية تساوي قيمة العداد.\n"
        "4) العقد يوثق داخل النظام لحماية الطرفين.\n"
        "5) وجود قرض نشط لا يلغي الاستثمار ما دام الرصيد يكفي.\n\n"
        "✅ بالضغط على <b>أوافق وأوقع</b> يتم تنفيذ العملية فوراً."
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
            [InlineKeyboardButton(text="🛒 متابعة الشراء/الترقية", callback_data=f"invest:buy:{plan_value}")],
            [InlineKeyboardButton(text="⬅️ رجوع إلى العدادات", callback_data="invest:menu")],
        ]
    )


def _format_contract_row(contract) -> str:
    signed = _to_int(_safe_get(contract, "is_signed", 0))
    status = str(_safe_get(contract, "status", "pending") or "pending")
    action = str(_safe_get(contract, "action_type", "buy") or "buy")
    signed_text = "✅ موقع" if signed else "🕓 غير موقع"
    action_text = "ترقية" if action == "upgrade" else "شراء"
    created_at = str(_safe_get(contract, "created_at", "") or "").replace("T", " ").split(".")[0]
    signed_at = str(_safe_get(contract, "signed_at", "") or "").replace("T", " ").split(".")[0]

    return (
        "📑 <b>آخر عقد استثماري</b>\n\n"
        f"• نوع العملية: <b>{action_text}</b>\n"
        f"• قيمة العداد: <b>{_fmt_points(_safe_get(contract, 'counter_value', 0))}</b> نقطة\n"
        f"• السعر الكامل: <b>{_fmt_points(_safe_get(contract, 'full_price', 0))}</b> نقطة\n"
        f"• المبلغ المدفوع: <b>{_fmt_points(_safe_get(contract, 'pay_amount', 0))}</b> نقطة\n"
        f"• الحالة: <b>{escape(status)}</b>\n"
        f"• التوقيع: <b>{signed_text}</b>\n"
        f"• وقت الإنشاء: <b>{escape(created_at) if created_at else '—'}</b>\n"
        f"• وقت التوقيع: <b>{escape(signed_at) if signed_at else '—'}</b>"
    )


async def _ensure_counter_row(user_id: int):
    row = await fetch_one("SELECT user_id FROM counters WHERE user_id = ?", (user_id,))
    if row:
        return
    await execute(
        """
        INSERT INTO counters (user_id, active_value, updated_at, last_profit_at)
        VALUES (?, 0, ?, NULL)
        """,
        (user_id, _now_iso()),
    )


async def _set_active_counter(user_id: int, new_value: int):
    await _ensure_counter_row(user_id)
    await execute(
        """
        UPDATE counters
        SET active_value = ?, updated_at = ?
        WHERE user_id = ?
        """,
        (_to_int(new_value), _now_iso(), user_id),
    )


async def _get_balance(user_id: int) -> int:
    user = await get_user(user_id)
    return _to_int(_safe_get(user or {}, "balance", 0))


async def _get_summary_by_user(user_id: int) -> dict:
    try:
        return await get_investments_summary(user_id) or {}
    except Exception:
        return {}


async def _ensure_investment_contracts_table():
    await execute(
        """
        CREATE TABLE IF NOT EXISTS investment_contracts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            counter_value INTEGER NOT NULL DEFAULT 0,
            counter_name TEXT,
            old_counter_value INTEGER NOT NULL DEFAULT 0,
            full_price INTEGER NOT NULL DEFAULT 0,
            pay_amount INTEGER NOT NULL DEFAULT 0,
            daily_profit INTEGER NOT NULL DEFAULT 0,
            payback_days INTEGER NOT NULL DEFAULT 240,
            action_type TEXT NOT NULL DEFAULT 'buy',
            contract_text TEXT,
            is_signed INTEGER NOT NULL DEFAULT 0,
            status TEXT NOT NULL DEFAULT 'pending',
            created_at TEXT NOT NULL,
            signed_at TEXT
        )
        """
    )


async def _create_investment_contract(
    user_id: int,
    full_name: str,
    plan: dict,
    action: str,
    old_active: int,
    pay_amount: int,
) -> int | None:
    await _ensure_investment_contracts_table()

    value = _to_int(plan["value"])
    full_price = _price_points(value)
    contract_text = _build_contract_text(
        full_name=full_name,
        user_id=user_id,
        plan=plan,
        action=action,
        old_active=old_active,
        pay_amount=pay_amount,
    )
    action_db = "upgrade" if action == "ترقية" else "buy"

    async with fetch_one.__globals__["get_db"]() as db:
        cur = await db.execute(
            """
            INSERT INTO investment_contracts (
                user_id, counter_value, counter_name, old_counter_value,
                full_price, pay_amount, daily_profit, payback_days,
                action_type, contract_text, is_signed, status, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 'pending', ?)
            """,
            (
                user_id,
                value,
                str(plan["name"]),
                _to_int(old_active),
                full_price,
                _to_int(pay_amount),
                value,
                PAYBACK_DAYS,
                action_db,
                contract_text,
                _now_iso(),
            ),
        )
        contract_id = cur.lastrowid
        await db.commit()
        return contract_id


async def _get_contract_by_id(contract_id: int):
    await _ensure_investment_contracts_table()
    return await fetch_one(
        "SELECT * FROM investment_contracts WHERE id = ? LIMIT 1",
        (_to_int(contract_id),),
    )


async def _get_last_user_contract(user_id: int):
    await _ensure_investment_contracts_table()
    return await fetch_one(
        """
        SELECT *
        FROM investment_contracts
        WHERE user_id = ?
        ORDER BY id DESC
        LIMIT 1
        """,
        (_to_int(user_id),),
    )


async def _mark_contract_cancelled(contract_id: int):
    await execute(
        """
        UPDATE investment_contracts
        SET status = 'cancelled'
        WHERE id = ? AND COALESCE(is_signed, 0) = 0
        """,
        (_to_int(contract_id),),
    )


async def _sign_contract(contract_id: int):
    await execute(
        """
        UPDATE investment_contracts
        SET is_signed = 1,
            status = 'signed',
            signed_at = ?
        WHERE id = ?
        """,
        (_now_iso(), _to_int(contract_id)),
    )


async def _mark_contract_completed(contract_id: int):
    await execute(
        """
        UPDATE investment_contracts
        SET status = 'completed'
        WHERE id = ?
        """,
        (_to_int(contract_id),),
    )


async def _deduct_balance_direct(user_id: int, amount: int):
    await execute(
        """
        UPDATE users
        SET balance = balance - ?,
            updated_at = ?,
            last_seen_at = ?
        WHERE user_id = ?
        """,
        (_to_int(amount), _now_iso(), _now_iso(), _to_int(user_id)),
    )


async def _log_investment(user_id: int, counter_value: int, price: int, action: str):
    action_db = "upgrade" if action == "ترقية" else "buy"
    await execute(
        """
        INSERT INTO invest_log (user_id, counter_value, price, action, created_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        (_to_int(user_id), _to_int(counter_value), _to_int(price), action_db, _now_iso()),
    )


async def _notify_purchase(
    bot,
    user_id: int,
    full_name: str,
    username: str | None,
    plan: dict,
    action: str,
    old_active: int,
    new_active: int,
    cost: int,
    balance_after: int,
):
    try:
        await bot.send_message(
            user_id,
            (
                f"✅ <b>تم {action} بنجاح</b>\n\n"
                f"• العداد الجديد: <b>{escape(str(plan['name']))}</b>\n"
                f"• القيمة السابقة: <b>{_fmt_points(old_active)}</b> نقطة\n"
                f"• القيمة الحالية: <b>{_fmt_points(new_active)}</b> نقطة\n"
                f"• المبلغ المدفوع: <b>{_fmt_points(cost)}</b> نقطة\n"
                f"• رصيدك الحالي: <b>{_fmt_points(balance_after)}</b> نقطة\n"
                f"• الربح اليومي: <b>{_fmt_points(new_active)}</b> نقطة"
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
                f"• العملية: <b>{action}</b>\n"
                f"• العداد: <b>{escape(str(plan['name']))}</b>\n"
                f"• السابقة: <b>{_fmt_points(old_active)}</b>\n"
                f"• الحالية: <b>{_fmt_points(new_active)}</b>\n"
                f"• المدفوع: <b>{_fmt_points(cost)}</b> نقطة\n"
                f"• الرصيد بعد العملية: <b>{_fmt_points(balance_after)}</b> نقطة"
            ),
            parse_mode="HTML",
        )
    except Exception:
        pass


async def _notify_daily_profit(bot, user_id: int, active_value: int, profit: int):
    try:
        await bot.send_message(
            user_id,
            (
                "💸 <b>تمت إضافة الأرباح اليومية</b>\n\n"
                f"• الربح المضاف: <b>{_fmt_points(profit)}</b> نقطة\n"
                f"• قيمة عدادك الحالي: <b>{_fmt_points(active_value)}</b> نقطة"
            ),
            parse_mode="HTML",
        )
    except Exception:
        pass

    try:
        await bot.send_message(
            ADMIN_ID,
            (
                "🔔 <b>إضافة ربح يومي</b>\n\n"
                f"• المستخدم: <code>{user_id}</code>\n"
                f"• قيمة العداد: <b>{_fmt_points(active_value)}</b>\n"
                f"• الربح: <b>{_fmt_points(profit)}</b> نقطة"
            ),
            parse_mode="HTML",
        )
    except Exception:
        pass


async def _apply_profit_if_due(bot, user_id: int) -> bool:
    row = await fetch_one(
        """
        SELECT user_id, active_value, last_profit_at
        FROM counters
        WHERE user_id = ?
        LIMIT 1
        """,
        (_to_int(user_id),),
    )
    if not row:
        return False

    active_value = _to_int(_safe_get(row, "active_value", 0))
    if active_value <= 0:
        return False

    last_profit_at = str(_safe_get(row, "last_profit_at", "") or "").strip()
    now = _now_utc()

    should_pay = False
    if not last_profit_at:
        should_pay = True
    else:
        try:
            last_dt = datetime.fromisoformat(last_profit_at.replace("Z", "+00:00"))
            if last_dt.tzinfo is None:
                last_dt = last_dt.replace(tzinfo=timezone.utc)
            if now - last_dt >= timedelta(hours=24):
                should_pay = True
        except Exception:
            should_pay = True

    if not should_pay:
        return False

    profit = active_value
    await add_balance(
        user_id,
        profit,
        note="ربح الاستثمار اليومي",
        tx_type="invest_daily_profit",
        ref_type="counters",
        ref_id=user_id,
    )

    await execute(
        """
        UPDATE users
        SET total_profit = COALESCE(total_profit, 0) + ?,
            updated_at = ?,
            last_seen_at = ?
        WHERE user_id = ?
        """,
        (_to_int(profit), _now_iso(), _now_iso(), _to_int(user_id)),
    )

    await execute(
        """
        UPDATE counters
        SET last_profit_at = ?, updated_at = ?
        WHERE user_id = ?
        """,
        (_now_iso(), _now_iso(), _to_int(user_id)),
    )

    await _notify_daily_profit(bot, user_id, active_value, profit)
    return True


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
    await _apply_profit_if_due(message.bot, message.from_user.id)

    summary = await _get_summary_by_user(message.from_user.id)
    active_value = _to_int(summary.get("active_counter"))
    balance = await _get_balance(message.from_user.id)

    await message.answer(
        _build_overview_text(str(message.from_user.full_name or "مستخدم"), active_value, balance),
        reply_markup=invest_menu(is_admin=is_admin),
        parse_mode="HTML",
    )

    await message.answer(
        "📋 <b>العدادات الاستثمارية</b>\n\nاضغط على أي عداد لعرض معلوماته.",
        reply_markup=_plans_kb(active_value),
        parse_mode="HTML",
    )


@router.message(lambda message: (message.text or "").strip() in SUMMARY_TEXTS)
async def invest_summary_handler(message: Message):
    if not message.from_user:
        return

    is_admin = _is_admin(message.from_user.id)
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
    summary = await _get_summary_by_user(message.from_user.id)
    active_value = _to_int(summary.get("active_counter"))
    balance = await _get_balance(message.from_user.id)

    await message.answer(
        _build_upgrade_text(active_value, balance),
        reply_markup=invest_menu(is_admin=is_admin),
        parse_mode="HTML",
    )


@router.message(lambda message: (message.text or "").strip() in INVEST_LOG_TEXTS)
async def invest_log_handler(message: Message):
    if not message.from_user:
        return

    is_admin = _is_admin(message.from_user.id)
    rows = await fetch_all(
        """
        SELECT counter_value, price, action, created_at
        FROM invest_log
        WHERE user_id = ?
        ORDER BY id DESC
        LIMIT 10
        """,
        (_to_int(message.from_user.id),),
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
            action_text = "ترقية" if action == "upgrade" else "شراء"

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


@router.message(lambda message: (message.text or "").strip() in UPGRADE_TEXTS)
async def invest_upgrade_handler(message: Message):
    if not message.from_user:
        return

    is_admin = _is_admin(message.from_user.id)
    summary = await _get_summary_by_user(message.from_user.id)
    active_value = _to_int(summary.get("active_counter"))
    balance = await _get_balance(message.from_user.id)

    await message.answer(
        _build_upgrade_text(active_value, balance),
        reply_markup=invest_menu(is_admin=is_admin),
        parse_mode="HTML",
    )


@router.message(lambda message: (message.text or "").strip() in CONTRACT_TEXTS)
async def last_contract_handler(message: Message):
    if not message.from_user:
        return

    is_admin = _is_admin(message.from_user.id)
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


@router.callback_query(F.data == "invest:menu")
async def invest_menu_callback(callback: CallbackQuery):
    if not callback.from_user:
        await callback.answer()
        return

    summary = await _get_summary_by_user(callback.from_user.id)
    active_value = _to_int(summary.get("active_counter"))

    await callback.message.answer(
        "📋 <b>العدادات الاستثمارية</b>\n\nاضغط على أي عداد لعرض معلوماته.",
        reply_markup=_plans_kb(active_value),
        parse_mode="HTML",
    )
    await callback.answer()


@router.callback_query(F.data == "invest:noop")
async def invest_noop_callback(callback: CallbackQuery):
    await callback.answer("هذا الخيار غير متاح لهذا العداد حالياً.", show_alert=True)


@router.callback_query(F.data.startswith("invest:view:"))
async def invest_view_callback(callback: CallbackQuery):
    if not callback.from_user:
        await callback.answer()
        return

    try:
        value = int((callback.data or "").split(":")[-1])
    except Exception:
        await callback.answer("عداد غير صالح", show_alert=True)
        return

    plan = _find_plan_by_value(value)
    if not plan:
        await callback.answer("العداد غير موجود", show_alert=True)
        return

    summary = await _get_summary_by_user(callback.from_user.id)
    active_value = _to_int(summary.get("active_counter"))
    balance = await _get_balance(callback.from_user.id)

    await callback.message.answer(
        _build_plan_info_text(plan, active_value, balance),
        reply_markup=_plan_actions_kb(value, active_value),
        parse_mode="HTML",
    )
    await callback.answer()


@router.callback_query(F.data == "invest:summary")
async def invest_summary_callback(callback: CallbackQuery):
    if not callback.from_user:
        await callback.answer()
        return

    summary = await _get_summary_by_user(callback.from_user.id)
    await callback.message.answer(_build_summary_text(summary), parse_mode="HTML")
    await callback.answer()


@router.callback_query(F.data == "invest:upgrade")
async def invest_upgrade_callback(callback: CallbackQuery):
    if not callback.from_user:
        await callback.answer()
        return

    summary = await _get_summary_by_user(callback.from_user.id)
    active_value = _to_int(summary.get("active_counter"))
    balance = await _get_balance(callback.from_user.id)

    await callback.message.answer(
        _build_upgrade_text(active_value, balance),
        parse_mode="HTML",
    )
    await callback.answer()


@router.callback_query(F.data == "invest:log")
async def invest_log_callback(callback: CallbackQuery):
    if not callback.from_user:
        await callback.answer()
        return

    rows = await fetch_all(
        """
        SELECT counter_value, price, action, created_at
        FROM invest_log
        WHERE user_id = ?
        ORDER BY id DESC
        LIMIT 10
        """,
        (_to_int(callback.from_user.id),),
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
            action_text = "ترقية" if action == "upgrade" else "شراء"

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

    summary = await _get_summary_by_user(user_id)
    old_active = _to_int(summary.get("active_counter"))

    if target_value == old_active:
        await callback.answer("هذا هو عدادك الحالي بالفعل.", show_alert=True)
        return

    if target_value < old_active:
        await callback.answer("لا يمكنك النزول إلى عداد أقل من عدادك الحالي.", show_alert=True)
        return

    action = "شراء" if old_active <= 0 else "ترقية"
    cost = _price_points(target_value) if old_active <= 0 else max(_price_points(target_value) - _price_points(old_active), 0)

    await callback.message.answer(
        _build_contract_text(
            full_name=str(callback.from_user.full_name or "مستخدم"),
            user_id=user_id,
            plan=plan,
            action=action,
            old_active=old_active,
            pay_amount=cost,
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

    summary = await _get_summary_by_user(user_id)
    old_active = _to_int(summary.get("active_counter"))

    if target_value == old_active:
        await callback.answer("هذا هو عدادك الحالي بالفعل.", show_alert=True)
        return

    if target_value < old_active:
        await callback.answer("لا يمكنك النزول إلى عداد أقل من عدادك الحالي.", show_alert=True)
        return

    action = "شراء" if old_active <= 0 else "ترقية"
    cost = _price_points(target_value) if old_active <= 0 else max(_price_points(target_value) - _price_points(old_active), 0)

    balance = await _get_balance(user_id)
    if balance < cost:
        shortage = max(cost - balance, 0)
        await callback.answer(
            f"رصيدك غير كافٍ. المتبقي عليك {_fmt_points(shortage)} نقطة.",
            show_alert=True,
        )
        return

    contract_id = await _create_investment_contract(
        user_id=user_id,
        full_name=str(callback.from_user.full_name or "مستخدم"),
        plan=plan,
        action=action,
        old_active=old_active,
        pay_amount=cost,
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
        "❌ <b>تم إلغاء العملية</b>\n\nلم يتم تنفيذ أي شراء أو ترقية.",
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
    old_active = _to_int(_safe_get(contract, "old_counter_value", 0))
    cost = _to_int(_safe_get(contract, "pay_amount", 0))
    action_db = str(_safe_get(contract, "action_type", "buy") or "buy")
    action = "ترقية" if action_db == "upgrade" else "شراء"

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

    current_summary = await _get_summary_by_user(user_id)
    current_active = _to_int(current_summary.get("active_counter"))
    if current_active != old_active:
        await callback.answer(
            "تغير عدادك الحالي منذ إنشاء العقد. أنشئ عقداً جديداً.",
            show_alert=True,
        )
        return

    if target_value <= current_active:
        await callback.answer("لم يعد هذا العقد صالحاً للتنفيذ.", show_alert=True)
        return

    await _sign_contract(contract_id)
    await _deduct_balance_direct(user_id, cost)
    await _set_active_counter(user_id, target_value)
    await _log_investment(user_id, target_value, cost, action)
    await _mark_contract_completed(contract_id)

    updated_user = await get_user(user_id)
    new_balance = _to_int(_safe_get(updated_user or {}, "balance", 0))

    await callback.message.answer(
        (
            f"✅ <b>تم {action} بنجاح</b>\n\n"
            f"• العداد الجديد: <b>{escape(str(plan['name']))}</b>\n"
            f"• القيمة السابقة: <b>{_fmt_points(old_active)}</b> نقطة\n"
            f"• القيمة الحالية: <b>{_fmt_points(target_value)}</b> نقطة\n"
            f"• المبلغ المدفوع: <b>{_fmt_points(cost)}</b> نقطة\n"
            f"• رصيدك الحالي: <b>{_fmt_points(new_balance)}</b> نقطة\n"
            f"• الربح اليومي الجديد: <b>{_fmt_points(target_value)}</b> نقطة"
        ),
        parse_mode="HTML",
    )

    await _notify_purchase(
        bot=callback.bot,
        user_id=user_id,
        full_name=str(callback.from_user.full_name or "مستخدم"),
        username=callback.from_user.username,
        plan=plan,
        action=action,
        old_active=old_active,
        new_active=target_value,
        cost=cost,
        balance_after=new_balance,
    )

    await callback.answer("تم توقيع العقد وتنفيذ العملية بنجاح", show_alert=True)


async def process_daily_invest_profits(bot):
    rows = await fetch_all(
        """
        SELECT user_id, active_value, last_profit_at
        FROM counters
        WHERE COALESCE(active_value, 0) > 0
        """
    )

    now = _now_utc()
    results = []

    for row in rows or []:
        try:
            user_id = _to_int(_safe_get(row, "user_id", 0))
            active_value = _to_int(_safe_get(row, "active_value", 0))
            last_profit_at = str(_safe_get(row, "last_profit_at", "") or "").strip()

            if user_id <= 0 or active_value <= 0:
                continue

            should_pay = False
            if not last_profit_at:
                should_pay = True
            else:
                try:
                    last_dt = datetime.fromisoformat(last_profit_at.replace("Z", "+00:00"))
                    if last_dt.tzinfo is None:
                        last_dt = last_dt.replace(tzinfo=timezone.utc)
                    if now - last_dt >= timedelta(hours=24):
                        should_pay = True
                except Exception:
                    should_pay = True

            if not should_pay:
                continue

            profit = active_value

            await add_balance(
                user_id,
                profit,
                note="ربح الاستثمار اليومي",
                tx_type="invest_daily_profit",
                ref_type="counters",
                ref_id=user_id,
            )

            await execute(
                """
                UPDATE users
                SET total_profit = COALESCE(total_profit, 0) + ?,
                    updated_at = ?,
                    last_seen_at = ?
                WHERE user_id = ?
                """,
                (_to_int(profit), _now_iso(), _now_iso(), _to_int(user_id)),
            )

            await execute(
                """
                UPDATE counters
                SET last_profit_at = ?,
                    updated_at = ?
                WHERE user_id = ?
                """,
                (_now_iso(), _now_iso(), _to_int(user_id)),
            )

            await _notify_daily_profit(bot, user_id, active_value, profit)
            results.append({"user_id": user_id, "profit": profit, "active_value": active_value})

        except Exception:
            continue

    return results