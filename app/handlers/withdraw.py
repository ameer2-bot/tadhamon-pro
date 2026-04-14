from __future__ import annotations

from html import escape

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import Message

from app.keyboards import main_menu, withdraw_menu
from app.services.db import (
    create_withdraw_order,
    deduct_balance,
    get_active_loan,
    get_pending_withdrawal,
    get_setting,
    get_user,
)

router = Router()

ADMIN_ID = 6801424999

MIN_WITHDRAW_POINTS = 50_000
POINTS_PER_USD = 5_000
IQD_PER_USD = 1320

WITHDRAW_TEXTS = {"📤 السحب", "📤 طلب سحب", "📤 طلب سحب جديد"}
WITHDRAW_INFO_TEXTS = {"💳 وسائل السحب"}
WITHDRAW_STATUS_TEXTS = {"📜 حالة السحب"}
WITHDRAW_RULES_TEXTS = {"📋 شروط السحب"}

BACK_TEXTS = {"⬅️ رجوع", "⬅️ رجوع للقائمة الرئيسية", "رجوع"}
CANCEL_TEXTS = {"إلغاء", "الغاء", "❌ إلغاء", "❌ إلغاء العملية", "/cancel"}

METHOD_ZAIN_TEXTS = {"1", "زين", "زين كاش", "💚 زين كاش"}
METHOD_MASTER_TEXTS = {"2", "ماستر", "ماستر كارد", "💳 ماستر كارد"}


class WithdrawStates(StatesGroup):
    waiting_amount = State()
    waiting_method = State()
    waiting_details = State()


def _is_admin(user_id: int) -> bool:
    try:
        return int(user_id) == int(ADMIN_ID)
    except Exception:
        return False


def _to_int(value, default: int = 0) -> int:
    try:
        return int(value or 0)
    except Exception:
        return default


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


def _safe_get(row, key: str, default=0):
    try:
        return row[key]
    except Exception:
        return default


def _safe_text(value: object, default: str = "غير محدد") -> str:
    text = str(value or "").strip()
    return escape(text) if text else default


def _available_balance(balance: int, locked_balance: int) -> int:
    value = _to_int(balance) - _to_int(locked_balance)
    return value if value > 0 else 0


def _is_back_text(text: str) -> bool:
    return str(text or "").strip() in BACK_TEXTS


def _is_cancel_text(text: str) -> bool:
    return str(text or "").strip() in CANCEL_TEXTS


def _main_menu_for(message: Message):
    is_admin = _is_admin(message.from_user.id) if message.from_user else False
    return main_menu(is_admin=is_admin)


def _withdraw_menu_for(message: Message):
    is_admin = _is_admin(message.from_user.id) if message.from_user else False
    return withdraw_menu(is_admin=is_admin)


async def _get_min_withdraw_points() -> int:
    try:
        value = await get_setting("withdraw_min_points", None)
        points = _to_int(value)
        if points > 0:
            return points
    except Exception:
        pass

    try:
        value = await get_setting("min_withdraw_points", MIN_WITHDRAW_POINTS)
        points = _to_int(value)
        return points if points > 0 else MIN_WITHDRAW_POINTS
    except Exception:
        return MIN_WITHDRAW_POINTS


def _build_intro() -> str:
    return (
        "📤 <b>مركز السحب الذكي</b>\n\n"
        "مرحبًا بك في قسم السحب داخل <b>التضامن</b>.\n"
        "هنا يمكنك مراجعة أهليتك الحالية، معرفة رصيدك المتاح، "
        "والاطلاع على الشروط والوسائل المعتمدة قبل إرسال الطلب."
    )


def _build_balance_section(balance: int, locked_balance: int, available_balance: int) -> str:
    return (
        "━━━━━━━━━━━━━━━\n"
        "<b>💳 وضع رصيدك الحالي</b>\n\n"
        f"• <b>الرصيد الحالي:</b> {_fmt_points(balance)} نقطة | {_fmt_usd(balance)} | {_fmt_iqd(balance)}\n"
        f"• <b>الرصيد المحجوز:</b> {_fmt_points(locked_balance)} نقطة | {_fmt_usd(locked_balance)} | {_fmt_iqd(locked_balance)}\n"
        f"• <b>الرصيد المتاح للسحب:</b> {_fmt_points(available_balance)} نقطة | {_fmt_usd(available_balance)} | {_fmt_iqd(available_balance)}"
    )


def _build_conditions_section(min_withdraw_points: int) -> str:
    return (
        "━━━━━━━━━━━━━━━\n"
        "<b>📋 شروط السحب الحالية</b>\n\n"
        f"• <b>الحد الأدنى للسحب:</b> {_fmt_points(min_withdraw_points)} نقطة | {_fmt_usd(min_withdraw_points)}\n"
        "• يجب أن لا يوجد <b>طلب سحب مفتوح</b>\n"
        "• يجب أن لا يوجد <b>قرض نشط أو مبلغ متأخر</b> يمنع السحب\n"
        "• يتم الاعتماد على <b>الرصيد المتاح</b> وليس الرصيد الكلي فقط"
    )


def _build_methods_section() -> str:
    return (
        "━━━━━━━━━━━━━━━\n"
        "<b>💸 وسائل السحب المعتمدة</b>\n\n"
        "• <b>زين كاش</b>\n"
        "• <b>ماستر كارد</b>\n\n"
        "سيتم اختيار الوسيلة داخل نموذج السحب النهائي."
    )


def _build_status_section(
    available_balance: int,
    min_withdraw_points: int,
    has_pending_withdrawal: bool,
    has_active_loan: bool,
) -> str:
    eligible = (
        available_balance >= min_withdraw_points
        and not has_pending_withdrawal
        and not has_active_loan
    )

    status_text = "✅ <b>مؤهل مبدئيًا للسحب</b>" if eligible else "⏳ <b>غير مؤهل حاليًا للسحب</b>"

    notes: list[str] = []

    if available_balance < min_withdraw_points:
        needed = min_withdraw_points - available_balance
        notes.append(f"• <b>المتبقي للوصول إلى الحد الأدنى:</b> {_fmt_points(needed)} نقطة")

    if has_pending_withdrawal:
        notes.append("• لديك <b>طلب سحب مفتوح</b> بالفعل، ولا يمكن فتح طلب جديد حاليًا")

    if has_active_loan:
        notes.append("• لديك <b>قرض أو التزام نشط</b> يمنع السحب حسب نظام التضامن")

    if not notes:
        notes.append("• حسابك مستوفٍ للشروط الأساسية الحالية للدخول إلى مرحلة إنشاء الطلب")

    return (
        "━━━━━━━━━━━━━━━\n"
        "<b>📌 حالتك الحالية</b>\n\n"
        f"• <b>النتيجة:</b> {status_text}\n"
        + "\n".join(notes)
    )


def _build_smart_tip(
    available_balance: int,
    min_withdraw_points: int,
    has_pending_withdrawal: bool,
    has_active_loan: bool,
) -> str:
    if has_pending_withdrawal:
        return (
            "🧠 <b>توجيه ذكي</b>\n\n"
            "بما أن لديك طلب سحب قيد المعالجة، الأفضل الآن متابعة حالته وعدم إنشاء أي عملية جديدة حتى يتم حسمه."
        )

    if has_active_loan:
        return (
            "🧠 <b>توجيه ذكي</b>\n\n"
            "حسابك مرتبط حاليًا بقرض أو التزام نشط، لذلك الأفضل مراجعة قسم القروض أولًا ومعرفة ما المطلوب قبل محاولة السحب."
        )

    if available_balance < 10_000:
        return (
            "🧠 <b>توجيه ذكي</b>\n\n"
            "رصيدك المتاح ما زال في مرحلة البداية. ركّز الآن على الهدية اليومية والإحالات والأرباح الاستثمارية لبناء رصيد أسرع."
        )

    if available_balance < min_withdraw_points:
        needed = min_withdraw_points - available_balance
        return (
            "🧠 <b>توجيه ذكي</b>\n\n"
            f"أنت بحاجة إلى <b>{_fmt_points(needed)}</b> نقطة إضافية للوصول إلى الحد الأدنى للسحب. "
            "يمكنك دعم رصيدك عبر الاستثمار أو النشاط اليومي أو الإحالات."
        )

    return (
        "🧠 <b>توجيه ذكي</b>\n\n"
        "أنت قريب من إنشاء طلب سحب ناجح. جهّز وسيلة السحب والبيانات بشكل صحيح ثم أكمل الطلب."
    )


def _build_footer() -> str:
    return (
        "━━━━━━━━━━━━━━━\n"
        "<b>⚙️ ملاحظة مهمة</b>\n\n"
        "عند إنشاء طلب السحب يتم حجز المبلغ تلقائيًا من رصيدك، "
        "ويتم إرسال الطلب إلى الإدارة للمراجعة والمتابعة داخل النظام.\n\n"
        "🚀 السحب في التضامن مصمم ليكون واضحًا، منظمًا، وآمنًا للمستخدم."
    )


def _build_methods_details_text(min_withdraw_points: int) -> str:
    return (
        "💳 <b>تفاصيل وسائل السحب</b>\n\n"
        "• <b>زين كاش</b>\n"
        "مناسبة للسحب المحلي والتحويل السريع داخل العراق حسب توفر الخدمة.\n\n"
        "• <b>ماستر كارد</b>\n"
        "مناسبة للمستخدمين الذين يفضلون استلام السحب على البطاقة.\n\n"
        f"📌 <b>الحد الأدنى للسحب:</b> {_fmt_points(min_withdraw_points)} نقطة\n"
        "📌 عند إنشاء الطلب، تختار الوسيلة وتدخل البيانات الخاصة بها."
    )


def _build_status_details_text(pending_withdrawal) -> str:
    if not pending_withdrawal:
        return (
            "📜 <b>حالة السحب</b>\n\n"
            "لا يوجد لديك طلب سحب مفتوح حاليًا.\n"
            "📌 عند إنشاء طلب جديد، ستظهر حالته هنا بشكل واضح."
        )

    order_id = _to_int(_safe_get(pending_withdrawal, "id", 0))
    amount = _to_int(_safe_get(pending_withdrawal, "amount", 0))
    points = _to_int(_safe_get(pending_withdrawal, "points", amount))
    method = _safe_text(_safe_get(pending_withdrawal, "method", "غير محدد"), "غير محدد")
    status = _safe_text(_safe_get(pending_withdrawal, "status", "pending"), "pending")
    created_at = _safe_text(_safe_get(pending_withdrawal, "created_at", "غير محدد"), "غير محدد")

    return (
        "📜 <b>حالة السحب الحالية</b>\n\n"
        f"• <b>رقم الطلب:</b> #{order_id}\n"
        f"• <b>المبلغ:</b> {_fmt_points(amount)} نقطة\n"
        f"• <b>النقاط المسجلة:</b> {_fmt_points(points)} نقطة\n"
        f"• <b>وسيلة السحب:</b> {method}\n"
        f"• <b>الحالة:</b> {status}\n"
        f"• <b>وقت الإنشاء:</b> {created_at}\n\n"
        "📌 لا يمكن فتح طلب جديد ما دام هذا الطلب ما زال مفتوحًا."
    )


def _build_rules_details_text(min_withdraw_points: int) -> str:
    return (
        "📋 <b>شروط السحب التفصيلية</b>\n\n"
        f"• <b>الحد الأدنى الحالي للسحب:</b> {_fmt_points(min_withdraw_points)} نقطة\n"
        "• يجب أن يكون <b>الرصيد المتاح</b> كافيًا\n"
        "• الرصيد المحجوز لا يُحتسب ضمن السحب\n"
        "• وجود قرض نشط أو مبلغ متأخر قد يمنع السحب\n"
        "• وجود طلب سحب مفتوح يمنع إنشاء طلب جديد\n"
        "• يتم حجز المبلغ فور إنشاء الطلب النهائي\n\n"
        "🧠 الالتزام بهذه الشروط يجعل السحب أوضح وأسرع وأكثر أمانًا."
    )


def _build_enter_amount_text(min_withdraw_points: int, available_balance: int) -> str:
    return (
        "💰 <b>إدخال مبلغ السحب</b>\n\n"
        f"• <b>الحد الأدنى الحالي:</b> {_fmt_points(min_withdraw_points)} نقطة\n"
        f"• <b>رصيدك المتاح للسحب:</b> {_fmt_points(available_balance)} نقطة\n\n"
        "أرسل الآن مبلغ السحب بالنقاط.\n"
        "للإلغاء اكتب: <b>❌ إلغاء العملية</b>"
    )


def _build_choose_method_text(amount: int) -> str:
    return (
        "💳 <b>اختر وسيلة السحب</b>\n\n"
        f"• <b>المبلغ المطلوب:</b> {_fmt_points(amount)} نقطة | {_fmt_usd(amount)}\n\n"
        "أرسل إحدى القيم التالية:\n"
        "• <b>زين كاش</b>\n"
        "• <b>ماستر كارد</b>\n\n"
        "أو أرسل:\n"
        "• <b>1</b> لزين كاش\n"
        "• <b>2</b> لماستر كارد"
    )


def _build_enter_details_text(method: str) -> str:
    if method == "ZainCash":
        hint = "مثال: 07xxxxxxxxx"
        method_text = "زين كاش"
    else:
        hint = "مثال: اسم صاحب البطاقة + آخر أرقام أو أي بيانات مطلوبة"
        method_text = "ماستر كارد"

    return (
        f"✍️ <b>أدخل بيانات {method_text}</b>\n\n"
        f"📌 مثال: {hint}\n\n"
        "أرسل الآن البيانات المطلوبة كما تريد أن تصل للإدارة."
    )


def _build_create_success_text(order_id: int | None, amount: int, method: str) -> str:
    order_text = f"#{_to_int(order_id)}" if order_id else "تم الإنشاء"
    method_text = "زين كاش" if method == "ZainCash" else "ماستر كارد"

    return (
        "✅ <b>تم إنشاء طلب السحب بنجاح</b>\n\n"
        f"• <b>رقم الطلب:</b> {order_text}\n"
        f"• <b>المبلغ:</b> {_fmt_points(amount)} نقطة | {_fmt_usd(amount)}\n"
        f"• <b>وسيلة السحب:</b> {method_text}\n\n"
        "⏳ تم حجز المبلغ من رصيدك وإرسال الطلب إلى الإدارة للمراجعة."
    )


def _build_admin_notify_text(
    user_id: int,
    full_name: str,
    username: str | None,
    amount: int,
    method: str,
    details: str,
) -> str:
    username_text = f"@{escape(username)}" if username else "بدون يوزر"
    method_text = "زين كاش" if method == "ZainCash" else "ماستر كارد"

    return (
        "📤 <b>طلب سحب جديد</b>\n\n"
        f"• <b>الاسم:</b> {escape(full_name)}\n"
        f"• <b>اليوزر:</b> {username_text}\n"
        f"• <b>ID:</b> <code>{user_id}</code>\n"
        f"• <b>المبلغ:</b> {_fmt_points(amount)} نقطة\n"
        f"• <b>الوسيلة:</b> {method_text}\n"
        f"• <b>البيانات:</b> {escape(details)}"
    )


@router.message(F.text.in_(BACK_TEXTS))
async def back_to_main_handler(message: Message, state: FSMContext):
    await state.clear()
    await message.answer(
        "⬅️ تم الرجوع إلى القائمة الرئيسية.",
        reply_markup=_main_menu_for(message),
    )


@router.message(F.text.in_(WITHDRAW_INFO_TEXTS))
async def withdraw_methods_handler(message: Message):
    if not message.from_user:
        return

    min_withdraw_points = await _get_min_withdraw_points()

    await message.answer(
        _build_methods_details_text(min_withdraw_points),
        reply_markup=_withdraw_menu_for(message),
        parse_mode="HTML",
    )


@router.message(F.text.in_(WITHDRAW_STATUS_TEXTS))
async def withdraw_status_handler(message: Message):
    if not message.from_user:
        return

    try:
        pending_withdrawal = await get_pending_withdrawal(message.from_user.id)
    except Exception:
        pending_withdrawal = None

    await message.answer(
        _build_status_details_text(pending_withdrawal),
        reply_markup=_withdraw_menu_for(message),
        parse_mode="HTML",
    )


@router.message(F.text.in_(WITHDRAW_RULES_TEXTS))
async def withdraw_rules_handler(message: Message):
    if not message.from_user:
        return

    min_withdraw_points = await _get_min_withdraw_points()

    await message.answer(
        _build_rules_details_text(min_withdraw_points),
        reply_markup=_withdraw_menu_for(message),
        parse_mode="HTML",
    )


@router.message(F.text.in_(WITHDRAW_TEXTS))
async def withdraw_handler(message: Message, state: FSMContext):
    if not message.from_user:
        return

    user = await get_user(message.from_user.id)
    if not user:
        await message.answer("❌ لم يتم العثور على حسابك. اكتب /start أولاً.")
        return

    min_withdraw_points = await _get_min_withdraw_points()

    balance = _to_int(_safe_get(user, "balance", 0))
    locked_balance = _to_int(_safe_get(user, "locked_balance", 0))
    available_balance = _available_balance(balance, locked_balance)

    try:
        pending_withdrawal = await get_pending_withdrawal(message.from_user.id)
    except Exception:
        pending_withdrawal = None

    try:
        active_loan = await get_active_loan(message.from_user.id)
    except Exception:
        active_loan = None

    has_pending_withdrawal = bool(pending_withdrawal)
    has_active_loan = bool(active_loan)

    text = "\n\n".join(
        [
            _build_intro(),
            _build_balance_section(balance, locked_balance, available_balance),
            _build_conditions_section(min_withdraw_points),
            _build_methods_section(),
            _build_status_section(
                available_balance=available_balance,
                min_withdraw_points=min_withdraw_points,
                has_pending_withdrawal=has_pending_withdrawal,
                has_active_loan=has_active_loan,
            ),
            _build_smart_tip(
                available_balance=available_balance,
                min_withdraw_points=min_withdraw_points,
                has_pending_withdrawal=has_pending_withdrawal,
                has_active_loan=has_active_loan,
            ),
            _build_footer(),
        ]
    )

    await message.answer(
        text,
        reply_markup=_withdraw_menu_for(message),
        parse_mode="HTML",
    )

    if has_pending_withdrawal:
        await message.answer(
            "⛔ لديك طلب سحب مفتوح حاليًا، لذلك لا يمكن إنشاء طلب جديد.",
            reply_markup=_withdraw_menu_for(message),
        )
        return

    if has_active_loan:
        await message.answer(
            "⛔ لديك قرض أو التزام نشط يمنع إنشاء طلب سحب حاليًا.",
            reply_markup=_withdraw_menu_for(message),
        )
        return

    if available_balance < min_withdraw_points:
        await message.answer(
            f"⛔ الحد الأدنى الحالي للسحب هو {_fmt_points(min_withdraw_points)} نقطة، ورصيدك المتاح أقل من ذلك.",
            reply_markup=_withdraw_menu_for(message),
        )
        return

    await state.clear()
    await state.set_state(WithdrawStates.waiting_amount)
    await message.answer(
        _build_enter_amount_text(min_withdraw_points, available_balance),
        reply_markup=_withdraw_menu_for(message),
        parse_mode="HTML",
    )


@router.message(WithdrawStates.waiting_amount)
async def withdraw_amount_handler(message: Message, state: FSMContext):
    if not message.from_user:
        return

    text = (message.text or "").strip()

    if _is_back_text(text):
        await state.clear()
        await message.answer(
            "⬅️ رجعت إلى القائمة الرئيسية.",
            reply_markup=_main_menu_for(message),
        )
        return

    if _is_cancel_text(text):
        await state.clear()
        await message.answer(
            "✅ تم إلغاء عملية السحب.",
            reply_markup=_withdraw_menu_for(message),
        )
        return

    try:
        amount = int(text.replace(",", "").replace(" ", ""))
    except Exception:
        await message.answer("❌ أرسل مبلغ السحب بالأرقام فقط.")
        return

    if amount <= 0:
        await message.answer("❌ يجب أن يكون مبلغ السحب أكبر من صفر.")
        return

    user = await get_user(message.from_user.id)
    if not user:
        await state.clear()
        await message.answer("❌ لم يتم العثور على حسابك. اكتب /start أولاً.")
        return

    min_withdraw_points = await _get_min_withdraw_points()

    balance = _to_int(_safe_get(user, "balance", 0))
    locked_balance = _to_int(_safe_get(user, "locked_balance", 0))
    available_balance = _available_balance(balance, locked_balance)

    if amount < min_withdraw_points:
        await message.answer(
            f"❌ أقل مبلغ مسموح للسحب هو <b>{_fmt_points(min_withdraw_points)}</b> نقطة.",
            parse_mode="HTML",
        )
        return

    if amount > available_balance:
        await message.answer(
            "❌ رصيدك المتاح لا يكفي لهذا السحب.\n\n"
            f"• <b>الرصيد المتاح:</b> {_fmt_points(available_balance)} نقطة\n"
            f"• <b>المبلغ المطلوب:</b> {_fmt_points(amount)} نقطة",
            parse_mode="HTML",
        )
        return

    pending = await get_pending_withdrawal(message.from_user.id)
    if pending:
        await state.clear()
        await message.answer(
            "⛔ لديك طلب سحب مفتوح بالفعل.",
            reply_markup=_withdraw_menu_for(message),
        )
        return

    loan = await get_active_loan(message.from_user.id)
    if loan:
        await state.clear()
        await message.answer(
            "⛔ لديك قرض أو التزام نشط يمنع السحب حاليًا.",
            reply_markup=_withdraw_menu_for(message),
        )
        return

    await state.update_data(amount=amount)
    await state.set_state(WithdrawStates.waiting_method)

    await message.answer(
        _build_choose_method_text(amount),
        reply_markup=_withdraw_menu_for(message),
        parse_mode="HTML",
    )


@router.message(WithdrawStates.waiting_method)
async def withdraw_method_handler(message: Message, state: FSMContext):
    if not message.from_user:
        return

    text = (message.text or "").strip()

    if _is_back_text(text):
        await state.clear()
        await message.answer(
            "⬅️ رجعت إلى القائمة الرئيسية.",
            reply_markup=_main_menu_for(message),
        )
        return

    if _is_cancel_text(text):
        await state.clear()
        await message.answer(
            "✅ تم إلغاء عملية السحب.",
            reply_markup=_withdraw_menu_for(message),
        )
        return

    if text in METHOD_ZAIN_TEXTS:
        method = "ZainCash"
    elif text in METHOD_MASTER_TEXTS:
        method = "MasterCard"
    else:
        await message.answer(
            "❌ اختر وسيلة صحيحة:\n"
            "• زين كاش\n"
            "• ماستر كارد\n"
            "أو أرسل 1 / 2"
        )
        return

    await state.update_data(method=method)
    await state.set_state(WithdrawStates.waiting_details)

    await message.answer(
        _build_enter_details_text(method),
        reply_markup=_withdraw_menu_for(message),
        parse_mode="HTML",
    )


@router.message(WithdrawStates.waiting_details)
async def withdraw_details_handler(message: Message, state: FSMContext):
    if not message.from_user:
        return

    text = (message.text or "").strip()

    if _is_back_text(text):
        await state.clear()
        await message.answer(
            "⬅️ رجعت إلى القائمة الرئيسية.",
            reply_markup=_main_menu_for(message),
        )
        return

    if _is_cancel_text(text):
        await state.clear()
        await message.answer(
            "✅ تم إلغاء عملية السحب.",
            reply_markup=_withdraw_menu_for(message),
        )
        return

    details = text
    if not details:
        await message.answer("❌ أرسل بيانات السحب بشكل صحيح.")
        return

    data = await state.get_data()
    amount = _to_int(data.get("amount"))
    method = str(data.get("method") or "").strip()

    if amount <= 0 or not method:
        await state.clear()
        await message.answer(
            "❌ حدث خلل في بيانات الطلب. ابدأ من جديد.",
            reply_markup=_withdraw_menu_for(message),
        )
        return

    user = await get_user(message.from_user.id)
    if not user:
        await state.clear()
        await message.answer("❌ لم يتم العثور على حسابك. اكتب /start أولاً.")
        return

    pending = await get_pending_withdrawal(message.from_user.id)
    if pending:
        await state.clear()
        await message.answer(
            "⛔ لديك طلب سحب مفتوح بالفعل.",
            reply_markup=_withdraw_menu_for(message),
        )
        return

    loan = await get_active_loan(message.from_user.id)
    if loan:
        await state.clear()
        await message.answer(
            "⛔ لديك قرض أو التزام نشط يمنع السحب حاليًا.",
            reply_markup=_withdraw_menu_for(message),
        )
        return

    balance = _to_int(_safe_get(user, "balance", 0))
    locked_balance = _to_int(_safe_get(user, "locked_balance", 0))
    available_balance = _available_balance(balance, locked_balance)
    min_withdraw_points = await _get_min_withdraw_points()

    if amount < min_withdraw_points or amount > available_balance:
        await state.clear()
        await message.answer(
            "❌ لم يعد مبلغ السحب صالحًا حسب حالتك الحالية. ابدأ العملية من جديد.",
            reply_markup=_withdraw_menu_for(message),
        )
        return

    deduct_ok = await deduct_balance(
        user_id=message.from_user.id,
        amount=amount,
        note=f"حجز مبلغ طلب سحب عبر {method}",
        tx_type="withdraw_hold",
        ref_table="withdraw_orders",
        ref_id=None,
    )
    if not deduct_ok:
        await state.clear()
        await message.answer(
            "❌ تعذر حجز مبلغ السحب من رصيدك. حاول مرة أخرى.",
            reply_markup=_withdraw_menu_for(message),
        )
        return

    order_id = await create_withdraw_order(
        user_id=message.from_user.id,
        amount=amount,
        points=amount,
        method=method,
        wallet_info=details,
        status="pending",
    )

    await state.clear()

    await message.answer(
        _build_create_success_text(order_id, amount, method),
        reply_markup=_withdraw_menu_for(message),
        parse_mode="HTML",
    )

    try:
        await message.bot.send_message(
            ADMIN_ID,
            _build_admin_notify_text(
                user_id=message.from_user.id,
                full_name=str(message.from_user.full_name or "مستخدم"),
                username=message.from_user.username,
                amount=amount,
                method=method,
                details=details,
            ),
            parse_mode="HTML",
        )
    except Exception:
        pass