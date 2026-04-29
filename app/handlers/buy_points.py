from __future__ import annotations

from html import escape

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import Message, InlineKeyboardMarkup, InlineKeyboardButton

from app.keyboards import main_menu, payments_menu
from app.services.db import (
    create_payment_order,
    fetch_all,
    get_payment_order,
    get_setting,
    get_user,
    is_duplicate_payment_proof,
    set_payment_proof_file,
)

router = Router()

ADMIN_ID = 6801424999

POINTS_PER_USD_DEFAULT = 5000
IQD_PER_USD_DEFAULT = 1320

BUY_POINTS_TEXTS = {
    "💰 شراء النقاط",
    "شراء النقاط",
    "💳 شراء النقاط",
    "/buy_points",
    "/payments",
}

BUY_ZAIN_TEXTS = {"💳 شراء عبر زين كاش"}
BUY_MASTER_TEXTS = {"💳 شراء عبر ماستر كارد"}
UPLOAD_PROOF_TEXTS = {"📤 رفع إثبات دفع"}
MY_ORDERS_TEXTS = {"📜 طلباتي"}
GUIDE_TEXTS = {"📘 تعليمات الشراء"}
PRICES_TEXTS = {"💲 أسعار النقاط"}
BACK_TEXTS = {"⬅️ رجوع", "⬅️ رجوع للقائمة الرئيسية", "رجوع"}
CANCEL_TEXTS = {"إلغاء", "الغاء", "❌ إلغاء", "❌ إلغاء العملية", "/cancel"}


class BuyPointsStates(StatesGroup):
    waiting_amount_iqd = State()
    waiting_proof_order_id = State()
    waiting_proof_file = State()


def _is_admin(user_id: int) -> bool:
    try:
        return int(user_id) == int(ADMIN_ID)
    except Exception:
        return False


def _to_int(value, default: int = 0) -> int:
    try:
        return int(str(value or "").replace(",", "").replace(" ", "").strip())
    except Exception:
        return default


def _to_float(value, default: float = 0.0) -> float:
    try:
        return float(value or 0)
    except Exception:
        return default


def _fmt_points(value: int) -> str:
    return f"{_to_int(value):,}"


def _safe_name(value: str | None) -> str:
    text = str(value or "").strip()
    return escape(text) if text else "مستخدم"


def _is_cancel_text(text: str) -> bool:
    return str(text or "").strip() in CANCEL_TEXTS


async def _points_per_usd() -> int:
    try:
        value = await get_setting("points_per_usd", POINTS_PER_USD_DEFAULT)
        amount = _to_int(value, POINTS_PER_USD_DEFAULT)
        return amount if amount > 0 else POINTS_PER_USD_DEFAULT
    except Exception:
        return POINTS_PER_USD_DEFAULT


async def _iqd_per_usd() -> int:
    try:
        value = await get_setting("iqd_per_usd", IQD_PER_USD_DEFAULT)
        amount = _to_int(value, IQD_PER_USD_DEFAULT)
        return amount if amount > 0 else IQD_PER_USD_DEFAULT
    except Exception:
        return IQD_PER_USD_DEFAULT


async def _calc_points_from_iqd(amount_iqd: int) -> tuple[float, int]:
    points_per_usd = await _points_per_usd()
    iqd_per_usd = await _iqd_per_usd()

    amount_usd = float(amount_iqd) / float(iqd_per_usd)
    points = int(round(amount_usd * float(points_per_usd)))
    return amount_usd, points


def _build_intro(full_name: str, balance: int) -> str:
    return (
        "💰 <b>شراء النقاط</b>\n\n"
        f"أهلاً بك <b>{full_name}</b>\n"
        "هذا القسم مخصص لشحن وشراء النقاط داخل البوت بطريقة مباشرة ومنظمة.\n\n"
        "━━━━━━━━━━━━━━━\n"
        "<b>💳 معلوماتك الحالية</b>\n\n"
        f"• <b>رصيدك الحالي:</b> {_fmt_points(balance)} نقطة\n\n"
        "━━━━━━━━━━━━━━━\n"
        "<b>📌 الخيارات المتاحة</b>\n\n"
        "• شراء عبر زين كاش\n"
        "• شراء عبر ماستر كارد\n"
        "• رفع إثبات الدفع\n"
        "• متابعة طلباتك\n"
        "• مراجعة الأسعار والتعليمات\n\n"
        "━━━━━━━━━━━━━━━\n"
        "<b>⚡ آلية الشراء</b>\n\n"
        "1) تختار وسيلة الدفع\n"
        "2) ترسل المبلغ بالدينار العراقي\n"
        "3) ينفتح لك طلب شراء جديد\n"
        "4) ترفع إثبات الدفع\n"
        "5) يصل الطلب إلى الأدمن للمراجعة\n"
        "6) بعد الموافقة تتم إضافة النقاط إلى رصيدك"
    )


def _build_prices_text(points_per_usd: int, iqd_per_usd: int) -> str:
    points_1 = points_per_usd
    points_2 = points_per_usd * 2
    points_4 = points_per_usd * 4
    points_10 = points_per_usd * 10

    return (
        "💲 <b>أسعار النقاط</b>\n\n"
        f"• <b>1$</b> = <b>{_fmt_points(points_per_usd)}</b> نقطة\n"
        f"• <b>1$</b> = <b>{_fmt_points(iqd_per_usd)}</b> د.ع\n\n"
        "━━━━━━━━━━━━━━━\n"
        "<b>📌 أمثلة سريعة</b>\n\n"
        f"• <b>{_fmt_points(iqd_per_usd)}</b> د.ع ≈ <b>{_fmt_points(points_1)}</b> نقطة\n"
        f"• <b>{_fmt_points(iqd_per_usd * 2)}</b> د.ع ≈ <b>{_fmt_points(points_2)}</b> نقطة\n"
        f"• <b>{_fmt_points(iqd_per_usd * 4)}</b> د.ع ≈ <b>{_fmt_points(points_4)}</b> نقطة\n"
        f"• <b>{_fmt_points(iqd_per_usd * 10)}</b> د.ع ≈ <b>{_fmt_points(points_10)}</b> نقطة\n\n"
        "📌 السعر النهائي يُحسب تلقائياً داخل الطلب حسب المبلغ الذي ترسله."
    )


def _build_guide_text() -> str:
    return (
        "📘 <b>تعليمات شراء النقاط</b>\n\n"
        "• اختر وسيلة الدفع المناسبة لك\n"
        "• أرسل المبلغ الذي تريد شراء نقاط مقابله بالدينار العراقي\n"
        "• بعد إنشاء الطلب، ارفع إثبات الدفع\n"
        "• لا ترفع نفس الإثبات أكثر من مرة\n"
        "• الطلب يبقى معلقاً لحين مراجعة الأدمن\n"
        "• بعد الموافقة تنضاف النقاط مباشرة إلى رصيدك\n\n"
        "🛡️ لتسريع المعالجة:\n"
        "• تأكد من وضوح الإثبات\n"
        "• لا ترسل أكثر من إثبات لنفس الطلب\n"
        "• تابع حالة طلباتك من قسم <b>طلباتي</b>"
    )


def _build_method_request_text(method_name: str) -> str:
    return (
        f"💳 <b>{escape(method_name)}</b>\n\n"
        "أرسل الآن المبلغ الذي تريد شراء نقاط مقابله <b>بالدينار العراقي فقط</b>.\n\n"
        "أمثلة:\n"
        "<code>5000</code>\n"
        "<code>13200</code>\n"
        "<code>26400</code>\n\n"
        "للإلغاء أرسل: <b>إلغاء</b>"
    )


def _build_order_created_text(
    *,
    order_id: int,
    method: str,
    amount_iqd: int,
    amount_usd: float,
    points: int,
) -> str:
    return (
        "✅ <b>تم إنشاء طلب الشراء بنجاح</b>\n\n"
        f"• <b>رقم الطلب:</b> #{order_id}\n"
        f"• <b>طريقة الدفع:</b> {escape(method)}\n"
        f"• <b>المبلغ:</b> {_fmt_points(amount_iqd)} د.ع\n"
        f"• <b>بالدولار تقريباً:</b> {amount_usd:.2f}$\n"
        f"• <b>النقاط المتوقعة:</b> {_fmt_points(points)} نقطة\n"
        "• <b>الحالة:</b> pending\n\n"
        "📤 الآن ادخل على <b>رفع إثبات دفع</b> وأرسل رقم الطلب ثم الإثبات."
    )


def _build_orders_text(rows: list) -> str:
    if not rows:
        return "📜 <b>طلباتي</b>\n\nلا توجد لديك طلبات شراء حالياً."

    text = "📜 <b>طلباتي</b>\n\n"
    for row in rows[:15]:
        text += (
            f"• <b>#{_to_int(row['id'])}</b>\n"
            f"  الطريقة: <b>{escape(str(row['method'] or 'غير محدد'))}</b>\n"
            f"  المبلغ: <b>{_fmt_points(row['amount_iqd'])}</b> د.ع\n"
            f"  النقاط: <b>{_fmt_points(row['points'])}</b>\n"
            f"  الحالة: <b>{escape(str(row['status'] or 'pending'))}</b>\n"
            f"  الوقت: <b>{escape(str(row['created_at'] or '-'))}</b>\n\n"
        )
    return text.strip()


def _build_proof_request_text() -> str:
    return (
        "📤 <b>رفع إثبات دفع</b>\n\n"
        "أرسل أولاً <b>رقم الطلب</b> الذي تريد ربط الإثبات به.\n\n"
        "مثال:\n"
        "<code>12</code>\n\n"
        "للإلغاء أرسل: <b>إلغاء</b>"
    )


def _build_proof_wait_text(order_id: int) -> str:
    return (
        "📎 <b>تم تحديد الطلب</b>\n\n"
        f"• رقم الطلب: <b>#{order_id}</b>\n\n"
        "الآن أرسل الإثبات كصورة أو ملف واضح."
    )


def _build_proof_done_text(order_id: int) -> str:
    return (
        "✅ <b>تم رفع الإثبات بنجاح</b>\n\n"
        f"• <b>رقم الطلب:</b> #{order_id}\n"
        "• تم ربط الإثبات بطلبك\n"
        "• وصل الطلب إلى الأدمن للمراجعة\n\n"
        "⏳ انتظر الموافقة ليتم شحن النقاط إلى رصيدك."
    )


def _build_admin_payment_notice(
    *,
    order_id: int,
    user_id: int,
    full_name: str,
    username: str,
    method: str,
    amount_iqd: int,
    amount_usd: float,
    points: int,
    proof_file_id: str | None = None,
) -> str:
    username_text = f"@{escape(username)}" if username else "بدون"
    proof_text = escape(proof_file_id) if proof_file_id else "لا يوجد بعد"

    return (
        "🚨 <b>طلب شراء نقاط جديد</b>\n\n"
        f"• <b>رقم الطلب:</b> #{order_id}\n"
        f"• <b>المستخدم:</b> {escape(full_name)}\n"
        f"• <b>ID:</b> <code>{user_id}</code>\n"
        f"• <b>Username:</b> <b>{username_text}</b>\n"
        f"• <b>الطريقة:</b> <b>{escape(method)}</b>\n"
        f"• <b>المبلغ:</b> <b>{_fmt_points(amount_iqd)}</b> د.ع\n"
        f"• <b>بالدولار تقريباً:</b> <b>{amount_usd:.2f}$</b>\n"
        f"• <b>النقاط:</b> <b>{_fmt_points(points)}</b>\n"
        f"• <b>الإثبات:</b> <b>{proof_text}</b>\n\n"
        "📌 راجع الطلب من لوحة الأدمن > طلبات شراء النقاط"
    )



def _admin_user_keyboard(user_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="💬 فتح محادثة المستخدم",
                    url=f"tg://user?id={user_id}",
                )
            ],
            [
                InlineKeyboardButton(
                    text="✅ قبول الطلب",
                    callback_data=f"admin:payment:paid:{user_id}",
                ),
                InlineKeyboardButton(
                    text="❌ رفض الطلب",
                    callback_data=f"admin:payment:fail:{user_id}",
                ),
            ],
        ]
    )


def _menu_for(message: Message):
    is_admin = _is_admin(message.from_user.id) if message.from_user else False
    return payments_menu(user_id=message.from_user.id, is_admin=is_admin)


def _main_menu_for(message: Message):
    is_admin = _is_admin(message.from_user.id) if message.from_user else False
    return main_menu(user_id=message.from_user.id, is_admin=is_admin)


async def _fetch_my_orders(user_id: int):
    return await fetch_all(
        """
        SELECT *
        FROM payment_orders
        WHERE user_id = ?
        ORDER BY id DESC
        LIMIT 15
        """,
        user_id,
    )


@router.message(F.text.in_(BACK_TEXTS))
async def back_to_main(message: Message, state: FSMContext):
    await state.clear()
    await message.answer(
        "⬅️ تم الرجوع إلى القائمة الرئيسية.",
        reply_markup=_main_menu_for(message),
    )


@router.message(Command("buy_points"))
@router.message(Command("payments"))
@router.message(F.text.in_(BUY_POINTS_TEXTS))
async def buy_points_handler(message: Message, state: FSMContext):
    if not message.from_user:
        return

    await state.clear()

    user = await get_user(message.from_user.id)
    if not user:
        await message.answer("❌ اكتب /start أولاً.")
        return

    balance = _to_int(user["balance"])
    full_name = _safe_name(message.from_user.full_name)

    await message.answer(
        _build_intro(full_name, balance),
        parse_mode="HTML",
        reply_markup=_menu_for(message),
    )


@router.message(F.text.in_(BUY_ZAIN_TEXTS))
async def buy_zain_handler(message: Message, state: FSMContext):
    if not message.from_user:
        return
    await state.clear()
    await state.set_state(BuyPointsStates.waiting_amount_iqd)
    await state.update_data(method="زين كاش")
    await message.answer(
        _build_method_request_text("شراء عبر زين كاش"),
        parse_mode="HTML",
        reply_markup=_menu_for(message),
    )


@router.message(F.text.in_(BUY_MASTER_TEXTS))
async def buy_master_handler(message: Message, state: FSMContext):
    if not message.from_user:
        return
    await state.clear()
    await state.set_state(BuyPointsStates.waiting_amount_iqd)
    await state.update_data(method="ماستر كارد")
    await message.answer(
        _build_method_request_text("شراء عبر ماستر كارد"),
        parse_mode="HTML",
        reply_markup=_menu_for(message),
    )


@router.message(BuyPointsStates.waiting_amount_iqd, F.text)
async def amount_iqd_handler(message: Message, state: FSMContext):
    if not message.from_user:
        return

    text = (message.text or "").strip()
    if _is_cancel_text(text):
        await state.clear()
        await message.answer(
            "✅ تم إلغاء عملية شراء النقاط.",
            reply_markup=_menu_for(message),
        )
        return

    amount_iqd = _to_int(text)
    if amount_iqd <= 0:
        await message.answer("❌ أرسل مبلغاً صحيحاً بالدينار العراقي.")
        return

    data = await state.get_data()
    method = str(data.get("method") or "").strip()
    if not method:
        await state.clear()
        await message.answer("❌ تعذر تحديد طريقة الدفع. أعد المحاولة من جديد.")
        return

    amount_usd, points = await _calc_points_from_iqd(amount_iqd)
    if points <= 0:
        await message.answer("❌ تعذر حساب النقاط لهذا المبلغ.")
        return

    try:
        payment_id = await create_payment_order(
            user_id=message.from_user.id,
            provider="manual_admin",
            method=method,
            amount_iqd=amount_iqd,
            amount_usd=amount_usd,
            points=points,
            external_id=None,
        )
    except TypeError:
        payment_id = await create_payment_order(
            user_id=message.from_user.id,
            method=method,
            amount_iqd=amount_iqd,
            amount_usd=amount_usd,
            points=points,
        )
    except Exception:
        payment_id = None

    if not payment_id:
        await state.clear()
        await message.answer("❌ تعذر إنشاء طلب الشراء حالياً. حاول مرة أخرى.")
        return

    await state.clear()

    await message.answer(
        _build_order_created_text(
            order_id=payment_id,
            method=method,
            amount_iqd=amount_iqd,
            amount_usd=amount_usd,
            points=points,
        ),
        parse_mode="HTML",
        reply_markup=_menu_for(message),
    )

    try:
        await message.bot.send_message(
            ADMIN_ID,
            _build_admin_payment_notice(
                order_id=payment_id,
                user_id=message.from_user.id,
                full_name=str(message.from_user.full_name or "مستخدم"),
                username=str(message.from_user.username or ""),
                method=method,
                amount_iqd=amount_iqd,
                amount_usd=amount_usd,
                points=points,
                proof_file_id=None,
            ),
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[
                    [
                        InlineKeyboardButton(
                            text="💬 مراسلة المستخدم",
                            url=f"tg://user?id={message.from_user.id}",
                        )
                    ],
                    [
                        InlineKeyboardButton(
                            text="✅ قبول الطلب",
                            callback_data=f"admin:payment:paid:{payment_id}",
                        ),
                        InlineKeyboardButton(
                            text="❌ رفض الطلب",
                            callback_data=f"admin:payment:fail:{payment_id}",
                        ),
                    ],
                ]
            ),
        )
    except Exception:
        pass


@router.message(F.text.in_(UPLOAD_PROOF_TEXTS))
async def upload_proof_start(message: Message, state: FSMContext):
    if not message.from_user:
        return
    await state.clear()
    await state.set_state(BuyPointsStates.waiting_proof_order_id)
    await message.answer(
        _build_proof_request_text(),
        parse_mode="HTML",
        reply_markup=_menu_for(message),
    )


@router.message(BuyPointsStates.waiting_proof_order_id, F.text)
async def upload_proof_order_id(message: Message, state: FSMContext):
    if not message.from_user:
        return

    text = (message.text or "").strip()
    if _is_cancel_text(text):
        await state.clear()
        await message.answer(
            "✅ تم إلغاء رفع الإثبات.",
            reply_markup=_menu_for(message),
        )
        return

    order_id = _to_int(text)
    if order_id <= 0:
        await message.answer("❌ أرسل رقم طلب صحيح.")
        return

    order = await get_payment_order(order_id)
    if not order:
        await message.answer("❌ هذا الطلب غير موجود.")
        return

    if _to_int(order["user_id"]) != int(message.from_user.id):
        await message.answer("❌ هذا الطلب لا يخصك.")
        return

    if str(order["status"]) != "pending":
        await message.answer("❌ هذا الطلب ليس بحالة pending ولا يمكن رفع إثبات له الآن.")
        return

    await state.update_data(proof_order_id=order_id)
    await state.set_state(BuyPointsStates.waiting_proof_file)

    await message.answer(
        _build_proof_wait_text(order_id),
        parse_mode="HTML",
        reply_markup=_menu_for(message),
    )


@router.message(BuyPointsStates.waiting_proof_file, F.photo | F.document)
async def upload_proof_file(message: Message, state: FSMContext):
    if not message.from_user:
        return

    data = await state.get_data()
    order_id = _to_int(data.get("proof_order_id"))
    if order_id <= 0:
        await state.clear()
        await message.answer("❌ تعذر تحديد الطلب. أعد المحاولة.")
        return

    file_id = None
    if message.photo:
        file_id = message.photo[-1].file_id
    elif message.document:
        file_id = message.document.file_id

    if not file_id:
        await message.answer("❌ أرسل صورة أو ملف صالح.")
        return

    duplicated = await is_duplicate_payment_proof(file_id)
    if duplicated:
        await message.answer("❌ هذا الإثبات مرفوع مسبقاً على طلب آخر.")
        return

    try:
        ok = await set_payment_proof_file(order_id, file_id)
    except Exception:
        ok = False

    if ok is False:
        await message.answer("❌ تعذر حفظ الإثبات. حاول مرة أخرى.")
        return

    order = await get_payment_order(order_id)

    await state.clear()

    await message.answer(
        _build_proof_done_text(order_id),
        parse_mode="HTML",
        reply_markup=_menu_for(message),
    )

    try:
        await message.bot.send_message(
            ADMIN_ID,
            _build_admin_payment_notice(
                order_id=order_id,
                user_id=message.from_user.id,
                full_name=str(message.from_user.full_name or "مستخدم"),
                username=str(message.from_user.username or ""),
                method=str(order["method"] or "غير محدد") if order else "غير محدد",
                amount_iqd=_to_int(order["amount_iqd"]) if order else 0,
                amount_usd=_to_float(order["amount_usd"]) if order else 0.0,
                points=_to_int(order["points"]) if order else 0,
                proof_file_id=file_id,
            ),
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[
                    [
                        InlineKeyboardButton(
                            text="💬 مراسلة المستخدم",
                            url=f"tg://user?id={message.from_user.id}",
                        )
                    ],
                    [
                        InlineKeyboardButton(
                            text="✅ قبول الطلب",
                            callback_data=f"admin:payment:paid:{order_id}",
                        ),
                        InlineKeyboardButton(
                            text="❌ رفض الطلب",
                            callback_data=f"admin:payment:fail:{order_id}",
                        ),
                    ],
                ]
            ),
        )
    except Exception:
        pass


@router.message(BuyPointsStates.waiting_proof_file, F.text)
async def upload_proof_text_fallback(message: Message, state: FSMContext):
    text = (message.text or "").strip()
    if _is_cancel_text(text):
        await state.clear()
        await message.answer(
            "✅ تم إلغاء رفع الإثبات.",
            reply_markup=_menu_for(message),
        )
        return

    await message.answer("❌ أرسل الإثبات كصورة أو ملف فقط.")


@router.message(F.text.in_(MY_ORDERS_TEXTS))
async def my_orders_handler(message: Message):
    if not message.from_user:
        return

    rows = await _fetch_my_orders(message.from_user.id)
    await message.answer(
        _build_orders_text(rows),
        parse_mode="HTML",
        reply_markup=_menu_for(message),
    )


@router.message(F.text.in_(GUIDE_TEXTS))
async def guide_handler(message: Message):
    await message.answer(
        _build_guide_text(),
        parse_mode="HTML",
        reply_markup=_menu_for(message),
    )


@router.message(F.text.in_(PRICES_TEXTS))
async def prices_handler(message: Message):
    points_per_usd = await _points_per_usd()
    iqd_per_usd = await _iqd_per_usd()

    await message.answer(
        _build_prices_text(points_per_usd, iqd_per_usd),
        parse_mode="HTML",
        reply_markup=_menu_for(message),
    )