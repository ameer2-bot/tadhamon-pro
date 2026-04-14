from __future__ import annotations

from html import escape

from aiogram import F, Router
from aiogram.types import Message

from app.keyboards import main_menu, wallet_menu
from app.services.db import get_setting, get_user

router = Router()

ADMIN_ID = 6801424999

POINTS_PER_USD = 5000
IQD_PER_USD = 1320
DEFAULT_MIN_WITHDRAW_POINTS = 50_000

WALLET_TEXTS = {"💼 محفظتي", "💼 عرض المحفظة"}
WITHDRAW_INFO_TEXTS = {"💳 وسائل السحب"}
BALANCE_PROFIT_TEXTS = {"📈 أرباحي"}
MOVEMENTS_TEXTS = {"📜 سجل الحركات"}
SMART_TIP_TEXTS = {"🎯 توصية مالية"}
BACK_TEXTS = {"⬅️ رجوع", "⬅️ رجوع للقائمة الرئيسية", "رجوع"}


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


def _safe_get(user: dict, key: str, default=0):
    try:
        return user.get(key, default)
    except Exception:
        try:
            return user[key]
        except Exception:
            return default


def _safe_text(value: object, default: str = "غير محدد") -> str:
    text = str(value or "").strip()
    return escape(text) if text else default


def _available_balance(balance: int, locked_balance: int) -> int:
    result = _to_int(balance) - _to_int(locked_balance)
    return result if result > 0 else 0


async def _min_withdraw_points() -> int:
    try:
        value = await get_setting("withdraw_min_points", DEFAULT_MIN_WITHDRAW_POINTS)
        amount = _to_int(value)
        return amount if amount > 0 else DEFAULT_MIN_WITHDRAW_POINTS
    except Exception:
        return DEFAULT_MIN_WITHDRAW_POINTS


def _main_menu_for(message: Message):
    is_admin = _is_admin(message.from_user.id) if message.from_user else False
    return main_menu(is_admin=is_admin)


def _wallet_menu_for(message: Message):
    is_admin = _is_admin(message.from_user.id) if message.from_user else False
    return wallet_menu(is_admin=is_admin)


def _build_intro(full_name: str) -> str:
    return (
        f"💼 <b>المحفظة الذكية | {full_name}</b>\n\n"
        "مرحبًا بك في مركزك المالي داخل <b>التضامن</b>.\n"
        "هنا تتابع رصيدك، أرباحك، استثماراتك، وسحبك بشكل واضح واحترافي."
    )


def _build_balances_section(balance: int, locked_balance: int, available_balance: int) -> str:
    return (
        "━━━━━━━━━━━━━━━\n"
        "<b>💳 الأرصدة الحالية</b>\n\n"
        f"• <b>الرصيد الحالي:</b> {_fmt_points(balance)} نقطة | {_fmt_usd(balance)} | {_fmt_iqd(balance)}\n"
        f"• <b>الرصيد المحجوز:</b> {_fmt_points(locked_balance)} نقطة | {_fmt_usd(locked_balance)} | {_fmt_iqd(locked_balance)}\n"
        f"• <b>الرصيد المتاح:</b> {_fmt_points(available_balance)} نقطة | {_fmt_usd(available_balance)} | {_fmt_iqd(available_balance)}"
    )


def _build_financial_section(total_invested: int, total_profit: int, total_withdrawn: int) -> str:
    return (
        "━━━━━━━━━━━━━━━\n"
        "<b>📊 ملخصك المالي</b>\n\n"
        f"• <b>إجمالي الاستثمار:</b> {_fmt_points(total_invested)} نقطة\n"
        f"• <b>إجمالي الأرباح:</b> {_fmt_points(total_profit)} نقطة\n"
        f"• <b>إجمالي السحوبات:</b> {_fmt_points(total_withdrawn)} نقطة"
    )


def _build_withdraw_section(available_balance: int, min_withdraw_points: int) -> str:
    withdraw_ready = available_balance >= min_withdraw_points
    status = "✅ مؤهل حاليًا" if withdraw_ready else "⏳ غير مؤهل حاليًا"
    needed = max(min_withdraw_points - available_balance, 0)

    extra = (
        "• <b>الحالة:</b> يمكنك الآن التوجه إلى قسم السحب إذا لم توجد قيود أخرى على الحساب\n"
        if withdraw_ready
        else f"• <b>المتبقي للوصول للحد الأدنى:</b> {_fmt_points(needed)} نقطة\n"
    )

    return (
        "━━━━━━━━━━━━━━━\n"
        "<b>🏧 حالة السحب</b>\n\n"
        f"• <b>الحد الأدنى للسحب:</b> {_fmt_points(min_withdraw_points)} نقطة | {_fmt_usd(min_withdraw_points)}\n"
        f"• <b>وضع السحب الحالي:</b> {status}\n"
        f"{extra}"
        "• <b>الوسائل المدعومة:</b> زين كاش ، ماستر كارد"
    )


def _build_wallet_notes() -> str:
    return (
        "━━━━━━━━━━━━━━━\n"
        "<b>ℹ️ معلومات مهمة</b>\n\n"
        "• <b>الرصيد الحالي:</b> مجموع نقاطك الظاهرة داخل الحساب\n"
        "• <b>الرصيد المحجوز:</b> نقاط مرتبطة بطلبات أو عمليات قيد المعالجة\n"
        "• <b>الرصيد المتاح:</b> المبلغ القابل للاستخدام في العمليات الحالية حسب حالة الحساب\n"
        "• السحب يتم عبر الوسائل المعتمدة بعد استيفاء الشروط"
    )


def _build_smart_tip(
    available_balance: int,
    total_invested: int,
    total_profit: int,
    total_withdrawn: int,
    min_withdraw_points: int,
) -> str:
    if total_invested <= 0 and available_balance < 10_000:
        return (
            "🧠 <b>توجيه ذكي</b>\n\n"
            "أنت الآن في مرحلة بناء الرصيد.\n"
            "الأفضل التركيز على الهدية اليومية، الإحالة، والنشاط المستمر حتى تجمع نقاط أكثر قبل بدء أول استثمار."
        )

    if total_invested <= 0 and available_balance >= 10_000:
        return (
            "🧠 <b>توجيه ذكي</b>\n\n"
            "رصيدك بدأ يتحسن بشكل جيد.\n"
            "هذه مرحلة مناسبة لمراجعة قسم الاستثمار واختيار أول عداد يناسب نمو حسابك."
        )

    if total_invested > 0 and available_balance < min_withdraw_points:
        return (
            "🧠 <b>توجيه ذكي</b>\n\n"
            "لديك نشاط استثماري جيد.\n"
            "الأفضل حاليًا هو الاستمرار بتجميع الأرباح، ومتابعة الترقية التدريجية أو دعم الرصيد عبر الإحالة والهدية اليومية."
        )

    if available_balance >= min_withdraw_points and total_withdrawn <= 0:
        return (
            "🧠 <b>توجيه ذكي</b>\n\n"
            "أنت وصلت إلى مرحلة قوية داخل المحفظة.\n"
            "لديك رصيد يسمح لك بالتفكير في السحب أو إعادة تدوير جزء من الرصيد نحو ترقية استثمارية أذكى."
        )

    if total_profit > 0 and total_withdrawn > 0:
        return (
            "🧠 <b>توجيه ذكي</b>\n\n"
            "حسابك يملك حركة مالية ممتازة.\n"
            "استمر بموازنة الأرباح بين السحب الذكي والترقية الذكية حتى تحافظ على نمو قوي ومستمر."
        )

    return (
        "🧠 <b>توجيه ذكي</b>\n\n"
        "تابع محفظتك باستمرار، ووازن بين الاستثمار والسحب والنشاط اليومي حتى تحافظ على أفضل نمو داخل التضامن."
    )


def _build_profit_text(total_profit: int, total_invested: int, total_withdrawn: int) -> str:
    profit_ratio = 0.0
    try:
        if total_invested > 0:
            profit_ratio = (float(total_profit) / float(total_invested)) * 100.0
    except Exception:
        profit_ratio = 0.0

    return (
        "📈 <b>مركز الأرباح</b>\n\n"
        f"• <b>إجمالي الأرباح المتراكمة:</b> {_fmt_points(total_profit)} نقطة | {_fmt_usd(total_profit)}\n"
        f"• <b>إجمالي الاستثمار المسجل:</b> {_fmt_points(total_invested)} نقطة\n"
        f"• <b>إجمالي السحوبات المنفذة:</b> {_fmt_points(total_withdrawn)} نقطة\n"
        f"• <b>معدل الربح مقارنة بالاستثمار:</b> {profit_ratio:.2f}%\n\n"
        "💡 الأرباح القوية لا تعني السحب فقط، بل تعني أيضًا إمكانية الترقية الذكية وتنمية الحساب."
    )


def _build_movements_text(
    balance: int,
    locked_balance: int,
    total_invested: int,
    total_profit: int,
    total_withdrawn: int,
) -> str:
    return (
        "📜 <b>سجل الحركات المختصر</b>\n\n"
        f"• <b>الرصيد الحالي:</b> {_fmt_points(balance)} نقطة\n"
        f"• <b>الرصيد المحجوز:</b> {_fmt_points(locked_balance)} نقطة\n"
        f"• <b>إجمالي الاستثمار:</b> {_fmt_points(total_invested)} نقطة\n"
        f"• <b>إجمالي الأرباح:</b> {_fmt_points(total_profit)} نقطة\n"
        f"• <b>إجمالي السحوبات:</b> {_fmt_points(total_withdrawn)} نقطة\n\n"
        "📌 هذا عرض مختصر، ويمكن لاحقًا تطويره إلى سجل تفصيلي كامل لكل العمليات المالية."
    )


def _build_methods_text(min_withdraw_points: int) -> str:
    return (
        "💳 <b>وسائل السحب المعتمدة</b>\n\n"
        "• <b>زين كاش</b>\n"
        "مناسبة للتحويلات المحلية والسحب السريع حسب توفر الخدمة.\n\n"
        "• <b>ماستر كارد</b>\n"
        "مناسبة للمستخدمين الذين يفضلون استلام السحب على البطاقة.\n\n"
        f"📌 <b>الحد الأدنى للسحب الحالي:</b> {_fmt_points(min_withdraw_points)} نقطة\n"
        "📌 يتم اعتماد وسيلة السحب عند إنشاء الطلب النهائي داخل قسم السحب."
    )


@router.message(F.text.in_(BACK_TEXTS))
async def back_to_main_handler(message: Message):
    await message.answer(
        "⬅️ تم الرجوع إلى القائمة الرئيسية.",
        reply_markup=_main_menu_for(message),
    )


@router.message(F.text.in_(WALLET_TEXTS))
async def wallet_menu_handler(message: Message):
    if not message.from_user:
        return

    user = await get_user(message.from_user.id)
    if not user:
        await message.answer("❌ لم يتم العثور على حسابك. اكتب /start أولاً.")
        return

    full_name = _safe_text(message.from_user.full_name, "عزيزي المستخدم")
    min_withdraw_points = await _min_withdraw_points()

    balance = _to_int(_safe_get(user, "balance", 0))
    locked_balance = _to_int(_safe_get(user, "locked_balance", 0))
    total_invested = _to_int(_safe_get(user, "total_invested", 0))
    total_profit = _to_int(_safe_get(user, "total_profit", 0))
    total_withdrawn = _to_int(_safe_get(user, "total_withdrawn", 0))

    available_balance = _available_balance(balance, locked_balance)

    text = "\n\n".join(
        [
            _build_intro(full_name),
            _build_balances_section(balance, locked_balance, available_balance),
            _build_financial_section(total_invested, total_profit, total_withdrawn),
            _build_withdraw_section(available_balance, min_withdraw_points),
            _build_wallet_notes(),
            _build_smart_tip(
                available_balance=available_balance,
                total_invested=total_invested,
                total_profit=total_profit,
                total_withdrawn=total_withdrawn,
                min_withdraw_points=min_withdraw_points,
            ),
        ]
    )

    await message.answer(
        text,
        reply_markup=_wallet_menu_for(message),
        parse_mode="HTML",
    )


@router.message(F.text.in_(WITHDRAW_INFO_TEXTS))
async def withdraw_methods_handler(message: Message):
    min_withdraw_points = await _min_withdraw_points()

    await message.answer(
        _build_methods_text(min_withdraw_points),
        reply_markup=_wallet_menu_for(message),
        parse_mode="HTML",
    )


@router.message(F.text.in_(BALANCE_PROFIT_TEXTS))
async def wallet_profit_handler(message: Message):
    if not message.from_user:
        return

    user = await get_user(message.from_user.id)
    if not user:
        await message.answer("❌ لم يتم العثور على حسابك. اكتب /start أولاً.")
        return

    total_profit = _to_int(_safe_get(user, "total_profit", 0))
    total_invested = _to_int(_safe_get(user, "total_invested", 0))
    total_withdrawn = _to_int(_safe_get(user, "total_withdrawn", 0))

    await message.answer(
        _build_profit_text(
            total_profit=total_profit,
            total_invested=total_invested,
            total_withdrawn=total_withdrawn,
        ),
        reply_markup=_wallet_menu_for(message),
        parse_mode="HTML",
    )


@router.message(F.text.in_(MOVEMENTS_TEXTS))
async def wallet_movements_handler(message: Message):
    if not message.from_user:
        return

    user = await get_user(message.from_user.id)
    if not user:
        await message.answer("❌ لم يتم العثور على حسابك. اكتب /start أولاً.")
        return

    balance = _to_int(_safe_get(user, "balance", 0))
    locked_balance = _to_int(_safe_get(user, "locked_balance", 0))
    total_invested = _to_int(_safe_get(user, "total_invested", 0))
    total_profit = _to_int(_safe_get(user, "total_profit", 0))
    total_withdrawn = _to_int(_safe_get(user, "total_withdrawn", 0))

    await message.answer(
        _build_movements_text(
            balance=balance,
            locked_balance=locked_balance,
            total_invested=total_invested,
            total_profit=total_profit,
            total_withdrawn=total_withdrawn,
        ),
        reply_markup=_wallet_menu_for(message),
        parse_mode="HTML",
    )


@router.message(F.text.in_(SMART_TIP_TEXTS))
async def wallet_smart_tip_handler(message: Message):
    if not message.from_user:
        return

    user = await get_user(message.from_user.id)
    if not user:
        await message.answer("❌ لم يتم العثور على حسابك. اكتب /start أولاً.")
        return

    min_withdraw_points = await _min_withdraw_points()

    balance = _to_int(_safe_get(user, "balance", 0))
    locked_balance = _to_int(_safe_get(user, "locked_balance", 0))
    total_invested = _to_int(_safe_get(user, "total_invested", 0))
    total_profit = _to_int(_safe_get(user, "total_profit", 0))
    total_withdrawn = _to_int(_safe_get(user, "total_withdrawn", 0))

    available_balance = _available_balance(balance, locked_balance)

    await message.answer(
        _build_smart_tip(
            available_balance=available_balance,
            total_invested=total_invested,
            total_profit=total_profit,
            total_withdrawn=total_withdrawn,
            min_withdraw_points=min_withdraw_points,
        ),
        reply_markup=_wallet_menu_for(message),
        parse_mode="HTML",
    )