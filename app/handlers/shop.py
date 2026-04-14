from __future__ import annotations

from html import escape

from aiogram import Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import Message

from app.keyboards import main_menu, shop_menu
from app.services.db import deduct_balance, execute, fetch_all, get_user

router = Router()

POINTS_PER_USD = 5000
IQD_PER_USD = 1320

BACK_TEXTS = {"⬅️ رجوع", "⬅️ رجوع للقائمة الرئيسية", "رجوع"}
CANCEL_TEXTS = {"إلغاء", "الغاء", "❌ إلغاء", "❌ إلغاء العملية", "/cancel"}

SHOP_MENU_TEXTS = {"🛍 المتجر", "/shop", "المتجر"}
ASIA_MENU_TEXTS = {"📱 بطاقات آسيا", "بطاقات آسيا", "آسيا", "📋 عرض كل بطاقات آسيا"}
ATHEER_MENU_TEXTS = {"📡 بطاقات أثير", "بطاقات أثير", "أثير", "📋 عرض كل بطاقات أثير"}
SHOP_LOG_TEXTS = {"📜 سجل المتجر", "سجل المتجر"}

DIRECT_PRODUCT_TEXTS = {
    "📱 بطاقة آسيا 5$": "asia_5",
    "📱 بطاقة آسيا 10$": "asia_10",
    "📡 بطاقة أثير 5$": "atheer_5",
    "📡 بطاقة أثير 10$": "atheer_10",
}

PRODUCTS = {
    "asia_5": {
        "name": "بطاقة آسيا 5$",
        "price": 25_000,
        "usd": 5,
        "category": "asia",
        "desc": "بطاقة تعبئة رقمية مناسبة للاستخدام السريع والسحب المباشر من المتجر.",
        "stock": 999,
        "is_active": True,
    },
    "asia_10": {
        "name": "بطاقة آسيا 10$",
        "price": 50_000,
        "usd": 10,
        "category": "asia",
        "desc": "بطاقة تعبئة رقمية بقيمة أعلى للمستخدمين الأكثر نشاطًا.",
        "stock": 999,
        "is_active": True,
    },
    "asia_15": {
        "name": "بطاقة آسيا 15$",
        "price": 75_000,
        "usd": 15,
        "category": "asia",
        "desc": "بطاقة تعبئة قوية لمن يريد قيمة أكبر في عملية واحدة.",
        "stock": 999,
        "is_active": True,
    },
    "asia_20": {
        "name": "بطاقة آسيا 20$",
        "price": 100_000,
        "usd": 20,
        "category": "asia",
        "desc": "خيار مناسب للمستخدمين الباحثين عن شحن أعلى.",
        "stock": 999,
        "is_active": True,
    },
    "atheer_5": {
        "name": "بطاقة أثير 5$",
        "price": 25_000,
        "usd": 5,
        "category": "atheer",
        "desc": "بطاقة أثير رقمية سريعة ومباشرة.",
        "stock": 999,
        "is_active": True,
    },
    "atheer_10": {
        "name": "بطاقة أثير 10$",
        "price": 50_000,
        "usd": 10,
        "category": "atheer",
        "desc": "بطاقة أثير بقيمة متوسطة للمستخدمين الدائمين.",
        "stock": 999,
        "is_active": True,
    },
    "atheer_15": {
        "name": "بطاقة أثير 15$",
        "price": 75_000,
        "usd": 15,
        "category": "atheer",
        "desc": "بطاقة أثير بقيمة جيدة لاستخدام أوسع.",
        "stock": 999,
        "is_active": True,
    },
    "atheer_20": {
        "name": "بطاقة أثير 20$",
        "price": 100_000,
        "usd": 20,
        "category": "atheer",
        "desc": "خيار تعبئة أعلى لمستخدمي أثير.",
        "stock": 999,
        "is_active": True,
    },
}


class ShopStates(StatesGroup):
    waiting_product_code = State()


def _to_int(value) -> int:
    try:
        return int(value or 0)
    except Exception:
        return 0


def _fmt_points(value: int) -> str:
    return f"{_to_int(value):,}"


def _fmt_usd(points: int) -> str:
    try:
        usd = float(_to_int(points)) / float(POINTS_PER_USD)
        return f"{usd:,.2f}$"
    except Exception:
        return "0.00$"


def _fmt_iqd(points: int) -> str:
    try:
        usd = float(_to_int(points)) / float(POINTS_PER_USD)
        iqd = usd * float(IQD_PER_USD)
        return f"{iqd:,.0f} د.ع"
    except Exception:
        return "0 د.ع"


def _safe_name(value: str | None, default: str = "عزيزي المستخدم") -> str:
    text = str(value or "").strip()
    if not text:
        return default
    return escape(text)


def _is_cancel_text(text: str) -> bool:
    value = (text or "").strip()
    return value in CANCEL_TEXTS


def _is_back_text(text: str) -> bool:
    value = (text or "").strip()
    return value in BACK_TEXTS


def _product_status(product: dict) -> str:
    stock = _to_int(product.get("stock", 0))
    active = bool(product.get("is_active", False))

    if not active:
        return "❌ غير متاح حاليًا"
    if stock <= 0:
        return "⛔ نافد"
    if stock <= 5:
        return "⚠️ كمية محدودة"
    return "✅ متوفر"


async def _ensure_shop_tables():
    await execute(
        """
        CREATE TABLE IF NOT EXISTS shop_orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            product_code TEXT NOT NULL,
            product_name TEXT NOT NULL,
            category TEXT NOT NULL,
            price INTEGER NOT NULL DEFAULT 0,
            status TEXT NOT NULL DEFAULT 'pending',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """
    )


async def _create_shop_order(
    user_id: int,
    product_code: str,
    product_name: str,
    category: str,
    price: int,
):
    await _ensure_shop_tables()
    await execute(
        """
        INSERT INTO shop_orders (user_id, product_code, product_name, category, price, status)
        VALUES (?, ?, ?, ?, ?, 'pending')
        """,
        (user_id, product_code, product_name, category, price),
    )


async def _get_recent_orders(user_id: int, limit: int = 7):
    await _ensure_shop_tables()
    return await fetch_all(
        """
        SELECT product_name, category, price, status, created_at
        FROM shop_orders
        WHERE user_id = ?
        ORDER BY id DESC
        LIMIT ?
        """,
        (user_id, limit),
    )


def _build_intro(full_name: str, balance: int) -> str:
    return (
        f"🛍 <b>متجر التضامن الرقمي</b>\n\n"
        f"أهلاً بك {full_name}\n"
        "هذا القسم يتيح لك شراء البطاقات الرقمية المتوفرة داخل البوت "
        "بأسلوب واضح وسريع ومنظم.\n\n"
        f"💳 <b>رصيدك الحالي:</b> {_fmt_points(balance)} نقطة\n\n"
        "📦 <b>الأقسام المتوفرة</b>\n"
        "• <b>📱 بطاقات آسيا</b>\n"
        "• <b>📡 بطاقات أثير</b>\n"
        "• <b>📜 سجل المتجر</b>\n\n"
        "اختر من الأزرار بالأسفل البطاقة أو القسم الذي تريده."
    )


def _build_category_header(title: str, balance: int) -> str:
    return (
        f"{title}\n\n"
        "💎 بطاقات رقمية جاهزة للطلب داخل متجر التضامن.\n"
        f"💳 رصيدك الحالي: <b>{_fmt_points(balance)}</b> نقطة\n\n"
        "📌 اختر البطاقة المناسبة لك من الأزرار، أو راجع التفاصيل أدناه.\n"
        "⬅️ يمكنك الرجوع إلى القائمة الرئيسية من زر الرجوع."
    )


def _build_product_card(product: dict) -> str:
    name = str(product["name"])
    price = _to_int(product["price"])
    usd = _to_int(product.get("usd", 0))
    desc = str(product.get("desc", ""))
    status = _product_status(product)

    return (
        f"💠 <b>{escape(name)}</b>\n"
        f"• السعر: <b>{_fmt_points(price)}</b> نقطة | <b>{usd}$</b> | <b>{_fmt_iqd(price)}</b>\n"
        f"• الوصف: {escape(desc)}\n"
        f"• الحالة: <b>{status}</b>"
    )


def _build_category_text(category: str, balance: int) -> str:
    if category == "asia":
        title = "📱 <b>بطاقات آسيا</b>"
    else:
        title = "📡 <b>بطاقات أثير</b>"

    cards = []
    for _, product in PRODUCTS.items():
        if product.get("category") == category:
            cards.append(_build_product_card(product))

    return _build_category_header(title, balance) + "\n\n" + "\n\n".join(cards)


def _build_unavailable_text(product: dict) -> str:
    return (
        "⛔ <b>هذه البطاقة غير متاحة حاليًا</b>\n\n"
        f"• البطاقة: <b>{escape(str(product['name']))}</b>\n"
        f"• الحالة: <b>{_product_status(product)}</b>\n\n"
        "📌 راجع المتجر لاحقًا أو اختر بطاقة أخرى."
    )


def _build_balance_error(balance: int, needed: int) -> str:
    shortage = max(needed - balance, 0)
    return (
        "❌ <b>رصيدك غير كافٍ لإتمام الشراء</b>\n\n"
        f"• رصيدك الحالي: <b>{_fmt_points(balance)}</b> نقطة\n"
        f"• المطلوب: <b>{_fmt_points(needed)}</b> نقطة\n"
        f"• العجز: <b>{_fmt_points(shortage)}</b> نقطة\n\n"
        "📌 يمكنك زيادة رصيدك عبر الاستثمار، الإحالة، أو الهدية اليومية."
    )


def _build_purchase_preview(product: dict, balance: int) -> str:
    name = str(product["name"])
    price = _to_int(product["price"])
    after = max(balance - price, 0)

    return (
        "🧾 <b>مراجعة الطلب</b>\n\n"
        f"• المنتج: <b>{escape(name)}</b>\n"
        f"• السعر: <b>{_fmt_points(price)}</b> نقطة | <b>{_fmt_usd(price)}</b> | <b>{_fmt_iqd(price)}</b>\n"
        f"• رصيدك قبل الشراء: <b>{_fmt_points(balance)}</b> نقطة\n"
        f"• رصيدك بعد الشراء: <b>{_fmt_points(after)}</b> نقطة\n\n"
        "⏳ جاري تثبيت الطلب..."
    )


def _build_purchase_success(product: dict, balance_after: int) -> str:
    name = str(product["name"])
    price = _to_int(product["price"])
    category = "آسيا" if product.get("category") == "asia" else "أثير"

    return (
        "✅ <b>تم إنشاء طلبك بنجاح</b>\n\n"
        f"• المنتج: <b>{escape(name)}</b>\n"
        f"• النوع: <b>{category}</b>\n"
        f"• السعر: <b>{_fmt_points(price)}</b> نقطة\n"
        f"• حالة الطلب: <b>قيد المعالجة</b>\n"
        f"• رصيدك الحالي بعد الخصم: <b>{_fmt_points(balance_after)}</b> نقطة\n\n"
        "📦 تم تسجيل الطلب داخل المتجر، وسيتم ربط التسليم والإدارة المتقدمة لاحقًا."
    )


def _build_log_text(rows) -> str:
    if not rows:
        return (
            "📜 <b>سجل المتجر</b>\n\n"
            "لا توجد لديك طلبات متجر مسجلة حتى الآن.\n"
            "🚀 ادخل على المتجر وابدأ أول عملية شراء."
        )

    parts = ["📜 <b>آخر طلباتك في المتجر</b>"]

    for row in rows:
        product_name = str(row.get("product_name", "غير معروف"))
        category = str(row.get("category", "غير معروف"))
        price = _to_int(row.get("price", 0))
        status = str(row.get("status", "pending"))
        created_at = str(row.get("created_at", ""))

        category_text = "آسيا" if category == "asia" else "أثير" if category == "atheer" else category
        status_text = {
            "pending": "قيد المعالجة",
            "done": "مكتمل",
            "completed": "مكتمل",
            "cancelled": "ملغي",
            "failed": "فشل",
        }.get(status.lower(), status)

        parts.append(
            f"\n• <b>{escape(product_name)}</b>\n"
            f"  - القسم: <b>{escape(category_text)}</b>\n"
            f"  - السعر: <b>{_fmt_points(price)}</b> نقطة\n"
            f"  - الحالة: <b>{escape(status_text)}</b>\n"
            f"  - الوقت: <b>{escape(created_at[:19].replace('T', ' '))}</b>"
        )

    return "\n".join(parts)


async def _buy_product(message: Message, code: str):
    product = PRODUCTS.get(code)
    if not product:
        await message.answer("❌ لم يتم العثور على البطاقة المطلوبة.", reply_markup=shop_menu())
        return

    if not bool(product.get("is_active")) or _to_int(product.get("stock", 0)) <= 0:
        await message.answer(_build_unavailable_text(product), reply_markup=shop_menu(), parse_mode="HTML")
        return

    user = await get_user(message.from_user.id)
    if not user:
        await message.answer("❌ لم يتم العثور على حسابك. اكتب /start أولًا.")
        return

    balance = _to_int(user.get("balance", 0))
    price = _to_int(product.get("price", 0))

    if balance < price:
        await message.answer(_build_balance_error(balance, price), reply_markup=shop_menu(), parse_mode="HTML")
        return

    await message.answer(_build_purchase_preview(product, balance), parse_mode="HTML")

    await deduct_balance(message.from_user.id, price)
    await _create_shop_order(
        user_id=message.from_user.id,
        product_code=code,
        product_name=str(product["name"]),
        category=str(product["category"]),
        price=price,
    )

    balance_after = balance - price

    await message.answer(
        _build_purchase_success(product, balance_after),
        reply_markup=shop_menu(),
        parse_mode="HTML",
    )


@router.message(lambda message: (message.text or "").strip() in BACK_TEXTS)
async def back_to_main_handler(message: Message, state: FSMContext):
    await state.clear()
    await message.answer(
        "⬅️ تم الرجوع إلى القائمة الرئيسية.",
        reply_markup=main_menu(),
    )


@router.message(Command("shop"))
@router.message(lambda message: (message.text or "").strip() in SHOP_MENU_TEXTS)
async def shop_menu_handler(message: Message, state: FSMContext):
    await state.clear()

    user = await get_user(message.from_user.id)
    if not user:
        await message.answer("❌ لم يتم العثور على حسابك. اكتب /start أولًا.")
        return

    balance = _to_int(user.get("balance", 0))
    full_name = _safe_name(message.from_user.full_name)

    await message.answer(
        _build_intro(full_name, balance),
        reply_markup=shop_menu(),
        parse_mode="HTML",
    )


@router.message(lambda message: (message.text or "").strip() in ASIA_MENU_TEXTS)
async def shop_asia_handler(message: Message, state: FSMContext):
    user = await get_user(message.from_user.id)
    if not user:
        await message.answer("❌ لم يتم العثور على حسابك. اكتب /start أولًا.")
        return

    await state.set_state(ShopStates.waiting_product_code)
    balance = _to_int(user.get("balance", 0))

    await message.answer(
        _build_category_text("asia", balance),
        reply_markup=shop_menu(),
        parse_mode="HTML",
    )


@router.message(lambda message: (message.text or "").strip() in ATHEER_MENU_TEXTS)
async def shop_atheer_handler(message: Message, state: FSMContext):
    user = await get_user(message.from_user.id)
    if not user:
        await message.answer("❌ لم يتم العثور على حسابك. اكتب /start أولًا.")
        return

    await state.set_state(ShopStates.waiting_product_code)
    balance = _to_int(user.get("balance", 0))

    await message.answer(
        _build_category_text("atheer", balance),
        reply_markup=shop_menu(),
        parse_mode="HTML",
    )


@router.message(lambda message: (message.text or "").strip() in SHOP_LOG_TEXTS)
async def shop_log_handler(message: Message, state: FSMContext):
    await state.clear()

    user = await get_user(message.from_user.id)
    if not user:
        await message.answer("❌ لم يتم العثور على حسابك. اكتب /start أولًا.")
        return

    rows = await _get_recent_orders(message.from_user.id, limit=7)
    await message.answer(_build_log_text(rows), reply_markup=shop_menu(), parse_mode="HTML")


@router.message(lambda message: (message.text or "").strip() in DIRECT_PRODUCT_TEXTS)
async def direct_product_button_handler(message: Message, state: FSMContext):
    await state.set_state(ShopStates.waiting_product_code)
    code = DIRECT_PRODUCT_TEXTS[(message.text or "").strip()]
    await _buy_product(message, code)


@router.message(ShopStates.waiting_product_code)
async def shop_product_select_handler(message: Message, state: FSMContext):
    text = (message.text or "").strip()

    if _is_back_text(text):
        await state.clear()
        await message.answer("⬅️ رجعت إلى القائمة الرئيسية.", reply_markup=main_menu())
        return

    if _is_cancel_text(text):
        await state.clear()
        await message.answer("✅ تم إلغاء عملية الشراء.", reply_markup=shop_menu())
        return

    if text in SHOP_MENU_TEXTS:
        await shop_menu_handler(message, state)
        return

    if text in ASIA_MENU_TEXTS:
        await shop_asia_handler(message, state)
        return

    if text in ATHEER_MENU_TEXTS:
        await shop_atheer_handler(message, state)
        return

    if text in SHOP_LOG_TEXTS:
        await shop_log_handler(message, state)
        return

    if text in DIRECT_PRODUCT_TEXTS:
        code = DIRECT_PRODUCT_TEXTS[text]
        await _buy_product(message, code)
        return

    await message.answer(
        "❌ اختر بطاقة من الأزرار المتاحة داخل المتجر.",
        reply_markup=shop_menu(),
    )