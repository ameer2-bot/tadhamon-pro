from __future__ import annotations

import os


def _get_str(name: str, default: str = "", *, strip: bool = True) -> str:
    value = os.getenv(name, default)
    if value is None:
        value = default
    value = str(value)
    return value.strip() if strip else value


def _get_int(name: str, default: int) -> int:
    value = os.getenv(name)
    if value is None or str(value).strip() == "":
        return default
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return default


def _get_bool(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    if value is None:
        return default

    normalized = str(value).strip().lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    return default


class Settings:
    def __init__(self) -> None:
        # =========================================================
        # 🌍 ENV
        # =========================================================
        self.ENV: str = _get_str("ENV", "dev").lower()  # dev / prod
        if self.ENV not in {"dev", "prod"}:
            self.ENV = "dev"

        # =========================================================
        # 🔐 BOT TOKEN
        # =========================================================
        self.BOT_TOKEN: str = _get_str("BOT_TOKEN", "")
        if not self.BOT_TOKEN:
            raise RuntimeError("❌ BOT_TOKEN is missing in environment variables")

        # =========================================================
        # 🔐 API SECURITY
        # =========================================================
        self.API_KEY: str = _get_str("API_KEY", "tadhamon-secret-key")
        self.API_SECURITY_ENABLED: bool = _get_bool("API_SECURITY_ENABLED", True)

        # =========================================================
        # 💰 العملات
        # =========================================================
        self.POINTS_PER_USD: int = _get_int("POINTS_PER_USD", 5000)
        self.IQD_PER_USD: int = _get_int("IQD_PER_USD", 1320)

        # =========================================================
        # 🎁 الهدية اليومية
        # =========================================================
        self.DAILY_GIFT_POINTS: int = _get_int("DAILY_GIFT_POINTS", 250)
        self.DAILY_GIFT_COOLDOWN_HOURS: int = _get_int("DAILY_GIFT_COOLDOWN_HOURS", 24)

        # =========================================================
        # 👥 الإحالة
        # =========================================================
        self.REFERRAL_REWARD: int = _get_int("REFERRAL_REWARD", 100)

        # =========================================================
        # 🔁 التحويل
        # =========================================================
        self.TRANSFER_FEE_PER_1000: int = _get_int("TRANSFER_FEE_PER_1000", 100)
        self.TRANSFER_DAILY_LIMIT: int = _get_int("TRANSFER_DAILY_LIMIT", 20000)

        # =========================================================
        # 💸 السحب
        # =========================================================
        self.MIN_WITHDRAW_POINTS: int = _get_int("MIN_WITHDRAW_POINTS", 50000)

        # =========================================================
        # 🏦 القروض
        # =========================================================
        self.LOAN_MIN_COUNTER: int = _get_int("LOAN_MIN_COUNTER", 5000)
        self.LOAN_FACTOR: int = _get_int("LOAN_FACTOR", 90)

        # =========================================================
        # 👑 الأدمن
        # =========================================================
        self.ADMIN_ID: int = _get_int("ADMIN_ID", 6801424999)

        # =========================================================
        # ⚙️ DEBUG
        # =========================================================
        self.DEBUG: bool = _get_bool("DEBUG", True)

        # =========================================================
        # 🌐 BASE URL (API)
        # =========================================================
        self.BASE_URL: str = _get_str("BASE_URL", "http://127.0.0.1:8000").rstrip("/")

        # =========================================================
        # 💳 ZAINCASH
        # =========================================================
        default_zain_url = (
            "https://pg.zaincash.iq"
            if self.ENV == "prod"
            else "https://pg-api-uat.zaincash.iq"
        )

        self.ZAINCASH_BASE_URL: str = _get_str(
            "ZAINCASH_BASE_URL",
            default_zain_url,
        ).rstrip("/")

        self.ZAINCASH_CLIENT_ID: str = _get_str("ZAINCASH_CLIENT_ID", "")
        self.ZAINCASH_CLIENT_SECRET: str = _get_str("ZAINCASH_CLIENT_SECRET", "")
        self.ZAINCASH_API_KEY: str = _get_str("ZAINCASH_API_KEY", "")
        self.ZAINCASH_SERVICE_TYPE: str = _get_str("ZAINCASH_SERVICE_TYPE", "")

        self.ZAINCASH_SUCCESS_URL: str = _get_str(
            "ZAINCASH_SUCCESS_URL",
            f"{self.BASE_URL}/api/payments/zaincash/callback/success",
        )

        self.ZAINCASH_FAILURE_URL: str = _get_str(
            "ZAINCASH_FAILURE_URL",
            f"{self.BASE_URL}/api/payments/zaincash/callback/failure",
        )

        self.ZAINCASH_WEBHOOK_URL: str = _get_str(
            "ZAINCASH_WEBHOOK_URL",
            f"{self.BASE_URL}/api/payments/zaincash/webhook",
        )

        self.ZAINCASH_LANGUAGE: str = _get_str("ZAINCASH_LANGUAGE", "Ar")

        # =========================================================
        # 🔒 حماية إضافية
        # =========================================================
        self.RATE_LIMIT_ENABLED: bool = _get_bool("RATE_LIMIT_ENABLED", False)
        self.MAX_REQUESTS_PER_MINUTE: int = _get_int("MAX_REQUESTS_PER_MINUTE", 60)

        # =========================================================
        # ✅ تنظيف/حماية إضافية
        # =========================================================
        if self.POINTS_PER_USD <= 0:
            self.POINTS_PER_USD = 5000

        if self.IQD_PER_USD <= 0:
            self.IQD_PER_USD = 1320

        if self.DAILY_GIFT_POINTS < 0:
            self.DAILY_GIFT_POINTS = 250

        if self.DAILY_GIFT_COOLDOWN_HOURS <= 0:
            self.DAILY_GIFT_COOLDOWN_HOURS = 24

        if self.REFERRAL_REWARD < 0:
            self.REFERRAL_REWARD = 100

        if self.TRANSFER_FEE_PER_1000 < 0:
            self.TRANSFER_FEE_PER_1000 = 100

        if self.TRANSFER_DAILY_LIMIT < 0:
            self.TRANSFER_DAILY_LIMIT = 20000

        if self.MIN_WITHDRAW_POINTS < 0:
            self.MIN_WITHDRAW_POINTS = 50000

        if self.LOAN_MIN_COUNTER < 0:
            self.LOAN_MIN_COUNTER = 5000

        if self.LOAN_FACTOR < 0:
            self.LOAN_FACTOR = 90

        if self.MAX_REQUESTS_PER_MINUTE <= 0:
            self.MAX_REQUESTS_PER_MINUTE = 60


# =========================================================
# Instance
# =========================================================
settings = Settings()