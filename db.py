import sqlite3
import threading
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
        cursor.executescript("""
            -- All original tables preserved intact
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

            -- Mini App & v2 tables (additive)
            CREATE TABLE IF NOT EXISTS user_wallets (
                user_id INTEGER PRIMARY KEY,
                username TEXT,
                wallet_address TEXT,
                gram_balance REAL DEFAULT 0.0,
                rain_stars REAL DEFAULT 0.0,
                demo_rain_stars REAL DEFAULT 0.0,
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
            CREATE TABLE IF NOT EXISTS activity_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                username TEXT,
                action TEXT NOT NULL,
                details TEXT,
                amount_label TEXT,
                created_at DATETIME NOT NULL
            );
            CREATE TABLE IF NOT EXISTS storage_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                username TEXT,
                gift_url TEXT NOT NULL,
                title TEXT NOT NULL,
                model_name TEXT DEFAULT 'Classic',
                color_name TEXT DEFAULT 'Blue',
                collection_name TEXT DEFAULT 'Telegram Gift',
                preview_image TEXT,
                listing_price_gram REAL DEFAULT 0.0,
                for_sale INTEGER DEFAULT 0,
                verified INTEGER DEFAULT 0,
                status TEXT DEFAULT 'stored',
                created_at DATETIME NOT NULL
            );
            CREATE TABLE IF NOT EXISTS newyear_posts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                description TEXT NOT NULL,
                photo_data TEXT,
                cost_gram REAL NOT NULL,
                target_channel TEXT DEFAULT '@Joiwi',
                status TEXT DEFAULT 'queued',
                created_at DATETIME NOT NULL
            );
            CREATE TABLE IF NOT EXISTS miniapp_giveaways (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                creator_id INTEGER NOT NULL,
                creator_username TEXT,
                hosted_by TEXT,
                target_chats TEXT NOT NULL,
                prize_text TEXT NOT NULL,
                description TEXT DEFAULT '',
                message_data TEXT DEFAULT '{}',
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
                tickets INTEGER DEFAULT 1,
                joined_at DATETIME NOT NULL,
                UNIQUE(giveaway_id, user_id)
            );
            CREATE TABLE IF NOT EXISTS app_settings (
                key TEXT PRIMARY KEY,
                value TEXT
            );
            CREATE TABLE IF NOT EXISTS active_chat_users (
                chat_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                username TEXT,
                last_seen DATETIME NOT NULL,
                PRIMARY KEY (chat_id, user_id)
            );
            CREATE TABLE IF NOT EXISTS airdrops (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                creator_id INTEGER NOT NULL,
                chat_id INTEGER NOT NULL,
                max_claims INTEGER NOT NULL,
                stars_each REAL NOT NULL,
                is_demo INTEGER DEFAULT 0,
                status TEXT DEFAULT 'active',
                created_at DATETIME NOT NULL
            );
            CREATE TABLE IF NOT EXISTS fragment_gifts (
                external_id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                collection TEXT DEFAULT 'Fragment Gift',
                model TEXT DEFAULT '',
                background TEXT DEFAULT '',
                symbol TEXT DEFAULT '',
                image_url TEXT DEFAULT '',
                price_ton REAL NOT NULL DEFAULT 0.0,
                price_gram REAL NOT NULL DEFAULT 0.0,
                source_url TEXT DEFAULT '',
                available INTEGER DEFAULT 1,
                updated_at DATETIME NOT NULL
            );
            CREATE TABLE IF NOT EXISTS rent_nfts (
                external_id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                collection TEXT DEFAULT 'MarketApp Rent',
                image_url TEXT DEFAULT '',
                price_per_day_ton REAL NOT NULL DEFAULT 0.0,
                price_per_day_gram REAL NOT NULL DEFAULT 0.0,
                min_days INTEGER DEFAULT 1,
                max_days INTEGER DEFAULT 30,
                source_url TEXT DEFAULT '',
                available INTEGER DEFAULT 1,
                updated_at DATETIME NOT NULL
            );
            CREATE TABLE IF NOT EXISTS withdraw_requests (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                username TEXT,
                amount_gram REAL NOT NULL,
                wallet_address TEXT NOT NULL,
                status TEXT DEFAULT 'pending',
                created_at DATETIME NOT NULL,
                confirmed_at DATETIME
            );
            CREATE TABLE IF NOT EXISTS airdrop_claims (
                airdrop_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                username TEXT,
                claimed_at DATETIME NOT NULL,
                UNIQUE(airdrop_id, user_id)
            );
        """)
        for alter in (
            "ALTER TABLE giveaways ADD COLUMN sponsor_channel TEXT",
            "ALTER TABLE giveaways ADD COLUMN created_at DATETIME",
            "ALTER TABLE user_wallets ADD COLUMN rain_stars REAL DEFAULT 0.0",
            "ALTER TABLE user_wallets ADD COLUMN demo_rain_stars REAL DEFAULT 0.0",
            "ALTER TABLE storage_items ADD COLUMN model_name TEXT DEFAULT 'Classic'",
            "ALTER TABLE storage_items ADD COLUMN color_name TEXT DEFAULT 'Blue'",
            "ALTER TABLE storage_items ADD COLUMN for_sale INTEGER DEFAULT 0",
            "ALTER TABLE miniapp_giveaways ADD COLUMN hosted_by TEXT",
            "ALTER TABLE miniapp_giveaway_entries ADD COLUMN tickets INTEGER DEFAULT 1",
            "ALTER TABLE miniapp_giveaways ADD COLUMN description TEXT DEFAULT ''",
            "ALTER TABLE miniapp_giveaways ADD COLUMN message_data TEXT DEFAULT '{}'",
            "ALTER TABLE storage_items ADD COLUMN symbol_name TEXT DEFAULT 'Star'",
            "ALTER TABLE storage_items ADD COLUMN background_name TEXT DEFAULT 'Blue'",
            "ALTER TABLE storage_items ADD COLUMN market_section TEXT DEFAULT 'buy'",
        ):
            try:
                cursor.execute(alter)
            except sqlite3.OperationalError:
                pass
        # Ensure default settings
        for k, v in (
            ("maintenance_mode", "0"),
            ("demo_mode", "0"),
            ("rain_video_id", ""),
            ("airdrop_video_id", ""),
        ):
            cursor.execute("INSERT OR IGNORE INTO app_settings (key, value) VALUES (?, ?)", (k, v))
        conn.commit()
        conn.close()


def get_setting(key: str, default: str = "") -> str:
    conn, cursor = get_db()
    cursor.execute("SELECT value FROM app_settings WHERE key=?", (key,))
    row = cursor.fetchone()
    conn.close()
    return row["value"] if row and row["value"] is not None else default


def set_setting(key: str, value: str):
    with _db_lock:
        conn, cursor = get_db()
        cursor.execute(
            "INSERT INTO app_settings (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, str(value)),
        )
        conn.commit()
        conn.close()


def clear_all_demo_stars():
    """Called when @disturbor turns Demo Mode OFF: wipes all demo stars from every user."""
    with _db_lock:
        conn, cursor = get_db()
        cursor.execute("UPDATE user_wallets SET demo_rain_stars=0.0, updated_at=?", (datetime.utcnow().isoformat(),))
        conn.commit()
        conn.close()


def log_history(user_id: int, username: str, action: str, details: str = "", amount_label: str = ""):
    with _db_lock:
        conn, cursor = get_db()
        cursor.execute(
            "INSERT INTO activity_history (user_id, username, action, details, amount_label, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (user_id, username or "", action, details, amount_label, datetime.utcnow().isoformat()),
        )
        conn.commit()
        conn.close()


def mask_username(username: str) -> str:
    u = (username or "user").lstrip("@")
    if len(u) <= 3:
        return f"@{u[0]}****"
    return f"@{u[:4]}****"


def atomic_adjust_gram_balance(user_id: int, username: str, delta: float):
    with _db_lock:
        conn, cursor = get_db()
        try:
            cursor.execute("BEGIN IMMEDIATE")
            cursor.execute(
                "INSERT INTO user_wallets (user_id, username, gram_balance, rain_stars, demo_rain_stars, updated_at) "
                "VALUES (?, ?, 0.0, 0.0, 0.0, ?) "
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


def add_rain_stars(user_id: int, username: str, stars: float, is_demo: bool = False):
    col = "demo_rain_stars" if is_demo else "rain_stars"
    with _db_lock:
        conn, cursor = get_db()
        cursor.execute(
            f"INSERT INTO user_wallets (user_id, username, gram_balance, rain_stars, demo_rain_stars, updated_at) "
            f"VALUES (?, ?, 0.0, ?, ?, ?) "
            f"ON CONFLICT(user_id) DO UPDATE SET "
            f"{col} = ROUND(user_wallets.{col} + ?, 4), "
            f"username=COALESCE(NULLIF(excluded.username, ''), user_wallets.username), "
            f"updated_at=excluded.updated_at",
            (user_id, username or "", 0.0 if is_demo else stars, stars if is_demo else 0.0, datetime.utcnow().isoformat(), stars),
        )
        conn.commit()
        conn.close()
