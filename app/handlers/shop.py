from __future__ import annotations

from html import escape
from typing import Any

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)

from app.keyboards import main_menu, shop_menu
from app.services.db import (
    deduct_balance,
    execute,
    fetch_all,
    fetch_one,
    get_user,
)

router = Router()

ADMIN_ID = 6801424999

SHOP_TEXTS = {"🛍 المتجر", "🛒 المتجر"}
ASIA_TEXTS = {"📋 بطاقات آسيا", "📱 بطاقات آسيا", "📱 آسيا 5$", "📱 آسيا 10$"}
ETHER_TEXTS = {"📋 بطاقات أثير", "📡 بطاقات أثير", "📡 أثير 5$", "📡 أثير 10$"}
MY_PURCHASES_TEXTS = {"🛒 مشترياتي"}
SHOP_LOG_TEXTS = {"📜 سجل المتجر"}
BACK_TEXTS = {"⬅️ رجوع", "⬅️ رجوع للقائمة الرئيسية", "رجوع"}


class ShopAdminState(StatesGroup):
    waiting_card_code = State()


def _to_int(value: Any, default: int = 0) -> int:
    try:
        if isinstance(value, str):
            value = value.replace(",", "").replace(" ", "")
        return int(float(value or 0))
    except Exception:
        return default


def _fmt(value: Any) -> str:
    return f"{_to_int(value):,}"


def _safe(value: Any, default: str = "—") -> str:
    text = str(value or "").strip()
    return escape(text) if text else default


def _row_get(row, key, default=None):
    try:
        return row[key]
    except Exception:
        try:
            return row.get(key, default)
        except Exception:
            return default


def _is_admin(user_id: int) -> bool:
    try:
        return int(user_id) == int(ADMIN_ID)
    except Exception:
        return False


def _main_menu_for(message: Message):
    is_admin = _is_admin(message.from_user.id) if message.from_user else False
    return main_menu(is_admin=is_admin)


def _shop_menu_for(message: Message):
    is_admin = _is_admin(message.from_user.id) if message.from_user else False
    return shop_menu(is_admin=is_admin)


async def _ensure_shop_tables() -> None:
    await execute(
        """
        CREATE TABLE IF NOT EXISTS shop_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE,
            category TEXT NOT NULL,
            price_points INTEGER NOT NULL DEFAULT 0,
            code TEXT,
            is_active INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """
    )

    await execute(
        """
        CREATE TABLE IF NOT EXISTS shop_orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            item_id INTEGER,
            item_name TEXT NOT NULL,
            category TEXT,
            price_points INTEGER NOT NULL DEFAULT 0,
            delivered_code TEXT,
            status TEXT NOT NULL DEFAULT 'pending',
            admin_id INTEGER,
            admin_note TEXT,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT
        )
        """
    )

    for col, ddl in [
        ("delivered_code", "ALTER TABLE shop_orders ADD COLUMN delivered_code TEXT"),
        ("status", "ALTER TABLE shop_orders ADD COLUMN status TEXT NOT NULL DEFAULT 'pending'"),
        ("admin_id", "ALTER TABLE shop_orders ADD COLUMN admin_id INTEGER"),
        ("admin_note", "ALTER TABLE shop_orders ADD COLUMN admin_note TEXT"),
        ("updated_at", "ALTER TABLE shop_orders ADD COLUMN updated_at TEXT"),
    ]:
        try:
            await execute(ddl)
        except Exception:
            pass

    defaults = [
        ("بطاقة آسيا 5$", "asia", 25000),
        ("بطاقة آسيا 10$", "asia", 50000),
        ("بطاقة أثير 5$", "ether", 25000),
        ("بطاقة أثير 10$", "ether", 50000),
    ]

    for name, category, price in defaults:
        await execute(
            """
            INSERT OR IGNORE INTO shop_items (name, category, price_points, is_active)
            VALUES (?, ?, ?, 1)
            """,
            name,
            category,
            price,
        )


def _product_keyboard(rows: list) -> InlineKeyboardMarkup:
    buttons = []
    for row in rows:
        item_id = _to_int(_row_get(row, "id", 0))
        name = str(_row_get(row, "name", "منتج") or "منتج")
        price = _to_int(_row_get(row, "price_points", 0))
        buttons.append([
            InlineKeyboardButton(
                text=f"🛒 {name} — {_fmt(price)} نقطة",
                callback_data=f"shop:item:{item_id}",
            )
        ])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def _buy_keyboard(item_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="✅ شراء الكارت", callback_data=f"shop:buy:{item_id}")],
            [InlineKeyboardButton(text="⬅️ رجوع للمتجر", callback_data="shop:back")],
        ]
    )


def _admin_order_keyboard(order_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="✅ موافقة", callback_data=f"shop_admin:approve:{order_id}"),
                InlineKeyboardButton(text="❌ رفض", callback_data=f"shop_admin:reject:{order_id}"),
            ]
        ]
    )


def _build_shop_home_text() -> str:
    return (
        "🛍 <b>متجر التضامن</b>\n\n"
        "اختر نوع البطاقات من الأزرار بالأسفل.\n\n"
        "✅ الشراء يتم بطلب مباشر للإدارة\n"
        "✅ عند موافقة الإدارة يتم خصم النقاط تلقائياً\n"
        "✅ بعدها يصلك الكارت داخل البوت"
    )


def _build_category_text(title: str, rows: list) -> str:
    if not rows:
        return f"❌ لا توجد منتجات متوفرة حالياً في قسم {title}."

    lines = [f"{title}\n"]
    for idx, row in enumerate(rows, start=1):
        name = _safe(_row_get(row, "name", "منتج"))
        price = _to_int(_row_get(row, "price_points", 0))
        lines.append(f"{idx}) <b>{name}</b>\n• السعر: <b>{_fmt(price)}</b> نقطة\n")

    lines.append("👇 اضغط على المنتج حتى تظهر تفاصيل الشراء.")
    return "\n".join(lines)


def _build_item_text(row) -> str:
    name = _safe(_row_get(row, "name", "منتج"))
    price = _to_int(_row_get(row, "price_points", 0))
    return (
        f"🛒 <b>{name}</b>\n\n"
        f"💰 السعر: <b>{_fmt(price)}</b> نقطة\n\n"
        "📌 عند الضغط على شراء، يروح طلبك للإدارة.\n"
        "✅ إذا وافق الأدمن، تنخصم النقاط تلقائياً ويصلك الكارت."
    )


def _build_balance_error(balance: int, price: int) -> str:
    shortage = max(price - balance, 0)
    return (
        "❌ <b>رصيدك غير كافٍ</b>\n\n"
        f"• رصيدك الحالي: <b>{_fmt(balance)}</b> نقطة\n"
        f"• سعر المنتج: <b>{_fmt(price)}</b> نقطة\n"
        f"• المتبقي عليك: <b>{_fmt(shortage)}</b> نقطة"
    )


def _build_my_purchases_text(rows: list) -> str:
    if not rows:
        return "🛒 <b>مشترياتي</b>\n\nلا توجد لديك مشتريات حتى الآن."

    lines = ["🛒 <b>آخر مشترياتك</b>\n"]
    for idx, row in enumerate(rows[:15], start=1):
        item_name = _safe(_row_get(row, "item_name", "منتج"))
        price = _to_int(_row_get(row, "price_points", 0))
        status = _safe(_row_get(row, "status", "pending"))
        code = str(_row_get(row, "delivered_code", "") or "").strip()
        created_at = _safe(str(_row_get(row, "created_at", "") or "").replace("T", " ").split(".")[0], "—")

        lines.append(
            f"{idx}) <b>{item_name}</b>\n"
            f"• السعر: <b>{_fmt(price)}</b> نقطة\n"
            f"• الحالة: <b>{status}</b>\n"
            f"• الوقت: <b>{created_at}</b>\n"
            + (f"• الكارت: <code>{_safe(code)}</code>\n" if code else "")
        )

    return "\n".join(lines)


async def _notify_admin_new_order(message: Message, order_id: int, item_name: str, price: int, balance: int) -> None:
    try:
        user = message.from_user
        await message.bot.send_message(
            ADMIN_ID,
            (
                "🛍 <b>طلب شراء كارت جديد</b>\n\n"
                f"🧾 رقم الطلب: <code>{order_id}</code>\n"
                f"👤 المستخدم: <b>{_safe(user.full_name, 'مستخدم')}</b>\n"
                f"🔗 اليوزر: <b>{_safe('@' + user.username if user.username else 'بدون يوزر')}</b>\n"
                f"🆔 ID: <code>{user.id}</code>\n\n"
                f"📦 المنتج: <b>{_safe(item_name)}</b>\n"
                f"💰 السعر: <b>{_fmt(price)}</b> نقطة\n"
                f"💼 رصيد المستخدم الحالي: <b>{_fmt(balance)}</b> نقطة\n\n"
                "✅ اضغط موافقة ثم أرسل كود الكارت، وسيتم خصم النقاط تلقائياً."
            ),
            parse_mode="HTML",
            reply_markup=_admin_order_keyboard(order_id),
        )
    except Exception:
        pass


async def _create_pending_order(user_id: int, item_id: int, item_name: str, category: str, price: int) -> int:
    await execute(
        """
        INSERT INTO shop_orders (
            user_id, item_id, item_name, category, price_points, status, updated_at
        )
        VALUES (?, ?, ?, ?, ?, 'pending', CURRENT_TIMESTAMP)
        """,
        user_id,
        item_id,
        item_name,
        category,
        price,
    )

    row = await fetch_one(
        """
        SELECT id
        FROM shop_orders
        WHERE user_id = ?
          AND item_id = ?
          AND status = 'pending'
        ORDER BY id DESC
        LIMIT 1
        """,
        user_id,
        item_id,
    )

    return _to_int(_row_get(row, "id", 0))


@router.message(F.text.in_(SHOP_TEXTS))
async def shop_main(message: Message):
    if not message.from_user:
        return

    await _ensure_shop_tables()

    user = await get_user(message.from_user.id)
    if not user:
        await message.answer("❌ اكتب /start أولاً.")
        return

    await message.answer(
        _build_shop_home_text(),
        reply_markup=_shop_menu_for(message),
        parse_mode="HTML",
    )


@router.message(F.text.in_(ASIA_TEXTS))
async def asia_cards(message: Message):
    await _ensure_shop_tables()

    rows = await fetch_all(
        """
        SELECT *
        FROM shop_items
        WHERE category = 'asia'
          AND COALESCE(is_active, 1) = 1
        ORDER BY price_points ASC, id ASC
        """
    )

    await message.answer(
        _build_category_text("📱 <b>بطاقات آسيا</b>", rows or []),
        reply_markup=_product_keyboard(rows or []),
        parse_mode="HTML",
    )


@router.message(F.text.in_(ETHER_TEXTS))
async def ether_cards(message: Message):
    await _ensure_shop_tables()

    rows = await fetch_all(
        """
        SELECT *
        FROM shop_items
        WHERE category = 'ether'
          AND COALESCE(is_active, 1) = 1
        ORDER BY price_points ASC, id ASC
        """
    )

    await message.answer(
        _build_category_text("📡 <b>بطاقات أثير</b>", rows or []),
        reply_markup=_product_keyboard(rows or []),
        parse_mode="HTML",
    )


@router.callback_query(F.data.startswith("shop:item:"))
async def shop_item_details(callback: CallbackQuery):
    await _ensure_shop_tables()

    item_id = _to_int(str(callback.data).split(":")[-1])
    row = await fetch_one(
        "SELECT * FROM shop_items WHERE id = ? AND COALESCE(is_active, 1) = 1 LIMIT 1",
        item_id,
    )

    if not row:
        await callback.answer("❌ المنتج غير متوفر", show_alert=True)
        return

    await callback.message.answer(
        _build_item_text(row),
        parse_mode="HTML",
        reply_markup=_buy_keyboard(item_id),
    )
    await callback.answer()


@router.callback_query(F.data == "shop:back")
async def shop_back(callback: CallbackQuery):
    await callback.message.answer(
        _build_shop_home_text(),
        reply_markup=shop_menu(is_admin=_is_admin(callback.from_user.id)),
        parse_mode="HTML",
    )
    await callback.answer()


@router.callback_query(F.data.startswith("shop:buy:"))
async def shop_buy_callback(callback: CallbackQuery):
    if not callback.from_user:
        return

    await _ensure_shop_tables()

    item_id = _to_int(str(callback.data).split(":")[-1])
    row = await fetch_one(
        "SELECT * FROM shop_items WHERE id = ? AND COALESCE(is_active, 1) = 1 LIMIT 1",
        item_id,
    )

    if not row:
        await callback.answer("❌ المنتج غير متوفر", show_alert=True)
        return

    user = await get_user(callback.from_user.id)
    if not user:
        await callback.message.answer("❌ اكتب /start أولاً.")
        await callback.answer()
        return

    item_name = str(_row_get(row, "name", "منتج") or "منتج")
    category = str(_row_get(row, "category", "") or "")
    price = _to_int(_row_get(row, "price_points", 0))
    balance = _to_int(_row_get(user, "balance", 0))

    if price <= 0:
        await callback.answer("❌ سعر المنتج غير صالح", show_alert=True)
        return

    if balance < price:
        await callback.message.answer(
            _build_balance_error(balance, price),
            parse_mode="HTML",
            reply_markup=shop_menu(is_admin=_is_admin(callback.from_user.id)),
        )
        await callback.answer()
        return

    order_id = await _create_pending_order(
        user_id=callback.from_user.id,
        item_id=item_id,
        item_name=item_name,
        category=category,
        price=price,
    )

    await callback.message.answer(
        "✅ <b>تم إرسال طلب الشراء للإدارة</b>\n\n"
        f"🧾 رقم الطلب: <code>{order_id}</code>\n"
        f"📦 المنتج: <b>{_safe(item_name)}</b>\n"
        f"💰 السعر: <b>{_fmt(price)}</b> نقطة\n\n"
        "⏳ انتظر موافقة الإدارة وإرسال الكارت.",
        parse_mode="HTML",
        reply_markup=shop_menu(is_admin=_is_admin(callback.from_user.id)),
    )

    await _notify_admin_new_order(callback.message, order_id, item_name, price, balance)
    await callback.answer("✅ تم إرسال الطلب")


@router.callback_query(F.data.startswith("shop_admin:reject:"))
async def shop_admin_reject(callback: CallbackQuery):
    if not _is_admin(callback.from_user.id):
        await callback.answer("غير مصرح", show_alert=True)
        return

    await _ensure_shop_tables()

    order_id = _to_int(str(callback.data).split(":")[-1])
    order = await fetch_one("SELECT * FROM shop_orders WHERE id = ? LIMIT 1", order_id)

    if not order:
        await callback.answer("❌ الطلب غير موجود", show_alert=True)
        return

    if str(_row_get(order, "status", "")) != "pending":
        await callback.answer("⚠️ الطلب معالج سابقاً", show_alert=True)
        return

    await execute(
        """
        UPDATE shop_orders
        SET status = 'rejected',
            admin_id = ?,
            updated_at = CURRENT_TIMESTAMP
        WHERE id = ?
        """,
        callback.from_user.id,
        order_id,
    )

    user_id = _to_int(_row_get(order, "user_id", 0))
    try:
        await callback.bot.send_message(
            user_id,
            f"❌ تم رفض طلب شراء الكارت رقم <code>{order_id}</code>.\n\nلم يتم خصم أي نقاط من رصيدك.",
            parse_mode="HTML",
        )
    except Exception:
        pass

    await callback.message.answer(f"❌ تم رفض الطلب رقم {order_id}.")
    await callback.answer()



@router.callback_query(F.data.startswith("shop_admin:approve:"))
async def shop_admin_approve(callback: CallbackQuery):
    if not _is_admin(callback.from_user.id):
        await callback.answer("غير مصرح", show_alert=True)
        return

    await _ensure_shop_tables()

    order_id = _to_int(str(callback.data).split(":")[-1])
    order = await fetch_one("SELECT * FROM shop_orders WHERE id = ? LIMIT 1", order_id)

    if not order:
        await callback.answer("❌ الطلب غير موجود", show_alert=True)
        return

    if str(_row_get(order, "status", "")) != "pending":
        await callback.answer("⚠️ الطلب معالج سابقاً", show_alert=True)
        return

    user_id = _to_int(_row_get(order, "user_id", 0))
    price = _to_int(_row_get(order, "price_points", 0))
    item_name = str(_row_get(order, "item_name", "منتج") or "منتج")

    user = await get_user(user_id)
    balance = _to_int(_row_get(user, "balance", 0)) if user else 0

    if balance < price:
        await execute(
            """
            UPDATE shop_orders
            SET status = 'rejected',
                admin_id = ?,
                admin_note = 'insufficient_balance_at_approval',
                updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            callback.from_user.id,
            order_id,
        )

        try:
            await callback.bot.send_message(
                user_id,
                "❌ تم إلغاء طلب شراء الكارت لأن رصيدك غير كافٍ وقت الموافقة.\n\nلم يتم خصم أي نقاط.",
                parse_mode="HTML",
            )
        except Exception:
            pass

        await callback.message.answer("❌ رصيد المستخدم غير كافٍ، تم إلغاء الطلب.")
        await callback.answer()
        return

    ok = await deduct_balance(
        user_id=user_id,
        amount=price,
        tx_type="shop_card_buy",
        note=f"شراء كارت من المتجر: {item_name}",
        ref_type="shop_order",
        ref_id=order_id,
    )

    if not ok:
        await callback.answer("❌ فشل خصم النقاط", show_alert=True)
        return

    await execute(
        """
        UPDATE shop_orders
        SET status = 'approved',
            admin_id = ?,
            updated_at = CURRENT_TIMESTAMP
        WHERE id = ?
        """,
        callback.from_user.id,
        order_id,
    )

    try:
        await callback.bot.send_message(
            user_id,
            "✅ <b>تمت الموافقة على طلب شراء الكارت</b>\n\n"
            f"📦 المنتج: <b>{_safe(item_name)}</b>\n"
            f"💰 تم خصم: <b>{_fmt(price)}</b> نقطة\n\n"
            "📩 سيتم إرسال الكارت لك من الإدارة مباشرة.",
            parse_mode="HTML",
        )
    except Exception:
        pass

    await callback.message.answer(
        "✅ تمت الموافقة وخصم النقاط.\n\n"
        f"🆔 ID المستخدم: <code>{user_id}</code>\n"
        f"📦 المنتج: <b>{_safe(item_name)}</b>\n\n"
        "📩 أرسل الكارت للمستخدم يدويًا على الآيدي أو اليوزر.",
        parse_mode="HTML",
    )
    await callback.answer("✅ تمت الموافقة")


@router.message(F.text.in_(MY_PURCHASES_TEXTS))
async def my_purchases_handler(message: Message):
    if not message.from_user:
        return

    await _ensure_shop_tables()

    rows = await fetch_all(
        """
        SELECT *
        FROM shop_orders
        WHERE user_id = ?
        ORDER BY id DESC
        LIMIT 15
        """,
        message.from_user.id,
    )

    await message.answer(
        _build_my_purchases_text(rows or []),
        reply_markup=_shop_menu_for(message),
        parse_mode="HTML",
    )


@router.message(F.text.in_(SHOP_LOG_TEXTS))
async def shop_log_handler(message: Message):
    if not message.from_user:
        return

    await _ensure_shop_tables()

    rows = await fetch_all(
        """
        SELECT *
        FROM shop_orders
        WHERE user_id = ?
        ORDER BY id DESC
        LIMIT 20
        """,
        message.from_user.id,
    )

    await message.answer(
        _build_my_purchases_text(rows or []),
        reply_markup=_shop_menu_for(message),
        parse_mode="HTML",
    )


@router.message(F.text.in_(BACK_TEXTS))
async def back_to_main(message: Message):
    await message.answer(
        "🏠 رجعت للقائمة الرئيسية.",
        reply_markup=_main_menu_for(message),
    )