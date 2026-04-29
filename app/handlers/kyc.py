from __future__ import annotations

from html import escape
from typing import Any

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
    get_user_kyc_status,
    is_user_verified,
    reject_kyc_request,
)

router = Router()
ADMIN_ID = 6801424999

KYC_MENU_TEXTS = {"🪪 التوثيق", "🪪 توثيق الحساب", "✅ ابدأ التوثيق", "التوثيق"}
KYC_STATUS_TEXTS = {"📄 حالة التوثيق", "حالة التوثيق"}
KYC_INFO_TEXTS = {"📘 تعليمات التوثيق", "تعليمات التوثيق"}
BACK_TEXTS = {"⬅️ رجوع", "⬅️ رجوع للقائمة الرئيسية", "رجوع"}
CANCEL_TEXTS = {"إلغاء", "الغاء", "❌ إلغاء", "❌ إلغاء العملية", "/cancel"}

DOC_TYPES = {
    "national_id": "البطاقة الوطنية",
    "civil_id": "هوية الأحوال المدنية",
    "passport": "جواز السفر",
    "driving_license": "رخصة القيادة",
}


class KycStates(StatesGroup):
    full_name = State()
    phone = State()
    doc_type = State()
    doc_number = State()
    doc_photo = State()
    selfie = State()
    review = State()
    admin_reject_reason = State()
    admin_resubmit_reason = State()


def _to_int(v: Any, default: int = 0) -> int:
    try:
        return int(v or 0)
    except Exception:
        return default


def _safe(v: Any, default: str = "غير محدد") -> str:
    t = str(v or "").strip()
    return escape(t) if t else default


def _is_admin(user_id: int) -> bool:
    return int(user_id) == ADMIN_ID


def _home_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✅ ابدأ التوثيق", callback_data="kyc:start")],
        [
            InlineKeyboardButton(text="📄 حالة التوثيق", callback_data="kyc:status"),
            InlineKeyboardButton(text="📘 تعليمات التوثيق", callback_data="kyc:info"),
        ],
    ])


def _doc_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🪪 البطاقة الوطنية", callback_data="kyc:doc:national_id")],
        [InlineKeyboardButton(text="📘 هوية الأحوال", callback_data="kyc:doc:civil_id")],
        [InlineKeyboardButton(text="🛂 جواز السفر", callback_data="kyc:doc:passport")],
        [InlineKeyboardButton(text="🚘 رخصة القيادة", callback_data="kyc:doc:driving_license")],
        [InlineKeyboardButton(text="❌ إلغاء", callback_data="kyc:cancel")],
    ])


def _review_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✅ إرسال للمالك", callback_data="kyc:submit")],
        [InlineKeyboardButton(text="✏️ تعديل الملف", callback_data="kyc:edit")],
        [InlineKeyboardButton(text="❌ إلغاء", callback_data="kyc:cancel")],
    ])


def _admin_kb(req_id: int, user_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="💬 مراسلة المستخدم", url=f"tg://user?id={user_id}")],
        [
            InlineKeyboardButton(text="✅ قبول التوثيق", callback_data=f"kycadmin:approve:{req_id}"),
            InlineKeyboardButton(text="❌ رفض التوثيق", callback_data=f"kycadmin:reject:{req_id}"),
        ],
        [InlineKeyboardButton(text="🔁 طلب تعديل/إعادة رفع", callback_data=f"kycadmin:resubmit:{req_id}")],
    ])


async def _home(message: Message):
    status = await get_user_kyc_status(message.from_user.id)
    verified = await is_user_verified(message.from_user.id)
    label = "✅ حسابك موثق" if verified else f"الحالة الحالية: {status or 'none'}"
    await message.answer(
        f"🪪 <b>مركز توثيق الحساب</b>\n\n{label}\n\nاختر من الأزرار:",
        reply_markup=_home_kb(),
        parse_mode="HTML",
    )


async def _status(target: Message | CallbackQuery):
    uid = target.from_user.id
    req = await get_latest_kyc_request(uid)
    if not req:
        text = "📄 لا يوجد طلب توثيق حالياً."
    else:
        text = (
            "📄 <b>حالة آخر طلب توثيق</b>\n\n"
            f"الحالة: <b>{_safe(req.get('status'))}</b>\n"
            f"الاسم: {_safe(req.get('full_name'))}\n"
            f"الهاتف: {_safe(req.get('phone'))}\n"
            f"نوع الوثيقة: {_safe(req.get('document_type') or req.get('doc_type'))}\n"
            f"رقم الوثيقة: {_safe(req.get('document_number') or req.get('doc_number'))}\n"
            f"ملاحظة الإدارة: {_safe(req.get('admin_note'), '-')}"
        )
    if isinstance(target, CallbackQuery):
        await target.message.answer(text, reply_markup=_home_kb(), parse_mode="HTML")
        await target.answer()
    else:
        await target.answer(text, reply_markup=_home_kb(), parse_mode="HTML")


async def _info(message: Message):
    await message.answer(
        "📘 <b>تعليمات التوثيق</b>\n\n"
        "1) اكتب اسمك الكامل.\n"
        "2) اكتب رقم الهاتف.\n"
        "3) اختر نوع الوثيقة: بطاقة وطنية / أحوال / جواز / رخصة.\n"
        "4) اكتب رقم الوثيقة.\n"
        "5) أرسل صورة الوثيقة.\n"
        "6) أرسل صورة سيلفي واضحة.\n\n"
        "بعدها يصل الطلب للمالك مع كل معلوماتك وأزرار قبول/رفض/طلب تعديل.",
        reply_markup=_home_kb(),
        parse_mode="HTML",
    )


async def _review(message: Message, state: FSMContext):
    d = await state.get_data()
    await state.set_state(KycStates.review)
    await message.answer(
        "📋 <b>مراجعة ملف التوثيق</b>\n\n"
        f"الاسم: {_safe(d.get('full_name'))}\n"
        f"الهاتف: {_safe(d.get('phone'))}\n"
        f"نوع الوثيقة: {_safe(d.get('document_type'))}\n"
        f"رقم الوثيقة: {_safe(d.get('document_number'))}\n\n"
        "اضغط إرسال للمالك أو تعديل الملف.",
        reply_markup=_review_kb(),
        parse_mode="HTML",
    )


async def _send_admin(bot, user, req_id: int, data: dict):
    username = f"@{user.username}" if user.username else "لا يوجد"
    text = (
        "🪪 <b>طلب توثيق جديد</b>\n\n"
        f"رقم الطلب: <code>{req_id}</code>\n"
        f"اسم تيليجرام: <b>{_safe(user.full_name)}</b>\n"
        f"ID: <code>{user.id}</code>\n"
        f"Username: <b>{_safe(username)}</b>\n\n"
        f"الاسم الكامل: <b>{_safe(data.get('full_name'))}</b>\n"
        f"الهاتف: <b>{_safe(data.get('phone'))}</b>\n"
        f"نوع الوثيقة: <b>{_safe(data.get('document_type'))}</b>\n"
        f"رقم الوثيقة: <b>{_safe(data.get('document_number'))}</b>\n\n"
        "اختر قبول أو رفض أو طلب تعديل."
    )
    await bot.send_message(ADMIN_ID, text, reply_markup=_admin_kb(req_id, user.id), parse_mode="HTML")
    if data.get("document_file_id"):
        await bot.send_photo(ADMIN_ID, data["document_file_id"], caption=f"📎 صورة الوثيقة | طلب #{req_id}")
    if data.get("selfie_file_id"):
        await bot.send_photo(ADMIN_ID, data["selfie_file_id"], caption=f"🤳 صورة السيلفي | طلب #{req_id}")


@router.message(Command("kyc"))
@router.message(Command("verify"))
@router.message(F.text.in_(KYC_MENU_TEXTS))
async def kyc_entry(message: Message, state: FSMContext):
    await state.clear()
    await _home(message)


@router.message(F.text.in_(KYC_STATUS_TEXTS))
async def kyc_status_text(message: Message, state: FSMContext):
    await state.clear()
    await _status(message)


@router.message(F.text.in_(KYC_INFO_TEXTS))
async def kyc_info_text(message: Message, state: FSMContext):
    await state.clear()
    await _info(message)


@router.callback_query(F.data == "kyc:info")
async def kyc_info_cb(callback: CallbackQuery):
    await _info(callback.message)
    await callback.answer()


@router.callback_query(F.data == "kyc:status")
async def kyc_status_cb(callback: CallbackQuery):
    await _status(callback)


@router.callback_query(F.data == "kyc:cancel")
async def kyc_cancel(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    await callback.message.answer("تم إلغاء التوثيق.", reply_markup=main_menu(callback.from_user.id))
    await callback.answer()


@router.callback_query(F.data == "kyc:edit")
async def kyc_edit(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    await state.set_state(KycStates.full_name)
    await callback.message.answer("✏️ اكتب الاسم الكامل من جديد:")
    await callback.answer()


@router.callback_query(F.data == "kyc:start")
async def kyc_start(callback: CallbackQuery, state: FSMContext):
    if await is_user_verified(callback.from_user.id):
        await callback.message.answer("✅ حسابك موثق بالفعل.")
        await callback.answer()
        return
    await state.clear()
    await state.set_state(KycStates.full_name)
    await callback.message.answer("🪪 اكتب اسمك الكامل كما في الوثيقة:")
    await callback.answer()


@router.message(KycStates.full_name, F.text)
async def step_name(message: Message, state: FSMContext):
    await state.update_data(full_name=message.text.strip())
    await state.set_state(KycStates.phone)
    await message.answer("📱 اكتب رقم الهاتف:")


@router.message(KycStates.phone, F.text)
async def step_phone(message: Message, state: FSMContext):
    await state.update_data(phone=message.text.strip())
    await state.set_state(KycStates.doc_type)
    await message.answer("📄 اختر نوع الوثيقة:", reply_markup=_doc_kb())


@router.callback_query(KycStates.doc_type, F.data.startswith("kyc:doc:"))
async def step_doc_type(callback: CallbackQuery, state: FSMContext):
    key = callback.data.split(":")[-1]
    await state.update_data(document_type=DOC_TYPES.get(key, key), document_type_key=key)
    await state.set_state(KycStates.doc_number)
    await callback.message.answer("🔢 اكتب رقم الوثيقة:")
    await callback.answer()


@router.message(KycStates.doc_number, F.text)
async def step_doc_number(message: Message, state: FSMContext):
    await state.update_data(document_number=message.text.strip())
    await state.set_state(KycStates.doc_photo)
    await message.answer("📸 أرسل صورة الوثيقة واضحة:")


@router.message(KycStates.doc_photo, F.photo)
async def step_doc_photo(message: Message, state: FSMContext):
    await state.update_data(document_file_id=message.photo[-1].file_id)
    await state.set_state(KycStates.selfie)
    await message.answer("🤳 أرسل صورة سيلفي واضحة:")


@router.message(KycStates.doc_photo)
async def step_doc_photo_invalid(message: Message):
    await message.answer("❌ أرسل صورة فقط.")


@router.message(KycStates.selfie, F.photo)
async def step_selfie(message: Message, state: FSMContext):
    await state.update_data(selfie_file_id=message.photo[-1].file_id)
    await _review(message, state)


@router.message(KycStates.selfie)
async def step_selfie_invalid(message: Message):
    await message.answer("❌ أرسل صورة فقط.")


@router.callback_query(F.data == "kyc:submit")
async def submit(callback: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    ok, msg, req_id = await create_kyc_request(
        user_id=callback.from_user.id,
        full_name=data.get("full_name", ""),
        phone=data.get("phone", ""),
        document_type=data.get("document_type", ""),
        document_number=data.get("document_number", ""),
        document_file_id=data.get("document_file_id", ""),
        selfie_file_id=data.get("selfie_file_id", ""),
    )
    if not ok:
        await callback.message.answer(msg, reply_markup=main_menu(callback.from_user.id))
        await state.clear()
        await callback.answer()
        return

    await _send_admin(callback.bot, callback.from_user, _to_int(req_id), data)
    await state.clear()
    await callback.message.answer("✅ تم إرسال طلب التوثيق للمالك.", reply_markup=main_menu(callback.from_user.id))
    await callback.answer("تم الإرسال")


@router.callback_query(F.data.startswith("kycadmin:approve:"))
async def admin_approve(callback: CallbackQuery):
    if not _is_admin(callback.from_user.id):
        await callback.answer("غير مصرح", show_alert=True)
        return
    req_id = int(callback.data.split(":")[-1])
    ok, msg = await approve_kyc_request(req_id, callback.from_user.id, "تم قبول التوثيق")
    if not ok:
        await callback.answer(str(msg), show_alert=True)
        return
    req = await get_kyc_request_by_id(req_id)
    if req:
        try:
            await callback.bot.send_message(_to_int(req.get("user_id")), "✅ تم قبول توثيق حسابك بنجاح.")
        except Exception:
            pass
    await callback.message.edit_reply_markup(reply_markup=None)
    await callback.message.answer("✅ تم قبول التوثيق.")
    await callback.answer()


@router.callback_query(F.data.startswith("kycadmin:reject:"))
async def admin_reject_start(callback: CallbackQuery, state: FSMContext):
    if not _is_admin(callback.from_user.id):
        await callback.answer("غير مصرح", show_alert=True)
        return
    req_id = int(callback.data.split(":")[-1])
    await state.set_state(KycStates.admin_reject_reason)
    await state.update_data(admin_req_id=req_id)
    await callback.message.answer("❌ اكتب سبب الرفض ليصل للمستخدم:")
    await callback.answer()


@router.message(KycStates.admin_reject_reason, F.text)
async def admin_reject_finish(message: Message, state: FSMContext):
    if not _is_admin(message.from_user.id):
        return
    d = await state.get_data()
    req_id = _to_int(d.get("admin_req_id"))
    reason = message.text.strip()
    ok, msg = await reject_kyc_request(req_id, message.from_user.id, reason, False)
    req = await get_kyc_request_by_id(req_id)
    if ok and req:
        try:
            await message.bot.send_message(_to_int(req.get("user_id")), f"❌ تم رفض التوثيق.\nالسبب: {reason}")
        except Exception:
            pass
    await state.clear()
    await message.answer("✅ تم رفض الطلب وإبلاغ المستخدم." if ok else f"❌ {msg}")


@router.callback_query(F.data.startswith("kycadmin:resubmit:"))
async def admin_resubmit_start(callback: CallbackQuery, state: FSMContext):
    if not _is_admin(callback.from_user.id):
        await callback.answer("غير مصرح", show_alert=True)
        return
    req_id = int(callback.data.split(":")[-1])
    await state.set_state(KycStates.admin_resubmit_reason)
    await state.update_data(admin_req_id=req_id)
    await callback.message.answer("🔁 اكتب سبب طلب التعديل/إعادة الرفع:")
    await callback.answer()


@router.message(KycStates.admin_resubmit_reason, F.text)
async def admin_resubmit_finish(message: Message, state: FSMContext):
    if not _is_admin(message.from_user.id):
        return
    d = await state.get_data()
    req_id = _to_int(d.get("admin_req_id"))
    reason = message.text.strip()
    ok, msg = await reject_kyc_request(req_id, message.from_user.id, reason, True)
    req = await get_kyc_request_by_id(req_id)
    if ok and req:
        try:
            await message.bot.send_message(_to_int(req.get("user_id")), f"🔁 مطلوب تعديل ملف التوثيق.\nالسبب: {reason}\n\nادخل قسم التوثيق وأعد الإرسال.")
        except Exception:
            pass
    await state.clear()
    await message.answer("✅ تم طلب التعديل من المستخدم." if ok else f"❌ {msg}")


@router.message(F.text.in_(BACK_TEXTS))
async def back(message: Message, state: FSMContext):
    await state.clear()
    await message.answer("رجعناك للقائمة الرئيسية.", reply_markup=main_menu(message.from_user.id))
