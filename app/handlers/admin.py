from __future__ import annotations

from datetime import datetime, timedelta, timezone
from html import escape
from typing import Any, Optional

from aiogram import Bot, F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)

from app.keyboards import admin_menu, cancel_menu, main_menu
from app.services.db import (
    add_balance,
    add_force_join_chat,
    approve_loan_request,
    ban_user,
    delete_force_join_chat,
    fetch_all,
    fetch_one,
    get_admin_stats,
    get_force_join_chat,
    get_force_join_chats,
    get_pending_loan_requests,
    get_pending_withdraw_orders,
    get_setting,
    get_user,
    mark_payment_order_failed,
    mark_payment_order_paid,
    mark_withdraw_failed,
    mark_withdraw_paid,
    reject_loan_request,
    set_force_join_chat_enabled,
    set_locked_balance,
    set_setting,
    unban_user,
)

router = Router()

ADMIN_ID = 6801424999
BAGHDAD_TZ = timezone(timedelta(hours=3))

BACK_TEXTS = {"⬅️ رجوع", "رجوع", "عودة", "⬅️ رجوع للقائمة الرئيسية"}
CANCEL_TEXTS = {"إلغاء", "الغاء", "❌ إلغاء", "❌ إلغاء العملية", "/cancel"}
ADMIN_TEXTS = {
    "👑 الأدمن",
    "👑 لوحة الأدمن",
    "/admin",
    "الادمن",
    "أدمن",
    "لوحة الأدمن",
    "لوحة الادمن",
}


# =========================================================
# الحالات
# =========================================================
class AdminStates(StatesGroup):
    waiting_user_lookup_id = State()

    waiting_add_points_user_id = State()
    waiting_add_points_amount = State()

    waiting_deduct_points_user_id = State()
    waiting_deduct_points_amount = State()

    waiting_hold_user_id = State()
    waiting_hold_amount = State()

    waiting_unhold_user_id = State()

    waiting_freeze_user_id = State()
    waiting_unfreeze_user_id = State()

    waiting_ban_user_id = State()
    waiting_unban_user_id = State()

    waiting_broadcast_text = State()

    waiting_dm_user_id = State()
    waiting_dm_text = State()

    waiting_setting_key = State()
    waiting_setting_value = State()

    waiting_support_button_text = State()
    waiting_support_button_url = State()
    waiting_support_publish_type = State()
    waiting_support_publish_hours = State()

    waiting_force_chat_title = State()
    waiting_force_chat_username = State()
    waiting_force_chat_id = State()
    waiting_force_chat_type = State()

    waiting_withdraw_reject_note = State()
    waiting_payment_reject_note = State()
    waiting_loan_reject_note = State()


# =========================================================
# أدوات مساعدة
# =========================================================
def _is_admin(user_id: int) -> bool:
    try:
        return int(user_id) == int(ADMIN_ID)
    except Exception:
        return False


def _to_int(value: Any, default: int = 0) -> int:
    try:
        return int(str(value).strip().replace(",", ""))
    except Exception:
        return default


def _to_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value or 0)
    except Exception:
        return default


def _safe_text(value: Any, default: str = "غير محدد") -> str:
    text = str(value or "").strip()
    return escape(text) if text else default


def _fmt_points(value: Any) -> str:
    return f"{_to_int(value):,}"


def _now_baghdad() -> datetime:
    return datetime.now(BAGHDAD_TZ)


def _is_valid_http_url(url: str) -> bool:
    url = str(url or "").strip().lower()
    return url.startswith("http://") or url.startswith("https://")


def _normalize_username(username: str) -> str:
    username = str(username or "").strip()
    if not username:
        return ""
    if username.startswith("https://t.me/"):
        username = username.replace("https://t.me/", "")
    if username.startswith("http://t.me/"):
        username = username.replace("http://t.me/", "")
    username = username.replace("@", "").strip().strip("/")
    return username


def _row_get(row: Any, key: str, default: Any = None) -> Any:
    try:
        if row is None:
            return default
        return row[key]
    except Exception:
        return default


def _row_has(row: Any, key: str) -> bool:
    try:
        return row is not None and key in row.keys()
    except Exception:
        return False


def _pick_kyc_value(row: Any, *keys: str, default: str = "") -> str:
    for key in keys:
        value = _row_get(row, key, None)
        text = str(value or "").strip()
        if text:
            return text
    return default


def _status_label(status: str | None) -> str:
    mapping = {
        "pending": "⏳ قيد المراجعة",
        "approved": "✅ مقبول",
        "rejected": "❌ مرفوض",
        "needs_resubmission": "🔁 يحتاج إعادة رفع",
        "none": "ℹ️ لا يوجد طلب",
        "active": "✅ نشط",
        "late": "⚠️ متأخر",
        "closed": "✅ مغلق",
    }
    return mapping.get(str(status or "").strip(), _safe_text(status, "غير معروف"))


async def _table_exists(table_name: str) -> bool:
    row = await fetch_one(
        "SELECT name FROM sqlite_master WHERE type='table' AND name = ?",
        table_name,
    )
    return bool(row)


def _admin_inline() -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(text="📊 الإحصائيات", callback_data="admin:stats"),
            InlineKeyboardButton(text="🔎 بحث مستخدم", callback_data="admin:user_lookup"),
        ],
        [
            InlineKeyboardButton(text="➕ إضافة نقاط", callback_data="admin:add_points"),
            InlineKeyboardButton(text="➖ خصم نقاط", callback_data="admin:deduct_points"),
        ],
        [
            InlineKeyboardButton(text="🔒 حجز رصيد", callback_data="admin:hold_balance"),
            InlineKeyboardButton(text="🔓 فك الحجز", callback_data="admin:unhold_balance"),
        ],
        [
            InlineKeyboardButton(text="🧊 تجميد كامل", callback_data="admin:freeze_user"),
            InlineKeyboardButton(text="🔥 فك التجميد", callback_data="admin:unfreeze_user"),
        ],
        [
            InlineKeyboardButton(text="⛔ حظر مستخدم", callback_data="admin:ban_user"),
            InlineKeyboardButton(text="✅ إلغاء الحظر", callback_data="admin:unban_user"),
        ],
        [
            InlineKeyboardButton(text="📣 إذاعة جماعية", callback_data="admin:broadcast"),
            InlineKeyboardButton(text="📝 رسالة لمستخدم", callback_data="admin:dm_user"),
        ],
        [
            InlineKeyboardButton(text="📤 إدارة السحب", callback_data="admin:withdraws"),
            InlineKeyboardButton(text="💳 طلبات شراء النقاط", callback_data="admin:payments"),
        ],
        [
            InlineKeyboardButton(text="💳 عرض القروض", callback_data="admin:loans"),
            InlineKeyboardButton(text="🏦 عرض الاستثمار", callback_data="admin:invest"),
        ],
        [
            InlineKeyboardButton(text="🔗 تعديل رابط", callback_data="admin:link_settings"),
            InlineKeyboardButton(text="📡 القنوات الإجبارية", callback_data="admin:force_join"),
        ],
        [
            InlineKeyboardButton(text="⚙️ تعديل إعداد", callback_data="admin:settings"),
            InlineKeyboardButton(text="🪪 طلبات التوثيق", callback_data="admin:kyc"),
        ],
        [
            InlineKeyboardButton(text="📊 إدارة سوق النقاط", callback_data="admin:market"),
        ],
        [
            InlineKeyboardButton(text="🏠 القائمة الرئيسية", callback_data="admin:main_menu"),
        ],
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _back_open_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="⬅️ رجوع", callback_data="admin:open")]]
    )


def _link_settings_kb() -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(text="✏️ نص الزر", callback_data="admin:link_set_text"),
            InlineKeyboardButton(text="🔗 رابط الزر", callback_data="admin:link_set_url"),
        ],
        [
            InlineKeyboardButton(text="📢 نوع النشر", callback_data="admin:link_set_publish_type"),
            InlineKeyboardButton(text="⏰ وقت النشر", callback_data="admin:link_set_publish_hours"),
        ],
        [
            InlineKeyboardButton(text="✅ تفعيل الزر", callback_data="admin:link_enable"),
            InlineKeyboardButton(text="⛔ تعطيل الزر", callback_data="admin:link_disable"),
        ],
        [
            InlineKeyboardButton(text="👁️ عرض الإعدادات", callback_data="admin:link_preview"),
        ],
        [
            InlineKeyboardButton(text="⬅️ رجوع", callback_data="admin:open"),
        ],
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _force_join_kb() -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(text="➕ إضافة قناة/مجموعة", callback_data="admin:force_add"),
            InlineKeyboardButton(text="📋 عرض الكل", callback_data="admin:force_list"),
        ],
        [
            InlineKeyboardButton(text="✅ تفعيل الإجباري", callback_data="admin:force_toggle_on"),
            InlineKeyboardButton(text="⛔ تعطيل الإجباري", callback_data="admin:force_toggle_off"),
        ],
        [
            InlineKeyboardButton(text="⬅️ رجوع", callback_data="admin:open"),
        ],
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _force_join_manage_item_kb(item_id: int, enabled: int) -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(
                text="✅ تعطيل" if enabled else "✅ تفعيل",
                callback_data=f"admin:force_switch:{item_id}:{0 if enabled else 1}",
            ),
            InlineKeyboardButton(text="🗑️ حذف", callback_data=f"admin:force_delete:{item_id}"),
        ],
        [
            InlineKeyboardButton(text="⬅️ رجوع", callback_data="admin:force_list"),
        ],
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _withdraw_item_kb(order_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="✅ قبول", callback_data=f"admin:withdraw_paid:{order_id}"),
                InlineKeyboardButton(text="❌ رفض", callback_data=f"admin:withdraw_fail:{order_id}"),
            ],
            [InlineKeyboardButton(text="⬅️ رجوع", callback_data="admin:withdraws")],
        ]
    )


def _payment_item_kb(payment_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="✅ قبول", callback_data=f"admin:payment_paid:{payment_id}"),
                InlineKeyboardButton(text="❌ رفض", callback_data=f"admin:payment_fail:{payment_id}"),
            ],
            [InlineKeyboardButton(text="⬅️ رجوع", callback_data="admin:payments")],
        ]
    )


def _loan_item_kb(loan_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="✅ موافقة", callback_data=f"admin:loan_approve:{loan_id}"),
                InlineKeyboardButton(text="❌ رفض", callback_data=f"admin:loan_reject:{loan_id}"),
            ],
            [InlineKeyboardButton(text="⬅️ رجوع", callback_data="admin:loans")],
        ]
    )


def _kyc_item_kb(request_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="فتح أدوات التوثيق", callback_data=f"kycadmin:approve:{request_id}")],
            [InlineKeyboardButton(text="⬅️ رجوع", callback_data="admin:kyc")],
        ]
    )


async def _admin_required(target: Message | CallbackQuery) -> bool:
    user = target.from_user
    if not user or not _is_admin(user.id):
        if isinstance(target, CallbackQuery):
            await target.answer("هذا القسم للمالك فقط", show_alert=True)
        else:
            await target.answer("هذا القسم للمالك فقط")
        return False
    return True


async def _get_admin_stats_text() -> str:
    stats = await get_admin_stats()
    total_users = _to_int(stats.get("users_count"))
    total_balances = _to_int(stats.get("total_balances"))
    total_locked = _to_int(stats.get("total_locked"))
    pending_withdraws = _to_int(stats.get("pending_withdraws"))
    active_loans = _to_int(stats.get("active_loans"))
    pending_loans = _to_int(stats.get("pending_loans"))
    verified_users = _to_int(stats.get("verified_users"))
    pending_kyc = _to_int(stats.get("pending_kyc"))

    invest_row = await fetch_one(
        "SELECT COUNT(*) AS c, COALESCE(SUM(active_value),0) AS s FROM counters WHERE active_value > 0"
    )
    payment_row = await fetch_one(
        "SELECT COUNT(*) AS c FROM payment_orders WHERE status = 'pending'"
    )
    payment_done_row = await fetch_one(
        "SELECT COUNT(*) AS c FROM wallet_transactions WHERE tx_type = 'payment_credit'"
    )

    active_counters = _to_int(_row_get(invest_row, "c"))
    counters_total = _to_int(_row_get(invest_row, "s"))
    pending_payments = _to_int(_row_get(payment_row, "c"))
    total_payments_done = _to_int(_row_get(payment_done_row, "c"))

    return (
        "👑 <b>إحصائيات لوحة الأدمن</b>\n\n"
        f"👥 المستخدمون: <b>{total_users:,}</b>\n"
        f"💰 إجمالي الأرصدة: <b>{total_balances:,}</b> نقطة\n"
        f"🔒 إجمالي الرصيد المحجوز: <b>{total_locked:,}</b> نقطة\n"
        f"🏦 العدادات الفعالة: <b>{active_counters:,}</b>\n"
        f"📈 مجموع قيم العدادات: <b>{counters_total:,}</b> نقطة\n"
        f"📤 طلبات السحب المعلقة: <b>{pending_withdraws:,}</b>\n"
        f"💳 طلبات الشراء المعلقة: <b>{pending_payments:,}</b>\n"
        f"🏦 القروض النشطة: <b>{active_loans:,}</b>\n"
        f"🧾 طلبات القروض المعلقة: <b>{pending_loans:,}</b>\n"
        f"🪪 المستخدمون الموثقون: <b>{verified_users:,}</b>\n"
        f"🕵️ طلبات التوثيق المعلقة: <b>{pending_kyc:,}</b>\n"
        f"💵 عمليات شحن مكتملة: <b>{total_payments_done:,}</b>\n\n"
        f"🕒 وقت القراءة: <b>{escape(_now_baghdad().strftime('%Y-%m-%d %I:%M %p'))}</b>"
    )


async def _get_support_settings_text() -> str:
    enabled = _to_int(await get_setting("support_button_enabled", 1), 1)
    text = _safe_text(await get_setting("support_button_text", "🌐 رابط الدعم"), "🌐 رابط الدعم")
    url = _safe_text(await get_setting("support_button_url", "غير مضبوط"), "غير مضبوط")
    publish_type_raw = str(await get_setting("support_publish_type", "always") or "always").strip().lower()
    publish_hours = _to_int(await get_setting("support_publish_hours", 24), 24)

    mode_map = {
        "always": "دائم",
        "scheduled": "مجدول",
        "manual": "يدوي",
    }
    mode_label = mode_map.get(publish_type_raw, publish_type_raw)

    return (
        "🔗 <b>إعدادات زر الرابط</b>\n\n"
        f"الحالة: <b>{'مفعل' if enabled else 'معطل'}</b>\n"
        f"نص الزر: <b>{text}</b>\n"
        f"الرابط: <b>{url}</b>\n"
        f"نوع النشر: <b>{mode_label}</b>\n"
        f"وقت النشر/التكرار: <b>كل {publish_hours} ساعة</b>\n\n"
        "ملاحظة:\n"
        "- دائم: يظهر الزر دائماً.\n"
        "- مجدول: يظهر حسب الوقت المحدد.\n"
        "- يدوي: لا يظهر إلا إذا استدعيته من الكود."
    )


async def _get_force_join_text() -> str:
    enabled = _to_int(await get_setting("force_join_enabled", 0), 0)
    rows = await get_force_join_chats(enabled_only=False)

    lines = [
        "📡 <b>إدارة الانضمام الإجباري</b>",
        "",
        f"الحالة العامة: <b>{'مفعلة' if enabled else 'متوقفة'}</b>",
        f"عدد القنوات/المجموعات: <b>{len(rows)}</b>",
        "",
    ]

    if not rows:
        lines.append("لا يوجد أي قناة أو مجموعة مضافة حالياً.")
    else:
        for row in rows:
            username = _safe_text(_row_get(row, "username"), "—")
            title = _safe_text(_row_get(row, "title"), "غير معروف")
            chat_id = _safe_text(_row_get(row, "chat_id"), "—")
            ctype = "قناة" if str(_row_get(row, "chat_type")) == "channel" else "مجموعة"
            state = "مفعلة" if _to_int(_row_get(row, "is_enabled")) else "معطلة"
            lines.append(
                f"• <b>#{_to_int(_row_get(row, 'id'))}</b> | {title}\n"
                f"  النوع: {ctype} | الحالة: {state}\n"
                f"  اليوزر: {('@' + username) if username != '—' else '—'}\n"
                f"  chat_id: <code>{chat_id}</code>"
            )
    return "\n".join(lines)


async def build_support_link_keyboard() -> Optional[InlineKeyboardMarkup]:
    enabled = _to_int(await get_setting("support_button_enabled", 1), 1)
    if not enabled:
        return None

    text = str(await get_setting("support_button_text", "🌐 رابط الدعم") or "🌐 رابط الدعم").strip()
    url = str(await get_setting("support_button_url", "") or "").strip()
    publish_type = str(await get_setting("support_publish_type", "always") or "always").strip().lower()
    publish_hours = max(1, _to_int(await get_setting("support_publish_hours", 24), 24))

    if not _is_valid_http_url(url):
        return None

    if publish_type == "manual":
        return None

    if publish_type == "scheduled":
        now = _now_baghdad()
        total_minutes = now.hour * 60 + now.minute
        cycle = publish_hours * 60
        if cycle > 0:
            pos = total_minutes % cycle
            if pos > 10:
                return None

    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text=text, url=url)]]
    )


async def get_enabled_force_join_items() -> list[dict[str, Any]]:
    enabled = _to_int(await get_setting("force_join_enabled", 0), 0)
    if not enabled:
        return []
    rows = await get_force_join_chats(enabled_only=True)
    return list(rows or [])


async def check_force_join_for_user(bot: Bot, user_id: int) -> tuple[bool, list[dict[str, Any]]]:
    items = await get_enabled_force_join_items()
    if not items:
        return True, []

    missing: list[dict[str, Any]] = []
    for item in items:
        chat_ref = _row_get(item, "chat_id") or _row_get(item, "username")
        if not chat_ref:
            missing.append(dict(item))
            continue

        try:
            if str(chat_ref).lstrip("-").isdigit():
                member = await bot.get_chat_member(chat_id=int(str(chat_ref)), user_id=user_id)
            else:
                member = await bot.get_chat_member(
                    chat_id=f"@{_normalize_username(str(chat_ref))}",
                    user_id=user_id,
                )

            status = str(getattr(member, "status", "")).lower()
            if status not in {"member", "administrator", "creator"}:
                missing.append(dict(item))
        except Exception:
            missing.append(dict(item))

    return len(missing) == 0, missing


async def send_force_join_notice(message: Message, missing: list[dict[str, Any]]) -> None:
    rows: list[list[InlineKeyboardButton]] = []

    for item in missing:
        title = _safe_text(item.get("title"), "الانضمام")
        username = _normalize_username(str(item.get("username") or ""))
        if username:
            rows.append([
                InlineKeyboardButton(text=f"📌 {title}", url=f"https://t.me/{username}")
            ])

    rows.append([
        InlineKeyboardButton(text="✅ تحققت من الاشتراك", callback_data="admin:force_recheck_user")
    ])

    kb = InlineKeyboardMarkup(inline_keyboard=rows)
    await message.answer(
        "🚫 <b>يجب عليك الاشتراك أولاً</b>\n\n"
        "للاستمرار داخل البوت، اشترك في القنوات/المجموعات التالية ثم اضغط على زر التحقق.",
        reply_markup=kb,
    )


async def ensure_user_passed_force_join(message: Message, bot: Bot) -> bool:
    ok, missing = await check_force_join_for_user(bot, message.from_user.id)
    if ok:
        return True
    await send_force_join_notice(message, missing)
    return False


# =========================================================
# أوامر الدخول
# =========================================================
@router.message(Command("admin"))
async def admin_command(message: Message, state: FSMContext) -> None:
    if not await _admin_required(message):
        return
    await state.clear()
    await message.answer(
        "👑 <b>لوحة تحكم المالك</b>\n\nاختر القسم الذي تريد إدارته:",
        reply_markup=_admin_inline(),
    )


@router.message(F.text.in_(ADMIN_TEXTS))
async def admin_from_menu(message: Message, state: FSMContext) -> None:
    await admin_command(message, state)


@router.message(F.text == "📊 إحصائيات البوت")
async def admin_from_reply_stats(message: Message) -> None:
    if not await _admin_required(message):
        return
    await message.answer(await _get_admin_stats_text(), reply_markup=admin_menu(message.from_user.id))


@router.message(F.text == "⬅️ رجوع للقائمة الرئيسية")
async def back_to_main_menu(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer("تم الرجوع للقائمة الرئيسية.", reply_markup=main_menu(message.from_user.id))


@router.message(F.text.in_(CANCEL_TEXTS))
async def cancel_any_admin_action(message: Message, state: FSMContext) -> None:
    if not _is_admin(message.from_user.id):
        return
    await state.clear()
    await message.answer("تم إلغاء العملية.", reply_markup=admin_menu(message.from_user.id))


# =========================================================
# واجهة الأدمن الرئيسية
# =========================================================
@router.callback_query(F.data == "admin:open")
async def admin_open_cb(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _admin_required(callback):
        return
    await state.clear()
    await callback.message.edit_text(
        "👑 <b>لوحة تحكم المالك</b>\n\nاختر القسم الذي تريد إدارته:",
        reply_markup=_admin_inline(),
    )
    await callback.answer()


@router.callback_query(F.data == "admin:main_menu")
async def admin_main_menu_cb(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _admin_required(callback):
        return
    await state.clear()
    await callback.message.answer(
        "🏠 تم الرجوع للقائمة الرئيسية.",
        reply_markup=main_menu(callback.from_user.id),
    )
    await callback.answer()


# =========================================================
# الإحصائيات
# =========================================================
@router.callback_query(F.data == "admin:stats")
async def admin_stats_cb(callback: CallbackQuery) -> None:
    if not await _admin_required(callback):
        return
    await callback.message.edit_text(
        await _get_admin_stats_text(),
        reply_markup=_back_open_kb(),
    )
    await callback.answer()


# =========================================================
# البحث عن مستخدم
# =========================================================
@router.callback_query(F.data == "admin:user_lookup")
async def admin_user_lookup_start(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _admin_required(callback):
        return
    await state.set_state(AdminStates.waiting_user_lookup_id)
    await callback.message.answer(
        "🔎 أرسل ID المستخدم الذي تريد عرض معلوماته.",
        reply_markup=cancel_menu(callback.from_user.id),
    )
    await callback.answer()


@router.message(F.text == "👤 الدخول على مستخدم")
async def admin_user_lookup_reply(message: Message, state: FSMContext) -> None:
    if not await _admin_required(message):
        return
    await state.set_state(AdminStates.waiting_user_lookup_id)
    await message.answer("🔎 أرسل ID المستخدم.", reply_markup=cancel_menu(message.from_user.id))


@router.message(AdminStates.waiting_user_lookup_id)
async def admin_user_lookup_finish(message: Message, state: FSMContext) -> None:
    if not await _admin_required(message):
        return

    user_id = _to_int(message.text)
    if user_id <= 0:
        await message.answer("أرسل ID صحيح.")
        return

    row = await get_user(user_id)
    if not row:
        await message.answer("لم يتم العثور على هذا المستخدم.")
        return

    counter = await fetch_one("SELECT * FROM counters WHERE user_id = ?", user_id)
    referrals = await fetch_one("SELECT COUNT(*) AS c FROM referrals WHERE inviter_id = ?", user_id)
    active_loan = await fetch_one(
        "SELECT id, status, remaining_amount, late_amount FROM loans WHERE user_id = ? AND status IN ('pending','active','late') ORDER BY id DESC LIMIT 1",
        user_id,
    )

    await state.clear()
    username = str(_row_get(row, "username", "") or "").strip()
    username_text = f"@{escape(username)}" if username else "بدون"

    txt = (
        "👤 <b>بيانات المستخدم</b>\n\n"
        f"الاسم: <b>{_safe_text(_row_get(row, 'full_name') or _row_get(row, 'username'), 'غير معروف')}</b>\n"
        f"المعرف: <code>{_to_int(_row_get(row, 'user_id'))}</code>\n"
        f"اليوزر: <b>{username_text}</b>\n"
        f"الرصيد: <b>{_fmt_points(_row_get(row, 'balance'))}</b> نقطة\n"
        f"المحجوز: <b>{_fmt_points(_row_get(row, 'locked_balance'))}</b> نقطة\n"
        f"الإيداعات: <b>{_fmt_points(_row_get(row, 'total_deposit'))}</b>\n"
        f"السحوبات: <b>{_fmt_points(_row_get(row, 'total_withdraw'))}</b>\n"
        f"الأرباح: <b>{_fmt_points(_row_get(row, 'total_profit'))}</b>\n"
        f"الإجمالي المستثمر: <b>{_fmt_points(_row_get(row, 'total_invested'))}</b>\n"
        f"العداد الفعال: <b>{_fmt_points(_row_get(counter, 'active_value'))}</b>\n"
        f"الإحالات: <b>{_fmt_points(_row_get(referrals, 'c'))}</b>\n"
        f"الحظر: <b>{'نعم' if _to_int(_row_get(row, 'is_banned')) else 'لا'}</b>\n"
        f"التوثيق: <b>{_status_label(str(_row_get(row, 'kyc_status', 'none')))}</b>\n"
    )

    if active_loan:
        txt += (
            "\n"
            f"القرض الحالي: <b>#{_to_int(_row_get(active_loan, 'id'))}</b>\n"
            f"الحالة: <b>{_status_label(str(_row_get(active_loan, 'status')))}</b>\n"
            f"المتبقي: <b>{_fmt_points(_row_get(active_loan, 'remaining_amount'))}</b>\n"
            f"المتأخر: <b>{_fmt_points(_row_get(active_loan, 'late_amount'))}</b>\n"
        )

    await message.answer(txt, reply_markup=admin_menu(message.from_user.id))


# =========================================================
# إضافة نقاط
# =========================================================
@router.callback_query(F.data == "admin:add_points")
async def admin_add_points_start(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _admin_required(callback):
        return
    await state.set_state(AdminStates.waiting_add_points_user_id)
    await callback.message.answer("➕ أرسل ID المستخدم لإضافة النقاط.", reply_markup=cancel_menu(callback.from_user.id))
    await callback.answer()


@router.message(F.text == "➕ إضافة نقاط")
async def admin_add_points_reply(message: Message, state: FSMContext) -> None:
    if not await _admin_required(message):
        return
    await state.set_state(AdminStates.waiting_add_points_user_id)
    await message.answer("➕ أرسل ID المستخدم.", reply_markup=cancel_menu(message.from_user.id))


@router.message(AdminStates.waiting_add_points_user_id)
async def admin_add_points_user(message: Message, state: FSMContext) -> None:
    if not await _admin_required(message):
        return

    user_id = _to_int(message.text)
    if user_id <= 0:
        await message.answer("ID غير صحيح.")
        return

    await state.update_data(target_user_id=user_id)
    await state.set_state(AdminStates.waiting_add_points_amount)
    await message.answer("الآن أرسل عدد النقاط التي تريد إضافتها.")


@router.message(AdminStates.waiting_add_points_amount)
async def admin_add_points_amount(message: Message, state: FSMContext) -> None:
    if not await _admin_required(message):
        return

    amount = _to_int(message.text)
    data = await state.get_data()
    user_id = _to_int(data.get("target_user_id"))

    if user_id <= 0 or amount <= 0:
        await message.answer("القيمة غير صحيحة.")
        return

    await add_balance(
        user_id=user_id,
        amount=amount,
        tx_type="admin_add",
        note=f"إضافة من المالك {message.from_user.id}",
        ref_type="admin",
        ref_id=message.from_user.id,
    )

    await state.clear()
    await message.answer(
        f"✅ تم إضافة <b>{_fmt_points(amount)}</b> نقطة للمستخدم <code>{user_id}</code>.",
        reply_markup=admin_menu(message.from_user.id),
    )


# =========================================================
# خصم نقاط
# =========================================================
@router.callback_query(F.data == "admin:deduct_points")
async def admin_deduct_points_start(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _admin_required(callback):
        return
    await state.set_state(AdminStates.waiting_deduct_points_user_id)
    await callback.message.answer("➖ أرسل ID المستخدم لخصم النقاط.", reply_markup=cancel_menu(callback.from_user.id))
    await callback.answer()


@router.message(F.text == "➖ خصم نقاط")
async def admin_deduct_points_reply(message: Message, state: FSMContext) -> None:
    if not await _admin_required(message):
        return
    await state.set_state(AdminStates.waiting_deduct_points_user_id)
    await message.answer("➖ أرسل ID المستخدم.", reply_markup=cancel_menu(message.from_user.id))


@router.message(AdminStates.waiting_deduct_points_user_id)
async def admin_deduct_points_user(message: Message, state: FSMContext) -> None:
    if not await _admin_required(message):
        return

    user_id = _to_int(message.text)
    if user_id <= 0:
        await message.answer("ID غير صحيح.")
        return

    await state.update_data(target_user_id=user_id)
    await state.set_state(AdminStates.waiting_deduct_points_amount)
    await message.answer("الآن أرسل عدد النقاط التي تريد خصمها.")


@router.message(AdminStates.waiting_deduct_points_amount)
async def admin_deduct_points_amount(message: Message, state: FSMContext) -> None:
    if not await _admin_required(message):
        return

    amount = _to_int(message.text)
    data = await state.get_data()
    user_id = _to_int(data.get("target_user_id"))

    if user_id <= 0 or amount <= 0:
        await message.answer("القيمة غير صحيحة.")
        return

    user = await get_user(user_id)
    if not user:
        await message.answer("المستخدم غير موجود.")
        return

    balance = _to_int(_row_get(user, "balance"))
    if amount > balance:
        await message.answer(f"رصيد المستخدم غير كافٍ. الرصيد الحالي: {_fmt_points(balance)}")
        return

    await add_balance(
        user_id=user_id,
        amount=-amount,
        tx_type="admin_deduct",
        note=f"خصم من المالك {message.from_user.id}",
        ref_type="admin",
        ref_id=message.from_user.id,
    )

    await state.clear()
    await message.answer(
        f"✅ تم خصم <b>{_fmt_points(amount)}</b> نقطة من المستخدم <code>{user_id}</code>.",
        reply_markup=admin_menu(message.from_user.id),
    )


# =========================================================
# حجز رصيد / فك الحجز
# =========================================================
@router.callback_query(F.data == "admin:hold_balance")
async def admin_hold_balance_start(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _admin_required(callback):
        return
    await state.set_state(AdminStates.waiting_hold_user_id)
    await callback.message.answer("🔒 أرسل ID المستخدم لحجز رصيد له.", reply_markup=cancel_menu(callback.from_user.id))
    await callback.answer()


@router.message(F.text == "🔒 حجز رصيد")
async def admin_hold_balance_reply(message: Message, state: FSMContext) -> None:
    if not await _admin_required(message):
        return
    await state.set_state(AdminStates.waiting_hold_user_id)
    await message.answer("🔒 أرسل ID المستخدم.", reply_markup=cancel_menu(message.from_user.id))


@router.message(AdminStates.waiting_hold_user_id)
async def admin_hold_balance_user(message: Message, state: FSMContext) -> None:
    if not await _admin_required(message):
        return

    user_id = _to_int(message.text)
    if user_id <= 0:
        await message.answer("ID غير صحيح.")
        return

    await state.update_data(target_user_id=user_id)
    await state.set_state(AdminStates.waiting_hold_amount)
    await message.answer("أرسل مبلغ الحجز بالنقاط.")


@router.message(AdminStates.waiting_hold_amount)
async def admin_hold_balance_amount(message: Message, state: FSMContext) -> None:
    if not await _admin_required(message):
        return

    amount = _to_int(message.text)
    data = await state.get_data()
    user_id = _to_int(data.get("target_user_id"))

    if user_id <= 0 or amount < 0:
        await message.answer("القيمة غير صحيحة.")
        return

    await set_locked_balance(user_id, amount)
    await state.clear()
    await message.answer(
        f"✅ تم ضبط الرصيد المحجوز للمستخدم <code>{user_id}</code> إلى <b>{_fmt_points(amount)}</b> نقطة.",
        reply_markup=admin_menu(message.from_user.id),
    )


@router.callback_query(F.data == "admin:unhold_balance")
async def admin_unhold_balance_start(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _admin_required(callback):
        return
    await state.set_state(AdminStates.waiting_unhold_user_id)
    await callback.message.answer("🔓 أرسل ID المستخدم لفك الحجز عنه بالكامل.", reply_markup=cancel_menu(callback.from_user.id))
    await callback.answer()


@router.message(F.text == "🔓 فك الحجز")
async def admin_unhold_balance_reply(message: Message, state: FSMContext) -> None:
    if not await _admin_required(message):
        return
    await state.set_state(AdminStates.waiting_unhold_user_id)
    await message.answer("🔓 أرسل ID المستخدم.", reply_markup=cancel_menu(message.from_user.id))


@router.message(AdminStates.waiting_unhold_user_id)
async def admin_unhold_balance_finish(message: Message, state: FSMContext) -> None:
    if not await _admin_required(message):
        return

    user_id = _to_int(message.text)
    if user_id <= 0:
        await message.answer("ID غير صحيح.")
        return

    await set_locked_balance(user_id, 0)
    await state.clear()
    await message.answer(
        f"✅ تم فك الحجز عن المستخدم <code>{user_id}</code> بالكامل.",
        reply_markup=admin_menu(message.from_user.id),
    )


# =========================================================
# تجميد كامل / فك التجميد
# =========================================================
@router.callback_query(F.data == "admin:freeze_user")
async def admin_freeze_user_start(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _admin_required(callback):
        return
    await state.set_state(AdminStates.waiting_freeze_user_id)
    await callback.message.answer("🧊 أرسل ID المستخدم لتجميده بالكامل.", reply_markup=cancel_menu(callback.from_user.id))
    await callback.answer()


@router.message(F.text == "🧊 تجميد")
async def admin_freeze_user_reply(message: Message, state: FSMContext) -> None:
    if not await _admin_required(message):
        return
    await state.set_state(AdminStates.waiting_freeze_user_id)
    await message.answer("🧊 أرسل ID المستخدم.", reply_markup=cancel_menu(message.from_user.id))


@router.message(AdminStates.waiting_freeze_user_id)
async def admin_freeze_user_finish(message: Message, state: FSMContext) -> None:
    if not await _admin_required(message):
        return

    user_id = _to_int(message.text)
    user = await get_user(user_id)
    if not user:
        await message.answer("المستخدم غير موجود.")
        return

    balance = _to_int(_row_get(user, "balance"))
    await set_locked_balance(user_id, balance)
    await state.clear()
    await message.answer(
        f"✅ تم تجميد كامل الرصيد للمستخدم <code>{user_id}</code> بمقدار <b>{_fmt_points(balance)}</b> نقطة.",
        reply_markup=admin_menu(message.from_user.id),
    )


@router.callback_query(F.data == "admin:unfreeze_user")
async def admin_unfreeze_user_start(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _admin_required(callback):
        return
    await state.set_state(AdminStates.waiting_unfreeze_user_id)
    await callback.message.answer("🔥 أرسل ID المستخدم لفك التجميد الكامل.", reply_markup=cancel_menu(callback.from_user.id))
    await callback.answer()


@router.message(F.text == "🔥 فك التجميد")
async def admin_unfreeze_user_reply(message: Message, state: FSMContext) -> None:
    if not await _admin_required(message):
        return
    await state.set_state(AdminStates.waiting_unfreeze_user_id)
    await message.answer("🔥 أرسل ID المستخدم.", reply_markup=cancel_menu(message.from_user.id))


@router.message(AdminStates.waiting_unfreeze_user_id)
async def admin_unfreeze_user_finish(message: Message, state: FSMContext) -> None:
    if not await _admin_required(message):
        return

    user_id = _to_int(message.text)
    if user_id <= 0:
        await message.answer("ID غير صحيح.")
        return

    await set_locked_balance(user_id, 0)
    await state.clear()
    await message.answer(
        f"✅ تم فك التجميد الكامل عن المستخدم <code>{user_id}</code>.",
        reply_markup=admin_menu(message.from_user.id),
    )


# =========================================================
# الحظر / إلغاء الحظر
# =========================================================
@router.callback_query(F.data == "admin:ban_user")
async def admin_ban_user_start(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _admin_required(callback):
        return
    await state.set_state(AdminStates.waiting_ban_user_id)
    await callback.message.answer("⛔ أرسل ID المستخدم الذي تريد حظره.", reply_markup=cancel_menu(callback.from_user.id))
    await callback.answer()


@router.message(F.text == "⛔ حظر مستخدم")
async def admin_ban_user_reply(message: Message, state: FSMContext) -> None:
    if not await _admin_required(message):
        return
    await state.set_state(AdminStates.waiting_ban_user_id)
    await message.answer("⛔ أرسل ID المستخدم.", reply_markup=cancel_menu(message.from_user.id))


@router.message(AdminStates.waiting_ban_user_id)
async def admin_ban_user_finish(message: Message, state: FSMContext) -> None:
    if not await _admin_required(message):
        return

    user_id = _to_int(message.text)
    if user_id <= 0:
        await message.answer("ID غير صحيح.")
        return

    await ban_user(user_id)
    await state.clear()
    await message.answer(
        f"✅ تم حظر المستخدم <code>{user_id}</code>.",
        reply_markup=admin_menu(message.from_user.id),
    )


@router.callback_query(F.data == "admin:unban_user")
async def admin_unban_user_start(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _admin_required(callback):
        return
    await state.set_state(AdminStates.waiting_unban_user_id)
    await callback.message.answer("✅ أرسل ID المستخدم الذي تريد إلغاء الحظر عنه.", reply_markup=cancel_menu(callback.from_user.id))
    await callback.answer()


@router.message(F.text == "✅ إلغاء الحظر")
async def admin_unban_user_reply(message: Message, state: FSMContext) -> None:
    if not await _admin_required(message):
        return
    await state.set_state(AdminStates.waiting_unban_user_id)
    await message.answer("✅ أرسل ID المستخدم.", reply_markup=cancel_menu(message.from_user.id))


@router.message(AdminStates.waiting_unban_user_id)
async def admin_unban_user_finish(message: Message, state: FSMContext) -> None:
    if not await _admin_required(message):
        return

    user_id = _to_int(message.text)
    if user_id <= 0:
        await message.answer("ID غير صحيح.")
        return

    await unban_user(user_id)
    await state.clear()
    await message.answer(
        f"✅ تم إلغاء الحظر عن المستخدم <code>{user_id}</code>.",
        reply_markup=admin_menu(message.from_user.id),
    )


# =========================================================
# إذاعة جماعية
# =========================================================
@router.callback_query(F.data == "admin:broadcast")
async def admin_broadcast_start(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _admin_required(callback):
        return
    await state.set_state(AdminStates.waiting_broadcast_text)
    await callback.message.answer(
        "📣 أرسل الآن نص الإذاعة الذي تريد نشره لكل المستخدمين.",
        reply_markup=cancel_menu(callback.from_user.id),
    )
    await callback.answer()


@router.message(F.text == "📣 إذاعة جماعية")
async def admin_broadcast_reply(message: Message, state: FSMContext) -> None:
    if not await _admin_required(message):
        return
    await state.set_state(AdminStates.waiting_broadcast_text)
    await message.answer("📣 أرسل الآن نص الإذاعة.", reply_markup=cancel_menu(message.from_user.id))


@router.message(AdminStates.waiting_broadcast_text)
async def admin_broadcast_finish(message: Message, state: FSMContext, bot: Bot) -> None:
    if not await _admin_required(message):
        return

    text = (message.html_text or message.text or "").strip()
    if not text:
        await message.answer("النص فارغ.")
        return

    users = await fetch_all("SELECT user_id FROM users WHERE COALESCE(is_banned,0)=0 ORDER BY user_id ASC")
    total = 0
    failed = 0
    link_kb = await build_support_link_keyboard()

    for row in users:
        user_id = _to_int(_row_get(row, "user_id"))
        if user_id <= 0:
            continue
        try:
            await bot.send_message(user_id, text, reply_markup=link_kb)
            total += 1
        except Exception:
            failed += 1

    await state.clear()
    await message.answer(
        "✅ <b>انتهت الإذاعة</b>\n\n"
        f"تم الإرسال إلى: <b>{total}</b>\n"
        f"فشل الإرسال إلى: <b>{failed}</b>",
        reply_markup=admin_menu(message.from_user.id),
    )


# =========================================================
# رسالة لمستخدم
# =========================================================
@router.callback_query(F.data == "admin:dm_user")
async def admin_dm_user_start(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _admin_required(callback):
        return
    await state.set_state(AdminStates.waiting_dm_user_id)
    await callback.message.answer("📝 أرسل ID المستخدم الذي تريد مراسلته.", reply_markup=cancel_menu(callback.from_user.id))
    await callback.answer()


@router.message(F.text == "📝 رسالة لمستخدم")
async def admin_dm_user_reply(message: Message, state: FSMContext) -> None:
    if not await _admin_required(message):
        return
    await state.set_state(AdminStates.waiting_dm_user_id)
    await message.answer("📝 أرسل ID المستخدم.", reply_markup=cancel_menu(message.from_user.id))


@router.message(AdminStates.waiting_dm_user_id)
async def admin_dm_user_id(message: Message, state: FSMContext) -> None:
    if not await _admin_required(message):
        return
    user_id = _to_int(message.text)
    if user_id <= 0:
        await message.answer("ID غير صحيح.")
        return
    await state.update_data(target_user_id=user_id)
    await state.set_state(AdminStates.waiting_dm_text)
    await message.answer("الآن أرسل نص الرسالة التي تريد إرسالها.")


@router.message(AdminStates.waiting_dm_text)
async def admin_dm_user_text(message: Message, state: FSMContext, bot: Bot) -> None:
    if not await _admin_required(message):
        return
    data = await state.get_data()
    user_id = _to_int(data.get("target_user_id"))
    text = (message.html_text or message.text or "").strip()
    if user_id <= 0 or not text:
        await message.answer("البيانات غير صحيحة.")
        return
    try:
        kb = await build_support_link_keyboard()
        await bot.send_message(user_id, text, reply_markup=kb)
        await state.clear()
        await message.answer(
            f"✅ تم إرسال الرسالة إلى المستخدم <code>{user_id}</code>.",
            reply_markup=admin_menu(message.from_user.id),
        )
    except Exception as e:
        await message.answer(f"تعذر الإرسال: {escape(str(e))}")


# =========================================================
# إعدادات زر الرابط
# =========================================================
@router.callback_query(F.data == "admin:link_settings")
async def admin_link_settings(callback: CallbackQuery) -> None:
    if not await _admin_required(callback):
        return
    await callback.message.edit_text(
        await _get_support_settings_text(),
        reply_markup=_link_settings_kb(),
    )
    await callback.answer()


@router.message(F.text == "🔗 تعديل رابط")
async def admin_link_settings_reply(message: Message) -> None:
    if not await _admin_required(message):
        return
    await message.answer(await _get_support_settings_text(), reply_markup=admin_menu(message.from_user.id))


@router.callback_query(F.data == "admin:link_preview")
async def admin_link_preview(callback: CallbackQuery) -> None:
    if not await _admin_required(callback):
        return
    kb = await build_support_link_keyboard()
    await callback.message.answer(
        await _get_support_settings_text(),
        reply_markup=kb or _link_settings_kb(),
    )
    await callback.answer("تم عرض المعاينة")


@router.callback_query(F.data == "admin:link_set_text")
async def admin_link_set_text_start(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _admin_required(callback):
        return
    await state.set_state(AdminStates.waiting_support_button_text)
    await callback.message.answer("✏️ أرسل نص الزر الجديد.", reply_markup=cancel_menu(callback.from_user.id))
    await callback.answer()


@router.message(AdminStates.waiting_support_button_text)
async def admin_link_set_text_finish(message: Message, state: FSMContext) -> None:
    if not await _admin_required(message):
        return

    text = str(message.text or "").strip()
    if len(text) < 2:
        await message.answer("النص قصير جداً.")
        return

    await set_setting("support_button_text", text)
    await state.clear()
    await message.answer("✅ تم تحديث نص زر الرابط.", reply_markup=admin_menu(message.from_user.id))


@router.callback_query(F.data == "admin:link_set_url")
async def admin_link_set_url_start(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _admin_required(callback):
        return
    await state.set_state(AdminStates.waiting_support_button_url)
    await callback.message.answer(
        "🔗 أرسل الرابط الكامل. مثال:\nhttps://t.me/AmeerAliam",
        reply_markup=cancel_menu(callback.from_user.id),
    )
    await callback.answer()


@router.message(AdminStates.waiting_support_button_url)
async def admin_link_set_url_finish(message: Message, state: FSMContext) -> None:
    if not await _admin_required(message):
        return

    url = str(message.text or "").strip()
    if not _is_valid_http_url(url):
        await message.answer("الرابط غير صحيح. لازم يبدأ بـ http:// أو https://")
        return

    await set_setting("support_button_url", url)
    await state.clear()
    await message.answer("✅ تم تحديث رابط الزر بنجاح.", reply_markup=admin_menu(message.from_user.id))


@router.callback_query(F.data == "admin:link_set_publish_type")
async def admin_link_set_publish_type_start(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _admin_required(callback):
        return
    await state.set_state(AdminStates.waiting_support_publish_type)
    await callback.message.answer(
        "📢 أرسل نوع النشر:\n\n"
        "always = دائم\n"
        "scheduled = مجدول\n"
        "manual = يدوي",
        reply_markup=cancel_menu(callback.from_user.id),
    )
    await callback.answer()


@router.message(AdminStates.waiting_support_publish_type)
async def admin_link_set_publish_type_finish(message: Message, state: FSMContext) -> None:
    if not await _admin_required(message):
        return

    value = str(message.text or "").strip().lower()
    if value not in {"always", "scheduled", "manual"}:
        await message.answer("القيمة غير صحيحة. استخدم: always أو scheduled أو manual")
        return

    await set_setting("support_publish_type", value)
    await state.clear()
    await message.answer("✅ تم تحديث نوع النشر.", reply_markup=admin_menu(message.from_user.id))


@router.callback_query(F.data == "admin:link_set_publish_hours")
async def admin_link_set_publish_hours_start(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _admin_required(callback):
        return
    await state.set_state(AdminStates.waiting_support_publish_hours)
    await callback.message.answer(
        "⏰ أرسل عدد الساعات الخاصة بالتكرار/الوقت. مثال: 24",
        reply_markup=cancel_menu(callback.from_user.id),
    )
    await callback.answer()


@router.message(AdminStates.waiting_support_publish_hours)
async def admin_link_set_publish_hours_finish(message: Message, state: FSMContext) -> None:
    if not await _admin_required(message):
        return

    hours = _to_int(message.text)
    if hours <= 0:
        await message.answer("أرسل رقم ساعات صحيح.")
        return

    await set_setting("support_publish_hours", str(hours))
    await state.clear()
    await message.answer("✅ تم تحديث وقت النشر/التكرار.", reply_markup=admin_menu(message.from_user.id))


@router.callback_query(F.data == "admin:link_enable")
async def admin_link_enable(callback: CallbackQuery) -> None:
    if not await _admin_required(callback):
        return
    await set_setting("support_button_enabled", "1")
    await callback.answer("تم تفعيل زر الرابط")
    await callback.message.edit_text(
        await _get_support_settings_text(),
        reply_markup=_link_settings_kb(),
    )


@router.callback_query(F.data == "admin:link_disable")
async def admin_link_disable(callback: CallbackQuery) -> None:
    if not await _admin_required(callback):
        return
    await set_setting("support_button_enabled", "0")
    await callback.answer("تم تعطيل زر الرابط")
    await callback.message.edit_text(
        await _get_support_settings_text(),
        reply_markup=_link_settings_kb(),
    )


# =========================================================
# إدارة القناة/المجموعة الإلزامية
# =========================================================
@router.callback_query(F.data == "admin:force_join")
async def admin_force_join_menu(callback: CallbackQuery) -> None:
    if not await _admin_required(callback):
        return
    await callback.message.edit_text(
        await _get_force_join_text(),
        reply_markup=_force_join_kb(),
    )
    await callback.answer()


@router.callback_query(F.data == "admin:force_toggle_on")
async def admin_force_join_toggle_on(callback: CallbackQuery) -> None:
    if not await _admin_required(callback):
        return
    await set_setting("force_join_enabled", "1")
    await callback.answer("تم تفعيل الاشتراك الإجباري")
    await callback.message.edit_text(await _get_force_join_text(), reply_markup=_force_join_kb())


@router.callback_query(F.data == "admin:force_toggle_off")
async def admin_force_join_toggle_off(callback: CallbackQuery) -> None:
    if not await _admin_required(callback):
        return
    await set_setting("force_join_enabled", "0")
    await callback.answer("تم تعطيل الاشتراك الإجباري")
    await callback.message.edit_text(await _get_force_join_text(), reply_markup=_force_join_kb())


@router.callback_query(F.data == "admin:force_list")
async def admin_force_join_list(callback: CallbackQuery) -> None:
    if not await _admin_required(callback):
        return

    rows = await get_force_join_chats(enabled_only=False)
    if not rows:
        await callback.message.edit_text(
            await _get_force_join_text(),
            reply_markup=_force_join_kb(),
        )
        await callback.answer()
        return

    await callback.message.answer(await _get_force_join_text(), reply_markup=_force_join_kb())

    for row in rows:
        title = _safe_text(_row_get(row, "title"), "غير معروف")
        username = _safe_text(_row_get(row, "username"), "—")
        chat_id = _safe_text(_row_get(row, "chat_id"), "—")
        ctype = "قناة" if str(_row_get(row, "chat_type")) == "channel" else "مجموعة"
        state = "مفعلة" if _to_int(_row_get(row, "is_enabled")) else "معطلة"

        await callback.message.answer(
            f"📌 <b>{title}</b>\n"
            f"النوع: <b>{ctype}</b>\n"
            f"الحالة: <b>{state}</b>\n"
            f"username: <b>{('@' + username) if username != '—' else '—'}</b>\n"
            f"chat_id: <code>{chat_id}</code>",
            reply_markup=_force_join_manage_item_kb(_to_int(_row_get(row, "id")), _to_int(_row_get(row, "is_enabled"))),
        )

    await callback.answer()


@router.callback_query(F.data == "admin:force_add")
async def admin_force_join_add_start(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _admin_required(callback):
        return
    await state.set_state(AdminStates.waiting_force_chat_title)
    await callback.message.answer(
        "➕ أرسل اسم القناة أو المجموعة كما تريد أن يظهر للمستخدم.",
        reply_markup=cancel_menu(callback.from_user.id),
    )
    await callback.answer()


@router.message(AdminStates.waiting_force_chat_title)
async def admin_force_join_add_title(message: Message, state: FSMContext) -> None:
    if not await _admin_required(message):
        return

    title = str(message.text or "").strip()
    if len(title) < 2:
        await message.answer("اسم القناة/المجموعة قصير جداً.")
        return

    await state.update_data(force_title=title)
    await state.set_state(AdminStates.waiting_force_chat_username)
    await message.answer(
        "الآن أرسل يوزر القناة/المجموعة بدون @\n"
        "أو أرسل كلمة: skip إذا ما عندها يوزر."
    )


@router.message(AdminStates.waiting_force_chat_username)
async def admin_force_join_add_username(message: Message, state: FSMContext) -> None:
    if not await _admin_required(message):
        return

    raw = str(message.text or "").strip()
    username = "" if raw.lower() == "skip" else _normalize_username(raw)

    await state.update_data(force_username=username)
    await state.set_state(AdminStates.waiting_force_chat_id)
    await message.answer(
        "أرسل chat_id للقناة/المجموعة.\n"
        "مثال للقناة الخاصة أو المجموعة: -1001234567890\n"
        "أو أرسل كلمة: skip إذا تريد تعتمد فقط على اليوزر."
    )


@router.message(AdminStates.waiting_force_chat_id)
async def admin_force_join_add_chat_id(message: Message, state: FSMContext) -> None:
    if not await _admin_required(message):
        return

    raw = str(message.text or "").strip()
    chat_id = "" if raw.lower() == "skip" else raw

    await state.update_data(force_chat_id=chat_id)
    await state.set_state(AdminStates.waiting_force_chat_type)
    await message.answer(
        "أرسل النوع:\nchannel = قناة\ngroup = مجموعة"
    )


@router.message(AdminStates.waiting_force_chat_type)
async def admin_force_join_add_chat_type(message: Message, state: FSMContext) -> None:
    if not await _admin_required(message):
        return

    chat_type = str(message.text or "").strip().lower()
    if chat_type not in {"channel", "group"}:
        await message.answer("النوع غير صحيح. استخدم channel أو group")
        return

    data = await state.get_data()
    title = str(data.get("force_title") or "").strip()
    username = str(data.get("force_username") or "").strip()
    chat_id = str(data.get("force_chat_id") or "").strip()

    if not username and not chat_id:
        await message.answer("لازم توفر username أو chat_id واحد على الأقل.")
        return

    await add_force_join_chat(
        title=title,
        username=username or None,
        chat_id=chat_id or None,
        chat_type=chat_type,
    )

    await state.clear()
    await message.answer(
        "✅ تم إضافة القناة/المجموعة إلى نظام الاشتراك الإجباري بنجاح.",
        reply_markup=admin_menu(message.from_user.id),
    )


@router.callback_query(F.data.startswith("admin:force_switch:"))
async def admin_force_switch_item(callback: CallbackQuery) -> None:
    if not await _admin_required(callback):
        return

    try:
        _, _, item_id, value = callback.data.split(":", 3)
        item_id = _to_int(item_id)
        value = _to_int(value)
    except Exception:
        await callback.answer("بيانات غير صحيحة", show_alert=True)
        return

    await set_force_join_chat_enabled(item_id, bool(value))
    row = await get_force_join_chat(item_id)
    if not row:
        await callback.answer("العنصر غير موجود", show_alert=True)
        return

    title = _safe_text(_row_get(row, "title"), "غير معروف")
    username = _safe_text(_row_get(row, "username"), "—")
    chat_id = _safe_text(_row_get(row, "chat_id"), "—")
    ctype = "قناة" if str(_row_get(row, "chat_type")) == "channel" else "مجموعة"
    state = "مفعلة" if _to_int(_row_get(row, "is_enabled")) else "معطلة"

    await callback.message.edit_text(
        f"📌 <b>{title}</b>\n"
        f"النوع: <b>{ctype}</b>\n"
        f"الحالة: <b>{state}</b>\n"
        f"username: <b>{('@' + username) if username != '—' else '—'}</b>\n"
        f"chat_id: <code>{chat_id}</code>",
        reply_markup=_force_join_manage_item_kb(item_id, _to_int(_row_get(row, "is_enabled"))),
    )
    await callback.answer("تم التحديث")


@router.callback_query(F.data.startswith("admin:force_delete:"))
async def admin_force_delete_item(callback: CallbackQuery) -> None:
    if not await _admin_required(callback):
        return

    try:
        item_id = _to_int(callback.data.split(":", 2)[2])
    except Exception:
        await callback.answer("بيانات غير صحيحة", show_alert=True)
        return

    await delete_force_join_chat(item_id)
    await callback.answer("تم الحذف")
    await callback.message.edit_text(await _get_force_join_text(), reply_markup=_force_join_kb())


@router.callback_query(F.data == "admin:force_recheck_user")
async def force_recheck_user(callback: CallbackQuery, bot: Bot) -> None:
    ok, missing = await check_force_join_for_user(bot, callback.from_user.id)
    if ok:
        await callback.answer("تم التحقق بنجاح ✅", show_alert=True)
        try:
            await callback.message.delete()
        except Exception:
            pass
        return

    await callback.answer("ما زال الاشتراك ناقص", show_alert=True)
    try:
        await callback.message.delete()
    except Exception:
        pass
    await send_force_join_notice(callback.message, missing)


# =========================================================
# إدارة السحب
# =========================================================
@router.callback_query(F.data == "admin:withdraws")
async def admin_withdraws_menu(callback: CallbackQuery) -> None:
    if not await _admin_required(callback):
        return

    rows = await get_pending_withdraw_orders()
    if not rows:
        await callback.message.edit_text(
            "📤 <b>طلبات السحب</b>\n\nلا توجد طلبات سحب معلقة حالياً.",
            reply_markup=_back_open_kb(),
        )
        await callback.answer()
        return

    await callback.message.edit_text(
        f"📤 <b>طلبات السحب المعلقة</b>\n\nالعدد الحالي: <b>{len(rows)}</b>",
        reply_markup=_back_open_kb(),
    )

    for row in rows:
        await callback.message.answer(
            "📤 <b>طلب سحب</b>\n\n"
            f"الرقم: <b>#{_to_int(_row_get(row, 'id'))}</b>\n"
            f"المستخدم: <code>{_to_int(_row_get(row, 'user_id'))}</code>\n"
            f"النقاط: <b>{_fmt_points(_row_get(row, 'points'))}</b>\n"
            f"الوسيلة: <b>{_safe_text(_row_get(row, 'method'))}</b>\n"
            f"المعلومات: <b>{_safe_text(_row_get(row, 'wallet_info'))}</b>\n"
            f"الحالة: <b>{_safe_text(_row_get(row, 'status'))}</b>\n"
            f"الوقت: <b>{_safe_text(_row_get(row, 'created_at'))}</b>",
            reply_markup=_withdraw_item_kb(_to_int(_row_get(row, "id"))),
        )
    await callback.answer()


@router.message(F.text == "📤 إدارة السحب")
async def admin_withdraws_menu_reply(message: Message) -> None:
    if not await _admin_required(message):
        return
    rows = await get_pending_withdraw_orders()
    if not rows:
        await message.answer("لا توجد طلبات سحب معلقة حالياً.", reply_markup=admin_menu(message.from_user.id))
        return
    await message.answer(f"عدد الطلبات المعلقة: {len(rows)}", reply_markup=admin_menu(message.from_user.id))


@router.callback_query(F.data.startswith("admin:withdraw_paid:"))
async def admin_withdraw_paid(callback: CallbackQuery) -> None:
    if not await _admin_required(callback):
        return
    order_id = _to_int(callback.data.split(":")[2])
    ok = await mark_withdraw_paid(order_id, admin_note=f"تم القبول من المالك {callback.from_user.id}")
    await callback.answer("تم قبول الطلب" if ok else "تعذر قبول الطلب", show_alert=not ok)
    await admin_withdraws_menu(callback)


@router.callback_query(F.data.startswith("admin:withdraw_fail:"))
async def admin_withdraw_fail_start(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _admin_required(callback):
        return
    order_id = _to_int(callback.data.split(":")[2])
    await state.update_data(reject_withdraw_id=order_id)
    await state.set_state(AdminStates.waiting_withdraw_reject_note)
    await callback.message.answer("أرسل سبب رفض طلب السحب.")
    await callback.answer()


@router.message(AdminStates.waiting_withdraw_reject_note)
async def admin_withdraw_fail_finish(message: Message, state: FSMContext) -> None:
    if not await _admin_required(message):
        return
    data = await state.get_data()
    order_id = _to_int(data.get("reject_withdraw_id"))
    note = str(message.text or "").strip()
    ok = await mark_withdraw_failed(order_id, admin_note=note or f"رفض من المالك {message.from_user.id}")
    await state.clear()
    await message.answer(
        "✅ تم رفض الطلب وإرجاع النقاط." if ok else "تعذر رفض الطلب.",
        reply_markup=admin_menu(message.from_user.id),
    )


# =========================================================
# طلبات شراء النقاط
# =========================================================
@router.callback_query(F.data == "admin:payments")
async def admin_payments_menu(callback: CallbackQuery) -> None:
    if not await _admin_required(callback):
        return

    rows = await fetch_all(
        "SELECT * FROM payment_orders WHERE status = 'pending' ORDER BY id DESC"
    )
    if not rows:
        await callback.message.edit_text(
            "💳 <b>طلبات شراء النقاط</b>\n\nلا توجد طلبات شراء معلقة حالياً.",
            reply_markup=_back_open_kb(),
        )
        await callback.answer()
        return

    await callback.message.edit_text(
        f"💳 <b>طلبات شراء النقاط المعلقة</b>\n\nالعدد الحالي: <b>{len(rows)}</b>",
        reply_markup=_back_open_kb(),
    )

    for row in rows:
        await callback.message.answer(
            "💳 <b>طلب شراء نقاط</b>\n\n"
            f"الرقم: <b>#{_to_int(_row_get(row, 'id'))}</b>\n"
            f"المستخدم: <code>{_to_int(_row_get(row, 'user_id'))}</code>\n"
            f"المزود: <b>{_safe_text(_row_get(row, 'provider'))}</b>\n"
            f"الطريقة: <b>{_safe_text(_row_get(row, 'method'))}</b>\n"
            f"المبلغ بالدينار: <b>{_fmt_points(_row_get(row, 'amount_iqd'))}</b>\n"
            f"المبلغ بالدولار: <b>{_to_float(_row_get(row, 'amount_usd'))}</b>\n"
            f"النقاط: <b>{_fmt_points(_row_get(row, 'points'))}</b>\n"
            f"external_id: <b>{_safe_text(_row_get(row, 'external_id'))}</b>\n"
            f"proof_file_id: <b>{_safe_text(_row_get(row, 'proof_file_id'))}</b>\n"
            f"الوقت: <b>{_safe_text(_row_get(row, 'created_at'))}</b>",
            reply_markup=_payment_item_kb(_to_int(_row_get(row, "id"))),
        )
    await callback.answer()


@router.message(F.text == "💳 طلبات شراء النقاط")
async def admin_payments_menu_reply(message: Message) -> None:
    if not await _admin_required(message):
        return
    row = await fetch_one("SELECT COUNT(*) AS c FROM payment_orders WHERE status='pending'")
    count = _to_int(_row_get(row, "c"))
    await message.answer(f"طلبات شراء النقاط المعلقة: {count}", reply_markup=admin_menu(message.from_user.id))


@router.callback_query(F.data.startswith("admin:payment_paid:"))
async def admin_payment_paid(callback: CallbackQuery) -> None:
    if not await _admin_required(callback):
        return
    payment_id = _to_int(callback.data.split(":")[2])
    ok = await mark_payment_order_paid(payment_id, raw_callback=f"قبول من المالك {callback.from_user.id}")
    await callback.answer("تم قبول الطلب" if ok else "تعذر قبول الطلب", show_alert=not ok)
    await admin_payments_menu(callback)


@router.callback_query(F.data.startswith("admin:payment_fail:"))
async def admin_payment_fail_start(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _admin_required(callback):
        return
    payment_id = _to_int(callback.data.split(":")[2])
    await state.update_data(reject_payment_id=payment_id)
    await state.set_state(AdminStates.waiting_payment_reject_note)
    await callback.message.answer("أرسل سبب رفض طلب الشراء.")
    await callback.answer()


@router.message(AdminStates.waiting_payment_reject_note)
async def admin_payment_fail_finish(message: Message, state: FSMContext) -> None:
    if not await _admin_required(message):
        return
    data = await state.get_data()
    payment_id = _to_int(data.get("reject_payment_id"))
    note = str(message.text or "").strip()
    ok = await mark_payment_order_failed(payment_id, raw_callback=note or f"رفض من المالك {message.from_user.id}")
    await state.clear()
    await message.answer(
        "✅ تم رفض طلب الشراء." if ok else "تعذر رفض الطلب.",
        reply_markup=admin_menu(message.from_user.id),
    )


# =========================================================
# القروض
# =========================================================
@router.callback_query(F.data == "admin:loans")
async def admin_loans_menu(callback: CallbackQuery) -> None:
    if not await _admin_required(callback):
        return

    rows = await get_pending_loan_requests()
    if not rows:
        await callback.message.edit_text(
            "💳 <b>طلبات القروض</b>\n\nلا توجد طلبات قروض معلقة حالياً.",
            reply_markup=_back_open_kb(),
        )
        await callback.answer()
        return

    await callback.message.edit_text(
        f"💳 <b>طلبات القروض المعلقة</b>\n\nالعدد الحالي: <b>{len(rows)}</b>",
        reply_markup=_back_open_kb(),
    )

    for row in rows:
        await callback.message.answer(
            "💳 <b>طلب قرض</b>\n\n"
            f"الرقم: <b>#{_to_int(_row_get(row, 'id'))}</b>\n"
            f"المستخدم: <code>{_to_int(_row_get(row, 'user_id'))}</code>\n"
            f"الاسم: <b>{_safe_text(_row_get(row, 'full_name') or _row_get(row, 'username'))}</b>\n"
            f"الرصيد الحالي: <b>{_fmt_points(_row_get(row, 'balance'))}</b>\n"
            f"العداد: <b>{_fmt_points(_row_get(row, 'counter_value'))}</b>\n"
            f"أصل القرض: <b>{_fmt_points(_row_get(row, 'principal'))}</b>\n"
            f"الخطة: <b>{_to_int(_row_get(row, 'plan_months'))}</b> شهر\n"
            f"الفائدة: <b>{_to_float(_row_get(row, 'interest_rate'))}%</b>\n"
            f"إجمالي السداد: <b>{_fmt_points(_row_get(row, 'total_repay'))}</b>\n"
            f"القسط الشهري: <b>{_fmt_points(_row_get(row, 'monthly_installment'))}</b>\n"
            f"الوقت: <b>{_safe_text(_row_get(row, 'requested_at'))}</b>",
            reply_markup=_loan_item_kb(_to_int(_row_get(row, "id"))),
        )
    await callback.answer()


@router.message(F.text == "💳 عرض القروض")
async def admin_loans_menu_reply(message: Message) -> None:
    if not await _admin_required(message):
        return
    rows = await get_pending_loan_requests()
    await message.answer(f"طلبات القروض المعلقة: {len(rows)}", reply_markup=admin_menu(message.from_user.id))


@router.callback_query(F.data.startswith("admin:loan_approve:"))
async def admin_loan_approve(callback: CallbackQuery) -> None:
    if not await _admin_required(callback):
        return
    loan_id = _to_int(callback.data.split(":")[2])
    ok, msg = await approve_loan_request(
        loan_id=loan_id,
        admin_id=callback.from_user.id,
        note=f"موافقة من المالك {callback.from_user.id}",
    )
    await callback.answer(msg, show_alert=not ok)
    await admin_loans_menu(callback)


@router.callback_query(F.data.startswith("admin:loan_reject:"))
async def admin_loan_reject_start(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _admin_required(callback):
        return
    loan_id = _to_int(callback.data.split(":")[2])
    await state.update_data(reject_loan_id=loan_id)
    await state.set_state(AdminStates.waiting_loan_reject_note)
    await callback.message.answer("أرسل سبب رفض القرض.")
    await callback.answer()


@router.message(AdminStates.waiting_loan_reject_note)
async def admin_loan_reject_finish(message: Message, state: FSMContext) -> None:
    if not await _admin_required(message):
        return
    data = await state.get_data()
    loan_id = _to_int(data.get("reject_loan_id"))
    note = str(message.text or "").strip()
    ok, msg = await reject_loan_request(
        loan_id=loan_id,
        admin_id=message.from_user.id,
        note=note or f"رفض من المالك {message.from_user.id}",
    )
    await state.clear()
    await message.answer(msg if ok else f"❌ {msg}", reply_markup=admin_menu(message.from_user.id))


# =========================================================
# الاستثمار
# =========================================================
@router.callback_query(F.data == "admin:invest")
async def admin_invest_menu(callback: CallbackQuery) -> None:
    if not await _admin_required(callback):
        return

    top_rows = await fetch_all(
        """
        SELECT u.user_id, u.username, u.full_name, u.balance, c.active_value
        FROM users u
        LEFT JOIN counters c ON c.user_id = u.user_id
        ORDER BY COALESCE(c.active_value, 0) DESC, u.balance DESC
        LIMIT 15
        """
    )

    total_invested_row = await fetch_one("SELECT COALESCE(SUM(total_invested),0) AS s FROM users")
    total_profit_row = await fetch_one("SELECT COALESCE(SUM(total_profit),0) AS s FROM users")
    logs_row = await fetch_one("SELECT COUNT(*) AS c FROM invest_log")

    txt = (
        "🏦 <b>ملخص الاستثمار</b>\n\n"
        f"إجمالي الاستثمار: <b>{_fmt_points(_row_get(total_invested_row, 's'))}</b>\n"
        f"إجمالي الأرباح: <b>{_fmt_points(_row_get(total_profit_row, 's'))}</b>\n"
        f"عدد سجلات الاستثمار: <b>{_fmt_points(_row_get(logs_row, 'c'))}</b>\n\n"
        "<b>أعلى 15 مستخدم حسب العداد:</b>\n"
    )

    if not top_rows:
        txt += "لا توجد بيانات حالياً."
    else:
        for i, row in enumerate(top_rows, start=1):
            txt += (
                f"\n{i}. <code>{_to_int(_row_get(row, 'user_id'))}</code>"
                f" | {_safe_text(_row_get(row, 'full_name') or _row_get(row, 'username'), 'بدون اسم')}"
                f" | عداد: <b>{_fmt_points(_row_get(row, 'active_value'))}</b>"
                f" | رصيد: <b>{_fmt_points(_row_get(row, 'balance'))}</b>"
            )

    await callback.message.edit_text(txt, reply_markup=_back_open_kb())
    await callback.answer()


@router.message(F.text == "🏦 عرض الاستثمار")
async def admin_invest_menu_reply(message: Message) -> None:
    if not await _admin_required(message):
        return
    total_invested_row = await fetch_one("SELECT COALESCE(SUM(total_invested),0) AS s FROM users")
    await message.answer(
        f"إجمالي الاستثمار الحالي: {_fmt_points(_row_get(total_invested_row, 's'))}",
        reply_markup=admin_menu(message.from_user.id),
    )


# =========================================================
# الإعدادات العامة
# =========================================================
@router.callback_query(F.data == "admin:settings")
async def admin_general_settings(callback: CallbackQuery) -> None:
    if not await _admin_required(callback):
        return

    force_join_enabled = _to_int(await get_setting("force_join_enabled", 0), 0)
    support_button_enabled = _to_int(await get_setting("support_button_enabled", 1), 1)
    support_button_text = _safe_text(await get_setting("support_button_text", "🌐 رابط الدعم"), "🌐 رابط الدعم")
    support_publish_type = _safe_text(await get_setting("support_publish_type", "always"), "always")
    support_publish_hours = _to_int(await get_setting("support_publish_hours", 24), 24)

    withdraw_min = _safe_text(await get_setting("withdraw_min_points", "50000"))
    transfer_limit = _safe_text(await get_setting("transfer_daily_limit", "20000"))
    transfer_fee = _safe_text(await get_setting("transfer_fee_per_1000", "100"))
    loan_min_counter = _safe_text(await get_setting("loan_min_counter", "5000"))
    loan_factor = _safe_text(await get_setting("loan_factor", "90"))

    await callback.message.edit_text(
        "⚙️ <b>الإعدادات العامة</b>\n\n"
        f"📡 الاشتراك الإجباري: <b>{'مفعل' if force_join_enabled else 'معطل'}</b>\n"
        f"🧷 زر الرابط: <b>{'مفعل' if support_button_enabled else 'معطل'}</b>\n"
        f"✏️ نص الزر: <b>{support_button_text}</b>\n"
        f"📢 نوع النشر: <b>{support_publish_type}</b>\n"
        f"⏰ التكرار: <b>كل {support_publish_hours} ساعة</b>\n"
        f"📤 حد السحب الأدنى: <b>{withdraw_min}</b>\n"
        f"🔄 حد التحويل اليومي: <b>{transfer_limit}</b>\n"
        f"💸 رسوم التحويل لكل 1000: <b>{transfer_fee}</b>\n"
        f"🏦 أقل عداد للقرض: <b>{loan_min_counter}</b>\n"
        f"💳 معامل القرض: <b>{loan_factor}</b>\n\n"
        "لتعديل أي إعداد من الرسائل النصية:\n"
        "أرسل المفتاح أولاً ثم القيمة.",
        reply_markup=InlineKeyboardMarkup(
            inline_keyboard=[
                [InlineKeyboardButton(text="🧷 إعدادات الرابط", callback_data="admin:link_settings")],
                [InlineKeyboardButton(text="📡 إدارة الاشتراك الإجباري", callback_data="admin:force_join")],
                [InlineKeyboardButton(text="✍️ تعديل يدوي", callback_data="admin:setting_edit_start")],
                [InlineKeyboardButton(text="⬅️ رجوع", callback_data="admin:open")],
            ]
        ),
    )
    await callback.answer()


@router.message(F.text == "⚙️ تعديل إعداد")
async def admin_setting_edit_reply(message: Message, state: FSMContext) -> None:
    if not await _admin_required(message):
        return
    await state.set_state(AdminStates.waiting_setting_key)
    await message.answer("أرسل اسم المفتاح الذي تريد تعديله.", reply_markup=cancel_menu(message.from_user.id))


@router.callback_query(F.data == "admin:setting_edit_start")
async def admin_setting_edit_start(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _admin_required(callback):
        return
    await state.set_state(AdminStates.waiting_setting_key)
    await callback.message.answer("أرسل اسم المفتاح الذي تريد تعديله.", reply_markup=cancel_menu(callback.from_user.id))
    await callback.answer()


@router.message(AdminStates.waiting_setting_key)
async def admin_setting_key(message: Message, state: FSMContext) -> None:
    if not await _admin_required(message):
        return
    key = str(message.text or "").strip()
    if len(key) < 2:
        await message.answer("اسم المفتاح قصير جداً.")
        return
    current = await get_setting(key, "غير موجود")
    await state.update_data(setting_key=key)
    await state.set_state(AdminStates.waiting_setting_value)
    await message.answer(
        f"القيمة الحالية للمفتاح <b>{escape(key)}</b> هي:\n"
        f"<b>{escape(str(current))}</b>\n\n"
        "الآن أرسل القيمة الجديدة."
    )


@router.message(AdminStates.waiting_setting_value)
async def admin_setting_value(message: Message, state: FSMContext) -> None:
    if not await _admin_required(message):
        return
    data = await state.get_data()
    key = str(data.get("setting_key") or "").strip()
    value = str(message.text or "").strip()
    if not key:
        await message.answer("تعذر تحديد المفتاح.")
        return
    await set_setting(key, value)
    await state.clear()
    await message.answer(
        f"✅ تم تحديث الإعداد <b>{escape(key)}</b> إلى:\n<b>{escape(value)}</b>",
        reply_markup=admin_menu(message.from_user.id),
    )


# =========================================================
# التوثيق
# =========================================================
@router.callback_query(F.data == "admin:kyc")
async def admin_kyc_menu(callback: CallbackQuery) -> None:
    if not await _admin_required(callback):
        return

    if not await _table_exists("kyc_requests"):
        await callback.message.edit_text(
            "🪪 <b>طلبات التوثيق</b>\n\nهذا الجدول غير موجود حالياً في قاعدة البيانات.",
            reply_markup=_back_open_kb(),
        )
        await callback.answer()
        return

    pending_row = await fetch_one("SELECT COUNT(*) AS c FROM kyc_requests WHERE status = 'pending'")
    approved_row = await fetch_one("SELECT COUNT(*) AS c FROM kyc_requests WHERE status = 'approved'")
    rejected_row = await fetch_one("SELECT COUNT(*) AS c FROM kyc_requests WHERE status = 'rejected'")
    resubmit_row = await fetch_one("SELECT COUNT(*) AS c FROM kyc_requests WHERE status = 'needs_resubmission'")

    rows = await fetch_all(
        """
        SELECT *
        FROM kyc_requests
        ORDER BY
            CASE status
                WHEN 'pending' THEN 0
                WHEN 'needs_resubmission' THEN 1
                WHEN 'rejected' THEN 2
                WHEN 'approved' THEN 3
                ELSE 4
            END,
            id DESC
        LIMIT 20
        """
    )

    txt = (
        "🪪 <b>طلبات التوثيق</b>\n\n"
        f"⏳ المعلقة: <b>{_fmt_points(_row_get(pending_row, 'c'))}</b>\n"
        f"✅ المقبولة: <b>{_fmt_points(_row_get(approved_row, 'c'))}</b>\n"
        f"❌ المرفوضة: <b>{_fmt_points(_row_get(rejected_row, 'c'))}</b>\n"
        f"🔁 إعادة رفع: <b>{_fmt_points(_row_get(resubmit_row, 'c'))}</b>\n\n"
        "<b>آخر 20 طلب:</b>\n"
    )

    if not rows:
        txt += "\nلا توجد طلبات حالياً."
        await callback.message.edit_text(txt, reply_markup=_back_open_kb())
        await callback.answer()
        return

    await callback.message.edit_text(txt, reply_markup=_back_open_kb())

    for row in rows:
        request_id = _to_int(_row_get(row, "id"))
        user_id = _to_int(_row_get(row, "user_id"))
        full_name = _safe_text(_row_get(row, "full_name"), "غير محدد")
        phone = _safe_text(_row_get(row, "phone"), "غير محدد")
        doc_type = _safe_text(_pick_kyc_value(row, "document_type", "doc_type", default="غير محدد"))
        doc_number = _safe_text(_pick_kyc_value(row, "document_number", "doc_number", default="غير محدد"))
        status = _status_label(str(_row_get(row, "status", "")))
        created_at = _safe_text(_row_get(row, "created_at"), "غير محدد")
        admin_note = _safe_text(_row_get(row, "admin_note"), "")

        text = (
            "🪪 <b>طلب توثيق</b>\n\n"
            f"الرقم: <b>#{request_id}</b>\n"
            f"المستخدم: <code>{user_id}</code>\n"
            f"الاسم الكامل: <b>{full_name}</b>\n"
            f"الهاتف: <b>{phone}</b>\n"
            f"نوع المستمسك: <b>{doc_type}</b>\n"
            f"رقم المستمسك: <b>{doc_number}</b>\n"
            f"الحالة: <b>{status}</b>\n"
            f"الوقت: <b>{created_at}</b>\n"
        )
        if admin_note and admin_note != "غير محدد":
            text += f"ملاحظة الإدارة: <b>{admin_note}</b>\n"

        await callback.message.answer(
            text,
            reply_markup=_kyc_item_kb(request_id),
        )

    await callback.answer()


# =========================================================
# السوق
# =========================================================
@router.callback_query(F.data == "admin:market")
async def admin_market_menu(callback: CallbackQuery) -> None:
    if not await _admin_required(callback):
        return
    if not await _table_exists("market_orders"):
        await callback.message.edit_text(
            "📊 <b>إدارة سوق النقاط</b>\n\nهذا الجدول غير موجود حالياً في قاعدة البيانات.",
            reply_markup=_back_open_kb(),
        )
        await callback.answer()
        return

    total_orders = await fetch_one("SELECT COUNT(*) AS c FROM market_orders")
    open_orders = await fetch_one("SELECT COUNT(*) AS c FROM market_orders WHERE status IN ('open','pending')")
    completed = await fetch_one("SELECT COUNT(*) AS c FROM market_orders WHERE status='done'")
    txt = (
        "📊 <b>إدارة سوق النقاط</b>\n\n"
        f"إجمالي العروض: <b>{_fmt_points(_row_get(total_orders, 'c'))}</b>\n"
        f"العروض المفتوحة: <b>{_fmt_points(_row_get(open_orders, 'c'))}</b>\n"
        f"العروض المكتملة: <b>{_fmt_points(_row_get(completed, 'c'))}</b>\n"
    )
    await callback.message.edit_text(txt, reply_markup=_back_open_kb())
    await callback.answer()