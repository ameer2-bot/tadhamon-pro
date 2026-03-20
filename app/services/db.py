import os
import aiosqlite
from datetime import datetime, timezone, timedelta
from typing import Optional


DB_PATH = "data/bot.db"


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def now_iso() -> str:
    return now_utc().isoformat()


def parse_iso(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except Exception:
        return None


async def connect() -> aiosqlite.Connection:
    os.makedirs("data", exist_ok=True)
    db = await aiosqlite.connect(DB_PATH)
    db.row_factory = aiosqlite.Row
    await db.execute("PRAGMA foreign_keys = ON")
    return db


async def init_db():
    db = await connect()
    try:
        await db.execute("""
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            full_name TEXT,
            username TEXT,
            balance INTEGER NOT NULL DEFAULT 0,
            locked_balance INTEGER NOT NULL DEFAULT 0,
            total_invested INTEGER NOT NULL DEFAULT 0,
            total_profit INTEGER NOT NULL DEFAULT 0,
            total_withdrawn INTEGER NOT NULL DEFAULT 0,
            referral_code TEXT,
            invited_by INTEGER,
            referrals_count INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """)

        await db.execute("""
        CREATE TABLE IF NOT EXISTS daily_gifts (
            user_id INTEGER PRIMARY KEY,
            last_claim_at TEXT,
            streak_days INTEGER NOT NULL DEFAULT 0,
            updated_at TEXT NOT NULL,
            FOREIGN KEY(user_id) REFERENCES users(user_id) ON DELETE CASCADE
        )
        """)

        await db.execute("""
        CREATE TABLE IF NOT EXISTS referrals (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            inviter_id INTEGER NOT NULL,
            invited_id INTEGER NOT NULL UNIQUE,
            reward_points INTEGER NOT NULL DEFAULT 100,
            created_at TEXT NOT NULL,
            FOREIGN KEY(inviter_id) REFERENCES users(user_id) ON DELETE CASCADE,
            FOREIGN KEY(invited_id) REFERENCES users(user_id) ON DELETE CASCADE
        )
        """)

        await db.execute("""
        CREATE TABLE IF NOT EXISTS investments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            counter_value INTEGER NOT NULL,
            daily_profit INTEGER NOT NULL,
            purchase_price INTEGER NOT NULL,
            is_active INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            FOREIGN KEY(user_id) REFERENCES users(user_id) ON DELETE CASCADE
        )
        """)

        await db.execute("""
        CREATE TABLE IF NOT EXISTS withdrawals (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            points INTEGER NOT NULL,
            amount_usd REAL NOT NULL,
            amount_iqd REAL NOT NULL,
            method TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            FOREIGN KEY(user_id) REFERENCES users(user_id) ON DELETE CASCADE
        )
        """)

        await db.commit()
    finally:
        await db.close()


async def get_user(user_id: int):
    db = await connect()
    try:
        cur = await db.execute("SELECT * FROM users WHERE user_id = ?", (user_id,))
        return await cur.fetchone()
    finally:
        await db.close()


async def create_user(
    user_id: int,
    full_name: str,
    username: Optional[str] = None,
    invited_by: Optional[int] = None,
):
    now = now_iso()
    db = await connect()
    try:
        await db.execute("""
        INSERT OR IGNORE INTO users (
            user_id, full_name, username, balance, locked_balance,
            total_invested, total_profit, total_withdrawn,
            referral_code, invited_by, referrals_count,
            created_at, updated_at
        )
        VALUES (?, ?, ?, 1000, 0, 0, 0, 0, ?, ?, 0, ?, ?)
        """, (
            user_id,
            full_name,
            username,
            f"REF{user_id}",
            invited_by,
            now,
            now,
        ))

        await db.execute("""
        INSERT OR IGNORE INTO daily_gifts (
            user_id, last_claim_at, streak_days, updated_at
        )
        VALUES (?, NULL, 0, ?)
        """, (user_id, now))

        await db.commit()
    finally:
        await db.close()


async def update_user_info(user_id: int, full_name: str, username: Optional[str] = None):
    now = now_iso()
    db = await connect()
    try:
        await db.execute("""
        UPDATE users
        SET full_name = ?, username = ?, updated_at = ?
        WHERE user_id = ?
        """, (full_name, username, now, user_id))
        await db.commit()
    finally:
        await db.close()


async def ensure_user(
    user_id: int,
    full_name: str,
    username: Optional[str] = None,
    invited_by: Optional[int] = None,
) -> bool:
    user = await get_user(user_id)
    if user is None:
        await create_user(user_id, full_name, username, invited_by)
        return True

    await update_user_info(user_id, full_name, username)
    return False


async def add_balance(user_id: int, amount: int):
    now = now_iso()
    db = await connect()
    try:
        await db.execute("""
        UPDATE users
        SET balance = balance + ?, updated_at = ?
        WHERE user_id = ?
        """, (amount, now, user_id))
        await db.commit()
    finally:
        await db.close()


async def deduct_balance(user_id: int, amount: int) -> bool:
    user = await get_user(user_id)
    if not user:
        return False
    if int(user["balance"]) < amount:
        return False

    now = now_iso()
    db = await connect()
    try:
        await db.execute("""
        UPDATE users
        SET balance = balance - ?, updated_at = ?
        WHERE user_id = ?
        """, (amount, now, user_id))
        await db.commit()
        return True
    finally:
        await db.close()


async def get_daily_gift(user_id: int):
    db = await connect()
    try:
        cur = await db.execute(
            "SELECT * FROM daily_gifts WHERE user_id = ?",
            (user_id,),
        )
        return await cur.fetchone()
    finally:
        await db.close()


async def claim_daily_gift(user_id: int, amount: int = 250):
    gift = await get_daily_gift(user_id)
    if not gift:
        return False, "لم يتم العثور على سجل الهدية اليومية."

    now = now_utc()
    last_claim_at = parse_iso(gift["last_claim_at"])
    streak_days = int(gift["streak_days"] or 0)

    if last_claim_at:
        diff = now - last_claim_at
        if diff < timedelta(hours=24):
            remaining = timedelta(hours=24) - diff
            hours = int(remaining.total_seconds() // 3600)
            minutes = int((remaining.total_seconds() % 3600) // 60)
            return False, f"الهدية غير متاحة الآن.\nمتبقي تقريبًا: {hours} ساعة و {minutes} دقيقة."

        if diff <= timedelta(hours=48):
            streak_days += 1
        else:
            streak_days = 1
    else:
        streak_days = 1

    await add_balance(user_id, amount)

    db = await connect()
    try:
        await db.execute("""
        UPDATE daily_gifts
        SET last_claim_at = ?, streak_days = ?, updated_at = ?
        WHERE user_id = ?
        """, (now.isoformat(), streak_days, now.isoformat(), user_id))
        await db.commit()
    finally:
        await db.close()

    return True, streak_days


async def create_referral(inviter_id: int, invited_id: int, reward_points: int = 100) -> bool:
    if inviter_id == invited_id:
        return False

    db = await connect()
    try:
        cur = await db.execute(
            "SELECT 1 FROM referrals WHERE invited_id = ?",
            (invited_id,),
        )
        exists = await cur.fetchone()
        if exists:
            return False

        now = now_iso()

        await db.execute("""
        INSERT INTO referrals (inviter_id, invited_id, reward_points, created_at)
        VALUES (?, ?, ?, ?)
        """, (inviter_id, invited_id, reward_points, now))

        await db.execute("""
        UPDATE users
        SET referrals_count = referrals_count + 1, updated_at = ?
        WHERE user_id = ?
        """, (now, inviter_id))

        await db.commit()
    finally:
        await db.close()

    await add_balance(inviter_id, reward_points)
    return True


async def get_referrals_count(user_id: int) -> int:
    user = await get_user(user_id)
    if not user:
        return 0
    return int(user["referrals_count"] or 0)


async def get_investments_summary(user_id: int):
    db = await connect()
    try:
        cur = await db.execute("""
        SELECT
            COUNT(*) AS total_count,
            COALESCE(SUM(counter_value), 0) AS active_value,
            COALESCE(SUM(daily_profit), 0) AS daily_profit,
            COALESCE(SUM(purchase_price), 0) AS total_cost
        FROM investments
        WHERE user_id = ? AND is_active = 1
        """, (user_id,))
        return await cur.fetchone()
    finally:
        await db.close()


async def create_withdrawal(
    user_id: int,
    points: int,
    amount_usd: float,
    amount_iqd: float,
    method: str,
):
    now = now_iso()
    db = await connect()
    try:
        await db.execute("""
        INSERT INTO withdrawals (
            user_id, points, amount_usd, amount_iqd, method,
            status, created_at, updated_at
        )
        VALUES (?, ?, ?, ?, ?, 'pending', ?, ?)
        """, (
            user_id, points, amount_usd, amount_iqd, method, now, now
        ))
        await db.commit()
    finally:
        await db.close()