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
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from apscheduler.schedulers.asyncio import AsyncIOScheduler

from keep_alive import keep_alive
from banner_gen import generate_giveaway_banner

BOT_TOKEN = os.environ.get("BOT_TOKEN", "")
OWNER_ID = int(os.environ.get("OWNER_ID", os.environ.get("BOT_OWNER_ID", "6146191046")))
OWNER_USERNAME = os.environ.get("OWNER_USERNAME", "disturbor").lower()
WALLET_ADDRESS = os.environ.get("WALLET_ADDRESS", "Disturborme.ton")
MINI_APP_URL = os.environ.get("MINI_APP_URL", "https://paids-robots-market.onrender.com")
NEW_YEAR_CHANNEL = os.environ.get("NEW_YEAR_CHANNEL", "@joiwi")
STARS_PER_POST = 500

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
        CREATE TABLE IF NOT EXISTS bot_settings (key TEXT PRIMARY KEY, value TEXT);
        CREATE TABLE IF NOT EXISTS spenders (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, username TEXT, stars INTEGER, timestamp DATETIME);
        CREATE TABLE IF NOT EXISTS live_messages (chat_id INTEGER, message_id INTEGER);
        CREATE TABLE IF NOT EXISTS counted_groups (chat_id INTEGER PRIMARY KEY);
        CREATE TABLE IF NOT EXISTS connected_groups (chat_id INTEGER PRIMARY KEY, title TEXT, username TEXT);
        CREATE TABLE IF NOT EXISTS giveaways (
            id INTEGER PRIMARY KEY AUTOINCREMENT, photo_id TEXT, description TEXT, end_time DATETIME,
            max_participants INTEGER, max_winners INTEGER, button_text TEXT, status TEXT, message_data TEXT,
            sponsor_channel TEXT, created_at DATETIME, host_handle TEXT, prize_short TEXT,
            forced_winner TEXT, pending_publish INTEGER DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS giveaway_entries (giveaway_id INTEGER, user_id INTEGER, username TEXT, tickets INTEGER DEFAULT 1, referrer_id INTEGER, UNIQUE(giveaway_id, user_id));
        CREATE TABLE IF NOT EXISTS user_balances (user_id INTEGER PRIMARY KEY, username TEXT, balance REAL DEFAULT 0.0, lang TEXT DEFAULT 'en');
        CREATE TABLE IF NOT EXISTS wager_stats (user_id INTEGER PRIMARY KEY, username TEXT, games_played INTEGER DEFAULT 0, total_won REAL DEFAULT 0.0, total_lost REAL DEFAULT 0.0);
        CREATE TABLE IF NOT EXISTS orders (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, username TEXT, item_type TEXT, item_detail TEXT, cost_gram REAL, status TEXT, created_at DATETIME);
        CREATE TABLE IF NOT EXISTS nft_listings (id INTEGER PRIMARY KEY AUTOINCREMENT, owner_id INTEGER, owner_username TEXT, category TEXT, title TEXT, nft_url TEXT, image_url TEXT, price_gram REAL DEFAULT 0.0, for_sale INTEGER DEFAULT 0, created_at DATETIME);
        CREATE TABLE IF NOT EXISTS anon_posts (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, image_b64 TEXT, message_text TEXT, status TEXT, created_at DATETIME);
        CREATE TABLE IF NOT EXISTS recent_active_users (chat_id INTEGER, user_id INTEGER, username TEXT, last_seen DATETIME, PRIMARY KEY (chat_id, user_id));
        CREATE TABLE IF NOT EXISTS audit_history (id INTEGER PRIMARY KEY AUTOINCREMENT, event_type TEXT, actor_id INTEGER, actor_username TEXT, chat_id INTEGER, chat_title TEXT, amount REAL, details TEXT, created_at DATETIME);
        CREATE TABLE IF NOT EXISTS airdrops (id INTEGER PRIMARY KEY AUTOINCREMENT, creator_id INTEGER, creator_username TEXT, chat_id INTEGER, message_id INTEGER, stars_each REAL, max_claims INTEGER, status TEXT DEFAULT 'active', created_at DATETIME);
        CREATE TABLE IF NOT EXISTS airdrop_claims (airdrop_id INTEGER, user_id INTEGER, username TEXT, UNIQUE(airdrop_id, user_id));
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
    return user.id == OWNER_ID or bool(user.username and user.username.lower() == OWNER_USERNAME)


def is_bot_enabled() -> bool:
    conn, cur = get_db()
    cur.execute("SELECT value FROM bot_settings WHERE key='bot_enabled'")
    row = cur.fetchone()
    conn.close()
    return True if not row else (str(row[0]).lower() != "false")


def set_bot_enabled(enabled: bool):
    conn, cur = get_db()
    cur.execute("INSERT INTO bot_settings (key, value) VALUES ('bot_enabled', ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", ("true" if enabled else "false",))
    conn.commit()
    conn.close()


def get_setting(key: str, default: str = "") -> str:
    conn, cur = get_db()
    cur.execute("SELECT value FROM bot_settings WHERE key=?", (key,))
    row = cur.fetchone()
    conn.close()
    return row[0] if row else default


def set_setting(key: str, value: str):
    conn, cur = get_db()
    cur.execute("INSERT INTO bot_settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, value))
    conn.commit()
    conn.close()


class PowerSwitchMiddleware(BaseMiddleware):
    async def __call__(self, handler, event: TelegramObject, data: dict):
        if is_bot_enabled():
            return await handler(event, data)
        user = getattr(event, "from_user", None)
        text = (getattr(event, "text", "") or "").strip().lower()
        if is_owner(user) and (text.startswith("/bot_on") or text.startswith("/on")):
            return await handler(event, data)
        return


dp.message.middleware(PowerSwitchMiddleware())
dp.callback_query.middleware(PowerSwitchMiddleware())


class EditMediaState(StatesGroup):
    waiting_rain_video = State()
    waiting_airdrop_video = State()


class EditGwCaptionState(StatesGroup):
    waiting_caption = State()


class MakePost(StatesGroup):
    waiting_for_paragraph = State()


class MakeCustomPost(StatesGroup):
    photo = State()
    description = State()
    button_name = State()
    button_link = State()
    target_username = State()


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
    await message.reply("Bot is now OFF.")


@dp.message(Command("bot_on", "on"))
async def cmd_bot_on(message: Message):
    if not is_owner(message.from_user):
        return
    set_bot_enabled(True)
    log_history("power", message.from_user.id, message.from_user.username or "disturbor", message.chat.id, message.chat.title or "DM", 0.0, "Bot turned ON")
    await message.reply("Bot is now ON.")


@dp.message(Command("start"))
async def handle_start(message: Message):
    args = (message.text or "").split()
    user_id = message.from_user.id
    username = message.from_user.username or message.from_user.first_name

    if len(args) > 1 and args[1].startswith("airdrop_"):
        try:
            ad_id = int(args[1].split("_")[1])
        except ValueError:
            return await message.reply("Invalid airdrop link.")
        await process_airdrop_claim(message, ad_id, user_id, username)
        return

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
            cur.execute("INSERT INTO giveaway_entries (giveaway_id, user_id, username, tickets, referrer_id) VALUES (?, ?, ?, 1, NULL)", (gw_id, user_id, username))
            conn.commit()
            await message.reply(f"Entered Giveaway #{gw_id}!")
        except sqlite3.IntegrityError:
            await message.reply("You are already entered in this giveaway.")
        conn.close()
        return

    markup = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="Open Paidsgame", web_app=WebAppInfo(url=MINI_APP_URL))],
        [InlineKeyboardButton(text="Join Paidsmarkets Community!", url="https://t.me/Joiwi")],
    ])
    await message.reply(
        "Welcome to PAIDSGAME — the largest NFT user number buying star premium rain gifting marketplace.\nStart trading today.",
        reply_markup=markup,
    )
    await message.answer("Open mini app to post in @Joiwi through this bot.")


# Owner-only /topup (silent for non-owners)
admin_pending_topups = {}


@dp.message(Command("topup"))
async def cmd_topup(message: Message):
    if not is_owner(message.from_user):
        return
    parts = message.text.split(maxsplit=1)
    target_uname = parts[1].strip().lstrip("@") if len(parts) > 1 else None
    admin_pending_topups[message.from_user.id] = {"chat_id": message.chat.id, "target_uname": target_uname}
    prompt = f"Owner Topup\nTarget: @{target_uname}\nReply with Gram amount:" if target_uname else "Owner Topup\nReply with Gram amount:"
    if message.chat.type == "private":
        await message.answer(prompt)
    else:
        try:
            await bot.send_message(message.from_user.id, prompt)
        except Exception:
            pass


@dp.message(lambda m: m.chat.type == "private" and is_owner(m.from_user) and m.from_user.id in admin_pending_topups)
async def process_owner_topup_dm(message: Message):
    try:
        amount = float("".join(c for c in (message.text or "").strip() if c.isdigit() or c == "."))
    except ValueError:
        return await message.reply("Send a valid numeric amount.")
    ctx = admin_pending_topups.pop(message.from_user.id)
    target_uname = ctx.get("target_uname")
    conn, cur = get_db()
    if target_uname:
        cur.execute("SELECT user_id FROM user_balances WHERE LOWER(username)=?", (target_uname.lower(),))
        row = cur.fetchone()
        target_id = row[0] if row else -abs(hash(target_uname.lower())) % 1000000000
        cur.execute("INSERT INTO user_balances (user_id, username, balance) VALUES (?, ?, ?) ON CONFLICT(user_id) DO UPDATE SET balance = balance + excluded.balance", (target_id, target_uname, amount))
        who = f"@{target_uname}"
    else:
        target_id = message.from_user.id
        who = f"@{message.from_user.username or message.from_user.first_name}"
        cur.execute("INSERT INTO user_balances (user_id, username, balance) VALUES (?, ?, ?) ON CONFLICT(user_id) DO UPDATE SET balance = balance + excluded.balance", (target_id, who.lstrip("@"), amount))
    conn.commit()
    cur.execute("SELECT balance FROM user_balances WHERE user_id=?", (target_id,))
    new_bal = cur.fetchone()[0]
    conn.close()
    log_history("deposit", target_id, who.lstrip("@"), ctx["chat_id"], "OwnerTopup", amount, f"Owner topup to {who}")
    await message.reply(f"Credited {amount:.2f} Grams to {who}. New balance: {new_bal:.2f}")


@dp.message(Command("tip"))
async def cmd_tip(message: Message):
    if not message.reply_to_message or not message.reply_to_message.from_user:
        return await message.reply("Reply to a user with /tip <amount>")
    parts = (message.text or "").split()
    if len(parts) < 2:
        return await message.reply("Usage: /tip <amount>")
    try:
        amount = float("".join(c for c in parts[1] if c.isdigit() or c == "."))
    except ValueError:
        return await message.reply("Invalid amount.")
    sender = message.from_user
    target = message.reply_to_message.from_user
    if sender.id == target.id:
        return await message.reply("Cannot tip yourself.")
    conn, cur = get_db()
    cur.execute("SELECT balance FROM user_balances WHERE user_id=?", (sender.id,))
    bal = float(cur.fetchone()[0]) if cur.fetchone() else 0.0
    if not is_owner(sender) and bal < amount:
        conn.close()
        return await message.reply(f"Insufficient balance ({bal:.2f}).")
    if not is_owner(sender):
        cur.execute("UPDATE user_balances SET balance = balance - ? WHERE user_id=?", (amount, sender.id))
    cur.execute("INSERT INTO user_balances (user_id, username, balance) VALUES (?, ?, ?) ON CONFLICT(user_id) DO UPDATE SET balance = balance + ?", (target.id, target.username or target.first_name, amount, amount))
    conn.commit()
    conn.close()
    log_history("tip", sender.id, sender.username or sender.first_name, message.chat.id, message.chat.title or "DM", amount, f"Tipped @{target.username or target.first_name}")
    await message.reply(f"@{sender.username or sender.first_name} tipped {amount:.2f} to @{target.username or target.first_name}!")


@dp.message(Command("invest"))
async def cmd_invest(message: Message):
    if not is_owner(message.from_user):
        return
    conn, cur = get_db()
    cur.execute("SELECT username, SUM(stars) as total FROM spenders GROUP BY LOWER(username) ORDER BY total DESC LIMIT 10")
    rows = cur.fetchall()
    conn.close()
    if not rows:
        return await message.reply("No spenders yet.")
    text = "Top Spenders:\n" + "\n".join(f"{i}. @{r[0]} — {r[1]} Stars" for i, r in enumerate(rows, 1))
    await message.reply(text)


@dp.message(Command("editrain"))
async def cmd_editrain(message: Message, state: FSMContext):
    if not is_owner(message.from_user) or message.chat.type != "private":
        return
    await state.set_state(EditMediaState.waiting_rain_video)
    await message.reply("Send the video for /rain:")


@dp.message(F.chat.type == "private", EditMediaState.waiting_rain_video, F.video)
async def save_rain_video(message: Message, state: FSMContext):
    if not is_owner(message.from_user):
        return
    set_setting("rain_video_id", message.video.file_id)
    await state.clear()
    await message.reply("Rain video saved.")


@dp.message(Command("editairdrop"))
async def cmd_editairdrop(message: Message, state: FSMContext):
    if not is_owner(message.from_user) or message.chat.type != "private":
        return
    await state.set_state(EditMediaState.waiting_airdrop_video)
    await message.reply("Send the video for /airdrop:")


@dp.message(F.chat.type == "private", EditMediaState.waiting_airdrop_video, F.video)
async def save_airdrop_video(message: Message, state: FSMContext):
    if not is_owner(message.from_user):
        return
    set_setting("airdrop_video_id", message.video.file_id)
    await state.clear()
    await message.reply("Airdrop video saved.")


@dp.message(Command("rain"))
async def cmd_rain(message: Message):
    if message.chat.type not in {"group", "supergroup"}:
        return await message.reply("Use /rain inside a group.")
    parts = (message.text or "").split()
    if len(parts) < 3:
        return await message.reply("Usage: /rain <count> <stars>")
    try:
        count = max(1, min(20, int(parts[1])))
        stars_each = float(parts[2])
        if stars_each <= 0:
            raise ValueError()
    except ValueError:
        return await message.reply("Invalid numbers.")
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
        return await message.reply(f"Current balance: {current_bal:.2f}. Top up in Mini App to rain.", reply_markup=markup)

    cutoff = (datetime.now() - timedelta(hours=24)).isoformat()
    cur.execute("SELECT user_id, username FROM recent_active_users WHERE chat_id=? AND user_id != ? AND last_seen >= ? ORDER BY last_seen DESC LIMIT 50", (message.chat.id, sender.id, cutoff))
    pool = cur.fetchall()
    if not pool:
        cur.execute("SELECT user_id, username FROM recent_active_users WHERE chat_id=? AND user_id != ? LIMIT 50", (message.chat.id, sender.id))
        pool = cur.fetchall()
    if not pool:
        conn.close()
        return await message.reply("No recently active members found.")

    picked = random.sample(pool, min(count, len(pool)))
    if not owner_bypass:
        cur.execute("INSERT INTO user_balances (user_id, username, balance) VALUES (?, ?, ?) ON CONFLICT(user_id) DO UPDATE SET balance = balance - ?", (sender.id, sender_uname, current_bal - total_needed, total_needed))
    for uid, uname in picked:
        cur.execute("INSERT INTO user_balances (user_id, username, balance) VALUES (?, ?, ?) ON CONFLICT(user_id) DO UPDATE SET balance = balance + ?", (uid, uname, stars_each, stars_each))
    conn.commit()
    conn.close()

    mentions = ", ".join(f"@{u.lstrip('@')}" for _, u in picked)
    stars_display = int(stars_each) if stars_each.is_integer() else stars_each
    rain_msg = (
        f'<tg-emoji emoji-id="6140901831313728584">⭐</tg-emoji> <b>Stars Rain!</b>\n'
        f'@{html.escape(sender_uname)} rained <b>{stars_display}</b> '
        f'<tg-emoji emoji-id="6140867699208627268">⭐</tg-emoji> each on {len(picked)} active members:\n'
        f'{html.escape(mentions)}'
    )
    rain_video = get_setting("rain_video_id")
    if rain_video:
        await message.reply_video(video=rain_video, caption=rain_msg, parse_mode="HTML")
    else:
        await message.reply(rain_msg, parse_mode="HTML")
    chat_label = f"@{message.chat.username}" if message.chat.username else (message.chat.title or str(message.chat.id))
    log_history("rain", sender.id, sender_uname, message.chat.id, chat_label, total_needed, f"{stars_display} each to {mentions}")


@dp.message(Command("airdrop"))
async def cmd_airdrop(message: Message):
    parts = (message.text or "").split()
    if len(parts) < 3:
        return await message.reply("Usage: /airdrop <people> <stars>")
    try:
        max_claims = max(1, min(100, int(parts[1])))
        stars_each = float(parts[2])
        if stars_each <= 0:
            raise ValueError()
    except ValueError:
        return await message.reply("Invalid numbers.")
    sender = message.from_user
    sender_uname = sender.username or sender.first_name or str(sender.id)
    owner_bypass = is_owner(sender)
    total_needed = max_claims * stars_each

    conn, cur = get_db()
    cur.execute("SELECT balance FROM user_balances WHERE user_id=?", (sender.id,))
    row = cur.fetchone()
    current_bal = float(row[0]) if row else 0.0
    if not owner_bypass and current_bal < total_needed:
        conn.close()
        return await message.reply(f"Current balance: {current_bal:.2f}. Top up in Mini App first.")
    if not owner_bypass:
        cur.execute("UPDATE user_balances SET balance = balance - ? WHERE user_id=?", (total_needed, sender.id))
    cur.execute(
        "INSERT INTO airdrops (creator_id, creator_username, chat_id, message_id, stars_each, max_claims, status, created_at) VALUES (?, ?, ?, 0, ?, ?, 'active', ?)",
        (sender.id, sender_uname, message.chat.id, stars_each, max_claims, datetime.now().isoformat()),
    )
    ad_id = cur.lastrowid
    conn.commit()
    conn.close()

    stars_disp = int(stars_each) if stars_each.is_integer() else stars_each
    bot_me = await bot.get_me()
    claim_url = f"https://t.me/{bot_me.username}?start=airdrop_{ad_id}"
    caption = (
        f'<tg-emoji emoji-id="6140901831313728584">⭐</tg-emoji> Stars Airdrop\n\n'
        f'<b>@{html.escape(sender_uname)}</b> is gifting <b>{stars_disp}</b> '
        f'<tg-emoji emoji-id="6140867699208627268">⭐</tg-emoji> each to <b>{max_claims}</b> people.'
    )
    markup = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="Claim Airdrop", url=claim_url)]])
    ad_video = get_setting("airdrop_video_id")
    sent = await (message.reply_video(video=ad_video, caption=caption, reply_markup=markup, parse_mode="HTML") if ad_video else message.reply(caption, reply_markup=markup, parse_mode="HTML"))
    conn, cur = get_db()
    cur.execute("UPDATE airdrops SET message_id=? WHERE id=?", (sent.message_id, ad_id))
    conn.commit()
    conn.close()


async def process_airdrop_claim(message: Message, ad_id: int, user_id: int, username: str):
    conn, cur = get_db()
    cur.execute("SELECT chat_id, message_id, stars_each, max_claims, status FROM airdrops WHERE id=?", (ad_id,))
    ad = cur.fetchone()
    if not ad or ad[4] != "active":
        conn.close()
        return await message.reply("This airdrop is already claimed.")
    chat_id, msg_id, stars_each, max_claims, _ = ad
    try:
        cur.execute("INSERT INTO airdrop_claims (airdrop_id, user_id, username) VALUES (?, ?, ?)", (ad_id, user_id, username))
    except sqlite3.IntegrityError:
        conn.close()
        return await message.reply("You already claimed this airdrop.")
    cur.execute("INSERT INTO user_balances (user_id, username, balance) VALUES (?, ?, ?) ON CONFLICT(user_id) DO UPDATE SET balance = balance + ?", (user_id, username, stars_each, stars_each))
    cur.execute("SELECT COUNT(*) FROM airdrop_claims WHERE airdrop_id=?", (ad_id,))
    done = cur.fetchone()[0] >= max_claims
    if done:
        cur.execute("UPDATE airdrops SET status='claimed' WHERE id=?", (ad_id,))
    conn.commit()
    conn.close()
    await message.reply(f"Claimed {stars_each:g} Stars!")
    if done and msg_id:
        claimed_text = 'An airdrop is claimed <tg-emoji emoji-id="6141043182982407614">🎁</tg-emoji>'
        try:
            await bot.edit_message_caption(chat_id=chat_id, message_id=msg_id, caption=claimed_text, parse_mode="HTML")
        except Exception:
            try:
                await bot.edit_message_text(chat_id=chat_id, message_id=msg_id, text=claimed_text, parse_mode="HTML")
            except Exception:
                pass


@dp.message(Command("history"))
async def cmd_history(message: Message):
    if not is_owner(message.from_user):
        return
    conn, cur = get_db()
    cur.execute("SELECT event_type, actor_username, chat_title, amount, details, created_at FROM audit_history ORDER BY id DESC LIMIT 25")
    rows = cur.fetchall()
    conn.close()
    if not rows:
        return await message.reply("No history yet.")
    lines = ["<b>@disturbor History</b>\n"] + [
        f"• <b>{html.escape(ev.upper())}</b> @{html.escape(str(actor))} {amt:.2f} ({html.escape(str(chat))}) — {html.escape(str(details))}"
        for ev, actor, chat, amt, details, _ in rows
    ]
    await message.reply("\n".join(lines), parse_mode="HTML")


@dp.message(Command("chatib"))
async def cmd_chatib(message: Message):
    conn, cur = get_db()
    cur.execute("SELECT actor_username, SUM(amount) as total_stars, COUNT(*) as rains FROM audit_history WHERE event_type='rain' GROUP BY LOWER(actor_username) ORDER BY total_stars DESC LIMIT 10")
    rainers = cur.fetchall()
    conn.close()
    lines = ["<b>Chatib — Rainers & Upgrade Table</b>\n"]
    for i, (u, s, c) in enumerate(rainers, 1):
        lines.append(f"{i}. @{html.escape(str(u))} — <b>{s:.0f}</b> Stars ({c})")
    lines.append("\n<code>Upgrade Name   | Stars | Notes</code>")
    for name, price, note in UPGRADE_TABLE:
        lines.append(f"<code>{name:<14} | {price:<5} | {note}</code>")
    await message.reply("\n".join(lines), parse_mode="HTML")


@dp.callback_query(F.data.startswith("gw_reroll_"))
async def cb_gw_reroll(callback: CallbackQuery):
    if not is_owner(callback.from_user):
        return await callback.answer("Owner only.", show_alert=True)
    gw_id = int(callback.data.split("_")[2])
    conn, cur = get_db()
    cur.execute("SELECT description, max_winners FROM giveaways WHERE id=?", (gw_id,))
    gw = cur.fetchone()
    cur.execute("SELECT username FROM giveaway_entries WHERE giveaway_id=?", (gw_id,))
    entries = [r[0] for r in cur.fetchall()]
    conn.close()
    if not gw or not entries:
        return await callback.answer("No entries.", show_alert=True)
    picks = random.sample(entries, min(gw[1], len(entries)))
    await callback.message.edit_text(f"🏁 <b>GIVEAWAY #{gw_id} (REROLLED)</b>\n\n{html.escape(gw[0])}\n\n🎉 Winners: {', '.join('@'+u for u in picks)}", reply_markup=callback.message.reply_markup, parse_mode="HTML")


@dp.callback_query(F.data.startswith("gw_extend_"))
async def cb_gw_extend(callback: CallbackQuery):
    if not is_owner(callback.from_user):
        return await callback.answer("Owner only.", show_alert=True)
    gw_id = int(callback.data.split("_")[2])
    new_end = (datetime.now() + timedelta(hours=1)).isoformat()
    conn, cur = get_db()
    cur.execute("UPDATE giveaways SET status='active', end_time=? WHERE id=?", (new_end, gw_id))
    conn.commit()
    conn.close()
    await callback.answer("Extended +1 hour!", show_alert=True)


@dp.callback_query(F.data.startswith("gw_editcap_"))
async def cb_gw_editcap(callback: CallbackQuery, state: FSMContext):
    if not is_owner(callback.from_user):
        return await callback.answer("Owner only.", show_alert=True)
    gw_id = int(callback.data.split("_")[2])
    await state.update_data(edit_gw_id=gw_id)
    await state.set_state(EditGwCaptionState.waiting_caption)
    await callback.answer("Send new caption.")


@dp.message(EditGwCaptionState.waiting_caption)
async def save_gw_caption(message: Message, state: FSMContext):
    if not is_owner(message.from_user):
        return
    data = await state.get_data()
    conn, cur = get_db()
    cur.execute("UPDATE giveaways SET description=? WHERE id=?", (message.text, data["edit_gw_id"]))
    conn.commit()
    conn.close()
    await state.clear()
    await message.reply("Caption updated.")


NFT_LINK_RE = re.compile(r"(https?://(?:t\.me/nft/|fragment\.com/(?:username|number)/)[^\s]+)", re.IGNORECASE)


@dp.message(F.chat.type == "private", F.text.regexp(NFT_LINK_RE))
async def handle_nft_link(message: Message):
    url = NFT_LINK_RE.search(message.text).group(1)
    if "t.me/nft/" in url.lower():
        category, title = "gift", url.rstrip("/").split("/")[-1]
    elif "/username/" in url.lower():
        category, title = "username", "@" + url.rstrip("/").split("/")[-1]
    else:
        category, title = "number", "+" + url.rstrip("/").split("/")[-1]
    conn, cur = get_db()
    cur.execute("INSERT INTO nft_listings (owner_id, owner_username, category, title, nft_url, image_url, price_gram, for_sale, created_at) VALUES (?, ?, ?, ?, ?, '', 0.0, 0, ?)", (message.from_user.id, message.from_user.username or message.from_user.first_name, category, title, url, datetime.now().isoformat()))
    conn.commit()
    conn.close()
    await message.reply(f"Imported {html.escape(title)} into your Storage.", parse_mode="HTML")


@dp.message(F.chat.type.in_({"group", "supergroup"}))
async def track_group_messages(message: Message):
    record_recent_active(message.chat.id, message.from_user)
    conn, cur = get_db()
    cur.execute("INSERT OR REPLACE INTO connected_groups (chat_id, title, username) VALUES (?, ?, ?)", (message.chat.id, message.chat.title, message.chat.username))
    if message.from_user and not message.from_user.is_bot and not (message.text or "").startswith("/"):
        cur.execute("SELECT 1 FROM counted_groups WHERE chat_id=?", (message.chat.id,))
        if cur.fetchone():
            cur.execute("INSERT INTO spenders (user_id, username, stars, timestamp) VALUES (?, ?, ?, ?)", (message.from_user.id, message.from_user.username or message.from_user.first_name, STARS_PER_POST, datetime.now()))
    conn.commit()
    conn.close()


async def process_pending_giveaways():
    if not is_bot_enabled():
        return
    conn, cur = get_db()
    cur.execute("SELECT id, photo_id, description, end_time, max_winners, button_text, message_data, host_handle, prize_short, sponsor_channel FROM giveaways WHERE pending_publish=1")
    rows = cur.fetchall()
    conn.close()
    for gw_id, photo_b64, desc, end_time, max_winners, btn_text, msg_data_raw, host_handle, prize_short, sponsor in rows:
        targets = json.loads(msg_data_raw or "{}").get("targets", [])
        posted = {}
        for target in targets:
            try:
                chat_obj = await bot.get_chat(int(target) if str(target).lstrip("-").isdigit() else f"@{str(target).lstrip('@')}")
                if photo_b64 and photo_b64.startswith("data:image"):
                    raw_bytes = base64.b64decode(photo_b64.split(",", 1)[1])
                else:
                    raw_bytes = generate_giveaway_banner(prize_short or desc[:16], host_handle or f"@{chat_obj.username or 'Paidsmarkets'}")
                caption = f"🎁 <b>PAIDSGAME GIVEAWAY</b>\n\n{html.escape(desc)}\n🏆 Winners: <b>{max_winners}</b>" + (f"\nJoin: {html.escape(sponsor)}" if sponsor and sponsor != "none" else "")
                markup = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=btn_text or "Participate", callback_data=f"enter_gw_{gw_id}")]])
                sent = await bot.send_photo(chat_id=chat_obj.id, photo=BufferedInputFile(raw_bytes, filename=f"gw_{gw_id}.png"), caption=caption, reply_markup=markup, parse_mode="HTML")
                posted[str(chat_obj.id)] = sent.message_id
            except Exception as e:
                logging.warning(f"GW publish failed for {target}: {e}")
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
        winners_str = forced_winner or (", ".join(f"@{w.lstrip('@')}" for w in random.sample(entries, min(max_winners, len(entries)))) if entries else "No participants")
        markup = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🔄 Reroll", callback_data=f"gw_reroll_{gw_id}"), InlineKeyboardButton(text="⏳ +1 Hour", callback_data=f"gw_extend_{gw_id}")],
            [InlineKeyboardButton(text="✏️ Edit Caption", callback_data=f"gw_editcap_{gw_id}")],
        ])
        for chat_id in json.loads(msg_data_raw or "{}").keys():
            try:
                await bot.send_message(chat_id=int(chat_id), text=f"🏁 <b>GIVEAWAY #{gw_id} ENDED</b>\n\n{html.escape(desc)}\n\n🎉 Winners: {html.escape(winners_str)}", reply_markup=markup, parse_mode="HTML")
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
        except Exception:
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
        logging.error("BOT_TOKEN missing")
        return
    scheduler.add_job(process_pending_giveaways, "interval", seconds=5)
    scheduler.add_job(check_ended_giveaways, "interval", seconds=30)
    scheduler.add_job(process_anon_posts, "interval", seconds=10)
    scheduler.start()
    await dp.start_polling(bot)


if __name__ == "__main__":
    keep_alive()
    asyncio.run(main())
