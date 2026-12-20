[Uploading smoke_test_checklist.md…]()
# Paidsgame Render Deployment & Smoke-Test Checklist

## 1. Security First (Do This Before Deploying)
- **Rotate your bot token in @BotFather** (`/revoke`) because your old token was pasted in plaintext.
- Add the new token as `BOT_TOKEN` in Render Environment Variables (do not hardcode it in `main.py`).
- Set `APP_URL` to your exact HTTPS Render URL (e.g., `https://paidsgame.onrender.com`, no trailing slash).
- Optional: add `TONCENTER_API_KEY` and `DEPOSIT_ADDRESS_RAW` for fastest on-chain verification.

## 2. Optional Custom Images
Drop your exact files into `static/assets/` (SVG/Canvas fallbacks already work automatically if omitted):
- `static/assets/IMG_6132.jpg` (PM monogram)
- `static/assets/IMG_6130.png` (Paids Market wordmark)
- `static/assets/IMG_6139.jpeg` (Gram diamond mark)
- `static/assets/IMG_6117.jpeg` (Giveaway wave banner reference)

## 3. Render Service Settings
- Runtime: Python `3.11.9` (`runtime.txt`)
- Build Command: `pip install -r requirements.txt`
- Start Command: `python main.py`
- Health Check Path: `/health`

## 4. Smoke-Test Checklist
- [ ] `GET /health` returns `{"ok": true, "service": "paidsgame", "status": "alive"}`
- [ ] `GET /tonconnect-manifest.json` returns valid JSON with your live `https://` `url` and `iconUrl`
- [ ] `/start` and `/app` in bot DM show the **Open Paidsgame Market** Mini App button
- [ ] Splash screen plays smoothly and opens Market within ~9 seconds (or instantly via **Enter Market**)
- [ ] **TON Connect**: tap `+` -> Connect Wallet opens without manifest/CORS errors
- [ ] **Anti-Fake-Topup**: submitting a fake or reused tx hash returns an error and does NOT credit balance; a real confirmed transfer to `Disturborme.ton` credits once and blocks replay
- [ ] **Live Pricing**: `1 Gram ≈ $...` updates every 5 seconds in Market tab
- [ ] **Giveaway Validator**: typing a private user profile is blocked; typing a group/channel where the bot can read it shows the verified checkmark
- [ ] **Support Button**: Storage -> **Support @Disturbor** opens `https://t.me/disturbor`
- [ ] **Legacy Bot Commands**: `/tip`, `/balance`, `/dice`, `/basket`, `/football`, `/invest`, `/giveaway`, `/made` all still respond
