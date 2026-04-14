from __future__ import annotations

from html import escape

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from app.keyboards import main_menu
from app.services.db import (
    approve_kyc_request,
    create_kyc_request,
    get_kyc_request_by_id,
    get_latest_kyc_request,
    get_user,
    get_user_kyc_status,
    is_user_verified,
    reject_kyc_request,
)

router = Router()

ADMIN_ID = 6801424999

KYC_MENU_TEXTS = {
    "🪪 التوثيق",
    "🪪 توثيق الحساب",
    "التوثيق",
    "✅ ابدأ التوثيق",
    "/kyc",
    "/verify",
}
KYC_STATUS_TEXTS = {
    "📄 حالة التوثيق",
    "حالة التوثيق",
}
KYC_INFO_TEXTS = {
    "📘 تعليمات التوثيق",
    "تعليمات التوثيق",
}
BACK_TEXTS = {"⬅️ رجوع", "⬅️ رجوع للقائمة الرئيسية", "رجوع"}
CANCEL_TEXTS = {"إلغاء", "الغاء", "❌ إلغاء", "❌ إلغاء العملية", "/cancel"}

DOC_TYPES = {
    "national_id": "البطاقة الوطنية",
    "civil_id": "هوية الأحوال",
    "passport": "جواز السفر",
    "driving_license": "رخصة القيادة",
}


class KycStates(StatesGroup):
    waiting_full_name = State()
    waiting_phone = State()
    waiting_document_type = State()
    waiting_document_number = State()
    waiting_document_photo = State()
    waiting_selfie_photo = State()

    waiting_admin_reject_reason = State()
    waiting_admin_resubmit_reason = State()


def _to_int(value, default: int = 0) -> int:
    try:
        return int(value or 0)
    except Exception:
        return default


def _safe(value: object, default: str = "غير محدد") -> str:
    text = str(value or "").strip()
    return escape(text) if text else default


def _status_label(status: str | None) -> str:
    mapping = {
        "pending": "⏳ قيد المراجعة",
        "approved": "✅ مقبول",
        "rejected": "❌ مرفوض",
        "needs_resubmission": "🔁 يحتاج إعادة رفع",
        "none": "ℹ️ لا يوجد طلب",
    }
    return mapping.get(str(status or "").strip(), "غير معروف")


def _mask_document_number(value: str | None) -> str:
    text = str(value or "").strip()
    if len(text) <= 4:
        return text or "غير محدد"
    return f"{text[:2]}***{text[-2:]}"


def _pick_request_value(req, *keys: str, default: str = "") -> str:
    if not req:
        return default
    for key in keys:
        try:
            if key in req.keys():
                value = str(req[key] or "").strip()
                if value:
                    return value
        except Exception:
            continue
    return default


def _kyc_home_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="✅ ابدأ التوثيق", callback_data="kyc:start")],
            [
                InlineKeyboardButton(text="📄 حالة التوثيق", callback_data="kyc:status"),
                InlineKeyboardButton(text="📘 التعليمات", callback_data="kyc:info"),
            ],
        ]
    )


def _kyc_cancel_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="❌ إلغاء", callback_data="kyc:cancel")],
        ]
    )


def _document_types_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🪪 البطاقة الوطنية", callback_data="kyc:doctype:national_id")],
            [InlineKeyboardButton(text="📘 هوية الأحوال", callback_data="kyc:doctype:civil_id")],
            [InlineKeyboardButton(text="🛂 جواز السفر", callback_data="kyc:doctype:passport")],
            [InlineKeyboardButton(text="🚘 رخصة القيادة", callback_data="kyc:doctype:driving_license")],
            [InlineKeyboardButton(text="❌ إلغاء", callback_data="kyc:cancel")],
        ]
    )


def _kyc_review_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="✅ تأكيد الإرسال", callback_data="kyc:submit")],
            [InlineKeyboardButton(text="❌ إلغاء", callback_data="kyc:cancel")],
        ]
    )


def _kyc_admin_kb(request_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="✅ قبول", callback_data=f"kycadmin:approve:{request_id}"),
                InlineKeyboardButton(text="❌ رفض", callback_data=f"kycadmin:reject:{request_id}"),
            ],
            [
                InlineKeyboardButton(text="🔁 إعادة رفع", callback_data=f"kycadmin:resubmit:{request_id}"),
            ],
            [
                InlineKeyboardButton(text="⬅️ رجوع", callback_data="admin:kyc"),
            ],
        ]
    )


async def _send_kyc_home(message: Message) -> None:
    verified = await is_user_verified(message.from_user.id)
    status = await get_user_kyc_status(message.from_user.id)

    if verified:
        status_text = "✅ حسابك موثّق بالفعل."
    elif status == "pending":
        status_text = "⏳ عندك طلب توثيق قيد المراجعة."
    elif status == "rejected":
        status_text = "❌ آخر طلب تم رفضه. تقدر تعيد التقديم."
    elif status == "needs_resubmission":
        status_text = "🔁 آخر طلب يحتاج إعادة رفع بيانات أو صور أوضح."
    elif status == "approved":
        status_text = "✅ تم قبول التوثيق."
    else:
        status_text = "ℹ️ لا يوجد طلب توثيق حالي."

    text = (
        "🪪 <b>مركز توثيق الحساب</b>\n\n"
        "وثّق حسابك لرفع الموثوقية، تسهيل المراجعة، وتفعيل بعض المزايا المتقدمة داخل البوت.\n\n"
        f"{status_text}\n\n"
        "اختر الإجراء المناسب من الأزرار أدناه."
    )
    await message.answer(text, reply_markup=_kyc_home_kb())


async def _send_kyc_info(message: Message) -> None:
    text = (
        "📘 <b>تعليمات التوثيق</b>\n\n"
        "1) أرسل اسمك الكامل الحقيقي كما يظهر في المستمسك.\n"
        "2) أرسل رقم هاتف صحيح وفعال.\n"
        "3) اختر نوع المستمسك الصحيح.\n"
        "4) أرسل صورة واضحة للمستمسك، بدون قص أو تشويش.\n"
        "5) أرسل صورة سيلفي واضحة للتحقق.\n\n"
        "ملاحظات مهمة:\n"
        "- أي بيانات غير واضحة قد تؤدي إلى رفض الطلب.\n"
        "- إذا كان عندك طلب قيد المراجعة، ما تقدر ترسل طلب جديد.\n"
        "- راح يصلك إشعار عند القبول أو الرفض أو طلب إعادة الرفع."
    )
    await message.answer(text, reply_markup=_kyc_home_kb())


async def _show_kyc_status(target: Message | CallbackQuery) -> None:
    user_id = target.from_user.id
    verified = await is_user_verified(user_id)
    req = await get_latest_kyc_request(user_id)

    if verified:
        text = (
            "✅ <b>حالة التوثيق</b>\n\n"
            "حسابك موثّق بالكامل."
        )
    elif not req:
        text = (
            "ℹ️ <b>حالة التوثيق</b>\n\n"
            "لا يوجد لديك طلب توثيق حالي."
        )
    else:
        admin_note = _pick_request_value(req, "admin_note")
        document_type = _pick_request_value(req, "document_type", "doc_type", default="غير محدد")
        document_number = _pick_request_value(req, "document_number", "doc_number", default="غير محدد")

        text = (
            "📄 <b>آخر طلب توثيق</b>\n\n"
            f"الحالة: {_status_label(req['status'])}\n"
            f"الاسم الكامل: {_safe(_pick_request_value(req, 'full_name'))}\n"
            f"رقم الهاتف: {_safe(_pick_request_value(req, 'phone'))}\n"
            f"نوع المستمسك: {_safe(document_type)}\n"
            f"رقم المستمسك: {_safe(_mask_document_number(document_number))}\n"
        )
        if admin_note:
            text += f"ملاحظة الإدارة: {_safe(admin_note)}\n"

    if isinstance(target, CallbackQuery):
        await target.message.answer(text, reply_markup=_kyc_home_kb())
        await target.answer()
    else:
        await target.answer(text, reply_markup=_kyc_home_kb())


async def _send_admin_kyc_request(message: Message, request_id: int, data: dict) -> None:
    user = await get_user(message.from_user.id)

    username = "لا يوجد"
    telegram_name = message.from_user.full_name

    if user:
        try:
            if "username" in user.keys() and user["username"]:
                username = f"@{user['username']}"
            if "full_name" in user.keys() and user["full_name"]:
                telegram_name = user["full_name"]
        except Exception:
            pass

    admin_text = (
        "🪪 <b>طلب توثيق جديد</b>\n\n"
        f"رقم الطلب: <code>{request_id}</code>\n"
        f"الاسم داخل تيليجرام: {_safe(telegram_name)}\n"
        f"المعرف الرقمي: <code>{message.from_user.id}</code>\n"
        f"اليوزر: {_safe(username)}\n\n"
        f"الاسم الكامل: {_safe(data.get('full_name'))}\n"
        f"الهاتف: {_safe(data.get('phone'))}\n"
        f"نوع المستمسك: {_safe(data.get('document_type'))}\n"
        f"رقم المستمسك: {_safe(data.get('document_number'))}"
    )

    try:
        await message.bot.send_message(
            ADMIN_ID,
            admin_text,
            reply_markup=_kyc_admin_kb(request_id),
        )

        if data.get("document_file_id"):
            await message.bot.send_photo(
                ADMIN_ID,
                data["document_file_id"],
                caption=f"📎 صورة المستمسك | طلب #{request_id}",
            )

        if data.get("selfie_file_id"):
            await message.bot.send_photo(
                ADMIN_ID,
                data["selfie_file_id"],
                caption=f"📸 صورة السيلفي | طلب #{request_id}",
            )
    except Exception:
        pass


async def _send_review_summary(message: Message, state: FSMContext) -> None:
    data = await state.get_data()
    text = (
        "📋 <b>مراجعة طلب التوثيق</b>\n\n"
        f"الاسم الكامل: {_safe(data.get('full_name'))}\n"
        f"رقم الهاتف: {_safe(data.get('phone'))}\n"
        f"نوع المستمسك: {_safe(data.get('document_type'))}\n"
        f"رقم المستمسك: {_safe(data.get('document_number'))}\n\n"
        "إذا كانت البيانات صحيحة اضغط <b>تأكيد الإرسال</b>."
    )
    await message.answer(text, reply_markup=_kyc_review_kb())


async def _finish_admin_action(
    *,
    message: Message,
    state: FSMContext,
    request_id: int,
    action: str,
    reason: str,
) -> None:
    req = await get_kyc_request_by_id(request_id)
    if not req:
        await message.answer("❌ طلب التوثيق غير موجود.")
        await state.clear()
        return

    if action == "reject":
        ok, msg = await reject_kyc_request(
            request_id=request_id,
            admin_id=message.from_user.id,
            admin_note=reason,
            status="rejected",
        )
        user_notice = (
            f"❌ تم رفض طلب التوثيق.\n"
            f"السبب: {_safe(reason)}\n\n"
            "يرجى إعادة التقديم ببيانات أو صور أوضح."
        )
    else:
        ok, msg = await reject_kyc_request(
            request_id=request_id,
            admin_id=message.from_user.id,
            admin_note=f"إعادة رفع مطلوبة: {reason}",
            status="needs_resubmission",
        )
        user_notice = (
            f"🔁 طلب التوثيق يحتاج إعادة رفع.\n"
            f"السبب: {_safe(reason)}\n\n"
            "يرجى إعادة التقديم ببيانات أو صور أوضح."
        )

    if not ok:
        await message.answer(f"❌ {msg}")
        await state.clear()
        return

    try:
        await message.bot.send_message(
            _to_int(req["user_id"]),
            user_notice,
        )
    except Exception:
        pass

    await message.answer(f"✅ {msg}")
    await state.clear()


@router.message(Command("kyc"))
@router.message(Command("verify"))
async def kyc_command(message: Message, state: FSMContext) -> None:
    await state.clear()
    await _send_kyc_home(message)


@router.message(Command("cancel"))
async def kyc_cancel_command(message: Message, state: FSMContext) -> None:
    current = await state.get_state()
    if current:
        await state.clear()
        await message.answer("تم إلغاء العملية.", reply_markup=main_menu(message.from_user.id))


@router.message(F.text.in_(KYC_MENU_TEXTS))
async def kyc_menu_entry(message: Message, state: FSMContext) -> None:
    await state.clear()
    await _send_kyc_home(message)


@router.message(F.text.in_(KYC_STATUS_TEXTS))
async def kyc_status_text_entry(message: Message, state: FSMContext) -> None:
    await state.clear()
    await _show_kyc_status(message)


@router.message(F.text.in_(KYC_INFO_TEXTS))
async def kyc_info_text_entry(message: Message, state: FSMContext) -> None:
    await state.clear()
    await _send_kyc_info(message)


@router.callback_query(F.data == "kyc:info")
async def kyc_info_callback(callback: CallbackQuery) -> None:
    await _send_kyc_info(callback.message)
    await callback.answer()


@router.callback_query(F.data == "kyc:status")
async def kyc_status_callback(callback: CallbackQuery) -> None:
    await _show_kyc_status(callback)


@router.callback_query(F.data == "kyc:cancel")
async def kyc_cancel_callback(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await callback.message.answer("تم إلغاء عملية التوثيق.", reply_markup=main_menu(callback.from_user.id))
    await callback.answer()


@router.message(F.text.in_(CANCEL_TEXTS))
async def cancel_kyc_by_text(message: Message, state: FSMContext) -> None:
    current = await state.get_state()
    if current:
        await state.clear()
        await message.answer("تم إلغاء عملية التوثيق.", reply_markup=main_menu(message.from_user.id))


@router.callback_query(F.data == "kyc:start")
async def kyc_start_callback(callback: CallbackQuery, state: FSMContext) -> None:
    user_id = callback.from_user.id

    if await is_user_verified(user_id):
        await callback.message.answer("✅ حسابك موثّق بالفعل.", reply_markup=_kyc_home_kb())
        await callback.answer()
        return

    status = await get_user_kyc_status(user_id)
    if status == "pending":
        await callback.message.answer("⏳ لديك طلب توثيق قيد المراجعة بالفعل.", reply_markup=_kyc_home_kb())
        await callback.answer()
        return

    await state.clear()
    await state.set_state(KycStates.waiting_full_name)
    await callback.message.answer(
        "أرسل <b>الاسم الكامل</b> كما يظهر في المستمسك الرسمي.",
        reply_markup=_kyc_cancel_kb(),
    )
    await callback.answer()


@router.message(KycStates.waiting_full_name, F.text)
async def kyc_full_name_step(message: Message, state: FSMContext) -> None:
    full_name = str(message.text or "").strip()
    if len(full_name) < 4:
        await message.answer("الاسم قصير جدًا. أرسل الاسم الكامل الحقيقي.")
        return

    await state.update_data(full_name=full_name)
    await state.set_state(KycStates.waiting_phone)
    await message.answer("أرسل <b>رقم الهاتف</b> المرتبط بك.")


@router.message(KycStates.waiting_phone, F.text)
async def kyc_phone_step(message: Message, state: FSMContext) -> None:
    phone = str(message.text or "").strip()
    if len(phone) < 7:
        await message.answer("رقم الهاتف غير صالح. أرسله بشكل صحيح.")
        return

    await state.update_data(phone=phone)
    await state.set_state(KycStates.waiting_document_type)
    await message.answer(
        "اختر <b>نوع المستمسك</b> من القائمة التالية:",
        reply_markup=_document_types_kb(),
    )


@router.callback_query(KycStates.waiting_document_type, F.data.startswith("kyc:doctype:"))
async def kyc_document_type_step(callback: CallbackQuery, state: FSMContext) -> None:
    key = callback.data.split(":")[-1]
    document_type = DOC_TYPES.get(key)
    if not document_type:
        await callback.answer("نوع مستمسك غير صالح.", show_alert=True)
        return

    await state.update_data(document_type=document_type, document_type_key=key)
    await state.set_state(KycStates.waiting_document_number)
    await callback.message.answer("أرسل <b>رقم المستمسك</b>.")
    await callback.answer()


@router.message(KycStates.waiting_document_number, F.text)
async def kyc_document_number_step(message: Message, state: FSMContext) -> None:
    document_number = str(message.text or "").strip()
    if len(document_number) < 3:
        await message.answer("رقم المستمسك غير صالح.")
        return

    await state.update_data(document_number=document_number)
    await state.set_state(KycStates.waiting_document_photo)
    await message.answer(
        "الآن أرسل <b>صورة المستمسك</b> بوضوح.\n"
        "يجب أن تكون جميع البيانات ظاهرة والصورة غير مقصوصة."
    )


@router.message(KycStates.waiting_document_photo, F.photo)
async def kyc_document_photo_step(message: Message, state: FSMContext) -> None:
    file_id = message.photo[-1].file_id
    await state.update_data(document_file_id=file_id)
    await state.set_state(KycStates.waiting_selfie_photo)
    await message.answer(
        "ممتاز.\n"
        "الآن أرسل <b>صورة سيلفي</b> واضحة وأنت حامل المستمسك أو صورة تحقق واضحة."
    )


@router.message(KycStates.waiting_document_photo)
async def kyc_document_photo_invalid(message: Message) -> None:
    await message.answer("أرسل صورة المستمسك كـ <b>صورة</b> فقط.")


@router.message(KycStates.waiting_selfie_photo, F.photo)
async def kyc_selfie_photo_step(message: Message, state: FSMContext) -> None:
    selfie_file_id = message.photo[-1].file_id
    await state.update_data(selfie_file_id=selfie_file_id)
    await _send_review_summary(message, state)


@router.message(KycStates.waiting_selfie_photo)
async def kyc_selfie_photo_invalid(message: Message) -> None:
    await message.answer("أرسل صورة السيلفي كـ <b>صورة</b> فقط.")


@router.callback_query(F.data == "kyc:submit")
async def kyc_submit_callback(callback: CallbackQuery, state: FSMContext) -> None:
    data = await state.get_data()

    ok, msg, request_id = await create_kyc_request(
        user_id=callback.from_user.id,
        full_name=str(data.get("full_name", "")).strip(),
        phone=str(data.get("phone", "")).strip(),
        document_type=str(data.get("document_type", "")).strip(),
        document_number=str(data.get("document_number", "")).strip(),
        document_file_id=str(data.get("document_file_id", "")).strip(),
        selfie_file_id=str(data.get("selfie_file_id", "")).strip(),
    )

    if not ok:
        await callback.message.answer(msg, reply_markup=main_menu(callback.from_user.id))
        await state.clear()
        await callback.answer()
        return

    await _send_admin_kyc_request(callback.message, _to_int(request_id), data)

    await callback.message.answer(
        "✅ تم إرسال طلب التوثيق بنجاح.\n"
        "سيتم مراجعته من الإدارة، وسيصلك إشعار عند قبول الطلب أو رفضه.",
        reply_markup=main_menu(callback.from_user.id),
    )
    await state.clear()
    await callback.answer("تم إرسال الطلب")


@router.callback_query(F.data.startswith("kycadmin:approve:"))
async def kyc_admin_approve(callback: CallbackQuery, state: FSMContext) -> None:
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("غير مصرح لك.", show_alert=True)
        return

    await state.clear()

    try:
        request_id = int(callback.data.split(":")[2])
    except Exception:
        await callback.answer("طلب غير صالح.", show_alert=True)
        return

    ok, msg = await approve_kyc_request(request_id, callback.from_user.id, "تم قبول التوثيق")
    if not ok:
        await callback.answer(msg, show_alert=True)
        return

    req = await get_kyc_request_by_id(request_id)
    if req:
        try:
            await callback.bot.send_message(
                _to_int(req["user_id"]),
                "✅ تم قبول طلب التوثيق الخاص بك بنجاح.\nحسابك الآن موثّق.",
            )
        except Exception:
            pass

    try:
        await callback.message.edit_reply_markup(reply_markup=None)
    except Exception:
        pass

    await callback.message.answer(f"✅ {msg}")
    await callback.answer("تم القبول")


@router.callback_query(F.data.startswith("kycadmin:reject:"))
async def kyc_admin_reject_start(callback: CallbackQuery, state: FSMContext) -> None:
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("غير مصرح لك.", show_alert=True)
        return

    try:
        request_id = int(callback.data.split(":")[2])
    except Exception:
        await callback.answer("طلب غير صالح.", show_alert=True)
        return

    await state.clear()
    await state.set_state(KycStates.waiting_admin_reject_reason)
    await state.update_data(admin_request_id=request_id)

    await callback.message.answer(
        "أرسل <b>سبب الرفض</b> الذي سيصل للمستخدم.\n"
        "مثال: الصورة غير واضحة أو البيانات غير مطابقة."
    )
    await callback.answer()


@router.message(KycStates.waiting_admin_reject_reason, F.text)
async def kyc_admin_reject_finish(message: Message, state: FSMContext) -> None:
    if message.from_user.id != ADMIN_ID:
        return

    data = await state.get_data()
    request_id = _to_int(data.get("admin_request_id"))
    reason = str(message.text or "").strip()

    if len(reason) < 3:
        await message.answer("سبب الرفض قصير جدًا.")
        return

    await _finish_admin_action(
        message=message,
        state=state,
        request_id=request_id,
        action="reject",
        reason=reason,
    )


@router.callback_query(F.data.startswith("kycadmin:resubmit:"))
async def kyc_admin_resubmit_start(callback: CallbackQuery, state: FSMContext) -> None:
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("غير مصرح لك.", show_alert=True)
        return

    try:
        request_id = int(callback.data.split(":")[2])
    except Exception:
        await callback.answer("طلب غير صالح.", show_alert=True)
        return

    await state.clear()
    await state.set_state(KycStates.waiting_admin_resubmit_reason)
    await state.update_data(admin_request_id=request_id)

    await callback.message.answer(
        "أرسل <b>سبب طلب إعادة الرفع</b>.\n"
        "مثال: نحتاج صورة أوضح للمستمسك أو سيلفي أوضح."
    )
    await callback.answer()


@router.message(KycStates.waiting_admin_resubmit_reason, F.text)
async def kyc_admin_resubmit_finish(message: Message, state: FSMContext) -> None:
    if message.from_user.id != ADMIN_ID:
        return

    data = await state.get_data()
    request_id = _to_int(data.get("admin_request_id"))
    reason = str(message.text or "").strip()

    if len(reason) < 3:
        await message.answer("السبب قصير جدًا.")
        return

    await _finish_admin_action(
        message=message,
        state=state,
        request_id=request_id,
        action="resubmit",
        reason=reason,
    )


@router.message(F.text.in_(BACK_TEXTS))
async def kyc_back_to_main(message: Message, state: FSMContext) -> None:
    current = await state.get_state()
    if current:
        await state.clear()
        await message.answer("رجعناك للقائمة الرئيسية.", reply_markup=main_menu(message.from_user.id))