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
    onBalanceHint: null,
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
    toast._t = setTimeout(() => el.classList.remove("show"), 2800);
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

  function activeTarget() {
    return (state.rawTargetAddress || state.targetAddress || "Disturborme.ton").trim();
  }

  function getAmountNano() {
    const amt = parseFloat($("depositAmountInput")?.value || "0");
    if (!amt || amt <= 0 || Number.isNaN(amt)) return { amt: 0, nano: "0" };
    return { amt, nano: Math.round(amt * 1e9).toString() };
  }

  function updateFallbackLinks() {
    const box = $("walletFallbackLinks");
    if (!box) return;
    const { amt, nano } = getAmountNano();
    const target = activeTarget();
    const label = amt > 0 ? `${amt}` : "amount";
    const tonUrl = `ton://transfer/${encodeURIComponent(target)}?amount=${nano}&text=Paidsgame`;
    const tkUrl = `https://app.tonkeeper.com/transfer/${encodeURIComponent(target)}?amount=${nano}&text=Paidsgame`;
    box.innerHTML = `
      <a class="glass-btn" style="flex:1;padding:8px 10px;font-size:11.5px;" href="${tkUrl}" target="_blank" rel="noopener">Tonkeeper (${label})</a>
      <a class="glass-btn" style="flex:1;padding:8px 10px;font-size:11.5px;" href="${tonUrl}" target="_blank" rel="noopener">TON App (${label})</a>
    `;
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
        setStatus(`Manifest error (${r.status}). Use direct wallet buttons below.`, "status-err");
        return false;
      }
      const data = await r.json();
      if (!data.url || !data.iconUrl || !data.name) {
        setStatus("Manifest missing url/iconUrl. Use direct wallet buttons below.", "status-err");
        return false;
      }
      return true;
    } catch (_) {
      setStatus("Could not reach tonconnect-manifest.json", "status-err");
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

  async function init() {
    if (state.ui) return true;
    const loaded = await ensureSdkLoaded();
    if (!loaded) {
      setStatus("Wallet SDK blocked/offline. Use direct Tonkeeper / TON App buttons below.", "status-warn");
      updateFallbackLinks();
      return false;
    }
    const manifestOk = await checkManifest();
    if (!manifestOk) {
      updateFallbackLinks();
      return false;
    }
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
      // Restore previously connected session if available
      if (state.ui.account && state.ui.account.address) {
        state.connectedAddress = state.ui.account.address;
      }
      updateUI();
      return true;
    } catch (err) {
      console.error("PaidsWallet init error:", err);
      setStatus(`Wallet init failed: ${err?.message || "check console"}`, "status-err");
      return false;
    }
  }

  async function openWalletModal() {
    const ok = await init();
    if (!ok || !state.ui) {
      toast("Use Tonkeeper or TON App button below");
      return;
    }
    const depositModal = $("depositModal");
    if (depositModal) depositModal.classList.remove("open");
    await new Promise((r) => setTimeout(r, 120));
    try {
      await state.ui.openModal();
    } catch (err) {
      if (depositModal) depositModal.classList.add("open");
      const msg = err?.message || "Could not open wallet selector";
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
    } catch (err) {
      toast("Disconnect failed");
    }
  }

  async function sendTransaction() {
    const { amt, nano } = getAmountNano();
    if (!amt || amt <= 0) {
      toast("Enter a valid gram amount");
      return;
    }
    const target = activeTarget();
    const ok = await init();
    if (!ok || !state.ui) {
      const tkUrl = `https://app.tonkeeper.com/transfer/${encodeURIComponent(target)}?amount=${nano}&text=Paidsgame`;
      const tg = tgWebApp();
      if (tg && tg.openLink) tg.openLink(tkUrl);
      else window.open(tkUrl, "_blank");
      return;
    }
    if (!state.ui.connected) {
      await openWalletModal();
      return;
    }
    try {
      setStatus(`Sending ${amt} gram request to wallet...`, "status-warn");
      await state.ui.sendTransaction({
        validUntil: Math.floor(Date.now() / 1000) + 300,
        messages: [{ address: target, amount: nano }],
      });
      setStatus("Signed! Paste confirmed tx hash below to credit balance.", "status-ok");
      toast("Signed! Paste confirmed tx hash to verify.");
    } catch (err) {
      const msg = err?.message || "Transaction cancelled";
      setStatus(msg, "status-err");
      toast(msg);
    }
  }

  function bindDom() {
    $("connectWalletBtn")?.addEventListener("click", async () => {
      if (state.ui && state.ui.connected) await disconnect();
      else await openWalletModal();
    });
    $("sendTonBtn")?.addEventListener("click", sendTransaction);
    $("depositAmountInput")?.addEventListener("input", updateFallbackLinks);
    updateFallbackLinks();
  }

  window.PaidsWallet = {
    init,
    open: openWalletModal,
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
