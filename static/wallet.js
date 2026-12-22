(() => {
  const CDNS = [
    "https://unpkg.com/@tonconnect/ui@2.0.9/dist/tonconnect-ui.min.js",
    "https://cdn.jsdelivr.net/npm/@tonconnect/ui@2.0.9/dist/tonconnect-ui.min.js",
  ];

  const state = {
    ui: null,
    loadingPromise: null,
    connectedAddress: "",
    targetAddress: "Disturborme.ton",
    rawTargetAddress: "",
    manifestOk: null,
  };

  const $ = (id) => document.getElementById(id);

  function tgWebApp() {
    return window.Telegram && window.Telegram.WebApp ? window.Telegram.WebApp : null;
  }

  function toast(msg) {
    const el = $("toast");
    if (!el) return;
    el.textContent = msg;
    el.classList.add("show");
    clearTimeout(toast._t);
    toast._t = setTimeout(() => el.classList.remove("show"), 3000);
  }

  function shortAddr(addr) {
    if (!addr || addr.length < 12) return addr || "";
    return `${addr.slice(0, 6)}...${addr.slice(-4)}`;
  }

  function setStatus(msg, cls = "") {
    const st = $("walletStatusText");
    if (!st) return;
    st.className = "status-msg" + (cls ? ` ${cls}` : "");
    st.textContent = msg;
  }

  function crc16Ccitt(bytes) {
    let crc = 0;
    for (let i = 0; i < bytes.length; i++) {
      crc ^= bytes[i] << 8;
      for (let j = 0; j < 8; j++) {
        crc = (crc & 0x8000) ? ((crc << 1) ^ 0x1021) & 0xffff : (crc << 1) & 0xffff;
      }
    }
    return crc;
  }

  function rawToFriendly(raw, bounceable = false) {
    const m = /^(-?\d+):([0-9a-fA-F]{64})$/.exec((raw || "").trim());
    if (!m) return raw;
    const wc = parseInt(m[1], 10);
    const hex = m[2];
    const buf = new Uint8Array(36);
    buf[0] = bounceable ? 0x11 : 0x51;
    buf[1] = wc & 0xff;
    for (let i = 0; i < 32; i++) {
      buf[2 + i] = parseInt(hex.slice(i * 2, i * 2 + 2), 16);
    }
    const crc = crc16Ccitt(buf.subarray(0, 34));
    buf[34] = (crc >> 8) & 0xff;
    buf[35] = crc & 0xff;
    let bin = "";
    for (let i = 0; i < buf.length; i++) bin += String.fromCharCode(buf[i]);
    return btoa(bin).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
  }

  function isFriendlyTon(addr) {
    return /^[A-Za-z0-9_-]{48}$/.test((addr || "").trim());
  }

  async function resolveSendAddress() {
    let addr = (state.rawTargetAddress || state.targetAddress || "Disturborme.ton").trim();
    if (addr.toLowerCase().endsWith(".ton")) {
      try {
        const r = await fetch(`https://tonapi.io/v2/dns/${encodeURIComponent(addr)}/resolve`);
        if (r.ok) {
          const d = await r.json();
          if (d && d.wallet && d.wallet.address) {
            addr = d.wallet.address;
            state.rawTargetAddress = addr;
          }
        }
      } catch (_) {}
    }
    if (/^(-?\d+):([0-9a-fA-F]{64})$/.test(addr)) {
      return rawToFriendly(addr, false);
    }
    if (isFriendlyTon(addr)) {
      return addr.replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
    }
    return addr;
  }

  function activeTarget() {
    const addr = (state.rawTargetAddress || state.targetAddress || "Disturborme.ton").trim();
    if (/^(-?\d+):([0-9a-fA-F]{64})$/.test(addr)) return rawToFriendly(addr, false);
    return addr;
  }

  function getAmountNano() {
    const amt = parseFloat($("depositAmountInput")?.value || "0");
    if (!amt || amt <= 0 || Number.isNaN(amt)) return { amt: 0, nano: "0" };
    return { amt, nano: Math.round(amt * 1e9).toString() };
  }

  function openExternalLink(url) {
    const tg = tgWebApp();
    if (tg && url.startsWith("https://t.me/") && tg.openTelegramLink) {
      tg.openTelegramLink(url);
      return;
    }
    if (tg && (url.startsWith("https://") || url.startsWith("http://")) && tg.openLink) {
      tg.openLink(url);
      return;
    }
    window.location.href = url;
  }

  function updateFallbackLinks() {
    const box = $("walletFallbackLinks");
    if (!box) return;
    const { amt, nano } = getAmountNano();
    const target = activeTarget();
    const label = amt > 0 ? `${amt}` : "0.1";
    const tkUrl = `https://app.tonkeeper.com/transfer/${encodeURIComponent(target)}?amount=${nano}&text=Paidsgame`;
    const tonUrl = `ton://transfer/${encodeURIComponent(target)}?amount=${nano}&text=Paidsgame`;
    box.innerHTML = `
      <button type="button" class="glass-btn" style="flex:1;padding:9px 10px;font-size:11.5px;" id="openTonkeeperDirectBtn">Tonkeeper (${label})</button>
      <button type="button" class="glass-btn" style="flex:1;padding:9px 10px;font-size:11.5px;" id="openTonAppDirectBtn">TON App (${label})</button>
    `;
    $("openTonkeeperDirectBtn")?.addEventListener("click", () => openExternalLink(tkUrl));
    $("openTonAppDirectBtn")?.addEventListener("click", () => openExternalLink(tonUrl));
  }

  function updateUI() {
    const btn = $("connectWalletBtn");
    const connected = Boolean((state.ui && state.ui.connected) || state.connectedAddress);
    if (btn) {
      btn.textContent = connected
        ? `Disconnect (${shortAddr(state.connectedAddress)})`
        : "Connect TON Wallet";
    }
    if (connected) {
      setStatus(`Connected: ${shortAddr(state.connectedAddress)}`, "status-ok");
    }
    updateFallbackLinks();
  }

  function loadScript(src) {
    return new Promise((resolve, reject) => {
      const s = document.createElement("script");
      s.src = src;
      s.async = true;
      s.onload = () => resolve(true);
      s.onerror = () => reject(new Error(`Failed to load ${src}`));
      document.head.appendChild(s);
    });
  }

  async function ensureSdkLoaded() {
    if (window.TON_CONNECT_UI && window.TON_CONNECT_UI.TonConnectUI) return true;
    if (state.loadingPromise) return state.loadingPromise;
    state.loadingPromise = (async () => {
      for (const url of CDNS) {
        try {
          await loadScript(url);
          if (window.TON_CONNECT_UI && window.TON_CONNECT_UI.TonConnectUI) return true;
        } catch (_) {}
      }
      return false;
    })();
    return state.loadingPromise;
  }

  async function checkManifest() {
    const url = `${window.location.origin}/tonconnect-manifest.json`;
    try {
      const r = await fetch(url, { cache: "no-store" });
      if (!r.ok) {
        setStatus(`Manifest HTTP ${r.status} — use Tonkeeper button below.`, "status-err");
        state.manifestOk = false;
        return false;
      }
      const data = await r.json();
      if (!data.url || !data.iconUrl || !data.name) {
        setStatus("Manifest missing url/iconUrl — use Tonkeeper below.", "status-err");
        state.manifestOk = false;
        return false;
      }
      state.manifestOk = true;
      return true;
    } catch (_) {
      setStatus("Manifest unreachable — use Tonkeeper button below.", "status-err");
      state.manifestOk = false;
      return false;
    }
  }

  async function saveWalletToServer(address) {
    try {
      const tg = tgWebApp();
      const headers = { "Content-Type": "application/json" };
      if (tg && tg.initData) headers["X-Telegram-Init-Data"] = tg.initData;
      await fetch("/api/wallet/save", {
        method: "POST",
        headers,
        body: JSON.stringify({ wallet_address: address }),
      });
    } catch (_) {}
  }

  function createUiInstanceSync() {
    if (state.ui) return true;
    if (!window.TON_CONNECT_UI || !window.TON_CONNECT_UI.TonConnectUI) return false;
    try {
      state.ui = new window.TON_CONNECT_UI.TonConnectUI({
        manifestUrl: `${window.location.origin}/tonconnect-manifest.json`,
        uiPreferences: { theme: "DARK" },
      });
      state.ui.onStatusChange(async (wallet) => {
        if (wallet && wallet.account && wallet.account.address) {
          state.connectedAddress = wallet.account.address;
          updateUI();
          await saveWalletToServer(wallet.account.address);
          toast("Wallet connected!");
        } else {
          state.connectedAddress = "";
          setStatus("");
          updateUI();
        }
      });
      if (typeof state.ui.onModalStateChange === "function") {
        state.ui.onModalStateChange((st) => {
          if (st && st.status === "opened") {
            setStatus("Choose your wallet...", "status-ok");
          } else if (st && st.status === "closed" && st.closeReason === "action-cancelled") {
            setStatus("Wallet connection cancelled", "status-warn");
          }
        });
      }
      if (state.ui.account && state.ui.account.address) {
        state.connectedAddress = state.ui.account.address;
      }
      updateUI();
      return true;
    } catch (err) {
      setStatus(`Wallet init error: ${err?.message || "check manifest"}`, "status-err");
      return false;
    }
  }

  async function init() {
    if (state.ui) return true;
    const loaded = await ensureSdkLoaded();
    if (!loaded) {
      setStatus("TON Connect SDK blocked — tap Tonkeeper button below.", "status-warn");
      updateFallbackLinks();
      return false;
    }
    checkManifest();
    return createUiInstanceSync();
  }

  function openWalletModalSync() {
    // Keep everything synchronous inside the tap gesture for iOS Telegram WebView!
    if (!state.ui && !createUiInstanceSync()) {
      setStatus("Opening Tonkeeper directly...", "status-warn");
      init().then((ok) => {
        if (ok && state.ui) {
          try { state.ui.openModal(); } catch (e) { setStatus(e?.message || "Open failed", "status-err"); }
        }
      });
      return;
    }
    try {
      setStatus("Opening wallet picker...", "status-warn");
      // DO NOT close depositModal first — TON Connect renders above it cleanly
      const p = state.ui.openModal();
      if (p && typeof p.catch === "function") {
        p.catch((err) => {
          const msg = err?.message || "Wallet popup blocked — tap Tonkeeper below.";
          setStatus(msg, "status-err");
          toast(msg);
        });
      }
    } catch (err) {
      const msg = err?.message || "Could not open wallet modal";
      setStatus(msg, "status-err");
      toast(msg);
    }
  }

  async function disconnect() {
    if (!state.ui) return;
    try {
      await state.ui.disconnect();
      state.connectedAddress = "";
      setStatus("Wallet disconnected");
      updateUI();
      toast("Wallet disconnected");
    } catch (_) {
      toast("Disconnect failed");
    }
  }

  async function sendTransaction() {
    const { amt, nano } = getAmountNano();
    if (!amt || amt <= 0) {
      toast("Enter a valid gram amount");
      return;
    }
    if (!state.ui && !createUiInstanceSync()) {
      const target = await resolveSendAddress();
      const tkUrl = `https://app.tonkeeper.com/transfer/${encodeURIComponent(target)}?amount=${nano}&text=Paidsgame`;
      openExternalLink(tkUrl);
      return;
    }
    if (!state.ui.connected) {
      openWalletModalSync();
      return;
    }
    try {
      setStatus(`Requesting ${amt} gram in wallet...`, "status-warn");
      const target = await resolveSendAddress();
      if (!isFriendlyTon(target)) {
        setStatus(`Invalid destination address (${target}). Check DEPOSIT_ADDRESS.`, "status-err");
        return;
      }
      const txResult = await state.ui.sendTransaction({
        validUntil: Math.floor(Date.now() / 1000) + 300,
        messages: [{ address: target, amount: nano }],
      });
      setStatus("Payment sent! Auto-confirming your topup...", "status-warn");
      toast("Payment sent! Crediting balance automatically...");
      const verifyOnce = async (triesLeft) => {
        try {
          const tg = tgWebApp();
          const headers = { "Content-Type": "application/json" };
          if (tg && tg.initData) headers["X-Telegram-Init-Data"] = tg.initData;
          const resp = await fetch("/api/topup/auto-verify", {
            method: "POST",
            headers,
            body: JSON.stringify({
              amount: amt,
              sender_wallet: state.connectedAddress || "",
              boc: (txResult && txResult.boc) ? txResult.boc : "",
            }),
          });
          const data = await resp.json().catch(() => ({}));
          if (data && data.ok) {
            const balEl = $("gramBalanceVal");
            if (balEl) balEl.textContent = `${Number(Number(data.gram_balance).toFixed(2))}`;
            setStatus(`Topup credited: +${data.credited_gram}!`, "status-ok");
            toast(`+${data.credited_gram} added to your balance!`);
            return;
          }
          if (data && data.pending && triesLeft > 0) {
            setStatus(`Confirming on-chain... (${triesLeft} checks left)`, "status-warn");
            setTimeout(() => verifyOnce(triesLeft - 1), 8000);
            return;
          }
          setStatus(data.error || "Still confirming on-chain — will update on next open.", "status-warn");
        } catch (_) {
          if (triesLeft > 0) setTimeout(() => verifyOnce(triesLeft - 1), 8000);
          else setStatus("Sent! Auto-check timed out—paste tx hash below if needed.", "status-warn");
        }
      };
      await verifyOnce(6);
    } catch (err) {
      const msg = err?.message || "Transaction cancelled";
      setStatus(msg, "status-err");
      toast(msg);
    }
  }

  function bindDom() {
    $("connectWalletBtn")?.addEventListener("click", () => {
      if (state.ui && state.ui.connected) disconnect();
      else openWalletModalSync();
    });
    $("sendTonBtn")?.addEventListener("click", sendTransaction);
    $("depositAmountInput")?.addEventListener("input", updateFallbackLinks);
    updateFallbackLinks();
    init();
  }

  window.PaidsWallet = {
    init,
    open: openWalletModalSync,
    disconnect,
    send: sendTransaction,
    setTargetAddresses(displayAddr, rawAddr) {
      if (displayAddr) state.targetAddress = displayAddr;
      if (rawAddr) state.rawTargetAddress = rawAddr;
      updateFallbackLinks();
    },
    setConnectedAddress(addr) {
      if (addr && !state.connectedAddress) state.connectedAddress = addr;
      updateUI();
    },
    getConnectedAddress() {
      return state.connectedAddress;
    },
  };

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", bindDom);
  } else {
    bindDom();
  }
})();
