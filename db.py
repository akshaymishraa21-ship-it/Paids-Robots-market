import sqlite3
import threading
import time
import json
from datetime import datetime
from config import DB_PATH

_db_lock = threading.RLock()


def get_db():
    conn = sqlite3.connect(DB_PATH, check_same_thread=False, timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA busy_timeout=30000;")
    conn.execute("PRAGMA foreign_keys=ON;")
    return conn, conn.cursor()


def init_db():
    with _db_lock:
        conn, cursor = get_db()
        # All original tables preserved intact
        cursor.executescript("""
            CREATE TABLE IF NOT EXISTS spenders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                username TEXT,
                stars INTEGER,
                timestamp DATETIME
            );
            CREATE TABLE IF NOT EXISTS live_messages (
                chat_id INTEGER,
                message_id INTEGER
            );
            CREATE TABLE IF NOT EXISTS counted_groups (
                chat_id INTEGER PRIMARY KEY
            );
            CREATE TABLE IF NOT EXISTS connected_groups (
                chat_id INTEGER PRIMARY KEY,
                title TEXT,
                username TEXT
            );
            CREATE TABLE IF NOT EXISTS giveaways (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                photo_id TEXT,
                description TEXT,
                end_time DATETIME,
                max_participants INTEGER,
                max_winners INTEGER,
                button_text TEXT,
                status TEXT,
                message_data TEXT,
                created_at DATETIME
            );
            CREATE TABLE IF NOT EXISTS giveaway_entries (
                giveaway_id INTEGER,
                user_id INTEGER,
                username TEXT,
                tickets INTEGER DEFAULT 1,
                referrer_id INTEGER,
                UNIQUE(giveaway_id, user_id)
            );
            CREATE TABLE IF NOT EXISTS user_balances (
                user_id INTEGER PRIMARY KEY,
                username TEXT,
                balance REAL DEFAULT 0.0
            );
            CREATE TABLE IF NOT EXISTS wager_stats (
                user_id INTEGER PRIMARY KEY,
                username TEXT,
                games_played INTEGER DEFAULT 0,
                total_won REAL DEFAULT 0.0,
                total_lost REAL DEFAULT 0.0
            );

            -- New Mini App tables (additive, non-destructive)
            CREATE TABLE IF NOT EXISTS user_wallets (
                user_id INTEGER PRIMARY KEY,
                username TEXT,
                wallet_address TEXT,
                gram_balance REAL DEFAULT 0.0,
                updated_at DATETIME
            );
            CREATE TABLE IF NOT EXISTS processed_txs (
                tx_hash TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL,
                sender_wallet TEXT,
                recipient TEXT NOT NULL,
                amount_ton REAL NOT NULL,
                amount_gram REAL NOT NULL,
                verified_at DATETIME NOT NULL
            );
            CREATE TABLE IF NOT EXISTS market_orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                username TEXT,
                category TEXT NOT NULL,
                item_title TEXT NOT NULL,
                quantity INTEGER DEFAULT 1,
                unit_price_gram REAL NOT NULL,
                total_gram REAL NOT NULL,
                recipient TEXT,
                delivery_details TEXT,
                status TEXT DEFAULT 'pending',
                created_at DATETIME NOT NULL
            );
            CREATE TABLE IF NOT EXISTS storage_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                username TEXT,
                gift_url TEXT NOT NULL,
                title TEXT NOT NULL,
                collection_name TEXT DEFAULT 'Telegram Gift',
                preview_image TEXT,
                listing_price_gram REAL DEFAULT 0.0,
                verified INTEGER DEFAULT 0,
                status TEXT DEFAULT 'stored',
                created_at DATETIME NOT NULL
            );
            CREATE TABLE IF NOT EXISTS newyear_posts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                description TEXT NOT NULL,
                photo_url TEXT,
                cost_gram REAL NOT NULL,
                target_channel TEXT DEFAULT '@Joiwi',
                status TEXT DEFAULT 'queued',
                created_at DATETIME NOT NULL
            );
            CREATE TABLE IF NOT EXISTS miniapp_giveaways (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                creator_id INTEGER NOT NULL,
                creator_username TEXT,
                target_chats TEXT NOT NULL,
                prize_text TEXT NOT NULL,
                duration_minutes INTEGER NOT NULL,
                end_time DATETIME NOT NULL,
                max_winners INTEGER DEFAULT 1,
                photo_data TEXT,
                use_ai_banner INTEGER DEFAULT 1,
                status TEXT DEFAULT 'active',
                winners_json TEXT DEFAULT '[]',
                created_at DATETIME NOT NULL
            );
            CREATE TABLE IF NOT EXISTS miniapp_giveaway_entries (
                giveaway_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                username TEXT,
                joined_at DATETIME NOT NULL,
                UNIQUE(giveaway_id, user_id)
            );
        """)
        for alter in (
            "ALTER TABLE giveaways ADD COLUMN sponsor_channel TEXT",
            "ALTER TABLE giveaways ADD COLUMN created_at DATETIME",
        ):
            try:
                cursor.execute(alter)
            except sqlite3.OperationalError:
                pass
        conn.commit()
        conn.close()


def atomic_adjust_gram_balance(user_id: int, username: str, delta: float):
    """
    Atomically adjusts a user's Gram balance.
    Returns (success: bool, new_balance: float).
    If delta < 0 and balance would drop below 0, rolls back and returns (False, current_balance).
    """
    with _db_lock:
        conn, cursor = get_db()
        try:
            cursor.execute("BEGIN IMMEDIATE")
            cursor.execute(
                "INSERT INTO user_wallets (user_id, username, gram_balance, updated_at) "
                "VALUES (?, ?, 0.0, ?) "
                "ON CONFLICT(user_id) DO UPDATE SET username=COALESCE(excluded.username, user_wallets.username)",
                (user_id, username or "", datetime.utcnow().isoformat()),
            )
            cursor.execute("SELECT gram_balance FROM user_wallets WHERE user_id=?", (user_id,))
            row = cursor.fetchone()
            current = float(row["gram_balance"]) if row else 0.0
            new_bal = round(current + delta, 6)
            if delta < 0 and new_bal < 0:
                conn.rollback()
                return False, current
            cursor.execute(
                "UPDATE user_wallets SET gram_balance=?, updated_at=? WHERE user_id=?",
                (new_bal, datetime.utcnow().isoformat(), user_id),
            )
            conn.commit()
            return True, new_bal
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()
