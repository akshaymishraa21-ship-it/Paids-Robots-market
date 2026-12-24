import hashlib
import hmac
import json
import re
import time
import urllib.parse
from collections import defaultdict
from datetime import datetime
import requests
from config import (
    BOT_TOKEN,
    DEPOSIT_ADDRESS,
    DEPOSIT_ADDRESS_RAW,
    NEWYEAR_ANON_POST_COST_GRAM,
    TONCENTER_API_KEY,
    PRICE_CACHE_TTL_SECONDS,
)
from db import _db_lock, get_db

_rate_buckets = defaultdict(list)
_emoji_file_cache = {}


def check_rate_limit(key: str, max_calls: int = 12, window_seconds: int = 60) -> bool:
    now = time.time()
    bucket = [t for t in _rate_buckets[key] if now - t < window_seconds]
    if len(bucket) >= max_calls:
        _rate_buckets[key] = bucket
        return False
    bucket.append(now)
    _rate_buckets[key] = bucket
    return True


def verify_telegram_init_data(init_data: str):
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
        auth_date = int(parsed.get("auth_date", "0"))
        if auth_date and abs(time.time() - auth_date) > 86400:
            return None
        user_raw = parsed.get("user")
        return json.loads(user_raw) if user_raw else None
    except Exception:
        return None


def fetch_custom_emoji_bytes(emoji_id: str):
    """
    Fetches exact Telegram custom/premium emoji sticker bytes via Bot API.
    Returns (bytes, mime_type, ext) or (None, None, None).
    """
    if not BOT_TOKEN or not emoji_id.isdigit():
        return None, None, None
    cached = _emoji_file_cache.get(emoji_id)
    if cached and time.time() < cached["exp"]:
        return cached["data"], cached["mime"], cached["ext"]
    try:
        r = requests.get(
            f"https://api.telegram.org/bot{BOT_TOKEN}/getCustomEmojiStickers",
            params={"custom_emoji_ids": json.dumps([emoji_id])},
            timeout=6,
        )
        res = r.json()
        if not res.get("ok") or not res.get("result"):
            return None, None, None
        sticker = res["result"][0]
        file_id = sticker.get("file_id")
        is_animated = bool(sticker.get("is_animated"))
        is_video = bool(sticker.get("is_video"))
        if not file_id:
            return None, None, None
        r2 = requests.get(
            f"https://api.telegram.org/bot{BOT_TOKEN}/getFile",
            params={"file_id": file_id},
            timeout=6,
        )
        fres = r2.json()
        if not fres.get("ok"):
            return None, None, None
        file_path = fres["result"]["file_path"]
        raw = requests.get(
            f"https://api.telegram.org/file/bot{BOT_TOKEN}/{file_path}",
            timeout=8,
        ).content
        if is_animated or file_path.endswith(".tgs"):
            mime, ext = "application/gzip", "tgs"
        elif is_video or file_path.endswith(".webm"):
            mime, ext = "video/webm", "webm"
        else:
            mime, ext = "image/webp", "webp"
        _emoji_file_cache[emoji_id] = {
            "data": raw,
            "mime": mime,
            "ext": ext,
            "exp": time.time() + 3600,
        }
        return raw, mime, ext
    except Exception:
        return None, None, None


def fetch_nft_metadata(url: str):
    """Best-effort OpenGraph / metadata image & title fetch for NFT gift URLs."""
    title = url.rstrip("/").split("/")[-1][:80]
    image = ""
    try:
        r = requests.get(
            url,
            timeout=5,
            headers={"User-Agent": "Mozilla/5.0 (compatible; PaidsgameBot/1.0)"},
        )
        if r.status_code == 200:
            html_txt = r.text[:35000]
            m_img = re.search(
                r'<meta[^>]+property=["\']og:image["\'][^>]+content=["\']([^"\']+)["\']',
                html_txt,
                re.I,
            )
            if m_img:
                image = m_img.group(1)
            m_title = re.search(
                r'<meta[^>]+property=["\']og:title["\'][^>]+content=["\']([^"\']+)["\']',
                html_txt,
                re.I,
            )
            if m_title:
                title = m_title.group(1)[:80]
    except Exception:
        pass
    return {"title": title, "preview_image": image}


_price_cache = {"data": None, "expires_at": 0.0}


def get_live_prices():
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
        ton_usd = 5.20

    star_usd = 0.015
    premium_usd = {"3": 11.99, "6": 19.99, "12": 32.99}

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
        "newyear_anon_post_gram": NEWYEAR_ANON_POST_COST_GRAM,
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
    tx_hash = (tx_hash or "").strip()
    if not tx_hash or len(tx_hash) < 16:
        return {"ok": False, "error": "Provide a valid confirmed on-chain transaction hash."}
    if expected_amount <= 0:
        return {"ok": False, "error": "Deposit amount must be greater than zero."}

    conn, cursor = get_db()
    cursor.execute("SELECT tx_hash FROM processed_txs WHERE tx_hash=?", (tx_hash,))
    if cursor.fetchone():
        conn.close()
        return {"ok": False, "error": "This transaction has already been credited."}
    conn.close()

    recipient_raw = _resolve_recipient_address()
    verified_amount_ton = None
    verified_sender = sender_wallet or ""

    try:
        r = requests.get(
            f"https://tonapi.io/v2/blockchain/transactions/{urllib.parse.quote(tx_hash)}",
            timeout=8,
        )
        if r.status_code == 200:
            tx = r.json()
            if tx.get("success") is True:
                account_addr = tx.get("account", {}).get("address", "")
                in_msg = tx.get("in_msg") or {}
                dest_addr = in_msg.get("destination", {}).get("address", "") or account_addr
                value_nano = int(in_msg.get("value", 0) or 0)
                if recipient_raw and dest_addr and recipient_raw.lower() == dest_addr.lower() and value_nano > 0:
                    verified_amount_ton = value_nano / 1e9
                    verified_sender = in_msg.get("source", {}).get("address", "") or verified_sender
    except Exception:
        pass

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
        return {"ok": False, "error": "Transaction not confirmed on-chain yet. Wait a few seconds and retry."}

    if verified_amount_ton + 1e-6 < expected_amount:
        return {"ok": False, "error": f"Confirmed amount ({verified_amount_ton:.4f} gram) is lower than expected."}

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
                "INSERT INTO user_wallets (user_id, username, wallet_address, gram_balance, rain_stars, demo_rain_stars, updated_at) "
                "VALUES (?, ?, ?, ?, 0.0, 0.0, ?) "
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
            return {"ok": True, "credited_gram": round(verified_amount_ton, 4), "gram_balance": round(new_balance, 4)}
        except Exception as e:
            conn.rollback()
            return {"ok": False, "error": f"Database error: {str(e)}"}
        finally:
            conn.close()

def _get_ton_to_gram_rate() -> float:
    prices = get_live_prices()
    try:
        ton_usd = float(prices.get("ton_usd") or prices.get("gram_usd") or 1.0)
        gram_usd = float(prices.get("gram_usd") or ton_usd or 1.0)
        if gram_usd > 0:
            return ton_usd / gram_usd
    except Exception:
        pass
    return 1.0


BROWSER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (iPad; CPU OS 17_0 like Mac OS X) "
        "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}


def sync_fragment_gifts_cache(max_items: int = 500) -> dict:
    """Paginates https://fragment.com/gifts (read-only) to cache ALL available Fragment gifts."""
    import os, re
    from datetime import datetime
    from bs4 import BeautifulSoup
    from db import get_db

    markup_pct = float(os.getenv("FRAGMENT_MARKUP_PCT", "0") or 0)
    ton_to_gram = _get_ton_to_gram_rate()
    api_url = os.getenv("FRAGMENT_API_URL", "").strip()
    api_key = os.getenv("FRAGMENT_API_KEY", "").strip()
    items = []
    seen_ids = set()

    try:
        if api_url:
            headers = {"Authorization": api_key, "Accept": "application/json"} if api_key else {"Accept": "application/json"}
            r = requests.get(api_url, headers=headers, timeout=15)
            print(f"[FRAGMENT_SYNC] API HTTP {r.status_code}: {r.text[:300]}", flush=True)
            if r.ok:
                payload = r.json()
                raw_list = payload if isinstance(payload, list) else (
                    payload.get("items") or payload.get("gifts") or payload.get("results") or payload.get("data") or []
                )
                for row in raw_list[:max_items]:
                    ton_p = float(row.get("price_ton") or row.get("price") or 0)
                    gram_p = round(ton_p * ton_to_gram * (1.0 + markup_pct / 100.0), 2)
                    ext_id = str(row.get("id") or row.get("slug") or row.get("name") or "")
                    if not ext_id or gram_p <= 0 or ext_id in seen_ids:
                        continue
                    seen_ids.add(ext_id)
                    items.append({
                        "external_id": ext_id[:120],
                        "name": str(row.get("name") or ext_id)[:100],
                        "collection": str(row.get("collection") or "Fragment Gift")[:60],
                        "model": str(row.get("model") or "")[:60],
                        "background": str(row.get("background") or row.get("backdrop") or "")[:60],
                        "symbol": str(row.get("symbol") or "")[:50],
                        "image_url": str(row.get("image_url") or row.get("image") or "")[:400],
                        "price_ton": ton_p,
                        "price_gram": gram_p,
                        "source_url": str(row.get("url") or f"https://fragment.com/gift/{ext_id}")[:300],
                    })
        else:
            offset = 0
            for page in range(35):  # up to ~2000+ items
                if len(items) >= max_items:
                    break
                url = "https://fragment.com/gifts" if offset == 0 else f"https://fragment.com/gifts?sort=price_asc&offset={offset}"
                r = requests.get(url, headers=BROWSER_HEADERS, timeout=15)
                print(f"[FRAGMENT_SYNC] page={page} offset={offset} HTTP {r.status_code} len={len(r.text)}", flush=True)
                if not r.ok:
                    break
                soup = BeautifulSoup(r.text, "html.parser")
                rows = soup.select("a.tm-grid-item, tr.tm-row-selectable")
                if not rows:
                    break
                added_this_page = 0
                for idx, row in enumerate(rows):
                    href = row.get("href", "") or ""
                    full_url = f"https://fragment.com{href}" if href.startswith("/") else (href or "https://fragment.com/gifts")
                    name_el = row.select_one(".tm-value, .tm-grid-item-value, .item-name")
                    price_el = row.select_one(".icon-ton, .tm-grid-item-value.tm-value")
                    img_el = row.select_one("img")
                    name = name_el.get_text(strip=True) if name_el else f"Fragment Gift #{offset + idx + 1}"
                    raw_price = price_el.get_text(strip=True) if price_el else "0"
                    num_match = re.search(r"[\d,.]+", raw_price)
                    ton_p = float(num_match.group(0).replace(",", "")) if num_match else 0.0
                    gram_p = round(ton_p * ton_to_gram * (1.0 + markup_pct / 100.0), 2)
                    if gram_p <= 0:
                        continue
                    slug = (href.strip("/").split("/")[-1] if href else f"frag_{offset}_{idx}")[:120]
                    if slug in seen_ids:
                        continue
                    seen_ids.add(slug)
                    # Extract base collection/gift type from name (strip trailing #123)
                    base_col = re.sub(r"\s*#\d+$", "", name).strip() or "Fragment Gift"
                    # Try pulling model/background hints from Fragment card subtitles if present
                    sub_el = row.select_one(".tm-grid-item-desc, .item-desc, .tm-value-desc")
                    model_val, bg_val = "", ""
                    if sub_el:
                        sub_txt = sub_el.get_text(" ", strip=True)
                        mm = re.search(r"Model:\s*([^·|/]+)", sub_txt, re.I)
                        bm = re.search(r"(?:Backdrop|Background):\s*([^·|/]+)", sub_txt, re.I)
                        if mm:
                            model_val = mm.group(1).strip()[:60]
                        if bm:
                            bg_val = bm.group(1).strip()[:60]
                    items.append({
                        "external_id": slug,
                        "name": name[:100],
                        "collection": base_col[:60],
                        "model": model_val,
                        "background": bg_val,
                        "symbol": "",
                        "image_url": (img_el.get("src", "") if img_el else "")[:400],
                        "price_ton": ton_p,
                        "price_gram": gram_p,
                        "source_url": full_url[:300],
                    })
                    added_this_page += 1
                if added_this_page == 0 or len(rows) < 20:
                    break
                offset += len(rows)
    except Exception as exc:
        print(f"[FRAGMENT_SYNC] ERROR: {exc}", flush=True)
        return {"ok": False, "synced": 0, "error": str(exc)}

    print(f"[FRAGMENT_SYNC] Total parsed: {len(items)}", flush=True)
    if not items:
        return {"ok": True, "synced": 0, "note": "No new Fragment listings parsed"}

    now_iso = datetime.utcnow().isoformat()
    conn, cursor = get_db()
    for it in items:
        cursor.execute(
            "INSERT INTO fragment_gifts (external_id, name, collection, model, background, symbol, image_url, price_ton, price_gram, source_url, available, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?) "
            "ON CONFLICT(external_id) DO UPDATE SET name=excluded.name, collection=excluded.collection, image_url=excluded.image_url, "
            "price_ton=excluded.price_ton, price_gram=excluded.price_gram, source_url=excluded.source_url, "
            "available=1, updated_at=excluded.updated_at",
            (
                it["external_id"], it["name"], it["collection"], it["model"], it["background"],
                it["symbol"], it["image_url"], it["price_ton"], it["price_gram"], it["source_url"], now_iso,
            ),
        )
    conn.commit()
    conn.close()
    return {"ok": True, "synced": len(items)}


def _extract_rent_image(row: dict) -> str:
    """Extracts image URL from top-level, nested metadata/nft/gift, previews[], or Fragment CDN slug fallback."""
    for k in ("image_url", "image", "preview_url", "preview", "photo_url", "photo", "thumbnail", "icon", "content_url", "image_preview"):
        v = row.get(k)
        if isinstance(v, str) and v.startswith("http"):
            return v
    for parent_k in ("metadata", "nft", "gift", "item", "attributes_info"):
        p = row.get(parent_k)
        if isinstance(p, dict):
            nested = _extract_rent_image(p)
            if nested:
                return nested
    previews = row.get("previews")
    if isinstance(previews, list) and previews:
        for pv in reversed(previews):
            if isinstance(pv, dict) and isinstance(pv.get("url"), str) and pv["url"].startswith("http"):
                return pv["url"]
    # Extra MarketApp / Getgems nested image keys
    for k in ("image_small", "image_medium", "image_big", "preview_image", "img", "picture", "poster", "media_url"):
        v = row.get(k)
        if isinstance(v, str) and v.startswith("http"):
            return v
    for parent_k in ("nft_details", "gift_info", "content", "media", "data"):
        p = row.get(parent_k)
        if isinstance(p, dict):
            nested = _extract_rent_image(p)
            if nested:
                return nested
    # Fallback: derive Fragment/Getgems gift CDN preview from slug, name, title, or collection+#number
    col_part = ""
    c_raw = row.get("collection")
    if isinstance(c_raw, dict):
        col_part = str(c_raw.get("name") or "")
    elif isinstance(c_raw, str):
        col_part = c_raw
    name_raw = str(row.get("slug") or row.get("name") or row.get("title") or "")
    m = re.search(r"([A-Za-z][A-Za-z0-9' -]+?)\s*(?:#|-)\s*(\d+)", name_raw)
    if m:
        col_slug = re.sub(r"[^a-z0-9]", "", m.group(1).lower())
        num = m.group(2)
        if col_slug and num:
            return f"https://nft.fragment.com/gift/{col_slug}-{num}.medium.jpg"
    num_m = re.search(r"(\d+)", name_raw)
    if col_part and num_m:
        col_slug = re.sub(r"[^a-z0-9]", "", col_part.lower())
        if col_slug and col_slug not in ("paidsgamerent", "marketapprent", "telegramgift", "fragmentgift"):
            return f"https://nft.fragment.com/gift/{col_slug}-{num_m.group(1)}.medium.jpg"
    return ""


def sync_marketapp_rent_cache(limit: int = 2000) -> dict:
    """Fetches paginated live rentable gifts from MarketApp GET /v1/rent/gifts/ with raw Authorization header."""
    import os
    from datetime import datetime
    from db import get_db

    token = os.getenv("MARKETAPP_API_TOKEN", "").strip() or os.getenv("MARKETAPP_API_KEY", "").strip()
    api_base = os.getenv("MARKETAPP_API_BASE", "https://api.marketapp.org").rstrip("/")
    api_url = os.getenv("MARKETAPP_API_URL", "").strip() or f"{api_base}/v1/rent/gifts/"
    markup_pct = float(os.getenv("MARKETAPP_MARKUP_PCT", "0") or 0)
    ton_to_gram = _get_ton_to_gram_rate()

    if not token:
        print("[MARKETAPP_RENT] SKIP: MARKETAPP_API_TOKEN env var is empty", flush=True)
        return {"ok": True, "synced": 0, "note": "Set MARKETAPP_API_TOKEN env var to sync live Paidsgame Rent listings"}

    headers = {"Authorization": token, "Accept": "application/json", "User-Agent": BROWSER_HEADERS["User-Agent"]}
    items = []
    seen_ids = set()
    cursor_val = None
    offset_val = 0

    try:
        for page in range(40):  # up to ~2000 rentals depending on page size
            if len(items) >= limit:
                break
            params = {}
            if cursor_val:
                params["cursor"] = cursor_val
            elif page > 0:
                params["offset"] = offset_val
            params["limit"] = 100
            r = requests.get(api_url, headers=headers, params=params, timeout=15)
            if r.status_code in (401, 403) and not token.lower().startswith("bearer "):
                r2 = requests.get(api_url, headers={**headers, "Authorization": f"Bearer {token}"}, params=params, timeout=15)
                if r2.ok:
                    r = r2
            if page == 0:
                print(f"[MARKETAPP_RENT] GET {api_url} -> HTTP {r.status_code} | body[:300]={r.text[:300]}", flush=True)
            if not r.ok:
                if page == 0:
                    return {"ok": False, "synced": 0, "error": f"MarketApp HTTP {r.status_code}: {r.text[:160]}"}
                break
            payload = r.json()
            next_cursor = None
            if isinstance(payload, list):
                raw_list = payload
            elif isinstance(payload, dict):
                next_cursor = payload.get("cursor") or payload.get("next_cursor") or payload.get("next")
                raw_list = (
                    payload.get("items")
                    or payload.get("results")
                    or payload.get("gifts")
                    or payload.get("data")
                    or payload.get("rentals")
                    or []
                )
                if isinstance(raw_list, dict):
                    next_cursor = next_cursor or raw_list.get("cursor") or raw_list.get("next_cursor")
                    raw_list = raw_list.get("items") or raw_list.get("results") or raw_list.get("gifts") or []
            else:
                raw_list = []

            if page == 0 and raw_list and isinstance(raw_list[0], dict):
                print(f"[MARKETAPP_RENT] sample_keys={list(raw_list[0].keys())}", flush=True)

            if not raw_list:
                break

            added_this_page = 0
            for row in raw_list:
                if not isinstance(row, dict) or len(items) >= limit:
                    continue
                meta = row.get("metadata") if isinstance(row.get("metadata"), dict) else {}
                nft_obj = row.get("nft") if isinstance(row.get("nft"), dict) else {}
                raw_price = (
                    row.get("price_per_day_ton")
                    or row.get("price_per_day")
                    or row.get("price")
                    or row.get("min_price")
                    or (row.get("status") or {}).get("price_per_day")
                    or (row.get("sale") or {}).get("price")
                    or 0
                )
                try:
                    ppd_ton = float(raw_price)
                    if ppd_ton > 1e6:
                        ppd_ton = ppd_ton / 1e9
                except (TypeError, ValueError):
                    continue
                if ppd_ton <= 0:
                    continue
                ppd_gram = round(ppd_ton * ton_to_gram * (1.0 + markup_pct / 100.0), 2)
                ext_id = str(row.get("id") or row.get("address") or row.get("nft_address") or nft_obj.get("address") or row.get("slug") or row.get("name") or "")
                if not ext_id or ext_id in seen_ids:
                    continue
                seen_ids.add(ext_id)
                attrs = row.get("attributes") or meta.get("attributes") or nft_obj.get("attributes") or []
                model_val = str(row.get("model") or meta.get("model") or "")
                bg_val = str(row.get("backdrop") or row.get("background") or row.get("color") or meta.get("backdrop") or "")
                if isinstance(attrs, list):
                    for a in attrs:
                        if not isinstance(a, dict):
                            continue
                        t = str(a.get("trait_type") or a.get("type") or "").lower()
                        if "model" in t and not model_val:
                            model_val = str(a.get("value") or "")
                        elif ("backdrop" in t or "background" in t or "color" in t) and not bg_val:
                            bg_val = str(a.get("value") or "")
                name_val = str(row.get("name") or row.get("title") or meta.get("name") or nft_obj.get("name") or ext_id)
                col_val = str(row.get("collection_name") or row.get("collection") or meta.get("collection") or "Paidsgame Rent")
                if isinstance(row.get("collection"), dict):
                    col_val = str(row["collection"].get("name") or "Paidsgame Rent")
                img_url = _extract_rent_image(row)
                items.append({
                    "external_id": ext_id[:120],
                    "name": name_val[:100],
                    "collection": col_val[:60],
                    "model": model_val[:60],
                    "background": bg_val[:60],
                    "image_url": img_url[:400],
                    "price_per_day_ton": ppd_ton,
                    "price_per_day_gram": ppd_gram,
                    "min_days": max(1, int(row.get("min_days") or row.get("duration") or row.get("days") or 1)),
                    "max_days": max(1, int(row.get("max_days") or 30)),
                    "source_url": str(row.get("url") or f"https://marketapp.org/rent/")[:300],
                })
                added_this_page += 1

            print(f"[MARKETAPP_RENT] page={page} raw={len(raw_list)} added={added_this_page} total={len(items)}", flush=True)
            if added_this_page == 0:
                break
            if next_cursor and next_cursor != cursor_val:
                cursor_val = next_cursor
            elif not next_cursor and len(raw_list) >= 15:
                offset_val += len(raw_list)
            else:
                break
    except Exception as exc:
        print(f"[MARKETAPP_RENT] ERROR: {exc}", flush=True)
        return {"ok": False, "synced": 0, "error": str(exc)}

    if not items:
        return {"ok": True, "synced": 0, "note": "No valid rental entries parsed"}

    now_iso = datetime.utcnow().isoformat()
    conn, cursor = get_db()
    for it in items:
        cursor.execute(
            "INSERT INTO rent_nfts (external_id, name, collection, model, background, image_url, price_per_day_ton, price_per_day_gram, min_days, max_days, source_url, available, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?) "
            "ON CONFLICT(external_id) DO UPDATE SET name=excluded.name, collection=excluded.collection, model=excluded.model, "
            "background=excluded.background, image_url=excluded.image_url, price_per_day_ton=excluded.price_per_day_ton, "
            "price_per_day_gram=excluded.price_per_day_gram, min_days=excluded.min_days, max_days=excluded.max_days, "
            "source_url=excluded.source_url, available=1, updated_at=excluded.updated_at",
            (
                it["external_id"], it["name"], it["collection"], it["model"], it["background"],
                it["image_url"], it["price_per_day_ton"], it["price_per_day_gram"],
                it["min_days"], it["max_days"], it["source_url"], now_iso,
            ),
        )
    conn.commit()
    conn.close()
    print(f"[MARKETAPP_RENT] Synced {len(items)} rental NFTs to DB!", flush=True)
    return {"ok": True, "synced": len(items)}

async def parse_nft_gift_link(link: str):
    """Reliably extracts REAL Name, Number, Model, Backdrop/Color, Symbol, Image URL, and Floor Price."""
    import re
    import aiohttp
    from bs4 import BeautifulSoup

    clean_link = (link or "").strip()
    if not clean_link:
        return None
    if not clean_link.startswith(("http://", "https://")):
        clean_link = "https://" + clean_link.lstrip("/")
    try:
        async with aiohttp.ClientSession(headers=BROWSER_HEADERS) as session:
            async with session.get(clean_link, timeout=15) as resp:
                if resp.status != 200:
                    return None
                html = await resp.text()
    except Exception:
        return None

    soup = BeautifulSoup(html, "html.parser")
    text = soup.get_text(" ", strip=True)

    # Extract Name & Number from og:title / h1 / URL slug
    og_title = soup.select_one("meta[property='og:title']")
    h1_el = soup.select_one("h1, .tm-section-header-title, .tgme_page_title")
    raw_title = (
        (og_title.get("content", "").strip() if og_title else "")
        or (h1_el.get_text(" ", strip=True) if h1_el else "")
        or "NFT Gift"
    )
    # Clean trailing suffixes like "— Telegram" or "on Fragment"
    raw_title = re.sub(r"\s*[–—|]\s*(Telegram|Fragment).*$", "", raw_title, flags=re.I).strip()

    num_match = re.search(r"#(\d+)", raw_title) or re.search(r"-(\d+)(?:/)?(?:\?.*)?$", clean_link)
    number = num_match.group(1) if num_match else ""
    if number and f"#{number}" not in raw_title:
        full_name = f"{raw_title} #{number}"
    else:
        full_name = raw_title

    # Extract real preview image (og:image -> twitter:image -> first gift img)
    img_url = ""
    for sel, attr in (
        ("meta[property='og:image']", "content"),
        ("meta[name='twitter:image']", "content"),
        ("img.tgme_gift_image", "src"),
        (".tm-item-photo img", "src"),
        ("img", "src"),
    ):
        el = soup.select_one(sel)
        if el and el.get(attr):
            cand = el.get(attr).strip()
            if cand.startswith("http"):
                img_url = cand
                break

    # Derive readable collection/type name (e.g., PetSnake-31220 -> Pet Snake)
    slug_part = clean_link.rstrip("/").split("/")[-1].split("?")[0]
    slug_base = re.sub(r"-\d+$", "", slug_part)
    spaced_col = re.sub(r"(?<!^)(?=[A-Z])", " ", slug_base).strip()
    col_from_title = re.sub(r"\s*#\d+$", "", full_name).strip()
    collection_name = col_from_title if col_from_title and col_from_title != "NFT Gift" else (spaced_col or "Telegram Gift")

    details = {
        "name": full_name[:100] or f"{collection_name} #{number}".strip(),
        "collection": collection_name[:60],
        "number": number,
        "model": "Unknown",
        "color": "Unknown",
        "symbol": "",
        "floor_gram": 0.0,
        "image_url": img_url[:400],
        "link": clean_link,
    }

    # Parse exact table rows (t.me/nft and fragment.com/gift both use <tr><th>Key</th><td>Value</td></tr>)
    for row in soup.select("tr"):
        cols = [c.get_text(" ", strip=True) for c in row.select("th, td")]
        if len(cols) >= 2:
            key = cols[0].lower()
            val = re.sub(r"\s+\d+(?:\.\d+)?%$", "", cols[1]).strip()  # strip rarity % if present
            if "model" in key:
                details["model"] = val[:60]
            elif "backdrop" in key or "background" in key or "color" in key:
                details["color"] = val[:60]
            elif "symbol" in key or "pattern" in key:
                details["symbol"] = val[:60]

    # Fallback: scan og:description (t.me/nft puts "Model: X / Backdrop: Y" in og:description!)
    og_desc = soup.select_one("meta[property='og:description']")
    if og_desc and og_desc.get("content"):
        desc = og_desc["content"]
        if details["model"] == "Unknown":
            mm = re.search(r"Model:\s*([^\n]+)", desc, re.I)
            if mm:
                details["model"] = mm.group(1).strip()[:60]
        if details["color"] == "Unknown":
            bm = re.search(r"(?:Backdrop|Background|Color):\s*([^\n]+)", desc, re.I)
            if bm:
                details["color"] = bm.group(1).strip()[:60]
        if not details["symbol"]:
            sm = re.search(r"Symbol:\s*([^\n]+)", desc, re.I)
            if sm:
                details["symbol"] = sm.group(1).strip()[:60]

    floor_match = re.search(r"Floor[^0-9]*([\d,.]+)", text, re.IGNORECASE)
    if floor_match:
        try:
            details["floor_gram"] = float(floor_match.group(1).replace(",", ""))
        except ValueError:
            pass
    return details


async def check_incoming_ton_deposits(db_mod, bot_token: str = "", deposit_address: str = "Disturborme.ton"):
    """Checks incoming TON transfers with PG_<user_id> memo to Disturborme.ton and increments atomically."""
    import aiohttp
    from datetime import datetime
    ton_to_gram = _get_ton_to_gram_rate()
    url = f"https://tonapi.io/v2/blockchain/accounts/{deposit_address}/transactions?limit=20"
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(url, timeout=15) as resp:
                if resp.status != 200:
                    return 0
                data = await resp.json()
    except Exception:
        return 0

    credited = 0
    for tx in data.get("transactions", []):
        tx_hash = (tx.get("hash") or "").strip()
        if not tx_hash:
            continue
        in_msg = tx.get("in_msg") or {}
        value_nano = int(in_msg.get("value", 0) or 0)
        if value_nano <= 0:
            continue
        decoded = in_msg.get("decoded_body") or {}
        comment = str(decoded.get("text", "")).strip()
        if not comment.startswith("PG_"):
            continue
        try:
            user_id = int(comment.replace("PG_", "", 1))
        except ValueError:
            continue
        conn, cursor = db_mod.get_db()
        cursor.execute("SELECT 1 FROM processed_txs WHERE tx_hash=?", (tx_hash,))
        if cursor.fetchone():
            conn.close()
            continue
        gram_amount = round((value_nano / 1e9) * ton_to_gram, 2)
        cursor.execute(
            "INSERT INTO processed_txs (tx_hash, user_id, sender_wallet, recipient, amount_ton, amount_gram, verified_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (tx_hash, user_id, "", deposit_address, value_nano / 1e9, gram_amount, datetime.utcnow().isoformat()),
        )
        conn.commit()
        conn.close()
        ok, new_bal = db_mod.atomic_adjust_gram_balance(user_id, "", gram_amount)
        if ok:
            db_mod.log_history(user_id, "", "DEPOSIT", f"{value_nano/1e9:.4f} TON", f"+{gram_amount:g}")
            credited += 1
            if bot_token:
                try:
                    requests.post(
                        f"https://api.telegram.org/bot{bot_token}/sendMessage",
                        data={
                            "chat_id": user_id,
                            "text": (
                                f"✅ <b>Top-Up Received!</b>\n"
                                f"Added: <b>{gram_amount:g}</b> <tg-emoji emoji-id=\"5256103955196321628\">💎</tg-emoji>\n"
                                f"New Balance: <b>{new_bal:g}</b> <tg-emoji emoji-id=\"5256103955196321628\">💎</tg-emoji>"
                            ),
                            "parse_mode": "HTML",
                        },
                        timeout=5,
                    )
                except Exception:
                    pass
    return credited
