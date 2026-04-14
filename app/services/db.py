from __future__ import annotations

import json
import os
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from typing import Any, AsyncIterator, Optional

import aiosqlite

DB_PATH = "data/bot.db"

WELCOME_BONUS_POINTS = 1000
DAILY_GIFT_DEFAULT_POINTS = 250
REFERRAL_DEFAULT_REWARD = 100

POINTS_PER_USD = 5000
IQD_PER_USD = 1320

PRICE_MULTIPLIER = 240
DEFAULT_WITHDRAW_MIN_POINTS = 50_000
DEFAULT_TRANSFER_DAILY_LIMIT = 20_000
DEFAULT_TRANSFER_FEE_PER_1000 = 100
DEFAULT_LOAN_MIN_COUNTER = 5_000
DEFAULT_LOAN_FACTOR = 90


# =========================================================
# الوقت والمساعدات العامة
# =========================================================
def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def now_iso() -> str:
    return now_utc().isoformat()


def add_days_iso(days: int) -> str:
    return (now_utc() + timedelta(days=days)).isoformat()


def _to_int(value: Any, default: int = 0) -> int:
    try:
        if value is None:
            return default
        if isinstance(value, bool):
            return int(value)
        return int(str(value).strip().replace(",", ""))
    except Exception:
        return default


def _to_float(value: Any, default: float = 0.0) -> float:
    try:
        if value is None:
            return default
        return float(value)
    except Exception:
        return default


def _json_dumps(value: Any) -> str:
    try:
        return json.dumps(value, ensure_ascii=False)
    except Exception:
        return "[]"


# =========================================================
# الاتصال
# =========================================================
@asynccontextmanager
async def get_db() -> AsyncIterator[aiosqlite.Connection]:
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    db = await aiosqlite.connect(DB_PATH)
    db.row_factory = aiosqlite.Row
    await db.execute("PRAGMA journal_mode=WAL;")
    await db.execute("PRAGMA foreign_keys=ON;")
    await db.execute("PRAGMA synchronous=NORMAL;")
    try:
        yield db
    finally:
        await db.close()


async def execute(query: str, *params: Any) -> None:
    async with get_db() as db:
        if len(params) == 1 and isinstance(params[0], tuple):
            await db.execute(query, params[0])
        else:
            await db.execute(query, params)
        await db.commit()


async def fetch_one(query: str, *params: Any) -> Optional[aiosqlite.Row]:
    async with get_db() as db:
        if len(params) == 1 and isinstance(params[0], tuple):
            cur = await db.execute(query, params[0])
        else:
            cur = await db.execute(query, params)
        row = await cur.fetchone()
        await cur.close()
        return row


async def fetch_all(query: str, *params: Any) -> list[aiosqlite.Row]:
    async with get_db() as db:
        if len(params) == 1 and isinstance(params[0], tuple):
            cur = await db.execute(query, params[0])
        else:
            cur = await db.execute(query, params)
        rows = await cur.fetchall()
        await cur.close()
        return rows


# =========================================================
# ترقية الجداول
# =========================================================
async def _table_exists(table_name: str) -> bool:
    row = await fetch_one(
        "SELECT name FROM sqlite_master WHERE type='table' AND name = ?",
        table_name,
    )
    return bool(row)


async def _table_columns(table_name: str) -> set[str]:
    exists = await _table_exists(table_name)
    if not exists:
        return set()
    rows = await fetch_all(f"PRAGMA table_info({table_name})")
    return {str(r["name"]) for r in rows}


async def _has_column(table_name: str, column_name: str) -> bool:
    cols = await _table_columns(table_name)
    return column_name in cols


async def _add_column_if_missing(table_name: str, column_sql: str, column_name: str) -> None:
    cols = await _table_columns(table_name)
    if column_name not in cols:
        await execute(f"ALTER TABLE {table_name} ADD COLUMN {column_sql}")


# =========================================================
# تهيئة قاعدة البيانات
# =========================================================
async def init_db() -> None:
    async with get_db() as db:
        # ---------------- users ----------------
        await db.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                username TEXT,
                full_name TEXT,
                balance INTEGER NOT NULL DEFAULT 0,
                locked_balance INTEGER NOT NULL DEFAULT 0,
                total_deposit INTEGER NOT NULL DEFAULT 0,
                total_withdraw INTEGER NOT NULL DEFAULT 0,
                total_profit INTEGER NOT NULL DEFAULT 0,
                total_invested INTEGER NOT NULL DEFAULT 0,
                invited_by INTEGER,
                is_banned INTEGER NOT NULL DEFAULT 0,
                is_verified INTEGER NOT NULL DEFAULT 0,
                kyc_status TEXT NOT NULL DEFAULT 'none',
                verified_at TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                last_seen_at TEXT NOT NULL
            )
            """
        )

        # ---------------- settings ----------------
        await db.execute(
            """
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )

        # ---------------- counters ----------------
        await db.execute(
            """
            CREATE TABLE IF NOT EXISTS counters (
                user_id INTEGER PRIMARY KEY,
                active_value INTEGER NOT NULL DEFAULT 0,
                last_profit_at TEXT,
                updated_at TEXT NOT NULL,
                FOREIGN KEY(user_id) REFERENCES users(user_id) ON DELETE CASCADE
            )
            """
        )

        # ---------------- daily gifts ----------------
        await db.execute(
            """
            CREATE TABLE IF NOT EXISTS daily_gifts (
                user_id INTEGER PRIMARY KEY,
                last_claim_at TEXT,
                streak_days INTEGER NOT NULL DEFAULT 0,
                updated_at TEXT NOT NULL,
                FOREIGN KEY(user_id) REFERENCES users(user_id) ON DELETE CASCADE
            )
            """
        )

        # ---------------- referrals ----------------
        await db.execute(
            """
            CREATE TABLE IF NOT EXISTS referrals (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                inviter_id INTEGER NOT NULL,
                invited_id INTEGER NOT NULL UNIQUE,
                reward_points INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            )
            """
        )

        # ---------------- invest log ----------------
        await db.execute(
            """
            CREATE TABLE IF NOT EXISTS invest_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                counter_value INTEGER NOT NULL,
                price INTEGER NOT NULL DEFAULT 0,
                action TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )

        # ---------------- transfers ----------------
        await db.execute(
            """
            CREATE TABLE IF NOT EXISTS transfers (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                sender_id INTEGER NOT NULL,
                target_id INTEGER NOT NULL,
                amount INTEGER NOT NULL,
                fee INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            )
            """
        )

        # ---------------- withdraw orders ----------------
        await db.execute(
            """
            CREATE TABLE IF NOT EXISTS withdraw_orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                amount INTEGER NOT NULL DEFAULT 0,
                points INTEGER NOT NULL DEFAULT 0,
                method TEXT,
                wallet_info TEXT,
                status TEXT NOT NULL DEFAULT 'pending',
                note TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )

        # ---------------- loan main table ----------------
        await db.execute(
            """
            CREATE TABLE IF NOT EXISTS loans (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                counter_value INTEGER NOT NULL DEFAULT 0,
                principal INTEGER NOT NULL DEFAULT 0,
                plan_months INTEGER NOT NULL DEFAULT 0,
                interest_rate REAL NOT NULL DEFAULT 0,
                total_repay INTEGER NOT NULL DEFAULT 0,
                monthly_installment INTEGER NOT NULL DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'pending',
                requested_at TEXT NOT NULL,
                approved_at TEXT,
                rejected_at TEXT,
                started_at TEXT,
                ends_at TEXT,
                next_due_at TEXT,
                last_reminder_at TEXT,
                paid_amount INTEGER NOT NULL DEFAULT 0,
                remaining_amount INTEGER NOT NULL DEFAULT 0,
                late_amount INTEGER NOT NULL DEFAULT 0,
                admin_id INTEGER,
                admin_note TEXT,
                auto_deduct_enabled INTEGER NOT NULL DEFAULT 1,
                closed_at TEXT,
                updated_at TEXT NOT NULL,
                FOREIGN KEY(user_id) REFERENCES users(user_id) ON DELETE CASCADE
            )
            """
        )

        # ---------------- loan installments ----------------
        await db.execute(
            """
            CREATE TABLE IF NOT EXISTS loan_installments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                loan_id INTEGER NOT NULL,
                installment_no INTEGER NOT NULL,
                due_at TEXT NOT NULL,
                amount INTEGER NOT NULL DEFAULT 0,
                paid_amount INTEGER NOT NULL DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'pending',
                paid_at TEXT,
                updated_at TEXT NOT NULL,
                FOREIGN KEY(loan_id) REFERENCES loans(id) ON DELETE CASCADE
            )
            """
        )

        # ---------------- loan ledger ----------------
        await db.execute(
            """
            CREATE TABLE IF NOT EXISTS loan_ledger (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                loan_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                event_type TEXT NOT NULL,
                amount INTEGER NOT NULL DEFAULT 0,
                note TEXT,
                meta_json TEXT,
                created_at TEXT NOT NULL,
                FOREIGN KEY(loan_id) REFERENCES loans(id) ON DELETE CASCADE
            )
            """
        )

        # ---------------- payment orders ----------------
        await db.execute(
            """
            CREATE TABLE IF NOT EXISTS payment_orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                provider TEXT,
                method TEXT,
                amount_iqd INTEGER NOT NULL DEFAULT 0,
                amount_usd REAL NOT NULL DEFAULT 0,
                points INTEGER NOT NULL DEFAULT 0,
                external_id TEXT,
                proof_file_id TEXT,
                status TEXT NOT NULL DEFAULT 'pending',
                raw_response TEXT,
                raw_callback TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )

        # ---------------- wallet transactions ----------------
        await db.execute(
            """
            CREATE TABLE IF NOT EXISTS wallet_transactions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                tx_type TEXT NOT NULL,
                amount INTEGER NOT NULL DEFAULT 0,
                balance_before INTEGER NOT NULL DEFAULT 0,
                balance_after INTEGER NOT NULL DEFAULT 0,
                ref_type TEXT,
                ref_id INTEGER,
                note TEXT,
                created_at TEXT NOT NULL
            )
            """
        )

        # ---------------- force join chats ----------------
        await db.execute(
            """
            CREATE TABLE IF NOT EXISTS force_join_chats (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                username TEXT,
                chat_id TEXT,
                chat_type TEXT NOT NULL DEFAULT 'channel',
                is_enabled INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )

        # ---------------- kyc requests ----------------
        await db.execute(
            """
            CREATE TABLE IF NOT EXISTS kyc_requests (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                full_name TEXT NOT NULL DEFAULT '',
                phone TEXT NOT NULL DEFAULT '',

                document_type TEXT NOT NULL DEFAULT '',
                document_number TEXT NOT NULL DEFAULT '',
                document_file_id TEXT NOT NULL DEFAULT '',
                selfie_file_id TEXT NOT NULL DEFAULT '',

                doc_type TEXT NOT NULL DEFAULT '',
                doc_number TEXT NOT NULL DEFAULT '',
                doc_file_id TEXT NOT NULL DEFAULT '',
                selfie_photo_id TEXT,

                status TEXT NOT NULL DEFAULT 'pending',
                admin_note TEXT,
                reviewed_by INTEGER,
                reviewed_at TEXT,
                created_at TEXT NOT NULL DEFAULT '',
                updated_at TEXT NOT NULL DEFAULT '',
                FOREIGN KEY(user_id) REFERENCES users(user_id) ON DELETE CASCADE
            )
            """
        )

        await db.commit()

    # ---------------- ترقيات الأعمدة القديمة ----------------
    for col_sql, col_name in [
        ("locked_balance INTEGER NOT NULL DEFAULT 0", "locked_balance"),
        ("total_deposit INTEGER NOT NULL DEFAULT 0", "total_deposit"),
        ("total_withdraw INTEGER NOT NULL DEFAULT 0", "total_withdraw"),
        ("total_profit INTEGER NOT NULL DEFAULT 0", "total_profit"),
        ("total_invested INTEGER NOT NULL DEFAULT 0", "total_invested"),
        ("invited_by INTEGER", "invited_by"),
        ("is_banned INTEGER NOT NULL DEFAULT 0", "is_banned"),
        ("is_verified INTEGER NOT NULL DEFAULT 0", "is_verified"),
        ("kyc_status TEXT NOT NULL DEFAULT 'none'", "kyc_status"),
        ("verified_at TEXT", "verified_at"),
        ("updated_at TEXT NOT NULL DEFAULT ''", "updated_at"),
        ("last_seen_at TEXT NOT NULL DEFAULT ''", "last_seen_at"),
    ]:
        await _add_column_if_missing("users", col_sql, col_name)

    for col_sql, col_name in [
        ("updated_at TEXT NOT NULL DEFAULT ''", "updated_at"),
    ]:
        await _add_column_if_missing("settings", col_sql, col_name)

    for col_sql, col_name in [
        ("active_value INTEGER NOT NULL DEFAULT 0", "active_value"),
        ("last_profit_at TEXT", "last_profit_at"),
        ("updated_at TEXT NOT NULL DEFAULT ''", "updated_at"),
    ]:
        await _add_column_if_missing("counters", col_sql, col_name)

    for col_sql, col_name in [
        ("updated_at TEXT NOT NULL DEFAULT ''", "updated_at"),
    ]:
        await _add_column_if_missing("daily_gifts", col_sql, col_name)

    for col_sql, col_name in [
        ("points INTEGER NOT NULL DEFAULT 0", "points"),
        ("note TEXT", "note"),
        ("updated_at TEXT NOT NULL DEFAULT ''", "updated_at"),
    ]:
        await _add_column_if_missing("withdraw_orders", col_sql, col_name)

    for col_sql, col_name in [
        ("counter_value INTEGER NOT NULL DEFAULT 0", "counter_value"),
        ("principal INTEGER NOT NULL DEFAULT 0", "principal"),
        ("plan_months INTEGER NOT NULL DEFAULT 0", "plan_months"),
        ("interest_rate REAL NOT NULL DEFAULT 0", "interest_rate"),
        ("total_repay INTEGER NOT NULL DEFAULT 0", "total_repay"),
        ("monthly_installment INTEGER NOT NULL DEFAULT 0", "monthly_installment"),
        ("requested_at TEXT NOT NULL DEFAULT ''", "requested_at"),
        ("approved_at TEXT", "approved_at"),
        ("rejected_at TEXT", "rejected_at"),
        ("started_at TEXT", "started_at"),
        ("ends_at TEXT", "ends_at"),
        ("next_due_at TEXT", "next_due_at"),
        ("last_reminder_at TEXT", "last_reminder_at"),
        ("paid_amount INTEGER NOT NULL DEFAULT 0", "paid_amount"),
        ("remaining_amount INTEGER NOT NULL DEFAULT 0", "remaining_amount"),
        ("late_amount INTEGER NOT NULL DEFAULT 0", "late_amount"),
        ("admin_id INTEGER", "admin_id"),
        ("admin_note TEXT", "admin_note"),
        ("auto_deduct_enabled INTEGER NOT NULL DEFAULT 1", "auto_deduct_enabled"),
        ("closed_at TEXT", "closed_at"),
        ("updated_at TEXT NOT NULL DEFAULT ''", "updated_at"),
    ]:
        await _add_column_if_missing("loans", col_sql, col_name)

    for col_sql, col_name in [
        ("paid_amount INTEGER NOT NULL DEFAULT 0", "paid_amount"),
        ("status TEXT NOT NULL DEFAULT 'pending'", "status"),
        ("paid_at TEXT", "paid_at"),
        ("updated_at TEXT NOT NULL DEFAULT ''", "updated_at"),
    ]:
        await _add_column_if_missing("loan_installments", col_sql, col_name)

    for col_sql, col_name in [
        ("proof_file_id TEXT", "proof_file_id"),
        ("raw_response TEXT", "raw_response"),
        ("raw_callback TEXT", "raw_callback"),
        ("updated_at TEXT NOT NULL DEFAULT ''", "updated_at"),
    ]:
        await _add_column_if_missing("payment_orders", col_sql, col_name)

    for col_sql, col_name in [
        ("ref_type TEXT", "ref_type"),
        ("ref_id INTEGER", "ref_id"),
        ("note TEXT", "note"),
    ]:
        await _add_column_if_missing("wallet_transactions", col_sql, col_name)

    for col_sql, col_name in [
        ("username TEXT", "username"),
        ("chat_id TEXT", "chat_id"),
        ("chat_type TEXT NOT NULL DEFAULT 'channel'", "chat_type"),
        ("is_enabled INTEGER NOT NULL DEFAULT 1", "is_enabled"),
        ("created_at TEXT NOT NULL DEFAULT ''", "created_at"),
        ("updated_at TEXT NOT NULL DEFAULT ''", "updated_at"),
    ]:
        await _add_column_if_missing("force_join_chats", col_sql, col_name)

    for col_sql, col_name in [
        ("full_name TEXT NOT NULL DEFAULT ''", "full_name"),
        ("phone TEXT NOT NULL DEFAULT ''", "phone"),

        ("document_type TEXT NOT NULL DEFAULT ''", "document_type"),
        ("document_number TEXT NOT NULL DEFAULT ''", "document_number"),
        ("document_file_id TEXT NOT NULL DEFAULT ''", "document_file_id"),
        ("selfie_file_id TEXT NOT NULL DEFAULT ''", "selfie_file_id"),

        ("doc_type TEXT NOT NULL DEFAULT ''", "doc_type"),
        ("doc_number TEXT NOT NULL DEFAULT ''", "doc_number"),
        ("doc_file_id TEXT NOT NULL DEFAULT ''", "doc_file_id"),
        ("selfie_photo_id TEXT", "selfie_photo_id"),

        ("status TEXT NOT NULL DEFAULT 'pending'", "status"),
        ("admin_note TEXT", "admin_note"),
        ("reviewed_by INTEGER", "reviewed_by"),
        ("reviewed_at TEXT", "reviewed_at"),
        ("created_at TEXT NOT NULL DEFAULT ''", "created_at"),
        ("updated_at TEXT NOT NULL DEFAULT ''", "updated_at"),
    ]:
        await _add_column_if_missing("kyc_requests", col_sql, col_name)

    # ---------------- تعبئة القيم الفارغة ----------------
    now = now_iso()
    await execute("UPDATE users SET updated_at = ? WHERE COALESCE(updated_at, '') = ''", now)
    await execute("UPDATE users SET last_seen_at = ? WHERE COALESCE(last_seen_at, '') = ''", now)
    await execute("UPDATE users SET kyc_status = 'none' WHERE COALESCE(kyc_status, '') = ''",)
    await execute("UPDATE settings SET updated_at = ? WHERE COALESCE(updated_at, '') = ''", now)
    await execute("UPDATE counters SET updated_at = ? WHERE COALESCE(updated_at, '') = ''", now)
    await execute("UPDATE daily_gifts SET updated_at = ? WHERE COALESCE(updated_at, '') = ''", now)
    await execute("UPDATE withdraw_orders SET updated_at = ? WHERE COALESCE(updated_at, '') = ''", now)
    await execute("UPDATE loans SET requested_at = ? WHERE COALESCE(requested_at, '') = ''", now)
    await execute("UPDATE loans SET updated_at = ? WHERE COALESCE(updated_at, '') = ''", now)
    await execute("UPDATE loan_installments SET updated_at = ? WHERE COALESCE(updated_at, '') = ''", now)
    await execute("UPDATE payment_orders SET updated_at = ? WHERE COALESCE(updated_at, '') = ''", now)
    await execute("UPDATE force_join_chats SET created_at = ? WHERE COALESCE(created_at, '') = ''", now)
    await execute("UPDATE force_join_chats SET updated_at = ? WHERE COALESCE(updated_at, '') = ''", now)
    await execute("UPDATE kyc_requests SET created_at = ? WHERE COALESCE(created_at, '') = ''", now)
    await execute("UPDATE kyc_requests SET updated_at = ? WHERE COALESCE(updated_at, '') = ''", now)

    await execute("UPDATE kyc_requests SET full_name = '' WHERE full_name IS NULL")
    await execute("UPDATE kyc_requests SET phone = '' WHERE phone IS NULL")

    if await _has_column("kyc_requests", "document_type"):
        await execute("UPDATE kyc_requests SET document_type = '' WHERE document_type IS NULL")
    if await _has_column("kyc_requests", "document_number"):
        await execute("UPDATE kyc_requests SET document_number = '' WHERE document_number IS NULL")
    if await _has_column("kyc_requests", "document_file_id"):
        await execute("UPDATE kyc_requests SET document_file_id = '' WHERE document_file_id IS NULL")
    if await _has_column("kyc_requests", "selfie_file_id"):
        await execute("UPDATE kyc_requests SET selfie_file_id = '' WHERE selfie_file_id IS NULL")

    if await _has_column("kyc_requests", "doc_type"):
        await execute("UPDATE kyc_requests SET doc_type = '' WHERE doc_type IS NULL")
    if await _has_column("kyc_requests", "doc_number"):
        await execute("UPDATE kyc_requests SET doc_number = '' WHERE doc_number IS NULL")
    if await _has_column("kyc_requests", "doc_file_id"):
        await execute("UPDATE kyc_requests SET doc_file_id = '' WHERE doc_file_id IS NULL")
    if await _has_column("kyc_requests", "selfie_photo_id"):
        await execute("UPDATE kyc_requests SET selfie_photo_id = '' WHERE selfie_photo_id IS NULL")

    await execute("UPDATE kyc_requests SET status = 'pending' WHERE COALESCE(status, '') = ''")

    # ---------------- إنشاء الفهارس بعد الترقية ----------------
    await execute("CREATE INDEX IF NOT EXISTS idx_users_username ON users(username)")
    await execute("CREATE INDEX IF NOT EXISTS idx_loans_user_status ON loans(user_id, status)")
    await execute("CREATE INDEX IF NOT EXISTS idx_loans_next_due_at ON loans(next_due_at)")
    await execute("CREATE INDEX IF NOT EXISTS idx_loan_installments_loan ON loan_installments(loan_id)")
    await execute("CREATE INDEX IF NOT EXISTS idx_loan_installments_due ON loan_installments(due_at, status)")
    await execute("CREATE INDEX IF NOT EXISTS idx_loan_ledger_loan ON loan_ledger(loan_id)")
    await execute("CREATE INDEX IF NOT EXISTS idx_withdraw_orders_user_status ON withdraw_orders(user_id, status)")
    await execute("CREATE INDEX IF NOT EXISTS idx_referrals_inviter ON referrals(inviter_id)")
    await execute("CREATE INDEX IF NOT EXISTS idx_referrals_invited ON referrals(invited_id)")
    await execute("CREATE INDEX IF NOT EXISTS idx_force_join_enabled ON force_join_chats(is_enabled)")
    await execute("CREATE INDEX IF NOT EXISTS idx_kyc_requests_user_id ON kyc_requests(user_id)")
    await execute("CREATE INDEX IF NOT EXISTS idx_kyc_requests_status ON kyc_requests(status)")

    if await _has_column("kyc_requests", "document_number"):
        await execute("CREATE INDEX IF NOT EXISTS idx_kyc_requests_document_number ON kyc_requests(document_number)")
    if await _has_column("kyc_requests", "doc_number"):
        await execute("CREATE INDEX IF NOT EXISTS idx_kyc_requests_doc_number ON kyc_requests(doc_number)")

    defaults = {
        "welcome_bonus": str(WELCOME_BONUS_POINTS),
        "daily_gift_points": str(DAILY_GIFT_DEFAULT_POINTS),
        "referral_reward_points": str(REFERRAL_DEFAULT_REWARD),
        "points_per_usd": str(POINTS_PER_USD),
        "iqd_per_usd": str(IQD_PER_USD),
        "price_multiplier": str(PRICE_MULTIPLIER),
        "withdraw_min_points": str(DEFAULT_WITHDRAW_MIN_POINTS),
        "transfer_daily_limit": str(DEFAULT_TRANSFER_DAILY_LIMIT),
        "transfer_fee_per_1000": str(DEFAULT_TRANSFER_FEE_PER_1000),
        "loan_min_counter": str(DEFAULT_LOAN_MIN_COUNTER),
        "loan_factor": str(DEFAULT_LOAN_FACTOR),
        "support_username": "@AmeerAliam",
        "support_button_enabled": "1",
        "support_button_text": "🌐 رابط الدعم",
        "support_button_url": "https://t.me/AmeerAliam",
        "support_publish_type": "always",
        "support_publish_hours": "24",
        "force_join_enabled": "0",
    }

    for key, value in defaults.items():
        row = await fetch_one("SELECT key FROM settings WHERE key = ?", key)
        if not row:
            await execute(
                "INSERT INTO settings(key, value, updated_at) VALUES(?, ?, ?)",
                key,
                value,
                now_iso(),
            )


# =========================================================
# المستخدمين
# =========================================================
async def ensure_user(user_id: int, username: str | None = None, full_name: str | None = None) -> bool:
    row = await fetch_one("SELECT * FROM users WHERE user_id = ?", user_id)
    now = now_iso()
    is_new_user = row is None

    if row:
        new_username = row["username"] if username is None else (username or "")
        new_full_name = row["full_name"] if full_name is None else (full_name or "")

        await execute(
            """
            UPDATE users
            SET username = ?, full_name = ?, updated_at = ?, last_seen_at = ?
            WHERE user_id = ?
            """,
            new_username,
            new_full_name,
            now,
            now,
            user_id,
        )
    else:
        await execute(
            """
            INSERT INTO users (
                user_id, username, full_name, balance, locked_balance,
                total_deposit, total_withdraw, total_profit, total_invested,
                invited_by, is_banned, is_verified, kyc_status, verified_at,
                created_at, updated_at, last_seen_at
            ) VALUES (?, ?, ?, 0, 0, 0, 0, 0, 0, NULL, 0, 0, 'none', NULL, ?, ?, ?)
            """,
            user_id,
            username or "",
            full_name or "",
            now,
            now,
            now,
        )

    counter = await fetch_one("SELECT user_id FROM counters WHERE user_id = ?", user_id)
    if not counter:
        await execute(
            "INSERT INTO counters(user_id, active_value, last_profit_at, updated_at) VALUES(?, 0, NULL, ?)",
            user_id,
            now,
        )

    gift = await fetch_one("SELECT user_id FROM daily_gifts WHERE user_id = ?", user_id)
    if not gift:
        await execute(
            "INSERT INTO daily_gifts(user_id, last_claim_at, streak_days, updated_at) VALUES(?, NULL, 0, ?)",
            user_id,
            now,
        )

    return is_new_user


async def get_user(user_id: int) -> Optional[aiosqlite.Row]:
    return await fetch_one("SELECT * FROM users WHERE user_id = ?", user_id)


async def user_exists(user_id: int) -> bool:
    row = await fetch_one("SELECT user_id FROM users WHERE user_id = ? LIMIT 1", user_id)
    return bool(row)


async def get_counter(user_id: int) -> Optional[aiosqlite.Row]:
    return await fetch_one("SELECT * FROM counters WHERE user_id = ?", user_id)


async def get_active_counter_value(user_id: int) -> int:
    row = await get_counter(user_id)
    if not row:
        return 0
    return _to_int(row["active_value"])


async def set_active_counter(user_id: int, value: int) -> None:
    await execute(
        """
        INSERT INTO counters(user_id, active_value, last_profit_at, updated_at)
        VALUES(?, ?, NULL, ?)
        ON CONFLICT(user_id) DO UPDATE SET
            active_value = excluded.active_value,
            updated_at = excluded.updated_at
        """,
        user_id,
        _to_int(value),
        now_iso(),
    )


async def ban_user(user_id: int) -> None:
    await execute(
        "UPDATE users SET is_banned = 1, updated_at = ? WHERE user_id = ?",
        now_iso(),
        user_id,
    )


async def unban_user(user_id: int) -> None:
    await execute(
        "UPDATE users SET is_banned = 0, updated_at = ? WHERE user_id = ?",
        now_iso(),
        user_id,
    )


# =========================================================
# الإعدادات
# =========================================================
async def get_setting(key: str, default: Any = None) -> Any:
    row = await fetch_one("SELECT value FROM settings WHERE key = ?", key)
    if not row:
        return default
    return row["value"]


async def set_setting(key: str, value: Any) -> None:
    now = now_iso()
    await execute(
        """
        INSERT INTO settings(key, value, updated_at) VALUES(?, ?, ?)
        ON CONFLICT(key) DO UPDATE SET
            value = excluded.value,
            updated_at = excluded.updated_at
        """,
        key,
        str(value),
        now,
    )


# =========================================================
# الرصيد
# =========================================================
async def add_balance(
    user_id: int,
    amount: int,
    tx_type: str = "manual",
    note: str = "",
    ref_type: str | None = None,
    ref_id: int | None = None,
) -> None:
    user = await get_user(user_id)
    if not user:
        await ensure_user(user_id)
        user = await get_user(user_id)

    if not user:
        return

    before = _to_int(user["balance"])
    after = before + _to_int(amount)

    now = now_iso()
    await execute(
        "UPDATE users SET balance = ?, updated_at = ?, last_seen_at = ? WHERE user_id = ?",
        after,
        now,
        now,
        user_id,
    )

    await execute(
        """
        INSERT INTO wallet_transactions(
            user_id, tx_type, amount, balance_before, balance_after, ref_type, ref_id, note, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        user_id,
        tx_type,
        _to_int(amount),
        before,
        after,
        ref_type,
        ref_id,
        note,
        now,
    )


async def deduct_balance(
    user_id: int,
    amount: int,
    tx_type: str = "manual",
    note: str = "",
    ref_type: str | None = None,
    ref_id: int | None = None,
) -> bool:
    user = await get_user(user_id)
    if not user:
        return False

    amount = _to_int(amount)
    before = _to_int(user["balance"])
    if before < amount:
        return False

    after = before - amount
    now = now_iso()

    await execute(
        "UPDATE users SET balance = ?, updated_at = ?, last_seen_at = ? WHERE user_id = ?",
        after,
        now,
        now,
        user_id,
    )

    await execute(
        """
        INSERT INTO wallet_transactions(
            user_id, tx_type, amount, balance_before, balance_after, ref_type, ref_id, note, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        user_id,
        tx_type,
        -amount,
        before,
        after,
        ref_type,
        ref_id,
        note,
        now,
    )
    return True


async def set_locked_balance(user_id: int, amount: int) -> None:
    await execute(
        "UPDATE users SET locked_balance = ?, updated_at = ? WHERE user_id = ?",
        _to_int(amount),
        now_iso(),
        user_id,
    )


# =========================================================
# الاستثمار
# =========================================================
async def add_invest_log(user_id: int, counter_value: int, price: int, action: str) -> None:
    await execute(
        """
        INSERT INTO invest_log(user_id, counter_value, price, action, created_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        user_id,
        _to_int(counter_value),
        _to_int(price),
        action,
        now_iso(),
    )


async def increase_total_invested(user_id: int, amount: int) -> None:
    await execute(
        """
        UPDATE users
        SET total_invested = COALESCE(total_invested, 0) + ?,
            updated_at = ?
        WHERE user_id = ?
        """,
        _to_int(amount),
        now_iso(),
        user_id,
    )


async def increase_total_profit(user_id: int, amount: int) -> None:
    await execute(
        """
        UPDATE users
        SET total_profit = COALESCE(total_profit, 0) + ?,
            updated_at = ?
        WHERE user_id = ?
        """,
        _to_int(amount),
        now_iso(),
        user_id,
    )


async def get_investments_summary(user_id: int) -> dict[str, Any]:
    user = await fetch_one(
        """
        SELECT
            user_id,
            balance,
            total_invested,
            total_profit,
            total_withdraw
        FROM users
        WHERE user_id = ?
        """,
        user_id,
    ) or {}

    counter = await fetch_one(
        """
        SELECT
            active_value,
            last_profit_at,
            updated_at
        FROM counters
        WHERE user_id = ?
        """,
        user_id,
    ) or {}

    invest_logs = await fetch_all(
        """
        SELECT
            counter_value,
            price,
            action,
            created_at
        FROM invest_log
        WHERE user_id = ?
        ORDER BY id DESC
        LIMIT 10
        """,
        user_id,
    ) or []

    active_counter = _to_int(counter["active_value"]) if counter else 0
    daily_profit = active_counter

    return {
        "user_id": _to_int(user["user_id"]) if user else user_id,
        "balance": _to_int(user["balance"]) if user else 0,
        "total_invested": _to_int(user["total_invested"]) if user else 0,
        "total_profit": _to_int(user["total_profit"]) if user else 0,
        "total_withdrawn": _to_int(user["total_withdraw"]) if user else 0,
        "active_counter": active_counter,
        "total_owned_value": active_counter,
        "daily_profit": daily_profit,
        "last_profit_at": counter["last_profit_at"] if counter else None,
        "recent_logs": invest_logs,
    }


# =========================================================
# الهدية اليومية
# =========================================================
async def get_daily_gift(user_id: int) -> Optional[aiosqlite.Row]:
    return await fetch_one("SELECT * FROM daily_gifts WHERE user_id = ?", user_id)


async def can_claim_daily_gift(user_id: int, cooldown_hours: int = 24) -> tuple[bool, Optional[datetime]]:
    row = await get_daily_gift(user_id)
    if not row or not row["last_claim_at"]:
        return True, None

    try:
        last_claim = datetime.fromisoformat(str(row["last_claim_at"]))
    except Exception:
        return True, None

    next_claim = last_claim + timedelta(hours=cooldown_hours)
    now = now_utc()
    return now >= next_claim, next_claim


async def claim_daily_gift(user_id: int, amount: int) -> tuple[bool, str, int]:
    await ensure_user(user_id)
    gift = await get_daily_gift(user_id)
    now = now_utc()

    can_claim, _ = await can_claim_daily_gift(user_id, 24)
    if not can_claim:
        return False, "لم يحن وقت الهدية اليومية بعد.", _to_int(gift["streak_days"]) if gift else 0

    streak = 1
    if gift and gift["last_claim_at"]:
        try:
            last_claim = datetime.fromisoformat(str(gift["last_claim_at"]))
            diff = now - last_claim
            if diff <= timedelta(hours=48):
                streak = _to_int(gift["streak_days"]) + 1
            else:
                streak = 1
        except Exception:
            streak = 1

    await execute(
        """
        INSERT INTO daily_gifts(user_id, last_claim_at, streak_days, updated_at)
        VALUES(?, ?, ?, ?)
        ON CONFLICT(user_id) DO UPDATE SET
            last_claim_at = excluded.last_claim_at,
            streak_days = excluded.streak_days,
            updated_at = excluded.updated_at
        """,
        user_id,
        now.isoformat(),
        streak,
        now.isoformat(),
    )

    await add_balance(
        user_id=user_id,
        amount=_to_int(amount),
        tx_type="daily_gift",
        note="استلام الهدية اليومية",
        ref_type="daily_gift",
        ref_id=None,
    )
    return True, "تم استلام الهدية اليومية بنجاح.", streak


# =========================================================
# الإحالات
# =========================================================
async def create_referral(
    inviter_id: int,
    invited_id: int,
    reward_points: int | None = None,
) -> bool:
    if _to_int(inviter_id) <= 0 or _to_int(invited_id) <= 0:
        return False

    if _to_int(inviter_id) == _to_int(invited_id):
        return False

    existing = await fetch_one(
        "SELECT id FROM referrals WHERE invited_id = ? LIMIT 1",
        invited_id,
    )
    if existing:
        return False

    await ensure_user(inviter_id)
    await ensure_user(invited_id)

    reward = _to_int(
        reward_points
        if reward_points is not None
        else await get_setting("referral_reward_points", REFERRAL_DEFAULT_REWARD)
    )

    await execute(
        """
        INSERT INTO referrals(inviter_id, invited_id, reward_points, created_at)
        VALUES (?, ?, ?, ?)
        """,
        inviter_id,
        invited_id,
        reward,
        now_iso(),
    )

    await add_balance(
        inviter_id,
        reward,
        tx_type="referral_reward",
        note=f"مكافأة إحالة المستخدم {invited_id}",
        ref_type="referral",
        ref_id=invited_id,
    )

    await execute(
        """
        UPDATE users
        SET invited_by = ?, updated_at = ?
        WHERE user_id = ?
        """,
        inviter_id,
        now_iso(),
        invited_id,
    )

    return True


async def process_referral(inviter_id: int, invited_id: int) -> bool:
    return await create_referral(inviter_id, invited_id)


async def get_referrals_count(user_id: int) -> int:
    row = await fetch_one(
        """
        SELECT COUNT(*) AS c
        FROM referrals
        WHERE inviter_id = ?
        """,
        user_id,
    )
    return _to_int(row["c"]) if row else 0


async def get_referral_stats(user_id: int) -> dict[str, Any]:
    count_row = await fetch_one(
        """
        SELECT COUNT(*) AS total_referrals,
               COALESCE(SUM(reward_points), 0) AS total_rewards
        FROM referrals
        WHERE inviter_id = ?
        """,
        user_id,
    )

    recent_referrals = await fetch_all(
        """
        SELECT
            r.id,
            r.inviter_id,
            r.invited_id,
            r.reward_points,
            r.created_at,
            u.username,
            u.full_name
        FROM referrals r
        LEFT JOIN users u ON u.user_id = r.invited_id
        WHERE r.inviter_id = ?
        ORDER BY r.id DESC
        LIMIT 20
        """,
        user_id,
    )

    return {
        "user_id": _to_int(user_id),
        "referrals_count": _to_int(count_row["total_referrals"]) if count_row else 0,
        "total_referrals": _to_int(count_row["total_referrals"]) if count_row else 0,
        "total_rewards": _to_int(count_row["total_rewards"]) if count_row else 0,
        "recent_referrals": recent_referrals or [],
    }


# =========================================================
# التحويلات
# =========================================================
async def create_transfer(sender_id: int, target_id: int, amount: int, fee: int) -> bool:
    total = _to_int(amount) + _to_int(fee)
    ok = await deduct_balance(
        sender_id,
        total,
        tx_type="transfer_out",
        note=f"تحويل إلى {target_id}",
        ref_type="transfer",
        ref_id=None,
    )
    if not ok:
        return False

    await add_balance(
        target_id,
        _to_int(amount),
        tx_type="transfer_in",
        note=f"تحويل من {sender_id}",
        ref_type="transfer",
        ref_id=None,
    )

    await execute(
        """
        INSERT INTO transfers(sender_id, target_id, amount, fee, created_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        sender_id,
        target_id,
        _to_int(amount),
        _to_int(fee),
        now_iso(),
    )
    return True


# =========================================================
# السحب
# =========================================================
async def get_pending_withdrawal(user_id: int) -> Optional[aiosqlite.Row]:
    return await fetch_one(
        """
        SELECT *
        FROM withdraw_orders
        WHERE user_id = ? AND status = 'pending'
        ORDER BY id DESC
        LIMIT 1
        """,
        user_id,
    )


async def create_withdraw_order(
    user_id: int,
    points: int,
    method: str,
    wallet_info: str,
) -> tuple[bool, str, Optional[int]]:
    points = _to_int(points)
    if points <= 0:
        return False, "مبلغ السحب غير صالح.", None

    user = await get_user(user_id)
    if not user:
        return False, "المستخدم غير موجود.", None

    existing = await get_pending_withdrawal(user_id)
    if existing:
        return False, "لديك طلب سحب مفتوح بالفعل.", None

    active_loan = await get_active_loan(user_id)
    if active_loan and str(active_loan["status"]) in {"active", "late", "pending"}:
        return False, "لا يمكن السحب أثناء وجود قرض مفتوح أو طلب قرض قيد المعالجة.", None

    min_points = _to_int(await get_setting("withdraw_min_points", DEFAULT_WITHDRAW_MIN_POINTS))
    if points < min_points:
        return False, f"الحد الأدنى للسحب هو {min_points:,} نقطة.", None

    ok = await deduct_balance(
        user_id=user_id,
        amount=points,
        tx_type="withdraw_hold",
        note="حجز مبلغ طلب السحب",
        ref_type="withdraw",
        ref_id=None,
    )
    if not ok:
        return False, "رصيدك غير كافٍ.", None

    async with get_db() as db:
        cur = await db.execute(
            """
            INSERT INTO withdraw_orders(
                user_id, amount, points, method, wallet_info, status, note, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, 'pending', '', ?, ?)
            """,
            (user_id, points, points, method, wallet_info, now_iso(), now_iso()),
        )
        order_id = cur.lastrowid
        await db.commit()

    return True, "تم إنشاء طلب السحب بنجاح.", order_id


async def get_withdraw_order(order_id: int) -> Optional[aiosqlite.Row]:
    return await fetch_one("SELECT * FROM withdraw_orders WHERE id = ?", order_id)


async def get_pending_withdraw_orders() -> list[aiosqlite.Row]:
    return await fetch_all(
        "SELECT * FROM withdraw_orders WHERE status = 'pending' ORDER BY id DESC"
    )


async def mark_withdraw_paid(order_id: int, admin_note: str = "") -> bool:
    order = await get_withdraw_order(order_id)
    if not order or str(order["status"]) != "pending":
        return False

    await execute(
        """
        UPDATE withdraw_orders
        SET status = 'paid', note = ?, updated_at = ?
        WHERE id = ?
        """,
        admin_note,
        now_iso(),
        order_id,
    )

    await execute(
        """
        UPDATE users
        SET total_withdraw = COALESCE(total_withdraw, 0) + ?, updated_at = ?
        WHERE user_id = ?
        """,
        _to_int(order["points"]),
        now_iso(),
        _to_int(order["user_id"]),
    )
    return True


async def mark_withdraw_failed(order_id: int, admin_note: str = "") -> bool:
    order = await get_withdraw_order(order_id)
    if not order or str(order["status"]) != "pending":
        return False

    await add_balance(
        user_id=_to_int(order["user_id"]),
        amount=_to_int(order["points"]),
        tx_type="withdraw_refund",
        note=f"استرجاع طلب سحب #{order_id}",
        ref_type="withdraw",
        ref_id=order_id,
    )

    await execute(
        """
        UPDATE withdraw_orders
        SET status = 'failed', note = ?, updated_at = ?
        WHERE id = ?
        """,
        admin_note,
        now_iso(),
        order_id,
    )
    return True


# =========================================================
# الدفع
# =========================================================
async def create_payment_order(
    user_id: int,
    provider: str,
    method: str,
    amount_iqd: int,
    amount_usd: float,
    points: int,
    external_id: str | None = None,
) -> int:
    async with get_db() as db:
        cur = await db.execute(
            """
            INSERT INTO payment_orders(
                user_id, provider, method, amount_iqd, amount_usd, points,
                external_id, proof_file_id, status, raw_response, raw_callback,
                created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, NULL, 'pending', '', '', ?, ?)
            """,
            (
                user_id,
                provider,
                method,
                _to_int(amount_iqd),
                _to_float(amount_usd),
                _to_int(points),
                external_id,
                now_iso(),
                now_iso(),
            ),
        )
        payment_id = cur.lastrowid
        await db.commit()
        return payment_id


async def get_payment_order(payment_id: int) -> Optional[aiosqlite.Row]:
    return await fetch_one("SELECT * FROM payment_orders WHERE id = ?", payment_id)


async def set_payment_proof_file(payment_id: int, file_id: str) -> None:
    await execute(
        "UPDATE payment_orders SET proof_file_id = ?, updated_at = ? WHERE id = ?",
        file_id,
        now_iso(),
        payment_id,
    )


async def is_duplicate_payment_proof(file_id: str) -> bool:
    row = await fetch_one(
        "SELECT id FROM payment_orders WHERE proof_file_id = ? LIMIT 1",
        file_id,
    )
    return bool(row)


async def mark_payment_order_paid(payment_id: int, raw_callback: str = "") -> bool:
    order = await get_payment_order(payment_id)
    if not order or str(order["status"]) == "paid":
        return False

    await execute(
        """
        UPDATE payment_orders
        SET status = 'paid', raw_callback = ?, updated_at = ?
        WHERE id = ?
        """,
        raw_callback,
        now_iso(),
        payment_id,
    )

    await add_balance(
        user_id=_to_int(order["user_id"]),
        amount=_to_int(order["points"]),
        tx_type="payment_credit",
        note=f"شحن رصيد عبر الدفع #{payment_id}",
        ref_type="payment",
        ref_id=payment_id,
    )

    await execute(
        """
        UPDATE users
        SET total_deposit = COALESCE(total_deposit, 0) + ?, updated_at = ?
        WHERE user_id = ?
        """,
        _to_int(order["points"]),
        now_iso(),
        _to_int(order["user_id"]),
    )
    return True


async def mark_payment_order_failed(payment_id: int, raw_callback: str = "") -> bool:
    order = await get_payment_order(payment_id)
    if not order:
        return False

    await execute(
        """
        UPDATE payment_orders
        SET status = 'failed', raw_callback = ?, updated_at = ?
        WHERE id = ?
        """,
        raw_callback,
        now_iso(),
        payment_id,
    )
    return True


# =========================================================
# القروض - الحسابات
# =========================================================
LOAN_PLANS: dict[int, float] = {
    6: 4.0,
    8: 5.5,
    10: 7.0,
    12: 9.0,
    15: 12.0,
}


def calculate_loan_offer(counter_value: int, months: int, loan_factor: int = DEFAULT_LOAN_FACTOR) -> dict[str, Any]:
    principal = _to_int(counter_value) * _to_int(loan_factor)
    rate = _to_float(LOAN_PLANS.get(months, 0.0))
    total_repay = int(round(principal * (1 + (rate / 100))))
    monthly_installment = int(round(total_repay / months)) if months > 0 else total_repay

    return {
        "counter_value": _to_int(counter_value),
        "months": months,
        "interest_rate": rate,
        "principal": principal,
        "total_repay": total_repay,
        "monthly_installment": monthly_installment,
    }


# =========================================================
# القروض - الجلب
# =========================================================
async def get_active_loan(user_id: int) -> Optional[aiosqlite.Row]:
    return await fetch_one(
        """
        SELECT * FROM loans
        WHERE user_id = ? AND status IN ('pending', 'active', 'late')
        ORDER BY id DESC
        LIMIT 1
        """,
        user_id,
    )


async def get_loan_by_id(loan_id: int) -> Optional[aiosqlite.Row]:
    return await fetch_one("SELECT * FROM loans WHERE id = ?", loan_id)


async def get_loan_with_user(loan_id: int) -> Optional[aiosqlite.Row]:
    return await fetch_one(
        """
        SELECT l.*, u.username, u.full_name, u.balance
        FROM loans l
        JOIN users u ON u.user_id = l.user_id
        WHERE l.id = ?
        """,
        loan_id,
    )


async def get_pending_loan_requests() -> list[aiosqlite.Row]:
    return await fetch_all(
        """
        SELECT l.*, u.username, u.full_name, u.balance
        FROM loans l
        JOIN users u ON u.user_id = l.user_id
        WHERE l.status = 'pending'
        ORDER BY l.id DESC
        """
    )


async def get_user_loans(user_id: int) -> list[aiosqlite.Row]:
    return await fetch_all(
        "SELECT * FROM loans WHERE user_id = ? ORDER BY id DESC",
        user_id,
    )


async def get_loan_installments(loan_id: int) -> list[aiosqlite.Row]:
    return await fetch_all(
        "SELECT * FROM loan_installments WHERE loan_id = ? ORDER BY installment_no ASC",
        loan_id,
    )


# =========================================================
# القروض - السجل
# =========================================================
async def add_loan_ledger(
    loan_id: int,
    user_id: int,
    event_type: str,
    amount: int = 0,
    note: str = "",
    meta: Any = None,
) -> None:
    await execute(
        """
        INSERT INTO loan_ledger(loan_id, user_id, event_type, amount, note, meta_json, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        loan_id,
        user_id,
        event_type,
        _to_int(amount),
        note,
        _json_dumps(meta),
        now_iso(),
    )


# =========================================================
# القروض - إنشاء الطلب
# =========================================================
async def create_loan_request(user_id: int, months: int) -> tuple[bool, str, Optional[int]]:
    existing = await get_active_loan(user_id)
    if existing:
        return False, "لديك قرض مفتوح أو طلب قرض قيد المعالجة حالياً.", None

    min_counter = _to_int(await get_setting("loan_min_counter", DEFAULT_LOAN_MIN_COUNTER))
    loan_factor = _to_int(await get_setting("loan_factor", DEFAULT_LOAN_FACTOR))
    active_counter = await get_active_counter_value(user_id)

    if active_counter < min_counter:
        return False, f"الحد الأدنى للتأهل هو عداد {min_counter:,} نقطة.", None

    if months not in LOAN_PLANS:
        return False, "خطة القرض غير صالحة.", None

    offer = calculate_loan_offer(active_counter, months, loan_factor)

    async with get_db() as db:
        cur = await db.execute(
            """
            INSERT INTO loans(
                user_id, counter_value, principal, plan_months, interest_rate,
                total_repay, monthly_installment, status, requested_at,
                remaining_amount, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?, ?)
            """,
            (
                user_id,
                offer["counter_value"],
                offer["principal"],
                offer["months"],
                offer["interest_rate"],
                offer["total_repay"],
                offer["monthly_installment"],
                now_iso(),
                offer["total_repay"],
                now_iso(),
            ),
        )
        loan_id = cur.lastrowid
        await db.commit()

    await add_loan_ledger(
        loan_id=loan_id,
        user_id=user_id,
        event_type="request_created",
        amount=offer["principal"],
        note=f"طلب قرض جديد - خطة {offer['months']} أشهر",
        meta=offer,
    )
    return True, "تم إرسال طلب القرض إلى المالك للمراجعة.", loan_id


# =========================================================
# القروض - جدول الأقساط
# =========================================================
async def create_loan_installments(loan_id: int) -> None:
    loan = await get_loan_by_id(loan_id)
    if not loan:
        return

    months = _to_int(loan["plan_months"])
    amount = _to_int(loan["monthly_installment"])
    started_at = loan["started_at"] or now_iso()
    start_dt = datetime.fromisoformat(started_at)

    old_installments = await get_loan_installments(loan_id)
    if old_installments:
        return

    for i in range(1, months + 1):
        due_dt = start_dt + timedelta(days=30 * i)
        await execute(
            """
            INSERT INTO loan_installments(
                loan_id, installment_no, due_at, amount, paid_amount, status, paid_at, updated_at
            ) VALUES (?, ?, ?, ?, 0, 'pending', NULL, ?)
            """,
            loan_id,
            i,
            due_dt.isoformat(),
            amount,
            now_iso(),
        )


async def _get_next_unpaid_installment(loan_id: int) -> Optional[aiosqlite.Row]:
    return await fetch_one(
        """
        SELECT *
        FROM loan_installments
        WHERE loan_id = ?
          AND status IN ('pending', 'partial', 'late')
        ORDER BY installment_no ASC
        LIMIT 1
        """,
        loan_id,
    )


# =========================================================
# القروض - موافقة / رفض
# =========================================================
async def approve_loan_request(loan_id: int, admin_id: int, note: str = "") -> tuple[bool, str]:
    loan = await get_loan_by_id(loan_id)
    if not loan:
        return False, "القرض غير موجود."

    if str(loan["status"]) != "pending":
        return False, "هذا الطلب ليس بانتظار الموافقة."

    started = now_utc()
    next_due = started + timedelta(days=30)
    ends_at = started + timedelta(days=30 * _to_int(loan["plan_months"]))

    await execute(
        """
        UPDATE loans
        SET status = 'active',
            approved_at = ?,
            started_at = ?,
            next_due_at = ?,
            ends_at = ?,
            admin_id = ?,
            admin_note = ?,
            updated_at = ?
        WHERE id = ?
        """,
        now_iso(),
        started.isoformat(),
        next_due.isoformat(),
        ends_at.isoformat(),
        admin_id,
        note,
        now_iso(),
        loan_id,
    )

    await add_balance(
        user_id=_to_int(loan["user_id"]),
        amount=_to_int(loan["principal"]),
        tx_type="loan_disbursement",
        note=f"صرف قرض رقم {loan_id}",
        ref_type="loan",
        ref_id=loan_id,
    )

    await create_loan_installments(loan_id)

    await add_loan_ledger(
        loan_id=loan_id,
        user_id=_to_int(loan["user_id"]),
        event_type="approved",
        amount=_to_int(loan["principal"]),
        note="تمت الموافقة على القرض وصرفه",
        meta={"admin_id": admin_id},
    )
    return True, "تمت الموافقة وصرف القرض بنجاح."


async def reject_loan_request(loan_id: int, admin_id: int, note: str = "") -> tuple[bool, str]:
    loan = await get_loan_by_id(loan_id)
    if not loan:
        return False, "القرض غير موجود."

    if str(loan["status"]) != "pending":
        return False, "هذا الطلب ليس بانتظار الرفض."

    await execute(
        """
        UPDATE loans
        SET status = 'rejected',
            rejected_at = ?,
            admin_id = ?,
            admin_note = ?,
            updated_at = ?
        WHERE id = ?
        """,
        now_iso(),
        admin_id,
        note,
        now_iso(),
        loan_id,
    )

    await add_loan_ledger(
        loan_id=loan_id,
        user_id=_to_int(loan["user_id"]),
        event_type="rejected",
        amount=0,
        note=note or "تم رفض القرض من قبل المالك",
        meta={"admin_id": admin_id},
    )
    return True, "تم رفض القرض."


# =========================================================
# القروض - السداد الكامل
# =========================================================
async def close_loan_fully(user_id: int, loan_id: int) -> tuple[bool, str]:
    loan = await get_loan_by_id(loan_id)
    if not loan:
        return False, "القرض غير موجود."

    if _to_int(loan["user_id"]) != _to_int(user_id):
        return False, "هذا القرض لا يخصك."

    if str(loan["status"]) not in {"active", "late"}:
        return False, "هذا القرض غير قابل للإطفاء الآن."

    total_repay = _to_int(loan["total_repay"])
    paid_amount = _to_int(loan["paid_amount"])
    remaining_amount = _to_int(loan["remaining_amount"])
    late_amount = _to_int(loan["late_amount"])

    if remaining_amount <= 0:
        remaining_amount = max(0, total_repay - paid_amount)

    total_due = remaining_amount + late_amount
    if total_due <= 0:
        return False, "لا يوجد مبلغ متبقٍ على هذا القرض."

    ok = await deduct_balance(
        user_id=user_id,
        amount=total_due,
        tx_type="loan_full_payment",
        note=f"إطفاء كامل للقرض #{loan_id}",
        ref_type="loan",
        ref_id=loan_id,
    )
    if not ok:
        return False, "رصيدك لا يكفي لإطفاء القرض بالكامل."

    await execute(
        """
        UPDATE loans
        SET status = 'closed',
            paid_amount = total_repay,
            remaining_amount = 0,
            late_amount = 0,
            next_due_at = NULL,
            closed_at = ?,
            updated_at = ?
        WHERE id = ?
        """,
        now_iso(),
        now_iso(),
        loan_id,
    )

    await execute(
        """
        UPDATE loan_installments
        SET status = 'paid',
            paid_amount = amount,
            paid_at = COALESCE(paid_at, ?),
            updated_at = ?
        WHERE loan_id = ?
          AND status IN ('pending', 'partial', 'late')
        """,
        now_iso(),
        now_iso(),
        loan_id,
    )

    await add_loan_ledger(
        loan_id=loan_id,
        user_id=user_id,
        event_type="full_payment",
        amount=total_due,
        note="تم إطفاء القرض بالكامل",
        meta={
            "remaining_amount": remaining_amount,
            "late_amount": late_amount,
            "total_due": total_due,
        },
    )
    return True, "تم إطفاء القرض بالكامل بنجاح."


# =========================================================
# القروض - سداد الأقساط التلقائي
# =========================================================
async def _apply_installment_payment(
    loan: aiosqlite.Row,
    installment: aiosqlite.Row,
    paid_amount: int,
    mark_late: bool = False,
) -> None:
    loan_id = _to_int(loan["id"])
    user_id = _to_int(loan["user_id"])
    due_amount = _to_int(installment["amount"])
    existing_paid = _to_int(installment["paid_amount"])
    total_paid = existing_paid + _to_int(paid_amount)

    if total_paid >= due_amount:
        inst_status = "paid"
        inst_paid = due_amount
        paid_at = now_iso()
        shortage = 0
    else:
        inst_status = "late" if mark_late else "partial"
        inst_paid = total_paid
        paid_at = None
        shortage = due_amount - total_paid

    await execute(
        """
        UPDATE loan_installments
        SET paid_amount = ?,
            status = ?,
            paid_at = ?,
            updated_at = ?
        WHERE id = ?
        """,
        inst_paid,
        inst_status,
        paid_at,
        now_iso(),
        _to_int(installment["id"]),
    )

    new_paid_amount = _to_int(loan["paid_amount"]) + _to_int(paid_amount)
    new_remaining = max(0, _to_int(loan["remaining_amount"]) - _to_int(paid_amount))
    new_late = _to_int(loan["late_amount"])

    if shortage > 0 and mark_late:
        new_late += shortage

    next_unpaid = await _get_next_unpaid_installment(loan_id)
    if next_unpaid:
        next_due = str(next_unpaid["due_at"])
    else:
        next_due = None

    new_status = "closed" if new_remaining <= 0 else ("late" if new_late > 0 else "active")
    closed_at = now_iso() if new_status == "closed" else None

    await execute(
        """
        UPDATE loans
        SET paid_amount = ?,
            remaining_amount = ?,
            late_amount = ?,
            status = ?,
            next_due_at = ?,
            closed_at = ?,
            updated_at = ?
        WHERE id = ?
        """,
        new_paid_amount,
        new_remaining,
        new_late,
        new_status,
        next_due,
        closed_at,
        now_iso(),
        loan_id,
    )

    await add_loan_ledger(
        loan_id=loan_id,
        user_id=user_id,
        event_type="installment_payment" if _to_int(paid_amount) > 0 else "installment_due_failed",
        amount=_to_int(paid_amount),
        note=f"القسط رقم {_to_int(installment['installment_no'])}",
        meta={
            "installment_id": _to_int(installment["id"]),
            "status": inst_status,
            "shortage": shortage,
        },
    )


async def get_due_installments() -> list[aiosqlite.Row]:
    return await fetch_all(
        """
        SELECT li.*, l.user_id, l.status AS loan_status, l.auto_deduct_enabled,
               l.id AS loan_real_id, l.remaining_amount, l.paid_amount, l.late_amount
        FROM loan_installments li
        JOIN loans l ON l.id = li.loan_id
        WHERE li.status IN ('pending', 'partial')
          AND l.status IN ('active', 'late')
          AND l.auto_deduct_enabled = 1
          AND li.due_at <= ?
        ORDER BY li.due_at ASC
        """,
        now_iso(),
    )


async def process_due_loans_system() -> list[dict[str, Any]]:
    due_installments = await get_due_installments()
    results: list[dict[str, Any]] = []

    for inst in due_installments:
        loan = await get_loan_by_id(_to_int(inst["loan_id"]))
        if not loan:
            continue

        user = await get_user(_to_int(loan["user_id"]))
        if not user:
            continue

        due_amount = _to_int(inst["amount"]) - _to_int(inst["paid_amount"])
        balance = _to_int(user["balance"])

        if due_amount <= 0:
            continue

        if balance >= due_amount:
            ok = await deduct_balance(
                user_id=_to_int(loan["user_id"]),
                amount=due_amount,
                tx_type="loan_installment",
                note=f"خصم قسط تلقائي للقرض #{_to_int(loan['id'])}",
                ref_type="loan",
                ref_id=_to_int(loan["id"]),
            )
            if ok:
                await _apply_installment_payment(loan, inst, due_amount, mark_late=False)
                results.append(
                    {
                        "loan_id": _to_int(loan["id"]),
                        "user_id": _to_int(loan["user_id"]),
                        "status": "paid",
                        "amount": due_amount,
                        "installment_no": _to_int(inst["installment_no"]),
                    }
                )
        else:
            paid = max(0, balance)
            if paid > 0:
                ok = await deduct_balance(
                    user_id=_to_int(loan["user_id"]),
                    amount=paid,
                    tx_type="loan_partial_installment",
                    note=f"خصم جزئي تلقائي للقرض #{_to_int(loan['id'])}",
                    ref_type="loan",
                    ref_id=_to_int(loan["id"]),
                )
                if ok:
                    await _apply_installment_payment(loan, inst, paid, mark_late=True)
                    results.append(
                        {
                            "loan_id": _to_int(loan["id"]),
                            "user_id": _to_int(loan["user_id"]),
                            "status": "partial",
                            "amount": paid,
                            "installment_no": _to_int(inst["installment_no"]),
                        }
                    )
            else:
                await _apply_installment_payment(loan, inst, 0, mark_late=True)
                results.append(
                    {
                        "loan_id": _to_int(loan["id"]),
                        "user_id": _to_int(loan["user_id"]),
                        "status": "failed",
                        "amount": 0,
                        "installment_no": _to_int(inst["installment_no"]),
                    }
                )

    return results


async def get_due_reminders(days_before: int = 1) -> list[aiosqlite.Row]:
    target_from = now_utc()
    target_to = target_from + timedelta(days=days_before, hours=2)

    return await fetch_all(
        """
        SELECT * FROM loans
        WHERE status IN ('active', 'late')
          AND next_due_at IS NOT NULL
          AND next_due_at >= ?
          AND next_due_at <= ?
        ORDER BY next_due_at ASC
        """,
        target_from.isoformat(),
        target_to.isoformat(),
    )


async def touch_loan_reminder(loan_id: int) -> None:
    await execute(
        "UPDATE loans SET last_reminder_at = ?, updated_at = ? WHERE id = ?",
        now_iso(),
        now_iso(),
        loan_id,
    )


# =========================================================
# الاشتراك الإجباري
# =========================================================
async def add_force_join_chat(
    title: str,
    username: str | None = None,
    chat_id: str | None = None,
    chat_type: str = "channel",
) -> int:
    now = now_iso()
    async with get_db() as db:
        cur = await db.execute(
            """
            INSERT INTO force_join_chats(
                title, username, chat_id, chat_type, is_enabled, created_at, updated_at
            ) VALUES (?, ?, ?, ?, 1, ?, ?)
            """,
            (title, username, chat_id, chat_type, now, now),
        )
        item_id = cur.lastrowid
        await db.commit()
        return item_id


async def get_force_join_chat(item_id: int) -> Optional[aiosqlite.Row]:
    return await fetch_one("SELECT * FROM force_join_chats WHERE id = ?", item_id)


async def get_force_join_chats(enabled_only: bool = False) -> list[aiosqlite.Row]:
    if enabled_only:
        return await fetch_all(
            "SELECT * FROM force_join_chats WHERE is_enabled = 1 ORDER BY id DESC"
        )
    return await fetch_all(
        "SELECT * FROM force_join_chats ORDER BY is_enabled DESC, id DESC"
    )


async def set_force_join_chat_enabled(item_id: int, enabled: bool) -> None:
    await execute(
        """
        UPDATE force_join_chats
        SET is_enabled = ?, updated_at = ?
        WHERE id = ?
        """,
        1 if enabled else 0,
        now_iso(),
        item_id,
    )


async def delete_force_join_chat(item_id: int) -> None:
    await execute("DELETE FROM force_join_chats WHERE id = ?", item_id)


# =========================================================
# KYC / توثيق الحساب
# =========================================================
async def is_user_verified(user_id: int) -> bool:
    row = await fetch_one(
        "SELECT is_verified FROM users WHERE user_id = ? LIMIT 1",
        user_id,
    )
    return bool(row and _to_int(row["is_verified"]) == 1)


async def get_user_kyc_status(user_id: int) -> str:
    if await is_user_verified(user_id):
        return "approved"

    latest = await get_latest_kyc_request(user_id)
    if latest:
        status = str(latest["status"] or "").strip()
        if status:
            return status

    row = await fetch_one(
        "SELECT kyc_status FROM users WHERE user_id = ? LIMIT 1",
        user_id,
    )
    if not row:
        return "none"

    status = str(row["kyc_status"] or "").strip()
    return status or "none"


async def get_latest_kyc_request(user_id: int) -> Optional[aiosqlite.Row]:
    return await fetch_one(
        """
        SELECT *
        FROM kyc_requests
        WHERE user_id = ?
        ORDER BY id DESC
        LIMIT 1
        """,
        user_id,
    )


async def get_kyc_request_by_id(request_id: int) -> Optional[aiosqlite.Row]:
    return await fetch_one(
        "SELECT * FROM kyc_requests WHERE id = ? LIMIT 1",
        request_id,
    )


async def create_kyc_request(
    user_id: int,
    full_name: str,
    phone: str,
    document_type: str,
    document_number: str,
    document_file_id: str,
    selfie_file_id: str,
) -> tuple[bool, str, Optional[int]]:
    await ensure_user(user_id)

    if await is_user_verified(user_id):
        return False, "حسابك موثّق بالفعل.", None

    latest = await get_latest_kyc_request(user_id)
    if latest and str(latest["status"] or "").strip() == "pending":
        return False, "لديك طلب توثيق قيد المراجعة بالفعل.", None

    full_name = str(full_name or "").strip()
    phone = str(phone or "").strip()
    document_type = str(document_type or "").strip()
    document_number = str(document_number or "").strip()
    document_file_id = str(document_file_id or "").strip()
    selfie_file_id = str(selfie_file_id or "").strip()

    if len(full_name) < 4:
        return False, "الاسم الكامل غير صالح.", None

    if len(phone) < 7:
        return False, "رقم الهاتف غير صالح.", None

    if len(document_type) < 2:
        return False, "نوع المستمسك غير صالح.", None

    if len(document_number) < 3:
        return False, "رقم المستمسك غير صالح.", None

    if not document_file_id:
        return False, "صورة المستمسك مطلوبة.", None

    if not selfie_file_id:
        return False, "صورة السيلفي مطلوبة.", None

    cols = await _table_columns("kyc_requests")

    where_clauses = []
    params: list[Any] = []
    if "document_number" in cols:
        where_clauses.append("document_number = ?")
        params.append(document_number)
    if "doc_number" in cols:
        where_clauses.append("doc_number = ?")
        params.append(document_number)

    if where_clauses:
        duplicate = await fetch_one(
            f"""
            SELECT id, user_id
            FROM kyc_requests
            WHERE ({' OR '.join(where_clauses)})
              AND user_id != ?
              AND status IN ('pending', 'approved')
            LIMIT 1
            """,
            *params,
            user_id,
        )
        if duplicate:
            return False, "رقم المستمسك مستخدم في طلب آخر.", None

    now = now_iso()

    insert_data: dict[str, Any] = {
        "user_id": user_id,
        "full_name": full_name,
        "phone": phone,
        "status": "pending",
        "admin_note": "",
        "reviewed_by": None,
        "reviewed_at": None,
        "created_at": now,
        "updated_at": now,
    }

    if "document_type" in cols:
        insert_data["document_type"] = document_type
    if "document_number" in cols:
        insert_data["document_number"] = document_number
    if "document_file_id" in cols:
        insert_data["document_file_id"] = document_file_id
    if "selfie_file_id" in cols:
        insert_data["selfie_file_id"] = selfie_file_id

    if "doc_type" in cols:
        insert_data["doc_type"] = document_type
    if "doc_number" in cols:
        insert_data["doc_number"] = document_number
    if "doc_file_id" in cols:
        insert_data["doc_file_id"] = document_file_id
    if "selfie_photo_id" in cols:
        insert_data["selfie_photo_id"] = selfie_file_id

    columns = ", ".join(insert_data.keys())
    placeholders = ", ".join(["?"] * len(insert_data))
    values = tuple(insert_data.values())

    async with get_db() as db:
        cur = await db.execute(
            f"""
            INSERT INTO kyc_requests ({columns})
            VALUES ({placeholders})
            """,
            values,
        )
        request_id = cur.lastrowid

        await db.execute(
            """
            UPDATE users
            SET kyc_status = 'pending',
                is_verified = 0,
                updated_at = ?
            WHERE user_id = ?
            """,
            (now, user_id),
        )
        await db.commit()

    return True, "تم إنشاء طلب التوثيق بنجاح.", request_id


async def approve_kyc_request(
    request_id: int,
    admin_id: int,
    admin_note: str = "",
) -> tuple[bool, str]:
    req = await get_kyc_request_by_id(request_id)
    if not req:
        return False, "طلب التوثيق غير موجود."

    current_status = str(req["status"] or "")
    if current_status == "approved":
        return False, "هذا الطلب مقبول بالفعل."

    now = now_iso()
    user_id = _to_int(req["user_id"])

    async with get_db() as db:
        await db.execute(
            """
            UPDATE kyc_requests
            SET status = 'approved',
                admin_note = ?,
                reviewed_by = ?,
                reviewed_at = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (
                admin_note or "تم قبول التوثيق",
                admin_id,
                now,
                now,
                request_id,
            ),
        )

        await db.execute(
            """
            UPDATE users
            SET is_verified = 1,
                kyc_status = 'approved',
                verified_at = ?,
                updated_at = ?
            WHERE user_id = ?
            """,
            (
                now,
                now,
                user_id,
            ),
        )
        await db.commit()

    return True, "تم قبول طلب التوثيق بنجاح."


async def reject_kyc_request(
    request_id: int,
    admin_id: int,
    admin_note: str = "",
    status: str = "rejected",
) -> tuple[bool, str]:
    req = await get_kyc_request_by_id(request_id)
    if not req:
        return False, "طلب التوثيق غير موجود."

    if status not in {"rejected", "needs_resubmission"}:
        status = "rejected"

    now = now_iso()
    user_id = _to_int(req["user_id"])

    async with get_db() as db:
        await db.execute(
            """
            UPDATE kyc_requests
            SET status = ?,
                admin_note = ?,
                reviewed_by = ?,
                reviewed_at = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (
                status,
                admin_note or "",
                admin_id,
                now,
                now,
                request_id,
            ),
        )

        await db.execute(
            """
            UPDATE users
            SET is_verified = 0,
                kyc_status = ?,
                verified_at = NULL,
                updated_at = ?
            WHERE user_id = ?
            """,
            (
                status,
                now,
                user_id,
            ),
        )
        await db.commit()

    if status == "needs_resubmission":
        return True, "تم تحويل الطلب إلى حالة إعادة رفع."
    return True, "تم رفض طلب التوثيق."


# =========================================================
# إحصائيات سريعة
# =========================================================
async def get_users_count() -> int:
    row = await fetch_one("SELECT COUNT(*) AS c FROM users")
    return _to_int(row["c"]) if row else 0


async def get_total_balances() -> int:
    row = await fetch_one("SELECT COALESCE(SUM(balance), 0) AS s FROM users")
    return _to_int(row["s"]) if row else 0


async def get_admin_stats() -> dict[str, int]:
    users_count = await get_users_count()
    total_balances = await get_total_balances()

    pending_withdraws = await fetch_one(
        "SELECT COUNT(*) AS c FROM withdraw_orders WHERE status = 'pending'"
    )
    active_loans = await fetch_one(
        "SELECT COUNT(*) AS c FROM loans WHERE status IN ('active', 'late')"
    )
    pending_loans = await fetch_one(
        "SELECT COUNT(*) AS c FROM loans WHERE status = 'pending'"
    )
    total_locked = await fetch_one(
        "SELECT COALESCE(SUM(locked_balance), 0) AS s FROM users"
    )
    verified_users = await fetch_one(
        "SELECT COUNT(*) AS c FROM users WHERE is_verified = 1"
    )
    pending_kyc = await fetch_one(
        "SELECT COUNT(*) AS c FROM kyc_requests WHERE status = 'pending'"
    )

    return {
        "users_count": users_count,
        "total_balances": total_balances,
        "total_locked": _to_int(total_locked["s"]) if total_locked else 0,
        "pending_withdraws": _to_int(pending_withdraws["c"]) if pending_withdraws else 0,
        "active_loans": _to_int(active_loans["c"]) if active_loans else 0,
        "pending_loans": _to_int(pending_loans["c"]) if pending_loans else 0,
        "verified_users": _to_int(verified_users["c"]) if verified_users else 0,
        "pending_kyc": _to_int(pending_kyc["c"]) if pending_kyc else 0,
    }