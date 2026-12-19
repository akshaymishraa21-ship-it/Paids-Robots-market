import os
import json
import sqlite3
import hashlib
import hmac
import urllib.parse
import base64
from datetime import datetime, timedelta
from threading import Thread
from flask import Flask, request, jsonify, send_from_directory

app = Flask(__name__, static_folder=".")
DB_PATH = "market_stats.db"
BOT_TOKEN = os.environ.get("BOT_TOKEN", "")
OWNER_ID = int(os.environ.get("OWNER_ID", "6146191046"))
OWNER_USERNAME = os.environ.get("OWNER_USERNAME", "disturbor").lower()
WALLET_ADDRESS = os.environ.get("WALLET_ADDRESS", "Disturborme.ton")
ANON_POST_FEE = float(os.environ.get("ANON_POST_FEE", "0.5"))


def get_db():
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def verify_init_data(init_data: str):
    """Validate Telegram WebApp initData HMAC-SHA256 signature."""
    if not init_data or not BOT_TOKEN:
        return None
    try:
        parsed = dict(urllib.parse.parse_qsl(init_data, keep_blank_values=True))
        received_hash = parsed.pop("hash", None)
        if not received_hash:
            return None
        data_check_string = "\n".join(f"{k}={v}" for k, v in sorted(parsed.items()))
        secret_key = hmac.new(b"WebAppData", BOT_TOKEN.encode(), hashlib.sha256).digest()
        calculated_hash = hmac.new(secret_key, data_check_string.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(calculated_hash, received_hash):
            return None
        user_json = parsed.get("user")
        return json.loads(user_json) if user_json else None
    except Exception:
        return None


def get_request_user():
    init_data = request.headers.get("X-Telegram-Init-Data") or (request.json or {}).get("initData", "")
    user = verify_init_data(init_data)
    if user:
        return user
    # Fallback for local preview only when BOT_TOKEN is unset
    if not BOT_TOKEN:
        return {"id": OWNER_ID, "username": OWNER_USERNAME, "first_name": "Preview"}
    return None


@app.after_request
def add_cors_headers(resp):
    resp.headers["Access-Control-Allow-Origin"] = "*"
    resp.headers["Access-Control-Allow-Headers"] = "Content-Type, X-Telegram-Init-Data"
    resp.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
    return resp


@app.route("/")
def index():
    return send_from_directory(".", "index.html")


@app.route("/styles.css")
def styles():
    return send_from_directory(".", "styles.css")


@app.route("/app.js")
def app_js():
    return send_from_directory(".", "app.js")


@app.route("/health")
def health():
    return "I am alive!"


@app.route("/api/me", methods=["GET", "POST", "OPTIONS"])
def api_me():
    if request.method == "OPTIONS":
        return ("", 204)
    user = get_request_user()
    if not user:
        return jsonify({"error": "Unauthorized"}), 401
    uid = int(user["id"])
    uname = user.get("username") or user.get("first_name") or str(uid)
    conn = get_db()
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO user_balances (user_id, username, balance) VALUES (?, ?, 0.0) "
        "ON CONFLICT(user_id) DO UPDATE SET username=excluded.username",
        (uid, uname),
    )
    conn.commit()
    cur.execute("SELECT balance FROM user_balances WHERE user_id=?", (uid,))
    bal = cur.fetchone()["balance"]

    cur.execute("SELECT chat_id, title, username FROM connected_groups")
    groups = [dict(r) for r in cur.fetchall()]
    conn.close()

    is_owner = (uid == OWNER_ID) or (uname.lower() == OWNER_USERNAME)
    return jsonify({
        "user": user,
        "balance": round(float(bal), 4),
        "wallet_address": WALLET_ADDRESS,
        "is_owner": is_owner,
        "groups": groups,
        "anon_post_fee": ANON_POST_FEE,
    })


@app.route("/api/deposit/confirm", methods=["POST", "OPTIONS"])
def api_deposit_confirm():
    if request.method == "OPTIONS":
        return ("", 204)
    user = get_request_user()
    if not user:
        return jsonify({"error": "Unauthorized"}), 401
    data = request.get_json(force=True)
    amount = float(data.get("amount", 0))
    tx_boc = data.get("boc", "")
    if amount <= 0:
        return jsonify({"error": "Invalid amount"}), 400
    uid = int(user["id"])
    uname = user.get("username") or user.get("first_name") or str(uid)

    conn = get_db()
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO user_balances (user_id, username, balance) VALUES (?, ?, ?) "
        "ON CONFLICT(user_id) DO UPDATE SET balance = balance + excluded.balance",
        (uid, uname, amount),
    )
    cur.execute(
        "INSERT INTO orders (user_id, username, item_type, item_detail, cost_gram, status, created_at) "
        "VALUES (?, ?, 'deposit', ?, ?, 'confirmed', ?)",
        (uid, uname, tx_boc[:120] or "TON Connect", amount, datetime.now().isoformat()),
    )
    conn.commit()
    cur.execute("SELECT balance FROM user_balances WHERE user_id=?", (uid,))
    new_bal = cur.fetchone()["balance"]
    conn.close()
    return jsonify({"ok": True, "balance": round(float(new_bal), 4)})


@app.route("/api/order", methods=["POST", "OPTIONS"])
def api_order():
    if request.method == "OPTIONS":
        return ("", 204)
    user = get_request_user()
    if not user:
        return jsonify({"error": "Unauthorized"}), 401
    data = request.get_json(force=True)
    item_type = data.get("item_type", "")
    recipient = str(data.get("recipient", "")).strip()
    detail = str(data.get("detail", "")).strip()
    cost = float(data.get("cost_gram", 0))
    if cost <= 0 or item_type not in ("stars", "premium", "nft_gift", "nft_username", "anon_number"):
        return jsonify({"error": "Invalid order"}), 400

    uid = int(user["id"])
    uname = user.get("username") or user.get("first_name") or str(uid)
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT balance FROM user_balances WHERE user_id=?", (uid,))
    row = cur.fetchone()
    bal = float(row["balance"]) if row else 0.0
    if bal < cost:
        conn.close()
        return jsonify({"error": "Insufficient Gram balance"}), 400

    cur.execute("UPDATE user_balances SET balance = balance - ? WHERE user_id=?", (cost, uid))
    cur.execute(
        "INSERT INTO orders (user_id, username, item_type, item_detail, cost_gram, status, created_at) "
        "VALUES (?, ?, ?, ?, ?, 'processing', ?)",
        (uid, uname, item_type, f"{recipient} | {detail}", cost, datetime.now().isoformat()),
    )
    conn.commit()
    cur.execute("SELECT balance FROM user_balances WHERE user_id=?", (uid,))
    new_bal = cur.fetchone()["balance"]
    conn.close()
    return jsonify({"ok": True, "balance": round(float(new_bal), 4)})


@app.route("/api/listings", methods=["GET"])
def api_listings():
    category = request.args.get("category", "gift")
    conn = get_db()
    cur = conn.cursor()
    cur.execute(
        "SELECT id, owner_id, owner_username, category, title, nft_url, image_url, price_gram, for_sale "
        "FROM nft_listings WHERE category=? AND for_sale=1 ORDER BY id DESC",
        (category,),
    )
    items = [dict(r) for r in cur.fetchall()]
    conn.close()
    return jsonify({"items": items})


@app.route("/api/storage", methods=["GET"])
def api_storage():
    user = get_request_user()
    if not user:
        return jsonify({"error": "Unauthorized"}), 401
    uid = int(user["id"])
    conn = get_db()
    cur = conn.cursor()
    cur.execute(
        "SELECT id, category, title, nft_url, image_url, price_gram, for_sale "
        "FROM nft_listings WHERE owner_id=? ORDER BY id DESC",
        (uid,),
    )
    items = [dict(r) for r in cur.fetchall()]
    conn.close()
    return jsonify({"items": items})


@app.route("/api/storage/price", methods=["POST", "OPTIONS"])
def api_storage_price():
    if request.method == "OPTIONS":
        return ("", 204)
    user = get_request_user()
    if not user:
        return jsonify({"error": "Unauthorized"}), 401
    data = request.get_json(force=True)
    item_id = int(data.get("id", 0))
    price = float(data.get("price_gram", 0))
    for_sale = 1 if price > 0 else 0
    conn = get_db()
    cur = conn.cursor()
    cur.execute(
        "UPDATE nft_listings SET price_gram=?, for_sale=? WHERE id=? AND owner_id=?",
        (price, for_sale, item_id, int(user["id"])),
    )
    conn.commit()
    conn.close()
    return jsonify({"ok": True})


@app.route("/api/giveaways", methods=["GET"])
def api_giveaways():
    conn = get_db()
    cur = conn.cursor()
    cur.execute(
        "SELECT id, description, end_time, max_winners, button_text, status, sponsor_channel "
        "FROM giveaways ORDER BY id DESC LIMIT 20"
    )
    gws = [dict(r) for r in cur.fetchall()]
    conn.close()
    return jsonify({"giveaways": gws})


@app.route("/api/giveaway/create", methods=["POST", "OPTIONS"])
def api_giveaway_create():
    if request.method == "OPTIONS":
        return ("", 204)
    user = get_request_user()
    if not user:
        return jsonify({"error": "Unauthorized"}), 401
    data = request.get_json(force=True)
    title = str(data.get("title", "Paidsgame Giveaway")).strip()
    prize = str(data.get("prize", "100 TON")).strip()
    winners = max(1, int(data.get("winners", 1)))
    duration_hours = max(1, int(data.get("duration_hours", 24)))
    button_text = str(data.get("button_text", "Participate")).strip() or "Participate"
    target_chats = data.get("target_chats", [])
    image_b64 = data.get("image_b64")
    host_handle = str(data.get("host_handle") or f"@{user.get('username') or 'Paidsmarkets'}")

    end_time = (datetime.now() + timedelta(hours=duration_hours)).isoformat()
    created_at = datetime.now().isoformat()

    conn = get_db()
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO giveaways (photo_id, description, end_time, max_participants, max_winners, "
        "button_text, status, message_data, sponsor_channel, created_at, host_handle, prize_short, pending_publish) "
        "VALUES (?, ?, ?, 99999, ?, ?, 'pending', ?, 'none', ?, ?, ?, 1)",
        (
            image_b64[:400000] if image_b64 else "",
            f"{title}\nPrize: {prize}",
            end_time,
            winners,
            button_text,
            json.dumps({"targets": target_chats}),
            created_at,
            host_handle,
            prize[:18].upper(),
        ),
    )
    gw_id = cur.lastrowid
    conn.commit()
    conn.close()
    return jsonify({"ok": True, "giveaway_id": gw_id})


@app.route("/api/giveaway/override_winner", methods=["POST", "OPTIONS"])
def api_override_winner():
    if request.method == "OPTIONS":
        return ("", 204)
    user = get_request_user()
    if not user:
        return jsonify({"error": "Unauthorized"}), 401
    uid = int(user["id"])
    uname = (user.get("username") or "").lower()
    if uid != OWNER_ID and uname != OWNER_USERNAME:
        return jsonify({"error": "Forbidden"}), 403
    data = request.get_json(force=True)
    gw_id = int(data.get("giveaway_id", 0))
    forced = str(data.get("winners", "")).strip()
    conn = get_db()
    cur = conn.cursor()
    cur.execute("UPDATE giveaways SET forced_winner=? WHERE id=?", (forced, gw_id))
    conn.commit()
    conn.close()
    return jsonify({"ok": True})


@app.route("/api/newyear/anon_post", methods=["POST", "OPTIONS"])
def api_anon_post():
    if request.method == "OPTIONS":
        return ("", 204)
    user = get_request_user()
    if not user:
        return jsonify({"error": "Unauthorized"}), 401
    data = request.get_json(force=True)
    message_text = str(data.get("message", "")).strip()
    image_b64 = data.get("image_b64", "")
    if not message_text:
        return jsonify({"error": "Message is required"}), 400

    uid = int(user["id"])
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT balance FROM user_balances WHERE user_id=?", (uid,))
    row = cur.fetchone()
    bal = float(row["balance"]) if row else 0.0
    if bal < ANON_POST_FEE:
        conn.close()
        return jsonify({"error": f"Need {ANON_POST_FEE} Grams to post anonymously"}), 400

    cur.execute("UPDATE user_balances SET balance = balance - ? WHERE user_id=?", (ANON_POST_FEE, uid))
    cur.execute(
        "INSERT INTO anon_posts (user_id, image_b64, message_text, status, created_at) "
        "VALUES (?, ?, ?, 'queued', ?)",
        (uid, image_b64[:400000] if image_b64 else "", message_text, datetime.now().isoformat()),
    )
    conn.commit()
    cur.execute("SELECT balance FROM user_balances WHERE user_id=?", (uid,))
    new_bal = cur.fetchone()["balance"]
    conn.close()
    return jsonify({"ok": True, "balance": round(float(new_bal), 4)})


def run():
    port = int(os.environ.get("PORT", 8082))
    app.run(host="0.0.0.0", port=port, debug=False, use_reloader=False)


def keep_alive():
    t = Thread(target=run, daemon=True)
    t.start()
