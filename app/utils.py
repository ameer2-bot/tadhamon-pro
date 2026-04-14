from __future__ import annotations

from html import escape


# =========================================================
# ثوابت عامة
# =========================================================

ADMIN_ID = 6801424999

POINTS_PER_USD = 5000
IQD_PER_USD = 1320

BACK_TEXTS = {"⬅️ رجوع", "⬅️ رجوع للقائمة الرئيسية", "رجوع"}
CANCEL_TEXTS = {"إلغاء", "الغاء", "❌ إلغاء", "❌ إلغاء العملية", "/cancel"}


# =========================================================
# تحقق وصلاحيات
# =========================================================

def is_admin(user_id: int) -> bool:
    try:
        return int(user_id) == ADMIN_ID
    except Exception:
        return False


# =========================================================
# تحويلات وأرقام
# =========================================================

def to_int(value, default: int = 0) -> int:
    try:
        return int(value or 0)
    except Exception:
        return default


def to_float(value, default: float = 0.0) -> float:
    try:
        return float(value or 0)
    except Exception:
        return default


# =========================================================
# تنسيق
# =========================================================

def fmt_points(value: int) -> str:
    return f"{to_int(value):,}"


def fmt_usd(points: int) -> str:
    try:
        usd = float(to_int(points)) / float(POINTS_PER_USD)
        return f"{usd:,.2f}$"
    except Exception:
        return "0.00$"


def fmt_iqd(points: int) -> str:
    try:
        usd = float(to_int(points)) / float(POINTS_PER_USD)
        iqd = usd * float(IQD_PER_USD)
        return f"{iqd:,.0f} د.ع"
    except Exception:
        return "0 د.ع"


# =========================================================
# نصوص آمنة
# =========================================================

def safe_name(value: str | None, default: str = "مستخدم") -> str:
    text = str(value or "").strip()
    return escape(text) if text else default


def username_text(username: str | None) -> str:
    text = str(username or "").strip()
    return f"@{text}" if text else "بدون يوزر"


# =========================================================
# حالات النص
# =========================================================

def is_back_text(text: str) -> bool:
    return str(text or "").strip() in BACK_TEXTS


def is_cancel_text(text: str) -> bool:
    return str(text or "").strip() in CANCEL_TEXTS


# =========================================================
# حسابات عامة
# =========================================================

def available_balance(balance: int, locked_balance: int) -> int:
    value = to_int(balance) - to_int(locked_balance)
    return value if value > 0 else 0


def calc_fee(amount: int, fee_per_1000: int) -> int:
    amount = max(to_int(amount), 0)
    fee_per_1000 = max(to_int(fee_per_1000), 0)

    if amount <= 0 or fee_per_1000 <= 0:
        return 0

    units = (amount + 999) // 1000
    return units * fee_per_1000