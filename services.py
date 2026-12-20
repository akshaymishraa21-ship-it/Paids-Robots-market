import hashlib
import hmac
import json
import time
import urllib.parse
from collections import defaultdict
from datetime import datetime
import requests
from config import (
    BOT_TOKEN,
    DEPOSIT_ADDRESS,
    DEPOSIT_ADDRESS_RAW,
    TONCENTER_API_KEY,
    PRICE_CACHE_TTL_SECONDS,
)
from db import _db_lock, get_db

# Simple in-memory per-user rate limiter
_rate_buckets = defaultdict(list)


def check_rate_limit(key: str, max_calls: int = 10, window_seconds: int = 60) -> bool:
    now = time.time()
    bucket = [t for t in _rate_buckets[key] if now - t < window_seconds]
    if len(bucket) >= max_calls:
        _rate_buckets[key] = bucket
        return False
    bucket.append(now)
    _rate_buckets[key] = bucket
    return True


def verify_telegram_init_data(init_data: str):
    """
    Validates Telegram WebApp initData using HMAC-SHA256 with BOT_TOKEN.
    Returns parsed user dict if valid, or None if invalid.
    """
    if not init_data or not BOT_TOKEN:
        return None
    try:
        parsed = dict(urllib.parse.parse_qsl(init_data, keep_blank_values=True))
        received_hash = parsed.pop("hash", None)
        if not received_hash:
            return None
        data_check_string = "\n".join(f"{k}={v}" for k, v in sorted(parsed.items()))
        secret_key = hmac.new(b"WebAppData", BOT_TOKEN.encode("utf-8"), hashlib.sha256).digest()
        computed_hash = hmac.new(
            secret_key, data_check_string.encode("utf-8"), hashlib.sha256
        ).hexdigest()
        if not hmac.compare_digest(computed_hash, received_hash):
            return None
        # Optional freshness check (24 hours)
        auth_date = int(parsed.get("auth_date", "0"))
        if auth_date and abs(time.time() - auth_date) > 86400:
            return None
        user_raw = parsed.get("user")
        return json.loads(user_raw) if user_raw else None
    except Exception:
        return None


# Cached real-world TON/Gram pricing
_price_cache = {"data": None, "expires_at": 0.0}


def get_live_prices():
    """
    Fetches real-world TON (used as Gram unit) USD price from CoinGecko / TonAPI
    with TTL caching and computes Stars (50-10,000) and Premium (3/6/12 months) prices.
    """
    now = time.time()
    if _price_cache["data"] and now < _price_cache["expires_at"]:
        return _price_cache["data"]

    ton_usd = None
    source = "fallback"

    try:
        r = requests.get(
            "https://api.coingecko.com/api/v3/simple/price",
            params={"ids": "the-open-network", "vs_currencies": "usd"},
            timeout=5,
        )
        if r.status_code == 200:
            val = r.json().get("the-open-network", {}).get("usd")
            if val and float(val) > 0:
                ton_usd = float(val)
                source = "coingecko"
    except Exception:
        pass

    if ton_usd is None:
        try:
            r = requests.get(
                "https://tonapi.io/v2/rates",
                params={"tokens": "ton", "currencies": "usd"},
                timeout=5,
            )
            if r.status_code == 200:
                val = r.json().get("rates", {}).get("TON", {}).get("prices", {}).get("USD")
                if val and float(val) > 0:
                    ton_usd = float(val)
                    source = "tonapi"
        except Exception:
            pass

    if ton_usd is None:
        ton_usd = 5.20  # Safe fallback reference only if external APIs time out

    # Telegram Stars retail baseline (~$0.015 per star with small bulk discount)
    star_usd = 0.015
    premium_usd = {
        "3": 11.99,
        "6": 19.99,
        "12": 32.99,
    }

    payload = {
        "ton_usd": round(ton_usd, 4),
        "gram_usd": round(ton_usd, 4),
        "source": source,
        "updated_at": datetime.utcnow().isoformat() + "Z",
        "stars": {
            "min": 50,
            "max": 10000,
            "usd_per_star": star_usd,
            "gram_per_star": round(star_usd / ton_usd, 6),
            "presets": {
                str(qty): {
                    "stars": qty,
                    "usd": round(qty * star_usd, 2),
                    "gram": round((qty * star_usd) / ton_usd, 4),
                }
                for qty in (50, 100, 250, 500, 1000, 2500, 5000, 10000)
            },
        },
        "premium": {
            months: {
                "months": int(months),
                "usd": usd,
                "gram": round(usd / ton_usd, 4),
            }
            for months, usd in premium_usd.items()
        },
        "newyear_anon_post_gram": 2.0,
    }
    _price_cache["data"] = payload
    _price_cache["expires_at"] = now + PRICE_CACHE_TTL_SECONDS
    return payload


def _resolve_recipient_address() -> str:
    if DEPOSIT_ADDRESS_RAW:
        return DEPOSIT_ADDRESS_RAW
    try:
        r = requests.get(
            f"https://tonapi.io/v2/dns/{urllib.parse.quote(DEPOSIT_ADDRESS)}/resolve",
            timeout=5,
        )
        if r.status_code == 200:
            addr = r.json().get("wallet", {}).get("address")
            if addr:
                return addr
    except Exception:
        pass
    return DEPOSIT_ADDRESS


def verify_and_credit_onchain_deposit(
    user_id: int,
    username: str,
    tx_hash: str,
    expected_amount: float,
    sender_wallet: str = "",
):
    """
    Strict anti-fake-topup verification:
    - Requires a confirmed on-chain transaction hash on Toncenter / TonAPI.
    - Verifies the recipient matches DEPOSIT_ADDRESS (resolved .ton wallet).
    - Verifies the transferred TON/Gram amount >= expected_amount (within tiny rounding dust).
    - Uses an idempotency lock (processed_txs PRIMARY KEY) inside BEGIN IMMEDIATE.
    """
    tx_hash = (tx_hash or "").strip()
    if not tx_hash or len(tx_hash) < 16:
        return {"ok": False, "error": "Provide a valid on-chain transaction hash."}
    if expected_amount <= 0:
        return {"ok": False, "error": "Deposit amount must be greater than zero."}

    # Check idempotency first
    conn, cursor = get_db()
    cursor.execute("SELECT tx_hash FROM processed_txs WHERE tx_hash=?", (tx_hash,))
    if cursor.fetchone():
        conn.close()
        return {"ok": False, "error": "This transaction has already been credited."}
    conn.close()

    recipient_raw = _resolve_recipient_address()
    verified_amount_ton = None
    verified_sender = sender_wallet or ""

    # Primary check: TonAPI events / blockchain tx
    try:
        headers = {}
        r = requests.get(
            f"https://tonapi.io/v2/blockchain/transactions/{urllib.parse.quote(tx_hash)}",
            headers=headers,
            timeout=8,
        )
        if r.status_code == 200:
            tx = r.json()
            if tx.get("success") is True:
                account_addr = tx.get("account", {}).get("address", "")
                in_msg = tx.get("in_msg") or {}
                dest_addr = in_msg.get("destination", {}).get("address", "") or account_addr
                value_nano = int(in_msg.get("value", 0) or 0)
                if (
                    recipient_raw
                    and dest_addr
                    and recipient_raw.lower() == dest_addr.lower()
                    and value_nano > 0
                ):
                    verified_amount_ton = value_nano / 1e9
                    verified_sender = in_msg.get("source", {}).get("address", "") or verified_sender
    except Exception:
        pass

    # Fallback check: Toncenter v3 transactions
    if verified_amount_ton is None:
        try:
            params = {"hash": tx_hash, "limit": 1}
            headers = {"X-API-Key": TONCENTER_API_KEY} if TONCENTER_API_KEY else {}
            r = requests.get(
                "https://toncenter.com/api/v3/transactions",
                params=params,
                headers=headers,
                timeout=8,
            )
            if r.status_code == 200:
                txs = r.json().get("transactions") or []
                if txs:
                    tx = txs[0]
                    in_msg = tx.get("in_msg") or {}
                    dest = in_msg.get("destination", "")
                    value_nano = int(in_msg.get("value", 0) or 0)
                    aborted = bool(tx.get("description", {}).get("aborted", False))
                    if not aborted and value_nano > 0:
                        if not recipient_raw or recipient_raw.lower() in dest.lower():
                            verified_amount_ton = value_nano / 1e9
                            verified_sender = in_msg.get("source", "") or verified_sender
        except Exception:
            pass

    if verified_amount_ton is None:
        return {
            "ok": False,
            "error": (
                "Transaction could not be confirmed on-chain for "
                f"{DEPOSIT_ADDRESS}. Wait a few seconds after signing and retry with the confirmed tx hash."
            ),
        }

    if verified_amount_ton + 1e-6 < expected_amount:
        return {
            "ok": False,
            "error": (
                f"Confirmed amount ({verified_amount_ton:.4f} Gram) is lower than requested ({expected_amount:.4f} Gram)."
            ),
        }

    # Atomic credit + idempotency lock
    with _db_lock:
        conn, cursor = get_db()
        try:
            cursor.execute("BEGIN IMMEDIATE")
            cursor.execute("SELECT tx_hash FROM processed_txs WHERE tx_hash=?", (tx_hash,))
            if cursor.fetchone():
                conn.rollback()
                return {"ok": False, "error": "This transaction has already been credited."}

            now_iso = datetime.utcnow().isoformat()
            cursor.execute(
                "INSERT INTO processed_txs (tx_hash, user_id, sender_wallet, recipient, amount_ton, amount_gram, verified_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (tx_hash, user_id, verified_sender, recipient_raw, verified_amount_ton, verified_amount_ton, now_iso),
            )
            cursor.execute(
                "INSERT INTO user_wallets (user_id, username, wallet_address, gram_balance, updated_at) "
                "VALUES (?, ?, ?, ?, ?) "
                "ON CONFLICT(user_id) DO UPDATE SET "
                "username=COALESCE(excluded.username, user_wallets.username), "
                "wallet_address=COALESCE(NULLIF(excluded.wallet_address, ''), user_wallets.wallet_address), "
                "gram_balance=ROUND(user_wallets.gram_balance + excluded.gram_balance, 6), "
                "updated_at=excluded.updated_at",
                (user_id, username or "", verified_sender, verified_amount_ton, now_iso),
            )
            cursor.execute("SELECT gram_balance FROM user_wallets WHERE user_id=?", (user_id,))
            new_balance = float(cursor.fetchone()["gram_balance"])
            conn.commit()
            return {
                "ok": True,
                "credited_gram": round(verified_amount_ton, 4),
                "gram_balance": round(new_balance, 4),
                "tx_hash": tx_hash,
            }
        except Exception as e:
            conn.rollback()
            return {"ok": False, "error": f"Database error: {str(e)}"}
        finally:
            conn.close()
