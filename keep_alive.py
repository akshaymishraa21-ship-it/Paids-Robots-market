import io
import os
import json
import sqlite3
import hashlib
import hmac
import urllib.parse
from datetime import datetime, timedelta
from threading import Thread
from PIL import Image
from flask import Flask, request, jsonify, send_from_directory
from banner_gen import generate_giveaway_banner

app = Flask(__name__, static_folder=".")
DB_PATH = "market_stats.db"
BOT_TOKEN = os.environ.get("BOT_TOKEN", "")
OWNER_ID = int(os.environ.get("OWNER_ID", os.environ.get("BOT_OWNER_ID", "6146191046")))
OWNER_USERNAME = os.environ.get("OWNER_USERNAME", "disturbor").lower()
WALLET_ADDRESS = os.environ.get("WALLET_ADDRESS", "Disturborme.ton")
TON_DEPOSIT_ADDRESS = os.environ.get("TON_DEPOSIT_ADDRESS", "")
ANON_POST_FEE = float(os.environ.get("ANON_POST_FEE", "22"))


def get_db():
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def verify_init_data(init_data: str):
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
    if not BOT_TOKEN:
        return {"id": OWNER_ID, "username": OWNER_USERNAME, "first_name": "Preview"}
    return None


def is_owner_user(user: dict) -> bool:
    uid = int(user.get("id", 0))
    uname = (user.get("username") or "").lower()
    return uid == OWNER_ID or uname == OWNER_USERNAME


def get_bot_enabled(cur) -> bool:
    cur.execute("CREATE TABLE IF NOT EXISTS bot_settings (key TEXT PRIMARY KEY, value TEXT)")
    cur.execute("SELECT value FROM bot_settings WHERE key='bot_enabled'")
    row = cur.fetchone()
    return True if not row else (str(row["value"]).lower() != "false")


def record_audit(event_type, actor_id, actor_username, chat_id, chat_title, amount, details):
    conn = get_db()
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO audit_history (event_type, actor_id, actor_username, chat_id, chat_title, amount, details, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (event_type, actor_id, actor_username, chat_id, chat_title, amount, details, datetime.now().isoformat()),
    )
    conn.commit()
    conn.close()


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


@app.route("/tonconnect-manifest.json")
def tonconnect_manifest():
    resp = send_from_directory(".", "tonconnect-manifest.json", mimetype="application/json")
    resp.headers["Access-Control-Allow-Origin"] = "*"
    return resp


@app.route("/icon-180.png")
def tonconnect_icon():
    raw = generate_giveaway_banner("PM", "@Paidsmarkets")
    img = Image.open(io.BytesIO(raw)).convert("RGBA")
    crop = img.crop((850, 150, 1160, 460)).resize((180, 180))
    buf = io.BytesIO()
    crop.save(buf, format="PNG")
    resp = app.response_class(buf.getvalue(), mimetype="image/png")
    resp.headers["Access-Control-Allow-Origin"] = "*"
    return resp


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
    try:
        cur.execute("ALTER TABLE user_balances ADD COLUMN lang TEXT DEFAULT 'en'")
    except sqlite3.OperationalError:
        pass
    cur.execute(
        "INSERT INTO user_balances (user_id, username, balance, lang) VALUES (?, ?, 0.0, 'en') "
        "ON CONFLICT(user_id) DO UPDATE SET username=excluded.username",
        (uid, uname),
    )
    conn.commit()
    cur.execute("SELECT balance, COALESCE(lang, 'en') AS lang FROM user_balances WHERE user_id=?", (uid,))
    row = cur.fetchone()
    bal = float(row["balance"]) if row else 0.0
    lang = row["lang"] if row and row["lang"] in ("en", "ru", "uk") else "en"
    bot_enabled = get_bot_enabled(cur)
    cur.execute("SELECT chat_id, title, username FROM connected_groups")
    groups = [dict(r) for r in cur.fetchall()]
    conn.close()
    return jsonify({
        "user": user,
        "balance": round(bal, 4),
        "lang": lang,
        "bot_enabled": bot_enabled,
        "wallet_address": WALLET_ADDRESS,
        "ton_deposit_address": TON_DEPOSIT_ADDRESS,
        "is_owner": is_owner_user(user),
        "groups": groups,
        "anon_post_fee": ANON_POST_FEE,
    })


@app.route("/api/lang", methods=["POST", "OPTIONS"])
def api_lang():
    if request.method == "OPTIONS":
        return ("", 204)
    user = get_request_user()
    if not user:
        return jsonify({"error": "Unauthorized"}), 401
    data = request.get_json(force=True)
    lang = str(data.get("lang", "en")).lower()
    if lang not in ("en", "ru", "uk"):
        return jsonify({"error": "Unsupported language"}), 400
    uid = int(user["id"])
    uname = user.get("username") or user.get("first_name") or str(uid)
    conn = get_db()
    cur = conn.cursor()
    try:
        cur.execute("ALTER TABLE user_balances ADD COLUMN lang TEXT DEFAULT 'en'")
    except sqlite3.OperationalError:
        pass
    cur.execute(
        "INSERT INTO user_balances (user_id, username, balance, lang) VALUES (?, ?, 0.0, ?) "
        "ON CONFLICT(user_id) DO UPDATE SET lang=excluded.lang",
        (uid, uname, lang),
    )
    conn.commit()
    conn.close()
    return jsonify({"ok": True, "lang": lang})


@app.route("/api/owner/bot_power", methods=["POST", "OPTIONS"])
def api_owner_bot_power():
    if request.method == "OPTIONS":
        return ("", 204)
    user = get_request_user()
    if not user or not is_owner_user(user):
        return jsonify({"error": "Forbidden"}), 403
    data = request.get_json(force=True)
    enabled = bool(data.get("enabled", True))
    conn = get_db()
    cur = conn.cursor()
    cur.execute("CREATE TABLE IF NOT EXISTS bot_settings (key TEXT PRIMARY KEY, value TEXT)")
    cur.execute(
        "INSERT INTO bot_settings (key, value) VALUES ('bot_enabled', ?) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        ("true" if enabled else "false",),
    )
    conn.commit()
    conn.close()
    record_audit("power", int(user["id"]), user.get("username") or "disturbor", 0, "OwnerPanel", 0.0, f"Bot turned {'ON' if enabled else 'OFF'}")
    return jsonify({"ok": True, "bot_enabled": enabled})


@app.route("/api/history", methods=["GET"])
def api_history():
    user = get_request_user()
    if not user or not is_owner_user(user):
        return jsonify({"error": "Forbidden"}), 403
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT id, event_type, actor_username, chat_id, chat_title, amount, details, created_at FROM audit_history ORDER BY id DESC LIMIT 100")
    rows = [dict(r) for r in cur.fetchall()]
    bot_enabled = get_bot_enabled(cur)
    conn.close()
    return jsonify({"history": rows, "bot_enabled": bot_enabled})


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
    record_audit("deposit", uid, uname, 0, "MiniApp", amount, f"TON deposit to {WALLET_ADDRESS}")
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
    record_audit("payout", uid, uname, 0, "Market", cost, f"{item_type}: {recipient} ({detail})")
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
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT id, owner_username, category, title, nft_url, image_url, price_gram, for_sale FROM nft_listings WHERE owner_id=? ORDER BY id DESC", (int(user["id"]),))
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
    seller_username = str(data.get("seller_username") or user.get("username") or "").lstrip("@").strip()
    for_sale = 1 if price > 0 else 0
    conn = get_db()
    cur = conn.cursor()
    cur.execute(
        "UPDATE nft_listings SET price_gram=?, for_sale=?, owner_username=? WHERE id=? AND owner_id=?",
        (price, for_sale, seller_username, item_id, int(user["id"])),
    )
    conn.commit()
    conn.close()
    return jsonify({"ok": True})


@app.route("/api/giveaway/create", methods=["POST", "OPTIONS"])
def api_giveaway_create():
    if request.method == "OPTIONS":
        return ("", 204)
    user = get_request_user()
    if not user:
        return jsonify({"error": "Unauthorized"}), 401
    data = request.get_json(force=True)
    title = str(data.get("title", "")).strip()
    prize = str(data.get("prize", "")).strip()
    target_chats = data.get("target_chats") or []
    if not title or not prize or not target_chats:
        return jsonify({"error": "Title, Prize, and target group are required"}), 400
    winners = max(1, int(data.get("winners", 1)))
    duration_hours = max(1, int(data.get("duration_hours", 24)))
    button_text = str(data.get("button_text", "Participate")).strip() or "Participate"
    join_groups = data.get("join_groups") or []
    image_b64 = data.get("image_b64")
    host_handle = str(data.get("host_handle") or f"@{user.get('username') or 'Paidsmarkets'}")
    end_time = (datetime.now() + timedelta(hours=duration_hours)).isoformat()
    created_at = datetime.now().isoformat()
    sponsor_str = ", ".join(join_groups) if join_groups else "none"

    conn = get_db()
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO giveaways (photo_id, description, end_time, max_participants, max_winners, "
        "button_text, status, message_data, sponsor_channel, created_at, host_handle, prize_short, pending_publish) "
        "VALUES (?, ?, ?, 99999, ?, ?, 'pending', ?, ?, ?, ?, ?, 1)",
        (
            image_b64[:400000] if image_b64 else "",
            f"{title}\nPrize: {prize}",
            end_time,
            winners,
            button_text,
            json.dumps({"targets": target_chats}),
            sponsor_str,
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
    if not user or not is_owner_user(user):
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
