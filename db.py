import re
import sqlite3
import threading
import json
from datetime import datetime
from config import DATABASE_URL, DB_PATH

_db_lock = threading.RLock()
USE_POSTGRES = bool(DATABASE_URL)

if USE_POSTGRES:
    import psycopg2
    import psycopg2.extras
    import psycopg2.pool


def _translate_sql_for_pg(sql: str) -> str:
    """Translates simple SQLite-style SQL to PostgreSQL syntax transparently."""
    s = sql.strip()
    if s.upper().startswith("PRAGMA "):
        return ""
    if s.upper() == "BEGIN IMMEDIATE":
        return "BEGIN"
    # Replace INSERT OR IGNORE INTO -> INSERT INTO ... ON CONFLICT DO NOTHING
    is_or_ignore = False
    if re.search(r"INSERT\s+OR\s+IGNORE\s+INTO\s+", s, flags=re.IGNORECASE):
        s = re.sub(r"INSERT\s+OR\s+IGNORE\s+INTO\s+", "INSERT INTO ", s, flags=re.IGNORECASE)
        is_or_ignore = True
    # Replace INTEGER PRIMARY KEY AUTOINCREMENT -> SERIAL PRIMARY KEY
    s = re.sub(r"INTEGER\s+PRIMARY\s+KEY\s+AUTOINCREMENT", "SERIAL PRIMARY KEY", s, flags=re.IGNORECASE)
    # Replace DATETIME -> TIMESTAMP
    s = re.sub(r"\bDATETIME\b", "TIMESTAMP", s, flags=re.IGNORECASE)
    # Replace ? placeholders outside single-quoted strings with %s
    out = []
    in_quote = False
    i = 0
    while i < len(s):
        ch = s[i]
        if ch == "'":
            if in_quote and i + 1 < len(s) and s[i + 1] == "'":
                out.append("''")
                i += 2
                continue
            in_quote = not in_quote
            out.append(ch)
        elif ch == "?" and not in_quote:
            out.append("%s")
        else:
            out.append(ch)
        i += 1
    s = "".join(out)
    # Replace excluded.col is standard PG; ROUND(x, n) requires ::numeric on double precision
    s = re.sub(
        r"ROUND\(([^,()]+),\s*(\d+)\)",
        lambda m: f"ROUND(({m.group(1)})::numeric, {m.group(2)})",
        s,
        flags=re.IGNORECASE,
    )
    if is_or_ignore and "ON CONFLICT" not in s.upper():
        s = s.rstrip(";") + " ON CONFLICT DO NOTHING"
    return s


class _PGCursorWrapper:
    def __init__(self, raw_cursor):
        self._cur = raw_cursor
        self._lastrowid = None

    @property
    def lastrowid(self):
        return self._lastrowid

    @property
    def rowcount(self):
        return self._cur.rowcount

    def execute(self, sql, params=None):
        pg_sql = _translate_sql_for_pg(sql)
        if not pg_sql:
            return self
        # Auto-capture inserted id for tables with SERIAL id
        upper = pg_sql.upper().lstrip()
        wants_id = (
            upper.startswith("INSERT INTO ")
            and "RETURNING " not in upper
            and "ON CONFLICT DO NOTHING" not in upper
            and any(
                f"INSERT INTO {tbl}" in upper
                for tbl in (
                    "SPENDERS",
                    "GIVEAWAYS",
                    "MARKET_ORDERS",
                    "ACTIVITY_HISTORY",
                    "STORAGE_ITEMS",
                    "NEWYEAR_POSTS",
                    "MINIAPP_GIVEAWAYS",
                    "AIRDROPS",
                    "WITHDRAW_REQUESTS",
                )
            )
        )
        if wants_id:
            pg_sql = pg_sql.rstrip(";") + " RETURNING id"
        if params is not None:
            self._cur.execute(pg_sql, params)
        else:
            self._cur.execute(pg_sql)
        if wants_id:
            try:
                row = self._cur.fetchone()
                self._lastrowid = row["id"] if row and "id" in row else None
            except Exception:
                self._lastrowid = None
        return self

    def executescript(self, script: str):
        for stmt in script.split(";"):
            stmt = stmt.strip()
            if stmt:
                self.execute(stmt)
        return self

    def fetchone(self):
        return self._cur.fetchone()

    def fetchall(self):
        return self._cur.fetchall()


_pg_pool = None
_pg_pool_lock = threading.Lock()


def _get_pg_pool():
    global _pg_pool
    if _pg_pool is None:
        with _pg_pool_lock:
            if _pg_pool is None:
                import os as _os
                max_c = max(4, min(20, int(_os.getenv("PG_POOL_MAX", "12") or "12")))
                _pg_pool = psycopg2.pool.ThreadedConnectionPool(
                    minconn=1,
                    maxconn=max_c,
                    dsn=DATABASE_URL,
                    connect_timeout=10,
                )
    return _pg_pool


class _PGConnWrapper:
    def __init__(self, raw_conn, pool=None):
        self._conn = raw_conn
        self._pool = pool
        self._closed = False

    def cursor(self):
        return _PGCursorWrapper(self._conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor))

    def execute(self, sql, params=None):
        cur = self.cursor()
        cur.execute(sql, params)
        return cur

    def commit(self):
        self._conn.commit()

    def rollback(self):
        try:
            self._conn.rollback()
        except Exception:
            pass

    def __del__(self):
        try:
            self.close()
        except Exception:
            pass

    def close(self):
        if self._closed:
            return
        self._closed = True
        if self._pool is not None:
            is_bad = bool(getattr(self._conn, "closed", 0))
            if not is_bad:
                try:
                    # Clean up any open/aborted transaction before returning to pool
                    self._conn.rollback()
                except Exception:
                    is_bad = True
            try:
                self._pool.putconn(self._conn, close=is_bad)
            except Exception:
                try:
                    self._conn.close()
                except Exception:
                    pass
        else:
            try:
                self._conn.close()
            except Exception:
                pass


def get_db():
    if USE_POSTGRES:
        import time as _time
        pool = _get_pg_pool()
        last_err = None
        for attempt in range(8):
            try:
                raw = pool.getconn()
                # Verify connection isn't stale/closed
                if getattr(raw, "closed", 0):
                    try:
                        pool.putconn(raw, close=True)
                    except Exception:
                        pass
                    raw = pool.getconn()
                conn = _PGConnWrapper(raw, pool=pool)
                return conn, conn.cursor()
            except Exception as err:
                last_err = err
                if attempt == 2:
                    try:
                        import gc as _gc
                        _gc.collect()
                    except Exception:
                        pass
                _time.sleep(0.15 * (attempt + 1))
        raise last_err
    conn = sqlite3.connect(DB_PATH, check_same_thread=False, timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA busy_timeout=30000;")
    conn.execute("PRAGMA foreign_keys=ON;")
    return conn, conn.cursor()


def init_db():
    with _db_lock:
        conn, cursor = get_db()
        tables = [
            """CREATE TABLE IF NOT EXISTS spenders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id BIGINT,
                username TEXT,
                stars INTEGER,
                timestamp DATETIME
            )""",
            """CREATE TABLE IF NOT EXISTS live_messages (
                chat_id BIGINT,
                message_id BIGINT
            )""",
            """CREATE TABLE IF NOT EXISTS counted_groups (
                chat_id BIGINT PRIMARY KEY
            )""",
            """CREATE TABLE IF NOT EXISTS connected_groups (
                chat_id BIGINT PRIMARY KEY,
                title TEXT,
                username TEXT
            )""",
            """CREATE TABLE IF NOT EXISTS giveaways (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                photo_id TEXT,
                description TEXT,
                end_time DATETIME,
                max_participants INTEGER,
                max_winners INTEGER,
                button_text TEXT,
                status TEXT,
                message_data TEXT,
                sponsor_channel TEXT,
                created_at DATETIME
            )""",
            """CREATE TABLE IF NOT EXISTS giveaway_entries (
                giveaway_id INTEGER,
                user_id BIGINT,
                username TEXT,
                tickets INTEGER DEFAULT 1,
                referrer_id BIGINT,
                UNIQUE(giveaway_id, user_id)
            )""",
            """CREATE TABLE IF NOT EXISTS user_balances (
                user_id BIGINT PRIMARY KEY,
                username TEXT,
                balance REAL DEFAULT 0.0
            )""",
            """CREATE TABLE IF NOT EXISTS wager_stats (
                user_id BIGINT PRIMARY KEY,
                username TEXT,
                games_played INTEGER DEFAULT 0,
                total_won REAL DEFAULT 0.0,
                total_lost REAL DEFAULT 0.0
            )""",
            """CREATE TABLE IF NOT EXISTS user_wallets (
                user_id BIGINT PRIMARY KEY,
                username TEXT,
                wallet_address TEXT,
                gram_balance REAL DEFAULT 0.0,
                rain_stars REAL DEFAULT 0.0,
                demo_rain_stars REAL DEFAULT 0.0,
                tickets INTEGER DEFAULT 0,
                referred_by BIGINT,
                updated_at DATETIME
            )""",
            """CREATE TABLE IF NOT EXISTS processed_txs (
                tx_hash TEXT PRIMARY KEY,
                user_id BIGINT NOT NULL,
                sender_wallet TEXT,
                recipient TEXT NOT NULL,
                amount_ton REAL NOT NULL,
                amount_gram REAL NOT NULL,
                verified_at DATETIME NOT NULL
            )""",
            """CREATE TABLE IF NOT EXISTS market_orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id BIGINT NOT NULL,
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
            )""",
            """CREATE TABLE IF NOT EXISTS activity_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id BIGINT NOT NULL,
                username TEXT,
                action TEXT NOT NULL,
                details TEXT,
                amount_label TEXT,
                created_at DATETIME NOT NULL
            )""",
            """CREATE TABLE IF NOT EXISTS storage_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id BIGINT NOT NULL,
                username TEXT,
                gift_url TEXT NOT NULL,
                title TEXT NOT NULL,
                number TEXT DEFAULT '',
                model_name TEXT DEFAULT 'Classic',
                color_name TEXT DEFAULT 'Blue',
                background_name TEXT DEFAULT 'Blue',
                symbol_name TEXT DEFAULT 'Star',
                collection_name TEXT DEFAULT 'Telegram Gift',
                floor_gram REAL DEFAULT 0.0,
                preview_image TEXT,
                listing_price_gram REAL DEFAULT 0.0,
                for_sale INTEGER DEFAULT 0,
                market_section TEXT DEFAULT 'buy',
                verified INTEGER DEFAULT 0,
                status TEXT DEFAULT 'stored',
                created_at DATETIME NOT NULL
            )""",
            """CREATE TABLE IF NOT EXISTS newyear_posts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id BIGINT NOT NULL,
                description TEXT NOT NULL,
                photo_data TEXT,
                cost_gram REAL NOT NULL,
                target_channel TEXT DEFAULT '@Joiwi',
                status TEXT DEFAULT 'queued',
                created_at DATETIME NOT NULL
            )""",
            """CREATE TABLE IF NOT EXISTS miniapp_giveaways (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                creator_id BIGINT NOT NULL,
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
            )""",
            """CREATE TABLE IF NOT EXISTS miniapp_giveaway_entries (
                giveaway_id INTEGER NOT NULL,
                user_id BIGINT NOT NULL,
                username TEXT,
                tickets INTEGER DEFAULT 1,
                joined_at DATETIME NOT NULL,
                UNIQUE(giveaway_id, user_id)
            )""",
            """CREATE TABLE IF NOT EXISTS app_settings (
                key TEXT PRIMARY KEY,
                value TEXT
            )""",
            """CREATE TABLE IF NOT EXISTS active_chat_users (
                chat_id BIGINT NOT NULL,
                user_id BIGINT NOT NULL,
                username TEXT,
                last_seen DATETIME NOT NULL,
                PRIMARY KEY (chat_id, user_id)
            )""",
            """CREATE TABLE IF NOT EXISTS airdrops (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                creator_id BIGINT NOT NULL,
                chat_id BIGINT NOT NULL,
                message_id BIGINT,
                max_claims INTEGER NOT NULL,
                stars_each REAL NOT NULL,
                is_demo INTEGER DEFAULT 0,
                status TEXT DEFAULT 'active',
                created_at DATETIME NOT NULL
            )""",
            """CREATE TABLE IF NOT EXISTS fragment_gifts (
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
            )""",
            """CREATE TABLE IF NOT EXISTS rent_nfts (
                external_id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                collection TEXT DEFAULT 'Paidsgame Rent',
                model TEXT DEFAULT '',
                background TEXT DEFAULT '',
                image_url TEXT DEFAULT '',
                price_per_day_ton REAL NOT NULL DEFAULT 0.0,
                price_per_day_gram REAL NOT NULL DEFAULT 0.0,
                min_days INTEGER DEFAULT 1,
                max_days INTEGER DEFAULT 30,
                source_url TEXT DEFAULT '',
                available INTEGER DEFAULT 1,
                updated_at DATETIME NOT NULL
            )""",
            """CREATE TABLE IF NOT EXISTS withdraw_requests (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id BIGINT NOT NULL,
                username TEXT,
                amount_gram REAL NOT NULL,
                wallet_address TEXT NOT NULL,
                status TEXT DEFAULT 'pending',
                created_at DATETIME NOT NULL,
                confirmed_at DATETIME
            )""",
            """CREATE TABLE IF NOT EXISTS airdrop_claims (
                airdrop_id INTEGER NOT NULL,
                user_id BIGINT NOT NULL,
                username TEXT,
                claimed_at DATETIME NOT NULL,
                UNIQUE(airdrop_id, user_id)
            )""",
            """CREATE TABLE IF NOT EXISTS nft_connect_requests (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id BIGINT NOT NULL,
                username TEXT,
                item_title TEXT NOT NULL,
                external_id TEXT DEFAULT '',
                ton_connect_link TEXT NOT NULL,
                status TEXT DEFAULT 'pending',
                created_at DATETIME NOT NULL
            )""",
            """CREATE TABLE IF NOT EXISTS free_spin_wins (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id BIGINT NOT NULL,
                username TEXT,
                prize_type TEXT NOT NULL,
                prize_name TEXT NOT NULL,
                emoji_id TEXT NOT NULL,
                amount_gram REAL DEFAULT 0.0,
                invites_required INTEGER DEFAULT 3,
                invites_count INTEGER DEFAULT 0,
                status TEXT DEFAULT 'locked',
                expires_at DATETIME,
                created_at DATETIME NOT NULL
            )""",
            """CREATE TABLE IF NOT EXISTS free_spin_invites (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                referrer_id BIGINT NOT NULL,
                invitee_id BIGINT NOT NULL,
                invitee_username TEXT,
                win_id INTEGER DEFAULT 0,
                created_at DATETIME NOT NULL,
                UNIQUE(referrer_id, invitee_id)
            )""",
        ]
        for ddl in tables:
            cursor.execute(ddl)

        alters = (
            "ALTER TABLE giveaways ADD COLUMN sponsor_channel TEXT",
            "ALTER TABLE giveaways ADD COLUMN created_at DATETIME",
            "ALTER TABLE user_wallets ADD COLUMN rain_stars REAL DEFAULT 0.0",
            "ALTER TABLE user_wallets ADD COLUMN demo_rain_stars REAL DEFAULT 0.0",
            "ALTER TABLE user_wallets ADD COLUMN tickets INTEGER DEFAULT 0",
            "ALTER TABLE storage_items ADD COLUMN number TEXT DEFAULT ''",
            "ALTER TABLE storage_items ADD COLUMN model_name TEXT DEFAULT 'Classic'",
            "ALTER TABLE storage_items ADD COLUMN color_name TEXT DEFAULT 'Blue'",
            "ALTER TABLE storage_items ADD COLUMN background_name TEXT DEFAULT 'Blue'",
            "ALTER TABLE storage_items ADD COLUMN symbol_name TEXT DEFAULT 'Star'",
            "ALTER TABLE storage_items ADD COLUMN floor_gram REAL DEFAULT 0.0",
            "ALTER TABLE storage_items ADD COLUMN for_sale INTEGER DEFAULT 0",
            "ALTER TABLE storage_items ADD COLUMN market_section TEXT DEFAULT 'buy'",
            "ALTER TABLE miniapp_giveaways ADD COLUMN hosted_by TEXT",
            "ALTER TABLE miniapp_giveaway_entries ADD COLUMN tickets INTEGER DEFAULT 1",
            "ALTER TABLE miniapp_giveaways ADD COLUMN description TEXT DEFAULT ''",
            "ALTER TABLE miniapp_giveaways ADD COLUMN ended_at DATETIME",
            "ALTER TABLE miniapp_giveaways ADD COLUMN message_data TEXT DEFAULT '{}'",
            "ALTER TABLE airdrops ADD COLUMN message_id BIGINT",
            "ALTER TABLE rent_nfts ADD COLUMN model TEXT DEFAULT ''",
            "ALTER TABLE rent_nfts ADD COLUMN background TEXT DEFAULT ''",
            "ALTER TABLE user_wallets ADD COLUMN referred_by BIGINT",
        )
        for alter in alters:
            try:
                if USE_POSTGRES:
                    # PG supports IF NOT EXISTS natively; avoid aborting transaction on duplicate column
                    col_alter = alter.replace("ADD COLUMN ", "ADD COLUMN IF NOT EXISTS ")
                    cursor.execute(col_alter)
                else:
                    cursor.execute(alter)
            except Exception:
                if USE_POSTGRES:
                    conn.rollback()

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
    return str(row["value"]) if row and row["value"] is not None else default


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
        cursor.execute(
            "UPDATE user_wallets SET demo_rain_stars=0.0, updated_at=?",
            (datetime.utcnow().isoformat(),),
        )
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


def get_gram_balance(user_id: int) -> float:
    conn, cursor = get_db()
    cursor.execute("SELECT gram_balance FROM user_wallets WHERE user_id=?", (int(user_id),))
    row = cursor.fetchone()
    conn.close()
    return round(float(row["gram_balance"]), 4) if row and row["gram_balance"] is not None else 0.0


def get_tickets(user_id: int) -> int:
    conn, cursor = get_db()
    cursor.execute("SELECT tickets FROM user_wallets WHERE user_id=?", (int(user_id),))
    row = cursor.fetchone()
    conn.close()
    return int(row["tickets"]) if row and row["tickets"] is not None else 0


def add_ticket(user_id: int, username: str = "", delta: int = 1) -> int:
    with _db_lock:
        conn, cursor = get_db()
        cursor.execute(
            "INSERT INTO user_wallets (user_id, username, gram_balance, rain_stars, demo_rain_stars, tickets, updated_at) "
            "VALUES (?, ?, 0.0, 0.0, 0.0, ?, ?) "
            "ON CONFLICT(user_id) DO UPDATE SET "
            "tickets = COALESCE(user_wallets.tickets, 0) + ?, "
            "updated_at = excluded.updated_at",
            (int(user_id), username or "", max(0, int(delta)), datetime.utcnow().isoformat(), int(delta)),
        )
        conn.commit()
        cursor.execute("SELECT tickets FROM user_wallets WHERE user_id=?", (int(user_id),))
        row = cursor.fetchone()
        conn.close()
        return int(row["tickets"]) if row and row["tickets"] is not None else 0


def calc_spin_cost(nft_price: float, chance_pct: float) -> float:
    """~2.0 Gram for 50% chance on a 7 Gram NFT."""
    return max(0.05, round((float(nft_price) * (float(chance_pct) / 100.0)) * (2.0 / 3.5), 2))


def atomic_adjust_gram_balance(user_id: int, username: str, delta: float):
    """Atomically increments or decrements gram_balance. Never overwrites balance on deposit."""
    with _db_lock:
        conn, cursor = get_db()
        try:
            cursor.execute("BEGIN IMMEDIATE")
            cursor.execute(
                "INSERT INTO user_wallets (user_id, username, gram_balance, rain_stars, demo_rain_stars, tickets, updated_at) "
                "VALUES (?, ?, 0.0, 0.0, 0.0, 0, ?) "
                "ON CONFLICT(user_id) DO UPDATE SET username=COALESCE(NULLIF(excluded.username, ''), user_wallets.username)",
                (int(user_id), username or "", datetime.utcnow().isoformat()),
            )
            cursor.execute("SELECT gram_balance FROM user_wallets WHERE user_id=?", (int(user_id),))
            row = cursor.fetchone()
            current = float(row["gram_balance"]) if row else 0.0
            new_bal = round(current + float(delta), 6)
            if delta < 0 and new_bal < 0:
                conn.rollback()
                return False, current
            cursor.execute(
                "UPDATE user_wallets SET gram_balance=?, updated_at=? WHERE user_id=?",
                (new_bal, datetime.utcnow().isoformat(), int(user_id)),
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
            f"INSERT INTO user_wallets (user_id, username, gram_balance, rain_stars, demo_rain_stars, tickets, updated_at) "
            f"VALUES (?, ?, 0.0, ?, ?, 0, ?) "
            f"ON CONFLICT(user_id) DO UPDATE SET "
            f"{col} = ROUND(user_wallets.{col} + ?, 4), "
            f"username=COALESCE(NULLIF(excluded.username, ''), user_wallets.username), "
            f"updated_at=excluded.updated_at",
            (
                int(user_id),
                username or "",
                0.0 if is_demo else stars,
                stars if is_demo else 0.0,
                datetime.utcnow().isoformat(),
                stars,
            ),
        )
        conn.commit()
        conn.close()
