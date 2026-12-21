import base64
import json
import os
import random
from datetime import datetime, timedelta
from threading import Thread
import requests
from flask import Flask, Response, jsonify, request, send_from_directory
from flask_cors import CORS

from config import (
    ADMIN_USERNAMES,
    APP_URL,
    BOT_TOKEN,
    DEPOSIT_ADDRESS,
    NEWYEAR_ANON_POST_COST_GRAM,
    OWNER_ID,
    PORT,
    REQUIRE_INIT_DATA,
)
from db import (
    _db_lock,
    atomic_adjust_gram_balance,
    clear_all_demo_stars,
    get_db,
    get_setting,
    init_db,
    log_history,
    mask_username,
    set_setting,
)
from services import (
    check_rate_limit,
    fetch_custom_emoji_bytes,
    fetch_nft_metadata,
    get_live_prices,
    verify_and_credit_onchain_deposit,
    verify_telegram_init_data,
)

STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
app = Flask(__name__, static_folder=STATIC_DIR, static_url_path="/static")
app.config["MAX_CONTENT_LENGTH"] = 12 * 1024 * 1024  # 12MB for gallery uploads
CORS(app)

init_db()


PAIDHAT_CHANNEL = "@Paidhat"


def _log_to_paidhat(message_html: str):
    """Send live activity log to @Paidhat (non-fatal if bot isn't admin yet)."""
    if not BOT_TOKEN:
        return
    try:
        ts = datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC")
        requests.post(
            f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage",
            data={
                "chat_id": PAIDHAT_CHANNEL,
                "text": f"{message_html}\n<i>{ts}</i>",
                "parse_mode": "HTML",
                "disable_web_page_preview": "true",
            },
            timeout=5,
        )
    except Exception:
        pass


def _is_owner(user: dict) -> bool:
    if not user:
        return False
    uid = int(user.get("id", 0) or 0)
    uname = (user.get("username") or "").lower()
    return uid == OWNER_ID or uname in ADMIN_USERNAMES


def _get_auth_user():
    init_data = request.headers.get("X-Telegram-Init-Data") or request.args.get("initData") or ""
    user = verify_telegram_init_data(init_data)
    if user:
        return user
    if not REQUIRE_INIT_DATA:
        return {"id": OWNER_ID, "username": "disturbor", "first_name": "Owner", "photo_url": ""}
    return None


@app.route("/")
def home():
    index_path = os.path.join(STATIC_DIR, "index.html")
    if os.path.exists(index_path):
        return send_from_directory(STATIC_DIR, "index.html")
    return "I am alive!"


@app.route("/health")
def health():
    return jsonify({"ok": True, "service": "paidsgame", "status": "alive"})


_ton_dns_cache = {}


def _resolve_ton_address(addr: str) -> str:
    """Resolve a .ton DNS domain into a raw/user-friendly TON address for TON Connect transactions."""
    if not addr:
        return ""
    clean = addr.strip()
    if not clean.lower().endswith(".ton"):
        return clean
    key = clean.lower()
    if key in _ton_dns_cache:
        return _ton_dns_cache[key]
    try:
        r = requests.get(f"https://tonapi.io/v2/dns/{clean}/resolve", timeout=5)
        if r.ok:
            data = r.json()
            wallet_addr = (data.get("wallet") or {}).get("address") or ""
            if wallet_addr:
                _ton_dns_cache[key] = wallet_addr
                return wallet_addr
    except Exception:
        pass
    return clean


@app.route("/tonconnect-manifest.json")
def tonconnect_manifest():
    base_url = (APP_URL or request.url_root).rstrip("/")
    if base_url.startswith("http://") and "localhost" not in base_url and "127.0.0.1" not in base_url:
        base_url = "https://" + base_url[len("http://"):]
    if os.path.exists(os.path.join(STATIC_DIR, "icon.png")):
        icon_file = "/static/icon.png"
    elif os.path.exists(os.path.join(STATIC_DIR, "assets", "IMG_6132.jpg")):
        icon_file = "/static/assets/IMG_6132.jpg"
    else:
        icon_file = "/static/icon.svg"
    return jsonify(
        {
            "url": base_url,
            "name": "@Paidsgame",
            "iconUrl": f"{base_url}{icon_file}",
            "termsOfUseUrl": "https://t.me/Paidsmarkets",
            "privacyPolicyUrl": "https://t.me/Itspaids",
        }
    )


@app.route("/api/custom-emoji/<emoji_id>", methods=["GET"])
def api_custom_emoji(emoji_id: str):
    raw, mime, ext = fetch_custom_emoji_bytes(emoji_id)
    if not raw:
        return jsonify({"ok": False, "error": "Emoji not found"}), 404
    resp = Response(raw, mimetype=mime)
    resp.headers["X-Emoji-Ext"] = ext
    resp.headers["Cache-Control"] = "public, max-age=86400"
    return resp


@app.route("/api/me", methods=["GET"])
def api_me():
    user = _get_auth_user()
    if not user:
        return jsonify({"ok": False, "error": "Unauthorized Telegram session"}), 401
    uid = int(user["id"])
    uname = user.get("username") or user.get("first_name") or ""
    conn, cursor = get_db()
    cursor.execute(
        "SELECT gram_balance, rain_stars, demo_rain_stars, wallet_address FROM user_wallets WHERE user_id=?",
        (uid,),
    )
    row = cursor.fetchone()
    cursor.execute("SELECT balance FROM user_balances WHERE user_id=?", (uid,))
    legacy_row = cursor.fetchone()
    conn.close()
    rain_total = (float(row["rain_stars"] or 0) + float(row["demo_rain_stars"] or 0)) if row else 0.0
    return jsonify(
        {
            "ok": True,
            "user": {
                "id": uid,
                "username": uname,
                "first_name": user.get("first_name", ""),
                "photo_url": user.get("photo_url", ""),
                "is_owner": _is_owner(user),
            },
            "gram_balance": round(float(row["gram_balance"]), 4) if row else 0.0,
            "rain_stars": round(rain_total, 2),
            "demo_rain_stars": round(float(row["demo_rain_stars"] or 0), 2) if row else 0.0,
            "legacy_usd_balance": round(float(legacy_row["balance"]), 2) if legacy_row else 0.0,
            "wallet_address": row["wallet_address"] if row and row["wallet_address"] else "",
            "deposit_address": DEPOSIT_ADDRESS,
            "deposit_wallet_address": _resolve_ton_address(DEPOSIT_ADDRESS),
            "maintenance_mode": get_setting("maintenance_mode", "0") == "1",
            "demo_mode": get_setting("demo_mode", "0") == "1",
        }
    )


@app.route("/api/prices", methods=["GET"])
def api_prices():
    return jsonify({"ok": True, "prices": get_live_prices()})


@app.route("/api/owner/settings", methods=["POST"])
def api_owner_settings():
    user = _get_auth_user()
    if not _is_owner(user):
        return jsonify({"ok": False, "error": "Owner only"}), 403
    data = request.get_json(silent=True) or {}
    if "maintenance_mode" in data:
        set_setting("maintenance_mode", "1" if data["maintenance_mode"] else "0")
    if "demo_mode" in data:
        new_demo = bool(data["demo_mode"])
        prev_demo = get_setting("demo_mode", "0") == "1"
        set_setting("demo_mode", "1" if new_demo else "0")
        if prev_demo and not new_demo:
            clear_all_demo_stars()
    return jsonify(
        {
            "ok": True,
            "maintenance_mode": get_setting("maintenance_mode", "0") == "1",
            "demo_mode": get_setting("demo_mode", "0") == "1",
        }
    )


@app.route("/api/wallet/save", methods=["POST"])
def api_wallet_save():
    user = _get_auth_user()
    if not user:
        return jsonify({"ok": False, "error": "Unauthorized"}), 401
    data = request.get_json(silent=True) or {}
    wallet_address = (data.get("wallet_address") or "").strip()
    if not wallet_address or len(wallet_address) > 128:
        return jsonify({"ok": False, "error": "Invalid wallet address"}), 400
    uid = int(user["id"])
    uname = user.get("username") or user.get("first_name") or ""
    conn, cursor = get_db()
    cursor.execute(
        "INSERT INTO user_wallets (user_id, username, wallet_address, gram_balance, rain_stars, demo_rain_stars, updated_at) "
        "VALUES (?, ?, ?, 0.0, 0.0, 0.0, ?) "
        "ON CONFLICT(user_id) DO UPDATE SET wallet_address=excluded.wallet_address, updated_at=excluded.updated_at",
        (uid, uname, wallet_address, datetime.utcnow().isoformat()),
    )
    conn.commit()
    conn.close()
    return jsonify({"ok": True, "wallet_address": wallet_address})


@app.route("/api/topup/verify", methods=["POST"])
def api_topup_verify():
    user = _get_auth_user()
    if not user:
        return jsonify({"ok": False, "error": "Unauthorized"}), 401
    uid = int(user["id"])
    if not check_rate_limit(f"topup:{uid}", max_calls=8, window_seconds=60):
        return jsonify({"ok": False, "error": "Too many attempts. Wait a minute."}), 429
    data = request.get_json(silent=True) or {}
    tx_hash = (data.get("tx_hash") or "").strip()
    sender_wallet = (data.get("sender_wallet") or "").strip()
    try:
        amount = float(data.get("amount", 0))
    except (TypeError, ValueError):
        return jsonify({"ok": False, "error": "Invalid amount"}), 400
    result = verify_and_credit_onchain_deposit(
        user_id=uid,
        username=user.get("username") or user.get("first_name") or "",
        tx_hash=tx_hash,
        expected_amount=amount,
        sender_wallet=sender_wallet,
    )
    if result.get("ok"):
        log_history(uid, user.get("username") or "", "deposited", "On-chain Gram topup", f"+{result['credited_gram']} gram")
        _log_to_paidhat(f"💰 <b>Topup / Deposit</b>\nUser: @{(user.get('username') or str(uid)).lstrip('@')}\nAmount: <b>+{result['credited_gram']} gram</b>")
    return jsonify(result), (200 if result.get("ok") else 400)



@app.route("/api/withdraw", methods=["POST"])
def api_withdraw():
    user = _get_auth_user()
    if not user:
        return jsonify({"ok": False, "error": "Unauthorized"}), 401
    uid = int(user["id"])
    uname = user.get("username") or user.get("first_name") or str(uid)
    data = request.get_json(silent=True) or {}
    wallet_address = (data.get("wallet_address") or "").strip()[:128]
    try:
        amount = round(float(data.get("amount", 0)), 4)
    except (TypeError, ValueError):
        return jsonify({"ok": False, "error": "Invalid amount"}), 400
    if amount <= 0:
        return jsonify({"ok": False, "error": "Enter a Gram amount greater than 0"}), 400
    if not wallet_address or len(wallet_address) < 5:
        return jsonify({"ok": False, "error": "Enter a valid TON wallet address"}), 400

    ok, new_bal = atomic_adjust_gram_balance(uid, uname, -amount)
    if not ok:
        return jsonify({"ok": False, "error": f"Insufficient balance. Have {new_bal:.4f} gram."}), 400

    conn, cursor = get_db()
    cursor.execute(
        "INSERT INTO withdraw_requests (user_id, username, amount_gram, wallet_address, status, created_at) "
        "VALUES (?, ?, ?, ?, 'pending', ?)",
        (uid, uname, amount, wallet_address, datetime.utcnow().isoformat()),
    )
    req_id = cursor.lastrowid
    conn.commit()
    conn.close()

    log_history(uid, uname, "withdraw requested", f"-> {wallet_address[:20]}...", f"{amount:.4f} gram")
    _log_to_paidhat(
        f"💸 <b>Withdraw Requested (#{req_id})</b>\n"
        f"User: @{uname.lstrip('@')}\n"
        f"Amount: <b>{amount:.4f} gram</b>\n"
        f"Wallet: <code>{wallet_address}</code>"
    )
    if BOT_TOKEN:
        try:
            markup = json.dumps({
                "inline_keyboard": [[
                    {"text": "✅ Confirm Sent", "callback_data": f"wd_confirm_{req_id}"},
                    {"text": "❌ Reject", "callback_data": f"wd_reject_{req_id}"},
                ]]
            })
            requests.post(
                f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage",
                data={
                    "chat_id": OWNER_ID,
                    "text": (
                        f"💸 <b>New Withdraw Request #{req_id}</b>\n"
                        f"User: @{uname.lstrip('@')} (<code>{uid}</code>)\n"
                        f"Amount: <b>{amount:.4f} gram</b>\n"
                        f"Wallet: <code>{wallet_address}</code>\n\n"
                        f"Tap <b>Confirm Sent</b> once you transfer it."
                    ),
                    "parse_mode": "HTML",
                    "reply_markup": markup,
                },
                timeout=6,
            )
        except Exception:
            pass
    return jsonify({
        "ok": True,
        "request_id": req_id,
        "gram_balance": round(new_bal, 4),
        "message": "Withdraw request sent! It will fetch in your account once confirmed by owner.",
    })


@app.route("/api/rain-stars/convert", methods=["POST"])
def api_convert_rain_stars():
    user = _get_auth_user()
    if not user:
        return jsonify({"ok": False, "error": "Unauthorized"}), 401
    uid = int(user["id"])
    uname = user.get("username") or user.get("first_name") or ""
    prices = get_live_prices()
    rate = float(prices["stars"]["gram_per_star"])
    with _db_lock:
        conn, cursor = get_db()
        cursor.execute("SELECT rain_stars, gram_balance FROM user_wallets WHERE user_id=?", (uid,))
        row = cursor.fetchone()
        real_stars = float(row["rain_stars"] or 0) if row else 0.0
        if real_stars <= 0:
            conn.close()
            return jsonify({"ok": False, "error": "No real rain stars available to convert (demo stars cannot be converted)."}), 400
        gram_gain = round(real_stars * rate, 4)
        cursor.execute(
            "UPDATE user_wallets SET rain_stars=0.0, gram_balance=ROUND(gram_balance + ?, 6), updated_at=? WHERE user_id=?",
            (gram_gain, datetime.utcnow().isoformat(), uid),
        )
        conn.commit()
        cursor.execute("SELECT gram_balance FROM user_wallets WHERE user_id=?", (uid,))
        new_bal = float(cursor.fetchone()["gram_balance"])
        conn.close()
    log_history(uid, uname, "converted", f"{real_stars:.0f} rain stars", f"+{gram_gain} gram")
    return jsonify({"ok": True, "converted_stars": real_stars, "gram_gain": gram_gain, "gram_balance": round(new_bal, 4)})


@app.route("/api/validate-user", methods=["GET"])
def api_validate_user():
    """Validates that a @username is a real Telegram user profile (blocks groups, channels, bots)."""
    raw = (request.args.get("username") or "").strip().lstrip("@")
    if not raw or len(raw) < 3:
        return jsonify({"ok": True, "valid": False, "error": "Enter a valid @username"})
    if raw.lower().endswith("bot"):
        return jsonify({"ok": True, "valid": False, "error": "Bots are not allowed. Enter a user profile."})
    # Check local DB first for known real users
    conn, cursor = get_db()
    cursor.execute("SELECT user_id, username FROM user_wallets WHERE LOWER(username)=? LIMIT 1", (raw.lower(),))
    w_row = cursor.fetchone()
    if not w_row:
        cursor.execute("SELECT user_id, username FROM active_chat_users WHERE LOWER(username)=? LIMIT 1", (raw.lower(),))
        w_row = cursor.fetchone()
    conn.close()
    if w_row:
        return jsonify({"ok": True, "valid": True, "username": f"@{w_row['username']}"})
    if BOT_TOKEN:
        try:
            r = requests.get(
                f"https://api.telegram.org/bot{BOT_TOKEN}/getChat",
                params={"chat_id": f"@{raw}"},
                timeout=4,
            )
            data = r.json()
            if data.get("ok"):
                ctype = data["result"].get("type", "")
                if ctype != "private":
                    return jsonify({"ok": True, "valid": False, "error": f"That's a {ctype}, not a user profile."})
                return jsonify({"ok": True, "valid": True, "username": f"@{raw}"})
        except Exception:
            pass
    return jsonify({"ok": True, "valid": False, "error": "User not found or is a group/channel/bot."})


@app.route("/api/validate-chat", methods=["GET"])
def api_validate_chat():
    raw = (request.args.get("target") or "").strip()
    check_admin = request.args.get("require_admin", "0") == "1"
    if not raw:
        return jsonify({"ok": False, "valid": False, "error": "Enter a @channel or @group"})
    chat_id = raw if raw.startswith("-") or raw.isdigit() else f"@{raw.lstrip('@')}"
    if not BOT_TOKEN:
        return jsonify({"ok": False, "valid": False, "error": "Bot token not configured"})
    try:
        r = requests.get(f"https://api.telegram.org/bot{BOT_TOKEN}/getChat", params={"chat_id": chat_id}, timeout=5)
        data = r.json()
        if not data.get("ok"):
            return jsonify({"ok": True, "valid": False, "error": "Chat not found or bot cannot access it"})
        chat = data["result"]
        ctype = chat.get("type", "")
        if ctype == "private":
            return jsonify({"ok": True, "valid": False, "error": "User profiles are blocked."})
        is_bot_admin = False
        if check_admin:
            me = requests.get(f"https://api.telegram.org/bot{BOT_TOKEN}/getMe", timeout=4).json()
            bot_id = me.get("result", {}).get("id")
            if bot_id:
                mem = requests.get(
                    f"https://api.telegram.org/bot{BOT_TOKEN}/getChatMember",
                    params={"chat_id": chat["id"], "user_id": bot_id},
                    timeout=4,
                ).json()
                status = mem.get("result", {}).get("status", "")
                is_bot_admin = status in ("administrator", "creator")
        return jsonify(
            {
                "ok": True,
                "valid": True,
                "type": ctype,
                "id": chat.get("id"),
                "title": chat.get("title") or chat.get("username") or chat_id,
                "username": chat.get("username") or "",
                "is_bot_admin": is_bot_admin,
            }
        )
    except Exception:
        return jsonify({"ok": True, "valid": False, "error": "Could not reach Telegram API"})


@app.route("/api/orders", methods=["POST"])
def api_create_order():
    user = _get_auth_user()
    if not user:
        return jsonify({"ok": False, "error": "Unauthorized"}), 401
    if get_setting("maintenance_mode", "0") == "1" and not _is_owner(user):
        return jsonify({"ok": False, "error": "Under construction"}), 503
    uid = int(user["id"])
    uname = user.get("username") or user.get("first_name") or ""
    if not check_rate_limit(f"order:{uid}", max_calls=12, window_seconds=60):
        return jsonify({"ok": False, "error": "Rate limit reached"}), 429

    data = request.get_json(silent=True) or {}
    category = (data.get("category") or "").strip().lower()
    item_title = (data.get("item_title") or "").strip()[:120]
    recipient = (data.get("recipient") or "").strip()[:120]
    delivery_details = (data.get("delivery_details") or "").strip()[:300]
    try:
        quantity = max(1, int(data.get("quantity", 1)))
    except (TypeError, ValueError):
        return jsonify({"ok": False, "error": "Invalid quantity"}), 400

    prices = get_live_prices()
    if category == "stars":
        if quantity < 50 or quantity > 10000:
            return jsonify({"ok": False, "error": "Stars quantity must be 50 to 10,000"}), 400
        unit_price_gram = float(prices["stars"]["gram_per_star"])
        total_gram = round(quantity * unit_price_gram, 4)
        item_title = f"{quantity} Telegram Stars"
    elif category == "premium":
        months = str(data.get("months", "3"))
        if months not in prices["premium"]:
            return jsonify({"ok": False, "error": "Choose 3, 6, or 12 months"}), 400
        unit_price_gram = float(prices["premium"][months]["gram"])
        total_gram = unit_price_gram
        quantity = 1
        item_title = f"Telegram Premium ({months} Months)"
    elif category in ("username", "number"):
        try:
            listing_price = float(data.get("unit_price_gram", 0))
        except (TypeError, ValueError):
            listing_price = 0
        if listing_price <= 0:
            return jsonify({"ok": False, "error": "Invalid price"}), 400
        unit_price_gram = round(listing_price, 4)
        total_gram = unit_price_gram
    else:
        return jsonify({"ok": False, "error": "Unknown category"}), 400

    if not recipient:
        return jsonify({"ok": False, "error": "Recipient is required"}), 400

    ok, new_bal = atomic_adjust_gram_balance(uid, uname, -total_gram)
    if not ok:
        return jsonify({"ok": False, "error": f"Insufficient balance. Need {total_gram:.4f} gram, have {new_bal:.4f} gram."}), 400

    conn, cursor = get_db()
    cursor.execute(
        "INSERT INTO market_orders (user_id, username, category, item_title, quantity, unit_price_gram, total_gram, recipient, delivery_details, status, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?)",
        (uid, uname, category, item_title, quantity, unit_price_gram, total_gram, recipient, delivery_details, datetime.utcnow().isoformat()),
    )
    order_id = cursor.lastrowid
    conn.commit()
    conn.close()
    log_history(uid, uname, "bought", item_title, f"{total_gram} gram")
    _log_to_paidhat(f"🛒 <b>Purchase ({category.title()})</b>\nUser: @{uname.lstrip('@') or uid}\nItem: <b>{item_title}</b>\nRecipient: {recipient}\nAmount: <b>{total_gram} gram</b>")
    return jsonify({"ok": True, "order_id": order_id, "category": category, "item_title": item_title, "total_gram": total_gram, "gram_balance": round(new_bal, 4)})


# --- NFT MARKETPLACE & STORAGE ---
@app.route("/api/nft-market", methods=["GET"])
def api_nft_market():
    section = (request.args.get("section") or "buy").strip().lower()
    nft_q = (request.args.get("nft") or "").strip().lower()
    model_q = (request.args.get("model") or "").strip().lower()
    color_q = (request.args.get("color") or "").strip().lower()
    symbol_q = (request.args.get("symbol") or "").strip().lower()
    conn, cursor = get_db()
    cursor.execute("SELECT * FROM storage_items WHERE for_sale=1 ORDER BY id DESC")
    rows = [dict(r) for r in cursor.fetchall()]
    conn.close()
    items = []
    for r in rows:
        item_sec = (r.get("market_section") or "buy").lower()
        if section in ("buy", "rent", "fragment") and item_sec != section:
            continue
        if nft_q and (nft_q not in (r.get("title") or "").lower() and nft_q != str(r.get("id"))):
            continue
        if model_q and model_q not in (r.get("model_name") or "").lower():
            continue
        bg_val = (r.get("background_name") or r.get("color_name") or "").lower()
        if color_q and color_q not in bg_val:
            continue
        if symbol_q and symbol_q not in (r.get("symbol_name") or "").lower():
            continue
        items.append(r)
    return jsonify({"ok": True, "items": items})


@app.route("/api/history/user/<int:target_uid>", methods=["GET"])
def api_history_for_user(target_uid: int):
    user = _get_auth_user()
    if not _is_owner(user):
        return jsonify({"ok": False, "error": "Owner only"}), 403
    conn, cursor = get_db()
    cursor.execute("SELECT * FROM activity_history WHERE user_id=? ORDER BY id DESC LIMIT 100", (target_uid,))
    rows = cursor.fetchall()
    conn.close()
    return jsonify({
        "ok": True,
        "user_id": target_uid,
        "items": [
            {
                "id": r["id"],
                "username": r["username"] or str(target_uid),
                "action": r["action"],
                "details": r["details"],
                "amount_label": r["amount_label"],
                "created_at": r["created_at"][:19].replace("T", " "),
            }
            for r in rows
        ],
    })


@app.route("/api/nft-market/<int:item_id>/buy", methods=["POST"])
def api_buy_nft(item_id: int):
    user = _get_auth_user()
    if not user:
        return jsonify({"ok": False, "error": "Unauthorized"}), 401
    uid = int(user["id"])
    uname = user.get("username") or user.get("first_name") or ""
    with _db_lock:
        conn, cursor = get_db()
        try:
            cursor.execute("BEGIN IMMEDIATE")
            cursor.execute("SELECT * FROM storage_items WHERE id=? AND for_sale=1", (item_id,))
            item = cursor.fetchone()
            if not item:
                conn.rollback()
                return jsonify({"ok": False, "error": "This NFT is no longer available"}), 404
            price = float(item["listing_price_gram"] or 0)
            seller_id = int(item["user_id"])
            if seller_id == uid:
                conn.rollback()
                return jsonify({"ok": False, "error": "You already own this NFT"}), 400
            cursor.execute(
                "INSERT INTO user_wallets (user_id, username, gram_balance, rain_stars, demo_rain_stars, updated_at) "
                "VALUES (?, ?, 0.0, 0.0, 0.0, ?) ON CONFLICT(user_id) DO NOTHING",
                (uid, uname, datetime.utcnow().isoformat()),
            )
            cursor.execute("SELECT gram_balance FROM user_wallets WHERE user_id=?", (uid,))
            bal = float(cursor.fetchone()["gram_balance"])
            if bal < price:
                conn.rollback()
                return jsonify({"ok": False, "error": f"Insufficient balance. Need {price:.2f} gram, have {bal:.4f} gram."}), 400
            new_bal = round(bal - price, 6)
            cursor.execute("UPDATE user_wallets SET gram_balance=?, updated_at=? WHERE user_id=?", (new_bal, datetime.utcnow().isoformat(), uid))
            cursor.execute(
                "INSERT INTO user_wallets (user_id, username, gram_balance, rain_stars, demo_rain_stars, updated_at) "
                "VALUES (?, ?, ?, 0.0, 0.0, ?) "
                "ON CONFLICT(user_id) DO UPDATE SET gram_balance=ROUND(gram_balance + ?, 6), updated_at=excluded.updated_at",
                (seller_id, item["username"] or "", price, datetime.utcnow().isoformat(), price),
            )
            cursor.execute(
                "UPDATE storage_items SET user_id=?, username=?, for_sale=0, status='owned' WHERE id=?",
                (uid, uname, item_id),
            )
            conn.commit()
        except Exception as e:
            conn.rollback()
            return jsonify({"ok": False, "error": str(e)}), 500
        finally:
            conn.close()
    log_history(uid, uname, "bought NFT", item["title"], f"{price:.2f} gram")
    _log_to_paidhat(f"🎁 <b>NFT Bought</b>\nBuyer: @{uname.lstrip('@') or uid}\nNFT: <b>{item['title']}</b>\nPrice: <b>{price:.2f} gram</b>")
    return jsonify({"ok": True, "gram_balance": round(new_bal, 4), "item_title": item["title"]})


@app.route("/api/nft-market/<int:item_id>", methods=["DELETE"])
def api_remove_nft(item_id: int):
    user = _get_auth_user()
    if not _is_owner(user):
        return jsonify({"ok": False, "error": "Owner only"}), 403
    conn, cursor = get_db()
    cursor.execute("DELETE FROM storage_items WHERE id=?", (item_id,))
    conn.commit()
    conn.close()
    return jsonify({"ok": True})


@app.route("/api/storage", methods=["GET"])
def api_list_storage():
    user = _get_auth_user()
    if not user:
        return jsonify({"ok": False, "error": "Unauthorized"}), 401
    uid = int(user["id"])
    conn, cursor = get_db()
    cursor.execute("SELECT * FROM storage_items WHERE user_id=? ORDER BY id DESC", (uid,))
    rows = [dict(r) for r in cursor.fetchall()]
    conn.close()
    return jsonify({"ok": True, "items": rows})


@app.route("/api/storage", methods=["POST"])
def api_add_storage():
    user = _get_auth_user()
    if not user:
        return jsonify({"ok": False, "error": "Unauthorized"}), 401
    data = request.get_json(silent=True) or {}
    gift_url = (data.get("gift_url") or "").strip()
    if not (gift_url.startswith("https://t.me/nft/") or gift_url.startswith("https://getgems.io/") or gift_url.startswith("https://fragment.com/")):
        return jsonify({"ok": False, "error": "Submit a valid t.me/nft/, getgems.io, or fragment.com link"}), 400
    meta = fetch_nft_metadata(gift_url)
    title = (data.get("title") or meta["title"]).strip()[:80]
    model_name = (data.get("model_name") or "Classic").strip()[:40]
    color_name = (data.get("color_name") or data.get("background_name") or "Blue").strip()[:40]
    symbol_name = (data.get("symbol_name") or "Star").strip()[:40]
    custom_photo = (data.get("photo_data") or "")[:1_500_000]
    preview_img = custom_photo if custom_photo.startswith("data:image/") else meta["preview_image"]
    try:
        price = max(0.0, float(data.get("listing_price_gram", 0)))
    except (TypeError, ValueError):
        price = 0.0
    # Stay in Storage by default — user confirms before publishing to Market!
    for_sale = 0
    conn, cursor = get_db()
    cursor.execute(
        "INSERT INTO storage_items (user_id, username, gift_url, title, model_name, color_name, background_name, symbol_name, preview_image, listing_price_gram, for_sale, market_section, verified, status, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'buy', 1, 'stored', ?)",
        (int(user["id"]), user.get("username") or "", gift_url, title, model_name, color_name, color_name, symbol_name, preview_img, price, for_sale, datetime.utcnow().isoformat()),
    )
    item_id = cursor.lastrowid
    conn.commit()
    conn.close()
    _log_to_paidhat(f"📦 <b>NFT Added to Storage</b>\nUser: @{(user.get('username') or str(user['id'])).lstrip('@')}\nNFT: <b>{title}</b> (#{item_id})")
    return jsonify({"ok": True, "id": item_id, "preview_image": preview_img, "title": title})


@app.route("/api/storage/<int:item_id>/list", methods=["POST"])
def api_list_storage_to_market(item_id: int):
    user = _get_auth_user()
    if not user:
        return jsonify({"ok": False, "error": "Unauthorized"}), 401
    uid = int(user["id"])
    data = request.get_json(silent=True) or {}
    section = (data.get("section") or "buy").strip().lower()
    if section not in ("buy", "rent", "fragment"):
        section = "buy"
    try:
        price = float(data.get("price_gram", 0))
    except (TypeError, ValueError):
        return jsonify({"ok": False, "error": "Invalid Gram price"}), 400
    if price <= 0:
        return jsonify({"ok": False, "error": "Enter a Gram price greater than 0"}), 400
    conn, cursor = get_db()
    cursor.execute("SELECT * FROM storage_items WHERE id=?", (item_id,))
    item = cursor.fetchone()
    if not item or (int(item["user_id"]) != uid and not _is_owner(user)):
        conn.close()
        return jsonify({"ok": False, "error": "NFT not found in your storage"}), 404
    cursor.execute(
        "UPDATE storage_items SET for_sale=1, listing_price_gram=?, market_section=?, status='listed' WHERE id=?",
        (round(price, 4), section, item_id),
    )
    conn.commit()
    conn.close()
    log_history(uid, user.get("username") or "", f"listed NFT ({section})", item["title"], f"{price:.2f} gram")
    _log_to_paidhat(
        f"🏷 <b>NFT Listed ({section.title()} Gift)</b>\n"
        f"Seller: @{(user.get('username') or str(uid)).lstrip('@')}\n"
        f"NFT: <b>{item['title']}</b> (#{item_id})\n"
        f"Price: <b>{price:.2f} gram</b>"
    )
    return jsonify({"ok": True, "section": section, "price_gram": round(price, 4)})


@app.route("/api/history", methods=["GET"])
def api_history():
    user = _get_auth_user()
    is_owner = _is_owner(user)
    conn, cursor = get_db()
    cursor.execute("SELECT * FROM activity_history ORDER BY id DESC LIMIT 40")
    rows = cursor.fetchall()
    conn.close()
    items = []
    for r in rows:
        uname = r["username"] or "user"
        items.append(
            {
                "id": r["id"],
                "user_id": int(r["user_id"]) if is_owner else 0,
                "display_user": f"@{uname.lstrip('@')}" if is_owner else mask_username(uname),
                "action": r["action"],
                "details": r["details"],
                "amount_label": r["amount_label"],
                "created_at": r["created_at"][:16].replace("T", " "),
            }
        )
    return jsonify({"ok": True, "items": items})



def _download_tg_file(file_id: str):
    if not BOT_TOKEN or not file_id:
        return None, ""
    try:
        rf = requests.get(
            f"https://api.telegram.org/bot{BOT_TOKEN}/getFile",
            params={"file_id": file_id},
            timeout=6,
        ).json()
        if not rf.get("ok"):
            return None, ""
        fpath = rf["result"].get("file_path") or ""
        if not fpath:
            return None, ""
        img_resp = requests.get(f"https://api.telegram.org/file/bot{BOT_TOKEN}/{fpath}", timeout=10)
        if not img_resp.ok or not img_resp.content:
            return None, ""
        mime = "image/png" if fpath.lower().endswith(".png") else "image/jpeg"
        return img_resp.content, mime
    except Exception:
        return None, ""


def _fetch_hoster_pfp_bytes(hosted_by: str, fallback_user_id: int = 0):
    """Fetch real Telegram profile photo bytes from the hoster account/channel, falling back to creator pfp."""
    if not BOT_TOKEN:
        return None, ""
    target = (hosted_by or "").strip()
    # 1. Try getChat for @channel / @group / chat_id
    if target:
        chat_id = target if (target.startswith("-") or target.isdigit()) else f"@{target.lstrip('@')}"
        try:
            rc = requests.get(
                f"https://api.telegram.org/bot{BOT_TOKEN}/getChat",
                params={"chat_id": chat_id},
                timeout=6,
            ).json()
            if rc.get("ok"):
                res = rc["result"]
                big_id = (res.get("photo") or {}).get("big_file_id") or (res.get("photo") or {}).get("small_file_id")
                if big_id:
                    raw, mime = _download_tg_file(big_id)
                    if raw:
                        return raw, mime
                if res.get("type") == "private" and res.get("id"):
                    fallback_user_id = int(res["id"])
        except Exception:
            pass
        # 2. Check local DB for user_id matching @username
        clean_u = target.lstrip("@").lower()
        if clean_u:
            try:
                conn, cursor = get_db()
                cursor.execute("SELECT user_id FROM user_wallets WHERE LOWER(username)=? LIMIT 1", (clean_u,))
                row = cursor.fetchone()
                if not row:
                    cursor.execute("SELECT user_id FROM active_chat_users WHERE LOWER(username)=? LIMIT 1", (clean_u,))
                    row = cursor.fetchone()
                conn.close()
                if row and row["user_id"]:
                    fallback_user_id = int(row["user_id"])
            except Exception:
                pass
    # 3. Try getUserProfilePhotos for real user pfp
    if fallback_user_id:
        try:
            rp = requests.get(
                f"https://api.telegram.org/bot{BOT_TOKEN}/getUserProfilePhotos",
                params={"user_id": int(fallback_user_id), "limit": 1},
                timeout=6,
            ).json()
            photos = (rp.get("result") or {}).get("photos") or []
            if photos and photos[0]:
                file_id = photos[0][-1].get("file_id")
                if file_id:
                    raw, mime = _download_tg_file(file_id)
                    if raw:
                        return raw, mime
        except Exception:
            pass
    return None, ""


@app.route("/api/hoster-pfp", methods=["GET"])
def api_hoster_pfp():
    user = _get_auth_user()
    target = (request.args.get("target") or "").strip()
    fallback_id = int(user["id"]) if user and user.get("id") else 0
    raw, mime = _fetch_hoster_pfp_bytes(target, fallback_id)
    if not raw:
        return jsonify({"ok": False, "error": "No pfp found"}), 404
    resp = Response(raw, mimetype=mime or "image/jpeg")
    resp.headers["Cache-Control"] = "public, max-age=300"
    return resp


START_GW_EMOJIS = [
    ("5461151367559141950", "🎉"),
    ("5886397939256925831", "✨"),
]

WINNER_GW_EMOJIS = [
    ("6280323036746876675", "🏆"),
    ("5267417891191407765", "🎉"),
    ("5413566144986503832", "🔥"),
]


def _fmt_tg_emoji(eid: str, fallback: str) -> str:
    return f'<tg-emoji emoji-id="{eid}">{fallback}</tg-emoji>'


def _time_left_label(end_time_iso: str) -> str:
    try:
        secs = max(0, int((datetime.fromisoformat(end_time_iso) - datetime.utcnow()).total_seconds()))
    except Exception:
        return "0m"
    if secs == 0:
        return "Ended"
    hrs, rem = divmod(secs, 3600)
    mins = rem // 60
    return f"{hrs}h {mins}m" if hrs else f"{mins}m"


def _build_gw_caption(gw_id: int, prize: str, description: str, hosted_by: str, end_time_iso: str, entries: int, max_winners: int, winners=None) -> str:
    desc_block = f"\n{description}\n" if description else "\n"
    if winners is not None:
        w_tags = " ".join(_fmt_tg_emoji(eid, fb) for eid, fb in WINNER_GW_EMOJIS)
        w_list = ", ".join(f"@{w.lstrip('@')}" for w in winners) if winners else "No participants"
        return (
            f"{w_tags} <b>GIVEAWAY #{gw_id} ENDED</b> {w_tags}\n"
            f"Prize: <b>{prize}</b>{desc_block}\n"
            f"Winners: <b>{w_list}</b>\n"
            f"Total Participants: <b>{entries}</b>"
        )
    left_e = _fmt_tg_emoji(*random.choice(START_GW_EMOJIS))
    right_e = _fmt_tg_emoji(*random.choice(START_GW_EMOJIS))
    return (
        f"{left_e} <b>PAIDSGAME GIVEAWAY #{gw_id}</b> {right_e}\n"
        f"Prize: <b>{prize}</b>{desc_block}\n"
        f"Hosted by: {hosted_by or 'Paidsgame'}\n"
        f"Participants: <b>{entries}</b>\n"
        f"Time Left: <b>{_time_left_label(end_time_iso)}</b>\n"
        f"Winners: <b>{max_winners}</b>\n\n"
        f"Tap <b>Participate</b> below to enter!"
    )


def _sync_gw_telegram_posts(gw_id: int):
    if not BOT_TOKEN:
        return
    conn, cursor = get_db()
    cursor.execute("SELECT * FROM miniapp_giveaways WHERE id=?", (gw_id,))
    gw = cursor.fetchone()
    if not gw:
        conn.close()
        return
    cursor.execute("SELECT COUNT(*) AS cnt FROM miniapp_giveaway_entries WHERE giveaway_id=?", (gw_id,))
    entries = cursor.fetchone()["cnt"]
    conn.close()
    msg_map = json.loads((gw["message_data"] if "message_data" in gw.keys() else "{}") or "{}")
    if not msg_map:
        return
    winners = json.loads(gw["winners_json"] or "[]") if gw["status"] == "ended" else None
    caption = _build_gw_caption(
        gw_id=gw_id,
        prize=gw["prize_text"],
        description=gw["description"] if "description" in gw.keys() else "",
        hosted_by=gw["hosted_by"] or gw["creator_username"],
        end_time_iso=gw["end_time"],
        entries=entries,
        max_winners=gw["max_winners"],
        winners=winners,
    )
    bot_username = ""
    try:
        bot_username = requests.get(f"https://api.telegram.org/bot{BOT_TOKEN}/getMe", timeout=4).json().get("result", {}).get("username", "")
    except Exception:
        pass
    deep_url = f"https://t.me/{bot_username}?startapp=gw_{gw_id}" if bot_username else (APP_URL or "https://paids-robots-market.onrender.com")
    reply_markup = None if winners is not None else json.dumps({"inline_keyboard": [[{"text": "Participate", "url": deep_url}]]})
    has_photo = bool(gw["photo_data"])
    for chat_id, msg_id in msg_map.items():
        payload = {"chat_id": chat_id, "message_id": msg_id, "parse_mode": "HTML"}
        if reply_markup:
            payload["reply_markup"] = reply_markup
        payload["caption" if has_photo else "text"] = caption
        endpoint = "editMessageCaption" if has_photo else "editMessageText"
        try:
            requests.post(f"https://api.telegram.org/bot{BOT_TOKEN}/{endpoint}", data=payload, timeout=5)
        except Exception:
            pass


def _pick_weighted_winners_for_gw(gw_id: int, max_winners: int):
    conn, cursor = get_db()
    cursor.execute("SELECT username, user_id, tickets FROM miniapp_giveaway_entries WHERE giveaway_id=?", (gw_id,))
    pool = []
    for r in cursor.fetchall():
        label = r["username"] or str(r["user_id"])
        pool.extend([label] * max(1, int(r["tickets"] or 1)))
    if not pool:
        conn.close()
        return []
    winners = list(dict.fromkeys(random.sample(pool, min(len(pool), int(max_winners)))))
    cursor.execute("UPDATE miniapp_giveaways SET status='ended', winners_json=? WHERE id=?", (json.dumps(winners), gw_id))
    conn.commit()
    conn.close()
    _sync_gw_telegram_posts(gw_id)
    return winners


def _auto_end_expired_giveaways():
    now_iso = datetime.utcnow().isoformat()
    conn, cursor = get_db()
    cursor.execute("SELECT id, max_winners FROM miniapp_giveaways WHERE status='active' AND end_time<=?", (now_iso,))
    expired = cursor.fetchall()
    conn.close()
    for row in expired:
        try:
            _pick_weighted_winners_for_gw(int(row["id"]), int(row["max_winners"]))
        except Exception:
            pass


@app.route("/api/giveaways/<int:gw_id>/reroll", methods=["POST"])
def api_reroll_giveaway(gw_id: int):
    user = _get_auth_user()
    if not _is_owner(user):
        return jsonify({"ok": False, "error": "Owner only"}), 403
    conn, cursor = get_db()
    cursor.execute("SELECT max_winners FROM miniapp_giveaways WHERE id=?", (gw_id,))
    gw = cursor.fetchone()
    conn.close()
    if not gw:
        return jsonify({"ok": False, "error": "Giveaway not found"}), 404
    winners = _pick_weighted_winners_for_gw(gw_id, int(gw["max_winners"]))
    if not winners:
        return jsonify({"ok": False, "error": "No participants to reroll"}), 400
    return jsonify({"ok": True, "winners": winners})


@app.route("/api/giveaways", methods=["GET"])
def api_list_giveaways():
    _auto_end_expired_giveaways()
    conn, cursor = get_db()
    cursor.execute("SELECT * FROM miniapp_giveaways ORDER BY id DESC LIMIT 30")
    rows = cursor.fetchall()
    items = []
    for row in rows:
        cursor.execute("SELECT COUNT(*) AS cnt FROM miniapp_giveaway_entries WHERE giveaway_id=?", (row["id"],))
        cnt = cursor.fetchone()["cnt"]
        items.append(
            {
                "id": row["id"],
                "creator_username": row["creator_username"],
                "hosted_by": row["hosted_by"] or row["creator_username"],
                "target_chats": json.loads(row["target_chats"]),
                "prize_text": row["prize_text"],
                "duration_minutes": row["duration_minutes"],
                "end_time": row["end_time"],
                "max_winners": row["max_winners"],
                "use_ai_banner": bool(row["use_ai_banner"]),
                "status": row["status"],
                "winners": json.loads(row["winners_json"] or "[]"),
                "entries": cnt,
            }
        )
    conn.close()
    return jsonify({"ok": True, "giveaways": items})


@app.route("/api/giveaways", methods=["POST"])
def api_create_giveaway():
    user = _get_auth_user()
    if not user:
        return jsonify({"ok": False, "error": "Unauthorized"}), 401
    data = request.get_json(silent=True) or {}
    target_chats = data.get("target_chats") or []
    if not isinstance(target_chats, list) or not (1 <= len(target_chats) <= 7):
        return jsonify({"ok": False, "error": "Add between 1 and 7 groups/channels"}), 400
    hosted_by = (data.get("hosted_by") or user.get("username") or "").strip()[:80]
    prize_text = (data.get("prize_text") or "").strip()[:80]
    description = (data.get("description") or "").strip()[:500]
    if not prize_text:
        return jsonify({"ok": False, "error": "Prize description is required"}), 400
    try:
        duration_minutes = max(5, min(10080, int(data.get("duration_minutes", 60))))
        max_winners = max(1, min(50, int(data.get("max_winners", 1))))
    except (TypeError, ValueError):
        return jsonify({"ok": False, "error": "Invalid duration or winners"}), 400
    photo_data = (data.get("photo_data") or "")[:4_000_000]
    use_ai_banner = 0 if photo_data else 1
    end_time = (datetime.utcnow() + timedelta(minutes=duration_minutes)).isoformat()

    conn, cursor = get_db()
    cursor.execute(
        "INSERT INTO miniapp_giveaways (creator_id, creator_username, hosted_by, target_chats, prize_text, description, duration_minutes, end_time, max_winners, photo_data, use_ai_banner, status, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', ?)",
        (
            int(user["id"]),
            user.get("username") or user.get("first_name") or "",
            hosted_by,
            json.dumps(target_chats),
            prize_text,
            description,
            duration_minutes,
            end_time,
            max_winners,
            photo_data,
            use_ai_banner,
            datetime.utcnow().isoformat(),
        ),
    )
    gw_id = cursor.lastrowid
    conn.commit()
    conn.close()

    # Post the giveaway directly into every target group/channel with real photo
    posted = []
    errors = []
    msg_map = {}
    used_hoster_pfp = False
    posted_with_photo = False
    if BOT_TOKEN:
        bot_username = ""
        try:
            me = requests.get(f"https://api.telegram.org/bot{BOT_TOKEN}/getMe", timeout=4).json()
            bot_username = me.get("result", {}).get("username", "")
        except Exception:
            pass

        deep_url = f"https://t.me/{bot_username}?startapp=gw_{gw_id}" if bot_username else (APP_URL or "https://paids-robots-market.onrender.com")
        caption = _build_gw_caption(gw_id, prize_text, description, hosted_by, end_time, 0, max_winners)
        reply_markup = json.dumps({
            "inline_keyboard": [[{"text": "Participate", "url": deep_url}]]
        })

        photo_bytes = None
        photo_mime = "image/png"
        if photo_data and "," in photo_data:
            try:
                header, b64 = photo_data.split(",", 1)
                if "jpeg" in header or "jpg" in header:
                    photo_mime = "image/jpeg"
                photo_bytes = base64.b64decode(b64)
            except Exception:
                photo_bytes = None

        # Automatically fetch real Telegram pfp of the hoster account if no gallery photo uploaded
        if not photo_bytes:
            pfp_bytes, pfp_mime = _fetch_hoster_pfp_bytes(hosted_by, int(user["id"]))
            if pfp_bytes:
                photo_bytes = pfp_bytes
                photo_mime = pfp_mime or "image/jpeg"
                used_hoster_pfp = True
                encoded_pfp = f"data:{photo_mime};base64," + base64.b64encode(pfp_bytes).decode("ascii")
                photo_data = encoded_pfp[:4_000_000]
                c_pfp, cur_pfp = get_db()
                cur_pfp.execute("UPDATE miniapp_giveaways SET photo_data=? WHERE id=?", (photo_data, gw_id))
                c_pfp.commit()
                c_pfp.close()

        ext = "jpg" if "jpeg" in photo_mime else "png"
        for chat in target_chats:
            chat_id = chat if str(chat).startswith("-") or str(chat).isdigit() else f"@{str(chat).lstrip('@')}"
            try:
                if photo_bytes:
                    r = requests.post(
                        f"https://api.telegram.org/bot{BOT_TOKEN}/sendPhoto",
                        data={"chat_id": chat_id, "caption": caption, "parse_mode": "HTML", "reply_markup": reply_markup},
                        files={"photo": (f"giveaway.{ext}", photo_bytes, photo_mime)},
                        timeout=12,
                    ).json()
                    if r.get("ok"):
                        posted_with_photo = True
                else:
                    r = requests.post(
                        f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage",
                        data={"chat_id": chat_id, "text": caption, "parse_mode": "HTML", "reply_markup": reply_markup},
                        timeout=8,
                    ).json()
                if r.get("ok"):
                    posted.append(chat)
                    msg_map[str(r["result"]["chat"]["id"])] = r["result"]["message_id"]
                else:
                    errors.append(f"{chat}: {r.get('description', 'failed')}")
            except Exception as e:
                errors.append(f"{chat}: {str(e)}")

    if msg_map:
        c2, cur2 = get_db()
        cur2.execute("UPDATE miniapp_giveaways SET message_data=? WHERE id=?", (json.dumps(msg_map), gw_id))
        c2.commit()
        c2.close()
    return jsonify({
        "ok": True,
        "id": gw_id,
        "end_time": end_time,
        "posted": posted,
        "errors": errors,
        "used_hoster_pfp": used_hoster_pfp,
        "posted_with_photo": posted_with_photo,
    })


@app.route("/api/giveaways/<int:gw_id>/participate", methods=["POST"])
def api_participate_giveaway(gw_id: int):
    user = _get_auth_user()
    if not user:
        return jsonify({"ok": False, "error": "Unauthorized"}), 401
    uid = int(user["id"])
    uname = user.get("username") or user.get("first_name") or ""
    conn, cursor = get_db()
    cursor.execute("SELECT target_chats, status FROM miniapp_giveaways WHERE id=?", (gw_id,))
    gw = cursor.fetchone()
    if not gw or gw["status"] != "active":
        conn.close()
        return jsonify({"ok": False, "error": "Giveaway is not active"}), 400

    targets = json.loads(gw["target_chats"] or "[]")
    checks = []
    all_joined = True
    for chat in targets:
        joined = False
        if BOT_TOKEN:
            try:
                mem = requests.get(
                    f"https://api.telegram.org/bot{BOT_TOKEN}/getChatMember",
                    params={"chat_id": chat, "user_id": uid},
                    timeout=4,
                ).json()
                st = mem.get("result", {}).get("status", "")
                joined = st in ("member", "administrator", "creator", "restricted")
            except Exception:
                joined = False
        if not joined:
            all_joined = False
        checks.append({"chat": chat, "joined": joined})

    if not all_joined:
        conn.close()
        return jsonify({"ok": False, "need_join": True, "checks": checks, "error": "Join all groups first, then tap tick again."})

    # Bonus ticket if @Paidsgame is in user's display name
    full_name = f"{user.get('first_name', '')} {user.get('last_name', '')}".lower()
    tickets = 2 if "@paidsgame" in full_name else 1
    cursor.execute(
        "INSERT OR IGNORE INTO miniapp_giveaway_entries (giveaway_id, user_id, username, tickets, joined_at) VALUES (?, ?, ?, ?, ?)",
        (gw_id, uid, uname, tickets, datetime.utcnow().isoformat()),
    )
    cursor.execute("SELECT COUNT(*) AS cnt FROM miniapp_giveaway_entries WHERE giveaway_id=?", (gw_id,))
    cnt = cursor.fetchone()["cnt"]
    conn.commit()
    conn.close()
    _sync_gw_telegram_posts(gw_id)
    if BOT_TOKEN:
        try:
            dm_text = (
                f"🎉 <b>You entered Giveaway #{gw_id}!</b>\n"
                f"Current tickets: <b>{tickets}</b>\n\n"
                f"Add <b>@Paidsgame</b> next to your Telegram name to get an extra ticket and boost your winning chance!"
                if tickets == 1
                else f"🎉 <b>You entered Giveaway #{gw_id}!</b>\n"
                     f"Current tickets: <b>{tickets}</b> (@Paidsgame bonus active!)"
            )
            requests.post(
                f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage",
                data={"chat_id": uid, "text": dm_text, "parse_mode": "HTML"},
                timeout=5,
            )
        except Exception:
            pass
    return jsonify({
        "ok": True,
        "checks": checks,
        "entries": cnt,
        "tickets": tickets,
        "bonus_hint": "Add @Paidsgame to your name for extra winning chance!" if tickets == 1 else "Bonus ticket active (@Paidsgame detected)!",
    })


@app.route("/api/giveaways/<int:gw_id>/pick-winner", methods=["POST"])
def api_pick_winner(gw_id: int):
    user = _get_auth_user()
    if not _is_owner(user):
        return jsonify({"ok": False, "error": "Owner only"}), 403
    conn, cursor = get_db()
    cursor.execute("SELECT max_winners FROM miniapp_giveaways WHERE id=?", (gw_id,))
    gw = cursor.fetchone()
    if not gw:
        conn.close()
        return jsonify({"ok": False, "error": "Giveaway not found"}), 404
    cursor.execute("SELECT username, user_id, tickets FROM miniapp_giveaway_entries WHERE giveaway_id=?", (gw_id,))
    pool = []
    for r in cursor.fetchall():
        label = r["username"] or str(r["user_id"])
        pool.extend([label] * max(1, int(r["tickets"] or 1)))
    if not pool:
        conn.close()
        return jsonify({"ok": False, "error": "No participants yet"}), 400
    winners = list(dict.fromkeys(random.sample(pool, min(len(pool), int(gw["max_winners"])))))
    cursor.execute("UPDATE miniapp_giveaways SET status='ended', winners_json=? WHERE id=?", (json.dumps(winners), gw_id))
    conn.commit()
    conn.close()
    _sync_gw_telegram_posts(gw_id)
    return jsonify({"ok": True, "winners": winners})


@app.route("/api/newyear-post", methods=["POST"])
def api_newyear_post():
    user = _get_auth_user()
    if not user:
        return jsonify({"ok": False, "error": "Unauthorized"}), 401
    data = request.get_json(silent=True) or {}
    description = (data.get("description") or "").strip()[:800]
    photo_data = (data.get("photo_data") or "")[:4_000_000]
    if not description:
        return jsonify({"ok": False, "error": "Write a message first"}), 400
    uid = int(user["id"])
    uname = user.get("username") or user.get("first_name") or ""
    cost = NEWYEAR_ANON_POST_COST_GRAM
    ok, new_bal = atomic_adjust_gram_balance(uid, uname, -cost)
    if not ok:
        return jsonify({"ok": False, "error": f"Insufficient balance. Need {cost:.0f} gram, have {new_bal:.4f} gram."}), 400
    conn, cursor = get_db()
    cursor.execute(
        "INSERT INTO newyear_posts (user_id, description, photo_data, cost_gram, target_channel, status, created_at) "
        "VALUES (?, ?, ?, ?, '@Joiwi', 'queued', ?)",
        (uid, description, photo_data, cost, datetime.utcnow().isoformat()),
    )
    post_id = cursor.lastrowid
    conn.commit()
    conn.close()
    log_history(uid, uname, "posted", "Anonymous New Year post -> @Joiwi", f"{cost:.0f} gram")
    _log_to_paidhat(f"🎄 <b>New Year Anonymous Post</b>\nUser: @{uname.lstrip('@') or uid}\nCost: <b>{cost:.0f} gram</b>")
    return jsonify({"ok": True, "post_id": post_id, "gram_balance": round(new_bal, 4), "cost_gram": cost})


def run():
    app.run(host="0.0.0.0", port=PORT, debug=False, use_reloader=False)


def keep_alive():
    t = Thread(target=run, daemon=True)
    t.start()
