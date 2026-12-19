import asyncio
import sqlite3
import logging
import os
import html
import random
import json
import base64
import re
from datetime import datetime, timedelta

from aiogram import Bot, Dispatcher, F, BaseMiddleware
from aiogram.types import (
    Message,
    ErrorEvent,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
    CallbackQuery,
    WebAppInfo,
    BufferedInputFile,
    TelegramObject,
)
from aiogram.filters import Command
from apscheduler.schedulers.asyncio import AsyncIOScheduler

from keep_alive import keep_alive
from banner_gen import generate_giveaway_banner

BOT_TOKEN = os.environ.get("BOT_TOKEN", "")
OWNER_ID = int(os.environ.get("OWNER_ID", os.environ.get("BOT_OWNER_ID", "6146191046")))
OWNER_USERNAME = os.environ.get("OWNER_USERNAME", "disturbor").lower()
WALLET_ADDRESS = os.environ.get("WALLET_ADDRESS", "Disturborme.ton")
MINI_APP_URL = os.environ.get("MINI_APP_URL", "https://paids-robots-market.onrender.com")
NEW_YEAR_CHANNEL = os.environ.get("NEW_YEAR_CHANNEL", "@joiwi")

UPGRADE_TABLE = [
    ("Spark Tier", 50, "Entry Gift Upgrade"),
    ("Neon Frame", 200, "Animated Aura + Border"),
    ("Prism Vault", 500, "Collector Backdrop + Badge"),
    ("Obsidian Crown", 1000, "VIP Edition + Priority"),
    ("Astral Relic", 2500, "Mythic Skin + Custom Tag"),
]

logging.basicConfig(level=logging.INFO)
bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()
scheduler = AsyncIOScheduler()


def get_db():
    conn = sqlite3.connect("market_stats.db", check_same_thread=False)
    return conn, conn.cursor()


def init_db():
    conn, cursor = get_db()
    cursor.executescript("""
        CREATE TABLE IF NOT EXISTS bot_settings (
            key TEXT PRIMARY KEY,
            value TEXT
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
            sponsor_channel TEXT,
            created_at DATETIME,
            host_handle TEXT,
            prize_short TEXT,
            forced_winner TEXT,
            pending_publish INTEGER DEFAULT 0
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
            balance REAL DEFAULT 0.0,
            lang TEXT DEFAULT 'en'
        );
        CREATE TABLE IF NOT EXISTS orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            username TEXT,
            item_type TEXT,
            item_detail TEXT,
            cost_gram REAL,
            status TEXT,
            created_at DATETIME
        );
        CREATE TABLE IF NOT EXISTS nft_listings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            owner_id INTEGER,
            owner_username TEXT,
            category TEXT,
            title TEXT,
            nft_url TEXT,
            image_url TEXT,
            price_gram REAL DEFAULT 0.0,
            for_sale INTEGER DEFAULT 0,
            created_at DATETIME
        );
        CREATE TABLE IF NOT EXISTS anon_posts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            image_b64 TEXT,
            message_text TEXT,
            status TEXT,
            created_at DATETIME
        );
        CREATE TABLE IF NOT EXISTS recent_active_users (
            chat_id INTEGER,
            user_id INTEGER,
            username TEXT,
            last_seen DATETIME,
            PRIMARY KEY (chat_id, user_id)
        );
        CREATE TABLE IF NOT EXISTS audit_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            event_type TEXT,
            actor_id INTEGER,
            actor_username TEXT,
            chat_id INTEGER,
            chat_title TEXT,
            amount REAL,
            details TEXT,
            created_at DATETIME
        );
    """)
    try:
        cursor.execute("ALTER TABLE user_balances ADD COLUMN lang TEXT DEFAULT 'en'")
    except sqlite3.OperationalError:
        pass
    cursor.execute("INSERT OR IGNORE INTO bot_settings (key, value) VALUES ('bot_enabled', 'true')")
    conn.commit()
    conn.close()


init_db()


def is_owner(user) -> bool:
    if not user:
        return False
    if user.id == OWNER_ID:
        return True
    if user.username and user.username.lower() == OWNER_USERNAME:
        return True
    return False


def is_bot_enabled() -> bool:
    conn, cur = get_db()
    cur.execute("SELECT value FROM bot_settings WHERE key='bot_enabled'")
    row = cur.fetchone()
    conn.close()
    return True if not row else (str(row[0]).lower() != "false")


def set_bot_enabled(enabled: bool):
    conn, cur = get_db()
    cur.execute(
        "INSERT INTO bot_settings (key, value) VALUES ('bot_enabled', ?) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        ("true" if enabled else "false",),
    )
    conn.commit()
    conn.close()


class PowerSwitchMiddleware(BaseMiddleware):
    """When @disturbor turns bot OFF, ignore all updates except owner power commands."""
    async def __call__(self, handler, event: TelegramObject, data: dict):
        if is_bot_enabled():
            return await handler(event, data)

        user = None
        text = ""
        if isinstance(event, Message):
            user = event.from_user
            text = (event.text or "").strip().lower()
        elif isinstance(event, CallbackQuery):
            user = event.from_user

        if is_owner(user) and (text.startswith("/bot_on") or text.startswith("/on")):
            return await handler(event, data)
        return  # Completely silent when OFF


dp.message.middleware(PowerSwitchMiddleware())
dp.callback_query.middleware(PowerSwitchMiddleware())


def record_recent_active(chat_id: int, user):
    if not user or user.is_bot:
        return
    uname = user.username or user.first_name or str(user.id)
    conn, cur = get_db()
    cur.execute(
        "INSERT INTO recent_active_users (chat_id, user_id, username, last_seen) VALUES (?, ?, ?, ?) "
        "ON CONFLICT(chat_id, user_id) DO UPDATE SET username=excluded.username, last_seen=excluded.last_seen",
        (chat_id, user.id, uname, datetime.now().isoformat()),
    )
    conn.commit()
    conn.close()


def log_history(event_type, actor_id, actor_username, chat_id, chat_title, amount, details):
    conn, cur = get_db()
    cur.execute(
        "INSERT INTO audit_history (event_type, actor_id, actor_username, chat_id, chat_title, amount, details, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (event_type, actor_id, actor_username, chat_id, chat_title, amount, details, datetime.now().isoformat()),
    )
    conn.commit()
    conn.close()


@dp.message(Command("bot_off", "off"))
async def cmd_bot_off(message: Message):
    if not is_owner(message.from_user):
        return
    set_bot_enabled(False)
    log_history("power", message.from_user.id, message.from_user.username or "disturbor", message.chat.id, message.chat.title or "DM", 0.0, "Bot turned OFF")
    await message.reply("🛑 Bot is now OFF. No responses will be sent until turned ON.")


@dp.message(Command("bot_on", "on"))
async def cmd_bot_on(message: Message):
    if not is_owner(message.from_user):
        return
    set_bot_enabled(True)
    log_history("power", message.from_user.id, message.from_user.username or "disturbor", message.chat.id, message.chat.title or "DM", 0.0, "Bot turned ON")
    await message.reply("✅ Bot is now ON.")


@dp.message(Command("start"))
async def handle_start(message: Message):
    args = message.text.split()
    user_id = message.from_user.id
    username = message.from_user.username or message.from_user.first_name

    if len(args) > 1 and args[1].startswith("enter_"):
        try:
            gw_id = int(args[1].split("_")[1])
        except ValueError:
            return await message.reply("Invalid giveaway link.")
        conn, cur = get_db()
        cur.execute("SELECT status FROM giveaways WHERE id=?", (gw_id,))
        gw = cur.fetchone()
        if not gw or gw[0] != "active":
            conn.close()
            return await message.reply("This giveaway has already ended.")
        try:
            cur.execute(
                "INSERT INTO giveaway_entries (giveaway_id, user_id, username, tickets, referrer_id) VALUES (?, ?, ?, 1, NULL)",
                (gw_id, user_id, username),
            )
            conn.commit()
            await message.reply(f"✅ Entered Giveaway #{gw_id}!")
        except sqlite3.IntegrityError:
            await message.reply("You are already entered in this giveaway.")
        conn.close()
        return

    markup = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="Open Paidsgame", web_app=WebAppInfo(url=MINI_APP_URL))],
        [
            InlineKeyboardButton(text="@Joiwi", url="https://t.me/Joiwi"),
            InlineKeyboardButton(text="@itspaids", url="https://t.me/itspaids"),
        ],
    ])
    await message.reply(
        "<b>Paidsgame</b> — Powered by @Paidsmarkets\n"
        "<i>The biggest marketplace for Everything</i>\n\n"
        "Tap below to launch the Mini App, or send any NFT gift link here to import it into your Storage.",
        reply_markup=markup,
        parse_mode="HTML",
    )


admin_pending_topups = {}


@dp.message(Command("topup"))
async def cmd_topup(message: Message):
    if not is_owner(message.from_user):
        return
    parts = message.text.split(maxsplit=1)
    target_uname = parts[1].strip().lstrip("@") if len(parts) > 1 else None
    admin_pending_topups[message.from_user.id] = {"chat_id": message.chat.id, "target_uname": target_uname}
    prompt = (
        f"💵 <b>Owner Topup</b>\nTarget: @{target_uname}\nReply with Gram amount:"
        if target_uname
        else "💵 <b>Owner Topup</b>\nReply with Gram amount for your balance:"
    )
    if message.chat.type == "private":
        await message.answer(prompt, parse_mode="HTML")
    else:
        try:
            await bot.send_message(message.from_user.id, prompt, parse_mode="HTML")
        except Exception:
            pass


@dp.message(lambda m: m.chat.type == "private" and is_owner(m.from_user) and m.from_user.id in admin_pending_topups)
async def process_owner_topup_dm(message: Message):
    val = (message.text or "").strip()
    try:
        amount = float("".join(c for c in val if c.isdigit() or c == "."))
    except ValueError:
        return await message.reply("Send a valid numeric amount.")
    ctx = admin_pending_topups.pop(message.from_user.id)
    target_uname = ctx.get("target_uname")
    conn, cur = get_db()
    if target_uname:
        cur.execute("SELECT user_id FROM user_balances WHERE LOWER(username)=?", (target_uname.lower(),))
        row = cur.fetchone()
        if row:
            target_id = row[0]
            cur.execute("UPDATE user_balances SET balance = balance + ? WHERE user_id=?", (amount, target_id))
        else:
            target_id = -abs(hash(target_uname.lower())) % 1000000000
            cur.execute(
                "INSERT INTO user_balances (user_id, username, balance) VALUES (?, ?, ?) "
                "ON CONFLICT(user_id) DO UPDATE SET balance = balance + excluded.balance",
                (target_id, target_uname, amount),
            )
        conn.commit()
        cur.execute("SELECT balance FROM user_balances WHERE user_id=?", (target_id,))
        new_bal = cur.fetchone()[0]
        who = f"@{target_uname}"
    else:
        target_id = message.from_user.id
        who = f"@{message.from_user.username or message.from_user.first_name}"
        cur.execute(
            "INSERT INTO user_balances (user_id, username, balance) VALUES (?, ?, ?) "
            "ON CONFLICT(user_id) DO UPDATE SET balance = balance + excluded.balance",
            (target_id, who.lstrip("@"), amount),
        )
        conn.commit()
        cur.execute("SELECT balance FROM user_balances WHERE user_id=?", (target_id,))
        new_bal = cur.fetchone()[0]
    conn.close()
    log_history("deposit", target_id, who.lstrip("@"), ctx["chat_id"], "OwnerTopup", amount, f"Owner topup to {who}")
    await message.reply(f"✅ Credited <b>{amount:.2f}</b> Grams to {who}. New balance: <b>{new_bal:.2f}</b>", parse_mode="HTML")


@dp.message(Command("rain"))
async def cmd_rain(message: Message):
    if message.chat.type not in {"group", "supergroup"}:
        return await message.reply("Use /rain inside a group.")
    parts = (message.text or "").split()
    if len(parts) < 3:
        return await message.reply("Usage: <code>/rain &lt;count&gt; &lt;stars&gt;</code>\nExample: <code>/rain 2 50</code>", parse_mode="HTML")
    try:
        count = max(1, min(20, int(parts[1])))
        stars_each = float(parts[2])
        if stars_each <= 0:
            raise ValueError()
    except ValueError:
        return await message.reply("Invalid numbers. Example: <code>/rain 2 200</code>", parse_mode="HTML")

    sender = message.from_user
    sender_uname = sender.username or sender.first_name or str(sender.id)
    owner_bypass = is_owner(sender)
    total_needed = count * stars_each

    conn, cur = get_db()
    cur.execute("SELECT balance FROM user_balances WHERE user_id=?", (sender.id,))
    row = cur.fetchone()
    current_bal = float(row[0]) if row else 0.0

    if not owner_bypass and current_bal < total_needed:
        conn.close()
        markup = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="Topup in Mini App", web_app=WebAppInfo(url=MINI_APP_URL))]])
        return await message.reply(
            f"Current balance: <b>{current_bal:.2f}</b> (need <b>{total_needed:.2f}</b>).\nPlease <b>topup in the Mini App</b> to rain Stars.",
            reply_markup=markup,
            parse_mode="HTML",
        )

    cutoff = (datetime.now() - timedelta(hours=24)).isoformat()
    cur.execute(
        "SELECT user_id, username FROM recent_active_users WHERE chat_id=? AND user_id != ? AND last_seen >= ? ORDER BY last_seen DESC LIMIT 50",
        (message.chat.id, sender.id, cutoff),
    )
    pool = cur.fetchall()
    if not pool:
        cur.execute("SELECT user_id, username FROM recent_active_users WHERE chat_id=? AND user_id != ? LIMIT 50", (message.chat.id, sender.id))
        pool = cur.fetchall()
    if not pool:
        conn.close()
        return await message.reply("Not enough recently active members in this chat yet.")

    picked = random.sample(pool, min(count, len(pool)))
    if not owner_bypass:
        cur.execute(
            "INSERT INTO user_balances (user_id, username, balance) VALUES (?, ?, ?) ON CONFLICT(user_id) DO UPDATE SET balance = balance - ?",
            (sender.id, sender_uname, current_bal - total_needed, total_needed),
        )
    for uid, uname in picked:
        cur.execute(
            "INSERT INTO user_balances (user_id, username, balance) VALUES (?, ?, ?) ON CONFLICT(user_id) DO UPDATE SET balance = balance + ?",
            (uid, uname, stars_each, stars_each),
        )
    conn.commit()
    conn.close()

    mentions = ", ".join(f"@{u.lstrip('@')}" for _, u in picked)
    stars_display = int(stars_each) if stars_each.is_integer() else stars_each
    chat_label = f"@{message.chat.username}" if message.chat.username else (message.chat.title or str(message.chat.id))

    rain_msg = (
        f'<tg-emoji emoji-id="6140901831313728584">⭐</tg-emoji> <b>Stars Rain!</b>\n'
        f'@{html.escape(sender_uname)} rained <b>{stars_display}</b> '
        f'<tg-emoji emoji-id="6140867699208627268">⭐</tg-emoji> each on {len(picked)} active members:\n'
        f'{html.escape(mentions)}\n\n'
        f'Stars are on their way <tg-emoji emoji-id="6141043182982407614">🎁</tg-emoji> '
        f'— winners will get their award soon!'
    )
    await message.reply(rain_msg, parse_mode="HTML")
    log_history("rain", sender.id, sender_uname, message.chat.id, chat_label, total_needed, f"{stars_display} each to {mentions}" + (" [owner override]" if owner_bypass else ""))


@dp.message(Command("history"))
async def cmd_history(message: Message):
    if not is_owner(message.from_user):
        return
    conn, cur = get_db()
    cur.execute("SELECT event_type, actor_username, chat_title, amount, details, created_at FROM audit_history ORDER BY id DESC LIMIT 25")
    rows = cur.fetchall()
    conn.close()
    if not rows:
        return await message.reply("No history recorded yet.")
    lines = ["<b>@disturbor History</b>\n"]
    for ev, actor, chat_title, amt, details, ts in rows:
        stamp = (ts or "")[:16].replace("T", " ")
        lines.append(f"• <b>{html.escape(ev.upper())}</b> | @{html.escape(str(actor))} | <code>{amt:.2f}</code> | {html.escape(str(chat_title))} | <i>{stamp}</i>\n  {html.escape(str(details))}")
    await message.reply("\n".join(lines), parse_mode="HTML")


@dp.message(Command("chatib"))
async def cmd_chatib(message: Message):
    conn, cur = get_db()
    cur.execute("SELECT actor_username, SUM(amount) as total_stars, COUNT(*) as rains FROM audit_history WHERE event_type='rain' GROUP BY LOWER(actor_username) ORDER BY total_stars DESC LIMIT 10")
    rainers = cur.fetchall()
    conn.close()
    lines = ["<b>Chatib — Rainers & Telegram Upgrade Table</b>\n", "<b>Top Rainers:</b>"]
    if not rainers:
        lines.append("• No rains recorded yet.")
    else:
        for idx, (uname, total_stars, rains) in enumerate(rainers, start=1):
            lines.append(f"{idx}. @{html.escape(str(uname))} — <b>{total_stars:.0f}</b> Stars ({rains} rains)")
    lines.append("\n<b>Upgrade Table:</b>\n<code>Upgrade Name   | Stars | Notes</code>")
    for name, price, note in UPGRADE_TABLE:
        lines.append(f"<code>{name:<14} | {price:<5} | {note}</code>")
    await message.reply("\n".join(lines), parse_mode="HTML")


@dp.message(Command("forcewinner"))
async def cmd_forcewinner(message: Message):
    if not is_owner(message.from_user):
        return
    parts = message.text.split(maxsplit=2)
    if len(parts) < 3:
        return await message.reply("Usage: /forcewinner <giveaway_id> @username")
    try:
        gw_id = int(parts[1])
    except ValueError:
        return await message.reply("Giveaway ID must be a number.")
    forced = parts[2].strip()
    conn, cur = get_db()
    cur.execute("UPDATE giveaways SET forced_winner=? WHERE id=?", (forced, gw_id))
    conn.commit()
    conn.close()
    await message.reply(f"✅ Giveaway #{gw_id} manual winner override set to {forced}.")


@dp.message(Command("balance", "bal"))
async def cmd_balance(message: Message):
    conn, cur = get_db()
    cur.execute("SELECT balance FROM user_balances WHERE user_id=?", (message.from_user.id,))
    row = cur.fetchone()
    conn.close()
    bal = row[0] if row else 0.0
    await message.reply(f"💎✨ Your Gram Balance: <b>{bal:.2f}</b>", parse_mode="HTML")


@dp.callback_query(F.data.startswith("enter_gw_"))
async def cb_enter_gw(callback: CallbackQuery):
    gw_id = int(callback.data.split("_")[2])
    user = callback.from_user
    uname = user.username or user.first_name
    conn, cur = get_db()
    cur.execute("SELECT status FROM giveaways WHERE id=?", (gw_id,))
    row = cur.fetchone()
    if not row or row[0] != "active":
        conn.close()
        return await callback.answer("This giveaway has ended.", show_alert=True)
    try:
        cur.execute("INSERT INTO giveaway_entries (giveaway_id, user_id, username, tickets, referrer_id) VALUES (?, ?, ?, 1, NULL)", (gw_id, user.id, uname))
        conn.commit()
        await callback.answer("You are entered in the giveaway!", show_alert=True)
    except sqlite3.IntegrityError:
        await callback.answer("You already joined this giveaway.", show_alert=True)
    conn.close()


NFT_LINK_RE = re.compile(r"(https?://(?:t\.me/nft/|fragment\.com/(?:username|number)/)[^\s]+)", re.IGNORECASE)


@dp.message(F.chat.type == "private", F.text.regexp(NFT_LINK_RE))
async def handle_nft_link(message: Message):
    match = NFT_LINK_RE.search(message.text)
    if not match:
        return
    url = match.group(1)
    if "t.me/nft/" in url.lower():
        category, title = "gift", url.rstrip("/").split("/")[-1]
    elif "/username/" in url.lower():
        category, title = "username", "@" + url.rstrip("/").split("/")[-1]
    else:
        category, title = "number", "+" + url.rstrip("/").split("/")[-1]
    conn, cur = get_db()
    cur.execute(
        "INSERT INTO nft_listings (owner_id, owner_username, category, title, nft_url, image_url, price_gram, for_sale, created_at) VALUES (?, ?, ?, ?, ?, '', 0.0, 0, ?)",
        (message.from_user.id, message.from_user.username or message.from_user.first_name, category, title, url, datetime.now().isoformat()),
    )
    conn.commit()
    conn.close()
    await message.reply(f"✅ Imported <b>{html.escape(title)}</b> into your <b>Storage</b> tab!", parse_mode="HTML")


@dp.message(F.chat.type.in_({"group", "supergroup"}))
async def track_group_messages(message: Message):
    record_recent_active(message.chat.id, message.from_user)
    conn, cur = get_db()
    cur.execute("INSERT OR REPLACE INTO connected_groups (chat_id, title, username) VALUES (?, ?, ?)", (message.chat.id, message.chat.title, message.chat.username))
    conn.commit()
    conn.close()


async def process_pending_giveaways():
    if not is_bot_enabled():
        return
    conn, cur = get_db()
    cur.execute("SELECT id, photo_id, description, end_time, max_winners, button_text, message_data, host_handle, prize_short FROM giveaways WHERE pending_publish=1")
    rows = cur.fetchall()
    conn.close()
    for gw_id, photo_b64, desc, end_time, max_winners, btn_text, msg_data_raw, host_handle, prize_short in rows:
        meta = json.loads(msg_data_raw or "{}")
        targets = meta.get("targets", [])
        if not targets:
            conn, cur = get_db()
            cur.execute("SELECT chat_id FROM connected_groups")
            targets = [r[0] for r in cur.fetchall()]
            conn.close()
        if photo_b64 and photo_b64.startswith("data:image"):
            raw_bytes = base64.b64decode(photo_b64.split(",", 1)[1])
        else:
            raw_bytes = generate_giveaway_banner(prize_short or desc[:16], host_handle or "@Paidsmarkets")
        caption = f"🎁 <b>PAIDSGAME GIVEAWAY</b>\n\n{html.escape(desc)}\n\n🏆 Winners: <b>{max_winners}</b>\n⏱ Ends: <code>{end_time[:16].replace('T', ' ')}</code>\nHosted by {html.escape(host_handle or '@Paidsmarkets')}"
        markup = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=btn_text or "Participate", callback_data=f"enter_gw_{gw_id}")]])
        posted = {}
        for chat_id in targets:
            try:
                file = BufferedInputFile(raw_bytes, filename=f"gw_{gw_id}.png")
                sent = await bot.send_photo(chat_id=chat_id, photo=file, caption=caption, reply_markup=markup, parse_mode="HTML")
                posted[str(chat_id)] = sent.message_id
            except Exception as e:
                logging.warning(f"Failed posting GW #{gw_id} to {chat_id}: {e}")
        conn, cur = get_db()
        cur.execute("UPDATE giveaways SET pending_publish=0, status='active', message_data=? WHERE id=?", (json.dumps(posted), gw_id))
        conn.commit()
        conn.close()


async def check_ended_giveaways():
    if not is_bot_enabled():
        return
    now_iso = datetime.now().isoformat()
    conn, cur = get_db()
    cur.execute("SELECT id, description, max_winners, message_data, forced_winner FROM giveaways WHERE status='active' AND end_time <= ?", (now_iso,))
    due = cur.fetchall()
    conn.close()
    for gw_id, desc, max_winners, msg_data_raw, forced_winner in due:
        conn, cur = get_db()
        cur.execute("SELECT username FROM giveaway_entries WHERE giveaway_id=?", (gw_id,))
        entries = [r[0] for r in cur.fetchall()]
        cur.execute("UPDATE giveaways SET status='ended' WHERE id=?", (gw_id,))
        conn.commit()
        conn.close()
        if forced_winner:
            winners_str = forced_winner
        elif entries:
            picks = random.sample(entries, min(max_winners, len(entries)))
            winners_str = ", ".join(f"@{w.lstrip('@')}" for w in picks)
        else:
            winners_str = "No participants"
        text = f"🏁 <b>GIVEAWAY #{gw_id} ENDED</b>\n\n{html.escape(desc)}\n\n🎉 <b>Winner(s):</b> {html.escape(winners_str)}"
        for chat_id in json.loads(msg_data_raw or "{}").keys():
            try:
                await bot.send_message(chat_id=int(chat_id), text=text, parse_mode="HTML")
            except Exception:
                pass


async def process_anon_posts():
    if not is_bot_enabled():
        return
    conn, cur = get_db()
    cur.execute("SELECT id, image_b64, message_text FROM anon_posts WHERE status='queued'")
    rows = cur.fetchall()
    conn.close()
    for post_id, image_b64, message_text in rows:
        caption = f"🎄 <b>Anonymous New Year Message</b>\n\n{html.escape(message_text)}\n\n— <i>Paidsgame @Paidsmarkets</i>"
        try:
            if image_b64 and image_b64.startswith("data:image"):
                raw = base64.b64decode(image_b64.split(",", 1)[1])
                await bot.send_photo(chat_id=NEW_YEAR_CHANNEL, photo=BufferedInputFile(raw, filename=f"ny_{post_id}.png"), caption=caption, parse_mode="HTML")
            else:
                await bot.send_message(chat_id=NEW_YEAR_CHANNEL, text=caption, parse_mode="HTML")
            status = "sent"
        except Exception as e:
            logging.warning(f"Anon post #{post_id} failed: {e}")
            status = "failed"
        conn, cur = get_db()
        cur.execute("UPDATE anon_posts SET status=? WHERE id=?", (status, post_id))
        conn.commit()
        conn.close()


@dp.errors()
async def global_error_handler(event: ErrorEvent):
    if "Too Many Requests" in str(event.exception):
        return
    logging.exception(event.exception)


async def main():
    if not BOT_TOKEN:
        logging.error("BOT_TOKEN environment variable is missing!")
        return
    scheduler.add_job(process_pending_giveaways, "interval", seconds=8)
    scheduler.add_job(check_ended_giveaways, "interval", seconds=30)
    scheduler.add_job(process_anon_posts, "interval", seconds=10)
    scheduler.start()
    await dp.start_polling(bot)


if __name__ == "__main__":
    keep_alive()
    asyncio.run(main())
