from __future__ import annotations

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from app.keyboards import (
    main_menu,
    payments_menu,
    kyc_menu,
    support_menu,
    transfer_menu,
    withdraw_menu,
    cancel_menu,
)
from app.services.db import create_payment_order, get_setting, set_setting

router = Router()
ADMIN_ID = 6801424999


class BuyFlow(StatesGroup):
    points = State()


class OwnerMasterFlow(StatesGroup):
    waiting_master = State()


@router.callback_query(F.data == "open:menu")
async def open_menu_callback(callback: CallbackQuery):
    await callback.message.answer("🏠 القائمة الرئيسية", reply_markup=main_menu(callback.from_user.id))
    await callback.answer()


@router.message(F.text.in_({"💰 شراء النقاط", "شراء النقاط"}))
async def open_buy_points(message: Message):
    await message.answer(
        "💰 <b>قسم شراء النقاط</b>\n\nاختر وسيلة الشراء:",
        reply_markup=payments_menu(message.from_user.id),
        parse_mode="HTML",
    )


@router.message(F.text.in_({"💳 شراء عبر زين كاش", "💳 شراء عبر ماستر كارد"}))
async def buy_method(message: Message, state: FSMContext):
    method = "ماستر كارد" if "ماستر" in message.text else "زين كاش"
    await state.clear()
    await state.update_data(method=method)
    await state.set_state(BuyFlow.points)
    await message.answer(
        f"💳 <b>{method}</b>\n\nاكتب عدد النقاط التي تريد شراءها.\nمثال: <code>50000</code>",
        reply_markup=cancel_menu(message.from_user.id),
        parse_mode="HTML",
    )


@router.message(BuyFlow.points)
async def buy_points_amount(message: Message, state: FSMContext):
    txt = (message.text or "").replace(",", "").strip()
    if txt in {"إلغاء", "الغاء", "❌ إلغاء العملية"}:
        await state.clear()
        await message.answer("تم الإلغاء.", reply_markup=main_menu(message.from_user.id))
        return

    if not txt.isdigit():
        await message.answer("❌ اكتب رقم النقاط فقط. مثال: 50000")
        return

    points = int(txt)
    data = await state.get_data()
    method = data.get("method", "ماستر كارد")

    points_per_usd = int(await get_setting("points_per_usd", 5000))
    iqd_per_usd = int(await get_setting("iqd_per_usd", 1320))

    amount_usd = points / points_per_usd
    amount_iqd = round(amount_usd * iqd_per_usd)

    master = str(await get_setting("owner_master_card", "") or "").strip()

    order_id = await create_payment_order(
        user_id=message.from_user.id,
        points=points,
        method=method,
        provider=method,
        amount_iqd=amount_iqd,
        amount_usd=amount_usd,
    )

    await state.clear()

    master_text = f"💳 <b>ماستر المالك:</b>\n<code>{master}</code>\n\n" if master else "⚠️ لم يضف المالك رقم الماستر بعد.\n\n"

    await message.answer(
        f"✅ <b>تم إنشاء طلب الشراء #{order_id}</b>\n\n"
        f"• النقاط: <b>{points:,}</b>\n"
        f"• بالدولار: <b>{amount_usd:.2f}$</b>\n"
        f"• بالدينار: <b>{amount_iqd:,} د.ع</b>\n"
        f"• الطريقة: <b>{method}</b>\n\n"
        f"{master_text}"
        "بعد التحويل ينتظر الطلب موافقة المالك.",
        reply_markup=main_menu(message.from_user.id),
        parse_mode="HTML",
    )

    await message.bot.send_message(
        ADMIN_ID,
        f"💰 <b>طلب شراء نقاط جديد #{order_id}</b>\n\n"
        f"👤 المستخدم: <b>{message.from_user.full_name}</b>\n"
        f"🆔 ID: <code>{message.from_user.id}</code>\n"
        f"🔗 Username: @{message.from_user.username or 'لا يوجد'}\n\n"
        f"• النقاط: <b>{points:,}</b>\n"
        f"• بالدولار: <b>{amount_usd:.2f}$</b>\n"
        f"• بالدينار: <b>{amount_iqd:,} د.ع</b>\n"
        f"• الطريقة: <b>{method}</b>",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(
            inline_keyboard=[
                [InlineKeyboardButton(text="💬 مراسلة المستخدم", url=f"tg://user?id={message.from_user.id}")],
                [
                    InlineKeyboardButton(text="✅ قبول وإرسال النقاط", callback_data=f"admin:payment:paid:{order_id}"),
                    InlineKeyboardButton(text="❌ رفض الطلب", callback_data=f"admin:payment:fail:{order_id}"),
                ],
                [InlineKeyboardButton(text="💳 إضافة/تعديل ماستر المالك", callback_data="admin:owner_master:set")],
            ]
        ),
    )


@router.callback_query(F.data == "admin:owner_master:set")
async def set_master_start(callback: CallbackQuery, state: FSMContext):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("غير مصرح", show_alert=True)
        return
    await state.set_state(OwnerMasterFlow.waiting_master)
    await callback.message.answer("💳 أرسل رقم/معلومات ماستر كارد المالك:")
    await callback.answer()


@router.message(OwnerMasterFlow.waiting_master)
async def save_master(message: Message, state: FSMContext):
    if message.from_user.id != ADMIN_ID:
        return
    master = (message.text or "").strip()
    await set_setting("owner_master_card", master)
    await state.clear()
    await message.answer(f"✅ تم حفظ ماستر المالك:\n<code>{master}</code>", parse_mode="HTML")


@router.message(F.text.in_({"🪪 التوثيق", "🪪 توثيق الحساب"}))
async def open_kyc(message: Message):
    await message.answer("🪪 قسم التوثيق", reply_markup=kyc_menu(message.from_user.id))


@router.message(F.text.in_({"🛟 الدعم", "الدعم"}))
async def open_support(message: Message):
    await message.answer("🛟 مركز الدعم", reply_markup=support_menu(message.from_user.id))


@router.message(F.text.in_({"🛟 التواصل مع الدعم", "🔗 روابط مهمة"}))
async def support_owner(message: Message):
    await message.answer("🛟 تواصل مع المالك:\n@AmeerAliam", reply_markup=support_menu(message.from_user.id))


@router.message(F.text.in_({"🔄 تحويل النقاط", "تحويل النقاط"}))
async def open_transfer(message: Message):
    await message.answer("🔄 قسم التحويل", reply_markup=transfer_menu(message.from_user.id))


@router.message(F.text.in_({"📤 السحب", "السحب"}))
async def open_withdraw(message: Message):
    await message.answer("📤 قسم السحب", reply_markup=withdraw_menu(message.from_user.id))


@router.message(F.text.in_({"ℹ️ حول البوت", "حول البوت"}))
async def open_about(message: Message):
    await message.answer(
        "ℹ️ بوت التضامن لإدارة النقاط، الاستثمار، القروض، السحب، التحويل والتوثيق.",
        reply_markup=main_menu(message.from_user.id),
    )


@router.message(F.text.in_({"⬅️ رجوع للقائمة الرئيسية", "رجوع", "⬅️ رجوع"}))
async def back_main(message: Message, state: FSMContext):
    await state.clear()
    await message.answer("🏠 القائمة الرئيسية", reply_markup=main_menu(message.from_user.id))

# =========================================================
# PATCH: قبول/رفض شراء النقاط من أزرار الأدمن
# =========================================================
from app.services.db import get_payment_order, mark_payment_order_paid, mark_payment_order_failed

@router.callback_query(F.data.startswith("admin:payment:paid:"))
async def patch_admin_payment_paid(callback: CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("غير مصرح", show_alert=True)
        return

    order_id = int(callback.data.split(":")[-1])
    order = await get_payment_order(order_id)
    if not order:
        await callback.answer("الطلب غير موجود", show_alert=True)
        return

    ok = await mark_payment_order_paid(
        order_id,
        admin_id=callback.from_user.id,
        note=f"قبول من المالك {callback.from_user.id}",
        raw_callback=f"قبول من المالك {callback.from_user.id}",
    )

    if ok:
        user_id = int(order.get("user_id") or 0)
        points = int(order.get("points") or 0)

        try:
            await callback.bot.send_message(
                user_id,
                f"✅ تم قبول طلب شراء النقاط #{order_id}\n\n"
                f"تمت إضافة {points:,} نقطة إلى رصيدك."
            )
        except Exception:
            pass

        await callback.message.edit_text(
            callback.message.text + "\n\n✅ تم قبول الطلب وإرسال النقاط.",
            parse_mode="HTML",
        )
        await callback.answer("تم قبول الطلب")
    else:
        await callback.answer("تعذر قبول الطلب أو الطلب ليس pending", show_alert=True)


@router.callback_query(F.data.startswith("admin:payment:fail:"))
async def patch_admin_payment_failed(callback: CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("غير مصرح", show_alert=True)
        return

    order_id = int(callback.data.split(":")[-1])
    order = await get_payment_order(order_id)
    if not order:
        await callback.answer("الطلب غير موجود", show_alert=True)
        return

    ok = await mark_payment_order_failed(
        order_id,
        admin_id=callback.from_user.id,
        note=f"رفض من المالك {callback.from_user.id}",
        raw_callback=f"رفض من المالك {callback.from_user.id}",
    )

    if ok:
        user_id = int(order.get("user_id") or 0)
        try:
            await callback.bot.send_message(
                user_id,
                f"❌ تم رفض طلب شراء النقاط #{order_id}\n\n"
                "راجع الدعم إذا تحتاج توضيح."
            )
        except Exception:
            pass

        await callback.message.edit_text(
            callback.message.text + "\n\n❌ تم رفض الطلب.",
            parse_mode="HTML",
        )
        await callback.answer("تم رفض الطلب")
    else:
        await callback.answer("تعذر رفض الطلب أو الطلب ليس pending", show_alert=True)

# =========================================================
# PATCH KYC DIRECT + BLOCK WITHDRAW/TRANSFER WITHOUT KYC
# =========================================================
from app.services.db import is_user_verified



# =========================================================
# PATCH: توثيق مباشر كامل من الأزرار
# =========================================================
from app.services.db import (
    create_kyc_request,
    get_latest_kyc_request,
    get_kyc_request_by_id,
    approve_kyc_request,
    reject_kyc_request,
)

class DirectKycFlow(StatesGroup):
    full_name = State()
    phone = State()
    doc_type = State()
    doc_number = State()
    doc_photo = State()
    selfie = State()
    admin_reject = State()
    admin_resubmit = State()


def direct_doc_kb():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🪪 البطاقة الوطنية", callback_data="directkyc:doc:البطاقة الوطنية")],
        [InlineKeyboardButton(text="📘 هوية الأحوال", callback_data="directkyc:doc:هوية الأحوال")],
        [InlineKeyboardButton(text="🛂 جواز السفر", callback_data="directkyc:doc:جواز السفر")],
        [InlineKeyboardButton(text="🚘 رخصة القيادة", callback_data="directkyc:doc:رخصة القيادة")],
    ])


def direct_admin_kyc_kb(req_id: int, user_id: int):
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="💬 مراسلة المستخدم", url=f"tg://user?id={user_id}")],
        [
            InlineKeyboardButton(text="✅ قبول التوثيق", callback_data=f"directkyc:approve:{req_id}"),
            InlineKeyboardButton(text="❌ رفض التوثيق", callback_data=f"directkyc:reject:{req_id}"),
        ],
        [InlineKeyboardButton(text="🔁 طلب تعديل الملف", callback_data=f"directkyc:resubmit:{req_id}")],
    ])


@router.message(F.text == "✅ ابدأ التوثيق")
async def direct_kyc_start(message: Message, state: FSMContext):
    await state.clear()
    await state.set_state(DirectKycFlow.full_name)
    await message.answer(
        "🪪 <b>بدء توثيق الحساب</b>\n\n"
        "سيتم أخذ المعلومات التالية:\n"
        "• الاسم الكامل\n"
        "• رقم الهاتف\n"
        "• نوع الوثيقة\n"
        "• رقم الوثيقة\n"
        "• صورة الوثيقة\n"
        "• صورة سيلفي\n\n"
        "اكتب الآن <b>اسمك الكامل</b>:",
        parse_mode="HTML",
    )


@router.message(F.text == "📘 تعليمات التوثيق")
async def direct_kyc_info(message: Message):
    await message.answer(
        "📘 <b>تعليمات التوثيق</b>\n\n"
        "1) اكتب اسمك الكامل الحقيقي.\n"
        "2) اكتب رقم هاتفك.\n"
        "3) اختر نوع الوثيقة.\n"
        "4) اكتب رقم الوثيقة.\n"
        "5) أرسل صورة واضحة للوثيقة.\n"
        "6) أرسل صورة سيلفي واضحة.\n\n"
        "بعد الإرسال، تصل كل المعلومات للمالك مع أزرار قبول / رفض / طلب تعديل.",
        parse_mode="HTML",
    )


@router.message(F.text == "📄 حالة التوثيق")
async def direct_kyc_status(message: Message):
    row = await get_latest_kyc_request(message.from_user.id)
    if not row:
        await message.answer("ℹ️ لا يوجد لديك طلب توثيق حالياً.")
        return
    await message.answer(
        f"📄 <b>حالة التوثيق</b>\n\n"
        f"الحالة: <b>{row.get('status', 'غير معروف')}</b>\n"
        f"ملاحظة الإدارة: {row.get('admin_note') or '-'}",
        parse_mode="HTML",
    )


@router.message(DirectKycFlow.full_name)
async def direct_kyc_name(message: Message, state: FSMContext):
    await state.update_data(full_name=message.text.strip())
    await state.set_state(DirectKycFlow.phone)
    await message.answer("📱 اكتب رقم الهاتف:")


@router.message(DirectKycFlow.phone)
async def direct_kyc_phone(message: Message, state: FSMContext):
    await state.update_data(phone=message.text.strip())
    await state.set_state(DirectKycFlow.doc_type)
    await message.answer("📄 اختر نوع الوثيقة:", reply_markup=direct_doc_kb())


@router.callback_query(DirectKycFlow.doc_type, F.data.startswith("directkyc:doc:"))
async def direct_kyc_doc_type(callback: CallbackQuery, state: FSMContext):
    doc_type = callback.data.split(":")[-1]
    await state.update_data(document_type=doc_type)
    await state.set_state(DirectKycFlow.doc_number)
    await callback.message.answer("🔢 اكتب رقم الوثيقة:")
    await callback.answer()


@router.message(DirectKycFlow.doc_number)
async def direct_kyc_doc_number(message: Message, state: FSMContext):
    await state.update_data(document_number=message.text.strip())
    await state.set_state(DirectKycFlow.doc_photo)
    await message.answer("📸 أرسل صورة الوثيقة واضحة:")


@router.message(DirectKycFlow.doc_photo)
async def direct_kyc_doc_photo(message: Message, state: FSMContext):
    if not message.photo:
        await message.answer("❌ أرسل صورة فقط.")
        return
    await state.update_data(document_file_id=message.photo[-1].file_id)
    await state.set_state(DirectKycFlow.selfie)
    await message.answer("🤳 أرسل صورة سيلفي واضحة:")


@router.message(DirectKycFlow.selfie)
async def direct_kyc_selfie(message: Message, state: FSMContext):
    if not message.photo:
        await message.answer("❌ أرسل صورة فقط.")
        return

    data = await state.get_data()
    data["selfie_file_id"] = message.photo[-1].file_id

    ok, msg, req_id = await create_kyc_request(
        user_id=message.from_user.id,
        full_name=data.get("full_name", ""),
        phone=data.get("phone", ""),
        document_type=data.get("document_type", ""),
        document_number=data.get("document_number", ""),
        document_file_id=data.get("document_file_id", ""),
        selfie_file_id=data.get("selfie_file_id", ""),
    )

    await state.clear()

    if not ok:
        await message.answer(msg, reply_markup=main_menu(message.from_user.id))
        return

    await message.answer("✅ تم إرسال ملف التوثيق للمالك للمراجعة.", reply_markup=main_menu(message.from_user.id))

    admin_text = (
        f"🪪 <b>طلب توثيق جديد #{req_id}</b>\n\n"
        f"👤 المستخدم: <b>{message.from_user.full_name}</b>\n"
        f"🆔 ID: <code>{message.from_user.id}</code>\n"
        f"🔗 Username: @{message.from_user.username or 'لا يوجد'}\n\n"
        f"الاسم الكامل: <b>{data.get('full_name')}</b>\n"
        f"الهاتف: <b>{data.get('phone')}</b>\n"
        f"نوع الوثيقة: <b>{data.get('document_type')}</b>\n"
        f"رقم الوثيقة: <b>{data.get('document_number')}</b>"
    )

    await message.bot.send_message(
        ADMIN_ID,
        admin_text,
        parse_mode="HTML",
        reply_markup=direct_admin_kyc_kb(int(req_id), message.from_user.id),
    )
    await message.bot.send_photo(ADMIN_ID, data["document_file_id"], caption=f"📎 صورة الوثيقة | طلب #{req_id}")
    await message.bot.send_photo(ADMIN_ID, data["selfie_file_id"], caption=f"🤳 صورة السيلفي | طلب #{req_id}")


@router.callback_query(F.data.startswith("directkyc:approve:"))
async def direct_kyc_admin_approve(callback: CallbackQuery):
    req_id = int(callback.data.split(":")[-1])
    ok, msg = await approve_kyc_request(req_id, callback.from_user.id, "تم قبول التوثيق")
    if ok:
        req = await get_kyc_request_by_id(req_id)
        if req:
            await callback.bot.send_message(int(req["user_id"]), "✅ تم قبول توثيق حسابك بنجاح.")
        await callback.message.edit_reply_markup(reply_markup=None)
        await callback.answer("تم القبول")
    else:
        await callback.answer(str(msg), show_alert=True)


@router.callback_query(F.data.startswith("directkyc:reject:"))
async def direct_kyc_admin_reject(callback: CallbackQuery, state: FSMContext):
    req_id = int(callback.data.split(":")[-1])
    await state.set_state(DirectKycFlow.admin_reject)
    await state.update_data(req_id=req_id)
    await callback.message.answer("❌ اكتب سبب رفض التوثيق:")
    await callback.answer()


@router.message(DirectKycFlow.admin_reject)
async def direct_kyc_admin_reject_finish(message: Message, state: FSMContext):
    data = await state.get_data()
    req_id = int(data["req_id"])
    reason = message.text.strip()
    ok, msg = await reject_kyc_request(req_id, message.from_user.id, reason, False)
    req = await get_kyc_request_by_id(req_id)
    if ok and req:
        await message.bot.send_message(int(req["user_id"]), f"❌ تم رفض التوثيق.\nالسبب: {reason}")
    await state.clear()
    await message.answer("✅ تم رفض الطلب." if ok else f"❌ {msg}")


@router.callback_query(F.data.startswith("directkyc:resubmit:"))
async def direct_kyc_admin_resubmit(callback: CallbackQuery, state: FSMContext):
    req_id = int(callback.data.split(":")[-1])
    await state.set_state(DirectKycFlow.admin_resubmit)
    await state.update_data(req_id=req_id)
    await callback.message.answer("🔁 اكتب سبب طلب تعديل ملف التوثيق:")
    await callback.answer()


@router.message(DirectKycFlow.admin_resubmit)
async def direct_kyc_admin_resubmit_finish(message: Message, state: FSMContext):
    data = await state.get_data()
    req_id = int(data["req_id"])
    reason = message.text.strip()
    ok, msg = await reject_kyc_request(req_id, message.from_user.id, reason, True)
    req = await get_kyc_request_by_id(req_id)
    if ok and req:
        await message.bot.send_message(int(req["user_id"]), f"🔁 مطلوب تعديل ملف التوثيق.\nالسبب: {reason}\n\nادخل التوثيق وأعد الإرسال.")
    await state.clear()
    await message.answer("✅ تم طلب التعديل من المستخدم." if ok else f"❌ {msg}")

# =========================================================
# PATCH: زر كل المستخدمين + بحث + كشف كامل
# =========================================================
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from app.services.db import fetch_all, fetch_one, get_latest_kyc_request

class AdminUsersFlow(StatesGroup):
    search = State()

def _admin_only(user_id: int) -> bool:
    return int(user_id) == ADMIN_ID

def _users_list_kb(rows):
    buttons = []
    for u in rows:
        uid = int(u.get("user_id") or u.get("tg_id") or 0)
        name = str(u.get("full_name") or u.get("username") or uid)
        username = str(u.get("username") or "")
        title = f"👤 {name[:20]} | {uid}"
        if username:
            title += f" | @{username}"
        buttons.append([InlineKeyboardButton(text=title, callback_data=f"adminusers:view:{uid}")])
    buttons.append([InlineKeyboardButton(text="🔎 بحث عن مستخدم", callback_data="adminusers:search")])
    return InlineKeyboardMarkup(inline_keyboard=buttons)

@router.message(F.text.in_({"👥 كل المستخدمين", "🔎 بحث عن مستخدم"}))
async def admin_all_users(message: Message, state: FSMContext):
    if not _admin_only(message.from_user.id):
        return

    if message.text == "🔎 بحث عن مستخدم":
        await state.set_state(AdminUsersFlow.search)
        await message.answer("🔎 أرسل ID أو username أو اسم المستخدم:")
        return

    rows = await fetch_all(
        """
        SELECT *
        FROM users
        ORDER BY created_at DESC
        LIMIT 30
        """
    )

    await message.answer(
        f"👥 كل المستخدمين\n\nعدد المعروضين: {len(rows)}\nاختر مستخدم لعرض ملفه الكامل:",
        reply_markup=_users_list_kb(rows),
    )

@router.callback_query(F.data == "adminusers:search")
async def admin_users_search_btn(callback: CallbackQuery, state: FSMContext):
    if not _admin_only(callback.from_user.id):
        await callback.answer("غير مصرح", show_alert=True)
        return
    await state.set_state(AdminUsersFlow.search)
    await callback.message.answer("🔎 أرسل ID أو username أو اسم المستخدم:")
    await callback.answer()

@router.message(AdminUsersFlow.search)
async def admin_users_search(message: Message, state: FSMContext):
    if not _admin_only(message.from_user.id):
        return

    q = (message.text or "").strip().replace("@", "")
    like = f"%{q}%"

    rows = await fetch_all(
        """
        SELECT *
        FROM users
        WHERE CAST(user_id AS TEXT) LIKE ?
           OR CAST(tg_id AS TEXT) LIKE ?
           OR username LIKE ?
           OR full_name LIKE ?
        ORDER BY created_at DESC
        LIMIT 30
        """,
        like, like, like, like
    )

    await state.clear()

    if not rows:
        await message.answer("❌ لا يوجد مستخدم مطابق.")
        return

    await message.answer(
        f"🔎 نتائج البحث: {len(rows)}",
        reply_markup=_users_list_kb(rows),
    )

@router.callback_query(F.data.startswith("adminusers:view:"))
async def admin_view_user(callback: CallbackQuery):
    if not _admin_only(callback.from_user.id):
        await callback.answer("غير مصرح", show_alert=True)
        return

    uid = int(callback.data.split(":")[-1])

    user = await fetch_one(
        "SELECT * FROM users WHERE user_id=? OR tg_id=?",
        uid, uid
    )
    if not user:
        await callback.answer("المستخدم غير موجود", show_alert=True)
        return

    counter = await fetch_one("SELECT * FROM counters WHERE user_id=?", uid) or {}
    kyc = await get_latest_kyc_request(uid)
    loan = await fetch_one(
        "SELECT * FROM loans WHERE user_id=? ORDER BY created_at DESC LIMIT 1",
        uid
    ) or {}
    withdraw = await fetch_one(
        "SELECT * FROM withdraw_orders WHERE user_id=? ORDER BY created_at DESC LIMIT 1",
        uid
    ) or {}
    payment = await fetch_one(
        "SELECT * FROM payment_orders WHERE user_id=? ORDER BY created_at DESC LIMIT 1",
        uid
    ) or {}

    text = (
        "👤 <b>كشف المستخدم الكامل</b>\n\n"
        f"🆔 ID: <code>{uid}</code>\n"
        f"👤 الاسم: <b>{user.get('full_name') or '-'}</b>\n"
        f"🔗 اليوزر: @{user.get('username') or 'لا يوجد'}\n\n"
        f"💰 الرصيد: <b>{int(user.get('balance') or 0):,}</b>\n"
        f"🔒 المحجوز: <b>{int(user.get('locked_balance') or 0):,}</b>\n"
        f"🪪 التوثيق: <b>{user.get('kyc_status') or 'none'}</b>\n"
        f"✅ موثق: <b>{'نعم' if int(user.get('is_verified') or 0) == 1 else 'لا'}</b>\n"
        f"🚫 محظور: <b>{'نعم' if int(user.get('is_banned') or 0) == 1 else 'لا'}</b>\n"
        f"🧊 مجمد: <b>{'نعم' if int(user.get('is_frozen') or 0) == 1 else 'لا'}</b>\n\n"
        f"🏦 العداد: <b>{int(counter.get('active_value') or 0):,}</b>\n\n"
        f"💳 آخر قرض: <b>{loan.get('status') or '-'}</b>\n"
        f"📤 آخر سحب: <b>{withdraw.get('status') or '-'}</b>\n"
        f"💰 آخر شراء نقاط: <b>{payment.get('status') or '-'}</b>\n\n"
        f"📅 دخل: <b>{user.get('created_at') or '-'}</b>\n"
        f"🕒 آخر ظهور: <b>{user.get('last_seen_at') or '-'}</b>"
    )

    if kyc:
        text += (
            "\n\n🪪 <b>معلومات التوثيق</b>\n"
            f"رقم الطلب: <code>{kyc.get('id')}</code>\n"
            f"الاسم: <b>{kyc.get('full_name') or '-'}</b>\n"
            f"الهاتف: <b>{kyc.get('phone') or '-'}</b>\n"
            f"نوع الوثيقة: <b>{kyc.get('document_type') or kyc.get('doc_type') or '-'}</b>\n"
            f"رقم الوثيقة: <b>{kyc.get('document_number') or kyc.get('doc_number') or '-'}</b>\n"
            f"حالة الطلب: <b>{kyc.get('status') or '-'}</b>"
        )

    await callback.message.answer(
        text,
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(
            inline_keyboard=[
                [InlineKeyboardButton(text="💬 مراسلة المستخدم", url=f"tg://user?id={uid}")],
                [InlineKeyboardButton(text="🔄 تحديث الكشف", callback_data=f"adminusers:view:{uid}")],
            ]
        ),
    )

    try:
        photos = await callback.bot.get_user_profile_photos(uid, limit=1)
        if photos.total_count > 0:
            await callback.bot.send_photo(callback.from_user.id, photos.photos[0][-1].file_id, caption=f"🖼 صورة بروفايل المستخدم {uid}")
    except Exception:
        pass

    if kyc:
        doc_photo = kyc.get("document_file_id") or kyc.get("doc_file_id")
        selfie = kyc.get("selfie_file_id") or kyc.get("selfie_photo_id")
        try:
            if doc_photo:
                await callback.bot.send_photo(callback.from_user.id, doc_photo, caption=f"📎 صورة الوثيقة للمستخدم {uid}")
            if selfie:
                await callback.bot.send_photo(callback.from_user.id, selfie, caption=f"🤳 صورة السيلفي للمستخدم {uid}")
        except Exception:
            pass

    await callback.answer()

# =========================================================
# PATCH: لوحة أدمن مباشرة مع زر كل المستخدمين
# =========================================================
from aiogram.types import ReplyKeyboardMarkup, KeyboardButton

def patched_admin_menu():
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="📊 إحصائيات البوت"), KeyboardButton(text="👥 كل المستخدمين")],
            [KeyboardButton(text="🔎 بحث عن مستخدم"), KeyboardButton(text="👤 الدخول على مستخدم")],
            [KeyboardButton(text="➕ إضافة نقاط"), KeyboardButton(text="➖ خصم نقاط")],
            [KeyboardButton(text="🔒 حجز رصيد"), KeyboardButton(text="🔓 فك الحجز")],
            [KeyboardButton(text="🧊 تجميد"), KeyboardButton(text="🔥 فك التجميد")],
            [KeyboardButton(text="⛔ حظر مستخدم"), KeyboardButton(text="✅ إلغاء الحظر")],
            [KeyboardButton(text="📤 إدارة السحب"), KeyboardButton(text="💳 طلبات شراء النقاط")],
            [KeyboardButton(text="💳 عرض القروض"), KeyboardButton(text="👥 أصحاب القروض")],
            [KeyboardButton(text="🏦 عرض الاستثمار")],
            [KeyboardButton(text="🪪 طلبات التوثيق"), KeyboardButton(text="⚙️ تعديل إعداد")],
            [KeyboardButton(text="📣 إذاعة جماعية"), KeyboardButton(text="📝 رسالة لمستخدم")],
            [KeyboardButton(text="🔗 تعديل رابط"), KeyboardButton(text="📡 القنوات الإجبارية")],
            [KeyboardButton(text="⬅️ رجوع للقائمة الرئيسية")],
        ],
        resize_keyboard=True,
        one_time_keyboard=False,
        input_field_placeholder="لوحة الأدمن",
    )


@router.message(F.text.in_({"👑 الأدمن", "👑 لوحة الأدمن"}))
async def patched_open_admin_panel(message: Message):
    if int(message.from_user.id) != ADMIN_ID:
        return
    await message.answer(
        "👑 لوحة الأدمن\n\nاختر الأمر المطلوب:",
        reply_markup=patched_admin_menu(),
    )

# =========================================================
# PATCH: نظام روابط القنوات المدفوعة من لوحة الأدمن
# =========================================================
from datetime import datetime, timedelta, timezone
from app.services.db import execute, execute_return_id, fetch_all, fetch_one


class AdminLinkFlow(StatesGroup):
    channel = State()
    points = State()
    hours = State()
    users_limit = State()


async def _ensure_link_campaigns_table():
    await execute("""
    CREATE TABLE IF NOT EXISTS link_campaigns (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        channel TEXT,
        invite_link TEXT,
        points INTEGER DEFAULT 0,
        hours INTEGER DEFAULT 0,
        users_limit INTEGER DEFAULT 0,
        is_active INTEGER DEFAULT 1,
        created_by INTEGER,
        created_at TEXT,
        stopped_at TEXT
    )
    """)


def _links_admin_kb():
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="➕ إنشاء رابط جديد", callback_data="adminlink:new")],
            [InlineKeyboardButton(text="📋 الروابط الشغالة", callback_data="adminlink:list")],
            [InlineKeyboardButton(text="⛔ إيقاف كل الروابط", callback_data="adminlink:stopall")],
        ]
    )


@router.message(F.text == "🔗 تعديل رابط")
async def admin_link_panel(message: Message):
    if int(message.from_user.id) != ADMIN_ID:
        return

    await _ensure_link_campaigns_table()

    await message.answer(
        "🔗 <b>إدارة روابط القنوات</b>\n\n"
        "من هنا تكدر تنشئ رابط قناة تلقائي:\n"
        "1) تضيف معرف القناة أو ID\n"
        "2) تضيف عدد النقاط\n"
        "3) تضيف مدة الرابط بالساعات\n"
        "4) تضيف عدد المستخدمين المسموحين\n\n"
        "⚠️ لازم البوت يكون أدمن بالقناة حتى يقدر ينشئ الرابط.",
        reply_markup=_links_admin_kb(),
        parse_mode="HTML",
    )


@router.callback_query(F.data == "adminlink:new")
async def admin_link_new(callback: CallbackQuery, state: FSMContext):
    if int(callback.from_user.id) != ADMIN_ID:
        await callback.answer("غير مصرح", show_alert=True)
        return

    await state.clear()
    await state.set_state(AdminLinkFlow.channel)

    await callback.message.answer(
        "📡 أرسل معرف القناة أو ID القناة.\n\n"
        "مثال:\n"
        "@my_channel\n"
        "أو:\n"
        "-1001234567890"
    )
    await callback.answer()


@router.message(AdminLinkFlow.channel)
async def admin_link_channel(message: Message, state: FSMContext):
    if int(message.from_user.id) != ADMIN_ID:
        return

    channel = (message.text or "").strip()
    if not channel:
        await message.answer("❌ أرسل قناة صحيحة.")
        return

    await state.update_data(channel=channel)
    await state.set_state(AdminLinkFlow.points)
    await message.answer("🎁 أرسل عدد النقاط للرابط:")


@router.message(AdminLinkFlow.points)
async def admin_link_points(message: Message, state: FSMContext):
    if int(message.from_user.id) != ADMIN_ID:
        return

    text = (message.text or "").replace(",", "").strip()
    if not text.isdigit():
        await message.answer("❌ أرسل رقم صحيح للنقاط.")
        return

    await state.update_data(points=int(text))
    await state.set_state(AdminLinkFlow.hours)
    await message.answer("⏰ أرسل مدة الرابط بالساعات:\nمثال: 24")


@router.message(AdminLinkFlow.hours)
async def admin_link_hours(message: Message, state: FSMContext):
    if int(message.from_user.id) != ADMIN_ID:
        return

    text = (message.text or "").replace(",", "").strip()
    if not text.isdigit():
        await message.answer("❌ أرسل رقم صحيح للساعات.")
        return

    await state.update_data(hours=int(text))
    await state.set_state(AdminLinkFlow.users_limit)
    await message.answer("👥 أرسل عدد المستخدمين المسموحين بالدخول من الرابط:\nمثال: 100")


@router.message(AdminLinkFlow.users_limit)
async def admin_link_users_limit(message: Message, state: FSMContext):
    if int(message.from_user.id) != ADMIN_ID:
        return

    text = (message.text or "").replace(",", "").strip()
    if not text.isdigit():
        await message.answer("❌ أرسل رقم صحيح لعدد المستخدمين.")
        return

    users_limit = int(text)
    data = await state.get_data()

    channel = data["channel"]
    points = int(data["points"])
    hours = int(data["hours"])

    expire_date = datetime.now(timezone.utc) + timedelta(hours=hours)

    try:
        invite = await message.bot.create_chat_invite_link(
            chat_id=channel,
            name=f"Tadhamon | {points} points | {hours}h",
            expire_date=expire_date,
            member_limit=users_limit,
            creates_join_request=False,
        )
    except Exception as e:
        await state.clear()
        await message.answer(
            "❌ تعذر إنشاء الرابط.\n\n"
            "تأكد من:\n"
            "• البوت أدمن بالقناة\n"
            "• صلاحية إنشاء روابط دعوة مفعلة للبوت\n"
            "• معرف القناة صحيح\n\n"
            f"الخطأ:\n<code>{str(e)}</code>",
            parse_mode="HTML",
        )
        return

    await _ensure_link_campaigns_table()

    campaign_id = await execute_return_id(
        """
        INSERT INTO link_campaigns (
            channel, invite_link, points, hours, users_limit,
            is_active, created_by, created_at
        )
        VALUES (?, ?, ?, ?, ?, 1, ?, ?)
        """,
        channel,
        invite.invite_link,
        points,
        hours,
        users_limit,
        message.from_user.id,
        datetime.now(timezone.utc).isoformat(),
    )

    await state.clear()

    text_to_channel = (
        f"🎁 <b>رابط مكافأة جديد</b>\n\n"
        f"النقاط: <b>{points:,}</b>\n"
        f"المدة: <b>{hours}</b> ساعة\n"
        f"عدد المستخدمين: <b>{users_limit}</b>\n\n"
        f"🔗 الرابط:\n{invite.invite_link}"
    )

    try:
        await message.bot.send_message(
            chat_id=channel,
            text=text_to_channel,
            parse_mode="HTML",
        )
        posted = "✅ تم نشر الرابط داخل القناة."
    except Exception:
        posted = "⚠️ تم إنشاء الرابط لكن لم أستطع نشره داخل القناة."

    await message.answer(
        f"✅ <b>تم إنشاء الرابط بنجاح</b>\n\n"
        f"رقم الحملة: <code>{campaign_id}</code>\n"
        f"القناة: <code>{channel}</code>\n"
        f"النقاط: <b>{points:,}</b>\n"
        f"المدة: <b>{hours}</b> ساعة\n"
        f"عدد المستخدمين: <b>{users_limit}</b>\n\n"
        f"الرابط:\n{invite.invite_link}\n\n"
        f"{posted}",
        reply_markup=_links_admin_kb(),
        parse_mode="HTML",
    )


@router.callback_query(F.data == "adminlink:list")
async def admin_link_list(callback: CallbackQuery):
    if int(callback.from_user.id) != ADMIN_ID:
        await callback.answer("غير مصرح", show_alert=True)
        return

    await _ensure_link_campaigns_table()

    rows = await fetch_all(
        """
        SELECT *
        FROM link_campaigns
        WHERE is_active=1
        ORDER BY created_at DESC
        LIMIT 20
        """
    )

    if not rows:
        await callback.message.answer("📋 لا توجد روابط شغالة حالياً.", reply_markup=_links_admin_kb())
        await callback.answer()
        return

    kb = []
    text = "📋 <b>الروابط الشغالة</b>\n\n"

    for row in rows:
        cid = int(row.get("id") or 0)
        text += (
            f"#{cid}\n"
            f"القناة: <code>{row.get('channel')}</code>\n"
            f"النقاط: <b>{int(row.get('points') or 0):,}</b>\n"
            f"المدة: <b>{row.get('hours')}</b> ساعة\n"
            f"المستخدمين: <b>{row.get('users_limit')}</b>\n"
            f"الرابط: {row.get('invite_link')}\n\n"
        )
        kb.append([InlineKeyboardButton(text=f"⛔ إيقاف الرابط #{cid}", callback_data=f"adminlink:stop:{cid}")])

    kb.append([InlineKeyboardButton(text="➕ إنشاء رابط جديد", callback_data="adminlink:new")])

    await callback.message.answer(
        text,
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=kb),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("adminlink:stop:"))
async def admin_link_stop_one(callback: CallbackQuery):
    if int(callback.from_user.id) != ADMIN_ID:
        await callback.answer("غير مصرح", show_alert=True)
        return

    cid = int(callback.data.split(":")[-1])
    row = await fetch_one("SELECT * FROM link_campaigns WHERE id=?", cid)

    if not row:
        await callback.answer("الرابط غير موجود", show_alert=True)
        return

    try:
        await callback.bot.revoke_chat_invite_link(
            chat_id=row.get("channel"),
            invite_link=row.get("invite_link"),
        )
    except Exception:
        pass

    await execute(
        """
        UPDATE link_campaigns
        SET is_active=0, stopped_at=?
        WHERE id=?
        """,
        datetime.now(timezone.utc).isoformat(),
        cid,
    )

    await callback.message.answer(f"✅ تم إيقاف الرابط #{cid}.")
    await callback.answer("تم الإيقاف")


@router.callback_query(F.data == "adminlink:stopall")
async def admin_link_stop_all(callback: CallbackQuery):
    if int(callback.from_user.id) != ADMIN_ID:
        await callback.answer("غير مصرح", show_alert=True)
        return

    rows = await fetch_all("SELECT * FROM link_campaigns WHERE is_active=1")

    for row in rows:
        try:
            await callback.bot.revoke_chat_invite_link(
                chat_id=row.get("channel"),
                invite_link=row.get("invite_link"),
            )
        except Exception:
            pass

    await execute(
        """
        UPDATE link_campaigns
        SET is_active=0, stopped_at=?
        WHERE is_active=1
        """,
        datetime.now(timezone.utc).isoformat(),
    )

    await callback.message.answer("✅ تم إيقاف كل الروابط الشغالة.")
    await callback.answer("تم")

# =========================================================
# PATCH: عرض المستخدمين أصحاب القروض + كشف قرض المستخدم
# =========================================================
from app.services.db import get_users_with_loans, get_loan_payment_summary, get_user_loans, get_loan_installments

def _loan_users_kb(rows):
    buttons = []
    for r in rows:
        uid = int(r.get("user_id") or 0)
        loan_id = int(r.get("id") or 0)
        name = str(r.get("full_name") or r.get("username") or uid)
        status = str(r.get("status") or "-")
        paid = int(r.get("paid_months") or 0)
        total = int(r.get("total_months") or r.get("plan_months") or r.get("months") or 0)
        buttons.append([
            InlineKeyboardButton(
                text=f"👤 {name[:18]} | {uid} | {paid}/{total} | {status}",
                callback_data=f"adminloan:view:{loan_id}",
            )
        ])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


@router.message(F.text.in_({"💳 أصحاب القروض", "👥 أصحاب القروض", "المستخدمين الي ساحبين قرض"}))
async def admin_borrowers_list(message: Message):
    if int(message.from_user.id) != ADMIN_ID:
        return

    rows = await get_users_with_loans(50)
    if not rows:
        await message.answer("💳 لا يوجد مستخدمين عندهم قروض مفتوحة حالياً.")
        return

    await message.answer(
        f"💳 <b>المستخدمين أصحاب القروض</b>\n\n"
        f"عدد المعروضين: <b>{len(rows)}</b>\n"
        "اضغط على أي مستخدم لعرض كشف القرض الكامل:",
        parse_mode="HTML",
        reply_markup=_loan_users_kb(rows),
    )


@router.callback_query(F.data.startswith("adminloan:view:"))
async def admin_loan_view(callback: CallbackQuery):
    if int(callback.from_user.id) != ADMIN_ID:
        await callback.answer("غير مصرح", show_alert=True)
        return

    loan_id = int(callback.data.split(":")[-1])
    s = await get_loan_payment_summary(loan_id)
    if not s:
        await callback.answer("القرض غير موجود", show_alert=True)
        return

    loan = s["loan"]
    user_id = int(loan.get("user_id") or 0)
    installments = await get_loan_installments(loan_id)

    rows_text = ""
    for inst in installments[:15]:
        rows_text += (
            f"• شهر {int(inst.get('installment_no') or 0)} | "
            f"{int(inst.get('amount') or 0):,} نقطة | "
            f"مدفوع {int(inst.get('paid_amount') or 0):,} | "
            f"{inst.get('status') or '-'}\n"
        )

    await callback.message.answer(
        "💳 <b>كشف قرض كامل</b>\n\n"
        f"رقم القرض: <code>{loan_id}</code>\n"
        f"ID المستخدم: <code>{user_id}</code>\n"
        f"الحالة: <b>{s['status']}</b>\n"
        f"قيمة القرض: <b>{int(loan.get('principal') or 0):,}</b> نقطة\n"
        f"إجمالي السداد: <b>{s['total_repay']:,}</b> نقطة\n"
        f"القسط الشهري: <b>{s['monthly_installment']:,}</b> نقطة\n"
        f"المدفوع: <b>{s['paid_amount']:,}</b> نقطة\n"
        f"المتبقي: <b>{s['remaining_amount']:,}</b> نقطة\n"
        f"المتأخر: <b>{s['late_amount']:,}</b> نقطة\n"
        f"الأشهر المسددة: <b>{s['paid_months']}</b>\n"
        f"الأشهر الكلية: <b>{s['total_months']}</b>\n"
        f"الأشهر المتبقية: <b>{s['remaining_months']}</b>\n"
        f"الاستحقاق القادم: <b>{loan.get('next_due_at') or '-'}</b>\n\n"
        "📅 <b>جدول الأقساط</b>\n"
        f"{rows_text or 'لا يوجد جدول أقساط.'}",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(
            inline_keyboard=[
                [InlineKeyboardButton(text="💬 مراسلة المستخدم", url=f"tg://user?id={user_id}")],
                [InlineKeyboardButton(text="🔄 تحديث الكشف", callback_data=f"adminloan:view:{loan_id}")],
            ]
        ),
    )
    await callback.answer()


@router.message(F.text.in_({"📜 قرضي الحالي", "📅 جدول الاستقطاع", "🔥 إطفاء القرض"}))
async def user_loan_summary_patch(message: Message):
    loans = await get_user_loans(message.from_user.id, 1)
    if not loans:
        await message.answer("ℹ️ لا يوجد لديك قرض حالي.")
        return

    loan = loans[0]
    loan_id = int(loan.get("id") or 0)
    s = await get_loan_payment_summary(loan_id)
    installments = await get_loan_installments(loan_id)

    rows_text = ""
    for inst in installments[:15]:
        rows_text += (
            f"• شهر {int(inst.get('installment_no') or 0)} | "
            f"{int(inst.get('amount') or 0):,} نقطة | "
            f"مدفوع {int(inst.get('paid_amount') or 0):,} | "
            f"{inst.get('status') or '-'}\n"
        )

    await message.answer(
        "💳 <b>كشف قرضك الحالي</b>\n\n"
        f"الحالة: <b>{s.get('status')}</b>\n"
        f"قيمة القرض: <b>{int(loan.get('principal') or 0):,}</b> نقطة\n"
        f"إجمالي السداد: <b>{s.get('total_repay', 0):,}</b> نقطة\n"
        f"القسط الشهري: <b>{s.get('monthly_installment', 0):,}</b> نقطة\n"
        f"المدفوع: <b>{s.get('paid_amount', 0):,}</b> نقطة\n"
        f"المتبقي: <b>{s.get('remaining_amount', 0):,}</b> نقطة\n"
        f"المتأخر: <b>{s.get('late_amount', 0):,}</b> نقطة\n"
        f"الأشهر المسددة: <b>{s.get('paid_months', 0)}</b>\n"
        f"الأشهر المتبقية: <b>{s.get('remaining_months', 0)}</b>\n"
        f"الاستحقاق القادم: <b>{loan.get('next_due_at') or '-'}</b>\n\n"
        "📅 <b>جدول الأقساط</b>\n"
        f"{rows_text or 'لا يوجد جدول أقساط.'}",
        parse_mode="HTML",
    )

# =========================================================
# PATCH: طلب قرض بمبلغ يختاره المستخدم حسب مجموع العدادات
# =========================================================
from app.services.db import get_user_total_counters_value, get_user_max_loan_amount, create_loan_request

class DirectLoanAmountFlow(StatesGroup):
    amount = State()
    months = State()


def _loan_months_kb():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="6 أشهر - 4%", callback_data="directloan:months:6")],
        [InlineKeyboardButton(text="8 أشهر - 5.5%", callback_data="directloan:months:8")],
        [InlineKeyboardButton(text="10 أشهر - 7%", callback_data="directloan:months:10")],
        [InlineKeyboardButton(text="12 شهر - 9%", callback_data="directloan:months:12")],
        [InlineKeyboardButton(text="15 شهر - 12%", callback_data="directloan:months:15")],
    ])


@router.message(F.text.in_({"💸 طلب قرض مباشر", "🧮 احسب قرضي الآن"}))
async def direct_loan_amount_start(message: Message, state: FSMContext):
    total_counters = await get_user_total_counters_value(message.from_user.id)
    max_loan = await get_user_max_loan_amount(message.from_user.id)

    await state.clear()
    await state.set_state(DirectLoanAmountFlow.amount)

    await message.answer(
        "💳 <b>طلب قرض جديد</b>\n\n"
        f"مجموع عداداتك الاستثمارية: <b>{total_counters:,}</b> نقطة\n"
        f"أعلى قرض مسموح لك: <b>{max_loan:,}</b> نقطة\n\n"
        "اكتب مبلغ القرض الذي تريده بالنقاط.\n"
        "لا يمكن أن يتجاوز أعلى مبلغ مسموح.",
        parse_mode="HTML",
    )


@router.message(DirectLoanAmountFlow.amount)
async def direct_loan_amount_receive(message: Message, state: FSMContext):
    txt = (message.text or "").replace(",", "").strip()
    if not txt.isdigit():
        await message.answer("❌ اكتب مبلغ القرض بالأرقام فقط.")
        return

    amount = int(txt)
    max_loan = await get_user_max_loan_amount(message.from_user.id)

    if amount < 1000:
        await message.answer("❌ أقل مبلغ للقرض هو 1,000 نقطة.")
        return

    if amount > max_loan:
        await message.answer(f"❌ أعلى مبلغ مسموح لك هو {max_loan:,} نقطة.")
        return

    await state.update_data(amount=amount)
    await state.set_state(DirectLoanAmountFlow.months)

    await message.answer(
        f"✅ مبلغ القرض المطلوب: <b>{amount:,}</b> نقطة\n\n"
        "اختر خطة السداد:",
        reply_markup=_loan_months_kb(),
        parse_mode="HTML",
    )


@router.callback_query(DirectLoanAmountFlow.months, F.data.startswith("directloan:months:"))
async def direct_loan_months_receive(callback: CallbackQuery, state: FSMContext):
    months = int(callback.data.split(":")[-1])
    data = await state.get_data()
    amount = int(data.get("amount") or 0)

    ok, msg, loan_id = await create_loan_request(
        user_id=callback.from_user.id,
        months=months,
        requested_amount=amount,
    )

    await state.clear()

    if not ok:
        await callback.message.answer(f"❌ {msg}")
        await callback.answer()
        return

    await callback.message.answer(
        f"✅ تم إرسال طلب القرض #{loan_id} للمالك.\n\n"
        f"المبلغ المطلوب: {amount:,} نقطة\n"
        f"مدة السداد: {months} شهر"
    )

    await callback.bot.send_message(
        ADMIN_ID,
        f"💳 <b>طلب قرض جديد #{loan_id}</b>\n\n"
        f"المستخدم: <b>{callback.from_user.full_name}</b>\n"
        f"ID: <code>{callback.from_user.id}</code>\n"
        f"Username: @{callback.from_user.username or 'لا يوجد'}\n\n"
        f"المبلغ المطلوب: <b>{amount:,}</b> نقطة\n"
        f"مدة السداد: <b>{months}</b> شهر",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [
                InlineKeyboardButton(text="✅ قبول القرض", callback_data=f"admin:loan:approve:{loan_id}"),
                InlineKeyboardButton(text="❌ رفض القرض", callback_data=f"admin:loan:reject:{loan_id}"),
            ],
            [InlineKeyboardButton(text="💬 مراسلة المستخدم", url=f"tg://user?id={callback.from_user.id}")],
        ]),
    )

    await callback.answer()
