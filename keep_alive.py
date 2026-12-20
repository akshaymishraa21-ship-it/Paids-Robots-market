import json
import os
import random
from datetime import datetime, timedelta
from threading import Thread
import requests
from flask import Flask, jsonify, request, send_from_directory
from flask_cors import CORS

from config import (
    APP_URL,
    BOT_TOKEN,
    DEPOSIT_ADDRESS,
    NEWYEAR_ANON_POST_COST_GRAM,
    OWNER_ID,
    PORT,
    REQUIRE_INIT_DATA,
    ADMIN_USERNAMES,
)
from db import atomic_adjust_gram_balance, get_db, init_db
from services import (
    check_rate_limit,
    get_live_prices,
    verify_and_credit_onchain_deposit,
    verify_telegram_init_data,
)

STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
app = Flask(__name__, static_folder=STATIC_DIR, static_url_path="/static")
CORS(app)

init_db()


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
        # Local dev mode only
        return {
            "id": OWNER_ID,
            "username": "dev_user",
            "first_name": "Dev",
            "photo_url": "",
        }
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


@app.route("/tonconnect-manifest.json")
def tonconnect_manifest():
    base_url = APP_URL or request.url_root.rstrip("/")
    return jsonify(
        {
            "url": base_url,
            "name": "Paidsgame Market",
            "iconUrl": f"{base_url}/static/icon.svg",
            "termsOfUseUrl": "https://t.me/Paidsmarkets",
            "privacyPolicyUrl": "https://t.me/Itspaids",
        }
    )


@app.route("/api/me", methods=["GET"])
def api_me():
    user = _get_auth_user()
    if not user:
        return jsonify({"ok": False, "error": "Unauthorized Telegram session"}), 401
    uid = int(user["id"])
    uname = user.get("username") or user.get("first_name") or ""
    conn, cursor = get_db()
    cursor.execute(
        "SELECT gram_balance, wallet_address FROM user_wallets WHERE user_id=?", (uid,)
    )
    row = cursor.fetchone()
    cursor.execute("SELECT balance FROM user_balances WHERE user_id=?", (uid,))
    legacy_row = cursor.fetchone()
    conn.close()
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
            "legacy_usd_balance": round(float(legacy_row["balance"]), 2) if legacy_row else 0.0,
            "wallet_address": row["wallet_address"] if row and row["wallet_address"] else "",
            "deposit_address": DEPOSIT_ADDRESS,
        }
    )


@app.route("/api/prices", methods=["GET"])
def api_prices():
    return jsonify({"ok": True, "prices": get_live_prices()})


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
        "INSERT INTO user_wallets (user_id, username, wallet_address, gram_balance, updated_at) "
        "VALUES (?, ?, ?, 0.0, ?) "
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
        return jsonify({"ok": False, "error": "Too many verification attempts. Please wait a minute."}), 429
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
    return jsonify(result), (200 if result.get("ok") else 400)


@app.route("/api/orders", methods=["POST"])
def api_create_order():
    user = _get_auth_user()
    if not user:
        return jsonify({"ok": False, "error": "Unauthorized"}), 401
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
    # Recompute total price strictly server-side (never trust client price)
    if category == "stars":
        if quantity < 50 or quantity > 10000:
            return jsonify({"ok": False, "error": "Stars quantity must be between 50 and 10,000"}), 400
        unit_price_gram = float(prices["stars"]["gram_per_star"])
        total_gram = round(quantity * unit_price_gram, 4)
        item_title = f"{quantity} Telegram Stars"
    elif category == "premium":
        months = str(data.get("months", "3"))
        if months not in prices["premium"]:
            return jsonify({"ok": False, "error": "Premium duration must be 3, 6, or 12 months"}), 400
        unit_price_gram = float(prices["premium"][months]["gram"])
        total_gram = unit_price_gram
        quantity = 1
        item_title = f"Telegram Premium ({months} Months)"
    elif category in ("nft", "username", "number"):
        try:
            listing_price = float(data.get("unit_price_gram", 0))
        except (TypeError, ValueError):
            listing_price = 0
        if listing_price <= 0:
            return jsonify({"ok": False, "error": "Invalid listing price"}), 400
        unit_price_gram = round(listing_price, 4)
        total_gram = unit_price_gram
    else:
        return jsonify({"ok": False, "error": "Unknown catalog category"}), 400

    if not recipient:
        return jsonify({"ok": False, "error": "Recipient (@username or wallet) is required"}), 400

    ok, new_bal = atomic_adjust_gram_balance(uid, uname, -total_gram)
    if not ok:
        return jsonify(
            {
                "ok": False,
                "error": f"Insufficient Gram balance. Need {total_gram:.4f} Gram, have {new_bal:.4f} Gram.",
            }
        ), 400

    conn, cursor = get_db()
    cursor.execute(
        "INSERT INTO market_orders (user_id, username, category, item_title, quantity, unit_price_gram, total_gram, recipient, delivery_details, status, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?)",
        (uid, uname, category, item_title, quantity, unit_price_gram, total_gram, recipient, delivery_details, datetime.utcnow().isoformat()),
    )
    order_id = cursor.lastrowid
    conn.commit()
    conn.close()

    return jsonify(
        {
            "ok": True,
            "order_id": order_id,
            "item_title": item_title,
            "total_gram": total_gram,
            "gram_balance": round(new_bal, 4),
            "status": "pending",
        }
    )


@app.route("/api/validate-chat", methods=["GET"])
def api_validate_chat():
    raw = (request.args.get("target") or "").strip()
    if not raw:
        return jsonify({"ok": False, "valid": False, "error": "Enter a @channel, @group, or chat ID"})
    chat_id = raw if raw.startswith("-") or raw.isdigit() else f"@{raw.lstrip('@')}"
    if not BOT_TOKEN:
        return jsonify({"ok": False, "valid": False, "error": "Bot token not configured on server"})
    try:
        r = requests.get(
            f"https://api.telegram.org/bot{BOT_TOKEN}/getChat",
            params={"chat_id": chat_id},
            timeout=5,
        )
        data = r.json()
        if not data.get("ok"):
            return jsonify({"ok": True, "valid": False, "error": "Chat not found or bot cannot access it"})
        chat = data["result"]
        ctype = chat.get("type", "")
        if ctype == "private":
            return jsonify(
                {
                    "ok": True,
                    "valid": False,
                    "type": "private",
                    "error": "User profiles are blocked. Only groups, supergroups, or channels are allowed.",
                }
            )
        if ctype not in ("group", "supergroup", "channel"):
            return jsonify({"ok": True, "valid": False, "type": ctype, "error": "Unsupported chat type."})
        return jsonify(
            {
                "ok": True,
                "valid": True,
                "type": ctype,
                "id": chat.get("id"),
                "title": chat.get("title") or chat.get("username") or chat_id,
                "username": chat.get("username") or "",
            }
        )
    except Exception:
        return jsonify({"ok": True, "valid": False, "error": "Could not reach Telegram API"})


@app.route("/api/giveaways", methods=["GET"])
def api_list_giveaways():
    conn, cursor = get_db()
    cursor.execute("SELECT * FROM miniapp_giveaways ORDER BY id DESC LIMIT 30")
    rows = cursor.fetchall()
    items = []
    for row in rows:
        cursor.execute(
            "SELECT COUNT(*) AS cnt FROM miniapp_giveaway_entries WHERE giveaway_id=?",
            (row["id"],),
        )
        cnt = cursor.fetchone()["cnt"]
        items.append(
            {
                "id": row["id"],
                "creator_username": row["creator_username"],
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
    if isinstance(target_chats, str):
        target_chats = [c.strip() for c in target_chats.split(",") if c.strip()]
    if len(target_chats) not in (1, 2, 4, 6):
        return jsonify({"ok": False, "error": "Select 1, 2, 4, or 6 target groups/channels"}), 400
    prize_text = (data.get("prize_text") or "").strip()[:80]
    if not prize_text:
        return jsonify({"ok": False, "error": "Short prize description is required"}), 400
    try:
        duration_minutes = max(5, min(10080, int(data.get("duration_minutes", 60))))
        max_winners = max(1, min(50, int(data.get("max_winners", 1))))
    except (TypeError, ValueError):
        return jsonify({"ok": False, "error": "Invalid duration or winner count"}), 400
    use_ai_banner = 1 if data.get("use_ai_banner", True) else 0
    end_time = (datetime.utcnow() + timedelta(minutes=duration_minutes)).isoformat()

    conn, cursor = get_db()
    cursor.execute(
        "INSERT INTO miniapp_giveaways (creator_id, creator_username, target_chats, prize_text, duration_minutes, end_time, max_winners, use_ai_banner, status, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'active', ?)",
        (
            int(user["id"]),
            user.get("username") or user.get("first_name") or "",
            json.dumps(target_chats),
            prize_text,
            duration_minutes,
            end_time,
            max_winners,
            use_ai_banner,
            datetime.utcnow().isoformat(),
        ),
    )
    gw_id = cursor.lastrowid
    conn.commit()
    conn.close()
    return jsonify({"ok": True, "id": gw_id, "end_time": end_time})


@app.route("/api/giveaways/<int:gw_id>/participate", methods=["POST"])
def api_participate_giveaway(gw_id: int):
    user = _get_auth_user()
    if not user:
        return jsonify({"ok": False, "error": "Unauthorized"}), 401
    uid = int(user["id"])
    uname = user.get("username") or user.get("first_name") or ""
    conn, cursor = get_db()
    cursor.execute("SELECT status FROM miniapp_giveaways WHERE id=?", (gw_id,))
    gw = cursor.fetchone()
    if not gw or gw["status"] != "active":
        conn.close()
        return jsonify({"ok": False, "error": "Giveaway is not active"}), 400
    cursor.execute(
        "INSERT OR IGNORE INTO miniapp_giveaway_entries (giveaway_id, user_id, username, joined_at) VALUES (?, ?, ?, ?)",
        (gw_id, uid, uname, datetime.utcnow().isoformat()),
    )
    cursor.execute("SELECT COUNT(*) AS cnt FROM miniapp_giveaway_entries WHERE giveaway_id=?", (gw_id,))
    cnt = cursor.fetchone()["cnt"]
    conn.commit()
    conn.close()
    return jsonify({"ok": True, "entries": cnt})


@app.route("/api/giveaways/<int:gw_id>/pick-winner", methods=["POST"])
def api_pick_winner(gw_id: int):
    user = _get_auth_user()
    if not _is_owner(user):
        return jsonify({"ok": False, "error": "Only @disturbor can manually pick winners"}), 403
    data = request.get_json(silent=True) or {}
    manual_winners = data.get("winners") or []
    conn, cursor = get_db()
    cursor.execute("SELECT max_winners, status FROM miniapp_giveaways WHERE id=?", (gw_id,))
    gw = cursor.fetchone()
    if not gw:
        conn.close()
        return jsonify({"ok": False, "error": "Giveaway not found"}), 404
    if manual_winners:
        winners = [str(w).strip() for w in manual_winners if str(w).strip()]
    else:
        cursor.execute("SELECT username, user_id FROM miniapp_giveaway_entries WHERE giveaway_id=?", (gw_id,))
        entries = [r["username"] or str(r["user_id"]) for r in cursor.fetchall()]
        if not entries:
            conn.close()
            return jsonify({"ok": False, "error": "No participants yet"}), 400
        winners = random.sample(entries, min(len(entries), int(gw["max_winners"])))
    cursor.execute(
        "UPDATE miniapp_giveaways SET status='ended', winners_json=? WHERE id=?",
        (json.dumps(winners), gw_id),
    )
    conn.commit()
    conn.close()
    return jsonify({"ok": True, "winners": winners})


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
    title = (data.get("title") or gift_url.rstrip("/").split("/")[-1]).strip()[:80]
    try:
        price = max(0.0, float(data.get("listing_price_gram", 0)))
    except (TypeError, ValueError):
        price = 0.0
    conn, cursor = get_db()
    cursor.execute(
        "INSERT INTO storage_items (user_id, username, gift_url, title, listing_price_gram, verified, status, created_at) "
        "VALUES (?, ?, ?, ?, ?, 0, 'pending_verification', ?)",
        (int(user["id"]), user.get("username") or "", gift_url, title, price, datetime.utcnow().isoformat()),
    )
    item_id = cursor.lastrowid
    conn.commit()
    conn.close()
    return jsonify({"ok": True, "id": item_id, "status": "pending_verification"})


@app.route("/api/newyear-post", methods=["POST"])
def api_newyear_post():
    user = _get_auth_user()
    if not user:
        return jsonify({"ok": False, "error": "Unauthorized"}), 401
    data = request.get_json(silent=True) or {}
    description = (data.get("description") or "").strip()[:800]
    photo_url = (data.get("photo_url") or "").strip()[:400]
    if not description:
        return jsonify({"ok": False, "error": "Write a description for your anonymous post"}), 400
    uid = int(user["id"])
    uname = user.get("username") or user.get("first_name") or ""
    cost = NEWYEAR_ANON_POST_COST_GRAM
    ok, new_bal = atomic_adjust_gram_balance(uid, uname, -cost)
    if not ok:
        return jsonify({"ok": False, "error": f"Insufficient balance. Need {cost:.2f} Gram, have {new_bal:.4f} Gram."}), 400
    conn, cursor = get_db()
    cursor.execute(
        "INSERT INTO newyear_posts (user_id, description, photo_url, cost_gram, target_channel, status, created_at) "
        "VALUES (?, ?, ?, ?, '@Joiwi', 'queued', ?)",
        (uid, description, photo_url, cost, datetime.utcnow().isoformat()),
    )
    post_id = cursor.lastrowid
    conn.commit()
    conn.close()
    return jsonify({"ok": True, "post_id": post_id, "gram_balance": round(new_bal, 4), "cost_gram": cost})


def run():
    app.run(host="0.0.0.0", port=PORT, debug=False, use_reloader=False)


def keep_alive():
    t = Thread(target=run, daemon=True)
    t.start()
