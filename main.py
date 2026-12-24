import asyncio
import sqlite3
import logging
import html
import random
import json
from datetime import datetime, timedelta
from aiogram import Bot, Dispatcher, F
from aiogram.types import (
    InlineQuery,
    InlineQueryResultCachedPhoto,
    InlineQueryResultArticle,
    InputTextMessageContent,
    Message,
    ErrorEvent,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
    CallbackQuery,
    WebAppInfo,
)
from aiogram.filters import Command
from aiogram.exceptions import TelegramBadRequest
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from apscheduler.schedulers.asyncio import AsyncIOScheduler

from config import (
    ADMIN_USERNAMES,
    APP_URL,
    BOT_TOKEN,
    COMMUNITY_URL,
    OWNER_ID,
    STARS_PER_POST,
)
from db import add_rain_stars, atomic_adjust_gram_balance, clear_all_demo_stars, get_db, get_setting, init_db, log_history, set_setting
from keep_alive import keep_alive
from services import check_rate_limit, fetch_nft_metadata, get_live_prices, sync_fragment_gifts_cache, sync_marketapp_rent_cache

if not BOT_TOKEN:
    logging.warning("BOT_TOKEN is empty! Set BOT_TOKEN in Render environment variables.")

logging.basicConfig(level=logging.INFO)
bot = Bot(token=BOT_TOKEN or "0:invalid")
dp = Dispatcher()
scheduler = AsyncIOScheduler()

# init_db() already executed once by keep_alive import


# FSM States (all original states + rain/airdrop video editors)
class MakePost(StatesGroup):
    waiting_for_paragraph = State()


class MakeCustomPost(StatesGroup):
    photo = State()
    description = State()
    button_name = State()
    button_link = State()
    target_username = State()


class MakeGiveaway(StatesGroup):
    photo = State()
    desc = State()
    duration = State()
    participants = State()
    winners = State()
    button_name = State()
    button_color = State()
    sponsor = State()
    target_group = State()


class RepostGiveaway(StatesGroup):
    waiting_for_target = State()


class EditGiveaway(StatesGroup):
    waiting_for_id = State()
    waiting_for_field = State()
    waiting_for_new_value = State()


class WithdrawFlow(StatesGroup):
    waiting_for_wallet = State()


class ManageBalance(StatesGroup):
    waiting_for_target = State()
    waiting_for_new_balance = State()


class EditMedia(StatesGroup):
    waiting_rain_video = State()
    waiting_airdrop_video = State()


class NoticeBroadcast(StatesGroup):
    waiting_message = State()
    waiting_button_name = State()
    waiting_button_link = State()


def is_admin(user):
    if not user:
        return False
    if user.id == OWNER_ID:
        return True
    if user.username and user.username.lower() in ADMIN_USERNAMES:
        return True
    return False


def is_disturbor_dm(message: Message) -> bool:
    if not message.from_user or message.chat.type != "private":
        return False
    if message.from_user.id == OWNER_ID:
        return True
    return bool(message.from_user.username and message.from_user.username.lower() == "disturbor")


def is_under_maintenance(user) -> bool:
    return get_setting("maintenance_mode", "0") == "1" and not is_admin(user)


def start_markup():
    url = APP_URL if APP_URL.startswith("https://") else "https://paids-robots-market.onrender.com"
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="Open Paidsgame", web_app=WebAppInfo(url=url))],
            [InlineKeyboardButton(text="Join Paidsmarkets Community!", url=COMMUNITY_URL)],
        ]
    )


def apply_premium_emojis(text):
    emoji_replacements = {
        "🎉": "5461151367559141950",
        "✅": "5850633746583129853",
        "❗️": "5274099962655816924",
        "🔥": "5397751602956239123",
        "📢": "5197304993920616826",
        "⚠️": "5420323339723881652",
    }
    for standard_emoji, premium_id in emoji_replacements.items():
        text = text.replace(standard_emoji, f'<tg-emoji emoji-id="{premium_id}">{standard_emoji}</tg-emoji>')
    return text


CHAT_BAL_EMOJI = '<tg-emoji emoji-id="5996699030199997602">💎</tg-emoji>'
PAIDHAT_CHANNEL = "@Paidhat"


def fmt_chat_bal(amount: float) -> str:
    return f"{amount:.2f} {CHAT_BAL_EMOJI}"


async def log_to_paidhat(text_html: str):
    try:
        ts = datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC")
        await bot.send_message(PAIDHAT_CHANNEL, f"{text_html}\n<i>{ts}</i>", parse_mode="HTML", disable_web_page_preview=True)
    except Exception:
        pass


def format_stars(amount):
    if amount >= 1000:
        return f"{amount // 1000}k" if amount % 1000 == 0 else f"{amount / 1000:.1f}k"
    return str(amount)


def generate_leaderboard_text():
    conn, cursor = get_db()
    cursor.execute("SELECT username, SUM(stars) as total FROM spenders GROUP BY LOWER(username) ORDER BY total DESC LIMIT 10")
    all_time = cursor.fetchall()
    one_week_ago = datetime.now() - timedelta(days=7)
    cursor.execute("SELECT username, SUM(stars) as total FROM spenders WHERE timestamp >= ? GROUP BY LOWER(username) ORDER BY total DESC LIMIT 1", (one_week_ago,))
    this_week = cursor.fetchone()
    conn.close()
    msg = "❗️Top spenders ⚠️\n@Paidsrobot to check your rank.📢\n\nAll time:\n"
    if not all_time:
        msg += "Nobody yet!\n"
    else:
        for index, row in enumerate(all_time, start=1):
            uname = html.escape(str(row[0]))
            stars = format_stars(row[1])
            emoji = ' <tg-emoji emoji-id="5008457489528652800">⭐️</tg-emoji>🔥' if index == 1 else ""
            msg += f'{index}. @{uname} ({stars} Stars <tg-emoji emoji-id="5030538831225422917">⭐️</tg-emoji>){emoji}\n'
    msg += "\nThis week #1. "
    msg += f"@{html.escape(str(this_week[0]))} ({format_stars(this_week[1])} Stars)\n\n" if this_week else "Nobody yet!\n\n"
    msg += "⚠ Every week the #1 spender gets a free Advertisement in @Joiwi ✅ ⚠️"
    return apply_premium_emojis(msg)


async def update_live_messages():
    conn, cursor = get_db()
    cursor.execute("SELECT chat_id, message_id FROM live_messages")
    messages = cursor.fetchall()
    conn.close()
    if not messages:
        return
    new_text = generate_leaderboard_text()
    for chat_id, msg_id in messages:
        try:
            await bot.edit_message_text(chat_id=chat_id, message_id=msg_id, text=new_text, parse_mode="HTML")
        except TelegramBadRequest as e:
            if "message to edit not found" in str(e).lower() or "message can't be edited" in str(e).lower():
                c_conn, c_cursor = get_db()
                c_cursor.execute("DELETE FROM live_messages WHERE chat_id=? AND message_id=?", (chat_id, msg_id))
                c_conn.commit()
                c_conn.close()
        except Exception:
            pass


# --- NEW: RAIN & AIRDROP VIDEO EDITORS (OWNER DM) ---
@dp.message(F.chat.type == "private", Command("editrain"))
async def cmd_edit_rain(message: Message, state: FSMContext):
    if not is_disturbor_dm(message):
        return
    await state.set_state(EditMedia.waiting_rain_video)
    await message.reply("Send the **video or GIF** to show whenever someone runs `/rain` (or type `clear` to remove).", parse_mode="Markdown")


@dp.message(F.chat.type == "private", EditMedia.waiting_rain_video)
async def save_rain_video(message: Message, state: FSMContext):
    if not is_disturbor_dm(message):
        return
    if message.text and message.text.strip().lower() == "clear":
        set_setting("rain_video_id", "")
        await state.clear()
        return await message.reply("Rain video cleared.")
    file_id = message.video.file_id if message.video else (message.animation.file_id if message.animation else None)
    if not file_id:
        return await message.reply("Please send a video or GIF.")
    set_setting("rain_video_id", file_id)
    await state.clear()
    await message.reply("Rain video saved!")


@dp.message(F.chat.type == "private", Command("editairdrop"))
async def cmd_edit_airdrop(message: Message, state: FSMContext):
    if not is_disturbor_dm(message):
        return
    await state.set_state(EditMedia.waiting_airdrop_video)
    await message.reply("Send the **video or GIF** to show whenever someone runs `/airdrop` (or type `clear` to remove).", parse_mode="Markdown")


@dp.message(F.chat.type == "private", EditMedia.waiting_airdrop_video)
async def save_airdrop_video(message: Message, state: FSMContext):
    if not is_disturbor_dm(message):
        return
    if message.text and message.text.strip().lower() == "clear":
        set_setting("airdrop_video_id", "")
        await state.clear()
        return await message.reply("Airdrop video cleared.")
    file_id = message.video.file_id if message.video else (message.animation.file_id if message.animation else None)
    if not file_id:
        return await message.reply("Please send a video or GIF.")
    set_setting("airdrop_video_id", file_id)
    await state.clear()
    await message.reply("Airdrop video saved!")


# --- /DEMO MODE TOGGLE (OWNER ONLY) ---
@dp.message(Command("demo"))
async def cmd_demo(message: Message):
    if not is_admin(message.from_user):
        return
    parts = (message.text or "").split()
    cur = get_setting("demo_mode", "0") == "1"
    if len(parts) > 1 and parts[1].lower() in ("on", "1", "true"):
        new_val = True
    elif len(parts) > 1 and parts[1].lower() in ("off", "0", "false"):
        new_val = False
    else:
        new_val = not cur
    set_setting("demo_mode", "1" if new_val else "0")
    if cur and not new_val:
        clear_all_demo_stars()
        return await message.reply("🧪 <b>Demo Mode OFF</b> — all demo stars have been automatically removed!", parse_mode="HTML")
    await message.reply(f"🧪 <b>Demo Mode {'ON' if new_val else 'OFF'}</b>", parse_mode="HTML")


# --- WITHDRAW CHECK / USER YES-NO / FINAL OWNER ACCEPT OR REJECT ---
@dp.callback_query(F.data.startswith("wd_user_"))
async def handle_withdraw_user_cb(cb: CallbackQuery):
    parts = cb.data.split("_")
    decision = parts[2]  # yes / no
    req_id = int(parts[3])
    conn, cursor = get_db()
    cursor.execute("SELECT * FROM withdraw_requests WHERE id=?", (req_id,))
    req = cursor.fetchone()
    if not req:
        conn.close()
        return await cb.answer("Request not found.", show_alert=True)
    if cb.from_user.id != int(req["user_id"]):
        conn.close()
        return await cb.answer("This confirmation is not for you.", show_alert=True)
    if req["status"] not in ("pending", "checking"):
        conn.close()
        return await cb.answer(f"Already {req['status']}.", show_alert=True)

    amt = float(req["amount_gram"])
    wallet = req["wallet_address"]
    uname = (req["username"] or str(req["user_id"])).lstrip("@")

    if decision == "yes":
        cursor.execute("UPDATE withdraw_requests SET status='user_confirmed' WHERE id=?", (req_id,))
        conn.commit()
        conn.close()
        log_history(int(req["user_id"]), uname, "withdraw user confirmed", f"-> {wallet[:20]}...", f"{amt:g}")
        await cb.message.edit_text(
            f"✅ Confirmed! Your withdrawal request (#{req_id}) for <b>{amt:g}</b> to <code>{wallet}</code> has been sent to the owner for final payment.",
            parse_mode="HTML",
            reply_markup=None,
        )
        final_kb = InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text="✅ Yes (Mark Paid)", callback_data=f"wd_confirm_{req_id}"),
            InlineKeyboardButton(text="❌ Reject", callback_data=f"wd_reject_{req_id}"),
        ]])
        try:
            await bot.send_message(
                OWNER_ID,
                f"✅ <b>User Confirmed Withdraw #{req_id}!</b>\n"
                f"User: @{uname} (<code>{req['user_id']}</code>)\n"
                f"Amount: <b>{amt:g}</b>\n"
                f"Wallet: <code>{wallet}</code>\n\n"
                f"Tap <b>Yes (Mark Paid)</b> after you pay, or <b>Reject</b> to refund.",
                parse_mode="HTML",
                reply_markup=final_kb,
            )
        except Exception:
            pass
        await cb.answer("Confirmed!")
    else:
        cursor.execute(
            "UPDATE withdraw_requests SET status='rejected', confirmed_at=? WHERE id=?",
            (datetime.utcnow().isoformat(), req_id),
        )
        conn.commit()
        conn.close()
        atomic_adjust_gram_balance(int(req["user_id"]), uname, amt)
        log_history(int(req["user_id"]), uname, "withdraw cancelled by user", "Refunded to balance", f"+{amt:g}")
        await cb.message.edit_text(
            f"❌ Withdrawal cancelled. Your funds (<b>{amt:g}</b>) are still in the bot.",
            parse_mode="HTML",
            reply_markup=None,
        )
        try:
            await bot.send_message(
                OWNER_ID,
                f"❌ User @{uname} tapped <b>No</b> on Withdraw #{req_id} ({amt:g}). Funds refunded to their bot balance.",
                parse_mode="HTML",
            )
        except Exception:
            pass
        await cb.answer("Cancelled & refunded.")


@dp.callback_query(F.data.startswith("wd_"))
async def handle_withdraw_cb(cb: CallbackQuery):
    if not is_admin(cb.from_user):
        return await cb.answer("Owner only!", show_alert=True)
    parts = cb.data.split("_")
    action = parts[1]  # check / confirm / reject
    req_id = int(parts[2])
    conn, cursor = get_db()
    cursor.execute("SELECT * FROM withdraw_requests WHERE id=?", (req_id,))
    req = cursor.fetchone()
    if not req:
        conn.close()
        return await cb.answer("Request not found", show_alert=True)
    if req["status"] in ("confirmed", "rejected"):
        conn.close()
        return await cb.answer(f"Already {req['status']}", show_alert=True)

    amt = float(req["amount_gram"])
    wallet = req["wallet_address"]
    uid = int(req["user_id"])
    uname = (req["username"] or str(uid)).lstrip("@")

    if action == "check":
        cursor.execute("UPDATE withdraw_requests SET status='checking' WHERE id=?", (req_id,))
        conn.commit()
        conn.close()
        user_kb = InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text="✅ Yes", callback_data=f"wd_user_yes_{req_id}"),
            InlineKeyboardButton(text="❌ No", callback_data=f"wd_user_no_{req_id}"),
        ]])
        try:
            await bot.send_message(
                uid,
                f"🔍 <b>Confirm Withdrawal #{req_id}</b>\n\n"
                f"Are you sure you want to send <b>{amt:g}</b> to this wallet address?\n"
                f"<code>{wallet}</code>",
                parse_mode="HTML",
                reply_markup=user_kb,
            )
            await cb.message.edit_text(
                (cb.message.text or "") + "\n\n🔍 Sent confirmation check DM to user. Waiting for Yes/No...",
                reply_markup=cb.message.reply_markup,
            )
            await cb.answer("Check message sent to user!")
        except Exception:
            await cb.answer("Could not DM user (bot not started/blocked).", show_alert=True)
    elif action == "confirm":
        cursor.execute(
            "UPDATE withdraw_requests SET status='confirmed', confirmed_at=? WHERE id=?",
            (datetime.utcnow().isoformat(), req_id),
        )
        conn.commit()
        conn.close()
        log_history(uid, uname, "withdraw confirmed", f"-> {wallet[:20]}...", f"{amt:.4f}")
        await log_to_paidhat(
            f"✅ <b>Withdraw Confirmed (#{req_id})</b>\n"
            f"User: @{uname}\n"
            f"Amount: <b>{amt:.4f}</b>\n"
            f"Wallet: <code>{wallet}</code>"
        )
        try:
            await bot.send_message(
                uid,
                f"✅ <b>Your withdraw of {amt:g} is confirmed and sent!</b>\nWallet: <code>{wallet}</code>",
                parse_mode="HTML",
            )
        except Exception:
            pass
        await cb.message.edit_text((cb.message.text or "") + "\n\n✅ CONFIRMED & PAID", reply_markup=None)
        await cb.answer("Confirmed!")
    else:
        cursor.execute(
            "UPDATE withdraw_requests SET status='rejected', confirmed_at=? WHERE id=?",
            (datetime.utcnow().isoformat(), req_id),
        )
        conn.commit()
        conn.close()
        atomic_adjust_gram_balance(uid, uname, amt)
        log_history(uid, uname, "withdraw rejected", "Refunded to balance", f"+{amt:.4f}")
        try:
            await bot.send_message(
                uid,
                f"❌ Your withdrawal (#{req_id}) for <b>{amt:g}</b> was rejected and your funds are still in the bot.",
                parse_mode="HTML",
            )
        except Exception:
            pass
        await cb.message.edit_text((cb.message.text or "") + "\n\n❌ REJECTED & REFUNDED", reply_markup=None)
        await cb.answer("Rejected & refunded.")


@dp.callback_query(F.data.startswith("ord_"))
async def handle_order_fulfill_cb(cb: CallbackQuery):
    if not is_admin(cb.from_user):
        return await cb.answer("Owner only!", show_alert=True)
    parts = cb.data.split("_")
    action = parts[1]  # done / refund
    order_id = int(parts[2])
    conn, cursor = get_db()
    cursor.execute("SELECT * FROM market_orders WHERE id=?", (order_id,))
    ord_row = cursor.fetchone()
    if not ord_row:
        conn.close()
        return await cb.answer("Order not found", show_alert=True)
    if ord_row["status"] in ("completed", "failed"):
        conn.close()
        return await cb.answer(f"Already {ord_row['status']}", show_alert=True)
    if action == "done":
        cursor.execute("UPDATE market_orders SET status='completed' WHERE id=?", (order_id,))
        conn.commit()
        conn.close()
        try:
            await bot.send_message(int(ord_row["user_id"]), f"✅ Your order #{order_id} (<b>{ord_row['item_title']}</b>) is completed!", parse_mode="HTML")
        except Exception:
            pass
        await cb.message.edit_text((cb.message.text or "") + "\n\n✅ COMPLETED", reply_markup=None)
        await cb.answer("Marked completed!")
    else:
        cursor.execute("UPDATE market_orders SET status='failed' WHERE id=?", (order_id,))
        cursor.execute(
            "UPDATE user_wallets SET gram_balance=ROUND(gram_balance + ?, 6), updated_at=? WHERE user_id=?",
            (float(ord_row["total_gram"]), datetime.utcnow().isoformat(), int(ord_row["user_id"])),
        )
        conn.commit()
        conn.close()
        try:
            await bot.send_message(
                int(ord_row["user_id"]),
                f"❌ Your order #{order_id} (<b>{ord_row['item_title']}</b>) could not be completed. <b>{float(ord_row['total_gram']):.4f} gram</b> has been refunded!",
                parse_mode="HTML",
            )
        except Exception:
            pass
        await cb.message.edit_text((cb.message.text or "") + "\n\n❌ FAILED & REFUNDED", reply_markup=None)
        await cb.answer("Refunded!")


# --- NEW: /RAIN & /AIRDROP (WORKS WITHOUT ADMIN RIGHTS) ---


@dp.message(Command("luck"))
async def cmd_luck(message: Message):
    pct = random.randint(0, 100)
    uname = html.escape(message.from_user.username or message.from_user.first_name or "user")
    if pct >= 50:
        badge = '<tg-emoji emoji-id="5771742790857788761">🔥</tg-emoji>'
        label = "Good luck!"
    else:
        bad_id = random.choice(["5206608739192292516", "5370712413005945913"])
        badge = f'<tg-emoji emoji-id="{bad_id}">😔</tg-emoji>'
        label = "Bad luck..."
    await message.reply(
        f"{badge} @{uname}, your luck is <b>{pct}%</b> — {label}",
        parse_mode="HTML",
    )

@dp.message(Command("rain"))
async def cmd_rain(message: Message):
    if is_under_maintenance(message.from_user):
        return await message.reply("Under construction. Please try again later.")
    if message.chat.type not in ("group", "supergroup"):
        return await message.reply("Use `/rain <count> <stars>` inside a group chat.", parse_mode="Markdown")
    parts = message.text.split()
    if len(parts) < 3:
        return await message.reply("Usage: `/rain <users> <stars>` (example: `/rain 1 50`)", parse_mode="Markdown")
    try:
        count = max(1, min(50, int(parts[1])))
        stars_each = float(parts[2])
    except ValueError:
        return await message.reply("Usage: `/rain <users> <stars>` (numbers only)", parse_mode="Markdown")
    if stars_each < 50 or int(stars_each) != stars_each or int(stars_each) % 50 != 0:
        return await message.reply("Stars amount must be a multiple of 50 (50, 100, 150, 200, 250...).")

    demo_on = get_setting("demo_mode", "0") == "1"
    conn, cursor = get_db()
    cursor.execute(
        "SELECT user_id, username FROM active_chat_users WHERE chat_id=? AND user_id!=? ORDER BY last_seen DESC LIMIT 100",
        (message.chat.id, message.from_user.id),
    )
    candidates = cursor.fetchall()
    if not candidates:
        conn.close()
        return await message.reply("No active members tracked in this chat yet! Ask people to chat first.")

    conn.close()
    actual_count = min(len(candidates), count)
    total_needed = round(actual_count * stars_each, 2)
    sender_uname = message.from_user.username or message.from_user.first_name or ""
    if not demo_on:
        prices = get_live_prices()
        star_rate = float(prices["stars"]["gram_per_star"])
        cost_gram = round(total_needed * star_rate, 4)
        ok, bal = atomic_adjust_gram_balance(message.from_user.id, sender_uname, -cost_gram)
        if not ok:
            return await message.reply(
                f"❌ You need <b>{cost_gram:.4f} Gram</b> to rain <b>{total_needed:g} Stars</b> (have <b>{bal:.4f} Gram</b>). Deposit Gram in the Mini App first!",
                parse_mode="HTML",
            )
        log_history(
            message.from_user.id,
            sender_uname,
            "rain",
            f"Rained {total_needed:g} Stars ({actual_count}x{stars_each:g})",
            f"-{cost_gram:.4f} gram",
        )

    winners = random.sample(candidates, actual_count)
    for w in winners:
        add_rain_stars(int(w["user_id"]), w["username"] or "", stars_each, is_demo=demo_on)

    sender_label = html.escape(message.from_user.username or message.from_user.first_name or "user")
    recipients_str = ", ".join(f"@{html.escape((w['username'] or str(w['user_id'])).lstrip('@'))}" for w in winners)
    caption = (
        f'<tg-emoji emoji-id="6140901831313728584">⭐</tg-emoji> <b>Stars Rain!</b>\n\n'
        f'@{sender_label} rained <b>{stars_each:g}</b> <tg-emoji emoji-id="6140867699208627268">⭐</tg-emoji> on {recipients_str}!\n\n'
        f'Stars are on their way <tg-emoji emoji-id="6141043182982407614">✨</tg-emoji>'
    )
    vid_id = get_setting("rain_video_id", "")
    if vid_id:
        try:
            await message.reply_animation(vid_id, caption=caption, parse_mode="HTML")
            return
        except Exception:
            try:
                await message.reply_video(vid_id, caption=caption, parse_mode="HTML")
                return
            except Exception:
                pass
    await message.reply(caption, parse_mode="HTML")


@dp.message(Command("airdrop"))
async def cmd_airdrop(message: Message):
    if is_under_maintenance(message.from_user):
        return await message.reply("Under construction. Please try again later.")
    if message.chat.type not in ("group", "supergroup"):
        return await message.reply("Use `/airdrop <count> <stars>` inside a group chat.", parse_mode="Markdown")
    parts = message.text.split()
    if len(parts) < 3:
        return await message.reply("Usage: `/airdrop <users> <stars>` (example: `/airdrop 1 50`)", parse_mode="Markdown")
    try:
        count = max(1, min(50, int(parts[1])))
        stars_each = float(parts[2])
    except ValueError:
        return await message.reply("Usage: `/airdrop <users> <stars>` (numbers only)", parse_mode="Markdown")
    if stars_each < 50 or int(stars_each) != stars_each or int(stars_each) % 50 != 0:
        return await message.reply("Stars amount must be a multiple of 50 (50, 100, 150, 200, 250...).")

    is_demo = 1 if get_setting("demo_mode", "0") == "1" else 0
    total_needed = round(count * stars_each, 2)
    sender_uname = message.from_user.username or message.from_user.first_name or ""
    cost_gram = 0.0
    if not is_demo:
        prices = get_live_prices()
        star_rate = float(prices["stars"]["gram_per_star"])
        cost_gram = round(total_needed * star_rate, 4)
        ok, bal = atomic_adjust_gram_balance(message.from_user.id, sender_uname, -cost_gram)
        if not ok:
            return await message.reply(
                f"❌ You need <b>{cost_gram:.4f} Gram</b> for an airdrop of <b>{total_needed:g} Stars</b> (have <b>{bal:.4f} Gram</b>). Deposit Gram in the Mini App first!",
                parse_mode="HTML",
            )
    conn, cursor = get_db()
    cursor.execute(
        "INSERT INTO airdrops (creator_id, chat_id, max_claims, stars_each, is_demo, status, created_at) "
        "VALUES (?, ?, ?, ?, ?, 'active', ?)",
        (message.from_user.id, message.chat.id, count, stars_each, is_demo, datetime.utcnow().isoformat()),
    )
    drop_id = cursor.lastrowid
    conn.commit()
    conn.close()
    if not is_demo:
        log_history(
            message.from_user.id,
            sender_uname,
            "airdrop",
            f"Airdrop {total_needed:g} Stars ({count}x{stars_each:g})",
            f"-{cost_gram:.4f} gram",
        )

    sender_label = html.escape(message.from_user.username or message.from_user.first_name or "user")
    caption = (
        f'<tg-emoji emoji-id="6140901831313728584">⭐</tg-emoji> <b>Stars Airdrop</b>\n\n'
        f'<b>@{sender_label}</b> gifting <b>{stars_each:g}</b> <tg-emoji emoji-id="6140867699208627268">⭐</tg-emoji> to <b>{count}</b> people'
    )
    markup = InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="Claim Airdrop", url=f"https://t.me/Paidsgame?start=airdrop_{drop_id}")]]
    )
    sent_msg = None
    vid_id = get_setting("airdrop_video_id", "")
    if vid_id:
        try:
            sent_msg = await message.reply_animation(vid_id, caption=caption, reply_markup=markup, parse_mode="HTML")
        except Exception:
            try:
                sent_msg = await message.reply_video(vid_id, caption=caption, reply_markup=markup, parse_mode="HTML")
            except Exception:
                sent_msg = None
    if sent_msg is None:
        sent_msg = await message.reply(caption, reply_markup=markup, parse_mode="HTML")
    try:
        cm, curm = get_db()
        curm.execute("UPDATE airdrops SET message_id=? WHERE id=?", (sent_msg.message_id, drop_id))
        cm.commit()
        cm.close()
    except Exception:
        pass


@dp.callback_query(F.data.startswith("claim_drop_"))
async def handle_claim_airdrop(callback_query: CallbackQuery):
    if is_under_maintenance(callback_query.from_user):
        return await callback_query.answer("Under construction.", show_alert=True)
    drop_id = int(callback_query.data.split("_")[2])
    uid = callback_query.from_user.id
    uname = callback_query.from_user.username or callback_query.from_user.first_name or ""

    conn, cursor = get_db()
    cursor.execute("SELECT max_claims, stars_each, is_demo, status FROM airdrops WHERE id=?", (drop_id,))
    drop = cursor.fetchone()
    if not drop or drop["status"] != "active":
        conn.close()
        return await callback_query.answer("This airdrop has ended!", show_alert=True)
    cursor.execute("SELECT 1 FROM airdrop_claims WHERE airdrop_id=? AND user_id=?", (drop_id, uid))
    if cursor.fetchone():
        conn.close()
        return await callback_query.answer("You already claimed this airdrop!", show_alert=True)
    cursor.execute("SELECT COUNT(*) AS cnt FROM airdrop_claims WHERE airdrop_id=?", (drop_id,))
    claimed = cursor.fetchone()["cnt"]
    if claimed >= int(drop["max_claims"]):
        cursor.execute("UPDATE airdrops SET status='ended' WHERE id=?", (drop_id,))
        conn.commit()
        conn.close()
        return await callback_query.answer("All spots claimed!", show_alert=True)
    cursor.execute(
        "INSERT INTO airdrop_claims (airdrop_id, user_id, username, claimed_at) VALUES (?, ?, ?, ?)",
        (drop_id, uid, uname, datetime.utcnow().isoformat()),
    )
    new_claimed = claimed + 1
    left = int(drop["max_claims"]) - new_claimed
    if left <= 0:
        cursor.execute("UPDATE airdrops SET status='ended' WHERE id=?", (drop_id,))
    conn.commit()
    conn.close()

    add_rain_stars(uid, uname, float(drop["stars_each"]), is_demo=bool(drop["is_demo"]))
    await callback_query.answer(f"You claimed {float(drop['stars_each']):g} Stars!", show_alert=True)
    try:
        if left > 0:
            markup = InlineKeyboardMarkup(
                inline_keyboard=[[InlineKeyboardButton(text="Claim Airdrop", callback_data=f"claim_drop_{drop_id}")]]
            )
            await callback_query.message.edit_reply_markup(reply_markup=markup)
        else:
            claimed_text = 'An airdrop is claimed <tg-emoji emoji-id="6141043182982407614">✨</tg-emoji>'
            if callback_query.message.caption is not None:
                await callback_query.message.edit_caption(caption=claimed_text, parse_mode="HTML", reply_markup=None)
            else:
                await callback_query.message.edit_text(text=claimed_text, parse_mode="HTML", reply_markup=None)
    except Exception:
        pass


# --- MINI APP LAUNCH & STORAGE ---
@dp.message(Command("app", "miniapp", "market"))
async def cmd_open_miniapp(message: Message):
    if is_under_maintenance(message.from_user):
        return await message.reply("Under construction.")
    if not check_rate_limit(f"cmd_app:{message.from_user.id}", max_calls=10, window_seconds=60):
        return
    await message.reply("Open Paidsgame Market:", reply_markup=start_markup())


@dp.message(Command("verifynft"))
async def cmd_verify_nft(message: Message):
    if not is_admin(message.from_user):
        return
    parts = message.text.split()
    if len(parts) < 2:
        return await message.reply("Usage: `/verifynft <storage_item_id>`", parse_mode="Markdown")
    try:
        item_id = int(parts[1])
    except ValueError:
        return await message.reply("Item ID must be a number.")
    conn, cursor = get_db()
    cursor.execute("UPDATE storage_items SET verified=1, status='verified' WHERE id=?", (item_id,))
    updated = cursor.rowcount
    conn.commit()
    conn.close()
    await message.reply(f'✅ Storage item #{item_id} verified! <tg-emoji emoji-id="6102741983191639376">✅</tg-emoji>' if updated else f"Storage item #{item_id} not found.", parse_mode="HTML")


@dp.message(F.text.regexp(r"^https://(t\.me/nft/|getgems\.io/|fragment\.com/)\S+"))
async def handle_nft_link_submit(message: Message):
    if message.chat.type != "private":
        return
    url = message.text.strip().split()[0]
    status_msg = await message.reply("⏳ Fetching your gift...")
    meta = await asyncio.to_thread(fetch_nft_metadata, url)
    title = meta.get("title") or "NFT Gift"
    preview_image = meta.get("preview_image") or ""
    conn, cursor = get_db()
    cursor.execute(
        "INSERT INTO storage_items (user_id, username, gift_url, title, preview_image, listing_price_gram, for_sale, verified, status, created_at) "
        "VALUES (?, ?, ?, ?, ?, 0.0, 0, 1, 'stored', ?)",
        (message.from_user.id, message.from_user.username or "", url, title, preview_image, datetime.utcnow().isoformat()),
    )
    item_id = cursor.lastrowid
    conn.commit()
    conn.close()
    await status_msg.edit_text(
        f"✅ <b>{html.escape(title)}</b> added to your <b>Storage</b>! (ID #{item_id})\n"
        f"Link: <code>{html.escape(url)}</code>\n\n"
        "Not auto-posted to Market. Open <b>@Paidsgame</b> → <b>Storage</b> to see it, <b>sell it in Gram</b>, or <b>run a giveaway</b>!",
        parse_mode="HTML",
        disable_web_page_preview=True,
    )


# --- /MADE CUSTOM PUBLISH (@disturbor DM) ---
@dp.message(F.chat.type == "private", Command("made"))
async def cmd_made(message: Message, state: FSMContext):
    if not is_disturbor_dm(message):
        return
    await state.clear()
    await state.set_state(MakeCustomPost.photo)
    await message.reply("🖼 Send a **photo** for the post, or reply `no` to skip.", parse_mode="Markdown")


@dp.message(F.chat.type == "private", MakeCustomPost.photo, F.photo)
async def made_photo(message: Message, state: FSMContext):
    if not is_disturbor_dm(message):
        return
    await state.update_data(made_photo_id=message.photo[-1].file_id)
    await state.set_state(MakeCustomPost.description)
    await message.reply("📝 Now send the **description**:", parse_mode="Markdown")


@dp.message(F.chat.type == "private", MakeCustomPost.photo)
async def made_photo_skip(message: Message, state: FSMContext):
    if not is_disturbor_dm(message):
        return
    if (message.text or "").strip().lower() == "no":
        await state.update_data(made_photo_id=None)
        await state.set_state(MakeCustomPost.description)
        await message.reply("📝 Now send the **description**:", parse_mode="Markdown")
    else:
        await message.reply("⚠️ Send a **photo** or type `no` to skip.", parse_mode="Markdown")


@dp.message(F.chat.type == "private", MakeCustomPost.description)
async def made_description(message: Message, state: FSMContext):
    if not is_disturbor_dm(message):
        return
    desc = message.html_text or message.text
    if not desc:
        return await message.reply("⚠️ Send text for the description.")
    await state.update_data(made_desc=desc)
    await state.set_state(MakeCustomPost.button_name)
    await message.reply("🔘 Send the **button name**:", parse_mode="Markdown")


@dp.message(F.chat.type == "private", MakeCustomPost.button_name)
async def made_button_name(message: Message, state: FSMContext):
    if not is_disturbor_dm(message):
        return
    btn_text = (message.text or "").strip()
    if not btn_text:
        return await message.reply("⚠️ Send a non-empty button name.")
    await state.update_data(made_btn_text=btn_text)
    await state.set_state(MakeCustomPost.button_link)
    await message.reply("🔗 Send the **button inline link** (`https://`, `http://`, or `tg://`):", parse_mode="Markdown")


@dp.message(F.chat.type == "private", MakeCustomPost.button_link)
async def made_button_link(message: Message, state: FSMContext):
    if not is_disturbor_dm(message):
        return
    url = (message.text or "").strip()
    if not (url.startswith("https://") or url.startswith("http://") or url.startswith("tg://")):
        return await message.reply("⚠️ Must start with `https://`, `http://`, or `tg://`.")
    await state.update_data(made_btn_url=url)
    await state.set_state(MakeCustomPost.target_username)
    await message.reply("📣 Send the target **@username** (or chat ID):", parse_mode="Markdown")


@dp.message(F.chat.type == "private", MakeCustomPost.target_username)
async def made_target_and_publish(message: Message, state: FSMContext):
    if not is_disturbor_dm(message):
        return
    raw_target = (message.text or "").strip()
    try:
        target_chat = int(raw_target)
    except ValueError:
        target_chat = f"@{raw_target.lstrip('@')}"
    data = await state.get_data()
    markup = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=data["made_btn_text"], url=data["made_btn_url"])]])
    try:
        if data.get("made_photo_id"):
            await bot.send_photo(chat_id=target_chat, photo=data["made_photo_id"], caption=apply_premium_emojis(data["made_desc"]), reply_markup=markup, parse_mode="HTML")
        else:
            await bot.send_message(chat_id=target_chat, text=apply_premium_emojis(data["made_desc"]), reply_markup=markup, parse_mode="HTML")
    except Exception as e:
        return await message.reply(f"❌ Failed: `{html.escape(str(e))}`", parse_mode="HTML")
    await state.clear()
    await message.reply(f"✅ Published to `{html.escape(str(target_chat))}`!", parse_mode="HTML")


# --- LEGACY COMMANDS (ALL PRESERVED) ---
@dp.message(Command("connection"))
async def cmd_connection(message: Message):
    if not is_admin(message.from_user):
        return
    conn, cursor = get_db()
    cursor.execute("SELECT chat_id, title, username FROM connected_groups")
    groups = cursor.fetchall()
    conn.close()
    bot_info = await bot.get_me()
    admin_groups = []
    for g in groups:
        try:
            member = await bot.get_chat_member(g[0], bot_info.id)
            if member.status == "administrator":
                name = f"@{g[2]}" if g[2] else (g[1] or f"Group {g[0]}")
                admin_groups.append(f"{name} (ID: `{g[0]}`)")
        except Exception:
            pass
    if not admin_groups:
        return await message.reply("⚠️ Bot is not an admin in any connected groups yet.")
    await message.reply("✅ **Connected & Admin Groups:**\n\n" + "\n".join([f"🔹 {n}" for n in admin_groups]), parse_mode="Markdown")


@dp.message(Command("cancel"))
async def cancel_fsm(message: Message, state: FSMContext):
    if await state.get_state() is None:
        return
    await state.clear()
    await message.reply("🚫 Operation cancelled.")


@dp.message(Command("make"))
async def cmd_make(message: Message, state: FSMContext):
    if not is_admin(message.from_user):
        return
    await state.set_state(MakePost.waiting_for_paragraph)
    await message.reply("📝 **Broadcast Mode**\n\nSend the paragraph you want to broadcast.")


@dp.message(MakePost.waiting_for_paragraph)
async def process_make(message: Message, state: FSMContext):
    text = apply_premium_emojis(message.html_text or message.text)
    conn, cursor = get_db()
    cursor.execute("SELECT chat_id FROM connected_groups")
    groups = cursor.fetchall()
    conn.close()
    bot_info = await bot.get_me()
    success = 0
    for g in groups:
        try:
            if (await bot.get_chat_member(g[0], bot_info.id)).status == "administrator":
                await bot.send_message(g[0], text, parse_mode="HTML")
                success += 1
        except Exception:
            pass
    await state.clear()
    await message.reply(f"✅ Broadcast sent to {success} admin groups!")


@dp.message(Command("getemoji"))
async def get_emoji_id(message: Message):
    if not is_admin(message.from_user):
        return
    entities = list(message.entities or [])
    if message.reply_to_message and message.reply_to_message.entities:
        entities.extend(message.reply_to_message.entities)
    custom_emojis = [e.custom_emoji_id for e in entities if e.type == "custom_emoji"]
    await message.reply(
        ("🔍 **Premium Emoji IDs found:**\n" + "\n".join([f"`{e}`" for e in set(custom_emojis)])) if custom_emojis else "⚠️ No premium emojis detected.",
        parse_mode="Markdown",
    )


@dp.message(Command("count"))
async def cmd_count(message: Message):
    if not is_admin(message.from_user):
        return
    if message.chat.type not in ["group", "supergroup"]:
        return await message.reply("⚠️ Use this command in a group.")
    conn, cursor = get_db()
    cursor.execute("SELECT 1 FROM counted_groups WHERE chat_id=?", (message.chat.id,))
    if cursor.fetchone():
        cursor.execute("DELETE FROM counted_groups WHERE chat_id=?", (message.chat.id,))
        conn.commit()
        conn.close()
        await message.reply("⏸️ Stopped counting messages in this group.")
    else:
        cursor.execute("INSERT INTO counted_groups (chat_id) VALUES (?)", (message.chat.id,))
        conn.commit()
        conn.close()
        await message.reply("▶️ Counting messages and giving stars in this group!")


@dp.message(Command("live"))
async def cmd_live(message: Message):
    if not is_admin(message.from_user):
        return
    conn, cursor = get_db()
    cursor.execute("SELECT DISTINCT chat_id FROM live_messages")
    groups = cursor.fetchall()
    conn.close()
    if not groups:
        return await message.reply("⚠️ Not active anywhere. Use `/invest` to start.")
    group_list = []
    for g in groups:
        try:
            chat = await bot.get_chat(g[0])
            group_list.append(f"🔹 @{chat.username}" if chat.username else f"🔹 {chat.title} (Private)")
        except Exception:
            group_list.append(f"🔹 Unknown Group (ID: {g[0]})")
    await message.reply(f"✅ **{len(groups)} group(s) active:**\n\n" + "\n".join(group_list), parse_mode="Markdown")


@dp.message(Command("resetall"))
async def reset_database(message: Message):
    if not is_admin(message.from_user):
        return
    conn, cursor = get_db()
    cursor.execute("DELETE FROM spenders")
    cursor.execute("DELETE FROM sqlite_sequence WHERE name='spenders'")
    conn.commit()
    conn.close()
    await update_live_messages()
    await message.reply("✅ All old stats deleted!")


@dp.message(Command("edit"))
async def edit_spenders(message: Message):
    if not is_admin(message.from_user):
        return
    parts = message.text.split()
    if len(parts) != 3:
        return await message.reply("⚠️ Usage: /edit @username new_amount")
    username = parts[1].replace("@", "")
    try:
        new_amount = int(parts[2])
    except ValueError:
        return await message.reply("⚠️ Amount must be a number.")
    conn, cursor = get_db()
    cursor.execute("DELETE FROM spenders WHERE LOWER(username)=?", (username.lower(),))
    if new_amount > 0:
        cursor.execute("INSERT INTO spenders (user_id, username, stars, timestamp) VALUES (?, ?, ?, ?)", (0, username, new_amount, datetime.now()))
        reply_msg = f"✅ Set @{username}'s total to {new_amount} Stars!"
    else:
        reply_msg = f"🗑 Removed @{username} from the leaderboard."
    conn.commit()
    conn.close()
    await update_live_messages()
    await message.reply(apply_premium_emojis(reply_msg), parse_mode="HTML")


@dp.message(Command("balance", "bal"))
async def cmd_balance(message: Message):
    if is_under_maintenance(message.from_user):
        return await message.reply("Under construction.")
    uid = message.from_user.id
    conn, cursor = get_db()
    cursor.execute("SELECT balance FROM user_balances WHERE user_id=?", (uid,))
    legacy_row = cursor.fetchone()
    cursor.execute("SELECT gram_balance, rain_stars, demo_rain_stars FROM user_wallets WHERE user_id=?", (uid,))
    w_row = cursor.fetchone()
    conn.close()
    game_bal = float(legacy_row["balance"]) if legacy_row else 0.0
    gram_bal = float(w_row["gram_balance"]) if w_row else 0.0
    rain_bal = (float(w_row["rain_stars"] or 0) + float(w_row["demo_rain_stars"] or 0)) if w_row else 0.0
    await message.reply(
        f"1️⃣ <b>Mini App Balance:</b> {gram_bal:.4f} gram (Rain Stars: {rain_bal:g})\n"
        f"2️⃣ <b>Chat Game Balance:</b> {fmt_chat_bal(game_bal)}",
        parse_mode="HTML",
    )


@dp.message(Command("tip"))
async def cmd_tip(message: Message):
    if is_under_maintenance(message.from_user):
        return await message.reply("Under construction.")
    if not message.reply_to_message:
        return await message.reply("⚠️ Reply to a user's message with `/tip <amount>`")
    parts = message.text.split()
    if len(parts) < 2:
        return await message.reply("⚠️ Specify amount, e.g., `/tip 1$`")
    try:
        amount_val = float("".join(filter(lambda c: c.isdigit() or c == ".", parts[1])))
    except ValueError:
        return await message.reply("⚠️ Invalid amount.")
    if amount_val <= 0:
        return
    sender_id = message.from_user.id
    sender_uname = message.from_user.username or message.from_user.first_name
    target_user = message.reply_to_message.from_user
    if sender_id == target_user.id:
        return await message.reply("⚠️ Cannot tip yourself!")
    conn = None
    try:
        conn, cursor = get_db()
        cursor.execute("SELECT balance FROM user_balances WHERE user_id=?", (sender_id,))
        row = cursor.fetchone()
        s_bal = float(row[0] or 0.0) if row else 0.0
        if s_bal < amount_val:
            return await message.reply(f"❌ Insufficient balance (${s_bal:.2f}).")
        cursor.execute("UPDATE user_balances SET balance=COALESCE(balance, 0) - ? WHERE user_id=?", (amount_val, sender_id))
        target_name = str(target_user.username or target_user.first_name or "User")
        cursor.execute(
            "INSERT INTO user_balances (user_id, username, balance) VALUES (?, ?, ?) "
            "ON CONFLICT(user_id) DO UPDATE SET username=excluded.username, balance=COALESCE(user_balances.balance, 0) + ?",
            (int(target_user.id), target_name, amount_val, amount_val),
        )
        conn.commit()
    except Exception as e:
        return await message.reply(f"⚠️ Tip failed: {html.escape(str(e))}", parse_mode="HTML")
    finally:
        if conn:
            conn.close()
    bot_info = await bot.get_me()
    markup = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="🚀 Start Bot in DM", url=f"https://t.me/{bot_info.username}?start=claim")]])
    await message.reply(
        f"<b>@{html.escape(str(sender_uname))}</b> tipped <b>${amount_val:.2f}</b> to <b>@{html.escape(str(target_user.username or target_user.first_name or 'User'))}</b>!",
        reply_markup=markup,
        parse_mode="HTML",
    )


@dp.message(Command("withdraw"))
async def cmd_withdraw(message: Message, state: FSMContext):
    if is_under_maintenance(message.from_user):
        return await message.reply("Under construction.")
    conn, cursor = get_db()
    cursor.execute("SELECT balance FROM user_balances WHERE user_id=?", (message.from_user.id,))
    row = cursor.fetchone()
    conn.close()
    balance = row[0] if row else 0.0
    if balance < 200:
        return await message.reply("⚠️ Minimum **$200** balance required to withdraw.", parse_mode="Markdown")
    await state.set_state(WithdrawFlow.waiting_for_wallet)
    await message.reply("Provide your **TON / Fragment Wallet Address**:", parse_mode="Markdown")


@dp.message(WithdrawFlow.waiting_for_wallet)
async def process_withdraw_wallet(message: Message, state: FSMContext):
    wallet_addr = message.text.strip()
    user_uname = message.from_user.username or message.from_user.first_name
    await state.clear()
    await message.reply(
        f"🚨 **Fragment Payout Notice**\nUser: @{user_uname}\nWallet: `{wallet_addr}`\nStatus: Pending review.",
        parse_mode="Markdown",
    )


admin_pending_topups = {}


@dp.message(Command("topup"))
async def cmd_topup(message: Message):
    if is_admin(message.from_user):
        parts = (message.text or "").split(maxsplit=1)
        target_uid, target_uname = None, None
        if len(parts) > 1:
            q = parts[1].strip().lstrip("@")
            q_id = int(q) if q.isdigit() else 0
            conn = None
            try:
                conn, cursor = get_db()
                cursor.execute(
                    "SELECT user_id, username FROM user_balances WHERE LOWER(username)=? OR user_id=? "
                    "UNION ALL "
                    "SELECT user_id, username FROM user_wallets WHERE LOWER(username)=? OR user_id=? "
                    "UNION ALL "
                    "SELECT user_id, username FROM active_chat_users WHERE LOWER(username)=? OR user_id=? "
                    "LIMIT 1",
                    (q.lower(), q_id, q.lower(), q_id, q.lower(), q_id),
                )
                row = cursor.fetchone()
                if row:
                    target_uid, target_uname = int(row[0]), str(row[1] or q)
                else:
                    target_uname = q
            except Exception:
                target_uname = q
            finally:
                if conn:
                    conn.close()
        admin_pending_topups[message.from_user.id] = {"chat_id": message.chat.id, "target_id": target_uid, "target_uname": target_uname}
        prompt_txt = f"💵 <b>Admin Topup</b> (target: @{html.escape(str(target_uname or message.from_user.username or 'self'))})\nReply with amount (or /cancel):"
        if message.chat.type != "private":
            try:
                await bot.send_message(message.from_user.id, prompt_txt, parse_mode="HTML")
                return await message.reply("📩 Check your DM to enter the topup amount.")
            except Exception:
                return await message.reply("⚠️ Start the bot in DM first.")
        return await message.answer(prompt_txt, parse_mode="HTML")
    await message.reply("💳 Open the **Paidsgame Mini App** and tap **+** to top up your Gram balance securely!", reply_markup=start_markup(), parse_mode="Markdown")


@dp.message(lambda m: m.chat.type == "private" and is_admin(m.from_user) and m.from_user.id in admin_pending_topups)
async def process_admin_topup_dm(message: Message):
    raw_txt = (message.text or "").strip()
    if raw_txt.lower() == "/cancel":
        admin_pending_topups.pop(message.from_user.id, None)
        return await message.reply("Topup cancelled.")
    cleaned = "".join(c for c in raw_txt if c.isdigit() or c == ".")
    if not cleaned:
        return await message.reply("⚠️ Send a valid number (e.g. <code>50</code> or <code>10.5</code>).", parse_mode="HTML")
    try:
        amount = float(cleaned)
        if amount <= 0:
            return await message.reply("⚠️ Amount must be greater than 0.")
    except ValueError:
        return await message.reply("⚠️ Send a valid number.")
    ctx = admin_pending_topups.pop(message.from_user.id)
    uid = int(ctx["target_id"] or message.from_user.id)
    uname = str(ctx["target_uname"] or message.from_user.username or "User").lstrip("@")
    conn = None
    try:
        conn, cursor = get_db()
        cursor.execute(
            "INSERT INTO user_balances (user_id, username, balance) VALUES (?, ?, ?) "
            "ON CONFLICT(user_id) DO UPDATE SET username=excluded.username, balance=COALESCE(user_balances.balance, 0) + ?",
            (uid, uname, amount, amount),
        )
        conn.commit()
        cursor.execute("SELECT balance FROM user_balances WHERE user_id=?", (uid,))
        r = cursor.fetchone()
        new_bal = float(r[0]) if r and r[0] is not None else amount
    except Exception as e:
        return await message.reply(f"⚠️ Topup failed: {html.escape(str(e))}", parse_mode="HTML")
    finally:
        if conn:
            conn.close()
    msg = f"@{uname} chat game balance increased to ${new_bal:.2f} ✅"
    await message.answer(msg)
    if ctx["chat_id"] != message.chat.id:
        try:
            await bot.send_message(ctx["chat_id"], msg)
        except Exception:
            pass


# --- WAGER & EMOJI GAMES (PRESERVED) ---
@dp.message(Command("wager"))
async def cmd_wager(message: Message):
    conn, cursor = get_db()
    cursor.execute("SELECT games_played, total_won, total_lost FROM wager_stats WHERE user_id=?", (message.from_user.id,))
    row = cursor.fetchone()
    conn.close()
    games, won, lost = (row[0], row[1], row[2]) if row else (0, 0.0, 0.0)
    await message.reply(f"📊 **Wager Stats**\nGames: `{games}`\nWon: `${won:.2f}`\nLost: `${lost:.2f}`\nNet: `${won-lost:.2f}`", parse_mode="Markdown")


active_game_battles = {}
live_game_matches = {}
GAME_EMOJIS = {"dice": "🎲", "basket": "🏀", "football": "⚽"}


@dp.message(Command("dice", "basket", "football"))
async def cmd_game(message: Message):
    if is_under_maintenance(message.from_user):
        return await message.reply("Under construction.")
    cmd_name = message.text.split()[0].lower().split("@")[0].lstrip("/")
    emoji = GAME_EMOJIS[cmd_name]
    uid = message.from_user.id
    uname = message.from_user.username or message.from_user.first_name
    conn = None
    try:
        conn, cursor = get_db()
        cursor.execute("SELECT balance FROM user_balances WHERE user_id=?", (uid,))
        _row = cursor.fetchone()
        bal = float(_row[0] or 0.0) if _row else 0.0
    except Exception as e:
        return await message.reply(f"⚠️ Could not check balance: {html.escape(str(e))}", parse_mode="HTML")
    finally:
        if conn:
            conn.close()
    parts = message.text.split()
    if len(parts) < 2:
        return await message.reply(f"⚠️ Usage: `/{cmd_name} <amount>`", parse_mode="Markdown")
    try:
        wager = float("".join(filter(lambda c: c.isdigit() or c == ".", parts[1])))
    except ValueError:
        return await message.reply("⚠️ Invalid wager.")
    if wager <= 0 or wager > bal:
        return await message.reply(f"❌ Insufficient balance ({fmt_chat_bal(bal)}).", parse_mode="HTML")
    if message.reply_to_message and message.reply_to_message.from_user and not message.reply_to_message.from_user.is_bot:
        opp = message.reply_to_message.from_user
        if opp.id == uid:
            return await message.reply("⚠️ Cannot challenge yourself!")
        bid = f"battle_{uid}_{opp.id}_{int(datetime.now().timestamp())}"
        active_game_battles[bid] = {"c_id": uid, "c_uname": uname, "o_id": opp.id, "o_uname": opp.username or opp.first_name, "wager": wager, "emoji": emoji}
        markup = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="🔵 Yes", callback_data=f"game_accept_{bid}"), InlineKeyboardButton(text="🔴 No", callback_data=f"game_decline_{bid}")]])
        await message.reply(f"🤝 @{opp.username or opp.first_name}, @{uname} challenged you to {emoji} 1v1 for <b>{fmt_chat_bal(wager)}</b>!", reply_markup=markup, parse_mode="HTML")
    else:
        sent = await message.answer_dice(emoji=emoji)
        live_game_matches.setdefault(message.chat.id, {})[uid] = {"type": "solo", "wager": wager, "bot_roll": sent.dice.value, "user_uname": uname, "emoji": emoji}
        await message.answer(f"{emoji} I rolled `{sent.dice.value}`! Send {emoji} to play!")


@dp.callback_query(F.data.startswith("game_"))
async def handle_game_cb(cb: CallbackQuery):
    parts = cb.data.split("_")
    action, bid = parts[1], "_".join(parts[2:])
    if bid not in active_game_battles:
        return await cb.answer("Expired.", show_alert=True)
    b = active_game_battles[bid]
    if cb.from_user.id != b["o_id"]:
        return await cb.answer("Not for you!", show_alert=True)
    if action == "decline":
        del active_game_battles[bid]
        return await cb.message.edit_text("🔴 Challenge declined.")
    match_obj = {"type": "1v1", "wager": b["wager"], "c_id": b["c_id"], "c_uname": b["c_uname"], "o_id": b["o_id"], "o_uname": b["o_uname"], "c_roll": None, "o_roll": None, "turn": b["c_id"], "emoji": b["emoji"]}
    live_game_matches.setdefault(cb.message.chat.id, {})[b["c_id"]] = match_obj
    live_game_matches[cb.message.chat.id][b["o_id"]] = match_obj
    del active_game_battles[bid]
    await cb.message.edit_text(f"🔵 Challenge accepted! @{b['c_uname']}, send {b['emoji']} first!")


@dp.message(F.dice)
async def handle_dice(message: Message):
    cid, uid = message.chat.id, message.from_user.id
    if cid not in live_game_matches or uid not in live_game_matches[cid]:
        return
    m = live_game_matches[cid][uid]
    if message.dice.emoji != m["emoji"]:
        return
    roll = message.dice.value
    if m["type"] == "solo":
        del live_game_matches[cid][uid]
        w, br = m["wager"], m["bot_roll"]
        conn, cursor = get_db()
        if roll > br:
            cursor.execute("UPDATE user_balances SET balance=COALESCE(balance, 0)+? WHERE user_id=?", (w, uid))
            res = f"🎉 You won +{fmt_chat_bal(w)}!"
        elif roll < br:
            cursor.execute("UPDATE user_balances SET balance=COALESCE(balance, 0)-? WHERE user_id=?", (w, uid))
            res = f"😢 You lost -{fmt_chat_bal(w)}."
        else:
            res = "🤝 Tie!"
        conn.commit()
        conn.close()
        await message.reply(f"{m['emoji']} You: <code>{roll}</code> | Bot: <code>{br}</code>\n{res}", parse_mode="HTML")
    else:
        if m["turn"] != uid:
            return
        if uid == m["c_id"]:
            m["c_roll"] = roll
            m["turn"] = m["o_id"]
            await message.reply(f"@{m['c_uname']} rolled `{roll}`! Now @{m['o_uname']}'s turn.")
        else:
            m["o_roll"] = roll
            del live_game_matches[cid][m["c_id"]]
            del live_game_matches[cid][m["o_id"]]
            w, cr, or_ = m["wager"], m["c_roll"], m["o_roll"]
            conn, cursor = get_db()
            if cr > or_:
                cursor.execute("UPDATE user_balances SET balance=COALESCE(balance, 0)+? WHERE user_id=?", (w, m["c_id"]))
                cursor.execute("UPDATE user_balances SET balance=COALESCE(balance, 0)-? WHERE user_id=?", (w, m["o_id"]))
                res = f"🏆 @{m['c_uname']} won +{fmt_chat_bal(w)}!"
            elif or_ > cr:
                cursor.execute("UPDATE user_balances SET balance=COALESCE(balance, 0)-? WHERE user_id=?", (w, m["c_id"]))
                cursor.execute("UPDATE user_balances SET balance=COALESCE(balance, 0)+? WHERE user_id=?", (w, m["o_id"]))
                res = f"🏆 @{m['o_uname']} won +{fmt_chat_bal(w)}!"
            else:
                res = "🤝 Tie!"
            conn.commit()
            conn.close()
            await message.reply(f"{m['emoji']} @{m['c_uname']}: <code>{cr}</code> | @{m['o_uname']}: <code>{or_}</code>\n{res}", parse_mode="HTML")


@dp.message(Command("guys"))
async def cmd_guys(message: Message):
    if not is_admin(message.from_user):
        return
    conn, cursor = get_db()
    cursor.execute("SELECT username, balance FROM user_balances WHERE balance > 0 ORDER BY balance DESC")
    rows = cursor.fetchall()
    conn.close()
    await message.reply("\n".join([f"🔹 @{r[0]} — **${r[1]:.2f}**" for r in rows]) or "No balances yet.", parse_mode="Markdown")


@dp.message(Command("manage"))
async def cmd_manage(message: Message, state: FSMContext):
    if not is_admin(message.from_user):
        return
    await state.set_state(ManageBalance.waiting_for_target)
    await message.reply("Send `@username` or user ID:")


@dp.message(ManageBalance.waiting_for_target)
async def manage_target(message: Message, state: FSMContext):
    q = message.text.strip().replace("@", "")
    conn, cursor = get_db()
    cursor.execute("SELECT user_id, username, balance FROM user_balances WHERE LOWER(username)=? OR user_id=?", (q.lower(), q if q.isdigit() else 0))
    row = cursor.fetchone()
    conn.close()
    if not row:
        await state.clear()
        return await message.reply("User not found.")
    await state.update_data(uid=row[0], uname=row[1])
    await state.set_state(ManageBalance.waiting_for_new_balance)
    await message.reply(f"@{row[1]} current: ${row[2]:.2f}. Send new balance:")


@dp.message(ManageBalance.waiting_for_new_balance)
async def manage_val(message: Message, state: FSMContext):
    val = float("".join(filter(lambda c: c.isdigit() or c == ".", message.text.strip())))
    d = await state.get_data()
    conn, cursor = get_db()
    cursor.execute("UPDATE user_balances SET balance=? WHERE user_id=?", (val, d["uid"]))
    conn.commit()
    conn.close()
    await state.clear()
    await message.reply(f"✅ Updated @{d['uname']} to ${val:.2f}")


@dp.message(Command("addstars"))
async def add_old_spenders(message: Message):
    if not is_admin(message.from_user):
        return
    parts = message.text.split()
    if len(parts) != 3:
        return await message.reply("Usage: /addstars @username amount")
    conn, cursor = get_db()
    cursor.execute("INSERT INTO spenders (user_id, username, stars, timestamp) VALUES (0, ?, ?, ?)", (parts[1].lstrip("@"), int(parts[2]), datetime.now()))
    conn.commit()
    conn.close()
    await update_live_messages()
    await message.reply(f"✅ Added {parts[2]} Stars to {parts[1]}")


@dp.message(Command("invest"))
@dp.channel_post(Command("invest"))
async def setup_live_leaderboard(message: Message):
    if not is_admin(message.from_user):
        return
    sent = await message.answer(generate_leaderboard_text(), parse_mode="HTML")
    conn, cursor = get_db()
    cursor.execute("INSERT INTO live_messages (chat_id, message_id) VALUES (?, ?)", (message.chat.id, sent.message_id))
    conn.commit()
    conn.close()


@dp.message(Command("announcewinner"))
async def cmd_announcewinner(message: Message):
    if not is_admin(message.from_user):
        return
    await send_winner_announcement()
    await message.reply("✅ Winner announcement sent.")


# --- /NOTICE BROADCAST TO ALL BOT USERS (PRESERVES PREMIUM EMOJIS + INLINE BUTTON) ---
@dp.message(F.chat.type == "private", Command("notice"))
async def cmd_notice(message: Message, state: FSMContext):
    if not is_admin(message.from_user):
        return
    await state.clear()
    await state.set_state(NoticeBroadcast.waiting_message)
    await message.reply(
        "📢 <b>Notice Broadcast</b>\n\nSend the exact message to send to ALL bot users (supports premium emojis, photo, or video).\nType /cancel to stop.",
        parse_mode="HTML",
    )


@dp.message(F.chat.type == "private", NoticeBroadcast.waiting_message)
async def notice_receive_message(message: Message, state: FSMContext):
    if not is_admin(message.from_user):
        return
    html_body = message.html_text or message.text or message.caption or ""
    photo_id = message.photo[-1].file_id if message.photo else None
    video_id = message.video.file_id if message.video else None
    if not html_body and not photo_id and not video_id:
        return await message.reply("Send text, photo, or video for the notice.")
    await state.update_data(
        notice_html=html_body,
        notice_photo_id=photo_id,
        notice_video_id=video_id,
    )
    await state.set_state(NoticeBroadcast.waiting_button_name)
    await message.reply("🔘 Send the <b>button name</b> (or type <code>skip</code> for no button):", parse_mode="HTML")


@dp.message(F.chat.type == "private", NoticeBroadcast.waiting_button_name)
async def notice_receive_btn_name(message: Message, state: FSMContext):
    if not is_admin(message.from_user):
        return
    btn_name = (message.text or "").strip()
    if not btn_name:
        return await message.reply("Send a button name or type skip.")
    if btn_name.lower() in ("skip", "no", "none"):
        await state.update_data(notice_btn_name="", notice_btn_url="")
        return await _send_notice_to_all(message, state)
    await state.update_data(notice_btn_name=btn_name)
    await state.set_state(NoticeBroadcast.waiting_button_link)
    await message.reply("🔗 Send the <b>button link</b> (must start with <code>https://</code>, <code>http://</code>, or <code>tg://</code>):", parse_mode="HTML")


@dp.message(F.chat.type == "private", NoticeBroadcast.waiting_button_link)
async def notice_receive_btn_link(message: Message, state: FSMContext):
    if not is_admin(message.from_user):
        return
    url = (message.text or "").strip()
    if not (url.startswith("https://") or url.startswith("http://") or url.startswith("tg://")):
        return await message.reply("⚠️ Link must start with https://, http://, or tg://")
    await state.update_data(notice_btn_url=url)
    await _send_notice_to_all(message, state)


async def _send_notice_to_all(message: Message, state: FSMContext):
    data = await state.get_data()
    await state.clear()
    text_html = data.get("notice_html") or ""
    photo_id = data.get("notice_photo_id")
    video_id = data.get("notice_video_id")
    btn_name = data.get("notice_btn_name") or ""
    btn_url = data.get("notice_btn_url") or ""
    markup = (
        InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=btn_name, url=btn_url)]])
        if (btn_name and btn_url)
        else None
    )

    conn, cursor = get_db()
    user_ids = set()
    for sql in (
        "SELECT DISTINCT user_id FROM user_wallets",
        "SELECT DISTINCT user_id FROM user_balances",
        "SELECT DISTINCT user_id FROM active_chat_users",
        "SELECT DISTINCT user_id FROM miniapp_giveaway_entries",
    ):
        try:
            cursor.execute(sql)
            for row in cursor.fetchall():
                uid = int(row[0] or 0)
                if uid > 0:
                    user_ids.add(uid)
        except Exception:
            pass
    conn.close()

    sent = 0
    failed = 0
    status_msg = await message.reply(f"📤 Sending notice to {len(user_ids)} bot user(s)...")
    for uid in user_ids:
        try:
            if photo_id:
                await bot.send_photo(chat_id=uid, photo=photo_id, caption=text_html or None, reply_markup=markup, parse_mode="HTML")
            elif video_id:
                await bot.send_video(chat_id=uid, video=video_id, caption=text_html or None, reply_markup=markup, parse_mode="HTML")
            else:
                await bot.send_message(chat_id=uid, text=text_html, reply_markup=markup, parse_mode="HTML")
            sent += 1
        except Exception:
            failed += 1
        await asyncio.sleep(0.05)

    await status_msg.edit_text(f"✅ Notice broadcast complete!\nSent: <b>{sent}</b>\nFailed/Blocked: <b>{failed}</b>", parse_mode="HTML")



@dp.callback_query(F.data.startswith("gw_reroll_"))
async def handle_gw_creator_reroll(cb: CallbackQuery):
    try:
        gw_id = int(cb.data.split("_")[2])
    except (ValueError, IndexError):
        return await cb.answer("Invalid giveaway.", show_alert=True)
    conn, cursor = get_db()
    cursor.execute("SELECT creator_id, max_winners, winners_json, prize_text FROM miniapp_giveaways WHERE id=?", (gw_id,))
    gw = cursor.fetchone()
    conn.close()
    if not gw:
        return await cb.answer("Giveaway not found.", show_alert=True)
    if not (is_admin(cb.from_user) or int(gw["creator_id"]) == cb.from_user.id):
        return await cb.answer("Only the giveaway creator can reroll!", show_alert=True)
    try:
        prev_w = json.loads(gw["winners_json"] or "[]")
    except Exception:
        prev_w = []
    from keep_alive import _pick_weighted_winners_for_gw
    winners = await asyncio.to_thread(_pick_weighted_winners_for_gw, gw_id, int(gw["max_winners"]), prev_w)
    if not winners:
        return await cb.answer("No participants to reroll.", show_alert=True)
    await cb.answer(f"New winner: {', '.join('@' + w for w in winners)}", show_alert=True)


@dp.message(Command("start"))
async def handle_start(message: Message):
    if message.from_user and not message.from_user.is_bot:
        try:
            c_u, cur_u = get_db()
            cur_u.execute(
                "INSERT INTO user_wallets (user_id, username, gram_balance, rain_stars, demo_rain_stars, updated_at) "
                "VALUES (?, ?, 0.0, 0.0, 0.0, ?) "
                "ON CONFLICT(user_id) DO UPDATE SET username=excluded.username, updated_at=excluded.updated_at",
                (message.from_user.id, message.from_user.username or message.from_user.first_name or "", datetime.utcnow().isoformat()),
            )
            c_u.commit()
            c_u.close()
        except Exception:
            pass
    if is_under_maintenance(message.from_user):
        return await message.reply("Under construction. We'll be back shortly!")
    args = message.text.split()
    if len(args) > 1 and args[1].startswith("airdrop_"):
        try:
            drop_id = int(args[1].replace("airdrop_", "", 1))
        except ValueError:
            return await message.reply("❌ Invalid airdrop link.")
        uid = message.from_user.id
        uname = message.from_user.username or message.from_user.first_name or ""
        conn, cursor = get_db()
        cursor.execute("SELECT chat_id, message_id, max_claims, stars_each, is_demo, status FROM airdrops WHERE id=?", (drop_id,))
        drop = cursor.fetchone()
        if not drop or drop["status"] != "active":
            conn.close()
            return await message.reply("❌ This airdrop does not exist or has already ended.")
        cursor.execute("SELECT 1 FROM airdrop_claims WHERE airdrop_id=? AND user_id=?", (drop_id, uid))
        if cursor.fetchone():
            conn.close()
            return await message.reply("You have already claimed this airdrop.")
        cursor.execute("SELECT COUNT(*) AS cnt FROM airdrop_claims WHERE airdrop_id=?", (drop_id,))
        claimed = int(cursor.fetchone()["cnt"])
        if claimed >= int(drop["max_claims"]):
            cursor.execute("UPDATE airdrops SET status='ended' WHERE id=?", (drop_id,))
            conn.commit()
            conn.close()
            return await message.reply("❌ This airdrop has already been fully claimed.")
        cursor.execute(
            "INSERT INTO airdrop_claims (airdrop_id, user_id, username, claimed_at) VALUES (?, ?, ?, ?)",
            (drop_id, uid, uname, datetime.utcnow().isoformat()),
        )
        new_claimed = claimed + 1
        left = int(drop["max_claims"]) - new_claimed
        if left <= 0:
            cursor.execute("UPDATE airdrops SET status='ended' WHERE id=?", (drop_id,))
        conn.commit()
        conn.close()
        add_rain_stars(uid, uname, float(drop["stars_each"]), is_demo=bool(drop["is_demo"]))
        await message.answer(
            f'<tg-emoji emoji-id="6140901831313728584">⭐</tg-emoji> <b>Claimed {float(drop["stars_each"]):g} Stars!</b> <tg-emoji emoji-id="6141043182982407614">✨</tg-emoji>',
            parse_mode="HTML",
        )
        if left <= 0 and drop["chat_id"] and drop["message_id"]:
            try:
                await bot.edit_message_text(
                    chat_id=int(drop["chat_id"]),
                    message_id=int(drop["message_id"]),
                    text='An airdrop is claimed <tg-emoji emoji-id="6141043182982407614">✨</tg-emoji>',
                    parse_mode="HTML",
                    reply_markup=None,
                )
            except Exception:
                try:
                    await bot.edit_message_caption(
                        chat_id=int(drop["chat_id"]),
                        message_id=int(drop["message_id"]),
                        caption='An airdrop is claimed <tg-emoji emoji-id="6141043182982407614">✨</tg-emoji>',
                        parse_mode="HTML",
                        reply_markup=None,
                    )
                except Exception:
                    pass
        return

    if len(args) > 1 and args[1].startswith("ref_"):
        try:
            ref_id = int(args[1].replace("ref_", "", 1))
        except ValueError:
            ref_id = 0
        uid = message.from_user.id
        uname = message.from_user.username or message.from_user.first_name or str(uid)
        if ref_id and ref_id != uid:
            try:
                cr, curr = get_db()
                curr.execute("SELECT referred_by FROM user_wallets WHERE user_id=?", (uid,))
                erow = curr.fetchone()
                already_ref = erow and erow["referred_by"]
                if not already_ref:
                    curr.execute("UPDATE user_wallets SET referred_by=? WHERE user_id=?", (ref_id, uid))
                    cr.commit()
                cr.close()
                if not already_ref:
                    bonus_gram = 0.5
                    atomic_adjust_gram_balance(ref_id, "", bonus_gram)
                    log_history(ref_id, "", "referral bonus", f"@{uname.lstrip('@')} joined via link", f"+{bonus_gram:g}")
                    try:
                        await bot.send_message(
                            ref_id,
                            f"🎁 <b>Bonus added!</b> @{html.escape(uname.lstrip('@'))} started the bot from your link (+<b>{bonus_gram:g}</b> <tg-emoji emoji-id=\"5310175153911541848\">💎</tg-emoji>).",
                            parse_mode="HTML",
                        )
                    except Exception:
                        pass
            except Exception:
                pass

    if len(args) > 1 and args[1] == "claim":
        conn, cursor = get_db()
        cursor.execute("SELECT balance FROM user_balances WHERE user_id=?", (message.from_user.id,))
        row = cursor.fetchone()
        conn.close()
        bal = row[0] if row else 0.0
        return await message.reply(f"🎁 **Claim Center**\nChat Game Balance: **${bal:.2f}**", reply_markup=start_markup(), parse_mode="Markdown")

    await message.reply(
        'New Year <tg-emoji emoji-id="5289831405658878873">🎉</tg-emoji>\n\n'
        "Welcome to PAIDSGAME — the largest NFT user number buying star premium rain gifting marketplace.\n"
        "Start trading today.",
        reply_markup=start_markup(), parse_mode="HTML",
    )




# --- AUTO-FETCH NFT LINK INTO INVENTORY + SELL (>0) + REAL BUY CONFIRM ---
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup

GRAM_CUSTOM_EMOJI = '<tg-emoji emoji-id="5256103955196321628">💎</tg-emoji>'


class SellNFTState(StatesGroup):
    waiting_price = State()


@dp.message(F.text.regexp(r"((?:https?://)?(?:t\.me/nft/|fragment\.com/gift/)[^\s]+)"))
async def handle_nft_link_autofetch(message: Message):
    if message.chat.type != "private":
        return
    if is_under_maintenance(message.from_user):
        return await message.reply("Under construction. Please try again later.")
    import re as _re
    m = _re.search(r"((?:https?://)?(?:t\.me/nft/|fragment\.com/gift/)[^\s]+)", message.text or "")
    if not m:
        return
    link = m.group(1)
    wait_msg = await message.answer("⏳ Fetching NFT details (name, number, model, color, floor)...")
    info = await parse_nft_gift_link(link)
    if not info:
        return await wait_msg.edit_text("❌ Could not fetch that NFT link. Check it and try again.")
    uid = message.from_user.id
    uname = message.from_user.username or message.from_user.first_name or ""
    conn, cursor = get_db()
    cursor.execute(
        "INSERT INTO storage_items (user_id, username, gift_url, title, number, collection_name, model_name, color_name, background_name, floor_gram, preview_image, listing_price_gram, for_sale, verified, status, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0.0, 0, 1, 'stored', ?)",
        (
            uid, uname, info["link"], info["name"], info.get("number", ""),
            info.get("collection", "Telegram Gift"),
            info.get("model", "Unknown"), info.get("color", "Unknown"), info.get("color", "Unknown"),
            float(info.get("floor_gram", 0.0)), info.get("image_url", ""), datetime.utcnow().isoformat(),
        ),
    )
    nft_id = cursor.lastrowid
    conn.commit()
    conn.close()
    log_history(uid, uname, "added NFT to Storage", f"{info['name']} (#{info.get('number','')})", "")
    floor_str = f"{info['floor_gram']:g} {GRAM_CUSTOM_EMOJI}" if float(info.get("floor_gram", 0)) > 0 else "N/A"
    kb = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="💰 List for Sale", callback_data=f"sell_inv:{nft_id}")
    ]])
    await wait_msg.edit_text(
        f"✅ <b>Added to Inventory!</b>\n\n"
        f"🎁 <b>Name:</b> {html.escape(info['name'])}\n"
        f"🔢 <b>Number:</b> #{html.escape(info.get('number','') or '-')}\n"
        f"🧩 <b>Model:</b> {html.escape(info.get('model','Unknown'))}\n"
        f"🎨 <b>Color:</b> {html.escape(info.get('color','Unknown'))}\n"
        f"📊 <b>Current Floor:</b> {floor_str}",
        parse_mode="HTML",
        reply_markup=kb,
    )


@dp.callback_query(F.data.startswith("sell_inv:"))
async def start_sell_inventory(call: CallbackQuery, state: FSMContext):
    try:
        nft_id = int(call.data.split(":")[1])
    except (ValueError, IndexError):
        return await call.answer("Invalid NFT.", show_alert=True)
    conn, cursor = get_db()
    cursor.execute("SELECT id, title FROM storage_items WHERE id=? AND user_id=?", (nft_id, call.from_user.id))
    item = cursor.fetchone()
    conn.close()
    if not item:
        return await call.answer("NFT not found.", show_alert=True)
    await state.update_data(nft_id=nft_id)
    await state.set_state(SellNFTState.waiting_price)
    await call.message.answer(
        f"💰 Set sale price for <b>{html.escape(item['title'])}</b> (must be strictly greater than <b>0</b>):",
        parse_mode="HTML",
    )
    await call.answer()


@dp.message(SellNFTState.waiting_price)
async def receive_sell_price(message: Message, state: FSMContext):
    try:
        price = float((message.text or "").strip().replace(",", ""))
    except ValueError:
        return await message.answer("❌ Send a valid number greater than 0.")
    if price <= 0:
        return await message.answer("❌ Price cannot be 0 or negative. Enter a greater amount.")
    data = await state.get_data()
    nft_id = int(data["nft_id"])
    conn, cursor = get_db()
    cursor.execute(
        "UPDATE storage_items SET listing_price_gram=?, for_sale=1, market_section='buy', status='listed' WHERE id=? AND user_id=?",
        (round(price, 4), nft_id, message.from_user.id),
    )
    conn.commit()
    conn.close()
    await state.clear()
    log_history(message.from_user.id, message.from_user.username or "", "listed NFT", f"Item #{nft_id}", f"{price:g}")
    await message.answer(f"✅ Listed for <b>{price:g}</b> {GRAM_CUSTOM_EMOJI}", parse_mode="HTML")


@dp.callback_query(F.data.startswith("buy_nft:"))
async def confirm_buy_nft(call: CallbackQuery):
    item_id = call.data.split(":")[1]
    conn, cursor = get_db()
    cursor.execute("SELECT id, title, listing_price_gram FROM storage_items WHERE id=? AND for_sale=1", (int(item_id),))
    listing = cursor.fetchone()
    conn.close()
    if not listing:
        return await call.answer("No longer available.", show_alert=True)
    price = float(listing["listing_price_gram"] or 0)
    kb = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="✅ Yes, Buy", callback_data=f"buy_yes:{item_id}"),
        InlineKeyboardButton(text="❌ No", callback_data="buy_no"),
    ]])
    await call.message.answer(
        f"Are you sure you want to buy <b>{html.escape(listing['title'])}</b> for <b>{price:g}</b> {GRAM_CUSTOM_EMOJI}?",
        parse_mode="HTML",
        reply_markup=kb,
    )
    await call.answer()


@dp.callback_query(F.data.startswith("buy_yes:"))
async def execute_buy_nft(call: CallbackQuery):
    item_id = int(call.data.split(":")[1])
    uid = call.from_user.id
    uname = call.from_user.username or call.from_user.first_name or str(uid)
    conn, cursor = get_db()
    cursor.execute("SELECT id, user_id, username, title, listing_price_gram FROM storage_items WHERE id=? AND for_sale=1", (item_id,))
    listing = cursor.fetchone()
    conn.close()
    if not listing:
        return await call.message.edit_text("❌ Already sold or removed.")
    seller_id = int(listing["user_id"])
    seller_uname = listing["username"] or str(seller_id)
    if seller_id == uid:
        return await call.message.edit_text("❌ You already own this NFT.")
    price = round(float(listing["listing_price_gram"] or 0), 4)
    if price <= 0:
        return await call.message.edit_text("❌ Invalid listing price.")
    ok, new_bal = atomic_adjust_gram_balance(uid, uname, -price)
    if not ok:
        return await call.message.edit_text(
            f"❌ Insufficient balance.\nBalance: <b>{new_bal:g}</b> {GRAM_CUSTOM_EMOJI}\nPrice: <b>{price:g}</b> {GRAM_CUSTOM_EMOJI}",
            parse_mode="HTML",
        )
    # Automatically credit seller & transfer NFT ownership to buyer's inventory
    _, seller_new_bal = atomic_adjust_gram_balance(seller_id, seller_uname, price)
    conn, cursor = get_db()
    cursor.execute("UPDATE storage_items SET for_sale=0, status='owned', user_id=?, username=? WHERE id=?", (uid, uname, item_id))
    conn.commit()
    conn.close()
    log_history(uid, uname, "BUY_NFT", listing["title"], f"-{price:g}")
    log_history(seller_id, seller_uname, "SOLD_NFT", f"{listing['title']} -> @{uname.lstrip('@')}", f"+{price:g}")
    try:
        await bot.send_message(
            seller_id,
            f"💰 <b>Your NFT Sold!</b>\nGift: <b>{html.escape(listing['title'])}</b>\nBuyer: @{html.escape(uname.lstrip('@'))}\nCredited: <b>+{price:g}</b> {GRAM_CUSTOM_EMOJI}\nNew Balance: <b>{seller_new_bal:g}</b> {GRAM_CUSTOM_EMOJI}",
            parse_mode="HTML",
        )
    except Exception:
        pass
    await call.message.edit_text(
        f"✅ <b>Purchase Successful!</b>\nGift: <b>{html.escape(listing['title'])}</b> is now in your Inventory!\nPaid: <b>{price:g}</b> {GRAM_CUSTOM_EMOJI}\nRemaining Balance: <b>{new_bal:g}</b> {GRAM_CUSTOM_EMOJI}",
        parse_mode="HTML",
    )
    await call.answer("Purchased!")


@dp.callback_query(F.data == "buy_no")
async def cancel_buy_nft(call: CallbackQuery):
    await call.message.edit_text("❌ Purchase cancelled.")
    await call.answer()


@dp.callback_query(F.data.startswith("frag_done:"))
async def mark_fragment_sent_alias(call: CallbackQuery):
    if not is_admin(call.from_user):
        return await call.answer("Owner only.", show_alert=True)
    parts = call.data.split(":")
    order_id = int(parts[1])
    user_id = int(parts[2])
    conn, cursor = get_db()
    cursor.execute("UPDATE market_orders SET status='sent' WHERE id=?", (order_id,))
    conn.commit()
    conn.close()
    try:
        await bot.send_message(user_id, f"✅ Your Fragment gift order <b>#{order_id}</b> has been sent!", parse_mode="HTML")
    except Exception:
        pass
    await call.message.edit_text((call.message.text or "") + "\n\n✅ <b>SENT</b>", parse_mode="HTML")
    await call.answer("Sent!")


@dp.callback_query(F.data.startswith("frag_refund:"))
async def refund_fragment_order_alias(call: CallbackQuery):
    if not is_admin(call.from_user):
        return await call.answer("Owner only.", show_alert=True)
    parts = call.data.split(":")
    order_id, user_id, price = int(parts[1]), int(parts[2]), float(parts[3])
    atomic_adjust_gram_balance(user_id, "", price)
    conn, cursor = get_db()
    cursor.execute("UPDATE market_orders SET status='refunded' WHERE id=?", (order_id,))
    conn.commit()
    conn.close()
    try:
        await bot.send_message(user_id, f"↩️ Order <b>#{order_id}</b> refunded: <b>{price:g}</b> {GRAM_CUSTOM_EMOJI}", parse_mode="HTML")
    except Exception:
        pass
    await call.message.edit_text((call.message.text or "") + "\n\n❌ <b>REFUNDED</b>", parse_mode="HTML")
    await call.answer("Refunded!")


# --- /refer OWNER COMMAND (Saves custom photo shown when users share Free Spin / referrals) ---
class ReferPhotoState(StatesGroup):
    waiting_photo = State()


@dp.message(F.chat.type == "private", Command("refer"))
async def cmd_refer_photo(message: Message, state: FSMContext):
    if not is_disturbor_dm(message):
        return
    await state.clear()
    await state.set_state(ReferPhotoState.waiting_photo)
    await message.reply("🖼 Send the <b>photo</b> you want shown whenever users share their <b>Free Spin / Gift referral link</b>.", parse_mode="HTML")


@dp.message(F.chat.type == "private", ReferPhotoState.waiting_photo, F.photo)
async def save_refer_photo(message: Message, state: FSMContext):
    if not is_disturbor_dm(message):
        return
    file_id = message.photo[-1].file_id
    set_setting("refer_photo_file_id", file_id)
    await state.clear()
    await message.reply("✅ Saved! This photo will now appear on the <b>Free Spin referral / share</b> screen.", parse_mode="HTML")


@dp.message(F.chat.type == "private", ReferPhotoState.waiting_photo)
async def save_refer_photo_invalid(message: Message):
    if not is_disturbor_dm(message):
        return
    await message.reply("Please send a <b>photo</b> (or /cancel to exit).", parse_mode="HTML")


@dp.message(F.chat.type.in_({"group", "supergroup"}))
async def track_stars_and_activity(message: Message):
    if message.chat.type not in ("group", "supergroup"):
        return
    if not message.from_user or message.from_user.is_bot:
        return
    # Always track active chat users for /rain (even when bot is NOT admin!)
    conn, cursor = get_db()
    cursor.execute(
        "INSERT INTO active_chat_users (chat_id, user_id, username, last_seen) VALUES (?, ?, ?, ?) ON CONFLICT(chat_id, user_id) DO UPDATE SET username=excluded.username, last_seen=excluded.last_seen",
        (message.chat.id, message.from_user.id, message.from_user.username or message.from_user.first_name or "", datetime.utcnow().isoformat()),
    )
    cursor.execute(
        "INSERT INTO connected_groups (chat_id, title, username) VALUES (?, ?, ?) ON CONFLICT(chat_id) DO UPDATE SET title=excluded.title, username=excluded.username",
        (message.chat.id, message.chat.title, message.chat.username),
    )
    cursor.execute("SELECT 1 FROM counted_groups WHERE chat_id=?", (message.chat.id,))
    is_counted = cursor.fetchone()
    conn.commit()
    conn.close()
    if not is_counted or (message.text and message.text.startswith("/")):
        return
    c_conn, c_cursor = get_db()
    c_cursor.execute(
        "INSERT INTO spenders (user_id, username, stars, timestamp) VALUES (?, ?, ?, ?)",
        (message.from_user.id, message.from_user.username or message.from_user.first_name, STARS_PER_POST, datetime.now()),
    )
    c_conn.commit()
    c_conn.close()
    await update_live_messages()


async def send_winner_announcement():
    conn, cursor = get_db()
    cursor.execute("SELECT chat_id FROM live_messages")
    chats = set(r[0] for r in cursor.fetchall())
    one_week_ago = datetime.now() - timedelta(days=7)
    cursor.execute("SELECT username, SUM(stars) as total FROM spenders WHERE timestamp >= ? GROUP BY LOWER(username) ORDER BY total DESC LIMIT 1", (one_week_ago,))
    winner = cursor.fetchone()
    conn.close()
    if winner and chats:
        msg = apply_premium_emojis(f"🎉 WINNER ANNOUNCEMENT! @{winner[0]} is #1 with {format_stars(winner[1])} Stars!")
        for cid in chats:
            try:
                await bot.send_message(cid, msg, parse_mode="HTML")
            except Exception:
                pass


async def daily_announcement():
    conn, cursor = get_db()
    cursor.execute("SELECT chat_id FROM live_messages")
    chats = set(r[0] for r in cursor.fetchall())
    cursor.execute("SELECT username, SUM(stars) as total FROM spenders GROUP BY LOWER(username) ORDER BY total DESC LIMIT 1")
    top_user = cursor.fetchone()
    conn.close()
    if top_user and chats:
        msg = apply_premium_emojis(f"🏆 Daily Top Spender: @{top_user[0]} ({format_stars(top_user[1])} Stars)!")
        for cid in chats:
            try:
                await bot.send_message(cid, msg, parse_mode="HTML")
            except Exception:
                pass


@dp.errors()
async def global_error_handler(event: ErrorEvent):
    if "Too Many Requests" in str(event.exception) or "Retry in" in str(event.exception):
        return
    logging.exception("Bot error: %s", event.exception)


async def main():
    async def _sync_external_markets():
        await asyncio.to_thread(sync_fragment_gifts_cache)
        await asyncio.to_thread(sync_marketapp_rent_cache)
    from keep_alive import _auto_end_expired_giveaways
    async def _check_gw_timers():
        await asyncio.to_thread(_auto_end_expired_giveaways)
    scheduler.add_job(_check_gw_timers, "interval", seconds=30)
    scheduler.add_job(_sync_external_markets, "interval", minutes=30)
    async def _delayed_initial_sync():
        await asyncio.sleep(15)
        await _sync_external_markets()
    asyncio.create_task(_delayed_initial_sync())
    scheduler.add_job(daily_announcement, "cron", hour=12, minute=0)
    scheduler.add_job(send_winner_announcement, "cron", day_of_week="sun", hour=12, minute=0)
    scheduler.start()
    await dp.start_polling(bot)









@dp.inline_query()
async def handle_refer_inline_query(inline_query: InlineQuery):
    uid = inline_query.from_user.id
    uname = inline_query.from_user.username or inline_query.from_user.first_name or "Friend"
    ref_link = f"https://t.me/Paidsgame?startapp=spin_{uid}"
    kb = InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="Play Free Spin & Win Gifts", url=ref_link)]]
    )
    fid = (get_setting("refer_photo_file_id", "") or "").strip()
    gift_name = ""
    gift_eid = ""
    try:
        conn, cur = get_db()
        cur.execute(
            "SELECT prize_name, emoji_id FROM free_spin_wins WHERE user_id=? AND prize_type='gift' ORDER BY id DESC LIMIT 1",
            (uid,),
        )
        row = cur.fetchone()
        conn.close()
        if row:
            gift_name = str(row["prize_name"] or "").strip()
            gift_eid = str(row["emoji_id"] or "").strip()
            if gift_name and not gift_eid:
                try:
                    from keep_alive import FREE_SPIN_GIFTS_45
                    for _g in FREE_SPIN_GIFTS_45:
                        if str(_g.get("name") or "").strip().lower() == gift_name.lower():
                            gift_eid = str(_g.get("emoji_id") or "").strip()
                            break
                except Exception:
                    pass
    except Exception:
        pass
    clean_u = html.escape(uname.lstrip("@"))
    if gift_name and gift_eid:
        gift_line = f'I Just won <tg-emoji emoji-id="6154379868185305520">🎁</tg-emoji> Free Collectible <b>{html.escape(gift_name)}</b> <tg-emoji emoji-id="{gift_eid}">🎁</tg-emoji>\n'
    else:
        gift_line = f'Spin now to win <tg-emoji emoji-id="6154379868185305520">🎁</tg-emoji> Free Collectible Gifts!\n'
    caption = (
        f'<tg-emoji emoji-id="6154379868185305520">🎉</tg-emoji> <b>Happy New Year 2027!!</b> <tg-emoji emoji-id="5289831405658878873">✨</tg-emoji>\n\n'
        f'{gift_line}'
        f'<tg-emoji emoji-id="6154722232913371823">✨</tg-emoji> Join <b>@{clean_u}</b> on <b>@Paidsgame</b> — spin the Free Wheel and win Telegram gifts &amp; Gram!\n\n'
        f'{ref_link}'
    )
    results = []
    if fid:
        results.append(
            InlineQueryResultCachedPhoto(
                id=f"refer_{uid}",
                photo_file_id=fid,
                caption=caption,
                parse_mode="HTML",
                reply_markup=kb,
            )
        )
    else:
        results.append(
            InlineQueryResultArticle(
                id=f"refer_{uid}",
                title="Share @Paidsgame Free Spin",
                description="Send your personal referral invite button",
                input_message_content=InputTextMessageContent(
                    message_text=caption,
                    parse_mode="HTML",
                ),
                reply_markup=kb,
            )
        )
    await inline_query.answer(results, cache_time=10, is_personal=True)


if __name__ == "__main__":
    keep_alive()
    asyncio.run(main())
