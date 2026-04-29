from __future__ import annotations

import json
import os
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from typing import Any, AsyncIterator, Optional

import aiosqlite

DB_PATH = os.getenv("DB_PATH", "data/bot.db")

# =========================================================
# ثوابت النظام
# =========================================================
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

LOAN_PLANS: dict[int, float] = {
    6: 4.0,
    8: 5.5,
    10: 7.0,
    12: 9.0,
    15: 12.0,
}

# =========================================================
# الوقت
# =========================================================
def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def now_iso() -> str:
    return now_utc().isoformat()


def add_days_iso(days: int) -> str:
    return (now_utc() + timedelta(days=days)).isoformat()


def add_minutes_iso(minutes: int) -> str:
    return (now_utc() + timedelta(minutes=minutes)).isoformat()


# =========================================================
# أدوات تحويل آمنة
# =========================================================
def _to_int(value: Any, default: int = 0) -> int:
    try:
        if value is None:
            return default
        return int(float(value))
    except Exception:
        return default


def _to_float(value: Any, default: float = 0.0) -> float:
    try:
        if value is None:
            return default
        return float(value)
    except Exception:
        return default


def _to_str(value: Any, default: str = "") -> str:
    if value is None:
        return default
    return str(value)


def _json_dumps(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False)


def _json_loads(value: Any, default: Any = None) -> Any:
    try:
        if not value:
            return default
        return json.loads(value)
    except Exception:
        return default


# =========================================================
# الاتصال بقاعدة البيانات
# =========================================================
@asynccontextmanager
async def get_db() -> AsyncIterator[aiosqlite.Connection]:
    os.makedirs(os.path.dirname(DB_PATH) or ".", exist_ok=True)

    db = await aiosqlite.connect(DB_PATH)
    db.row_factory = aiosqlite.Row

    await db.execute("PRAGMA journal_mode=WAL;")
    await db.execute("PRAGMA foreign_keys=ON;")
    await db.execute("PRAGMA synchronous=NORMAL;")
    await db.execute("PRAGMA busy_timeout=5000;")

    try:
        yield db
    finally:
        await db.close()


# =========================================================
# أوامر عامة
# =========================================================
def _normalize_params(*params: Any) -> tuple:
    if not params:
        return ()
    if len(params) == 1:
        p = params[0]
        if p is None:
            return ()
        if isinstance(p, tuple):
            return p
        if isinstance(p, list):
            return tuple(p)
        return (p,)
    return tuple(params)


async def execute(query: str, *params: Any) -> None:
    async with get_db() as db:
        await db.execute(query, _normalize_params(*params))
        await db.commit()


async def execute_return_id(query: str, *params: Any) -> int:
    async with get_db() as db:
        cur = await db.execute(query, _normalize_params(*params))
        await db.commit()
        return int(cur.lastrowid or 0)


async def fetch_one(query: str, *params: Any) -> Optional[dict]:
    async with get_db() as db:
        cur = await db.execute(query, _normalize_params(*params))
        row = await cur.fetchone()
        await cur.close()
        return dict(row) if row else None


async def fetch_all(query: str, *params: Any) -> list[dict]:
    async with get_db() as db:
        cur = await db.execute(query, _normalize_params(*params))
        rows = await cur.fetchall()
        await cur.close()
        return [dict(r) for r in rows]


# =========================================================
# أدوات فحص وترقية الجداول
# =========================================================
async def _table_exists(db: aiosqlite.Connection, table: str) -> bool:
    cur = await db.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name=?",
        (table,),
    )
    return await cur.fetchone() is not None


async def _table_columns(db: aiosqlite.Connection, table: str) -> set[str]:
    if not await _table_exists(db, table):
        return set()

    cur = await db.execute(f"PRAGMA table_info({table})")
    rows = await cur.fetchall()
    return {str(row["name"]) for row in rows}


async def _add_column_if_missing(
    db: aiosqlite.Connection,
    table: str,
    column: str,
    definition: str,
) -> None:
    columns = await _table_columns(db, table)
    if column not in columns:
        await db.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


async def _create_index(
    db: aiosqlite.Connection,
    name: str,
    table: str,
    columns: str,
) -> None:
    await db.execute(
        f"CREATE INDEX IF NOT EXISTS {name} ON {table} ({columns})"
    )
# =========================================================
# إنشاء الجداول + ترقية القاعدة
# =========================================================
async def init_db() -> None:
    async with get_db() as db:
        await _create_core_tables(db)
        await _create_finance_tables(db)
        await _create_investment_tables(db)
        await _create_loans_tables(db)
        await _create_kyc_tables(db)
        await _create_admin_system_tables(db)
        await _create_shop_games_tables(db)

        await _upgrade_tables(db)
        await _create_indexes(db)

        await db.commit()

    await init_default_settings()
    await ensure_system_settings()


async def _create_core_tables(db: aiosqlite.Connection) -> None:
    # users
    await db.execute("""
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER UNIQUE,
        tg_id INTEGER UNIQUE,
        username TEXT,
        full_name TEXT,
        balance INTEGER DEFAULT 0,
        locked_balance INTEGER DEFAULT 0,
        is_banned INTEGER DEFAULT 0,
        is_frozen INTEGER DEFAULT 0,
        is_verified INTEGER DEFAULT 0,
        kyc_status TEXT DEFAULT 'none',
        verified_at TEXT,
        invited_by INTEGER,
        total_deposit INTEGER DEFAULT 0,
        total_withdraw INTEGER DEFAULT 0,
        total_profit INTEGER DEFAULT 0,
        total_invested INTEGER DEFAULT 0,
        risk_score INTEGER DEFAULT 0,
        fraud_flags_count INTEGER DEFAULT 0,
        created_at TEXT,
        updated_at TEXT,
        last_seen_at TEXT
    )
    """)

    # settings
    await db.execute("""
    CREATE TABLE IF NOT EXISTS settings (
        key TEXT PRIMARY KEY,
        value TEXT,
        updated_at TEXT
    )
    """)

    # referrals
    await db.execute("""
    CREATE TABLE IF NOT EXISTS referrals (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        inviter_id INTEGER,
        invited_id INTEGER UNIQUE,
        reward_points INTEGER DEFAULT 0,
        created_at TEXT
    )
    """)

    # daily gifts
    await db.execute("""
    CREATE TABLE IF NOT EXISTS daily_gifts (
        user_id INTEGER PRIMARY KEY,
        last_claim_at TEXT,
        streak_days INTEGER DEFAULT 0,
        updated_at TEXT
    )
    """)


async def _create_finance_tables(db: aiosqlite.Connection) -> None:
    # wallet transactions
    await db.execute("""
    CREATE TABLE IF NOT EXISTS wallet_transactions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        tx_type TEXT,
        type TEXT,
        amount INTEGER DEFAULT 0,
        balance_before INTEGER DEFAULT 0,
        balance_after INTEGER DEFAULT 0,
        ref_type TEXT,
        ref_id INTEGER,
        ref_table TEXT,
        note TEXT,
        created_at TEXT
    )
    """)

    # transfers
    await db.execute("""
    CREATE TABLE IF NOT EXISTS transfers (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        sender_id INTEGER,
        target_id INTEGER,
        to_user_id INTEGER,
        receiver_id INTEGER,
        amount INTEGER DEFAULT 0,
        fee INTEGER DEFAULT 0,
        note TEXT,
        created_at TEXT
    )
    """)

    # withdraw orders
    await db.execute("""
    CREATE TABLE IF NOT EXISTS withdraw_orders (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        amount INTEGER DEFAULT 0,
        points INTEGER DEFAULT 0,
        method TEXT,
        wallet_info TEXT,
        status TEXT DEFAULT 'pending',
        note TEXT,
        admin_id INTEGER,
        processed_at TEXT,
        created_at TEXT,
        updated_at TEXT
    )
    """)

    # payment orders / buy points
    await db.execute("""
    CREATE TABLE IF NOT EXISTS payment_orders (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        provider TEXT,
        method TEXT,
        amount INTEGER DEFAULT 0,
        amount_iqd INTEGER DEFAULT 0,
        amount_usd REAL DEFAULT 0,
        points INTEGER DEFAULT 0,
        external_id TEXT,
        proof_file_id TEXT,
        status TEXT DEFAULT 'pending',
        note TEXT,
        admin_id INTEGER,
        processed_at TEXT,
        raw_response TEXT,
        raw_callback TEXT,
        created_at TEXT,
        updated_at TEXT
    )
    """)


async def _create_investment_tables(db: aiosqlite.Connection) -> None:
    # counters
    await db.execute("""
    CREATE TABLE IF NOT EXISTS counters (
        user_id INTEGER PRIMARY KEY,
        active_value INTEGER DEFAULT 0,
        last_profit_at TEXT,
        updated_at TEXT
    )
    """)

    # invest log
    await db.execute("""
    CREATE TABLE IF NOT EXISTS invest_log (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        counter_value INTEGER DEFAULT 0,
        price INTEGER DEFAULT 0,
        action TEXT,
        created_at TEXT
    )
    """)


async def _create_loans_tables(db: aiosqlite.Connection) -> None:
    # loans
    await db.execute("""
    CREATE TABLE IF NOT EXISTS loans (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        counter_value INTEGER DEFAULT 0,
        principal INTEGER DEFAULT 0,
        plan_months INTEGER DEFAULT 0,
        interest_rate REAL DEFAULT 0,
        total_repay INTEGER DEFAULT 0,
        monthly_installment INTEGER DEFAULT 0,
        status TEXT DEFAULT 'pending',
        requested_at TEXT,
        approved_at TEXT,
        rejected_at TEXT,
        started_at TEXT,
        ends_at TEXT,
        next_due_at TEXT,
        last_reminder_at TEXT,
        paid_amount INTEGER DEFAULT 0,
        remaining_amount INTEGER DEFAULT 0,
        late_amount INTEGER DEFAULT 0,
        admin_id INTEGER,
        admin_note TEXT,
        auto_deduct_enabled INTEGER DEFAULT 1,
        request_message_id INTEGER,
        admin_message_id INTEGER,
        closed_at TEXT,
        created_at TEXT,
        updated_at TEXT
    )
    """)

    # loan installments
    await db.execute("""
    CREATE TABLE IF NOT EXISTS loan_installments (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        loan_id INTEGER,
        installment_no INTEGER,
        due_at TEXT,
        amount INTEGER DEFAULT 0,
        paid_amount INTEGER DEFAULT 0,
        status TEXT DEFAULT 'pending',
        paid_at TEXT,
        updated_at TEXT
    )
    """)

    # loan ledger
    await db.execute("""
    CREATE TABLE IF NOT EXISTS loan_ledger (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        loan_id INTEGER,
        user_id INTEGER,
        event_type TEXT,
        amount INTEGER DEFAULT 0,
        note TEXT,
        meta_json TEXT,
        created_at TEXT
    )
    """)


async def _create_kyc_tables(db: aiosqlite.Connection) -> None:
    await db.execute("""
    CREATE TABLE IF NOT EXISTS kyc_requests (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        full_name TEXT,
        phone TEXT,
        document_type TEXT,
        document_number TEXT,
        document_file_id TEXT,
        selfie_file_id TEXT,
        doc_type TEXT,
        doc_number TEXT,
        doc_file_id TEXT,
        selfie_photo_id TEXT,
        status TEXT DEFAULT 'pending',
        admin_note TEXT,
        reviewed_by INTEGER,
        reviewed_at TEXT,
        created_at TEXT,
        updated_at TEXT
    )
    """)


async def _create_admin_system_tables(db: aiosqlite.Connection) -> None:
    # force join
    await db.execute("""
    CREATE TABLE IF NOT EXISTS force_join_chats (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT,
        username TEXT,
        chat_id TEXT,
        chat_type TEXT DEFAULT 'channel',
        is_enabled INTEGER DEFAULT 1,
        created_at TEXT,
        updated_at TEXT
    )
    """)

    # fraud flags
    await db.execute("""
    CREATE TABLE IF NOT EXISTS fraud_flags (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        flag_type TEXT,
        score INTEGER DEFAULT 0,
        details TEXT,
        source_ref TEXT,
        status TEXT DEFAULT 'open',
        created_at TEXT,
        updated_at TEXT
    )
    """)

    # admin logs
    await db.execute("""
    CREATE TABLE IF NOT EXISTS admin_logs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        admin_id INTEGER,
        action TEXT,
        target_user_id INTEGER,
        details TEXT,
        created_at TEXT
    )
    """)


async def _create_shop_games_tables(db: aiosqlite.Connection) -> None:
    # shop orders
    await db.execute("""
    CREATE TABLE IF NOT EXISTS shop_orders (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        item_type TEXT,
        item_name TEXT,
        price_points INTEGER DEFAULT 0,
        status TEXT DEFAULT 'pending',
        note TEXT,
        admin_id INTEGER,
        created_at TEXT,
        updated_at TEXT,
        processed_at TEXT
    )
    """)

    # game plays
    await db.execute("""
    CREATE TABLE IF NOT EXISTS game_plays (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        game_type TEXT,
        stake INTEGER DEFAULT 0,
        reward INTEGER DEFAULT 0,
        result TEXT,
        meta_json TEXT,
        created_at TEXT
    )
    """)

    # game daily limits
    await db.execute("""
    CREATE TABLE IF NOT EXISTS game_daily_limits (
        user_id INTEGER,
        game_type TEXT,
        play_date TEXT,
        plays_count INTEGER DEFAULT 0,
        points_spent INTEGER DEFAULT 0,
        points_won INTEGER DEFAULT 0,
        updated_at TEXT,
        PRIMARY KEY (user_id, game_type, play_date)
    )
    """)
# =========================================================
# ترقية الجداول القديمة بدون حذف بيانات
# =========================================================
async def _upgrade_tables(db: aiosqlite.Connection) -> None:
    now = now_iso()

    # users
    for col, definition in {
        "user_id": "INTEGER",
        "tg_id": "INTEGER",
        "username": "TEXT",
        "full_name": "TEXT",
        "balance": "INTEGER DEFAULT 0",
        "locked_balance": "INTEGER DEFAULT 0",
        "is_banned": "INTEGER DEFAULT 0",
        "is_frozen": "INTEGER DEFAULT 0",
        "is_verified": "INTEGER DEFAULT 0",
        "kyc_status": "TEXT DEFAULT 'none'",
        "verified_at": "TEXT",
        "invited_by": "INTEGER",
        "total_deposit": "INTEGER DEFAULT 0",
        "total_withdraw": "INTEGER DEFAULT 0",
        "total_profit": "INTEGER DEFAULT 0",
        "total_invested": "INTEGER DEFAULT 0",
        "risk_score": "INTEGER DEFAULT 0",
        "fraud_flags_count": "INTEGER DEFAULT 0",
        "created_at": "TEXT",
        "updated_at": "TEXT",
        "last_seen_at": "TEXT",
    }.items():
        await _add_column_if_missing(db, "users", col, definition)

    await db.execute("UPDATE users SET user_id = tg_id WHERE user_id IS NULL AND tg_id IS NOT NULL")
    await db.execute("UPDATE users SET tg_id = user_id WHERE tg_id IS NULL AND user_id IS NOT NULL")
    await db.execute("UPDATE users SET balance = 0 WHERE balance IS NULL")
    await db.execute("UPDATE users SET locked_balance = 0 WHERE locked_balance IS NULL")
    await db.execute("UPDATE users SET is_banned = 0 WHERE is_banned IS NULL")
    await db.execute("UPDATE users SET is_frozen = 0 WHERE is_frozen IS NULL")
    await db.execute("UPDATE users SET is_verified = 0 WHERE is_verified IS NULL")
    await db.execute("UPDATE users SET kyc_status = 'none' WHERE kyc_status IS NULL OR kyc_status = ''")
    await db.execute("UPDATE users SET created_at = ? WHERE created_at IS NULL OR created_at = ''", (now,))
    await db.execute("UPDATE users SET updated_at = ? WHERE updated_at IS NULL OR updated_at = ''", (now,))

    # settings
    for col, definition in {
        "value": "TEXT",
        "updated_at": "TEXT",
    }.items():
        await _add_column_if_missing(db, "settings", col, definition)

    await db.execute("UPDATE settings SET updated_at = ? WHERE updated_at IS NULL OR updated_at = ''", (now,))

    # counters
    for col, definition in {
        "active_value": "INTEGER DEFAULT 0",
        "last_profit_at": "TEXT",
        "updated_at": "TEXT",
    }.items():
        await _add_column_if_missing(db, "counters", col, definition)

    await db.execute("UPDATE counters SET active_value = 0 WHERE active_value IS NULL")
    await db.execute("UPDATE counters SET updated_at = ? WHERE updated_at IS NULL OR updated_at = ''", (now,))

    # wallet_transactions
    for col, definition in {
        "user_id": "INTEGER",
        "tx_type": "TEXT",
        "type": "TEXT",
        "amount": "INTEGER DEFAULT 0",
        "balance_before": "INTEGER DEFAULT 0",
        "balance_after": "INTEGER DEFAULT 0",
        "ref_type": "TEXT",
        "ref_id": "INTEGER",
        "ref_table": "TEXT",
        "note": "TEXT",
        "created_at": "TEXT",
    }.items():
        await _add_column_if_missing(db, "wallet_transactions", col, definition)

    await db.execute("UPDATE wallet_transactions SET tx_type = type WHERE (tx_type IS NULL OR tx_type = '') AND type IS NOT NULL")
    await db.execute("UPDATE wallet_transactions SET type = tx_type WHERE (type IS NULL OR type = '') AND tx_type IS NOT NULL")
    await db.execute("UPDATE wallet_transactions SET amount = 0 WHERE amount IS NULL")
    await db.execute("UPDATE wallet_transactions SET balance_before = 0 WHERE balance_before IS NULL")
    await db.execute("UPDATE wallet_transactions SET balance_after = 0 WHERE balance_after IS NULL")
    await db.execute("UPDATE wallet_transactions SET created_at = ? WHERE created_at IS NULL OR created_at = ''", (now,))

    # transfers
    for col, definition in {
        "sender_id": "INTEGER",
        "target_id": "INTEGER",
        "to_user_id": "INTEGER",
        "receiver_id": "INTEGER",
        "amount": "INTEGER DEFAULT 0",
        "fee": "INTEGER DEFAULT 0",
        "note": "TEXT",
        "created_at": "TEXT",
    }.items():
        await _add_column_if_missing(db, "transfers", col, definition)

    await db.execute("UPDATE transfers SET target_id = to_user_id WHERE target_id IS NULL AND to_user_id IS NOT NULL")
    await db.execute("UPDATE transfers SET target_id = receiver_id WHERE target_id IS NULL AND receiver_id IS NOT NULL")
    await db.execute("UPDATE transfers SET fee = 0 WHERE fee IS NULL")
    await db.execute("UPDATE transfers SET amount = 0 WHERE amount IS NULL")
    await db.execute("UPDATE transfers SET created_at = ? WHERE created_at IS NULL OR created_at = ''", (now,))

    # withdraw_orders
    for col, definition in {
        "user_id": "INTEGER",
        "amount": "INTEGER DEFAULT 0",
        "points": "INTEGER DEFAULT 0",
        "method": "TEXT",
        "wallet_info": "TEXT",
        "status": "TEXT DEFAULT 'pending'",
        "note": "TEXT",
        "admin_id": "INTEGER",
        "processed_at": "TEXT",
        "created_at": "TEXT",
        "updated_at": "TEXT",
    }.items():
        await _add_column_if_missing(db, "withdraw_orders", col, definition)

    await db.execute("UPDATE withdraw_orders SET points = amount WHERE (points IS NULL OR points = 0) AND amount IS NOT NULL")
    await db.execute("UPDATE withdraw_orders SET amount = points WHERE (amount IS NULL OR amount = 0) AND points IS NOT NULL")
    await db.execute("UPDATE withdraw_orders SET status = 'pending' WHERE status IS NULL OR status = ''")
    await db.execute("UPDATE withdraw_orders SET created_at = ? WHERE created_at IS NULL OR created_at = ''", (now,))
    await db.execute("UPDATE withdraw_orders SET updated_at = ? WHERE updated_at IS NULL OR updated_at = ''", (now,))

    # payment_orders
    for col, definition in {
        "user_id": "INTEGER",
        "provider": "TEXT",
        "method": "TEXT",
        "amount": "INTEGER DEFAULT 0",
        "amount_iqd": "INTEGER DEFAULT 0",
        "amount_usd": "REAL DEFAULT 0",
        "points": "INTEGER DEFAULT 0",
        "external_id": "TEXT",
        "proof_file_id": "TEXT",
        "status": "TEXT DEFAULT 'pending'",
        "note": "TEXT",
        "admin_id": "INTEGER",
        "processed_at": "TEXT",
        "raw_response": "TEXT",
        "raw_callback": "TEXT",
        "created_at": "TEXT",
        "updated_at": "TEXT",
    }.items():
        await _add_column_if_missing(db, "payment_orders", col, definition)

    await db.execute("UPDATE payment_orders SET status = 'pending' WHERE status IS NULL OR status = ''")
    await db.execute("UPDATE payment_orders SET amount_iqd = amount WHERE (amount_iqd IS NULL OR amount_iqd = 0) AND amount IS NOT NULL")
    await db.execute("UPDATE payment_orders SET created_at = ? WHERE created_at IS NULL OR created_at = ''", (now,))
    await db.execute("UPDATE payment_orders SET updated_at = ? WHERE updated_at IS NULL OR updated_at = ''", (now,))

    # referrals
    for col, definition in {
        "inviter_id": "INTEGER",
        "invited_id": "INTEGER",
        "reward_points": "INTEGER DEFAULT 0",
        "created_at": "TEXT",
    }.items():
        await _add_column_if_missing(db, "referrals", col, definition)

    await db.execute("UPDATE referrals SET reward_points = 0 WHERE reward_points IS NULL")
    await db.execute("UPDATE referrals SET created_at = ? WHERE created_at IS NULL OR created_at = ''", (now,))

    # daily_gifts
    for col, definition in {
        "last_claim_at": "TEXT",
        "streak_days": "INTEGER DEFAULT 0",
        "updated_at": "TEXT",
    }.items():
        await _add_column_if_missing(db, "daily_gifts", col, definition)

    await db.execute("UPDATE daily_gifts SET streak_days = 0 WHERE streak_days IS NULL")
    await db.execute("UPDATE daily_gifts SET updated_at = ? WHERE updated_at IS NULL OR updated_at = ''", (now,))
    # invest_log
    for col, definition in {
        "user_id": "INTEGER",
        "counter_value": "INTEGER DEFAULT 0",
        "price": "INTEGER DEFAULT 0",
        "action": "TEXT",
        "created_at": "TEXT",
    }.items():
        await _add_column_if_missing(db, "invest_log", col, definition)

    await db.execute("UPDATE invest_log SET counter_value = 0 WHERE counter_value IS NULL")
    await db.execute("UPDATE invest_log SET price = 0 WHERE price IS NULL")
    await db.execute("UPDATE invest_log SET created_at = ? WHERE created_at IS NULL OR created_at = ''", (now,))

    # loans
    for col, definition in {
        "user_id": "INTEGER",
        "counter_value": "INTEGER DEFAULT 0",
        "principal": "INTEGER DEFAULT 0",
        "plan_months": "INTEGER DEFAULT 0",
        "months": "INTEGER DEFAULT 0",
        "amount": "INTEGER DEFAULT 0",
        "interest_rate": "REAL DEFAULT 0",
        "total_repay": "INTEGER DEFAULT 0",
        "monthly_installment": "INTEGER DEFAULT 0",
        "status": "TEXT DEFAULT 'pending'",
        "requested_at": "TEXT",
        "approved_at": "TEXT",
        "rejected_at": "TEXT",
        "started_at": "TEXT",
        "ends_at": "TEXT",
        "next_due_at": "TEXT",
        "last_reminder_at": "TEXT",
        "paid_amount": "INTEGER DEFAULT 0",
        "remaining_amount": "INTEGER DEFAULT 0",
        "late_amount": "INTEGER DEFAULT 0",
        "admin_id": "INTEGER",
        "admin_note": "TEXT",
        "auto_deduct_enabled": "INTEGER DEFAULT 1",
        "request_message_id": "INTEGER",
        "admin_message_id": "INTEGER",
        "closed_at": "TEXT",
        "created_at": "TEXT",
        "updated_at": "TEXT",
    }.items():
        await _add_column_if_missing(db, "loans", col, definition)

    await db.execute("UPDATE loans SET counter_value = 0 WHERE counter_value IS NULL")
    await db.execute("UPDATE loans SET principal = 0 WHERE principal IS NULL")
    await db.execute("UPDATE loans SET plan_months = 0 WHERE plan_months IS NULL")
    await db.execute("UPDATE loans SET months = plan_months WHERE (months IS NULL OR months = 0) AND plan_months IS NOT NULL")
    await db.execute("UPDATE loans SET plan_months = months WHERE (plan_months IS NULL OR plan_months = 0) AND months IS NOT NULL")
    await db.execute("UPDATE loans SET amount = principal WHERE (amount IS NULL OR amount = 0) AND principal IS NOT NULL")
    await db.execute("UPDATE loans SET principal = amount WHERE (principal IS NULL OR principal = 0) AND amount IS NOT NULL")
    await db.execute("UPDATE loans SET interest_rate = 0 WHERE interest_rate IS NULL")
    await db.execute("UPDATE loans SET total_repay = 0 WHERE total_repay IS NULL")
    await db.execute("UPDATE loans SET monthly_installment = 0 WHERE monthly_installment IS NULL")
    await db.execute("UPDATE loans SET paid_amount = 0 WHERE paid_amount IS NULL")
    await db.execute("UPDATE loans SET remaining_amount = total_repay WHERE (remaining_amount IS NULL OR remaining_amount = 0) AND total_repay > 0")
    await db.execute("UPDATE loans SET late_amount = 0 WHERE late_amount IS NULL")
    await db.execute("UPDATE loans SET status = 'pending' WHERE status IS NULL OR status = ''")
    await db.execute("UPDATE loans SET auto_deduct_enabled = 1 WHERE auto_deduct_enabled IS NULL")
    await db.execute("UPDATE loans SET requested_at = created_at WHERE (requested_at IS NULL OR requested_at = '') AND created_at IS NOT NULL")
    await db.execute("UPDATE loans SET created_at = ? WHERE created_at IS NULL OR created_at = ''", (now,))
    await db.execute("UPDATE loans SET updated_at = ? WHERE updated_at IS NULL OR updated_at = ''", (now,))

    # loan_installments
    for col, definition in {
        "loan_id": "INTEGER",
        "installment_no": "INTEGER",
        "due_at": "TEXT",
        "amount": "INTEGER DEFAULT 0",
        "paid_amount": "INTEGER DEFAULT 0",
        "status": "TEXT DEFAULT 'pending'",
        "paid_at": "TEXT",
        "updated_at": "TEXT",
    }.items():
        await _add_column_if_missing(db, "loan_installments", col, definition)

    await db.execute("UPDATE loan_installments SET amount = 0 WHERE amount IS NULL")
    await db.execute("UPDATE loan_installments SET paid_amount = 0 WHERE paid_amount IS NULL")
    await db.execute("UPDATE loan_installments SET status = 'pending' WHERE status IS NULL OR status = ''")
    await db.execute("UPDATE loan_installments SET updated_at = ? WHERE updated_at IS NULL OR updated_at = ''", (now,))

    # loan_ledger
    for col, definition in {
        "loan_id": "INTEGER",
        "user_id": "INTEGER",
        "event_type": "TEXT",
        "amount": "INTEGER DEFAULT 0",
        "note": "TEXT",
        "meta_json": "TEXT",
        "created_at": "TEXT",
    }.items():
        await _add_column_if_missing(db, "loan_ledger", col, definition)

    await db.execute("UPDATE loan_ledger SET amount = 0 WHERE amount IS NULL")
    await db.execute("UPDATE loan_ledger SET created_at = ? WHERE created_at IS NULL OR created_at = ''", (now,))

    # kyc_requests
    for col, definition in {
        "user_id": "INTEGER",
        "full_name": "TEXT",
        "phone": "TEXT",
        "document_type": "TEXT",
        "document_number": "TEXT",
        "document_file_id": "TEXT",
        "selfie_file_id": "TEXT",
        "doc_type": "TEXT",
        "doc_number": "TEXT",
        "doc_file_id": "TEXT",
        "selfie_photo_id": "TEXT",
        "status": "TEXT DEFAULT 'pending'",
        "admin_note": "TEXT",
        "reviewed_by": "INTEGER",
        "reviewed_at": "TEXT",
        "created_at": "TEXT",
        "updated_at": "TEXT",
    }.items():
        await _add_column_if_missing(db, "kyc_requests", col, definition)

    await db.execute("UPDATE kyc_requests SET document_type = doc_type WHERE (document_type IS NULL OR document_type = '') AND doc_type IS NOT NULL")
    await db.execute("UPDATE kyc_requests SET doc_type = document_type WHERE (doc_type IS NULL OR doc_type = '') AND document_type IS NOT NULL")
    await db.execute("UPDATE kyc_requests SET document_number = doc_number WHERE (document_number IS NULL OR document_number = '') AND doc_number IS NOT NULL")
    await db.execute("UPDATE kyc_requests SET doc_number = document_number WHERE (doc_number IS NULL OR doc_number = '') AND document_number IS NOT NULL")
    await db.execute("UPDATE kyc_requests SET document_file_id = doc_file_id WHERE (document_file_id IS NULL OR document_file_id = '') AND doc_file_id IS NOT NULL")
    await db.execute("UPDATE kyc_requests SET doc_file_id = document_file_id WHERE (doc_file_id IS NULL OR doc_file_id = '') AND document_file_id IS NOT NULL")
    await db.execute("UPDATE kyc_requests SET selfie_file_id = selfie_photo_id WHERE (selfie_file_id IS NULL OR selfie_file_id = '') AND selfie_photo_id IS NOT NULL")
    await db.execute("UPDATE kyc_requests SET selfie_photo_id = selfie_file_id WHERE (selfie_photo_id IS NULL OR selfie_photo_id = '') AND selfie_file_id IS NOT NULL")
    await db.execute("UPDATE kyc_requests SET status = 'pending' WHERE status IS NULL OR status = ''")
    await db.execute("UPDATE kyc_requests SET created_at = ? WHERE created_at IS NULL OR created_at = ''", (now,))
    await db.execute("UPDATE kyc_requests SET updated_at = ? WHERE updated_at IS NULL OR updated_at = ''", (now,))

    # force_join_chats
    for col, definition in {
        "title": "TEXT",
        "username": "TEXT",
        "chat_id": "TEXT",
        "chat_type": "TEXT DEFAULT 'channel'",
        "is_enabled": "INTEGER DEFAULT 1",
        "created_at": "TEXT",
        "updated_at": "TEXT",
    }.items():
        await _add_column_if_missing(db, "force_join_chats", col, definition)

    await db.execute("UPDATE force_join_chats SET chat_type = 'channel' WHERE chat_type IS NULL OR chat_type = ''")
    await db.execute("UPDATE force_join_chats SET is_enabled = 1 WHERE is_enabled IS NULL")
    await db.execute("UPDATE force_join_chats SET created_at = ? WHERE created_at IS NULL OR created_at = ''", (now,))
    await db.execute("UPDATE force_join_chats SET updated_at = ? WHERE updated_at IS NULL OR updated_at = ''", (now,))

    # fraud_flags
    for col, definition in {
        "user_id": "INTEGER",
        "flag_type": "TEXT",
        "score": "INTEGER DEFAULT 0",
        "details": "TEXT",
        "source_ref": "TEXT",
        "status": "TEXT DEFAULT 'open'",
        "created_at": "TEXT",
        "updated_at": "TEXT",
    }.items():
        await _add_column_if_missing(db, "fraud_flags", col, definition)

    await db.execute("UPDATE fraud_flags SET score = 0 WHERE score IS NULL")
    await db.execute("UPDATE fraud_flags SET status = 'open' WHERE status IS NULL OR status = ''")
    await db.execute("UPDATE fraud_flags SET created_at = ? WHERE created_at IS NULL OR created_at = ''", (now,))
    await db.execute("UPDATE fraud_flags SET updated_at = ? WHERE updated_at IS NULL OR updated_at = ''", (now,))

    # admin_logs
    for col, definition in {
        "admin_id": "INTEGER",
        "action": "TEXT",
        "target_user_id": "INTEGER",
        "details": "TEXT",
        "created_at": "TEXT",
    }.items():
        await _add_column_if_missing(db, "admin_logs", col, definition)

    await db.execute("UPDATE admin_logs SET created_at = ? WHERE created_at IS NULL OR created_at = ''", (now,))

    # shop_orders
    for col, definition in {
        "user_id": "INTEGER",
        "item_type": "TEXT",
        "item_name": "TEXT",
        "price_points": "INTEGER DEFAULT 0",
        "status": "TEXT DEFAULT 'pending'",
        "note": "TEXT",
        "admin_id": "INTEGER",
        "created_at": "TEXT",
        "updated_at": "TEXT",
        "processed_at": "TEXT",
    }.items():
        await _add_column_if_missing(db, "shop_orders", col, definition)

    await db.execute("UPDATE shop_orders SET price_points = 0 WHERE price_points IS NULL")
    await db.execute("UPDATE shop_orders SET status = 'pending' WHERE status IS NULL OR status = ''")
    await db.execute("UPDATE shop_orders SET created_at = ? WHERE created_at IS NULL OR created_at = ''", (now,))
    await db.execute("UPDATE shop_orders SET updated_at = ? WHERE updated_at IS NULL OR updated_at = ''", (now,))

    # game_plays
    for col, definition in {
        "user_id": "INTEGER",
        "game_type": "TEXT",
        "stake": "INTEGER DEFAULT 0",
        "reward": "INTEGER DEFAULT 0",
        "result": "TEXT",
        "meta_json": "TEXT",
        "created_at": "TEXT",
    }.items():
        await _add_column_if_missing(db, "game_plays", col, definition)

    await db.execute("UPDATE game_plays SET stake = 0 WHERE stake IS NULL")
    await db.execute("UPDATE game_plays SET reward = 0 WHERE reward IS NULL")
    await db.execute("UPDATE game_plays SET created_at = ? WHERE created_at IS NULL OR created_at = ''", (now,))

    # game_daily_limits
    for col, definition in {
        "plays_count": "INTEGER DEFAULT 0",
        "points_spent": "INTEGER DEFAULT 0",
        "points_won": "INTEGER DEFAULT 0",
        "updated_at": "TEXT",
    }.items():
        await _add_column_if_missing(db, "game_daily_limits", col, definition)

    await db.execute("UPDATE game_daily_limits SET plays_count = 0 WHERE plays_count IS NULL")
    await db.execute("UPDATE game_daily_limits SET points_spent = 0 WHERE points_spent IS NULL")
    await db.execute("UPDATE game_daily_limits SET points_won = 0 WHERE points_won IS NULL")
    await db.execute("UPDATE game_daily_limits SET updated_at = ? WHERE updated_at IS NULL OR updated_at = ''", (now,))


# =========================================================
# الفهارس
# =========================================================
async def _create_indexes(db: aiosqlite.Connection) -> None:
    await _create_index(db, "idx_users_user_id", "users", "user_id")
    await _create_index(db, "idx_users_tg_id", "users", "tg_id")
    await _create_index(db, "idx_users_username", "users", "username")
    await _create_index(db, "idx_users_kyc_status", "users", "kyc_status")

    await _create_index(db, "idx_wallet_user_created", "wallet_transactions", "user_id, created_at")
    await _create_index(db, "idx_wallet_tx_type", "wallet_transactions", "tx_type")

    await _create_index(db, "idx_transfers_sender_created", "transfers", "sender_id, created_at")
    await _create_index(db, "idx_transfers_target_created", "transfers", "target_id, created_at")

    await _create_index(db, "idx_withdraw_user_status", "withdraw_orders", "user_id, status")
    await _create_index(db, "idx_withdraw_status_created", "withdraw_orders", "status, created_at")

    await _create_index(db, "idx_payment_user_status", "payment_orders", "user_id, status")
    await _create_index(db, "idx_payment_status_created", "payment_orders", "status, created_at")

    await _create_index(db, "idx_referrals_inviter", "referrals", "inviter_id")
    await _create_index(db, "idx_referrals_invited", "referrals", "invited_id")

    await _create_index(db, "idx_invest_log_user_created", "invest_log", "user_id, created_at")

    await _create_index(db, "idx_loans_user_status", "loans", "user_id, status")
    await _create_index(db, "idx_loans_status", "loans", "status")
    await _create_index(db, "idx_loans_next_due", "loans", "next_due_at")

    await _create_index(db, "idx_installments_loan", "loan_installments", "loan_id")
    await _create_index(db, "idx_installments_due_status", "loan_installments", "due_at, status")

    await _create_index(db, "idx_loan_ledger_loan", "loan_ledger", "loan_id")
    await _create_index(db, "idx_loan_ledger_user", "loan_ledger", "user_id")

    await _create_index(db, "idx_kyc_user", "kyc_requests", "user_id")
    await _create_index(db, "idx_kyc_status", "kyc_requests", "status")
    await _create_index(db, "idx_kyc_document_number", "kyc_requests", "document_number")
    await _create_index(db, "idx_kyc_doc_number", "kyc_requests", "doc_number")

    await _create_index(db, "idx_force_join_enabled", "force_join_chats", "is_enabled")

    await _create_index(db, "idx_fraud_user_status", "fraud_flags", "user_id, status")
    await _create_index(db, "idx_shop_user_status", "shop_orders", "user_id, status")
    await _create_index(db, "idx_game_user_created", "game_plays", "user_id, created_at")
# =========================================================
# الإعدادات الافتراضية
# =========================================================
async def init_default_settings() -> None:
    defaults = {
        "welcome_bonus": WELCOME_BONUS_POINTS,
        "daily_gift_points": DAILY_GIFT_DEFAULT_POINTS,
        "daily_gift": DAILY_GIFT_DEFAULT_POINTS,
        "referral_reward_points": REFERRAL_DEFAULT_REWARD,

        "points_per_usd": POINTS_PER_USD,
        "iqd_per_usd": IQD_PER_USD,
        "price_multiplier": PRICE_MULTIPLIER,

        "withdraw_min_points": DEFAULT_WITHDRAW_MIN_POINTS,
        "transfer_daily_limit": DEFAULT_TRANSFER_DAILY_LIMIT,
        "transfer_fee_per_1000": DEFAULT_TRANSFER_FEE_PER_1000,

        "loan_min_counter": DEFAULT_LOAN_MIN_COUNTER,
        "loan_factor": DEFAULT_LOAN_FACTOR,

        "support_username": "@AmeerAliam",
        "support_button_enabled": 1,
        "support_button_text": "🌐 رابط الدعم",
        "support_button_url": "https://t.me/AmeerAliam",
        "support_publish_type": "always",
        "support_publish_hours": 24,

        "force_join_enabled": 0,

        "game_daily_limit": 10,
        "game_max_stake": 5000,
        "shop_enabled": 1,
        "payments_enabled": 1,
        "withdraw_enabled": 1,
        "loans_enabled": 1,
        "kyc_enabled": 1,
    }

    for key, value in defaults.items():
        row = await fetch_one("SELECT key FROM settings WHERE key=?", (key,))
        if not row:
            await execute(
                "INSERT INTO settings (key, value, updated_at) VALUES (?, ?, ?)",
                (key, _to_str(value), now_iso()),
            )


async def ensure_system_settings() -> None:
    defaults = {
        "welcome_bonus": WELCOME_BONUS_POINTS,
        "daily_gift_points": DAILY_GIFT_DEFAULT_POINTS,
        "daily_gift": DAILY_GIFT_DEFAULT_POINTS,
        "referral_reward_points": REFERRAL_DEFAULT_REWARD,

        "points_per_usd": POINTS_PER_USD,
        "iqd_per_usd": IQD_PER_USD,
        "price_multiplier": PRICE_MULTIPLIER,

        "withdraw_min_points": DEFAULT_WITHDRAW_MIN_POINTS,
        "transfer_daily_limit": DEFAULT_TRANSFER_DAILY_LIMIT,
        "transfer_fee_per_1000": DEFAULT_TRANSFER_FEE_PER_1000,

        "loan_min_counter": DEFAULT_LOAN_MIN_COUNTER,
        "loan_factor": DEFAULT_LOAN_FACTOR,

        "support_username": "@AmeerAliam",
        "support_button_enabled": 1,
        "support_button_text": "🌐 رابط الدعم",
        "support_button_url": "https://t.me/AmeerAliam",
        "support_publish_type": "always",
        "support_publish_hours": 24,

        "force_join_enabled": 0,
    }

    for key, value in defaults.items():
        if await get_setting(key) is None:
            await set_setting(key, value)


# =========================================================
# إدارة الإعدادات
# =========================================================
async def get_setting(key: str, default: Any = None) -> Any:
    row = await fetch_one("SELECT value FROM settings WHERE key=?", (key,))
    return row["value"] if row else default


async def get_setting_int(key: str, default: int = 0) -> int:
    return _to_int(await get_setting(key, default), default)


async def get_setting_float(key: str, default: float = 0.0) -> float:
    return _to_float(await get_setting(key, default), default)


async def set_setting(key: str, value: Any) -> None:
    exists = await fetch_one("SELECT key FROM settings WHERE key=?", (key,))

    if exists:
        await execute(
            "UPDATE settings SET value=?, updated_at=? WHERE key=?",
            (_to_str(value), now_iso(), key),
        )
    else:
        await execute(
            "INSERT INTO settings (key, value, updated_at) VALUES (?, ?, ?)",
            (key, _to_str(value), now_iso()),
        )


async def get_all_settings() -> dict[str, Any]:
    rows = await fetch_all("SELECT key, value FROM settings ORDER BY key ASC")
    return {row["key"]: row["value"] for row in rows}


# =========================================================
# المستخدمين
# =========================================================
async def get_user(user_id: int) -> Optional[dict]:
    return await fetch_one(
        "SELECT * FROM users WHERE user_id=? OR tg_id=?",
        (user_id, user_id),
    )


async def create_user(
    user_id: int,
    username: Optional[str] = None,
    full_name: Optional[str] = None,
    invited_by: Optional[int] = None,
) -> dict:
    existing = await get_user(user_id)
    if existing:
        await execute(
            """
            UPDATE users
            SET username=COALESCE(?, username),
                full_name=COALESCE(?, full_name),
                last_seen_at=?,
                updated_at=?
            WHERE user_id=? OR tg_id=?
            """,
            (username, full_name, now_iso(), now_iso(), user_id, user_id),
        )
        return await get_user(user_id) or existing

    welcome_bonus = await get_setting_int("welcome_bonus", WELCOME_BONUS_POINTS)
    now = now_iso()

    await execute(
        """
        INSERT INTO users (
            user_id, tg_id, username, full_name,
            balance, locked_balance,
            is_banned, is_frozen, is_verified, kyc_status,
            invited_by,
            created_at, updated_at, last_seen_at
        )
        VALUES (?, ?, ?, ?, ?, 0, 0, 0, 0, 'none', ?, ?, ?, ?)
        """,
        (
            user_id,
            user_id,
            username,
            full_name,
            welcome_bonus,
            invited_by,
            now,
            now,
            now,
        ),
    )

    await add_wallet_transaction(
        user_id=user_id,
        amount=welcome_bonus,
        tx_type="welcome_bonus",
        ref_type="system",
        note="هدية التسجيل",
    )

    if invited_by and invited_by != user_id:
        await create_referral(inviter_id=invited_by, invited_id=user_id)

    return await get_user(user_id) or {}


async def ensure_user(
    user_id: int,
    username: Optional[str] = None,
    full_name: Optional[str] = None,
    invited_by: Optional[int] = None,
) -> dict:
    return await create_user(user_id, username, full_name, invited_by)


async def touch_user(user_id: int) -> None:
    await execute(
        """
        UPDATE users
        SET last_seen_at=?, updated_at=?
        WHERE user_id=? OR tg_id=?
        """,
        (now_iso(), now_iso(), user_id, user_id),
    )


async def update_user_profile(
    user_id: int,
    username: Optional[str] = None,
    full_name: Optional[str] = None,
) -> None:
    await execute(
        """
        UPDATE users
        SET username=COALESCE(?, username),
            full_name=COALESCE(?, full_name),
            updated_at=?,
            last_seen_at=?
        WHERE user_id=? OR tg_id=?
        """,
        (username, full_name, now_iso(), now_iso(), user_id, user_id),
    )


async def get_user_balance(user_id: int) -> int:
    user = await get_user(user_id)
    return _to_int(user.get("balance") if user else 0)


async def get_locked_balance(user_id: int) -> int:
    user = await get_user(user_id)
    return _to_int(user.get("locked_balance") if user else 0)


async def get_available_balance(user_id: int) -> int:
    user = await get_user(user_id)
    if not user:
        return 0
    return max(0, _to_int(user.get("balance")) - _to_int(user.get("locked_balance")))


async def set_balance(user_id: int, amount: int) -> None:
    amount = max(0, _to_int(amount))
    await execute(
        """
        UPDATE users
        SET balance=?, updated_at=?
        WHERE user_id=? OR tg_id=?
        """,
        (amount, now_iso(), user_id, user_id),
    )


async def set_locked_balance(user_id: int, amount: int) -> None:
    amount = max(0, _to_int(amount))
    await execute(
        """
        UPDATE users
        SET locked_balance=?, updated_at=?
        WHERE user_id=? OR tg_id=?
        """,
        (amount, now_iso(), user_id, user_id),
    )


async def add_balance(
    user_id: int,
    amount: int,
    tx_type: str = "manual_add",
    note: str = "",
    ref_type: Optional[str] = None,
    ref_id: Optional[int] = None,
) -> int:
    amount = _to_int(amount)
    user = await get_user(user_id)
    if not user:
        await create_user(user_id)
        user = await get_user(user_id)

    before = _to_int(user.get("balance") if user else 0)
    after = max(0, before + amount)

    await execute(
        """
        UPDATE users
        SET balance=?, updated_at=?
        WHERE user_id=? OR tg_id=?
        """,
        (after, now_iso(), user_id, user_id),
    )

    await add_wallet_transaction(
        user_id=user_id,
        amount=amount,
        tx_type=tx_type,
        balance_before=before,
        balance_after=after,
        ref_type=ref_type,
        ref_id=ref_id,
        note=note,
    )

    return after


async def deduct_balance(
    user_id: int,
    amount: int,
    tx_type: str = "manual_deduct",
    note: str = "",
    ref_type: Optional[str] = None,
    ref_id: Optional[int] = None,
    allow_locked: bool = False,
) -> tuple[bool, str, int]:
    amount = abs(_to_int(amount))
    user = await get_user(user_id)
    if not user:
        return False, "المستخدم غير موجود", 0

    balance = _to_int(user.get("balance"))
    locked = _to_int(user.get("locked_balance"))
    available = balance if allow_locked else max(0, balance - locked)

    if available < amount:
        return False, "الرصيد غير كافٍ", balance

    after = balance - amount

    await execute(
        """
        UPDATE users
        SET balance=?, updated_at=?
        WHERE user_id=? OR tg_id=?
        """,
        (after, now_iso(), user_id, user_id),
    )

    await add_wallet_transaction(
        user_id=user_id,
        amount=-amount,
        tx_type=tx_type,
        balance_before=balance,
        balance_after=after,
        ref_type=ref_type,
        ref_id=ref_id,
        note=note,
    )

    return True, "تم الخصم بنجاح", after


# =========================================================
# حركات المحفظة
# =========================================================
async def add_wallet_transaction(
    user_id: int,
    amount: int,
    tx_type: str = "manual",
    balance_before: Optional[int] = None,
    balance_after: Optional[int] = None,
    ref_type: Optional[str] = None,
    ref_id: Optional[int] = None,
    ref_table: Optional[str] = None,
    note: str = "",
) -> int:
    if balance_before is None or balance_after is None:
        user = await get_user(user_id)
        current = _to_int(user.get("balance") if user else 0)
        balance_before = current
        balance_after = current

    return await execute_return_id(
        """
        INSERT INTO wallet_transactions (
            user_id, tx_type, type, amount,
            balance_before, balance_after,
            ref_type, ref_id, ref_table, note, created_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            user_id,
            tx_type,
            tx_type,
            _to_int(amount),
            _to_int(balance_before),
            _to_int(balance_after),
            ref_type,
            ref_id,
            ref_table,
            note,
            now_iso(),
        ),
    )


async def get_wallet_transactions(user_id: int, limit: int = 20) -> list[dict]:
    return await fetch_all(
        """
        SELECT *
        FROM wallet_transactions
        WHERE user_id=?
        ORDER BY id DESC
        LIMIT ?
        """,
        (user_id, limit),
    )
# =========================================================
# الإحالة
# =========================================================
async def create_referral(inviter_id: int, invited_id: int) -> tuple[bool, str]:
    if inviter_id == invited_id:
        return False, "لا يمكن إحالة نفس الحساب"

    exists = await fetch_one(
        "SELECT id FROM referrals WHERE invited_id=?",
        (invited_id,),
    )
    if exists:
        return False, "الإحالة مسجلة مسبقاً"

    reward = await get_setting_int("referral_reward_points", REFERRAL_DEFAULT_REWARD)

    await execute(
        """
        INSERT INTO referrals (inviter_id, invited_id, reward_points, created_at)
        VALUES (?, ?, ?, ?)
        """,
        (inviter_id, invited_id, reward, now_iso()),
    )

    await add_balance(
        inviter_id,
        reward,
        tx_type="referral_reward",
        note=f"مكافأة إحالة المستخدم {invited_id}",
        ref_type="referral",
        ref_id=invited_id,
    )

    return True, "تم تسجيل الإحالة"


async def get_referrals(user_id: int, limit: int = 50) -> list[dict]:
    return await fetch_all(
        """
        SELECT *
        FROM referrals
        WHERE inviter_id=?
        ORDER BY id DESC
        LIMIT ?
        """,
        (user_id, limit),
    )


async def get_referral_count(user_id: int) -> int:
    row = await fetch_one(
        "SELECT COUNT(*) AS c FROM referrals WHERE inviter_id=?",
        (user_id,),
    )
    return _to_int(row["c"] if row else 0)


async def get_referral_stats(user_id: int) -> dict:
    row = await fetch_one(
        """
        SELECT COUNT(*) AS total_refs,
               COALESCE(SUM(reward_points), 0) AS total_rewards
        FROM referrals
        WHERE inviter_id=?
        """,
        (user_id,),
    )

    return {
        "total_refs": _to_int(row.get("total_refs") if row else 0),
        "total_rewards": _to_int(row.get("total_rewards") if row else 0),
    }


# =========================================================
# الهدية اليومية
# =========================================================
async def get_daily_gift(user_id: int) -> Optional[dict]:
    return await fetch_one(
        "SELECT * FROM daily_gifts WHERE user_id=?",
        (user_id,),
    )


async def can_claim_daily_gift(user_id: int, hours: int = 24, *args, **kwargs) -> tuple[bool, str]:
    row = await get_daily_gift(user_id)
    if not row or not row.get("last_claim_at"):
        return True, "🎁 هديتك اليومية متاحة الآن."

    try:
        last = datetime.fromisoformat(str(row["last_claim_at"]))
        if last.tzinfo is None:
            last = last.replace(tzinfo=timezone.utc)
    except Exception:
        return True, "🎁 هديتك اليومية متاحة الآن."

    wait_hours = _to_int(hours, 24)
    next_time = last + timedelta(hours=wait_hours)
    now = now_utc()

    if now >= next_time:
        return True, "🎁 هديتك اليومية متاحة الآن."

    remaining = next_time - now
    total_seconds = int(remaining.total_seconds())
    h = total_seconds // 3600
    m = (total_seconds % 3600) // 60
    sec = total_seconds % 60

    return False, f"⏰ الهدية اليومية غير متاحة الآن.\n\nتبقّى: {h} ساعة و {m} دقيقة و {sec} ثانية."


async def claim_daily_gift(
    user_id: int,
    amount: Optional[int] = None,
    hours: int = 24,
    *args,
    **kwargs,
) -> tuple[bool, str, int]:
    can_claim, msg = await can_claim_daily_gift(user_id, hours)
    row = await get_daily_gift(user_id)

    old_streak = _to_int(row.get("streak_days") if row else 0)

    if not can_claim:
        return False, msg, old_streak

    gift_points = _to_int(amount, 0)
    if gift_points <= 0:
        gift_points = await get_setting_int("daily_gift_points", DAILY_GIFT_DEFAULT_POINTS)

    new_streak = 1

    if row and row.get("last_claim_at"):
        try:
            last = datetime.fromisoformat(str(row["last_claim_at"]))
            if last.tzinfo is None:
                last = last.replace(tzinfo=timezone.utc)

            diff = now_utc() - last

            if diff <= timedelta(hours=48):
                new_streak = old_streak + 1
            else:
                new_streak = 1
        except Exception:
            new_streak = old_streak + 1 if old_streak > 0 else 1

    bonus = 0
    if new_streak >= 30:
        bonus = 60
    elif new_streak >= 10:
        bonus = 20
    elif new_streak >= 5:
        bonus = 10

    total_reward = gift_points + bonus

    await add_balance(
        user_id,
        total_reward,
        tx_type="daily_gift",
        note=f"استلام الهدية اليومية | ستريك {new_streak} | بونص {bonus}",
        ref_type="daily_gift",
    )

    if row:
        await execute(
            """
            UPDATE daily_gifts
            SET last_claim_at=?, streak_days=?, updated_at=?
            WHERE user_id=?
            """,
            (now_iso(), new_streak, now_iso(), user_id),
        )
    else:
        await execute(
            """
            INSERT INTO daily_gifts (user_id, last_claim_at, streak_days, updated_at)
            VALUES (?, ?, ?, ?)
            """,
            (user_id, now_iso(), new_streak, now_iso()),
        )

    bonus_text = f"\n🎉 بونص الستريك: {bonus:,} نقطة" if bonus > 0 else ""
    return True, (
        "✅ تم استلام الهدية اليومية بنجاح.\n\n"
        f"🎁 الهدية: {gift_points:,} نقطة"
        f"{bonus_text}\n"
        f"🔥 الستريك الحالي: {new_streak} يوم\n"
        "⏰ الهدية القادمة بعد 24 ساعة."
    ), new_streak


async def get_daily_gift_status(user_id: int, hours: int = 24) -> dict:
    row = await get_daily_gift(user_id)
    can_claim, msg = await can_claim_daily_gift(user_id, hours)

    streak = _to_int(row.get("streak_days") if row else 0)
    last_claim_at = row.get("last_claim_at") if row else None

    next_claim_at = None
    remaining_seconds = 0

    if last_claim_at:
        try:
            last = datetime.fromisoformat(str(last_claim_at))
            if last.tzinfo is None:
                last = last.replace(tzinfo=timezone.utc)
            next_time = last + timedelta(hours=hours)
            next_claim_at = next_time.isoformat()
            remaining_seconds = max(0, int((next_time - now_utc()).total_seconds()))
        except Exception:
            pass

    return {
        "can_claim": can_claim,
        "message": msg,
        "streak_days": streak,
        "last_claim_at": last_claim_at,
        "next_claim_at": next_claim_at,
        "remaining_seconds": remaining_seconds,
    }


# =========================================================
# الاستثمار / العدادات
# =========================================================
def calculate_counter_price(counter_value: int) -> int:
    return _to_int(counter_value) * PRICE_MULTIPLIER


async def calculate_counter_price_db(counter_value: int) -> int:
    multiplier = await get_setting_int("price_multiplier", PRICE_MULTIPLIER)
    return _to_int(counter_value) * multiplier


async def get_user_counter(user_id: int) -> dict:
    row = await fetch_one(
        "SELECT * FROM counters WHERE user_id=?",
        (user_id,),
    )
    if row:
        return row

    await execute(
        """
        INSERT INTO counters (user_id, active_value, last_profit_at, updated_at)
        VALUES (?, 0, NULL, ?)
        """,
        (user_id, now_iso()),
    )

    return await fetch_one(
        "SELECT * FROM counters WHERE user_id=?",
        (user_id,),
    ) or {"user_id": user_id, "active_value": 0}


async def get_active_counter_value(user_id: int) -> int:
    row = await get_user_counter(user_id)
    return _to_int(row.get("active_value"))


async def set_user_counter(user_id: int, active_value: int) -> None:
    active_value = max(0, _to_int(active_value))
    existing = await fetch_one("SELECT user_id FROM counters WHERE user_id=?", (user_id,))

    if existing:
        await execute(
            """
            UPDATE counters
            SET active_value=?, updated_at=?
            WHERE user_id=?
            """,
            (active_value, now_iso(), user_id),
        )
    else:
        await execute(
            """
            INSERT INTO counters (user_id, active_value, updated_at)
            VALUES (?, ?, ?)
            """,
            (user_id, active_value, now_iso()),
        )


async def add_invest_log(
    user_id: int,
    counter_value: int,
    price: int,
    action: str,
) -> int:
    return await execute_return_id(
        """
        INSERT INTO invest_log (user_id, counter_value, price, action, created_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        (user_id, _to_int(counter_value), _to_int(price), action, now_iso()),
    )


async def get_invest_log(user_id: int, limit: int = 20) -> list[dict]:
    return await fetch_all(
        """
        SELECT *
        FROM invest_log
        WHERE user_id=?
        ORDER BY id DESC
        LIMIT ?
        """,
        (user_id, limit),
    )


async def buy_or_upgrade_counter(user_id: int, target_value: int) -> tuple[bool, str, dict]:
    target_value = _to_int(target_value)
    if target_value <= 0:
        return False, "قيمة العداد غير صحيحة", {}

    current = await get_active_counter_value(user_id)
    if target_value <= current:
        return False, "عندك عداد بنفس القيمة أو أعلى منه", {
            "current": current,
            "target": target_value,
            "price": 0,
        }

    target_price = await calculate_counter_price_db(target_value)
    current_price = await calculate_counter_price_db(current)
    upgrade_price = max(0, target_price - current_price)

    ok, msg, new_balance = await deduct_balance(
        user_id,
        upgrade_price,
        tx_type="counter_upgrade" if current > 0 else "counter_buy",
        note=f"شراء/ترقية عداد من {current} إلى {target_value}",
        ref_type="counter",
    )

    if not ok:
        return False, msg, {
            "current": current,
            "target": target_value,
            "price": upgrade_price,
        }

    await set_user_counter(user_id, target_value)
    await add_invest_log(
        user_id=user_id,
        counter_value=target_value,
        price=upgrade_price,
        action="upgrade" if current > 0 else "buy",
    )

    return True, "تم شراء/ترقية العداد بنجاح", {
        "current": current,
        "target": target_value,
        "price": upgrade_price,
        "new_balance": new_balance,
    }


async def claim_counter_profit(user_id: int) -> tuple[bool, str, int]:
    counter = await get_user_counter(user_id)
    active_value = _to_int(counter.get("active_value"))

    if active_value <= 0:
        return False, "لا يوجد عداد فعال", 0

    last_profit_at = counter.get("last_profit_at")
    if last_profit_at:
        try:
            last = datetime.fromisoformat(str(last_profit_at))
            if now_utc() - last < timedelta(hours=24):
                return False, "ربح العداد متاح كل 24 ساعة", 0
        except Exception:
            pass

    await add_balance(
        user_id,
        active_value,
        tx_type="counter_profit",
        note=f"ربح يومي من عداد {active_value}",
        ref_type="counter",
    )

    await execute(
        """
        UPDATE counters
        SET last_profit_at=?, updated_at=?
        WHERE user_id=?
        """,
        (now_iso(), now_iso(), user_id),
    )

    return True, "تم استلام ربح العداد", active_value


async def get_counter_stats(user_id: int) -> dict:
    active_value = await get_active_counter_value(user_id)
    price = await calculate_counter_price_db(active_value)
    return {
        "active_value": active_value,
        "price": price,
        "daily_profit": active_value,
        "monthly_profit": active_value * 30,
        "roi_days": PRICE_MULTIPLIER if active_value > 0 else 0,
    }
# =========================================================
# التحويل بين المستخدمين
# =========================================================
async def get_today_transfer_total(user_id: int) -> int:
    start = now_utc().replace(hour=0, minute=0, second=0, microsecond=0).isoformat()

    row = await fetch_one(
        """
        SELECT COALESCE(SUM(amount + fee), 0) AS total
        FROM transfers
        WHERE sender_id=? AND created_at>=?
        """,
        (user_id, start),
    )
    return _to_int(row.get("total") if row else 0)


async def calculate_transfer_fee(amount: int) -> int:
    fee_per_1000 = await get_setting_int("transfer_fee_per_1000", DEFAULT_TRANSFER_FEE_PER_1000)
    amount = _to_int(amount)
    if amount <= 0:
        return 0
    return (amount // 1000) * fee_per_1000


async def transfer_points(
    sender_id: int,
    target_id: int,
    amount: int,
    note: str = "",
) -> tuple[bool, str, dict]:
    amount = _to_int(amount)

    if sender_id == target_id:
        return False, "لا يمكن التحويل لنفس الحساب", {}

    if amount <= 0:
        return False, "المبلغ غير صحيح", {}

    target = await get_user(target_id)
    if not target:
        return False, "المستخدم المستلم غير موجود", {}

    daily_limit = await get_setting_int("transfer_daily_limit", DEFAULT_TRANSFER_DAILY_LIMIT)
    today_total = await get_today_transfer_total(sender_id)

    fee = await calculate_transfer_fee(amount)
    total_cost = amount + fee

    if today_total + total_cost > daily_limit:
        return False, "تجاوزت الحد اليومي للتحويل", {
            "daily_limit": daily_limit,
            "today_total": today_total,
            "amount": amount,
            "fee": fee,
            "total_cost": total_cost,
        }

    ok, msg, sender_balance = await deduct_balance(
        sender_id,
        total_cost,
        tx_type="transfer_out",
        note=f"تحويل إلى {target_id} - {note}".strip(),
        ref_type="transfer",
    )
    if not ok:
        return False, msg, {
            "amount": amount,
            "fee": fee,
            "total_cost": total_cost,
        }

    target_balance = await add_balance(
        target_id,
        amount,
        tx_type="transfer_in",
        note=f"تحويل من {sender_id} - {note}".strip(),
        ref_type="transfer",
    )

    transfer_id = await execute_return_id(
        """
        INSERT INTO transfers (
            sender_id, target_id, to_user_id, receiver_id,
            amount, fee, note, created_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            sender_id,
            target_id,
            target_id,
            target_id,
            amount,
            fee,
            note,
            now_iso(),
        ),
    )

    return True, "تم التحويل بنجاح", {
        "transfer_id": transfer_id,
        "amount": amount,
        "fee": fee,
        "total_cost": total_cost,
        "sender_balance": sender_balance,
        "target_balance": target_balance,
    }


async def get_user_transfers(user_id: int, limit: int = 20) -> list[dict]:
    return await fetch_all(
        """
        SELECT *
        FROM transfers
        WHERE sender_id=? OR target_id=? OR to_user_id=? OR receiver_id=?
        ORDER BY id DESC
        LIMIT ?
        """,
        (user_id, user_id, user_id, user_id, limit),
    )


# =========================================================
# السحب
# =========================================================
async def user_has_active_loan_block(user_id: int) -> bool:
    row = await fetch_one(
        """
        SELECT id
        FROM loans
        WHERE user_id=?
          AND status IN ('pending', 'active', 'late')
        LIMIT 1
        """,
        (user_id,),
    )
    return row is not None


async def user_has_pending_withdraw(user_id: int) -> bool:
    row = await fetch_one(
        """
        SELECT id
        FROM withdraw_orders
        WHERE user_id=? AND status='pending'
        LIMIT 1
        """,
        (user_id,),
    )
    return row is not None


async def create_withdraw_order(
    user_id: int,
    amount: int,
    method: str,
    wallet_info: str,
) -> tuple[bool, str, Optional[int]]:
    amount = _to_int(amount)

    if await get_setting_int("withdraw_enabled", 1) != 1:
        return False, "السحب متوقف حالياً", None

    min_points = await get_setting_int("withdraw_min_points", DEFAULT_WITHDRAW_MIN_POINTS)

    if amount < min_points:
        return False, f"الحد الأدنى للسحب هو {min_points:,} نقطة", None

    if await user_has_active_loan_block(user_id):
        return False, "لا يمكن السحب أثناء وجود قرض نشط أو قيد المراجعة", None

    if await user_has_pending_withdraw(user_id):
        return False, "لديك طلب سحب قيد المراجعة", None

    ok, msg, new_balance = await deduct_balance(
        user_id,
        amount,
        tx_type="withdraw_hold",
        note="حجز مبلغ طلب السحب",
        ref_type="withdraw",
    )
    if not ok:
        return False, msg, None

    current_locked = await get_locked_balance(user_id)
    await set_locked_balance(user_id, current_locked + amount)

    order_id = await execute_return_id(
        """
        INSERT INTO withdraw_orders (
            user_id, amount, points, method, wallet_info,
            status, created_at, updated_at
        )
        VALUES (?, ?, ?, ?, ?, 'pending', ?, ?)
        """,
        (user_id, amount, amount, method, wallet_info, now_iso(), now_iso()),
    )

    return True, "تم إنشاء طلب السحب بنجاح", order_id


async def get_withdraw_order(order_id: int) -> Optional[dict]:
    return await fetch_one("SELECT * FROM withdraw_orders WHERE id=?", (order_id,))


async def get_pending_withdraw_orders(limit: int = 50) -> list[dict]:
    return await fetch_all(
        """
        SELECT *
        FROM withdraw_orders
        WHERE status='pending'
        ORDER BY id ASC
        LIMIT ?
        """,
        (limit,),
    )


async def get_user_withdraw_orders(user_id: int, limit: int = 20) -> list[dict]:
    return await fetch_all(
        """
        SELECT *
        FROM withdraw_orders
        WHERE user_id=?
        ORDER BY id DESC
        LIMIT ?
        """,
        (user_id, limit),
    )


async def mark_withdraw_paid(
    order_id: int,
    admin_id: Optional[int] = None,
    note: str = "",
) -> tuple[bool, str]:
    order = await get_withdraw_order(order_id)
    if not order:
        return False, "طلب السحب غير موجود"

    if order.get("status") != "pending":
        return False, "طلب السحب غير قابل للتحديث"

    user_id = _to_int(order.get("user_id"))
    amount = _to_int(order.get("points") or order.get("amount"))

    locked = await get_locked_balance(user_id)
    await set_locked_balance(user_id, max(0, locked - amount))

    await execute(
        """
        UPDATE withdraw_orders
        SET status='paid',
            admin_id=?,
            note=?,
            processed_at=?,
            updated_at=?
        WHERE id=?
        """,
        (admin_id, note, now_iso(), now_iso(), order_id),
    )

    await add_wallet_transaction(
        user_id=user_id,
        amount=-amount,
        tx_type="withdraw_paid",
        ref_type="withdraw",
        ref_id=order_id,
        note=note or "تم دفع طلب السحب",
    )

    return True, "تم تعليم طلب السحب كمدفوع"


async def mark_withdraw_failed(
    order_id: int,
    admin_id: Optional[int] = None,
    note: str = "",
) -> tuple[bool, str]:
    order = await get_withdraw_order(order_id)
    if not order:
        return False, "طلب السحب غير موجود"

    if order.get("status") != "pending":
        return False, "طلب السحب غير قابل للتحديث"

    user_id = _to_int(order.get("user_id"))
    amount = _to_int(order.get("points") or order.get("amount"))

    locked = await get_locked_balance(user_id)
    await set_locked_balance(user_id, max(0, locked - amount))

    await add_balance(
        user_id,
        amount,
        tx_type="withdraw_refund",
        note=note or "استرجاع طلب سحب مرفوض",
        ref_type="withdraw",
        ref_id=order_id,
    )

    await execute(
        """
        UPDATE withdraw_orders
        SET status='failed',
            admin_id=?,
            note=?,
            processed_at=?,
            updated_at=?
        WHERE id=?
        """,
        (admin_id, note, now_iso(), now_iso(), order_id),
    )

    return True, "تم رفض طلب السحب وإرجاع المبلغ"


# =========================================================
# شراء النقاط / أوامر الدفع
# =========================================================
async def create_payment_order(
    user_id: int,
    points: int,
    method: str,
    amount_iqd: int = 0,
    amount_usd: float = 0.0,
    provider: Optional[str] = None,
    external_id: Optional[str] = None,
    proof_file_id: Optional[str] = None,
) -> int:
    points = _to_int(points)

    if amount_iqd <= 0 and amount_usd > 0:
        amount_iqd = int(amount_usd * IQD_PER_USD)

    return await execute_return_id(
        """
        INSERT INTO payment_orders (
            user_id, provider, method,
            amount, amount_iqd, amount_usd, points,
            external_id, proof_file_id,
            status, created_at, updated_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?)
        """,
        (
            user_id,
            provider,
            method,
            amount_iqd,
            amount_iqd,
            amount_usd,
            points,
            external_id,
            proof_file_id,
            now_iso(),
            now_iso(),
        ),
    )


async def get_payment_order(order_id: int) -> Optional[dict]:
    return await fetch_one("SELECT * FROM payment_orders WHERE id=?", (order_id,))


async def get_pending_payment_orders(limit: int = 50) -> list[dict]:
    return await fetch_all(
        """
        SELECT *
        FROM payment_orders
        WHERE status='pending'
        ORDER BY id ASC
        LIMIT ?
        """,
        (limit,),
    )


async def get_user_payment_orders(user_id: int, limit: int = 20) -> list[dict]:
    return await fetch_all(
        """
        SELECT *
        FROM payment_orders
        WHERE user_id=?
        ORDER BY id DESC
        LIMIT ?
        """,
        (user_id, limit),
    )


async def mark_payment_order_paid(
    order_id: int,
    admin_id: Optional[int] = None,
    note: str = "",
) -> tuple[bool, str]:
    order = await get_payment_order(order_id)
    if not order:
        return False, "طلب الدفع غير موجود"

    if order.get("status") != "pending":
        return False, "طلب الدفع غير قابل للتحديث"

    user_id = _to_int(order.get("user_id"))
    points = _to_int(order.get("points"))

    await add_balance(
        user_id,
        points,
        tx_type="payment_credit",
        note=note or f"شحن نقاط للطلب #{order_id}",
        ref_type="payment",
        ref_id=order_id,
    )

    await execute(
        """
        UPDATE payment_orders
        SET status='paid',
            admin_id=?,
            note=?,
            processed_at=?,
            updated_at=?
        WHERE id=?
        """,
        (admin_id, note, now_iso(), now_iso(), order_id),
    )

    return True, "تم قبول طلب الدفع وشحن النقاط"


async def mark_payment_order_failed(
    order_id: int,
    admin_id: Optional[int] = None,
    note: str = "",
) -> tuple[bool, str]:
    order = await get_payment_order(order_id)
    if not order:
        return False, "طلب الدفع غير موجود"

    if order.get("status") != "pending":
        return False, "طلب الدفع غير قابل للتحديث"

    await execute(
        """
        UPDATE payment_orders
        SET status='failed',
            admin_id=?,
            note=?,
            processed_at=?,
            updated_at=?
        WHERE id=?
        """,
        (admin_id, note, now_iso(), now_iso(), order_id),
    )

    return True, "تم رفض طلب الدفع"
# =========================================================
# القروض / السلف
# =========================================================
def calculate_loan_offer(
    counter_value: int,
    months: int,
    loan_factor: int = DEFAULT_LOAN_FACTOR,
) -> dict:
    counter_value = _to_int(counter_value)
    months = _to_int(months)
    loan_factor = _to_int(loan_factor, DEFAULT_LOAN_FACTOR)

    if months not in LOAN_PLANS:
        months = 6

    interest_rate = LOAN_PLANS[months]
    principal = counter_value * loan_factor
    total_repay = int(principal + (principal * interest_rate / 100))
    monthly_installment = int(total_repay / months) if months > 0 else total_repay

    return {
        "counter_value": counter_value,
        "months": months,
        "plan_months": months,
        "interest_rate": interest_rate,
        "principal": principal,
        "total_repay": total_repay,
        "monthly_installment": monthly_installment,
    }


async def calculate_loan_offer_db(user_id: int, months: int) -> dict:
    counter_value = await get_active_counter_value(user_id)
    loan_factor = await get_setting_int("loan_factor", DEFAULT_LOAN_FACTOR)
    return calculate_loan_offer(counter_value, months, loan_factor)


async def get_active_loan(user_id: int) -> Optional[dict]:
    return await fetch_one(
        """
        SELECT *
        FROM loans
        WHERE user_id=? AND status IN ('pending', 'active', 'late')
        ORDER BY id DESC
        LIMIT 1
        """,
        (user_id,),
    )


async def get_loan(loan_id: int) -> Optional[dict]:
    return await fetch_one("SELECT * FROM loans WHERE id=?", (loan_id,))


async def create_loan_request(
    user_id: int,
    months: int,
    request_message_id: Optional[int] = None,
) -> tuple[bool, str, Optional[int], dict]:
    if await get_setting_int("loans_enabled", 1) != 1:
        return False, "نظام القروض متوقف حالياً", None, {}

    active = await get_active_loan(user_id)
    if active:
        return False, "لديك قرض مفتوح أو طلب قيد المراجعة", None, active

    counter_value = await get_active_counter_value(user_id)
    min_counter = await get_setting_int("loan_min_counter", DEFAULT_LOAN_MIN_COUNTER)

    if counter_value < min_counter:
        return False, f"القروض متاحة من عداد {min_counter:,} فما فوق", None, {
            "counter_value": counter_value,
            "min_counter": min_counter,
        }

    loan_factor = await get_setting_int("loan_factor", DEFAULT_LOAN_FACTOR)
    offer = calculate_loan_offer(counter_value, months, loan_factor)

    loan_id = await execute_return_id(
        """
        INSERT INTO loans (
            user_id, counter_value, principal, amount, plan_months, months,
            interest_rate, total_repay, monthly_installment,
            status, requested_at, remaining_amount,
            request_message_id, created_at, updated_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?, ?, ?, ?)
        """,
        (
            user_id,
            offer["counter_value"],
            offer["principal"],
            offer["principal"],
            offer["plan_months"],
            offer["plan_months"],
            offer["interest_rate"],
            offer["total_repay"],
            offer["monthly_installment"],
            now_iso(),
            offer["total_repay"],
            request_message_id,
            now_iso(),
            now_iso(),
        ),
    )

    await add_loan_ledger(
        loan_id=loan_id,
        user_id=user_id,
        event_type="request_created",
        amount=offer["principal"],
        note="تم إنشاء طلب قرض",
        meta=offer,
    )

    return True, "تم إنشاء طلب القرض بنجاح وهو بانتظار موافقة الإدارة", loan_id, offer


async def add_loan_ledger(
    loan_id: int,
    user_id: int,
    event_type: str,
    amount: int = 0,
    note: str = "",
    meta: Optional[dict] = None,
) -> int:
    return await execute_return_id(
        """
        INSERT INTO loan_ledger (
            loan_id, user_id, event_type, amount, note, meta_json, created_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            loan_id,
            user_id,
            event_type,
            _to_int(amount),
            note,
            _json_dumps(meta or {}),
            now_iso(),
        ),
    )


async def get_pending_loan_requests(limit: int = 50) -> list[dict]:
    return await fetch_all(
        """
        SELECT *
        FROM loans
        WHERE status='pending'
        ORDER BY id ASC
        LIMIT ?
        """,
        (limit,),
    )


async def get_user_loans(user_id: int, limit: int = 20) -> list[dict]:
    return await fetch_all(
        """
        SELECT *
        FROM loans
        WHERE user_id=?
        ORDER BY id DESC
        LIMIT ?
        """,
        (user_id, limit),
    )


async def create_loan_installments(loan_id: int) -> None:
    loan = await get_loan(loan_id)
    if not loan:
        return

    months = _to_int(loan.get("plan_months"))
    amount = _to_int(loan.get("monthly_installment"))
    total_repay = _to_int(loan.get("total_repay"))

    if months <= 0:
        months = 1

    if amount <= 0:
        amount = int(total_repay / months) if months else total_repay

    old = await fetch_one(
        "SELECT id FROM loan_installments WHERE loan_id=? LIMIT 1",
        (loan_id,),
    )
    if old:
        return

    for i in range(1, months + 1):
        due_at = add_days_iso(30 * i)

        installment_amount = amount
        if i == months:
            previous_total = amount * (months - 1)
            installment_amount = max(0, total_repay - previous_total)

        await execute(
            """
            INSERT INTO loan_installments (
                loan_id, installment_no, due_at,
                amount, paid_amount, status, updated_at
            )
            VALUES (?, ?, ?, ?, 0, 'pending', ?)
            """,
            (loan_id, i, due_at, installment_amount, now_iso()),
        )


async def approve_loan_request(
    loan_id: int,
    admin_id: Optional[int] = None,
    note: str = "",
) -> tuple[bool, str]:
    loan = await get_loan(loan_id)
    if not loan:
        return False, "طلب القرض غير موجود"

    if loan.get("status") != "pending":
        return False, "طلب القرض ليس قيد المراجعة"

    user_id = _to_int(loan.get("user_id"))
    principal = _to_int(loan.get("principal"))

    started_at = now_iso()
    ends_at = add_days_iso(30 * max(1, _to_int(loan.get("plan_months"))))
    next_due_at = add_days_iso(30)

    await execute(
        """
        UPDATE loans
        SET status='active',
            approved_at=?,
            started_at=?,
            ends_at=?,
            next_due_at=?,
            admin_id=?,
            admin_note=?,
            remaining_amount=?,
            updated_at=?
        WHERE id=?
        """,
        (
            now_iso(),
            started_at,
            ends_at,
            next_due_at,
            admin_id,
            note,
            _to_int(loan.get("total_repay")),
            now_iso(),
            loan_id,
        ),
    )

    await create_loan_installments(loan_id)

    await add_balance(
        user_id,
        principal,
        tx_type="loan_disbursement",
        note=note or f"صرف قرض رقم #{loan_id}",
        ref_type="loan",
        ref_id=loan_id,
    )

    await add_loan_ledger(
        loan_id=loan_id,
        user_id=user_id,
        event_type="approved",
        amount=principal,
        note=note or "تمت الموافقة على القرض وصرف المبلغ",
    )

    return True, "تمت الموافقة على القرض وصرف المبلغ"


async def reject_loan_request(
    loan_id: int,
    admin_id: Optional[int] = None,
    note: str = "",
) -> tuple[bool, str]:
    loan = await get_loan(loan_id)
    if not loan:
        return False, "طلب القرض غير موجود"

    if loan.get("status") != "pending":
        return False, "طلب القرض ليس قيد المراجعة"

    await execute(
        """
        UPDATE loans
        SET status='rejected',
            rejected_at=?,
            admin_id=?,
            admin_note=?,
            updated_at=?
        WHERE id=?
        """,
        (now_iso(), admin_id, note, now_iso(), loan_id),
    )

    await add_loan_ledger(
        loan_id=loan_id,
        user_id=_to_int(loan.get("user_id")),
        event_type="rejected",
        amount=0,
        note=note or "تم رفض طلب القرض",
    )

    return True, "تم رفض طلب القرض"


async def get_loan_installments(loan_id: int) -> list[dict]:
    return await fetch_all(
        """
        SELECT *
        FROM loan_installments
        WHERE loan_id=?
        ORDER BY installment_no ASC
        """,
        (loan_id,),
    )


async def get_due_loan_installments(limit: int = 100) -> list[dict]:
    return await fetch_all(
        """
        SELECT li.*, l.user_id, l.status AS loan_status
        FROM loan_installments li
        JOIN loans l ON l.id = li.loan_id
        WHERE li.status IN ('pending', 'partial', 'late')
          AND l.status IN ('active', 'late')
          AND li.due_at <= ?
        ORDER BY li.due_at ASC
        LIMIT ?
        """,
        (now_iso(), limit),
    )


async def pay_loan_amount(
    loan_id: int,
    amount: int,
    tx_type: str = "loan_payment",
    note: str = "",
    allow_partial: bool = True,
) -> tuple[bool, str, dict]:
    loan = await get_loan(loan_id)
    if not loan:
        return False, "القرض غير موجود", {}

    if loan.get("status") not in ("active", "late"):
        return False, "القرض غير نشط", loan

    amount = abs(_to_int(amount))
    remaining = _to_int(loan.get("remaining_amount"))

    if amount <= 0:
        return False, "المبلغ غير صحيح", loan

    if remaining <= 0:
        await close_loan_fully(loan_id)
        return True, "القرض مغلق مسبقاً", loan

    pay_amount = min(amount, remaining)

    ok, msg, new_balance = await deduct_balance(
        _to_int(loan.get("user_id")),
        pay_amount,
        tx_type=tx_type,
        note=note or f"تسديد قرض #{loan_id}",
        ref_type="loan",
        ref_id=loan_id,
    )
    if not ok:
        if not allow_partial:
            return False, msg, {
                "loan_id": loan_id,
                "required": pay_amount,
                "remaining": remaining,
            }
        return False, msg, loan

    new_paid = _to_int(loan.get("paid_amount")) + pay_amount
    new_remaining = max(0, remaining - pay_amount)
    new_late = max(0, _to_int(loan.get("late_amount")) - pay_amount)

    await execute(
        """
        UPDATE loans
        SET paid_amount=?,
            remaining_amount=?,
            late_amount=?,
            status=?,
            updated_at=?
        WHERE id=?
        """,
        (
            new_paid,
            new_remaining,
            new_late,
            "closed" if new_remaining <= 0 else "active",
            now_iso(),
            loan_id,
        ),
    )

    await apply_payment_to_installments(loan_id, pay_amount)

    await add_loan_ledger(
        loan_id=loan_id,
        user_id=_to_int(loan.get("user_id")),
        event_type="payment",
        amount=pay_amount,
        note=note or "تسديد دفعة قرض",
        meta={"new_remaining": new_remaining, "new_balance": new_balance},
    )

    if new_remaining <= 0:
        await close_loan_fully(loan_id)

    return True, "تم تسديد المبلغ بنجاح", {
        "loan_id": loan_id,
        "paid": pay_amount,
        "remaining": new_remaining,
        "balance": new_balance,
    }


async def apply_payment_to_installments(loan_id: int, amount: int) -> None:
    amount_left = _to_int(amount)

    installments = await fetch_all(
        """
        SELECT *
        FROM loan_installments
        WHERE loan_id=?
          AND status IN ('pending', 'partial', 'late')
        ORDER BY installment_no ASC
        """,
        (loan_id,),
    )

    for inst in installments:
        if amount_left <= 0:
            break

        inst_id = _to_int(inst.get("id"))
        required = _to_int(inst.get("amount")) - _to_int(inst.get("paid_amount"))

        if required <= 0:
            await execute(
                """
                UPDATE loan_installments
                SET status='paid', paid_at=COALESCE(paid_at, ?), updated_at=?
                WHERE id=?
                """,
                (now_iso(), now_iso(), inst_id),
            )
            continue

        paid_now = min(amount_left, required)
        new_paid = _to_int(inst.get("paid_amount")) + paid_now
        new_status = "paid" if new_paid >= _to_int(inst.get("amount")) else "partial"

        await execute(
            """
            UPDATE loan_installments
            SET paid_amount=?,
                status=?,
                paid_at=CASE WHEN ?='paid' THEN ? ELSE paid_at END,
                updated_at=?
            WHERE id=?
            """,
            (
                new_paid,
                new_status,
                new_status,
                now_iso(),
                now_iso(),
                inst_id,
            ),
        )

        amount_left -= paid_now


async def close_loan_fully(loan_id: int) -> tuple[bool, str]:
    loan = await get_loan(loan_id)
    if not loan:
        return False, "القرض غير موجود"

    await execute(
        """
        UPDATE loans
        SET status='closed',
            remaining_amount=0,
            late_amount=0,
            closed_at=COALESCE(closed_at, ?),
            updated_at=?
        WHERE id=?
        """,
        (now_iso(), now_iso(), loan_id),
    )

    await execute(
        """
        UPDATE loan_installments
        SET status='paid',
            paid_amount=amount,
            paid_at=COALESCE(paid_at, ?),
            updated_at=?
        WHERE loan_id=? AND status!='paid'
        """,
        (now_iso(), now_iso(), loan_id),
    )

    await add_loan_ledger(
        loan_id=loan_id,
        user_id=_to_int(loan.get("user_id")),
        event_type="closed",
        amount=0,
        note="تم إغلاق القرض بالكامل",
    )

    return True, "تم إغلاق القرض بالكامل"
# =========================================================
# القروض / الخصم التلقائي والمتأخرات
# =========================================================
async def process_due_loan_installments(limit: int = 100) -> list[dict]:
    due_items = await get_due_loan_installments(limit)
    results: list[dict] = []

    for item in due_items:
        loan_id = _to_int(item.get("loan_id"))
        user_id = _to_int(item.get("user_id"))
        installment_id = _to_int(item.get("id"))
        amount = _to_int(item.get("amount"))
        paid_amount = _to_int(item.get("paid_amount"))
        required = max(0, amount - paid_amount)

        if required <= 0:
            await execute(
                """
                UPDATE loan_installments
                SET status='paid', paid_at=COALESCE(paid_at, ?), updated_at=?
                WHERE id=?
                """,
                (now_iso(), now_iso(), installment_id),
            )
            continue

        user = await get_user(user_id)
        balance = _to_int(user.get("balance") if user else 0)
        available = await get_available_balance(user_id)
        pay_amount = min(required, available)

        if pay_amount > 0:
            ok, msg, data = await pay_loan_amount(
                loan_id=loan_id,
                amount=pay_amount,
                tx_type="loan_installment",
                note=f"خصم تلقائي لقسط #{installment_id}",
                allow_partial=True,
            )

            results.append({
                "loan_id": loan_id,
                "installment_id": installment_id,
                "user_id": user_id,
                "required": required,
                "paid": pay_amount if ok else 0,
                "status": "paid_or_partial" if ok else "failed",
                "message": msg,
                "data": data,
            })

        remaining_required = max(0, required - pay_amount)

        if remaining_required > 0:
            await execute(
                """
                UPDATE loan_installments
                SET status=CASE WHEN paid_amount > 0 THEN 'partial' ELSE 'late' END,
                    updated_at=?
                WHERE id=?
                """,
                (now_iso(), installment_id),
            )

            await execute(
                """
                UPDATE loans
                SET status='late',
                    late_amount=late_amount + ?,
                    updated_at=?
                WHERE id=?
                """,
                (remaining_required, now_iso(), loan_id),
            )

            await add_loan_ledger(
                loan_id=loan_id,
                user_id=user_id,
                event_type="installment_due_failed",
                amount=remaining_required,
                note="تعثر/نقص في تسديد القسط التلقائي",
                meta={
                    "installment_id": installment_id,
                    "required": required,
                    "balance": balance,
                    "available": available,
                    "paid_now": pay_amount,
                },
            )

            results.append({
                "loan_id": loan_id,
                "installment_id": installment_id,
                "user_id": user_id,
                "required": required,
                "paid": pay_amount,
                "late": remaining_required,
                "status": "late",
            })

    return results


async def get_loans_need_reminder(hours_before: int = 24, limit: int = 100) -> list[dict]:
    target_until = (now_utc() + timedelta(hours=hours_before)).isoformat()

    return await fetch_all(
        """
        SELECT *
        FROM loans
        WHERE status IN ('active', 'late')
          AND next_due_at IS NOT NULL
          AND next_due_at <= ?
          AND (
              last_reminder_at IS NULL
              OR last_reminder_at = ''
              OR last_reminder_at < ?
          )
        ORDER BY next_due_at ASC
        LIMIT ?
        """,
        (target_until, now_iso(), limit),
    )


async def mark_loan_reminded(loan_id: int) -> None:
    await execute(
        """
        UPDATE loans
        SET last_reminder_at=?, updated_at=?
        WHERE id=?
        """,
        (now_iso(), now_iso(), loan_id),
    )


async def get_loan_ledger(loan_id: int, limit: int = 50) -> list[dict]:
    return await fetch_all(
        """
        SELECT *
        FROM loan_ledger
        WHERE loan_id=?
        ORDER BY id DESC
        LIMIT ?
        """,
        (loan_id, limit),
    )


# =========================================================
# KYC / توثيق الحساب
# =========================================================
async def get_latest_kyc_request(user_id: int) -> Optional[dict]:
    return await fetch_one(
        """
        SELECT *
        FROM kyc_requests
        WHERE user_id=?
        ORDER BY id DESC
        LIMIT 1
        """,
        (user_id,),
    )


async def get_user_kyc_status(user_id: int) -> str:
    user = await get_user(user_id)
    if user and user.get("kyc_status"):
        return _to_str(user.get("kyc_status"), "none")

    latest = await get_latest_kyc_request(user_id)
    if latest:
        return _to_str(latest.get("status"), "none")

    return "none"


async def is_user_verified(user_id: int) -> bool:
    user = await get_user(user_id)
    if not user:
        return False

    return _to_int(user.get("is_verified")) == 1 or user.get("kyc_status") == "approved"


async def create_kyc_request(
    user_id: int,
    full_name: str,
    phone: str,
    document_type: str,
    document_number: str,
    document_file_id: str,
    selfie_file_id: str,
) -> tuple[bool, str, Optional[int]]:
    if await get_setting_int("kyc_enabled", 1) != 1:
        return False, "التوثيق متوقف حالياً", None

    latest = await get_latest_kyc_request(user_id)
    if latest and latest.get("status") == "pending":
        return False, "لديك طلب توثيق قيد المراجعة", _to_int(latest.get("id"))

    request_id = await execute_return_id(
        """
        INSERT INTO kyc_requests (
            user_id, full_name, phone,
            document_type, document_number, document_file_id, selfie_file_id,
            doc_type, doc_number, doc_file_id, selfie_photo_id,
            status, created_at, updated_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?)
        """,
        (
            user_id,
            full_name,
            phone,
            document_type,
            document_number,
            document_file_id,
            selfie_file_id,
            document_type,
            document_number,
            document_file_id,
            selfie_file_id,
            now_iso(),
            now_iso(),
        ),
    )

    await execute(
        """
        UPDATE users
        SET kyc_status='pending',
            is_verified=0,
            updated_at=?
        WHERE user_id=? OR tg_id=?
        """,
        (now_iso(), user_id, user_id),
    )

    return True, "تم إرسال طلب التوثيق للمراجعة", request_id


async def get_pending_kyc_requests(limit: int = 50) -> list[dict]:
    return await fetch_all(
        """
        SELECT *
        FROM kyc_requests
        WHERE status='pending'
        ORDER BY id ASC
        LIMIT ?
        """,
        (limit,),
    )


async def get_kyc_request(request_id: int) -> Optional[dict]:
    return await fetch_one(
        "SELECT * FROM kyc_requests WHERE id=?",
        (request_id,),
    )


async def approve_kyc_request(
    request_id: int,
    admin_id: Optional[int] = None,
    note: str = "",
) -> tuple[bool, str]:
    req = await get_kyc_request(request_id)
    if not req:
        return False, "طلب التوثيق غير موجود"

    user_id = _to_int(req.get("user_id"))

    await execute(
        """
        UPDATE kyc_requests
        SET status='approved',
            admin_note=?,
            reviewed_by=?,
            reviewed_at=?,
            updated_at=?
        WHERE id=?
        """,
        (note, admin_id, now_iso(), now_iso(), request_id),
    )

    await execute(
        """
        UPDATE users
        SET is_verified=1,
            kyc_status='approved',
            verified_at=?,
            updated_at=?
        WHERE user_id=? OR tg_id=?
        """,
        (now_iso(), now_iso(), user_id, user_id),
    )

    return True, "تم قبول التوثيق"


async def reject_kyc_request(
    request_id: int,
    admin_id: Optional[int] = None,
    note: str = "",
    needs_resubmission: bool = False,
) -> tuple[bool, str]:
    req = await get_kyc_request(request_id)
    if not req:
        return False, "طلب التوثيق غير موجود"

    user_id = _to_int(req.get("user_id"))
    status = "needs_resubmission" if needs_resubmission else "rejected"

    await execute(
        """
        UPDATE kyc_requests
        SET status=?,
            admin_note=?,
            reviewed_by=?,
            reviewed_at=?,
            updated_at=?
        WHERE id=?
        """,
        (status, note, admin_id, now_iso(), now_iso(), request_id),
    )

    await execute(
        """
        UPDATE users
        SET is_verified=0,
            kyc_status=?,
            updated_at=?
        WHERE user_id=? OR tg_id=?
        """,
        (status, now_iso(), user_id, user_id),
    )

    return True, "تم تحديث حالة التوثيق"
# =========================================================
# الأدمن / إحصائيات عامة
# =========================================================
async def get_admin_stats() -> dict:
    users = await fetch_one("SELECT COUNT(*) AS c FROM users")
    balances = await fetch_one("""
        SELECT 
            COALESCE(SUM(balance), 0) AS total_balance,
            COALESCE(SUM(locked_balance), 0) AS total_locked
        FROM users
    """)
    pending_withdraws = await fetch_one("SELECT COUNT(*) AS c FROM withdraw_orders WHERE status='pending'")
    pending_payments = await fetch_one("SELECT COUNT(*) AS c FROM payment_orders WHERE status='pending'")
    active_loans = await fetch_one("SELECT COUNT(*) AS c FROM loans WHERE status IN ('active', 'late')")
    pending_loans = await fetch_one("SELECT COUNT(*) AS c FROM loans WHERE status='pending'")
    verified_users = await fetch_one("SELECT COUNT(*) AS c FROM users WHERE is_verified=1 OR kyc_status='approved'")
    pending_kyc = await fetch_one("SELECT COUNT(*) AS c FROM kyc_requests WHERE status='pending'")
    counters = await fetch_one("""
        SELECT 
            COUNT(*) AS active_counters,
            COALESCE(SUM(active_value), 0) AS counters_sum
        FROM counters
        WHERE active_value > 0
    """)

    return {
        "users_count": _to_int(users.get("c") if users else 0),
        "total_balances": _to_int(balances.get("total_balance") if balances else 0),
        "total_locked": _to_int(balances.get("total_locked") if balances else 0),
        "pending_withdraws": _to_int(pending_withdraws.get("c") if pending_withdraws else 0),
        "pending_payments": _to_int(pending_payments.get("c") if pending_payments else 0),
        "active_loans": _to_int(active_loans.get("c") if active_loans else 0),
        "pending_loans": _to_int(pending_loans.get("c") if pending_loans else 0),
        "verified_users": _to_int(verified_users.get("c") if verified_users else 0),
        "pending_kyc": _to_int(pending_kyc.get("c") if pending_kyc else 0),
        "active_counters": _to_int(counters.get("active_counters") if counters else 0),
        "counters_sum": _to_int(counters.get("counters_sum") if counters else 0),
    }


async def search_users(keyword: str, limit: int = 20) -> list[dict]:
    q = f"%{keyword}%"
    return await fetch_all(
        """
        SELECT *
        FROM users
        WHERE CAST(user_id AS TEXT) LIKE ?
           OR CAST(tg_id AS TEXT) LIKE ?
           OR username LIKE ?
           OR full_name LIKE ?
        ORDER BY id DESC
        LIMIT ?
        """,
        (q, q, q, q, limit),
    )


async def ban_user(user_id: int) -> None:
    await execute(
        "UPDATE users SET is_banned=1, updated_at=? WHERE user_id=? OR tg_id=?",
        (now_iso(), user_id, user_id),
    )


async def unban_user(user_id: int) -> None:
    await execute(
        "UPDATE users SET is_banned=0, updated_at=? WHERE user_id=? OR tg_id=?",
        (now_iso(), user_id, user_id),
    )


async def freeze_user(user_id: int) -> None:
    await execute(
        "UPDATE users SET is_frozen=1, updated_at=? WHERE user_id=? OR tg_id=?",
        (now_iso(), user_id, user_id),
    )


async def unfreeze_user(user_id: int) -> None:
    await execute(
        "UPDATE users SET is_frozen=0, updated_at=? WHERE user_id=? OR tg_id=?",
        (now_iso(), user_id, user_id),
    )


async def is_user_blocked(user_id: int) -> bool:
    user = await get_user(user_id)
    if not user:
        return False
    return _to_int(user.get("is_banned")) == 1 or _to_int(user.get("is_frozen")) == 1


async def add_admin_log(
    admin_id: int,
    action: str,
    target_user_id: Optional[int] = None,
    details: str = "",
) -> int:
    return await execute_return_id(
        """
        INSERT INTO admin_logs (admin_id, action, target_user_id, details, created_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        (admin_id, action, target_user_id, details, now_iso()),
    )


# =========================================================
# Force Join / الاشتراك الإجباري
# =========================================================
async def add_force_join_chat(
    title: str,
    username: Optional[str] = None,
    chat_id: Optional[str] = None,
    chat_type: str = "channel",
) -> int:
    return await execute_return_id(
        """
        INSERT INTO force_join_chats (
            title, username, chat_id, chat_type,
            is_enabled, created_at, updated_at
        )
        VALUES (?, ?, ?, ?, 1, ?, ?)
        """,
        (title, username, chat_id, chat_type, now_iso(), now_iso()),
    )


async def get_force_join_chats(only_enabled: bool = False) -> list[dict]:
    if only_enabled:
        return await fetch_all(
            """
            SELECT *
            FROM force_join_chats
            WHERE is_enabled=1
            ORDER BY id ASC
            """
        )

    return await fetch_all(
        """
        SELECT *
        FROM force_join_chats
        ORDER BY id ASC
        """
    )


async def get_force_join_chat(chat_id_: int) -> Optional[dict]:
    return await fetch_one(
        "SELECT * FROM force_join_chats WHERE id=?",
        (chat_id_,),
    )


async def set_force_join_chat_enabled(chat_id_: int, enabled: bool) -> None:
    await execute(
        """
        UPDATE force_join_chats
        SET is_enabled=?, updated_at=?
        WHERE id=?
        """,
        (1 if enabled else 0, now_iso(), chat_id_),
    )


async def delete_force_join_chat(chat_id_: int) -> None:
    await execute(
        "DELETE FROM force_join_chats WHERE id=?",
        (chat_id_,),
    )


async def is_force_join_enabled() -> bool:
    return await get_setting_int("force_join_enabled", 0) == 1


# =========================================================
# مكافحة الاحتيال
# =========================================================
async def add_fraud_flag(
    user_id: int,
    flag_type: str,
    score: int = 1,
    details: str = "",
    source_ref: Optional[str] = None,
) -> int:
    flag_id = await execute_return_id(
        """
        INSERT INTO fraud_flags (
            user_id, flag_type, score, details,
            source_ref, status, created_at, updated_at
        )
        VALUES (?, ?, ?, ?, ?, 'open', ?, ?)
        """,
        (
            user_id,
            flag_type,
            _to_int(score),
            details,
            source_ref,
            now_iso(),
            now_iso(),
        ),
    )

    await execute(
        """
        UPDATE users
        SET risk_score = COALESCE(risk_score, 0) + ?,
            fraud_flags_count = COALESCE(fraud_flags_count, 0) + 1,
            updated_at=?
        WHERE user_id=? OR tg_id=?
        """,
        (_to_int(score), now_iso(), user_id, user_id),
    )

    user = await get_user(user_id)
    risk = _to_int(user.get("risk_score") if user else 0)

    if risk >= 10:
        await freeze_user(user_id)

    return flag_id


async def get_user_fraud_flags(user_id: int, limit: int = 20) -> list[dict]:
    return await fetch_all(
        """
        SELECT *
        FROM fraud_flags
        WHERE user_id=?
        ORDER BY id DESC
        LIMIT ?
        """,
        (user_id, limit),
    )


async def resolve_fraud_flag(flag_id: int, note: str = "") -> None:
    await execute(
        """
        UPDATE fraud_flags
        SET status='resolved',
            details=CASE
                WHEN details IS NULL OR details=''
                THEN ?
                ELSE details || char(10) || ?
            END,
            updated_at=?
        WHERE id=?
        """,
        (note, note, now_iso(), flag_id),
    )


async def get_open_fraud_flags(limit: int = 50) -> list[dict]:
    return await fetch_all(
        """
        SELECT *
        FROM fraud_flags
        WHERE status='open'
        ORDER BY id DESC
        LIMIT ?
        """,
        (limit,),
    )
# =========================================================
# الألعاب
# =========================================================
async def can_play_game(user_id: int, game_type: str) -> tuple[bool, str, dict]:
    today = now_utc().date().isoformat()
    daily_limit = await get_setting_int("game_daily_limit", 10)

    row = await fetch_one(
        """
        SELECT *
        FROM game_daily_limits
        WHERE user_id=? AND game_type=? AND play_date=?
        """,
        (user_id, game_type, today),
    )

    plays = _to_int(row.get("plays_count") if row else 0)
    if plays >= daily_limit:
        return False, "وصلت للحد اليومي لهذه اللعبة", {
            "plays_count": plays,
            "daily_limit": daily_limit,
        }

    return True, "متاح اللعب", {
        "plays_count": plays,
        "daily_limit": daily_limit,
    }


async def record_game_play(
    user_id: int,
    game_type: str,
    stake: int,
    reward: int,
    result: str,
    meta: Optional[dict] = None,
) -> int:
    today = now_utc().date().isoformat()
    stake = _to_int(stake)
    reward = _to_int(reward)

    play_id = await execute_return_id(
        """
        INSERT INTO game_plays (
            user_id, game_type, stake, reward,
            result, meta_json, created_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            user_id,
            game_type,
            stake,
            reward,
            result,
            _json_dumps(meta or {}),
            now_iso(),
        ),
    )

    exists = await fetch_one(
        """
        SELECT *
        FROM game_daily_limits
        WHERE user_id=? AND game_type=? AND play_date=?
        """,
        (user_id, game_type, today),
    )

    if exists:
        await execute(
            """
            UPDATE game_daily_limits
            SET plays_count=plays_count + 1,
                points_spent=points_spent + ?,
                points_won=points_won + ?,
                updated_at=?
            WHERE user_id=? AND game_type=? AND play_date=?
            """,
            (stake, reward, now_iso(), user_id, game_type, today),
        )
    else:
        await execute(
            """
            INSERT INTO game_daily_limits (
                user_id, game_type, play_date,
                plays_count, points_spent, points_won, updated_at
            )
            VALUES (?, ?, ?, 1, ?, ?, ?)
            """,
            (user_id, game_type, today, stake, reward, now_iso()),
        )

    return play_id


async def get_user_game_plays(user_id: int, limit: int = 20) -> list[dict]:
    return await fetch_all(
        """
        SELECT *
        FROM game_plays
        WHERE user_id=?
        ORDER BY id DESC
        LIMIT ?
        """,
        (user_id, limit),
    )


async def get_game_daily_stats(user_id: int, game_type: str) -> dict:
    today = now_utc().date().isoformat()
    row = await fetch_one(
        """
        SELECT *
        FROM game_daily_limits
        WHERE user_id=? AND game_type=? AND play_date=?
        """,
        (user_id, game_type, today),
    )

    return {
        "plays_count": _to_int(row.get("plays_count") if row else 0),
        "points_spent": _to_int(row.get("points_spent") if row else 0),
        "points_won": _to_int(row.get("points_won") if row else 0),
    }


# =========================================================
# المتجر
# =========================================================
async def create_shop_order(
    user_id: int,
    item_type: str,
    item_name: str,
    price_points: int,
    note: str = "",
) -> tuple[bool, str, Optional[int]]:
    if await get_setting_int("shop_enabled", 1) != 1:
        return False, "المتجر متوقف حالياً", None

    price_points = _to_int(price_points)
    if price_points <= 0:
        return False, "سعر المنتج غير صحيح", None

    ok, msg, _ = await deduct_balance(
        user_id,
        price_points,
        tx_type="shop_purchase_hold",
        note=f"شراء من المتجر: {item_name}",
        ref_type="shop",
    )
    if not ok:
        return False, msg, None

    order_id = await execute_return_id(
        """
        INSERT INTO shop_orders (
            user_id, item_type, item_name, price_points,
            status, note, created_at, updated_at
        )
        VALUES (?, ?, ?, ?, 'pending', ?, ?, ?)
        """,
        (
            user_id,
            item_type,
            item_name,
            price_points,
            note,
            now_iso(),
            now_iso(),
        ),
    )

    return True, "تم إنشاء طلب المتجر بنجاح", order_id


async def get_shop_order(order_id: int) -> Optional[dict]:
    return await fetch_one(
        "SELECT * FROM shop_orders WHERE id=?",
        (order_id,),
    )


async def get_pending_shop_orders(limit: int = 50) -> list[dict]:
    return await fetch_all(
        """
        SELECT *
        FROM shop_orders
        WHERE status='pending'
        ORDER BY id ASC
        LIMIT ?
        """,
        (limit,),
    )


async def get_user_shop_orders(user_id: int, limit: int = 20) -> list[dict]:
    return await fetch_all(
        """
        SELECT *
        FROM shop_orders
        WHERE user_id=?
        ORDER BY id DESC
        LIMIT ?
        """,
        (user_id, limit),
    )


async def mark_shop_order_done(
    order_id: int,
    admin_id: Optional[int] = None,
    note: str = "",
) -> tuple[bool, str]:
    order = await get_shop_order(order_id)
    if not order:
        return False, "طلب المتجر غير موجود"

    if order.get("status") != "pending":
        return False, "الطلب غير قابل للتحديث"

    await execute(
        """
        UPDATE shop_orders
        SET status='done',
            admin_id=?,
            note=?,
            processed_at=?,
            updated_at=?
        WHERE id=?
        """,
        (admin_id, note, now_iso(), now_iso(), order_id),
    )

    return True, "تم إكمال طلب المتجر"


async def mark_shop_order_failed(
    order_id: int,
    admin_id: Optional[int] = None,
    note: str = "",
) -> tuple[bool, str]:
    order = await get_shop_order(order_id)
    if not order:
        return False, "طلب المتجر غير موجود"

    if order.get("status") != "pending":
        return False, "الطلب غير قابل للتحديث"

    user_id = _to_int(order.get("user_id"))
    price = _to_int(order.get("price_points"))

    await add_balance(
        user_id,
        price,
        tx_type="shop_refund",
        note=note or "استرجاع طلب متجر مرفوض",
        ref_type="shop",
        ref_id=order_id,
    )

    await execute(
        """
        UPDATE shop_orders
        SET status='failed',
            admin_id=?,
            note=?,
            processed_at=?,
            updated_at=?
        WHERE id=?
        """,
        (admin_id, note, now_iso(), now_iso(), order_id),
    )

    return True, "تم رفض الطلب وإرجاع النقاط"


# =========================================================
# دوال توافق مع ملفات قديمة / أسماء بديلة
# =========================================================
async def register_user(
    user_id: int,
    username: Optional[str] = None,
    full_name: Optional[str] = None,
    invited_by: Optional[int] = None,
) -> dict:
    return await ensure_user(user_id, username, full_name, invited_by)


async def track_user(
    user_id: int,
    username: Optional[str] = None,
    full_name: Optional[str] = None,
) -> dict:
    return await ensure_user(user_id, username, full_name)


async def get_balance(user_id: int) -> int:
    return await get_user_balance(user_id)


async def remove_balance(
    user_id: int,
    amount: int,
    tx_type: str = "manual_deduct",
    note: str = "",
) -> tuple[bool, str, int]:
    return await deduct_balance(user_id, amount, tx_type=tx_type, note=note)


async def hold_balance(user_id: int, amount: int) -> tuple[bool, str]:
    amount = abs(_to_int(amount))
    available = await get_available_balance(user_id)
    if available < amount:
        return False, "الرصيد المتاح غير كافٍ"

    locked = await get_locked_balance(user_id)
    await set_locked_balance(user_id, locked + amount)
    return True, "تم حجز الرصيد"


async def release_locked_balance(user_id: int, amount: int) -> None:
    locked = await get_locked_balance(user_id)
    await set_locked_balance(user_id, max(0, locked - abs(_to_int(amount))))


async def get_counter(user_id: int) -> dict:
    return await get_user_counter(user_id)


async def buy_counter(user_id: int, target_value: int) -> tuple[bool, str, dict]:
    return await buy_or_upgrade_counter(user_id, target_value)


async def upgrade_counter(user_id: int, target_value: int) -> tuple[bool, str, dict]:
    return await buy_or_upgrade_counter(user_id, target_value)
# =========================================================
# تقارير إضافية
# =========================================================
async def get_recent_users(limit: int = 20) -> list[dict]:
    return await fetch_all(
        """
        SELECT *
        FROM users
        ORDER BY id DESC
        LIMIT ?
        """,
        (limit,),
    )


async def get_top_balances(limit: int = 20) -> list[dict]:
    return await fetch_all(
        """
        SELECT *
        FROM users
        ORDER BY balance DESC
        LIMIT ?
        """,
        (limit,),
    )


async def get_top_counters(limit: int = 20) -> list[dict]:
    return await fetch_all(
        """
        SELECT c.*, u.username, u.full_name
        FROM counters c
        LEFT JOIN users u ON u.user_id = c.user_id OR u.tg_id = c.user_id
        WHERE c.active_value > 0
        ORDER BY c.active_value DESC
        LIMIT ?
        """,
        (limit,),
    )


async def get_user_full_profile(user_id: int) -> dict:
    user = await get_user(user_id) or {}
    counter = await get_user_counter(user_id)
    kyc_status = await get_user_kyc_status(user_id)
    referral_stats = await get_referral_stats(user_id)
    active_loan = await get_active_loan(user_id)
    available = await get_available_balance(user_id)

    return {
        "user": user,
        "counter": counter,
        "kyc_status": kyc_status,
        "referral_stats": referral_stats,
        "active_loan": active_loan,
        "available_balance": available,
    }


# =========================================================
# أسماء توافق إضافية
# =========================================================
async def create_withdraw_request(
    user_id: int,
    points: int,
    method: str,
    wallet_info: str,
) -> tuple[bool, str, Optional[int]]:
    return await create_withdraw_order(user_id, points, method, wallet_info)


async def approve_withdraw(
    order_id: int,
    admin_id: Optional[int] = None,
    note: str = "",
) -> tuple[bool, str]:
    return await mark_withdraw_paid(order_id, admin_id, note)


async def reject_withdraw(
    order_id: int,
    admin_id: Optional[int] = None,
    note: str = "",
) -> tuple[bool, str]:
    return await mark_withdraw_failed(order_id, admin_id, note)


async def approve_payment_order(
    order_id: int,
    admin_id: Optional[int] = None,
    note: str = "",
) -> tuple[bool, str]:
    return await mark_payment_order_paid(order_id, admin_id, note)


async def reject_payment_order(
    order_id: int,
    admin_id: Optional[int] = None,
    note: str = "",
) -> tuple[bool, str]:
    return await mark_payment_order_failed(order_id, admin_id, note)


async def approve_shop_order(
    order_id: int,
    admin_id: Optional[int] = None,
    note: str = "",
) -> tuple[bool, str]:
    return await mark_shop_order_done(order_id, admin_id, note)


async def reject_shop_order(
    order_id: int,
    admin_id: Optional[int] = None,
    note: str = "",
) -> tuple[bool, str]:
    return await mark_shop_order_failed(order_id, admin_id, note)


async def get_user_transactions(user_id: int, limit: int = 20) -> list[dict]:
    return await get_wallet_transactions(user_id, limit)


async def get_transactions(user_id: int, limit: int = 20) -> list[dict]:
    return await get_wallet_transactions(user_id, limit)


async def log_wallet_transaction(
    user_id: int,
    amount: int,
    tx_type: str,
    note: str = "",
    ref_type: Optional[str] = None,
    ref_id: Optional[int] = None,
) -> int:
    return await add_wallet_transaction(
        user_id=user_id,
        amount=amount,
        tx_type=tx_type,
        note=note,
        ref_type=ref_type,
        ref_id=ref_id,
    )


async def get_pending_payments(limit: int = 50) -> list[dict]:
    return await get_pending_payment_orders(limit)


async def get_pending_withdraws(limit: int = 50) -> list[dict]:
    return await get_pending_withdraw_orders(limit)


async def get_pending_loans(limit: int = 50) -> list[dict]:
    return await get_pending_loan_requests(limit)


async def get_pending_kyc(limit: int = 50) -> list[dict]:
    return await get_pending_kyc_requests(limit)


async def close_loan(
    loan_id: int,
) -> tuple[bool, str]:
    return await close_loan_fully(loan_id)


async def repay_loan(
    loan_id: int,
    amount: int,
) -> tuple[bool, str, dict]:
    return await pay_loan_amount(loan_id, amount, tx_type="loan_manual_payment")


async def pay_loan_installment(
    loan_id: int,
    amount: int,
) -> tuple[bool, str, dict]:
    return await pay_loan_amount(loan_id, amount, tx_type="loan_installment")


# =========================================================
# فحص صحة القاعدة
# =========================================================
async def db_health_check() -> dict:
    tables = [
        "users",
        "settings",
        "counters",
        "wallet_transactions",
        "transfers",
        "withdraw_orders",
        "payment_orders",
        "referrals",
        "daily_gifts",
        "invest_log",
        "loans",
        "loan_installments",
        "loan_ledger",
        "kyc_requests",
        "force_join_chats",
        "fraud_flags",
        "admin_logs",
        "shop_orders",
        "game_plays",
        "game_daily_limits",
    ]

    result: dict[str, Any] = {
        "ok": True,
        "tables": {},
        "checked_at": now_iso(),
    }

    async with get_db() as db:
        for table in tables:
            exists = await _table_exists(db, table)
            result["tables"][table] = exists
            if not exists:
                result["ok"] = False

    return result


# =========================================================
# تشغيل مباشر للاختبار فقط
# =========================================================
# =========================================================
# Aliases إضافية للقروض / توافق loans.py
# =========================================================
async def get_due_reminders(hours_before: int = 24, limit: int = 100) -> list[dict]:
    return await get_loans_need_reminder(hours_before=hours_before, limit=limit)


async def process_due_loans(limit: int = 100) -> list[dict]:
    return await process_due_loan_installments(limit=limit)


async def process_due_reminders(hours_before: int = 24, limit: int = 100) -> list[dict]:
    reminders = await get_due_reminders(hours_before=hours_before, limit=limit)
    for loan in reminders:
        await mark_loan_reminded(_to_int(loan.get("id")))
    return reminders
async def get_loan_by_id(loan_id: int) -> Optional[dict]:
    return await get_loan(loan_id)


async def get_user_active_loan(user_id: int) -> Optional[dict]:
    return await get_active_loan(user_id)


async def get_due_loans(limit: int = 100) -> list[dict]:
    return await get_due_loan_installments(limit=limit)
# =========================================================
# Aliases إضافية للقروض / توافق loans.py
# =========================================================

async def get_due_reminders(hours_before: int = 24, limit: int = 100) -> list[dict]:
    return await get_loans_need_reminder(hours_before=hours_before, limit=limit)


async def process_due_loans(limit: int = 100) -> list[dict]:
    return await process_due_loan_installments(limit=limit)


async def process_due_reminders(hours_before: int = 24, limit: int = 100) -> list[dict]:
    reminders = await get_due_reminders(hours_before=hours_before, limit=limit)
    for loan in reminders:
        await mark_loan_reminded(_to_int(loan.get("id")))
    return reminders


async def get_loan_by_id(loan_id: int) -> Optional[dict]:
    return await get_loan(loan_id)


async def get_user_active_loan(user_id: int) -> Optional[dict]:
    return await get_active_loan(user_id)


async def get_due_loans(limit: int = 100) -> list[dict]:
    return await get_due_loan_installments(limit=limit)


async def get_loan_with_user(loan_id: int) -> Optional[dict]:
    return await fetch_one(
        """
        SELECT 
            l.*,
            u.username,
            u.full_name,
            u.balance,
            u.locked_balance,
            u.kyc_status,
            u.is_verified
        FROM loans l
        LEFT JOIN users u 
            ON u.user_id = l.user_id OR u.tg_id = l.user_id
        WHERE l.id=?
        """,
        (loan_id,),
    )
async def process_due_loans_system(limit: int = 100) -> list[dict]:
    return await process_due_loan_installments(limit=limit)
# =========================================================
# توافق إضافي مع profile / withdraw / transfer / buy_points / kyc
# =========================================================

async def get_investments_summary(user_id: int) -> dict:
    counter = await get_user_counter(user_id)
    active_value = _to_int(counter.get("active_value"))
    price = await calculate_counter_price_db(active_value)
    logs = await get_invest_log(user_id, limit=10)

    return {
        "active_value": active_value,
        "counter_value": active_value,
        "daily_profit": active_value,
        "monthly_profit": active_value * 30,
        "price": price,
        "total_invested": price,
        "logs": logs,
    }


async def get_pending_withdrawal(user_id: int) -> Optional[dict]:
    return await fetch_one(
        """
        SELECT *
        FROM withdraw_orders
        WHERE user_id=? AND status='pending'
        ORDER BY id DESC
        LIMIT 1
        """,
        (user_id,),
    )


async def create_transfer(
    sender_id: int,
    target_id: int,
    amount: int,
    note: str = "",
) -> tuple[bool, str, dict]:
    return await transfer_points(sender_id, target_id, amount, note)


async def is_duplicate_payment_proof(proof_file_id: str) -> bool:
    if not proof_file_id:
        return False

    row = await fetch_one(
        """
        SELECT id
        FROM payment_orders
        WHERE proof_file_id=?
        LIMIT 1
        """,
        (proof_file_id,),
    )
    return row is not None


async def get_kyc_request_by_id(request_id: int) -> Optional[dict]:
    return await get_kyc_request(request_id)


# =========================================================
# تعديل توافق Auto-Pilot للقروض
# =========================================================
async def get_due_reminders(
    days_before: int = 1,
    hours_before: Optional[int] = None,
    limit: int = 100,
) -> list[dict]:
    hours = hours_before if hours_before is not None else days_before * 24
    return await get_loans_need_reminder(hours_before=hours, limit=limit)


async def process_due_loans_system(limit: int = 100) -> list[dict]:
    return await process_due_loan_installments(limit=limit)


async def get_loan_with_user(loan_id: int) -> Optional[dict]:
    return await fetch_one(
        """
        SELECT 
            l.*,
            u.username,
            u.full_name,
            u.balance,
            u.locked_balance,
            u.kyc_status,
            u.is_verified
        FROM loans l
        LEFT JOIN users u 
            ON u.user_id = l.user_id OR u.tg_id = l.user_id
        WHERE l.id=?
        """,
        (loan_id,),
    )
async def get_referrals_count(user_id: int) -> int:
    return await get_referral_count(user_id)



async def user_exists(user_id: int) -> bool:
    return await get_user(user_id) is not None


async def set_payment_proof_file(order_id: int, proof_file_id: str) -> tuple[bool, str]:
    order = await get_payment_order(order_id)
    if not order:
        return False, "طلب الدفع غير موجود"

    await execute(
        """
        UPDATE payment_orders
        SET proof_file_id=?, updated_at=?
        WHERE id=?
        """,
        (proof_file_id, now_iso(), order_id),
    )
    
    return True, "تم حفظ إثبات الدفع"
if __name__ == "__main__":
    import asyncio

    async def _main() -> None:
        await init_db()
        health = await db_health_check()
        print("DB HEALTH:", health)

    asyncio.run(_main())

# =========================================================
# PATCH FINAL COMPATIBILITY - Tadhamon
# هذا البلوك آخر الملف، وآخر تعريف هو المعتمد
# =========================================================

async def create_loan_request(user_id: int, months: int, request_message_id: Optional[int] = None, **kwargs: Any):
    if await get_setting_int("loans_enabled", 1) != 1:
        return False, "نظام القروض متوقف حالياً", None

    active = await get_active_loan(user_id)
    if active:
        return False, "لديك قرض مفتوح أو طلب قيد المراجعة", None

    counter_value = await get_active_counter_value(user_id)
    min_counter = await get_setting_int("loan_min_counter", DEFAULT_LOAN_MIN_COUNTER)
    if counter_value < min_counter:
        return False, f"القروض متاحة من عداد {min_counter:,} فما فوق", None

    loan_factor = await get_setting_int("loan_factor", DEFAULT_LOAN_FACTOR)
    offer = calculate_loan_offer(counter_value, months, loan_factor)
    now = now_iso()

    loan_id = await execute_return_id(
        """
        INSERT INTO loans (
            user_id, counter_value, principal, amount,
            plan_months, months, interest_rate,
            total_repay, monthly_installment,
            status, requested_at, remaining_amount,
            request_message_id, created_at, updated_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?, ?, ?, ?)
        """,
        (
            user_id,
            offer["counter_value"],
            offer["principal"],
            offer["principal"],
            offer["plan_months"],
            offer["plan_months"],
            offer["interest_rate"],
            offer["total_repay"],
            offer["monthly_installment"],
            now,
            offer["total_repay"],
            request_message_id,
            now,
            now,
        ),
    )

    await add_loan_ledger(
        loan_id=loan_id,
        user_id=user_id,
        event_type="request_created",
        amount=offer["principal"],
        note="تم إنشاء طلب قرض",
        meta=offer,
    )

    return True, "تم إنشاء طلب القرض بنجاح وهو بانتظار موافقة الإدارة", loan_id


async def claim_daily_gift(user_id: int, amount: Optional[int] = None, **kwargs: Any):
    can_claim, msg = await can_claim_daily_gift(user_id, 24)
    row = await get_daily_gift(user_id)

    if not can_claim:
        return False, msg, _to_int(row.get("streak_days") if row else 0)

    gift_points = _to_int(amount, 0)
    if gift_points <= 0:
        gift_points = await get_setting_int("daily_gift_points", DAILY_GIFT_DEFAULT_POINTS)

    old_streak = _to_int(row.get("streak_days") if row else 0)
    new_streak = old_streak + 1

    await add_balance(
        user_id,
        gift_points,
        tx_type="daily_gift",
        note="استلام الهدية اليومية",
        ref_type="daily_gift",
    )

    exists = await get_daily_gift(user_id)
    if exists:
        await execute(
            "UPDATE daily_gifts SET last_claim_at=?, streak_days=?, updated_at=? WHERE user_id=?",
            (now_iso(), new_streak, now_iso(), user_id),
        )
    else:
        await execute(
            "INSERT INTO daily_gifts (user_id, last_claim_at, streak_days, updated_at) VALUES (?, ?, ?, ?)",
            (user_id, now_iso(), new_streak, now_iso()),
        )

    return True, f"تم استلام {gift_points:,} نقطة بنجاح", new_streak


async def create_withdraw_order(user_id: int, amount: int = 0, method: str = "", wallet_info: str = "", **kwargs: Any):
    amount = _to_int(kwargs.get("points", amount))
    method = method or kwargs.get("withdraw_method", "") or kwargs.get("provider", "")
    wallet_info = wallet_info or kwargs.get("wallet", "") or kwargs.get("wallet_address", "") or kwargs.get("account", "")

    if await get_setting_int("withdraw_enabled", 1) != 1:
        return False, "السحب متوقف حالياً", None

    min_points = await get_setting_int("withdraw_min_points", DEFAULT_WITHDRAW_MIN_POINTS)
    if amount < min_points:
        return False, f"الحد الأدنى للسحب هو {min_points:,} نقطة", None

    if await user_has_active_loan_block(user_id):
        return False, "لا يمكن السحب أثناء وجود قرض نشط أو طلب قرض قيد المراجعة", None

    if await user_has_pending_withdraw(user_id):
        return False, "لديك طلب سحب قيد المراجعة", None

    ok, msg, _ = await deduct_balance(
        user_id,
        amount,
        tx_type="withdraw_hold",
        note="حجز مبلغ طلب السحب",
        ref_type="withdraw",
    )
    if not ok:
        return False, msg, None

    locked = await get_locked_balance(user_id)
    await set_locked_balance(user_id, locked + amount)

    order_id = await execute_return_id(
        """
        INSERT INTO withdraw_orders (
            user_id, amount, points, method, wallet_info,
            status, created_at, updated_at
        )
        VALUES (?, ?, ?, ?, ?, 'pending', ?, ?)
        """,
        (user_id, amount, amount, method, wallet_info, now_iso(), now_iso()),
    )

    return True, "تم إنشاء طلب السحب بنجاح", order_id


async def create_withdraw_request(user_id: int, points: int = 0, method: str = "", wallet_info: str = "", **kwargs: Any):
    return await create_withdraw_order(user_id=user_id, amount=points, method=method, wallet_info=wallet_info, **kwargs)


async def create_payment_order(user_id: int, points: int = 0, method: str = "", amount_iqd: int = 0, amount_usd: float = 0.0, provider: Optional[str] = None, external_id: Optional[str] = None, proof_file_id: Optional[str] = None, **kwargs: Any) -> int:
    points = _to_int(kwargs.get("points", points))
    amount_iqd = _to_int(kwargs.get("amount_iqd", amount_iqd))
    amount_usd = _to_float(kwargs.get("amount_usd", amount_usd))
    method = method or kwargs.get("method", "") or kwargs.get("payment_method", "")
    provider = provider or kwargs.get("provider", method)

    if amount_iqd <= 0 and amount_usd > 0:
        amount_iqd = int(amount_usd * IQD_PER_USD)

    return await execute_return_id(
        """
        INSERT INTO payment_orders (
            user_id, provider, method,
            amount, amount_iqd, amount_usd, points,
            external_id, proof_file_id,
            status, created_at, updated_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?)
        """,
        (
            user_id, provider, method,
            amount_iqd, amount_iqd, amount_usd, points,
            external_id, proof_file_id,
            now_iso(), now_iso(),
        ),
    )


# =========================================================
# PATCH FIX INSTALLMENTS + PAYMENT/KYC/TRANSFER COMPAT
# =========================================================

async def create_loan_installments(loan_id: int) -> None:
    loan = await get_loan(loan_id)
    if not loan:
        return

    months = _to_int(loan.get("plan_months") or loan.get("months"), 1)
    amount = _to_int(loan.get("monthly_installment"))
    total_repay = _to_int(loan.get("total_repay"))

    if months <= 0:
        months = 1
    if amount <= 0:
        amount = int(total_repay / months) if months else total_repay

    old = await fetch_one("SELECT id FROM loan_installments WHERE loan_id=? LIMIT 1", loan_id)
    if old:
        return

    for i in range(1, months + 1):
        due_at = add_days_iso(30 * i)
        installment_amount = amount
        if i == months:
            installment_amount = max(0, total_repay - (amount * (months - 1)))

        await execute(
            """
            INSERT INTO loan_installments (
                loan_id, installment_no, due_at,
                amount, paid_amount, status,
                created_at, updated_at
            )
            VALUES (?, ?, ?, ?, 0, 'pending', ?, ?)
            """,
            loan_id, i, due_at, installment_amount, now_iso(), now_iso()
        )


async def reject_loan_request(loan_id: int, admin_id: Optional[int] = None, note: str = "", **kwargs: Any):
    loan = await get_loan(loan_id)
    if not loan:
        return False, "طلب القرض غير موجود"

    if loan.get("status") not in ("pending", "active", "late"):
        return False, "طلب القرض غير قابل للرفض"

    await execute(
        """
        UPDATE loans
        SET status='rejected',
            rejected_at=?,
            admin_id=?,
            admin_note=?,
            updated_at=?
        WHERE id=?
        """,
        now_iso(), admin_id, note, now_iso(), loan_id
    )

    await add_loan_ledger(
        loan_id=loan_id,
        user_id=_to_int(loan.get("user_id")),
        event_type="rejected",
        amount=0,
        note=note or "تم رفض طلب القرض",
    )

    return True, "تم رفض طلب القرض"


async def create_transfer(sender_id: int, target_id: int, amount: int, note: str = "", **kwargs: Any):
    return await transfer_points(sender_id, target_id, amount, note)


async def create_kyc_request(user_id: int, full_name: str = "", phone: str = "", document_type: str = "", document_number: str = "", document_file_id: str = "", selfie_file_id: str = "", **kwargs: Any):
    full_name = full_name or kwargs.get("name", "") or kwargs.get("fullname", "")
    phone = phone or kwargs.get("phone_number", "")
    document_type = document_type or kwargs.get("doc_type", "")
    document_number = document_number or kwargs.get("doc_number", "")
    document_file_id = document_file_id or kwargs.get("doc_file_id", "")
    selfie_file_id = selfie_file_id or kwargs.get("selfie_photo_id", "")

    latest = await get_latest_kyc_request(user_id)
    if latest and latest.get("status") == "pending":
        return False, "لديك طلب توثيق قيد المراجعة", _to_int(latest.get("id"))

    request_id = await execute_return_id(
        """
        INSERT INTO kyc_requests (
            user_id, full_name, phone,
            document_type, document_number, document_file_id, selfie_file_id,
            doc_type, doc_number, doc_file_id, selfie_photo_id,
            status, created_at, updated_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?)
        """,
        user_id, full_name, phone,
        document_type, document_number, document_file_id, selfie_file_id,
        document_type, document_number, document_file_id, selfie_file_id,
        now_iso(), now_iso()
    )

    await execute(
        "UPDATE users SET kyc_status='pending', is_verified=0, updated_at=? WHERE user_id=? OR tg_id=?",
        now_iso(), user_id, user_id
    )

    return True, "تم إرسال طلب التوثيق للمراجعة", request_id


async def set_payment_proof_file(order_id: int, proof_file_id: str, **kwargs: Any):
    order = await get_payment_order(order_id)
    if not order:
        return False, "طلب الدفع غير موجود"

    await execute(
        "UPDATE payment_orders SET proof_file_id=?, updated_at=? WHERE id=?",
        proof_file_id, now_iso(), order_id
    )
    return True, "تم حفظ إثبات الدفع"

# =========================================================
# PATCH: توافق قبول/رفض شراء النقاط + التوثيق من الأدمن
# =========================================================

async def mark_payment_order_paid(order_id: int, admin_id: Optional[int] = None, note: str = "", raw_callback: Optional[str] = None, **kwargs: Any):
    order = await get_payment_order(order_id)
    if not order:
        return False

    if order.get("status") != "pending":
        return False

    user_id = _to_int(order.get("user_id"))
    points = _to_int(order.get("points"))

    await add_balance(
        user_id,
        points,
        tx_type="payment_credit",
        note=note or raw_callback or f"قبول شراء نقاط #{order_id}",
        ref_type="payment",
        ref_id=order_id,
    )

    await execute(
        """
        UPDATE payment_orders
        SET status='paid',
            admin_id=?,
            note=?,
            raw_callback=?,
            processed_at=?,
            updated_at=?
        WHERE id=?
        """,
        admin_id,
        note or raw_callback or "",
        raw_callback or "",
        now_iso(),
        now_iso(),
        order_id,
    )

    return True


async def mark_payment_order_failed(order_id: int, admin_id: Optional[int] = None, note: str = "", raw_callback: Optional[str] = None, **kwargs: Any):
    order = await get_payment_order(order_id)
    if not order:
        return False

    if order.get("status") != "pending":
        return False

    await execute(
        """
        UPDATE payment_orders
        SET status='failed',
            admin_id=?,
            note=?,
            raw_callback=?,
            processed_at=?,
            updated_at=?
        WHERE id=?
        """,
        admin_id,
        note or raw_callback or "",
        raw_callback or "",
        now_iso(),
        now_iso(),
        order_id,
    )

    return True


async def approve_kyc_request(request_id: int, admin_id: Optional[int] = None, note: str = "", **kwargs: Any):
    req = await get_kyc_request(request_id)
    if not req:
        return False, "طلب التوثيق غير موجود"

    user_id = _to_int(req.get("user_id"))

    await execute(
        """
        UPDATE kyc_requests
        SET status='approved',
            admin_note=?,
            reviewed_by=?,
            reviewed_at=?,
            updated_at=?
        WHERE id=?
        """,
        note,
        admin_id,
        now_iso(),
        now_iso(),
        request_id,
    )

    await execute(
        """
        UPDATE users
        SET is_verified=1,
            kyc_status='approved',
            verified_at=?,
            updated_at=?
        WHERE user_id=? OR tg_id=?
        """,
        now_iso(),
        now_iso(),
        user_id,
        user_id,
    )

    return True, "تم قبول التوثيق"


async def reject_kyc_request(request_id: int, admin_id: Optional[int] = None, note: str = "", needs_resubmission: bool = False, **kwargs: Any):
    req = await get_kyc_request(request_id)
    if not req:
        return False, "طلب التوثيق غير موجود"

    user_id = _to_int(req.get("user_id"))
    status = "needs_resubmission" if needs_resubmission else "rejected"

    await execute(
        """
        UPDATE kyc_requests
        SET status=?,
            admin_note=?,
            reviewed_by=?,
            reviewed_at=?,
            updated_at=?
        WHERE id=?
        """,
        status,
        note,
        admin_id,
        now_iso(),
        now_iso(),
        request_id,
    )

    await execute(
        """
        UPDATE users
        SET is_verified=0,
            kyc_status=?,
            updated_at=?
        WHERE user_id=? OR tg_id=?
        """,
        status,
        now_iso(),
        user_id,
        user_id,
    )

    return True, "تم تحديث حالة التوثيق"

# =========================================================
# PATCH: منع السحب والتحويل بدون توثيق
# =========================================================

_old_create_withdraw_order = create_withdraw_order
async def create_withdraw_order(user_id: int, amount: int = 0, method: str = "", wallet_info: str = "", **kwargs: Any):
    if not await is_user_verified(user_id):
        return False, "يجب توثيق حسابك أولاً قبل السحب.", None
    return await _old_create_withdraw_order(user_id=user_id, amount=amount, method=method, wallet_info=wallet_info, **kwargs)


_old_transfer_points = transfer_points
async def transfer_points(sender_id: int, target_id: int, amount: int, note: str = ""):
    if not await is_user_verified(sender_id):
        return False, "يجب توثيق حسابك أولاً قبل تحويل النقاط.", {}
    return await _old_transfer_points(sender_id, target_id, amount, note)

# =========================================================
# PATCH: السحب مسموح مع القرض النشط، ويتوقف فقط عند وجود قسط متأخر
# =========================================================

async def user_has_overdue_loan_installment(user_id: int) -> tuple[bool, str]:
    now = now_iso()

    loan = await fetch_one(
        """
        SELECT *
        FROM loans
        WHERE user_id=?
          AND status IN ('active', 'late')
        ORDER BY id DESC
        LIMIT 1
        """,
        user_id,
    )

    if not loan:
        return False, ""

    late_amount = _to_int(loan.get("late_amount"))
    if late_amount > 0 or str(loan.get("status")) == "late":
        return True, f"عليك قسط متأخر بقيمة {late_amount:,} نقطة. يجب تسديده قبل السحب."

    inst = await fetch_one(
        """
        SELECT *
        FROM loan_installments
        WHERE loan_id=?
          AND status IN ('pending', 'partial', 'late')
          AND due_at <= ?
        ORDER BY due_at ASC
        LIMIT 1
        """,
        _to_int(loan.get("id")),
        now,
    )

    if inst:
        amount = _to_int(inst.get("amount"))
        paid = _to_int(inst.get("paid_amount"))
        remain = max(0, amount - paid)
        return True, f"عليك قسط شهري مستحق بقيمة {remain:,} نقطة. سدده حتى يتفعل السحب."

    return False, ""


async def create_withdraw_order(
    user_id: int,
    amount: int = 0,
    method: str = "",
    wallet_info: str = "",
    **kwargs: Any,
) -> tuple[bool, str, Optional[int]]:
    amount = _to_int(amount)

    if not await is_user_verified(user_id):
        return False, "يجب توثيق حسابك أولاً قبل السحب.", None

    if await get_setting_int("withdraw_enabled", 1) != 1:
        return False, "السحب متوقف حالياً", None

    min_points = await get_setting_int("withdraw_min_points", DEFAULT_WITHDRAW_MIN_POINTS)
    if amount < min_points:
        return False, f"الحد الأدنى للسحب هو {min_points:,} نقطة", None

    blocked, reason = await user_has_overdue_loan_installment(user_id)
    if blocked:
        return False, reason, None

    if await user_has_pending_withdraw(user_id):
        return False, "لديك طلب سحب قيد المراجعة", None

    available = await get_available_balance(user_id)
    if available < amount:
        return False, "الرصيد المتاح غير كافٍ", None

    ok, msg = await hold_balance(user_id, amount)
    if not ok:
        return False, msg, None

    order_id = await execute_return_id(
        """
        INSERT INTO withdraw_orders (
            user_id, amount, points, method, wallet_info,
            status, created_at, updated_at
        )
        VALUES (?, ?, ?, ?, ?, 'pending', ?, ?)
        """,
        user_id,
        amount,
        amount,
        method,
        wallet_info,
        now_iso(),
        now_iso(),
    )

    await add_wallet_transaction(
        user_id=user_id,
        amount=-amount,
        tx_type="withdraw_hold",
        ref_type="withdraw",
        ref_id=order_id,
        note="حجز مبلغ طلب السحب",
    )

    return True, "تم إنشاء طلب السحب بنجاح", order_id

# =========================================================
# PATCH: توافق إطفاء القرض + كشف أقساط القروض
# =========================================================

_old_close_loan_fully_final = close_loan_fully
async def close_loan_fully(*args, **kwargs):
    # يدعم close_loan_fully(loan_id) و close_loan_fully(user_id, loan_id)
    if len(args) == 1:
        loan_id = _to_int(args[0])
        user_id = None
    elif len(args) >= 2:
        user_id = _to_int(args[0])
        loan_id = _to_int(args[1])
    else:
        loan_id = _to_int(kwargs.get("loan_id"))
        user_id = _to_int(kwargs.get("user_id")) if kwargs.get("user_id") else None

    loan = await get_loan(loan_id)
    if not loan:
        return False, "القرض غير موجود"

    if user_id and _to_int(loan.get("user_id")) != user_id:
        return False, "هذا القرض لا يخص هذا المستخدم"

    return await _old_close_loan_fully_final(loan_id)


async def get_loan_payment_summary(loan_id: int) -> dict:
    loan = await get_loan(loan_id)
    if not loan:
        return {}

    row = await fetch_one(
        """
        SELECT
            COUNT(*) AS total_months,
            SUM(CASE WHEN status='paid' THEN 1 ELSE 0 END) AS paid_months,
            SUM(CASE WHEN status IN ('pending','partial','late') THEN 1 ELSE 0 END) AS remaining_months,
            COALESCE(SUM(amount), 0) AS total_installments,
            COALESCE(SUM(paid_amount), 0) AS paid_installments
        FROM loan_installments
        WHERE loan_id=?
        """,
        loan_id,
    ) or {}

    total_repay = _to_int(loan.get("total_repay"))
    paid_amount = _to_int(loan.get("paid_amount"))
    remaining_amount = _to_int(loan.get("remaining_amount"))

    return {
        "loan": loan,
        "total_months": _to_int(row.get("total_months")),
        "paid_months": _to_int(row.get("paid_months")),
        "remaining_months": _to_int(row.get("remaining_months")),
        "total_repay": total_repay,
        "paid_amount": paid_amount,
        "remaining_amount": remaining_amount,
        "late_amount": _to_int(loan.get("late_amount")),
        "monthly_installment": _to_int(loan.get("monthly_installment")),
        "status": loan.get("status"),
        "next_due_at": loan.get("next_due_at"),
    }


async def get_users_with_loans(limit: int = 50) -> list[dict]:
    return await fetch_all(
        """
        SELECT
            l.*,
            u.full_name,
            u.username,
            u.balance,
            u.kyc_status,
            (
                SELECT COUNT(*)
                FROM loan_installments li
                WHERE li.loan_id = l.id AND li.status='paid'
            ) AS paid_months,
            (
                SELECT COUNT(*)
                FROM loan_installments li
                WHERE li.loan_id = l.id
            ) AS total_months
        FROM loans l
        LEFT JOIN users u ON u.user_id = l.user_id OR u.tg_id = l.user_id
        WHERE l.status IN ('pending','active','late')
        ORDER BY l.id DESC
        LIMIT ?
        """,
        limit,
    )

# =========================================================
# PATCH: القرض حسب مجموع العدادات + مبلغ يختاره المستخدم
# =========================================================

async def get_user_total_counters_value(user_id: int) -> int:
    total = 0

    row = await fetch_one(
        "SELECT COALESCE(SUM(active_value), 0) AS total FROM counters WHERE user_id=?",
        user_id,
    )
    total += _to_int(row.get("total") if row else 0)

    # توافق لو مستقبلاً صار جدول عدادات متعددة
    for table in ("user_counters", "investment_positions", "investments"):
        exists = await fetch_one(
            "SELECT name FROM sqlite_master WHERE type='table' AND name=?",
            table,
        )
        if not exists:
            continue

        try:
            row2 = await fetch_one(
                f"""
                SELECT COALESCE(SUM(active_value), SUM(counter_value), SUM(value), 0) AS total
                FROM {table}
                WHERE user_id=?
                """,
                user_id,
            )
            total += _to_int(row2.get("total") if row2 else 0)
        except Exception:
            pass

    return max(0, total)


async def get_user_max_loan_amount(user_id: int) -> int:
    total_counters = await get_user_total_counters_value(user_id)
    loan_factor = await get_setting_int("loan_factor", DEFAULT_LOAN_FACTOR)
    return total_counters * loan_factor


async def create_loan_request(
    user_id: int,
    months: int,
    request_message_id: Optional[int] = None,
    requested_amount: Optional[int] = None,
    amount: Optional[int] = None,
    **kwargs: Any,
):
    if await get_setting_int("loans_enabled", 1) != 1:
        return False, "نظام القروض متوقف حالياً", None

    active = await get_active_loan(user_id)
    if active:
        return False, "لديك قرض مفتوح أو طلب قيد المراجعة", None

    total_counters = await get_user_total_counters_value(user_id)
    min_counter = await get_setting_int("loan_min_counter", DEFAULT_LOAN_MIN_COUNTER)

    if total_counters < min_counter:
        return False, f"القروض متاحة عندما يكون مجموع عداداتك {min_counter:,} فما فوق", None

    max_loan = await get_user_max_loan_amount(user_id)

    wanted = _to_int(requested_amount if requested_amount is not None else amount, 0)
    if wanted <= 0:
        wanted = max_loan

    if wanted > max_loan:
        return False, f"أعلى مبلغ مسموح لك هو {max_loan:,} نقطة حسب مجموع عداداتك", None

    if months not in LOAN_PLANS:
        months = 6

    interest_rate = LOAN_PLANS[months]
    principal = wanted
    total_repay = int(principal + (principal * interest_rate / 100))
    monthly_installment = int(total_repay / months)

    loan_id = await execute_return_id(
        """
        INSERT INTO loans (
            user_id, counter_value, principal, amount, plan_months, months,
            interest_rate, total_repay, monthly_installment,
            status, requested_at, remaining_amount,
            request_message_id, created_at, updated_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?, ?, ?, ?)
        """,
        user_id,
        total_counters,
        principal,
        principal,
        months,
        months,
        interest_rate,
        total_repay,
        monthly_installment,
        now_iso(),
        total_repay,
        request_message_id,
        now_iso(),
        now_iso(),
    )

    await add_loan_ledger(
        loan_id=loan_id,
        user_id=user_id,
        event_type="request_created",
        amount=principal,
        note="طلب قرض حسب مجموع العدادات",
        meta={
            "total_counters": total_counters,
            "max_loan": max_loan,
            "requested_amount": principal,
            "months": months,
            "interest_rate": interest_rate,
            "total_repay": total_repay,
            "monthly_installment": monthly_installment,
        },
    )

    return True, "تم إنشاء طلب القرض بنجاح وهو بانتظار موافقة الإدارة", loan_id

# =========================================================
# PATCH: أقل مبلغ قرض ثابت 1000 نقطة
# =========================================================

MIN_LOAN_REQUEST_POINTS = 1000

_old_create_loan_request_min_fix = create_loan_request
async def create_loan_request(
    user_id: int,
    months: int,
    request_message_id: Optional[int] = None,
    requested_amount: Optional[int] = None,
    amount: Optional[int] = None,
    **kwargs: Any,
):
    wanted = _to_int(requested_amount if requested_amount is not None else amount, 0)

    if wanted > 0 and wanted < MIN_LOAN_REQUEST_POINTS:
        return False, f"أقل مبلغ للقرض هو {MIN_LOAN_REQUEST_POINTS:,} نقطة", None

    return await _old_create_loan_request_min_fix(
        user_id=user_id,
        months=months,
        request_message_id=request_message_id,
        requested_amount=requested_amount,
        amount=amount,
        **kwargs,
    )

# =========================================================
# PATCH: السماح بالسحب أثناء القرض النشط إذا ما عليه متأخرات
# =========================================================

async def user_has_active_loan_block(user_id: int) -> bool:
    row = await fetch_one(
        """
        SELECT id
        FROM loans
        WHERE user_id=?
          AND (
                status='pending'
                OR status='late'
                OR COALESCE(late_amount, 0) > 0
              )
        LIMIT 1
        """,
        user_id,
    )
    return row is not None


async def can_user_withdraw(user_id: int) -> tuple[bool, str]:
    if await user_has_active_loan_block(user_id):
        return False, "لا يمكن السحب لأن لديك طلب قرض قيد المراجعة أو قسط متأخر. سدّد المتأخرات أولاً."
    return True, "مسموح بالسحب"
