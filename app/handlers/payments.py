from __future__ import annotations

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)

from app.keyboards import payments_menu
from app.services.db import (
    create_payment_order,
    get_user,
    is_duplicate_payment_proof,
    set_payment_proof_file,
)

router = Router()

ADMIN_ID = 6801424999
POINTS_PER_1000_IQD = 4000


# =========================
# الحالات
# =========================
class PaymentStates(StatesGroup):
    waiting_amount = State()
    waiting_proof = State()


# =========================
# أدوات مساعدة
# =========================
def _to_int(value, default: int = 0) -> int:
    try:
        return int(value or 0)
    except Exception:
        return default


def _fmt(value: int) -> str:
    return f"{_to_int(value):,}"


def _calc_points(amount_iqd: int) -> int:
    return (amount_iqd // 1000) * POINTS_PER_1000_IQD


def _cancel_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="❌ إلغاء", callback_data="payment:cancel")]
        ]
    )


def _admin_kb(order_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="✅ تأكيد",
                    callback_data=f"admin:payment_approve:{order_id}",
                ),
                InlineKeyboardButton(
                    text="❌ رفض",
                    callback_data=f"admin:payment_reject:{order_id}",
                ),
            ]
        ]
    )


def _method_label(text: str) -> str:
    value = str(text or "").strip()
    if value == "💳 زين كاش":
        return "زين كاش"
    if value == "💳 ماستر كارد":
        return "ماستر كارد"
    return value or "غير محدد"


# =========================
# دخول القسم
# =========================
@router.message(F.text == "💰 شراء النقاط")
async def open_payments(message: Message, state: FSMContext):
    if not message.from_user:
        return

    user = await get_user(message.from_user.id)
    if not user:
        await message.answer("❌ اكتب /start أولاً")
        return

    await state.clear()

    await message.answer(
        "💰 <b>شراء النقاط</b>\n\n"
        "مرحباً بك في قسم شحن النقاط اليدوي.\n\n"
        "💡 <b>سعر التحويل الحالي:</b>\n"
        f"كل <b>1000 د.ع</b> = <b>{_fmt(POINTS_PER_1000_IQD)}</b> نقطة\n\n"
        "اختر الآن وسيلة الدفع المناسبة:",
        parse_mode="HTML",
        reply_markup=payments_menu(),
    )


# =========================
# اختيار وسيلة الدفع
# =========================
@router.message(F.text.in_(["💳 زين كاش", "💳 ماستر كارد"]))
async def choose_method(message: Message, state: FSMContext):
    if not message.from_user:
        return

    user = await get_user(message.from_user.id)
    if not user:
        await message.answer("❌ اكتب /start أولاً")
        return

    method = _method_label(message.text)

    await state.clear()
    await state.set_state(PaymentStates.waiting_amount)
    await state.update_data(method=method)

    await message.answer(
        "💵 <b>أرسل مبلغ الشحن بالدينار العراقي</b>\n\n"
        "أمثلة:\n"
        "<code>5000</code>\n"
        "<code>10000</code>\n"
        "<code>25000</code>\n\n"
        "📌 الشروط:\n"
        "• أقل مبلغ للشحن هو <b>1000 د.ع</b>\n"
        "• يجب أن يكون المبلغ من مضاعفات <b>1000</b>\n"
        f"• كل <b>1000 د.ع</b> = <b>{_fmt(POINTS_PER_1000_IQD)}</b> نقطة",
        parse_mode="HTML",
        reply_markup=_cancel_kb(),
    )


# =========================
# إلغاء العملية
# =========================
@router.callback_query(F.data == "payment:cancel")
async def cancel_payment_process(callback: CallbackQuery, state: FSMContext):
    await state.clear()

    try:
        await callback.answer("تم إلغاء العملية", show_alert=False)
    except Exception:
        pass

    try:
        await callback.message.edit_text("❌ تم إلغاء عملية شراء النقاط.")
    except Exception:
        await callback.message.answer("❌ تم إلغاء عملية شراء النقاط.")


@router.callback_query(F.data == "payment:done")
async def payment_done_noop(callback: CallbackQuery):
    await callback.answer("تم تنفيذ الإجراء مسبقاً", show_alert=False)


# =========================
# إدخال المبلغ
# =========================
@router.message(PaymentStates.waiting_amount)
async def process_amount(message: Message, state: FSMContext):
    if not message.from_user:
        return

    text = (message.text or "").strip().replace(",", "").replace(" ", "")

    try:
        amount = int(text)
    except Exception:
        await message.answer("❌ أرسل رقم صحيح فقط، مثال: <code>5000</code>", parse_mode="HTML")
        return

    if amount < 1000:
        await message.answer("❌ أقل مبلغ للشحن هو <b>1000 د.ع</b>", parse_mode="HTML")
        return

    if amount % 1000 != 0:
        await message.answer("❌ يجب أن يكون المبلغ من مضاعفات <b>1000 د.ع</b>", parse_mode="HTML")
        return

    points = _calc_points(amount)
    if points <= 0:
        await message.answer("❌ تعذر حساب النقاط، أعد إدخال مبلغ صحيح.")
        return

    data = await state.get_data()
    method = str(data.get("method") or "غير محدد")

    order_id = await create_payment_order(
        user_id=message.from_user.id,
        method=method,
        amount_money=amount,
        points=points,
    )

    await state.set_state(PaymentStates.waiting_proof)
    await state.update_data(
        order_id=order_id,
        amount=amount,
        points=points,
        method=method,
    )

    await message.answer(
        "✅ <b>تم إنشاء طلب الشحن بنجاح</b>\n\n"
        f"🧾 رقم الطلب: <code>#{order_id}</code>\n"
        f"💳 الوسيلة: <b>{method}</b>\n"
        f"💵 المبلغ: <b>{_fmt(amount)}</b> د.ع\n"
        f"🎯 النقاط بعد التأكيد: <b>{_fmt(points)}</b> نقطة\n\n"
        "📷 الآن أرسل <b>صورة إثبات الدفع</b> بوضوح.\n"
        "⚠️ سيتم مراجعة الطلب يدويًا من قبل الإدارة.",
        parse_mode="HTML",
        reply_markup=_cancel_kb(),
    )

    try:
        await message.bot.send_message(
            ADMIN_ID,
            "📥 <b>طلب شحن جديد</b>\n\n"
            f"🧾 الطلب: <code>#{order_id}</code>\n"
            f"👤 المستخدم: <code>{message.from_user.id}</code>\n"
            f"💳 الطريقة: <b>{method}</b>\n"
            f"💵 المبلغ: <b>{_fmt(amount)}</b> د.ع\n"
            f"🎯 النقاط: <b>{_fmt(points)}</b> نقطة\n\n"
            "بانتظار إثبات الدفع من المستخدم.",
            parse_mode="HTML",
            reply_markup=_admin_kb(order_id),
        )
    except Exception:
        pass


# =========================
# رفع الإثبات
# =========================
@router.message(PaymentStates.waiting_proof, F.photo)
async def upload_proof(message: Message, state: FSMContext):
    if not message.from_user:
        return

    data = await state.get_data()
    order_id = _to_int(data.get("order_id"))
    amount = _to_int(data.get("amount"))
    points = _to_int(data.get("points"))
    method = str(data.get("method") or "غير محدد")

    if not order_id:
        await state.clear()
        await message.answer("❌ حدث خطأ في الطلب، أعد المحاولة من جديد.")
        return

    file_id = message.photo[-1].file_id

    if await is_duplicate_payment_proof(file_id):
        await message.answer("⚠️ هذا الإثبات مستخدم سابقاً، أرسل إثباتاً آخر.")
        return

    await set_payment_proof_file(order_id, file_id)
    await state.clear()

    await message.answer(
        "✅ <b>تم رفع الإثبات بنجاح</b>\n\n"
        f"🧾 رقم الطلب: <code>#{order_id}</code>\n"
        "⏳ طلبك الآن قيد المراجعة من الإدارة.\n"
        "سيصلك إشعار فور قبول الطلب أو رفضه.",
        parse_mode="HTML",
    )

    try:
        await message.bot.send_photo(
            ADMIN_ID,
            photo=file_id,
            caption=(
                "📷 <b>إثبات دفع جديد</b>\n\n"
                f"🧾 الطلب: <code>#{order_id}</code>\n"
                f"👤 المستخدم: <code>{message.from_user.id}</code>\n"
                f"💳 الطريقة: <b>{method}</b>\n"
                f"💵 المبلغ: <b>{_fmt(amount)}</b> د.ع\n"
                f"🎯 النقاط: <b>{_fmt(points)}</b> نقطة"
            ),
            parse_mode="HTML",
            reply_markup=_admin_kb(order_id),
        )
    except Exception:
        pass


@router.message(PaymentStates.waiting_proof)
async def wrong_proof(message: Message):
    await message.answer("❌ أرسل صورة إثبات الدفع فقط.")