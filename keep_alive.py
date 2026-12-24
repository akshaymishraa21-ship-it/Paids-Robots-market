import time
import re
import threading
import base64
import html
import json
import os
import random
from datetime import datetime, timedelta
from concurrent.futures import ThreadPoolExecutor, as_completed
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
    add_ticket,
    atomic_adjust_gram_balance,
    calc_spin_cost,
    clear_all_demo_stars,
    get_gram_balance,
    get_tickets,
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
        with open(index_path, "r", encoding="utf-8") as f:
            html_body = f.read()
        resp = Response(html_body, mimetype="text/html; charset=utf-8")
        resp.headers["Content-Disposition"] = "inline"
        resp.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
        return resp
    return Response("I am alive!", mimetype="text/plain; charset=utf-8")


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



EMBEDDED_ICON_PNG_B64 = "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"


@app.route("/static/icon.png")
def serve_embedded_icon_png():
    raw = base64.b64decode(EMBEDDED_ICON_PNG_B64)
    resp = Response(raw, mimetype="image/png")
    resp.headers["Cache-Control"] = "public, max-age=604800, immutable"
    return resp


@app.route("/tonconnect-manifest.json")
def tonconnect_manifest():
    base_url = (APP_URL or request.url_root).rstrip("/")
    if base_url.startswith("http://") and "localhost" not in base_url and "127.0.0.1" not in base_url:
        base_url = "https://" + base_url[len("http://"):]
    icon_file = "/static/icon.png"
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
    resp.headers["Cache-Control"] = "public, max-age=604800, immutable"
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
        "SELECT gram_balance, rain_stars, demo_rain_stars, tickets, wallet_address FROM user_wallets WHERE user_id=?",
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
            "tickets": int(row["tickets"] or 0) if row and "tickets" in row.keys() else 0,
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




def _ton_addr_to_raw(addr: str) -> str:
    """Normalizes friendly UQ.../EQ... or raw 0:... TON address to lowercase raw 'wc:hex'."""
    a = (addr or "").strip()
    if not a:
        return ""
    if ":" in a and len(a.split(":")[1]) == 64:
        return a.lower()
    try:
        padded = a.replace("-", "+").replace("_", "/")
        padded += "=" * ((4 - len(padded) % 4) % 4)
        raw = base64.b64decode(padded)
        if len(raw) >= 34:
            wc = raw[1]
            if wc > 127:
                wc -= 256
            return f"{wc}:{raw[2:34].hex()}".lower()
    except Exception:
        pass
    return a.lower()


@app.route("/api/topup/auto-verify", methods=["POST"])
def api_topup_auto_verify():
    """Auto-detects confirmed incoming TON or Gram Jetton transfer on-chain (no manual tx hash needed)."""
    import time
    user = _get_auth_user()
    if not user:
        return jsonify({"ok": False, "error": "Unauthorized"}), 401
    uid = int(user["id"])
    uname = user.get("username") or user.get("first_name") or str(uid)
    data = request.get_json(silent=True) or {}
    sender_wallet_raw = _ton_addr_to_raw(data.get("sender_raw") or data.get("sender_wallet") or "")
    try:
        expected_amount = float(data.get("amount", 0) or 0)
    except (TypeError, ValueError):
        expected_amount = 0.0

    deposit_addr = _resolve_ton_address(DEPOSIT_ADDRESS)
    deposit_raw = _ton_addr_to_raw(deposit_addr)
    if not deposit_addr:
        return jsonify({"ok": False, "error": "Deposit address not configured"}), 500

    print(f"[AUTO_TOPUP] uid={uid} expected={expected_amount} sender_raw={sender_wallet_raw} deposit_raw={deposit_raw}", flush=True)

    matched_tx = None
    received_ton = 0.0
    credited_override_gram = None
    now_ts = int(time.time())

    for attempt in range(4):
        try:
            # 1) Check TonAPI account events (covers BOTH native TON transfers AND Gram Jetton transfers!)
            ev_r = requests.get(
                f"https://tonapi.io/v2/accounts/{deposit_addr}/events",
                params={"limit": 15},
                timeout=6,
            )
            if ev_r.ok:
                events = ev_r.json().get("events") or []
                for ev in events:
                    ev_id = (ev.get("event_id") or "").strip()
                    ts = int(ev.get("timestamp") or 0)
                    if not ev_id or (now_ts - ts) > 3600:
                        continue
                    for act in (ev.get("actions") or []):
                        atype = act.get("type") or ""
                        if atype == "TonTransfer":
                            tt = act.get("TonTransfer") or {}
                            rec_r = _ton_addr_to_raw((tt.get("recipient") or {}).get("address") or "")
                            snd_r = _ton_addr_to_raw((tt.get("sender") or {}).get("address") or "")
                            amt_ton = round(int(tt.get("amount") or 0) / 1e9, 6)
                            if amt_ton <= 0 or (deposit_raw and rec_r and rec_r != deposit_raw):
                                continue
                            s_match = bool(sender_wallet_raw and snd_r and snd_r == sender_wallet_raw)
                            a_match = expected_amount > 0 and abs(amt_ton - expected_amount) <= max(0.01, expected_amount * 0.05)
                            if s_match or a_match:
                                conn, cursor = get_db()
                                cursor.execute("SELECT 1 FROM processed_txs WHERE tx_hash=?", (ev_id,))
                                already = cursor.fetchone()
                                conn.close()
                                if not already:
                                    matched_tx = ev_id
                                    received_ton = amt_ton
                                    break
                        elif atype == "JettonTransfer":
                            jt = act.get("JettonTransfer") or {}
                            jetton_info = jt.get("jetton") or {}
                            symbol = str(jetton_info.get("symbol") or "").upper()
                            decimals = int(jetton_info.get("decimals") or 9)
                            rec_r = _ton_addr_to_raw((jt.get("recipient") or {}).get("address") or "")
                            snd_r = _ton_addr_to_raw((jt.get("sender") or {}).get("address") or "")
                            amt_tok = round(int(jt.get("amount") or 0) / (10 ** decimals), 4)
                            if amt_tok <= 0 or (deposit_raw and rec_r and rec_r != deposit_raw):
                                continue
                            s_match = bool(sender_wallet_raw and snd_r and snd_r == sender_wallet_raw)
                            a_match = expected_amount > 0 and abs(amt_tok - expected_amount) <= max(0.05, expected_amount * 0.05)
                            if (s_match or a_match) and ("GRAM" in symbol or not symbol):
                                conn, cursor = get_db()
                                cursor.execute("SELECT 1 FROM processed_txs WHERE tx_hash=?", (ev_id,))
                                already = cursor.fetchone()
                                conn.close()
                                if not already:
                                    matched_tx = ev_id
                                    received_ton = 0.0
                                    credited_override_gram = amt_tok
                                    break
                    if matched_tx:
                        break
            if matched_tx:
                break

            # 2) Fallback: check raw blockchain transactions
            r = requests.get(
                f"https://tonapi.io/v2/blockchain/accounts/{deposit_addr}/transactions",
                params={"limit": 15},
                timeout=6,
            )
            if r.ok:
                for tx in (r.json().get("transactions") or []):
                    tx_hash = (tx.get("hash") or "").strip()
                    utime = int(tx.get("utime") or 0)
                    if not tx_hash or (now_ts - utime) > 3600:
                        continue
                    in_msg = tx.get("in_msg") or {}
                    val_nano = int(in_msg.get("value") or 0)
                    if val_nano <= 0:
                        continue
                    src_r = _ton_addr_to_raw((in_msg.get("source") or {}).get("address") or "")
                    amt_ton = round(val_nano / 1e9, 6)
                    s_match = bool(sender_wallet_raw and src_r and src_r == sender_wallet_raw)
                    a_match = expected_amount > 0 and abs(amt_ton - expected_amount) <= max(0.01, expected_amount * 0.05)
                    if not (s_match or a_match):
                        continue
                    conn, cursor = get_db()
                    cursor.execute("SELECT 1 FROM processed_txs WHERE tx_hash=?", (tx_hash,))
                    already = cursor.fetchone()
                    conn.close()
                    if not already:
                        matched_tx = tx_hash
                        received_ton = amt_ton
                        break
            if matched_tx:
                break
        except Exception as exc:
            print(f"[AUTO_TOPUP] poll error: {exc}", flush=True)
        if attempt < 3:
            time.sleep(2.5)

    if not matched_tx:
        print(f"[AUTO_TOPUP] pending uid={uid}", flush=True)
        return jsonify({"ok": False, "pending": True, "error": "Payment still confirming on-chain — checking again automatically..."}), 202

    if credited_override_gram is not None:
        gram_amount = round(float(credited_override_gram), 4)
    else:
        prices = get_live_prices()
        gram_amount = received_ton
        try:
            ton_usd = float(prices.get("ton_usd") or prices.get("gram_usd") or 1.0)
            gram_usd = float(prices.get("gram_usd") or ton_usd or 1.0)
            if gram_usd > 0 and ton_usd > 0:
                gram_amount = round(received_ton * (ton_usd / gram_usd), 4)
        except Exception:
            gram_amount = round(received_ton, 4)

    with _db_lock:
        conn, cursor = get_db()
        cursor.execute("SELECT 1 FROM processed_txs WHERE tx_hash=?", (matched_tx,))
        if cursor.fetchone():
            conn.close()
            return jsonify({"ok": False, "error": "Transaction already credited"}), 400
        cursor.execute(
            "INSERT INTO processed_txs (tx_hash, user_id, sender_wallet, recipient, amount_ton, amount_gram, verified_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (matched_tx, uid, sender_wallet_raw, DEPOSIT_ADDRESS, received_ton, gram_amount, datetime.utcnow().isoformat()),
        )
        conn.commit()
        conn.close()

    ok, new_bal = atomic_adjust_gram_balance(uid, uname, gram_amount)
    log_history(uid, uname, "deposited", "Auto-verified Gram topup", f"+{gram_amount}")
    _log_to_paidhat(f"💰 <b>Auto Topup / Deposit</b>\nUser: @{uname.lstrip('@')}\nAmount: <b>+{gram_amount}</b>")
    print(f"[AUTO_TOPUP] CREDITED uid={uid} +{gram_amount} -> bal={new_bal}", flush=True)
    return jsonify({"ok": True, "tx_hash": matched_tx, "credited_gram": gram_amount, "gram_balance": round(new_bal, 4)})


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
                "inline_keyboard": [
                    [{"text": "🔍 Check (Ask User)", "callback_data": f"wd_check_{req_id}"}],
                    [
                        {"text": "✅ Accept (Paid)", "callback_data": f"wd_confirm_{req_id}"},
                        {"text": "❌ Reject", "callback_data": f"wd_reject_{req_id}"},
                    ],
                ]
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


# Fast in-memory cache & keep-alive HTTP session for /api/validate-user
_USER_CHECK_CACHE = {}
_USER_CHECK_CACHE_LOCK = threading.Lock()
_USER_CHECK_TTL_VALID = 180.0
_USER_CHECK_TTL_INVALID = 45.0
_TG_FAST_SESSION = requests.Session()


def _check_tme_public_user(username: str):
    """Fast check via t.me/<username>: blocks ONLY confirmed channels, groups, or bots."""
    try:
        r = _TG_FAST_SESSION.get(
            f"https://t.me/{username}",
            timeout=2.2,
            headers={"User-Agent": "Mozilla/5.0"},
        )
        if r.status_code != 200:
            return None
        html = r.text
        # Never falsely reject a real user if Telegram returns a generic/rate-limited page without tgme_page_title
        if 'tgme_page_title' not in html:
            return None
        extra_m = re.search(r'class="tgme_page_extra"[^>]*>(.*?)</div', html, re.S)
        extra_txt = (extra_m.group(1) if extra_m else "").lower()
        if any(k in extra_txt for k in ("subscriber", "member", "online", "monthly users")):
            return {"valid": False, "error": "That's a channel, group, or bot — not a user profile."}
        if 'class="tgme_action_button_new' in html and 'Start Bot' in html:
            return {"valid": False, "error": "Bots are not allowed. Enter a user profile."}
        return {"valid": True, "username": f"@{username}"}
    except Exception:
        return None


def _check_bot_api_getchat(username: str):
    if not BOT_TOKEN:
        return None
    try:
        r = _TG_FAST_SESSION.get(
            f"https://api.telegram.org/bot{BOT_TOKEN}/getChat",
            params={"chat_id": f"@{username}"},
            timeout=2.2,
        )
        data = r.json()
        if data.get("ok"):
            ctype = data["result"].get("type", "")
            if ctype != "private":
                return {"valid": False, "error": f"That's a {ctype}, not a user profile."}
            real_u = data["result"].get("username") or username
            return {"valid": True, "username": f"@{real_u}"}
        return None
    except Exception:
        return None


def _cache_user_check(key: str, payload: dict):
    ttl = _USER_CHECK_TTL_VALID if payload.get("valid") else _USER_CHECK_TTL_INVALID
    with _USER_CHECK_CACHE_LOCK:
        if len(_USER_CHECK_CACHE) > 2000:
            now = time.time()
            expired = [k for k, (exp, _) in _USER_CHECK_CACHE.items() if exp <= now]
            for k in expired[:500]:
                _USER_CHECK_CACHE.pop(k, None)
            if len(_USER_CHECK_CACHE) > 2000:
                _USER_CHECK_CACHE.clear()
        _USER_CHECK_CACHE[key] = (time.time() + ttl, payload)


@app.route("/api/validate-user", methods=["GET"])
def api_validate_user():
    """Fast validation that a @username is a real Telegram user profile (blocks groups, channels, bots)."""
    raw = (request.args.get("username") or "").strip().lstrip("@")
    if not raw or len(raw) < 3 or not re.match(r"^[A-Za-z0-9_]{3,32}$", raw):
        return jsonify({"ok": True, "valid": False, "error": "Enter a valid @username"})
    key = raw.lower()
    if key.endswith("bot"):
        return jsonify({"ok": True, "valid": False, "error": "Bots are not allowed. Enter a user profile."})

    # 1. Instant in-memory cache hit (<1ms)
    now = time.time()
    with _USER_CHECK_CACHE_LOCK:
        cached = _USER_CHECK_CACHE.get(key)
        if cached and cached[0] > now:
            return jsonify({"ok": True, **cached[1]})

    # 2. Single combined DB round-trip for known real users
    conn = None
    w_row = None
    try:
        conn, cursor = get_db()
        cursor.execute(
            "SELECT username FROM user_wallets WHERE LOWER(username)=? "
            "UNION ALL "
            "SELECT username FROM active_chat_users WHERE LOWER(username)=? "
            "LIMIT 1",
            (key, key),
        )
        w_row = cursor.fetchone()
    except Exception:
        pass
    finally:
        if conn:
            conn.close()
    if w_row:
        res = {"valid": True, "username": f"@{w_row['username']}"}
        _cache_user_check(key, res)
        return jsonify({"ok": True, **res})

    # 3. Parallel Telegram Bot API getChat + fast t.me/<username> check
    # Always honor a confirmed block (bot/channel/group), and never falsely reject real users.
    answers = []
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            futs = [pool.submit(_check_bot_api_getchat, raw), pool.submit(_check_tme_public_user, raw)]
            for fut in as_completed(futs):
                try:
                    ans = fut.result()
                    if ans is not None:
                        answers.append(ans)
                except Exception:
                    pass
    except Exception:
        pass

    for ans in answers:
        if ans.get("valid") is False:
            _cache_user_check(key, ans)
            return jsonify({"ok": True, **ans})

    for ans in answers:
        if ans.get("valid") is True:
            _cache_user_check(key, ans)
            return jsonify({"ok": True, **ans})

    # If neither source flagged it as a bot, channel, or group, allow valid Telegram usernames (5-32 chars)
    if 5 <= len(raw) <= 32:
        res = {"valid": True, "username": f"@{raw}"}
        return jsonify({"ok": True, **res})

    res = {"valid": False, "error": "Enter a valid Telegram @username (5–32 characters)."}
    return jsonify({"ok": True, **res})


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



# --- FRAGMENT GIFTS & MARKETAPP RENT (IN-APP PURCHASE / RENTAL FLOW) ---
@app.route("/api/fragment", methods=["GET"])
@app.route("/api/fragment/gifts", methods=["GET"])
def api_fragment_gifts():
    q = (request.args.get("q") or "").strip().lower()
    model_q = (request.args.get("model") or "").strip().lower()
    bg_q = (request.args.get("background") or "").strip().lower()
    sym_q = (request.args.get("symbol") or "").strip().lower()
    try:
        offset = max(0, int(request.args.get("offset", "0")))
    except ValueError:
        offset = 0
    try:
        limit = max(1, min(200, int(request.args.get("limit", "40"))))
    except ValueError:
        limit = 40
    conn, cursor = get_db()
    cursor.execute("SELECT * FROM fragment_gifts WHERE available=1 ORDER BY price_gram ASC, updated_at DESC LIMIT 1000")
    rows = [dict(r) for r in cursor.fetchall()]
    conn.close()
    out = []
    for r in rows:
        hay = f"{r.get('name','')} {r.get('collection','')} {r.get('external_id','')}".lower()
        if q and q not in hay:
            continue
        if model_q and model_q not in (r.get("model") or "").lower() and model_q not in (r.get("collection") or "").lower() and model_q not in (r.get("name") or "").lower():
            continue
        if bg_q and bg_q not in (r.get("background") or "").lower():
            continue
        if sym_q and sym_q not in (r.get("symbol") or "").lower():
            continue
        out.append(r)
    total = len(out)
    page_items = out[offset : offset + limit]
    return jsonify({"ok": True, "items": page_items, "total": total, "has_more": (offset + limit) < total})


@app.route("/api/nft-filters", methods=["GET"])
def api_nft_filters():
    """Returns dynamic Model / Gift Type / Backdrop filter counts plus separate models & backgrounds lists."""
    import re as _re
    counts = {}
    models_set = set()
    bgs_set = set()

    def _clean(val: str) -> str:
        c = (val or "").strip()
        if not c or c.lower() in ("unknown", "classic", "fragment gift", "paidsgame rent", "telegram gift", "marketapp rent"):
            return ""
        return c

    def _bump(label: str):
        c = _clean(label)
        if c:
            counts[c] = counts.get(c, 0) + 1

    conn, cursor = get_db()
    total_all = 0
    for tbl, cols in (
        ("storage_items", "SELECT title, collection_name, model_name, background_name FROM storage_items WHERE for_sale=1"),
        ("fragment_gifts", "SELECT name, collection, model, background FROM fragment_gifts WHERE available=1"),
        ("rent_nfts", "SELECT name, collection, model, background FROM rent_nfts WHERE available=1"),
    ):
        try:
            cursor.execute(cols)
            for r in cursor.fetchall():
                total_all += 1
                rd = dict(r)
                nm = rd.get("name") or rd.get("title") or ""
                base = _re.sub(r"\s*#\d+$", "", nm).strip()
                _bump(rd.get("collection") or rd.get("collection_name") or base)
                m_val = _clean(rd.get("model") or rd.get("model_name") or "")
                b_val = _clean(rd.get("background") or rd.get("background_name") or "")
                if m_val:
                    models_set.add(m_val)
                    _bump(m_val)
                if b_val:
                    bgs_set.add(b_val)
                    _bump(b_val)
        except Exception:
            pass
    conn.close()
    filters = [{"label": k, "count": v} for k, v in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0].lower()))[:80]]
    return jsonify({
        "ok": True,
        "total": total_all,
        "filters": filters,
        "models": sorted(models_set),
        "backgrounds": sorted(bgs_set),
    })


@app.route("/api/fragment/buy", methods=["POST"])
def api_fragment_buy():
    user = _get_auth_user()
    if not user:
        return jsonify({"ok": False, "error": "Unauthorized"}), 401
    uid = int(user["id"])
    uname = user.get("username") or user.get("first_name") or str(uid)
    data = request.get_json(silent=True) or {}
    ext_id = (data.get("external_id") or "").strip()
    recipient = (data.get("recipient") or uname).strip()[:120]
    item = None
    if ext_id:
        conn, cursor = get_db()
        cursor.execute("SELECT * FROM fragment_gifts WHERE external_id=? AND available=1", (ext_id,))
        row = cursor.fetchone()
        conn.close()
        if row:
            item = dict(row)
    if not item:
        title_in = (data.get("title") or "").strip()[:100]
        try:
            price_in = float(data.get("price_gram") or 0)
        except (TypeError, ValueError):
            price_in = 0.0
        if title_in and price_in > 0:
            item = {
                "name": title_in,
                "price_gram": price_in,
                "price_ton": float(data.get("price_ton") or 0),
                "source_url": str(data.get("url") or "https://fragment.com/gifts")[:300],
            }
            ext_id = ext_id or "direct"
    if not item:
        return jsonify({"ok": False, "error": "Fragment gift no longer available"}), 404
    price_gram = round(float(item["price_gram"] or 0), 4)
    if price_gram <= 0:
        return jsonify({"ok": False, "error": "Invalid price"}), 400
    ok, new_bal = atomic_adjust_gram_balance(uid, uname, -price_gram)
    if not ok:
        return jsonify({"ok": False, "error": f"Insufficient balance. Need {price_gram:.4f} gram, have {new_bal:.4f} gram."}), 400

    conn, cursor = get_db()
    cursor.execute(
        "INSERT INTO market_orders (user_id, username, category, item_title, quantity, unit_price_gram, total_gram, recipient, delivery_details, status, created_at) "
        "VALUES (?, ?, 'fragment_gift', ?, 1, ?, ?, ?, ?, 'pending', ?)",
        (uid, uname, item["name"], price_gram, price_gram, recipient, f"external_id={ext_id}", datetime.utcnow().isoformat()),
    )
    order_id = cursor.lastrowid
    conn.commit()
    conn.close()

    log_history(uid, uname, "bought Fragment gift", item["name"], f"{price_gram:.4f} gram")
    _log_to_paidhat(
        f"🧩 <b>Fragment Gift Order (#{order_id})</b>\n"
        f"User: @{uname.lstrip('@')}\nGift: <b>{item['name']}</b>\n"
        f"Amount: <b>{price_gram:.4f} gram</b> ({float(item['price_ton']):.2f} TON)"
    )
    if BOT_TOKEN:
        try:
            markup = json.dumps({
                "inline_keyboard": [[
                    {"text": "✅ Mark Sent", "callback_data": f"ord_done_{order_id}"},
                    {"text": "❌ Refund", "callback_data": f"ord_refund_{order_id}"},
                ]]
            })
            requests.post(
                f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage",
                data={
                    "chat_id": OWNER_ID,
                    "text": (
                        f"🧩 <b>Fragment Gift Order #{order_id}</b>\n"
                        f"User: @{uname.lstrip('@')} (<code>{uid}</code>)\n"
                        f"Gift: <b>{item['name']}</b>\n"
                        f"Recipient: {recipient}\n"
                        f"Paid: <b>{price_gram:.4f} gram</b> ({float(item['price_ton']):.2f} TON)\n"
                        f"Link: {item['source_url']}"
                    ),
                    "parse_mode": "HTML",
                    "reply_markup": markup,
                },
                timeout=6,
            )
        except Exception:
            pass
    return jsonify({"ok": True, "order_id": order_id, "status": "pending", "new_balance": round(new_bal, 4), "gram_balance": round(new_bal, 4)})


@app.route("/api/spin/play", methods=["POST"])
def api_spin_play():
    user = _get_auth_user()
    data = request.get_json(silent=True) or {}
    if not user:
        fallback_uid = data.get("user_id")
        if fallback_uid and not REQUIRE_INIT_DATA:
            user = {"id": int(fallback_uid), "username": data.get("username", ""), "first_name": ""}
        else:
            return jsonify({"ok": False, "error": "Unauthorized"}), 401
    uid = int(user["id"])
    uname = user.get("username") or user.get("first_name") or str(uid)
    title = str(data.get("title") or "NFT Gift")[:100]
    try:
        nft_price = float(data.get("price_gram", 0))
        chance_pct = float(data.get("chance_pct", 0))
    except (TypeError, ValueError):
        return jsonify({"ok": False, "error": "Invalid spin parameters"}), 400
    if nft_price <= 0:
        return jsonify({"ok": False, "error": "Invalid NFT price"}), 400
    if chance_pct < 0.1 or chance_pct > 90:
        return jsonify({"ok": False, "error": "Chance must be between 0.1% and 90%."}), 400

    cost = calc_spin_cost(nft_price, chance_pct)
    ok, new_bal = atomic_adjust_gram_balance(uid, uname, -cost)
    if not ok:
        return jsonify({"ok": False, "error": f"Insufficient balance ({new_bal:g} available, need {cost:g})."}), 400

    won = random.uniform(0, 100) <= chance_pct
    if won:
        conn, cursor = get_db()
        cursor.execute(
            "INSERT INTO market_orders (user_id, username, category, item_title, quantity, unit_price_gram, total_gram, recipient, delivery_details, status, created_at) "
            "VALUES (?, ?, 'spin_win', ?, 1, ?, ?, ?, ?, 'pending', ?)",
            (uid, uname, title, cost, cost, uname, f"chance={chance_pct:.1f}%", datetime.utcnow().isoformat()),
        )
        order_id = cursor.lastrowid
        conn.commit()
        conn.close()
        log_history(uid, uname, "SPIN_WIN", f"Won {title} ({chance_pct:.1f}%)", f"-{cost:g}")
        _log_to_paidhat(f"🎉 <b>Spin WIN (#{order_id})!</b>\nUser: @{uname.lstrip('@')}\nPrize: <b>{title}</b> ({chance_pct:.1f}%)\nPaid: <b>{cost:g}</b>")
        if BOT_TOKEN:
            try:
                win_markup = json.dumps({
                    "inline_keyboard": [[
                        {"text": "✅ Mark Sent", "callback_data": f"ord_done_{order_id}"},
                        {"text": "❌ Refund", "callback_data": f"ord_refund_{order_id}"},
                    ]]
                })
                requests.post(
                    f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage",
                    data={
                        "chat_id": OWNER_ID,
                        "text": f"🎉 <b>Spin WIN Order #{order_id}</b>\nUser: @{uname.lstrip('@')} (<code>{uid}</code>)\nPrize: <b>{title}</b>\nChance: {chance_pct:.1f}% | Cost: {cost:g}",
                        "parse_mode": "HTML",
                        "reply_markup": win_markup,
                    },
                    timeout=5,
                )
            except Exception:
                pass
        return jsonify({
            "ok": True,
            "won": True,
            "message": f"🎉 You won {title}! It will arrive in your account soon.",
            "new_balance": round(new_bal, 4),
            "gram_balance": round(new_bal, 4),
            "tickets": get_tickets(uid),
        })
    else:
        tickets = add_ticket(uid, uname, 1)
        log_history(uid, uname, "SPIN_LOSE", f"{title} (+1 Ticket)", f"-{cost:g}")
        return jsonify({
            "ok": True,
            "won": False,
            "message": "Better luck next time! You received 1 Paidsgame Ticket.",
            "new_balance": round(new_bal, 4),
            "gram_balance": round(new_bal, 4),
            "tickets": tickets,
            "ticket_emoji_id": "5406595657878220722",
        })


def _calc_rent_service_fee(base_gram: float) -> float:
    b = max(0.0, float(base_gram or 0))
    if b <= 0.15:
        return 0.12
    if b <= 0.35:
        return 0.20
    if b <= 0.75:
        return 0.30
    return round(max(0.30, b * 0.40), 2)


def _fallback_gift_image(name: str, collection: str = "") -> str:
    import re as _re
    s = str(name or "")
    m = _re.search(r"([A-Za-z][A-Za-z0-9' -]+?)\s*(?:#|-)\s*(\d+)", s)
    if m:
        slug = _re.sub(r"[^a-z0-9]", "", m.group(1).lower())
        if slug:
            return f"https://nft.fragment.com/gift/{slug}-{m.group(2)}.medium.jpg"
    nm = _re.search(r"(\d+)", s)
    if collection and nm:
        slug = _re.sub(r"[^a-z0-9]", "", str(collection).lower())
        if slug and slug not in ("paidsgamerent", "marketapprent", "telegramgift", "fragmentgift"):
            return f"https://nft.fragment.com/gift/{slug}-{nm.group(1)}.medium.jpg"
    return ""


@app.route("/api/rent", methods=["GET"])
@app.route("/api/rent/listings", methods=["GET"])
def api_rent_listings():
    q = (request.args.get("q") or "").strip().lower()
    conn, cursor = get_db()
    cursor.execute("SELECT * FROM rent_nfts WHERE available=1 ORDER BY updated_at DESC LIMIT 1000")
    rows = [dict(r) for r in cursor.fetchall()]
    conn.close()
    for r in rows:
        if not (r.get("image_url") or "").startswith("http"):
            fb = _fallback_gift_image(r.get("name") or "", r.get("collection") or "")
            if fb:
                r["image_url"] = fb
        base_g = float(r.get("price_per_day_gram") or r.get("price_gram") or 0)
        fee_g = _calc_rent_service_fee(base_g)
        r["base_price_per_day_gram"] = round(base_g, 4)
        r["service_fee_gram"] = fee_g
        r["display_price_per_day_gram"] = round(base_g + fee_g, 4)
    if q:
        rows = [r for r in rows if q in (r.get("name") or "").lower() or q in (r.get("collection") or "").lower()]
    return jsonify({"ok": True, "items": rows, "fee_mode": "tiered", "service_fee_gram": 0.12})


@app.route("/api/rent/order", methods=["POST"])
def api_rent_order():
    user = _get_auth_user()
    if not user:
        return jsonify({"ok": False, "error": "Unauthorized"}), 401
    uid = int(user["id"])
    uname = user.get("username") or user.get("first_name") or str(uid)
    data = request.get_json(silent=True) or {}
    ext_id = (data.get("external_id") or "").strip()
    try:
        days = max(1, min(90, int(data.get("days", 1))))
    except (TypeError, ValueError):
        return jsonify({"ok": False, "error": "Invalid duration"}), 400
    conn, cursor = get_db()
    cursor.execute("SELECT * FROM rent_nfts WHERE external_id=? AND available=1", (ext_id,))
    item = cursor.fetchone()
    conn.close()
    if not item:
        return jsonify({"ok": False, "error": "Rental NFT no longer available"}), 404
    if days < int(item["min_days"] or 1) or days > int(item["max_days"] or 90):
        return jsonify({"ok": False, "error": f"Choose {item['min_days']} to {item['max_days']} days"}), 400
    ppd_gram = float(item["price_per_day_gram"] or 0)
    base_gram = round(ppd_gram * days, 4)
    service_fee_gram = _calc_rent_service_fee(base_gram)
    total_gram = round(base_gram + service_fee_gram, 4)
    ok, new_bal = atomic_adjust_gram_balance(uid, uname, -total_gram)
    if not ok:
        return jsonify({"ok": False, "error": f"Insufficient balance. Need {total_gram:.4f} gram, have {new_bal:.4f} gram."}), 400

    conn, cursor = get_db()
    cursor.execute(
        "INSERT INTO market_orders (user_id, username, category, item_title, quantity, unit_price_gram, total_gram, recipient, delivery_details, status, created_at) "
        "VALUES (?, ?, 'rent_nft', ?, ?, ?, ?, ?, ?, 'processing', ?)",
        (uid, uname, f"{item['name']} ({days}d rent)", days, ppd_gram, total_gram, uname, f"external_id={ext_id}", datetime.utcnow().isoformat()),
    )
    order_id = cursor.lastrowid
    conn.commit()
    conn.close()

    log_history(uid, uname, f"rented NFT ({days}d)", item["name"], f"{total_gram:.4f} gram")
    _log_to_paidhat(
        f"⏳ <b>NFT Rent Order (#{order_id})</b>\n"
        f"User: @{uname.lstrip('@')}\nNFT: <b>{item['name']}</b>\n"
        f"Duration: <b>{days} day(s)</b>\nTotal: <b>{total_gram:.4f} gram</b>"
    )
    if BOT_TOKEN:
        try:
            markup = json.dumps({
                "inline_keyboard": [[
                    {"text": "✅ Mark Completed", "callback_data": f"ord_done_{order_id}"},
                    {"text": "❌ Failed (Refund)", "callback_data": f"ord_refund_{order_id}"},
                ]]
            })
            requests.post(
                f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage",
                data={
                    "chat_id": OWNER_ID,
                    "text": (
                        f"⏳ <b>NFT Rent Order #{order_id}</b>\n"
                        f"User: @{uname.lstrip('@')} (<code>{uid}</code>)\n"
                        f"NFT: <b>{item['name']}</b>\n"
                        f"Duration: <b>{days} day(s)</b>\n"
                        f"Paid: <b>{total_gram:.4f} gram</b>\n"
                        f"Link: {item['source_url']}"
                    ),
                    "parse_mode": "HTML",
                    "reply_markup": markup,
                },
                timeout=6,
            )
        except Exception:
            pass
    return jsonify({"ok": True, "order_id": order_id, "status": "processing", "gram_balance": round(new_bal, 4)})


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
    cursor.execute("SELECT * FROM activity_history WHERE user_id=? ORDER BY id DESC LIMIT 200", (target_uid,))
    rows = cursor.fetchall()
    cursor.execute("SELECT tx_hash, sender_wallet, amount_ton, amount_gram, verified_at FROM processed_txs WHERE user_id=? ORDER BY verified_at DESC LIMIT 50", (target_uid,))
    tx_rows = cursor.fetchall()
    cursor.execute("SELECT username, wallet_address, gram_balance, tickets FROM user_wallets WHERE user_id=?", (target_uid,))
    w_row = cursor.fetchone()
    conn.close()
    return jsonify({
        "ok": True,
        "user_id": target_uid,
        "profile": {
            "username": (w_row["username"] if w_row else "") or str(target_uid),
            "connected_wallet": (w_row["wallet_address"] if w_row else "") or "",
            "gram_balance": round(float(w_row["gram_balance"] or 0), 4) if w_row else 0.0,
            "tickets": int(w_row["tickets"] or 0) if w_row else 0,
        },
        "deposits": [
            {
                "tx_hash": t["tx_hash"],
                "sender_wallet": t["sender_wallet"] or "unknown",
                "amount_ton": float(t["amount_ton"] or 0),
                "amount_gram": float(t["amount_gram"] or 0),
                "verified_at": str(t["verified_at"] or "")[:19].replace("T", " "),
            }
            for t in tx_rows
        ],
        "items": [
            {
                "id": r["id"],
                "username": r["username"] or str(target_uid),
                "action": r["action"],
                "details": r["details"],
                "amount_label": r["amount_label"],
                "created_at": str(r["created_at"] or "")[:19].replace("T", " "),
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
    seller_uname = item["username"] or str(seller_id)
    log_history(uid, uname, "bought NFT", item["title"], f"-{price:.2f}")
    log_history(seller_id, seller_uname, "sold NFT", f"{item['title']} -> @{uname.lstrip('@') or uid}", f"+{price:.2f}")
    _log_to_paidhat(f"🎁 <b>NFT Sold</b>\nBuyer: @{uname.lstrip('@') or uid}\nSeller: @{seller_uname.lstrip('@')}\nNFT: <b>{item['title']}</b>\nPrice: <b>{price:.2f}</b>")
    if BOT_TOKEN:
        try:
            requests.post(
                f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage",
                data={
                    "chat_id": seller_id,
                    "text": f"💰 <b>Your NFT Sold!</b>\nGift: <b>{item['title']}</b>\nBuyer: @{uname.lstrip('@') or uid}\nCredited: <b>+{price:g}</b> <tg-emoji emoji-id=\"5310175153911541848\">💎</tg-emoji>",
                    "parse_mode": "HTML",
                },
                timeout=5,
            )
            requests.post(
                f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage",
                data={
                    "chat_id": uid,
                    "text": f"✅ <b>NFT Purchased!</b>\nGift: <b>{item['title']}</b> has been transferred to your Inventory!\nPaid: <b>{price:g}</b> <tg-emoji emoji-id=\"5310175153911541848\">💎</tg-emoji>",
                    "parse_mode": "HTML",
                },
                timeout=5,
            )
        except Exception:
            pass
    return jsonify({"ok": True, "gram_balance": round(new_bal, 4), "new_balance": round(new_bal, 4), "item_title": item["title"]})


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




@app.route("/api/storage/<int:item_id>", methods=["DELETE"])
def api_delete_storage_item(item_id: int):
    user = _get_auth_user()
    if not user:
        return jsonify({"ok": False, "error": "Unauthorized"}), 401
    uid = int(user["id"])
    conn, cursor = get_db()
    cursor.execute("SELECT user_id, title FROM storage_items WHERE id=?", (item_id,))
    item = cursor.fetchone()
    if not item:
        conn.close()
        return jsonify({"ok": False, "error": "Item not found"}), 404
    if int(item["user_id"]) != uid and not _is_owner(user):
        conn.close()
        return jsonify({"ok": False, "error": "Not allowed"}), 403
    cursor.execute("DELETE FROM storage_items WHERE id=?", (item_id,))
    conn.commit()
    conn.close()
    log_history(uid, user.get("username") or "", "removed", f"Removed from Inventory & Market: {item['title']}", "")
    return jsonify({"ok": True, "removed_id": item_id})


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
    cursor.execute("SELECT * FROM activity_history ORDER BY id DESC LIMIT 100")
    rows = cursor.fetchall()
    conn.close()
    items = []
    for r in rows:
        uname = r["username"] or "user"
        items.append(
            {
                "id": r["id"],
                "user_id": int(r["user_id"] or 0) if is_owner else 0,
                "display_user": f"@{str(uname).lstrip('@')}" if is_owner else mask_username(str(uname)),
                "action": r["action"] or "",
                "details": r["details"] or "",
                "amount_label": r["amount_label"] or "",
                "created_at": str(r["created_at"] or "")[:16].replace("T", " "),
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


def _parse_utc_naive(val):
    if isinstance(val, datetime):
        return val.replace(tzinfo=None)
    s = str(val or "").strip()
    if not s:
        return None
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is not None:
            dt = dt.astimezone().replace(tzinfo=None)
        return dt
    except Exception:
        try:
            return datetime.strptime(s[:19], "%Y-%m-%d %H:%M:%S")
        except Exception:
            return None


def _time_left_label(end_time_iso) -> str:
    dt = _parse_utc_naive(end_time_iso)
    if not dt:
        return "Live"
    secs = max(0, int((dt - datetime.utcnow()).total_seconds()))
    if secs == 0:
        return "Ended"
    days, rem = divmod(secs, 86400)
    hrs, rem = divmod(rem, 3600)
    mins = rem // 60
    if days:
        return f"{days}d {hrs}h {mins}m"
    if hrs:
        return f"{hrs}h {mins}m"
    return f"{max(1, mins)}m" if secs > 0 else "Ended"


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


def _pick_weighted_winners_for_gw(gw_id: int, max_winners: int, exclude_prev=None):
    conn, cursor = get_db()
    cursor.execute("SELECT username, user_id, tickets FROM miniapp_giveaway_entries WHERE giveaway_id=?", (gw_id,))
    rows = cursor.fetchall()
    cursor.execute("SELECT creator_id, prize_text FROM miniapp_giveaways WHERE id=?", (gw_id,))
    gw_row = cursor.fetchone()
    if not rows:
        cursor.execute("UPDATE miniapp_giveaways SET status='ended', winners_json='[]' WHERE id=?", (gw_id,))
        conn.commit()
        conn.close()
        _sync_gw_telegram_posts(gw_id)
        return []
    candidates = []
    for r in rows:
        label = (r["username"] or str(r["user_id"])).lstrip("@")
        candidates.append((label, max(1, int(r["tickets"] or 1))))
    excl = {str(x).lstrip("@") for x in (exclude_prev or [])}
    filtered = [c for c in candidates if c[0] not in excl]
    if len(filtered) >= max(1, int(max_winners)):
        candidates = filtered
    winners = []
    remaining = list(candidates)
    target = min(len(remaining), max(1, int(max_winners)))
    while len(winners) < target and remaining:
        total_w = sum(w for _, w in remaining)
        pick = random.uniform(0, total_w)
        acc = 0.0
        chosen_idx = 0
        for idx, (lbl, w) in enumerate(remaining):
            acc += w
            if pick <= acc:
                chosen_idx = idx
                break
        winners.append(remaining.pop(chosen_idx)[0])
    cursor.execute("UPDATE miniapp_giveaways SET status='ended', winners_json=? WHERE id=?", (json.dumps(winners), gw_id))
    conn.commit()
    conn.close()
    _sync_gw_telegram_posts(gw_id)
    if BOT_TOKEN and gw_row and gw_row["creator_id"]:
        try:
            w_text = ", ".join(f"@{w}" for w in winners)
            markup = json.dumps({"inline_keyboard": [[{"text": "🔁 Reroll Winner", "callback_data": f"gw_reroll_{gw_id}"}]]})
            requests.post(
                f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage",
                data={
                    "chat_id": int(gw_row["creator_id"]),
                    "text": (
                        f"🏆 <b>Giveaway #{gw_id} Ended!</b>\n"
                        f"Prize: <b>{gw_row['prize_text']}</b>\n"
                        f"Winner(s): <b>{w_text}</b>\n\n"
                        f"Tap <b>Reroll Winner</b> anytime to pick a different weighted winner."
                    ),
                    "parse_mode": "HTML",
                    "reply_markup": markup,
                },
                timeout=6,
            )
        except Exception:
            pass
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
    if not user:
        return jsonify({"ok": False, "error": "Unauthorized"}), 401
    uid = int(user["id"])
    conn, cursor = get_db()
    cursor.execute("SELECT creator_id, max_winners, winners_json FROM miniapp_giveaways WHERE id=?", (gw_id,))
    gw = cursor.fetchone()
    conn.close()
    if not gw:
        return jsonify({"ok": False, "error": "Giveaway not found"}), 404
    if int(gw["creator_id"] or 0) != uid:
        return jsonify({"ok": False, "error": "Only the giveaway creator can reroll"}), 403
    try:
        prev_winners = json.loads(gw["winners_json"] or "[]")
    except Exception:
        prev_winners = []
    winners = _pick_weighted_winners_for_gw(gw_id, int(gw["max_winners"]), exclude_prev=prev_winners)
    if not winners:
        return jsonify({"ok": False, "error": "No participants to reroll"}), 400
    return jsonify({"ok": True, "winners": winners})


@app.route("/api/giveaways", methods=["GET"])
def api_list_giveaways():
    _auto_end_expired_giveaways()
    auth_u = _get_auth_user()
    auth_uid = int(auth_u["id"]) if auth_u else 0
    conn, cursor = get_db()
    include_ended = request.args.get("include_ended", "0") == "1"
    mode = request.args.get("mode", "active").lower()
    if mode == "ended":
        cursor.execute("SELECT * FROM miniapp_giveaways WHERE status='ended' ORDER BY id DESC LIMIT 50")
    elif include_ended:
        cursor.execute("SELECT * FROM miniapp_giveaways ORDER BY id DESC LIMIT 50")
    else:
        cursor.execute("SELECT * FROM miniapp_giveaways WHERE status='active' ORDER BY end_time ASC LIMIT 50")
    rows = cursor.fetchall()
    items = []
    for row in rows:
        cursor.execute("SELECT COUNT(*) AS cnt FROM miniapp_giveaway_entries WHERE giveaway_id=?", (row["id"],))
        cnt = cursor.fetchone()["cnt"]
        user_joined = False
        if auth_uid:
            cursor.execute("SELECT 1 FROM miniapp_giveaway_entries WHERE giveaway_id=? AND user_id=?", (row["id"], auth_uid))
            user_joined = bool(cursor.fetchone())
        host_val = (row["hosted_by"] or row["creator_username"] or "user").lstrip("@")
        items.append(
            {
                "id": row["id"],
                "creator_id": int(row["creator_id"] or 0),
                "is_owner_gw": int(row["creator_id"] or 0) == int(OWNER_ID),
                "is_mine": bool(auth_uid and int(row["creator_id"] or 0) == auth_uid),
                "creator_username": row["creator_username"],
                "hosted_by": row["hosted_by"] or row["creator_username"],
                "host_label": f"Giveaway hosted by @{host_val}",
                "user_joined": user_joined,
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
    if mode == "ended":
        cutoff = datetime.utcnow() - timedelta(hours=24)
        filtered = []
        for it in items:
            et = _parse_utc_naive(it.get("end_time"))
            if et is None or et >= cutoff:
                filtered.append(it)
        items = filtered
    items.sort(key=lambda x: (0 if x.get("is_mine") else 1, -(int(x.get("id") or 0))))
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
        duration_minutes = max(1, min(43200, int(data.get("duration_minutes", 60))))
        max_winners = max(1, min(50, int(data.get("max_winners", 1))))
    except (TypeError, ValueError):
        return jsonify({"ok": False, "error": "Invalid duration or winners"}), 400

    # Strict Hoster Verification: creator themselves OR a group/channel where BOTH bot and creator are admins
    creator_uid = int(user["id"])
    creator_uname = (user.get("username") or "").strip().lstrip("@").lower()
    host_clean = hosted_by.lstrip("@").strip()
    if BOT_TOKEN and host_clean and host_clean.lower() not in (creator_uname, str(creator_uid)):
        try:
            bot_me = requests.get(f"https://api.telegram.org/bot{BOT_TOKEN}/getMe", timeout=4).json()
            bot_id = int(bot_me.get("result", {}).get("id", 0))
            chat_ref = host_clean if host_clean.startswith("-") or host_clean.isdigit() else f"@{host_clean}"
            u_mem = requests.get(
                f"https://api.telegram.org/bot{BOT_TOKEN}/getChatMember",
                params={"chat_id": chat_ref, "user_id": creator_uid},
                timeout=4,
            ).json()
            u_status = u_mem.get("result", {}).get("status", "") if u_mem.get("ok") else ""
            b_mem = requests.get(
                f"https://api.telegram.org/bot{BOT_TOKEN}/getChatMember",
                params={"chat_id": chat_ref, "user_id": bot_id},
                timeout=4,
            ).json()
            b_status = b_mem.get("result", {}).get("status", "") if b_mem.get("ok") else ""
            if u_status not in ("administrator", "creator") or b_status not in ("administrator", "creator"):
                return jsonify({
                    "ok": False,
                    "error": f"Hoster @{host_clean} is not allowed. You can only host as yourself or a group/channel where both you and the bot are admins.",
                }), 403
        except Exception:
            return jsonify({"ok": False, "error": "Could not verify hoster admin permissions. Make sure both you and the bot are admins."}), 403

    # Verify creator & bot are admins in target chats too
    if BOT_TOKEN:
        try:
            bot_me = requests.get(f"https://api.telegram.org/bot{BOT_TOKEN}/getMe", timeout=4).json()
            bot_id = int(bot_me.get("result", {}).get("id", 0))
            for tc in target_chats:
                chat_ref = tc if str(tc).startswith("-") or str(tc).isdigit() else f"@{str(tc).lstrip('@')}"
                u_mem = requests.get(
                    f"https://api.telegram.org/bot{BOT_TOKEN}/getChatMember",
                    params={"chat_id": chat_ref, "user_id": creator_uid},
                    timeout=4,
                ).json()
                u_status = u_mem.get("result", {}).get("status", "") if u_mem.get("ok") else ""
                b_mem = requests.get(
                    f"https://api.telegram.org/bot{BOT_TOKEN}/getChatMember",
                    params={"chat_id": chat_ref, "user_id": bot_id},
                    timeout=4,
                ).json()
                b_status = b_mem.get("result", {}).get("status", "") if b_mem.get("ok") else ""
                if u_status not in ("administrator", "creator"):
                    return jsonify({"ok": False, "error": f"You must be an admin in {tc} to launch a giveaway there."}), 403
                if b_status not in ("administrator", "creator"):
                    return jsonify({"ok": False, "error": f"Bot must be an admin in {tc} first."}), 403
        except Exception:
            pass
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
    all_joined, checks = _check_channels_parallel(uid, targets)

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


@app.route("/api/giveaways/<int:gw_id>/check", methods=["GET"])
def api_check_giveaway(gw_id: int):
    user = _get_auth_user()
    if not user:
        return jsonify({"ok": False, "error": "Unauthorized"}), 401
    uid = int(user["id"])
    conn, cursor = get_db()
    cursor.execute("SELECT target_chats, status FROM miniapp_giveaways WHERE id=?", (gw_id,))
    gw = cursor.fetchone()
    conn.close()
    if not gw or gw["status"] != "active":
        return jsonify({"ok": False, "error": "Giveaway is not active", "checks": []}), 400
    targets = json.loads(gw["target_chats"] or "[]")
    all_joined, checks = _check_channels_parallel(uid, targets)
    return jsonify({"ok": True, "all_joined": all_joined, "checks": checks})


@app.route("/api/giveaways/<int:gw_id>/entries", methods=["GET"])
def api_giveaway_entries(gw_id: int):
    user = _get_auth_user()
    if not _is_owner(user):
        return jsonify({"ok": False, "error": "Owner only"}), 403
    conn, cursor = get_db()
    cursor.execute("SELECT creator_id, status FROM miniapp_giveaways WHERE id=?", (gw_id,))
    gw = cursor.fetchone()
    if not gw:
        conn.close()
        return jsonify({"ok": False, "error": "Giveaway not found"}), 404
    if int(gw["creator_id"] or 0) != int(OWNER_ID):
        conn.close()
        return jsonify({"ok": False, "error": "Other users' giveaways are 100% random only."}), 403
    cursor.execute(
        "SELECT user_id, username, tickets, joined_at FROM miniapp_giveaway_entries "
        "WHERE giveaway_id=? ORDER BY id DESC LIMIT 200",
        (gw_id,),
    )
    entries = [dict(r) for r in cursor.fetchall()]
    conn.close()
    return jsonify({"ok": True, "entries": entries})


@app.route("/api/giveaways/<int:gw_id>/pick-winner", methods=["POST"])
def api_pick_winner(gw_id: int):
    user = _get_auth_user()
    if not _is_owner(user):
        return jsonify({"ok": False, "error": "Only the bot owner can manually trigger winner selection on their own giveaway."}), 403
    data = request.get_json(silent=True) or {}
    manual_user_id = data.get("manual_user_id")
    conn, cursor = get_db()
    cursor.execute("SELECT creator_id, max_winners, status FROM miniapp_giveaways WHERE id=?", (gw_id,))
    gw = cursor.fetchone()
    if not gw:
        conn.close()
        return jsonify({"ok": False, "error": "Giveaway not found"}), 404
    if int(gw["creator_id"] or 0) != int(OWNER_ID):
        conn.close()
        return jsonify({"ok": False, "error": "Other users' giveaways are 100% random and cannot be picked manually."}), 403
    cursor.execute("SELECT username, user_id, tickets FROM miniapp_giveaway_entries WHERE giveaway_id=?", (gw_id,))
    rows = cursor.fetchall()
    if not rows:
        conn.close()
        return jsonify({"ok": False, "error": "No participants yet"}), 400
    if manual_user_id is not None and str(manual_user_id).strip() != "":
        target_uid = int(manual_user_id)
        match = next((r for r in rows if int(r["user_id"]) == target_uid), None)
        if not match:
            conn.close()
            return jsonify({"ok": False, "error": "Selected user has not entered this giveaway"}), 404
        label = (match["username"] or str(match["user_id"])).lstrip("@")
        winners = [f"@{label}" if match["username"] else label]
        mode = "manual"
    else:
        pool = []
        for r in rows:
            label = (r["username"] or str(r["user_id"])).lstrip("@")
            fmt = f"@{label}" if r["username"] else label
            pool.extend([fmt] * max(1, int(r["tickets"] or 1)))
        winners = list(dict.fromkeys(random.sample(pool, min(len(pool), max(1, int(gw["max_winners"]))))))
        mode = "random"
    cursor.execute("UPDATE miniapp_giveaways SET status='ended', winners_json=? WHERE id=?", (json.dumps(winners), gw_id))
    conn.commit()
    conn.close()
    _sync_gw_telegram_posts(gw_id)
    return jsonify({"ok": True, "winners": winners, "mode": mode})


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
    is_demo = get_setting("demo_mode", "0") == "1"
    if is_demo:
        charged_cost = 0.0
        new_bal = get_gram_balance(uid)
    else:
        charged_cost = float(NEWYEAR_ANON_POST_COST_GRAM)
        ok, new_bal = atomic_adjust_gram_balance(uid, uname, -charged_cost)
        if not ok:
            return jsonify({"ok": False, "error": f"Insufficient balance. Need {charged_cost:.0f} gram, have {new_bal:.4f} gram."}), 400

    post_html = (
        f"{html.escape(description)}\n\n"
        f'Posted via @Paidsgame <tg-emoji emoji-id="6102741983191639376">✨</tg-emoji> mini app\n'
        f'Cost 10 Gram <tg-emoji emoji-id="6147719683874236057">💎</tg-emoji>'
    )
    target_channels = ["@Joiwi", "@Paidsmarkets"]
    posted_channels = []
    photo_bytes = None
    photo_ext = "jpg"
    if photo_data and "base64," in photo_data:
        try:
            header, b64_part = photo_data.split("base64,", 1)
            if "png" in header.lower():
                photo_ext = "png"
            elif "webp" in header.lower():
                photo_ext = "webp"
            photo_bytes = base64.b64decode(b64_part)
        except Exception:
            photo_bytes = None

    if BOT_TOKEN:
        for ch in target_channels:
            try:
                if photo_bytes:
                    resp = requests.post(
                        f"https://api.telegram.org/bot{BOT_TOKEN}/sendPhoto",
                        data={"chat_id": ch, "caption": post_html, "parse_mode": "HTML"},
                        files={"photo": (f"post.{photo_ext}", photo_bytes)},
                        timeout=12,
                    )
                else:
                    resp = requests.post(
                        f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage",
                        data={"chat_id": ch, "text": post_html, "parse_mode": "HTML", "disable_web_page_preview": "true"},
                        timeout=12,
                    )
                if resp.ok and (resp.json() or {}).get("ok"):
                    posted_channels.append(ch)
            except Exception:
                pass

    status_label = "posted" if posted_channels else "queued"
    targets_str = ", ".join(target_channels)
    conn, cursor = get_db()
    cursor.execute(
        "INSERT INTO newyear_posts (user_id, description, photo_data, cost_gram, target_channel, status, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (uid, description, photo_data, charged_cost, targets_str, status_label, datetime.utcnow().isoformat()),
    )
    post_id = cursor.lastrowid
    conn.commit()
    conn.close()
    cost_note = "FREE (Demo Mode)" if is_demo else f"{charged_cost:.0f} gram"
    log_history(uid, uname, "posted", f"Anonymous post -> {targets_str}", cost_note)
    _log_to_paidhat(
        f"🎄 <b>Anonymous Post</b>\nUser: @{uname.lstrip('@') or uid}\n"
        f"Channels: {', '.join(posted_channels) or 'pending'}\nCost: <b>{cost_note}</b>"
    )
    return jsonify({
        "ok": True,
        "post_id": post_id,
        "gram_balance": round(new_bal, 4),
        "cost_gram": charged_cost,
        "posted_channels": posted_channels,
        "is_demo": is_demo,
    })



_chan_mem_cache = {}


def _check_single_channel_member(chat: str, uid: int) -> dict:
    import time as _t
    key = (str(chat).lower(), int(uid))
    now = _t.time()
    cached = _chan_mem_cache.get(key)
    if cached and cached[0] and now < cached[1]:
        return {"chat": chat, "joined": True}
    joined = False
    if BOT_TOKEN:
        try:
            r = requests.get(
                f"https://api.telegram.org/bot{BOT_TOKEN}/getChatMember",
                params={"chat_id": chat, "user_id": uid},
                timeout=1.5,
            ).json()
            st = (r.get("result") or {}).get("status", "")
            joined = st in ("member", "administrator", "creator", "restricted")
        except Exception:
            joined = False
    if joined:
        _chan_mem_cache[key] = (True, now + 15.0)
    return {"chat": chat, "joined": joined}


def _check_channels_parallel(uid: int, channels):
    if not channels:
        return True, []
    workers = min(len(channels), 7)
    with ThreadPoolExecutor(max_workers=workers) as ex:
        checks = list(ex.map(lambda c: _check_single_channel_member(c, uid), channels))
    return all(ck["joined"] for ck in checks), checks


def run():
    app.run(host="0.0.0.0", port=PORT, debug=False, use_reloader=False)


def _gw_live_ticker_loop():
    """Updates remaining time on all active Telegram giveaway posts every 60 seconds."""
    import time as _time
    while True:
        _time.sleep(60)
        try:
            _auto_end_expired_giveaways()
            conn, cursor = get_db()
            cursor.execute("SELECT id FROM miniapp_giveaways WHERE status='active'")
            active_ids = [r["id"] for r in cursor.fetchall()]
            conn.close()
            for gid in active_ids:
                _sync_gw_telegram_posts(gid)
        except Exception:
            pass


def keep_alive():
    t = Thread(target=run, daemon=True)
    t.start()
    tg_tick = Thread(target=_gw_live_ticker_loop, daemon=True)
    tg_tick.start()


@app.route("/api/rent/my", methods=["GET"])
def api_my_rented():
    user = _get_auth_user()
    if not user:
        return jsonify({"ok": False, "error": "Unauthorized"}), 401
    uid = int(user["id"])
    conn, cursor = get_db()
    cursor.execute(
        "SELECT id, item_title, details, total_gram, status, created_at FROM market_orders "
        "WHERE user_id=? AND category='rent' ORDER BY id DESC LIMIT 50",
        (uid,),
    )
    rows = cursor.fetchall()
    cursor.execute(
        "SELECT external_id, item_title, status, ton_connect_link, created_at FROM nft_connect_requests "
        "WHERE user_id=? ORDER BY id DESC LIMIT 50",
        (uid,),
    )
    req_rows = cursor.fetchall()
    conn.close()
    req_map = {str(r["external_id"] or r["item_title"]): dict(r) for r in req_rows}
    items = []
    for r in rows:
        d = dict(r)
        key = str(d.get("item_title") or "")
        req = req_map.get(key)
        d["connect_status"] = req["status"] if req else ""
        items.append(d)
    return jsonify({"ok": True, "items": items})


@app.route("/api/rent/connect-request", methods=["POST"])
def api_rent_connect_request():
    user = _get_auth_user()
    if not user:
        return jsonify({"ok": False, "error": "Unauthorized"}), 401
    data = request.get_json(silent=True) or {}
    item_title = (data.get("item_title") or "").strip()[:120]
    external_id = (data.get("external_id") or "").strip()[:120]
    ton_link = (data.get("ton_connect_link") or "").strip()[:600]
    if not item_title or not ton_link:
        return jsonify({"ok": False, "error": "Item title and TON Connect link are required."}), 400
    uid = int(user["id"])
    uname = user.get("username") or user.get("first_name") or str(uid)
    now_iso = datetime.utcnow().isoformat()
    conn, cursor = get_db()
    cursor.execute(
        "INSERT INTO nft_connect_requests (user_id, username, item_title, external_id, ton_connect_link, status, created_at) "
        "VALUES (?, ?, ?, ?, ?, 'pending', ?)",
        (uid, uname, item_title, external_id, ton_link, now_iso),
    )
    req_id = cursor.lastrowid
    conn.commit()
    conn.close()
    log_history(uid, uname, "rent_connect", item_title, "pending")
    if BOT_TOKEN and OWNER_ID:
        try:
            requests.post(
                f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage",
                data={
                    "chat_id": OWNER_ID,
                    "text": (
                        f"🔗 <b>New NFT Connect Request #{req_id}</b>\n"
                        f"User: @{uname.lstrip('@')} (<code>{uid}</code>)\n"
                        f"NFT: <b>{item_title}</b>\n"
                        f"TON Connect Link:\n<code>{ton_link}</code>"
                    ),
                    "parse_mode": "HTML",
                },
                timeout=6,
            )
        except Exception:
            pass
    return jsonify({"ok": True, "id": req_id, "message": "Connect request sent to owner!"})


@app.route("/api/owner/requests", methods=["GET"])
def api_owner_requests():
    user = _get_auth_user()
    if not _is_owner(user):
        return jsonify({"ok": False, "error": "Owner only"}), 403
    conn, cursor = get_db()
    cursor.execute("SELECT * FROM nft_connect_requests ORDER BY id DESC LIMIT 100")
    rows = [dict(r) for r in cursor.fetchall()]
    cursor.execute("SELECT id, user_id, username, amount_gram, wallet_address, status, created_at FROM withdraw_requests WHERE status='pending' ORDER BY id DESC LIMIT 50")
    withdraws = [dict(r) for r in cursor.fetchall()]
    conn.close()
    return jsonify({"ok": True, "connect_requests": rows, "withdraw_requests": withdraws})


@app.route("/api/owner/requests/<int:req_id>/resolve", methods=["POST"])
def api_owner_resolve_request(req_id: int):
    user = _get_auth_user()
    if not _is_owner(user):
        return jsonify({"ok": False, "error": "Owner only"}), 403
    data = request.get_json(silent=True) or {}
    new_status = "approved" if data.get("action") == "approve" else "rejected"
    conn, cursor = get_db()
    cursor.execute("UPDATE nft_connect_requests SET status=? WHERE id=?", (new_status, req_id))
    cursor.execute("SELECT user_id, item_title FROM nft_connect_requests WHERE id=?", (req_id,))
    row = cursor.fetchone()
    conn.commit()
    conn.close()
    if row and BOT_TOKEN:
        try:
            msg = (
                f"✅ Your connect request for <b>{row['item_title']}</b> was approved!"
                if new_status == "approved"
                else f"❌ Your connect request for <b>{row['item_title']}</b> was rejected."
            )
            requests.post(
                f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage",
                data={"chat_id": int(row["user_id"]), "text": msg, "parse_mode": "HTML"},
                timeout=5,
            )
        except Exception:
            pass
    return jsonify({"ok": True, "status": new_status})


# === Free Spin v20 (45 Exact Gifts, 24h/4h @Paidsgame Cooldown, Variety Rotation, Winner+Owner DM only) ===
FREE_SPIN_CHANNELS = ["@Itspaids", "@Joiwi", "@Paidhat"]
FREE_SPIN_GRAM_EMOJI = "6149867386565566334"
FREE_SPIN_INVITES_REQ = 5

FREE_SPIN_GIFTS_45 = [
    {"type": "gift", "name": "Jelly Bunny", "emoji_id": "5294433321382604037"},
    {"type": "gift", "name": "Toy Bear", "emoji_id": "5296247210625755745"},
    {"type": "gift", "name": "Pet Snake", "emoji_id": "5294539733492326706"},
    {"type": "gift", "name": "Snake Box", "emoji_id": "5294352275349727298"},
    {"type": "gift", "name": "Lunar Snake", "emoji_id": "5294473217333816365"},
    {"type": "gift", "name": "Snoop Dogg", "emoji_id": "5438343910101381922"},
    {"type": "gift", "name": "Chill Flame", "emoji_id": "5422541471288950420"},
    {"type": "gift", "name": "Vice Cream", "emoji_id": "5424839974577019568"},
    {"type": "gift", "name": "Ice Cream", "emoji_id": "5321504719292630445"},
    {"type": "gift", "name": "Lol Pop", "emoji_id": "5294374037949017337"},
    {"type": "gift", "name": "Happy Brownie", "emoji_id": "5429319870279875032"},
    {"type": "gift", "name": "Whip Cupcake", "emoji_id": "5999272209531541557"},
    {"type": "gift", "name": "Instant Ramen", "emoji_id": "5431414916672151690"},
    {"type": "gift", "name": "Candy Cane", "emoji_id": "5294179922607107797"},
    {"type": "gift", "name": "Pool Float", "emoji_id": "5258467604548318339"},
    {"type": "gift", "name": "Xmas Stocking", "emoji_id": "5296503542863914083"},
    {"type": "gift", "name": "Holiday Drink", "emoji_id": "5294152950212488707"},
    {"type": "gift", "name": "Spiced Wine", "emoji_id": "5294503363709264657"},
    {"type": "gift", "name": "Hypno Lollipop", "emoji_id": "5251680495363712449"},
    {"type": "gift", "name": "Big Year", "emoji_id": "5294502156823456113"},
    {"type": "gift", "name": "Easter Egg", "emoji_id": "5197427559402335156"},
    {"type": "gift", "name": "Homemade Cake", "emoji_id": "5294481347706905801"},
    {"type": "gift", "name": "Witch Hat", "emoji_id": "5294407942420850746"},
    {"type": "gift", "name": "Jester Hat", "emoji_id": "5294234752159607809"},
    {"type": "gift", "name": "Hex Pot", "emoji_id": "5293999143138649509"},
    {"type": "gift", "name": "Light Sword", "emoji_id": "5323313411625348624"},
    {"type": "gift", "name": "Swag Bag", "emoji_id": "5438548896005520451"},
    {"type": "gift", "name": "Bow Tie", "emoji_id": "5323292194486903352"},
    {"type": "gift", "name": "Berry Box", "emoji_id": "5294180699996186933"},
    {"type": "gift", "name": "Love Potion", "emoji_id": "5296319202867569954"},
    {"type": "gift", "name": "Crystal Ball", "emoji_id": "5296408130165434029"},
    {"type": "gift", "name": "Santa Hat", "emoji_id": "5294178625526982264"},
    {"type": "gift", "name": "Snow Mittens", "emoji_id": "5294083354562422010"},
    {"type": "gift", "name": "Snow Globe", "emoji_id": "5294122623448411968"},
    {"type": "gift", "name": "Jingle Bells", "emoji_id": "5296704152196376592"},
    {"type": "gift", "name": "Sleigh Bell", "emoji_id": "5294326496956016271"},
    {"type": "gift", "name": "Winter Wreath", "emoji_id": "5294179776578216709"},
    {"type": "gift", "name": "Ginger Cookie", "emoji_id": "5296605986423859518"},
    {"type": "gift", "name": "Cookie Heart", "emoji_id": "5296408950504186559"},
    {"type": "gift", "name": "Hanging Star", "emoji_id": "5294256059492360435"},
    {"type": "gift", "name": "Desk Calendar", "emoji_id": "5294536301813458471"},
    {"type": "gift", "name": "Tama Gadget", "emoji_id": "5294428807371975193"},
    {"type": "gift", "name": "Star Notepad", "emoji_id": "5294290067043413049"},
    {"type": "gift", "name": "Jack in the box", "emoji_id": "5429600722486327312"},
    {"type": "gift", "name": "Party sparkler", "emoji_id": "5294406409117524942"},
]


def _check_user_channels(uid: int, channels):
    return _check_channels_parallel(uid, channels)


def _has_paidsgame_tag(user: dict) -> bool:
    if not user:
        return False
    full = f"{user.get('first_name') or ''} {user.get('last_name') or ''}".lower()
    return "@paidsgame" in full or "paidsgame" in full


def _get_spin_cooldown_info(uid: int, user: dict) -> dict:
    has_tag = _has_paidsgame_tag(user)
    cd_hours = 4 if has_tag else 24
    last_iso = (get_setting(f"spin_last_{uid}", "") or "").strip()
    now = datetime.utcnow()
    next_dt = None
    can_spin = True
    remaining_sec = 0
    if last_iso:
        last_dt = _parse_utc_naive(last_iso)
        if last_dt:
            next_dt = last_dt + timedelta(hours=cd_hours)
            if next_dt > now:
                can_spin = False
                remaining_sec = int((next_dt - now).total_seconds())
    return {
        "has_name_tag": has_tag,
        "cooldown_hours": cd_hours,
        "can_spin": can_spin,
        "remaining_sec": max(0, remaining_sec),
        "next_spin_at": (next_dt.isoformat() + "Z") if next_dt else None,
    }


def _get_user_invite_count(uid: int) -> int:
    conn, cursor = get_db()
    try:
        cursor.execute("SELECT COUNT(*) AS cnt FROM free_spin_invites WHERE referrer_id=?", (int(uid),))
        row = cursor.fetchone()
        return int(row["cnt"] or 0) if row else 0
    except Exception:
        return 0
    finally:
        conn.close()


def _dm_telegram(chat_id: int, message_html: str):
    if not BOT_TOKEN or not chat_id:
        return
    try:
        requests.post(
            f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage",
            data={"chat_id": int(chat_id), "text": message_html, "parse_mode": "HTML", "disable_web_page_preview": "true"},
            timeout=3,
        )
    except Exception:
        pass


def _notify_spin_win_private(uid: int, uname: str, prize_name: str, emoji_id: str, is_gift: bool):
    inv_cnt = _get_user_invite_count(uid)
    clean_u = html.escape(str(uname).lstrip("@") or f"id_{uid}")
    if is_gift:
        winner_msg = (
            f'<tg-emoji emoji-id="5357122170113797209">🎉</tg-emoji> <b>Congratulations!</b>\n\n'
            f'You won <tg-emoji emoji-id="{emoji_id}">🎁</tg-emoji> <b>{html.escape(prize_name)}</b>!\n'
            f"It's in your inventory! Invite <b>5 friends</b> to withdraw ({inv_cnt}/5 verified)."
        )
    else:
        winner_msg = (
            f'<tg-emoji emoji-id="5357122170113797209">🎉</tg-emoji> <b>Congratulations!</b>\n\n'
            f'You won <b>0.01 Gram</b> <tg-emoji emoji-id="{emoji_id}">💎</tg-emoji> — added straight to your balance!'
        )
    _dm_telegram(uid, winner_msg)

    owner_msg = (
        f'🎯 <b>New Spin Win</b>\n'
        f'User: @{clean_u} (<code>{uid}</code>)\n'
        f'Prize: <tg-emoji emoji-id="{emoji_id}">🎁</tg-emoji> <b>{html.escape(prize_name)}</b>\n'
        f'Invites: <b>{inv_cnt}/{FREE_SPIN_INVITES_REQ}</b>'
    )
    _dm_telegram(OWNER_ID, owner_msg)


def _notify_spin_referrer(ref_uid: int, invitee_name: str, total_inv: int, required: int = FREE_SPIN_INVITES_REQ, prize_name: str = ""):
    clean_user = html.escape(str(invitee_name).lstrip("@") or "Someone")
    prize_line = f"\nGift progress: <b>{html.escape(prize_name)}</b>" if prize_name else ""
    msg = (
        f"🎉 <b>@{clean_user}</b> opened <b>@Paidsgame</b> from your link!{prize_line}\n"
        f"Verified invites: <b>{min(total_inv, required)}/{required}</b> (+0.01 Gram bonus added)"
    )
    _dm_telegram(ref_uid, msg)


@app.route("/api/free-spin/check", methods=["GET"])
def api_free_spin_check():
    user = _get_auth_user()
    if not user:
        return jsonify({"ok": False, "error": "Unauthorized"}), 401
    uid = int(user["id"])
    all_ok, checks = _check_user_channels(uid, FREE_SPIN_CHANNELS)
    cd = _get_spin_cooldown_info(uid, user)
    inv_cnt = _get_user_invite_count(uid)
    return jsonify({
        "ok": True,
        "all_joined": all_ok,
        "checks": checks,
        "invites_count": inv_cnt,
        "invites_required": FREE_SPIN_INVITES_REQ,
        **cd,
    })


@app.route("/api/free-spin/play", methods=["POST"])
def api_free_spin_play():
    try:
        user = _get_auth_user()
        if not user:
            return jsonify({"ok": False, "error": "Unauthorized"}), 401
        uid = int(user["id"])
        uname = user.get("username") or user.get("first_name") or ""
        data = request.get_json(silent=True) or {}
        try:
            ref_uid = int(data.get("referrer_id") or 0)
        except (TypeError, ValueError):
            ref_uid = 0

        all_ok, checks = _check_user_channels(uid, FREE_SPIN_CHANNELS)
        if not all_ok:
            return jsonify({
                "ok": False,
                "need_join": True,
                "checks": checks,
                "error": "Join first! Subscribe to @Itspaids, @Joiwi and @Paidhat.",
            }), 400

        # Track legitimate referral invite (every valid unique invite IS counted)
        if ref_uid and ref_uid != uid:
            conn, cursor = get_db()
            try:
                cursor.execute(
                    "INSERT OR IGNORE INTO free_spin_invites (referrer_id, invitee_id, invitee_username, created_at) "
                    "VALUES (?, ?, ?, ?)",
                    (ref_uid, uid, uname, datetime.utcnow().isoformat()),
                )
                if cursor.rowcount > 0:
                    cursor.execute("SELECT COUNT(*) AS cnt FROM free_spin_invites WHERE referrer_id=?", (ref_uid,))
                    total_inv = int(cursor.fetchone()["cnt"] or 0)
                    cursor.execute(
                        "SELECT id, prize_name FROM free_spin_wins WHERE user_id=? AND status='locked' ORDER BY id DESC LIMIT 1",
                        (ref_uid,),
                    )
                    ref_win = cursor.fetchone()
                    cursor.execute(
                        "UPDATE free_spin_wins SET invites_count=? WHERE user_id=? AND status='locked'",
                        (min(total_inv, FREE_SPIN_INVITES_REQ), ref_uid),
                    )
                    conn.commit()
                    atomic_adjust_gram_balance(ref_uid, "", 0.01)
                    log_history(ref_uid, f"id_{ref_uid}", "referral", f"Verified Free Spin invite from @{uname.lstrip('@') or uid}", "+0.01 gram")
                    _notify_spin_referrer(ref_uid, uname or str(uid), total_inv, FREE_SPIN_INVITES_REQ, ref_win["prize_name"] if ref_win else "")
            except Exception:
                pass
            finally:
                conn.close()

        # Check 24h (or 4h with @Paidsgame in name) cooldown
        cd = _get_spin_cooldown_info(uid, user)
        if not cd["can_spin"]:
            return jsonify({
                "ok": False,
                "cooldown": True,
                "error": f"Next spin available in {cd['cooldown_hours']}h window (add @Paidsgame to your name for 4h spins).",
                **cd,
            }), 429

        # Record spin timestamp immediately
        now_dt = datetime.utcnow()
        set_setting(f"spin_last_{uid}", now_dt.isoformat())
        next_cd = _get_spin_cooldown_info(uid, user)

        # Variety rotation: avoid giving the exact same prize key back-to-back across users
        last_prize_key = (get_setting("last_spin_prize_key", "") or "").strip()
        inv_cnt = _get_user_invite_count(uid)

        # Daily gift cap check (PostgreSQL-safe TIMESTAMP comparison)
        conn, cursor = get_db()
        today_start = now_dt.strftime("%Y-%m-%d 00:00:00")
        cursor.execute(
            "SELECT COUNT(*) AS cnt FROM free_spin_wins WHERE prize_type='gift' AND created_at >= ?",
            (today_start,),
        )
        today_gifts = int(cursor.fetchone()["cnt"] or 0)
        conn.close()

        daily_cap = int(get_setting("free_spin_daily_cap", "50") or "50")
        prefer_gift = (last_prize_key == "gram:0.01 Gram") or (random.random() < 0.65)

        if today_gifts < daily_cap and prefer_gift:
            candidates = [g for g in FREE_SPIN_GIFTS_45 if f"gift:{g['name']}" != last_prize_key]
            picked = random.choice(candidates or FREE_SPIN_GIFTS_45)
            set_setting("last_spin_prize_key", f"gift:{picked['name']}")
            expires_at = (now_dt + timedelta(hours=5)).isoformat()
            conn, cursor = get_db()
            cursor.execute(
                "INSERT INTO free_spin_wins (user_id, username, prize_type, prize_name, emoji_id, amount_gram, invites_required, invites_count, status, expires_at, created_at) "
                "VALUES (?, ?, 'gift', ?, ?, 0.0, ?, ?, 'locked', ?, ?)",
                (uid, uname, picked["name"], picked["emoji_id"], FREE_SPIN_INVITES_REQ, min(inv_cnt, FREE_SPIN_INVITES_REQ), expires_at, now_dt.isoformat()),
            )
            win_id = cursor.lastrowid
            conn.commit()
            conn.close()
            log_history(uid, uname, "free_spin", f"Won {picked['name']} (inventory gift)", "Won Gift")
            _notify_spin_win_private(uid, uname, picked["name"], picked["emoji_id"], is_gift=True)
            return jsonify({
                "ok": True,
                "prize_type": "gift",
                "win_id": win_id,
                "prize_name": picked["name"],
                "prize_label": picked["name"],
                "emoji_id": picked["emoji_id"],
                "invites_required": FREE_SPIN_INVITES_REQ,
                "invites_count": inv_cnt,
                **next_cd,
            })

        set_setting("last_spin_prize_key", "gram:0.01 Gram")
        ok_b, new_bal = atomic_adjust_gram_balance(uid, uname, 0.01)
        log_history(uid, uname, "free_spin", "Won 0.01 Gram in Free Spin", "+0.01 gram")
        _notify_spin_win_private(uid, uname, "0.01 Gram", FREE_SPIN_GRAM_EMOJI, is_gift=False)
        return jsonify({
            "ok": True,
            "prize_type": "gram",
            "prize_name": "0.01 Gram",
            "prize_label": "0.01 Gram",
            "emoji_id": FREE_SPIN_GRAM_EMOJI,
            "amount_gram": 0.01,
            "gram_balance": round(new_bal, 4),
            "invites_required": FREE_SPIN_INVITES_REQ,
            "invites_count": inv_cnt,
            **next_cd,
        })
    except Exception as exc:
        print(f"[FREE_SPIN_ERROR] {exc}", flush=True)
        return jsonify({"ok": False, "error": f"Spin error: {exc}"}), 500


@app.route("/api/free-spin/my-wins", methods=["GET"])
def api_free_spin_my_wins():
    user = _get_auth_user()
    if not user:
        return jsonify({"ok": False, "error": "Unauthorized"}), 401
    uid = int(user["id"])
    inv_cnt = _get_user_invite_count(uid)
    conn, cursor = get_db()
    cursor.execute(
        "SELECT id, prize_type, prize_name, emoji_id, invites_required, invites_count, status, expires_at, created_at "
        "FROM free_spin_wins WHERE user_id=? AND prize_type='gift' AND status IN ('locked','pending_review','approved') "
        "ORDER BY id DESC LIMIT 50",
        (uid,),
    )
    rows = [dict(r) for r in cursor.fetchall()]
    now_dt = datetime.utcnow()
    active_rows = []
    for r in rows:
        exp = _parse_utc_naive(r.get("expires_at"))
        if r.get("status") == "locked" and exp and exp < now_dt:
            cursor.execute("UPDATE free_spin_wins SET status='expired' WHERE id=?", (r["id"],))
            continue
        r["invites_count"] = inv_cnt
        r["invites_required"] = FREE_SPIN_INVITES_REQ
        active_rows.append(r)
    conn.commit()
    conn.close()
    return jsonify({"ok": True, "wins": active_rows, "invites_count": inv_cnt, "invites_required": FREE_SPIN_INVITES_REQ})


@app.route("/api/free-spin/<int:win_id>/claim", methods=["POST"])
def api_free_spin_claim(win_id: int):
    user = _get_auth_user()
    if not user:
        return jsonify({"ok": False, "error": "Unauthorized"}), 401
    uid = int(user["id"])
    uname = user.get("username") or user.get("first_name") or ""
    inv = _get_user_invite_count(uid)
    conn, cursor = get_db()
    cursor.execute("SELECT * FROM free_spin_wins WHERE id=? AND user_id=?", (win_id, uid))
    w = cursor.fetchone()
    if not w:
        conn.close()
        return jsonify({"ok": False, "error": "Gift not found"}), 404
    exp = _parse_utc_naive(w["expires_at"])
    if w["status"] == "locked" and exp and exp < datetime.utcnow():
        cursor.execute("UPDATE free_spin_wins SET status='expired' WHERE id=?", (win_id,))
        conn.commit()
        conn.close()
        return jsonify({"ok": False, "error": "5-hour invite window expired"}), 400
    if inv < FREE_SPIN_INVITES_REQ:
        conn.close()
        return jsonify({
            "ok": False,
            "need_invites": True,
            "invites_count": inv,
            "invites_required": FREE_SPIN_INVITES_REQ,
            "error": f"Invite 5 people to withdraw (Current: {inv}/5)",
        }), 400
    cursor.execute("UPDATE free_spin_wins SET status='pending_review', invites_count=? WHERE id=?", (inv, win_id))
    cursor.execute(
        "INSERT INTO nft_connect_requests (user_id, username, item_title, external_id, ton_connect_link, status, created_at) "
        "VALUES (?, ?, ?, ?, ?, 'pending', ?)",
        (uid, uname, f"Won Gift Withdraw: {w['prize_name']}", f"spin_{win_id}", f"{inv}/5 verified invites", datetime.utcnow().isoformat()),
    )
    conn.commit()
    conn.close()
    clean_u = html.escape(str(uname).lstrip("@") or f"id_{uid}")
    _dm_telegram(
        OWNER_ID,
        f'📦 <b>Won Gift Withdraw Request</b>\n'
        f'User: @{clean_u} (<code>{uid}</code>)\n'
        f'Gift: <tg-emoji emoji-id="{w["emoji_id"]}">🎁</tg-emoji> <b>{html.escape(w["prize_name"])}</b>\n'
        f'Verified Invites: <b>{inv}/{FREE_SPIN_INVITES_REQ}</b>',
    )
    return jsonify({
        "ok": True,
        "status": "pending_review",
        "message": f"Withdrawal request sent for {w['prize_name']}! Owner @disturbor has been notified.",
    })


_refer_photo_cache = {"file_id": "", "bytes": None, "mime": "image/jpeg"}


@app.route("/api/refer/prepare", methods=["POST"])
def api_refer_prepare():
    """Creates a native Telegram prepared inline message using the /refer photo so tg.shareMessage() opens the Share Message preview."""
    user = _get_auth_user()
    if not user:
        return jsonify({"ok": False, "error": "Unauthorized"}), 401
    if not BOT_TOKEN:
        return jsonify({"ok": False, "error": "Bot token not configured"}), 500
    uid = int(user["id"])
    uname = (user.get("username") or user.get("first_name") or f"user{uid}").lstrip("@")

    fid = ""
    gift_name = ""
    gift_eid = ""
    conn = None
    try:
        conn, cursor = get_db()
        cursor.execute("SELECT value FROM app_settings WHERE key='refer_photo_file_id' LIMIT 1")
        s_row = cursor.fetchone()
        if s_row and s_row["value"]:
            fid = str(s_row["value"]).strip()
        cursor.execute(
            "SELECT prize_name, emoji_id FROM free_spin_wins WHERE user_id=? AND prize_type='gift' ORDER BY id DESC LIMIT 1",
            (uid,),
        )
        g_row = cursor.fetchone()
        if g_row:
            gift_name = str(g_row["prize_name"] or "").strip()
            gift_eid = str(g_row["emoji_id"] or "").strip()
            if gift_name and not gift_eid:
                for _g in FREE_SPIN_GIFTS_45:
                    if str(_g.get("name") or "").strip().lower() == gift_name.lower():
                        gift_eid = str(_g.get("emoji_id") or "").strip()
                        break
    except Exception:
        pass
    finally:
        if conn:
            try:
                conn.close()
            except Exception:
                pass

    import html as _html
    clean_u = _html.escape(uname)
    if gift_name and gift_eid:
        gift_line = f'I Just won <tg-emoji emoji-id="6154379868185305520">🎁</tg-emoji> Free Collectible <b>{_html.escape(gift_name)}</b> <tg-emoji emoji-id="{gift_eid}">🎁</tg-emoji>\n'
    else:
        gift_line = 'Spin now to win <tg-emoji emoji-id="6154379868185305520">🎁</tg-emoji> Free Collectible Gifts!\n'

    ref_url = f"https://t.me/Paidsgame?startapp=spin_{uid}"
    caption = (
        '<tg-emoji emoji-id="6154379868185305520">🎉</tg-emoji> <b>Happy New Year 2027!!</b> <tg-emoji emoji-id="5289831405658878873">✨</tg-emoji>\n\n'
        f'{gift_line}'
        f'<tg-emoji emoji-id="6154722232913371823">✨</tg-emoji> Join <b>@{clean_u}</b> on <b>@Paidsgame</b> — spin the Free Wheel and win Telegram gifts &amp; Gram!\n\n'
        f'{ref_url}'
    )
    kb = {"inline_keyboard": [[{"text": "🎁 Spin Free & Win Gifts", "url": ref_url}]]}

    if fid:
        result_obj = {
            "type": "photo",
            "id": f"refer_{uid}_{int(time.time())}",
            "photo_file_id": fid,
            "caption": caption,
            "parse_mode": "HTML",
            "reply_markup": kb,
        }
    else:
        result_obj = {
            "type": "article",
            "id": f"refer_{uid}_{int(time.time())}",
            "title": "Share @Paidsgame Free Spin",
            "description": "Send your personal referral invite button",
            "input_message_content": {
                "message_text": caption,
                "parse_mode": "HTML",
            },
            "reply_markup": kb,
        }

    try:
        r = _TG_FAST_SESSION.post(
            f"https://api.telegram.org/bot{BOT_TOKEN}/savePreparedInlineMessage",
            json={
                "user_id": uid,
                "result": result_obj,
                "allow_user_chats": True,
                "allow_bot_chats": False,
                "allow_group_chats": True,
                "allow_channel_chats": True,
            },
            timeout=5.0,
        )
        data = r.json()
        # Log exact Telegram response if first attempt fails, then retry with plain Unicode fallback only if rejected
        if not data.get("ok"):
            print(f"[refer/prepare] Telegram rejected custom emoji attempt: {data.get('description')}", flush=True)
            plain_cap = re.sub(r"<tg-emoji[^>]*>(.*?)</tg-emoji>", r"\1", caption)
            retry_obj = dict(result_obj)
            if retry_obj.get("type") == "photo":
                retry_obj["caption"] = plain_cap
            elif "input_message_content" in retry_obj:
                retry_obj["input_message_content"] = {"message_text": plain_cap, "parse_mode": "HTML"}
            r2 = _TG_FAST_SESSION.post(
                f"https://api.telegram.org/bot{BOT_TOKEN}/savePreparedInlineMessage",
                json={
                    "user_id": uid,
                    "result": retry_obj,
                    "allow_user_chats": True,
                    "allow_bot_chats": False,
                    "allow_group_chats": True,
                    "allow_channel_chats": True,
                },
                timeout=5.0,
            )
            data = r2.json()
        if data.get("ok") and data.get("result", {}).get("id"):
            return jsonify({
                "ok": True,
                "prepared_message_id": data["result"]["id"],
                "has_photo": bool(fid),
            })
        return jsonify({
            "ok": False,
            "error": data.get("description") or "Could not prepare share message",
        }), 400
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500


@app.route("/api/refer-photo", methods=["GET"])
def api_refer_photo():
    fid = (get_setting("refer_photo_file_id", "") or "").strip()
    if not fid:
        return ("", 404)
    if _refer_photo_cache["file_id"] == fid and _refer_photo_cache["bytes"]:
        resp = Response(_refer_photo_cache["bytes"], mimetype=_refer_photo_cache["mime"])
        resp.headers["Cache-Control"] = "public, max-age=3600"
        return resp
    raw, mime = _download_tg_file(fid)
    if not raw:
        return ("", 404)
    _refer_photo_cache["file_id"] = fid
    _refer_photo_cache["bytes"] = raw
    _refer_photo_cache["mime"] = mime or "image/jpeg"
    resp = Response(raw, mimetype=_refer_photo_cache["mime"])
    resp.headers["Cache-Control"] = "public, max-age=3600"
    return resp
