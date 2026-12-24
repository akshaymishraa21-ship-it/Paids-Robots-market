(() => {
  const tg = window.Telegram && window.Telegram.WebApp ? window.Telegram.WebApp : null;
  if (tg) {
    tg.ready();
    tg.expand();
    try { tg.setHeaderColor("#000000"); tg.setBackgroundColor("#000000"); } catch (_) {}
  }

  const state = {
    initData: tg ? tg.initData || "" : "",
    me: null,
    prices: null,
    depositAddress: "Disturborme.ton",
    depositWalletAddress: "",
    tonConnectUI: null,
    connectedWallet: "",
    gwGroups: [],
    activeJoinGwId: null,
    orderCategory: null,
    recipientValid: false,
    snowRaf: null,
    nyPhotoData: "",
    gwPhotoData: "",
    storagePhotoData: "",
    nftSection: "buy",
    hosterPfpImg: null,
  };

  const OWNER_SPLASH_ROW_1 = ["5471981853445463256", "5366288132834599020", "5222153814974410852"];
  const OWNER_SPLASH_ROW_2 = ["5163643200623084548", "5163421919613027749", "5166100669240706568"];

  function applyOwnerSplashEmojis() {
    const friends = $("splashFriends");
    if (!friends) return;
    friends.classList.add("owner-two-rows");
    friends.innerHTML = `
      <div class="friend-row">
        ${OWNER_SPLASH_ROW_1.map((id, i) => `<div class="friend-emoji${i === 1 ? " mid" : ""}" data-tg-emoji="${id}"></div>`).join("")}
      </div>
      <div class="friend-row">
        ${OWNER_SPLASH_ROW_2.map((id, i) => `<div class="friend-emoji${i === 1 ? " mid" : ""}" data-tg-emoji="${id}"></div>`).join("")}
      </div>
    `;
    friends.querySelectorAll("[data-tg-emoji]").forEach((el) => {
      renderCustomEmoji(el, el.getAttribute("data-tg-emoji"));
    });
  }

  const $ = (id) => document.getElementById(id);

  function showToast(msg, ms = 2600) {
    const el = $("toast");
    el.textContent = msg;
    el.classList.add("show");
    clearTimeout(showToast._t);
    showToast._t = setTimeout(() => el.classList.remove("show"), ms);
  }

  async function api(path, options = {}) {
    const headers = Object.assign({ "Content-Type": "application/json" }, options.headers || {});
    if (state.initData) headers["X-Telegram-Init-Data"] = state.initData;
    const res = await fetch(path, { ...options, headers });
    const data = await res.json().catch(() => ({ ok: false, error: `Invalid server response (HTTP ${res.status})` }));
    return { status: res.status, data };
  }

  // --- Cached, Deduplicated, Smooth Telegram Custom Emoji Loader (Android & iOS safe) ---
  const _emojiAssetCache = new Map();
  const _emojiInFlight = new Map();
  window.__renderTgEmoji = renderCustomEmoji;
  window.__paidsApi = api;
  window.__paidsToast = showToast;
  window.__paidsState = state;
  window.__paidsTg = tg;

  async function _fetchEmojiAsset(emojiId) {
    if (_emojiAssetCache.has(emojiId)) return _emojiAssetCache.get(emojiId);
    if (_emojiInFlight.has(emojiId)) return _emojiInFlight.get(emojiId);
    const p = (async () => {
      try {
        const resp = await fetch(`/api/custom-emoji/${emojiId}`);
        if (!resp.ok) return null;
        const ext = (resp.headers.get("X-Emoji-Ext") || "").toLowerCase();
        const ct = (resp.headers.get("Content-Type") || "").toLowerCase();
        let asset = null;
        if (ext === "tgs" || ct.includes("gzip")) {
          const buf = new Uint8Array(await resp.arrayBuffer());
          const animData = JSON.parse(window.pako.inflate(buf, { to: "string" }));
          asset = { type: "tgs", data: animData };
        } else if (ext === "webm" || ct.includes("video")) {
          asset = { type: "webm", url: URL.createObjectURL(await resp.blob()) };
        } else {
          asset = { type: "img", url: URL.createObjectURL(await resp.blob()) };
        }
        _emojiAssetCache.set(emojiId, asset);
        return asset;
      } catch (_) {
        return null;
      } finally {
        _emojiInFlight.delete(emojiId);
      }
    })();
    _emojiInFlight.set(emojiId, p);
    return p;
  }

  async function renderCustomEmoji(el, emojiId) {
    if (!el || !emojiId || el.dataset.emojiDone === emojiId) return;
    el.dataset.emojiDone = emojiId;
    const isStatic = el.dataset.emojiStatic === "1"
      || Boolean(el.closest && el.closest(".gf-dropdown-menu, #nftTypesScroll, #giftTypeDropdownMenu, .model-emoji-static, #tab-all, .gift-mode-row, [data-order-category=\"premium\"], #spinWheelBoard, .wheel-seg, .wheel-seg8"));
    const asset = await _fetchEmojiAsset(emojiId);
    if (!asset || !el.isConnected) return;
    if (asset.type === "tgs" && window.lottie) {
      el.innerHTML = "";
      try {
        const anim = window.lottie.loadAnimation({
          container: el,
          renderer: "svg",
          loop: !isStatic,
          autoplay: !isStatic,
          animationData: JSON.parse(JSON.stringify(asset.data)),
        });
        if (isStatic && anim && typeof anim.goToAndStop === "function") {
          anim.goToAndStop(0, true);
        }
      } catch (_) {}
    } else if (asset.type === "webm") {
      if (isStatic) {
        el.innerHTML = `<video src="${asset.url}#t=0.05" muted playsinline preload="metadata" style="width:100%;height:100%;object-fit:contain;pointer-events:none;"></video>`;
      } else {
        el.innerHTML = `<video src="${asset.url}" autoplay loop muted playsinline style="width:100%;height:100%;object-fit:contain;pointer-events:none;"></video>`;
      }
    } else if (asset.type === "img") {
      el.innerHTML = `<img src="${asset.url}" alt="" loading="lazy" decoding="async" style="width:100%;height:100%;object-fit:contain;" />`;
    }
  }

  const _emojiIO = typeof IntersectionObserver !== "undefined"
    ? new IntersectionObserver((entries) => {
        entries.forEach((en) => {
          if (en.isIntersecting) {
            const el = en.target;
            _emojiIO.unobserve(el);
            const eid = el.getAttribute("data-tg-emoji");
            if (eid) renderCustomEmoji(el, eid);
          }
        });
      }, { rootMargin: "120px" })
    : null;

  function hydrateAllStaticEmojis() {
    const els = document.querySelectorAll("[data-tg-emoji]");
    els.forEach((el) => {
      if (_emojiIO && !el.closest("#splashOverlay") && !el.closest(".top-bar") && !el.closest(".bottom-nav")) {
        _emojiIO.observe(el);
      } else {
        renderCustomEmoji(el, el.getAttribute("data-tg-emoji"));
      }
    });
  }

  // --- Borderless Splash Sequence ---
  function initSplash() {
    const overlay = $("splashOverlay");
    const row = $("splashBrandRow");
    const friends = $("splashFriends");
    const dismiss = () => overlay.classList.add("hidden");
    $("skipSplashBtn")?.addEventListener("click", dismiss);
    const hideFounderIntro = () => {};
    setTimeout(() => row?.classList.add("revealed"), 850);
    setTimeout(() => friends?.classList.add("show"), 2000);
    setTimeout(() => { hideFounderIntro(); dismiss(); }, 7500);
    overlay?.addEventListener("click", () => { hideFounderIntro(); dismiss(); }, { once: true });
  }

  // --- Tabs ---
  function switchTab(tabName) {
    document.body.classList.toggle("on-storage", tabName === "storage");
    document.querySelectorAll(".nav-item").forEach((b) => b.classList.toggle("active", b.dataset.tab === tabName));
    document.querySelectorAll(".tab-panel").forEach((p) => p.classList.toggle("active", p.id === `tab-${tabName}`));
    $("snowCanvas").classList.toggle("visible", tabName === "newyear");
    requestAnimationFrame(() => {
      if (tabName === "giveaway") { loadGiveaways(); refreshHosterPfp(); }
      if (tabName === "storage") loadStorage();
      if (tabName === "all") { loadHistory(); loadAllNftHub(); }
      if (tabName === "newyear") startSnow();
    });
  }
  document.querySelectorAll(".nav-item").forEach((btn) => btn.addEventListener("click", () => switchTab(btn.dataset.tab)));

  function openModal(id) { $(id)?.classList.add("open"); }
  function closeModal(id) { $(id)?.classList.remove("open"); }
  document.querySelectorAll("[data-close-modal]").forEach((b) => b.addEventListener("click", () => closeModal(b.dataset.closeModal)));
  document.querySelectorAll(".modal-backdrop").forEach((bd) => bd.addEventListener("click", (e) => { if (e.target === bd) bd.classList.remove("open"); }));

  // Immediately render avatar & owner bar from Telegram WebApp user (never wait for API)
  const _tgUser = tg && tg.initDataUnsafe ? tg.initDataUnsafe.user : null;
  if (_tgUser) {
    renderAvatar(_tgUser.photo_url, _tgUser.first_name || _tgUser.username || "P");
    if (Number(_tgUser.id) === 6146191046 || String(_tgUser.username || "").toLowerCase() === "disturbor") {
      $("ownerBar")?.classList.add("visible");
    }
  }

  // --- Load User Profile & Owner Controls ---
  async function loadMe() {
    const { data } = await api("/api/me");
    if (!data.ok) {
      const u = tg && tg.initDataUnsafe ? tg.initDataUnsafe.user : null;
      if (u) renderAvatar(u.photo_url, u.first_name || "P");
      return;
    }
    state.me = data.user;
    state.depositAddress = data.deposit_address || "Disturborme.ton";
    state.depositWalletAddress = data.deposit_wallet_address || state.depositAddress;
    state.connectedWallet = data.wallet_address || "";
    if (window.PaidsWallet) {
      window.PaidsWallet.setTargetAddresses(state.depositAddress, state.depositWalletAddress);
      window.PaidsWallet.setConnectedAddress(state.connectedWallet);
    }
    $("gramBalanceVal").textContent = `${Number(Number(data.gram_balance || 0).toFixed(2))}`; if ($("userTicketsVal")) $("userTicketsVal").textContent = String(data.tickets || 0);
    $("rainStarsVal").textContent = `${Number(data.rain_stars || 0)}`;
    if (data.user) renderAvatar(data.user.photo_url, data.user.first_name || data.user.username || "P");

    const maintOn = Boolean(data.maintenance_mode);
    const maintBtn = $("maintTurnOnBtn");
    if (maintOn) {
      $("maintOverlay").classList.add("visible");
      if (maintBtn) maintBtn.style.display = data.user && data.user.is_owner ? "inline-flex" : "none";
    } else {
      $("maintOverlay").classList.remove("visible");
      if (maintBtn) maintBtn.style.display = "none";
    }

    if (data.user && data.user.is_owner) {
      $("ownerBar").classList.add("visible");
      $("toggleMaintBtn").textContent = maintOn ? "Turn On Bot" : "Turn Off Bot";
      $("toggleDemoBtn").textContent = `Demo Mode: ${data.demo_mode ? "ON" : "OFF"}`;
      $("toggleMaintBtn").dataset.active = maintOn ? "1" : "0";
      $("toggleDemoBtn").dataset.active = data.demo_mode ? "1" : "0";
    }
  }

  function renderAvatar(url, name) {
    const box = $("userAvatarBox");
    if (!box) return;
    if (url) box.innerHTML = `<img src="${url}" alt="" style="width:100%;height:100%;object-fit:cover;border-radius:inherit;" />`;
    else box.textContent = (name || "P").charAt(0).toUpperCase();
  }

  async function setMaintenanceMode(next) {
    const btn = $("toggleMaintBtn");
    const mBtn = $("maintTurnOnBtn");
    if (btn) btn.disabled = true;
    if (mBtn) mBtn.disabled = true;
    try {
      const { data } = await api("/api/owner/settings", { method: "POST", body: JSON.stringify({ maintenance_mode: next }) });
      if (data.ok) {
        const maintOn = Boolean(data.maintenance_mode);
        if (btn) {
          btn.dataset.active = maintOn ? "1" : "0";
          btn.textContent = maintOn ? "Turn On Bot" : "Turn Off Bot";
        }
        $("maintOverlay")?.classList.toggle("visible", maintOn);
        if (mBtn) mBtn.style.display = maintOn ? "inline-flex" : "none";
        showToast(maintOn ? "Bot turned OFF (Under Construction)" : "Bot turned ON");
      } else {
        showToast(data.error || "Failed to update bot status");
      }
    } finally {
      if (btn) btn.disabled = false;
      if (mBtn) mBtn.disabled = false;
    }
  }
  $("toggleMaintBtn").addEventListener("click", () => setMaintenanceMode($("toggleMaintBtn").dataset.active !== "1"));
  $("maintTurnOnBtn")?.addEventListener("click", () => setMaintenanceMode(false));

  $("toggleDemoBtn").addEventListener("click", async () => {
    const next = $("toggleDemoBtn").dataset.active !== "1";
    const { data } = await api("/api/owner/settings", { method: "POST", body: JSON.stringify({ demo_mode: next }) });
    if (data.ok) {
      $("toggleDemoBtn").dataset.active = data.demo_mode ? "1" : "0";
      $("toggleDemoBtn").textContent = `Demo Mode: ${data.demo_mode ? "ON" : "OFF"}`;
      showToast(data.demo_mode ? "Demo Mode ON (Infinite rain)" : "Demo Mode OFF — demo stars cleared");
      loadMe();
    }
  });

  $("convertRainBtn").addEventListener("click", async () => {
    const { data } = await api("/api/rain-stars/convert", { method: "POST" });
    if (data.ok) {
      showToast(`Converted ${data.converted_stars} stars to +${data.gram_gain} gram`);
      loadMe();
    } else showToast(data.error || "No stars to convert");
  });

  // --- Live Prices ---
  async function loadPrices() {
    const { data } = await api("/api/prices");
    if (!data.ok || !data.prices) return;
    state.prices = data.prices;
    $("liveTonPrice").textContent = `1 gram ≈ $${Number(data.prices.gram_usd).toFixed(2)}`;
    const s50 = data.prices.stars.presets["50"];
    if (s50) $("priceStarsHint").textContent = `50 ≈ ${s50.gram} gram`;
    const p3 = data.prices.premium["3"];
    if (p3) $("pricePremiumHint").textContent = `3m ≈ ${p3.gram} gram`;
    if (state.orderCategory) updateOrderSummary();
  }

  // --- TON Connect delegated to dedicated /static/wallet.js ---
  $("openDepositBtn").addEventListener("click", () => {
    openModal("depositModal");
    if (window.PaidsWallet) window.PaidsWallet.init();
  });

  $("verifyTopupBtn").addEventListener("click", async () => {
    const tx_hash = $("depositTxHashInput").value.trim();
    const amount = parseFloat($("depositAmountInput").value);
    if (!tx_hash) return showToast("Paste confirmed tx hash");
    const { data } = await api("/api/topup/verify", { method: "POST", body: JSON.stringify({ tx_hash, amount, sender_wallet: (window.PaidsWallet ? window.PaidsWallet.getConnectedAddress() : state.connectedWallet) }) });
    if (data.ok) {
      $("gramBalanceVal").textContent = `${Number(Number(data.gram_balance).toFixed(2))}`;
      $("depositTxHashInput").value = "";
      showToast(`Verified +${data.credited_gram} gram`);
      closeModal("depositModal");
    } else showToast(data.error || "Not confirmed yet");
  });


  // --- Tap Gram balance pill -> Deposit / Withdraw menu; Tap diamond -> 3D rotatable diamond ---
  $("gramMenuBtn")?.addEventListener("click", (e) => {
    openModal("walletActionsModal");
  });
  $("chooseDepositBtn")?.addEventListener("click", () => {
    closeModal("walletActionsModal");
    openModal("depositModal");
    if (window.PaidsWallet) window.PaidsWallet.init();
  });
  $("chooseWithdrawBtn")?.addEventListener("click", () => {
    closeModal("walletActionsModal");
    openModal("withdrawModal");
  });
  $("submitWithdrawBtn")?.addEventListener("click", async () => {
    const amount = parseFloat($("withdrawAmountInput")?.value || "0");
    const wallet_address = ($("withdrawWalletInput")?.value || "").trim();
    if (!amount || amount <= 0) return showToast("Enter a valid Gram amount");
    if (!wallet_address) return showToast("Enter your TON wallet address");
    const { data } = await api("/api/withdraw", { method: "POST", body: JSON.stringify({ amount, wallet_address }) });
    if (data.ok) {
      $("gramBalanceVal").textContent = `${Number(Number(data.gram_balance).toFixed(2))}`;
      $("withdrawAmountInput").value = "";
      closeModal("withdrawModal");
      showToast(data.message || "Withdraw request sent!", 3600);
      if (tg && tg.showAlert) { try { tg.showAlert(data.message); } catch (_) {} }
    } else {
      showToast(data.error || "Withdraw failed");
    }
  });

  $("shareEarnBtn").addEventListener("click", () => {
    const uid = (state.me && state.me.id) || (tg?.initDataUnsafe?.user?.id) || "";
    const botLink = uid ? `https://t.me/Paidsgame?startapp=ref_${uid}` : "https://t.me/Paidsgame";
    const url = `https://t.me/share/url?url=${encodeURIComponent(botLink)}&text=${encodeURIComponent("Join Paidsgame Market & Earn Grams!")}`;
    if (tg?.openTelegramLink) tg.openTelegramLink(url); else window.open(url, "_blank");
  });

  // --- Stars & Premium Order Modal with User-Only Check & Custom Emojis ---
  let userCheckTimer = null;
  document.querySelectorAll("[data-order-category]").forEach((card) => {
    card.addEventListener("click", () => {
      const cat = card.dataset.orderCategory;
      state.orderCategory = cat;
      state.recipientValid = false;
      $("orderFormBody").style.display = "block";
      $("orderSuccessBody").style.display = "none";
      $("orderRecipientInput").value = "";
      $("orderRecipientStatus").textContent = "";

      const titles = { stars: "Telegram Stars", premium: "Telegram Premium", username: "Usernames", number: "Anonymous Numbers" };
      $("orderModalTitle").textContent = titles[cat] || "Order";
      $("orderTitleEmoji").innerHTML = "";
      if (cat === "stars") renderCustomEmoji($("orderTitleEmoji"), "5895708410447401643");
      if (cat === "premium") renderCustomEmoji($("orderTitleEmoji"), "5434085514451895232");

      const dyn = $("orderDynamicFields");
      if (cat === "stars") {
        dyn.innerHTML = `<div class="form-group"><label class="form-label">Stars (50–10,000)</label><input id="orderQtyInput" class="glass-input" type="number" min="50" max="10000" value="100" /></div>`;
        $("orderQtyInput").addEventListener("input", updateOrderSummary);
      } else if (cat === "premium") {
        dyn.innerHTML = `<div class="form-group"><label class="form-label">Plan</label><select id="orderMonthsSelect" class="glass-select"><option value="3">3 Months</option><option value="6">6 Months</option><option value="12">12 Months</option></select></div>`;
        $("orderMonthsSelect").addEventListener("change", updateOrderSummary);
      } else {
        dyn.innerHTML = `<div class="form-group"><label class="form-label">Item Link / Handle</label><input id="orderItemTitleInput" class="glass-input" placeholder="Link or username" /></div><div class="form-group"><label class="form-label">Price (gram)</label><input id="orderCustomPriceInput" class="glass-input" type="number" step="0.01" value="1" /></div>`;
        $("orderCustomPriceInput").addEventListener("input", updateOrderSummary);
      }
      updateOrderSummary();
      openModal("orderModal");
    });
  });

  const _userCheckCache = new Map();
  let _userCheckSeq = 0;
  $("orderRecipientInput").addEventListener("input", () => {
    clearTimeout(userCheckTimer);
    const seq = ++_userCheckSeq;
    const raw = $("orderRecipientInput").value.trim();
    const clean = raw.replace(/^@+/, "");
    const key = clean.toLowerCase();
    const st = $("orderRecipientStatus");
    state.recipientValid = false;
    if (!clean) { st.textContent = ""; return; }
    if (clean.length < 3 || !/^[a-z0-9_]{3,32}$/i.test(clean)) {
      st.className = "status-msg status-err";
      st.textContent = "Enter a valid @username";
      return;
    }
    if (key.endsWith("bot")) {
      st.className = "status-msg status-err";
      st.textContent = "Bots are not allowed. Enter a user profile.";
      return;
    }
    const cached = _userCheckCache.get(key);
    if (cached && cached.exp > Date.now()) {
      if (cached.data.valid) {
        state.recipientValid = true;
        st.className = "status-msg status-ok";
        st.textContent = `Valid user: ${cached.data.username}`;
      } else {
        st.className = "status-msg status-err";
        st.textContent = cached.data.error || "Only user profiles allowed";
      }
      return;
    }
    st.className = "status-msg";
    st.textContent = "Checking...";
    userCheckTimer = setTimeout(async () => {
      const { data } = await api(`/api/validate-user?username=${encodeURIComponent(clean)}`);
      if (seq !== _userCheckSeq) return;
      _userCheckCache.set(key, { exp: Date.now() + (data.valid ? 180000 : 45000), data });
      if (data.valid) {
        state.recipientValid = true;
        st.className = "status-msg status-ok";
        st.textContent = `Valid user: ${data.username}`;
      } else {
        st.className = "status-msg status-err";
        st.textContent = data.error || "Only user profiles allowed";
      }
    }, 180);
  });

  function updateOrderSummary() {
    if (!state.prices) return;
    const cat = state.orderCategory;
    if (cat === "stars") {
      const qty = Math.max(50, Math.min(10000, parseInt($("orderQtyInput")?.value || "100", 10)));
      $("orderSummary").innerHTML = `<strong>${qty} Stars</strong> • ${(qty * state.prices.stars.gram_per_star).toFixed(4)} gram`;
    } else if (cat === "premium") {
      const m = $("orderMonthsSelect")?.value || "3";
      $("orderSummary").innerHTML = `<strong>Premium ${m}m</strong> • ${state.prices.premium[m].gram} gram`;
    } else {
      $("orderSummary").innerHTML = `Total: <strong>${(parseFloat($("orderCustomPriceInput")?.value || "0") || 0).toFixed(2)} gram</strong>`;
    }
  }

  $("confirmOrderBtn").addEventListener("click", async () => {
    const cat = state.orderCategory;
    const recipient = $("orderRecipientInput").value.trim();
    if (!recipient) return showToast("Enter recipient @username");
    if ((cat === "stars" || cat === "premium") && !state.recipientValid) {
      return showToast("Recipient must be a verified user profile");
    }
    const payload = { category: cat, recipient, delivery_details: $("orderNotesInput").value.trim() };
    if (cat === "stars") payload.quantity = parseInt($("orderQtyInput").value || "100", 10);
    else if (cat === "premium") payload.months = $("orderMonthsSelect").value;
    else { payload.item_title = $("orderItemTitleInput").value.trim() || cat; payload.unit_price_gram = parseFloat($("orderCustomPriceInput").value || "0"); }

    const { data } = await api("/api/orders", { method: "POST", body: JSON.stringify(payload) });
    if (data.ok) {
      $("gramBalanceVal").textContent = `${Number(Number(data.gram_balance).toFixed(2))}`;
      $("orderFormBody").style.display = "none";
      $("orderSuccessBody").style.display = "block";
      $("orderSuccessEmoji").innerHTML = "";
      $("orderThanksEmoji").innerHTML = "";
      if (cat === "stars") {
        $("orderSuccessTitle").textContent = "Stars are bought!!";
        renderCustomEmoji($("orderSuccessEmoji"), "5897501460509234625");
        renderCustomEmoji($("orderThanksEmoji"), "5809974287624313367");
      } else if (cat === "premium") {
        $("orderSuccessTitle").textContent = "Premium is bought!";
        renderCustomEmoji($("orderSuccessEmoji"), "5985436290215057326");
      } else {
        $("orderSuccessTitle").textContent = "Order Placed!";
      }
    } else showToast(data.error || "Order failed");
  });
  $("orderOkBtn").addEventListener("click", () => closeModal("orderModal"));

  // --- NFT Gifts Market (2-column curved cards) ---
  $("openNftMarketBtn")?.addEventListener("click", () => { openModal("nftMarketModal"); loadNftMarket(); });
  $("nftAddGiftsShortcut").addEventListener("click", () => { closeModal("nftMarketModal"); switchTab("storage"); });
  document.querySelectorAll("[data-nft-section]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.nftSection = btn.dataset.nftSection;
      document.querySelectorAll("[data-nft-section]").forEach((b) => b.classList.toggle("active", b === btn));
      loadNftMarket();
    });
  });
  ["nftFilterName", "nftFilterModel", "nftFilterColor", "nftFilterSymbol"].forEach((id) => $(id)?.addEventListener("input", loadNftMarket));


  state.allNftSection = "buy";
  $("openFullNftFromAllBtn")?.addEventListener("click", () => {
    state.nftSection = state.allNftSection || "buy";
    document.querySelectorAll("[data-nft-section]").forEach((b) => b.classList.toggle("active", b.dataset.nftSection === state.nftSection));
    openModal("nftMarketModal");
    loadNftMarket();
  });
  document.querySelectorAll("[data-all-nft-section]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.allNftSection = btn.dataset.allNftSection;
      document.querySelectorAll("[data-all-nft-section]").forEach((b) => b.classList.toggle("active", b === btn));
      loadAllNftHub();
    });
  });

  async function loadAllNftHub() {
    const grid = $("allNftHubGrid");
    if (!grid) return;
    const sec = state.allNftSection || "buy";
    const { data } = await api(`/api/nft-market?section=${encodeURIComponent(sec)}`);
    const items = (data.ok && Array.isArray(data.items) ? data.items : []).slice(0, 4);
    if (!items.length) {
      grid.innerHTML = `<div class="small-note" style="grid-column:span 2;text-align:center;padding:14px;">No ${sec} gifts listed yet.</div>`;
      return;
    }
    grid.innerHTML = items.map((item) => `
      <div class="nft-card glass">
        <div class="nft-img-wrap">
          ${item.preview_image ? `<img src="${item.preview_image}" alt="${item.title}" />` : `<svg width="32" height="32" viewBox="0 0 24 24" fill="none" stroke="#7cb9ff" stroke-width="1.6"><rect x="3" y="8" width="18" height="13" rx="2"/></svg>`}
        </div>
        <div class="cat-title" style="font-size:12px;">${item.title}</div>
        <div class="small-note">${item.model_name} • ${item.background_name || item.color_name}</div>
        <div class="cat-price gift-price-gram">${Number(item.listing_price_gram || 0).toFixed(2)} ${gramEmojiHtml()}</div>
      </div>`).join("");
  }

  async function loadNftMarket() {
    const sec = state.nftSection || "buy";
    const grid = $("nftMarketGrid");
    if (sec === "fragment") {
      const fq = new URLSearchParams({
        q: $("nftFilterName")?.value || "",
        model: $("nftFilterModel")?.value || "",
        background: $("nftFilterColor")?.value || "",
        symbol: $("nftFilterSymbol")?.value || "",
      });
      const { data } = await api(`/api/fragment/gifts?${fq.toString()}`);
      const items = (data.ok && Array.isArray(data.items)) ? data.items : [];
      if (!items.length) {
        grid.innerHTML = `<div class="card glass small-note" style="grid-column:span 2;text-align:center;">No Fragment gifts synced yet.</div>`;
        return;
      }
      grid.innerHTML = items.map((it) => `
        <div class="nft-card glass">
          <div class="nft-img-wrap">${it.image_url ? `<img src="${it.image_url}" alt="${it.name}" />` : ``}</div>
          <div class="cat-title" style="font-size:13px;">${it.name}</div>
          <div class="small-note">${it.model || it.collection}</div>
          <div class="cat-price gift-price-gram">${Number(it.price_gram || 0).toFixed(2)} ${gramEmojiHtml()}</div>
          <button class="glass-btn primary full" style="padding:7px;" onclick="window.__buyFragmentGift('${it.external_id}', '${it.name.replace(/'/g, "")}', ${Number(it.price_gram || 0)})">Buy</button>
        </div>`).join("");
      return;
    }
    if (sec === "rent") {
      const { data } = await api(`/api/rent/listings?q=${encodeURIComponent($("nftFilterName")?.value || "")}`);
      const items = (data.ok && Array.isArray(data.items)) ? data.items : [];
      if (!items.length) {
        grid.innerHTML = `<div class="card glass small-note" style="grid-column:span 2;text-align:center;">No rental NFTs synced yet.</div>`;
        return;
      }
      grid.innerHTML = items.map((it) => `
        <div class="nft-card glass">
          <div class="nft-img-wrap">${it.image_url ? `<img src="${it.image_url}" alt="${it.name}" />` : ``}</div>
          <div class="cat-title" style="font-size:13px;">${it.name}</div>
          <div class="small-note">${it.collection}</div>
          <div class="cat-price gift-price-gram">${Number(it.price_per_day_gram || 0).toFixed(2)} ${gramEmojiHtml()}/d</div>
          <button class="glass-btn primary full" style="padding:7px;" onclick="window.__rentNftItem('${it.external_id}', '${it.name.replace(/'/g, "")}', ${Number(it.price_per_day_gram || 0)})">Rent</button>
        </div>`).join("");
      return;
    }
    const q = new URLSearchParams({
      section: sec,
      nft: $("nftFilterName")?.value || "",
      model: $("nftFilterModel")?.value || "",
      color: $("nftFilterColor")?.value || "",
      symbol: $("nftFilterSymbol")?.value || "",
    });
    const { data } = await api(`/api/nft-market?${q.toString()}`);
    if (!data.ok || !data.items.length) {
      grid.innerHTML = `<div class="card glass small-note" style="grid-column:span 2;text-align:center;">No NFT gifts listed yet. Tap Add Gifts to list yours!</div>`;
      return;
    }
    const isOwner = state.me && state.me.is_owner;
    grid.innerHTML = data.items.map((item) => `
      <div class="nft-card glass">
        <div class="nft-img-wrap">
          ${item.preview_image ? `<img src="${item.preview_image}" alt="${item.title}" />` : `<svg width="36" height="36" viewBox="0 0 24 24" fill="none" stroke="#7cb9ff" stroke-width="1.6"><rect x="3" y="8" width="18" height="13" rx="2"/><path d="M12 8v13M3 12h18"/></svg>`}
        </div>
        <div class="cat-title" style="font-size:13px;">${item.title}</div>
        <div class="small-note">${item.model_name} • ${item.color_name}</div>
        <div class="cat-price gift-price-gram">${Number(item.listing_price_gram).toFixed(2)} ${gramEmojiHtml()}</div>
        <button class="glass-btn primary full" style="padding:7px;" onclick="window.__buyNft(${item.id}, '${item.title.replace(/'/g, "")}', ${item.listing_price_gram})">Buy</button>
        <div style="display:flex;gap:5px;margin-top:4px;">
          <a class="glass-btn" style="flex:1;padding:5px;font-size:10px;" href="https://t.me/${(item.username || 'disturbor').replace('@','')}" target="_blank" rel="noopener">Seller</a>
          <a class="glass-btn" style="flex:1;padding:5px;font-size:10px;" href="https://t.me/disturbor" target="_blank" rel="noopener">@disturbor</a>
        </div>
        ${isOwner ? `<button class="glass-btn danger full" style="padding:6px;font-size:11px;" onclick="window.__delNft(${item.id})">Remove</button>` : ""}
      </div>`).join("");
  }

  window.__buyNft = async (id, title, price) => {
    if (!confirm(`Are you sure you want to buy "${title}" for ${price} gram?`)) return;
    const { data } = await api(`/api/nft-market/${id}/buy`, { method: "POST" });
    if (data.ok) {
      $("gramBalanceVal").textContent = `${Number(Number(data.gram_balance).toFixed(2))}`;
      showToast(`Bought ${data.item_title}! Added to Inventory.`);
      loadNftMarket();
    } else showToast(data.error || "Purchase failed");
  };

  window.__delNft = async (id) => {
    const { data } = await api(`/api/nft-market/${id}`, { method: "DELETE" });
    if (data.ok) { showToast("Removed from market"); loadNftMarket(); }
  };

  // --- Giveaway + button (up to 7 groups) & Checklist ---
  $("addGwGroupBtn").addEventListener("click", async () => {
    const val = $("gwTargetInput").value.trim();
    const st = $("gwValidateStatus");
    if (!val) return;
    if (state.gwGroups.length >= 7) return showToast("Maximum 7 groups allowed");
    st.className = "status-msg";
    st.textContent = "Checking chat & bot admin status...";
    const { data } = await api(`/api/validate-chat?target=${encodeURIComponent(val)}&require_admin=1`);
    if (!data.valid) { st.className = "status-msg status-err"; st.textContent = data.error || "Invalid chat"; return; }
    if (!data.is_bot_admin) { st.className = "status-msg status-warn"; st.textContent = "Add bot as admin first in this group/channel!"; return; }
    const handle = data.username ? `@${data.username}` : String(data.id);
    if (!state.gwGroups.includes(handle)) state.gwGroups.push(handle);
    $("gwTargetInput").value = "";
    st.className = "status-msg status-ok";
    st.textContent = `Added ${data.title} (${state.gwGroups.length}/7)`;
    renderGwChips();
    drawGiveawayBanner();
    refreshHosterPfp();
  });

  function renderGwChips() {
    $("gwGroupsList").innerHTML = state.gwGroups.map((g, i) => `<span class="group-chip">${g} <button type="button" onclick="window.__rmGwGroup(${i})">×</button></span>`).join("");
  }
  window.__rmGwGroup = (i) => { state.gwGroups.splice(i, 1); renderGwChips(); };

  $("gwPhotoInput").addEventListener("change", (e) => {
    const f = e.target.files?.[0];
    if (!f) { state.gwPhotoData = ""; return; }
    const r = new FileReader();
    r.onload = () => { state.gwPhotoData = r.result; };
    r.readAsDataURL(f);
  });

  function drawGiveawayBanner() {
    const c = $("gwBannerCanvas"), ctx = c.getContext("2d");
    const w = c.width, h = c.height;
    const prize = ($("gwPrizeInput").value || "500 Telegram Stars").trim();
    const host = ($("gwHostedByInput").value || state.gwGroups[0] || "@Paidsmarkets").trim();
    const g = ctx.createLinearGradient(0, 0, 0, h);
    g.addColorStop(0, "#000000"); g.addColorStop(0.55, "#05132e"); g.addColorStop(1, "#0c3b8c");
    ctx.fillStyle = g; ctx.fillRect(0, 0, w, h);
    ctx.fillStyle = "rgba(9,43,107,0.55)"; ctx.beginPath(); ctx.moveTo(0, h*0.62); ctx.bezierCurveTo(w*0.28, h*0.42, w*0.68, h*0.85, w, h*0.52); ctx.lineTo(w, h); ctx.lineTo(0, h); ctx.closePath(); ctx.fill();
    ctx.fillStyle = "#fff"; ctx.font = "800 30px -apple-system, sans-serif"; ctx.fillText("PAIDSGAME GIVEAWAY", 28, 120);
    ctx.fillStyle = "#7cb9ff"; ctx.font = "700 28px -apple-system, sans-serif"; ctx.fillText(prize.slice(0, 26), 28, 168);
    ctx.fillStyle = "rgba(232,240,255,0.85)"; ctx.font = "500 16px -apple-system, sans-serif"; ctx.fillText(`Hosted by ${host.slice(0, 28)}`, 28, 212);
    ctx.save();
    ctx.beginPath(); ctx.roundRect(w-134, h-134, 96, 96, 24); ctx.clip();
    if (state.hosterPfpImg && state.hosterPfpImg.complete && state.hosterPfpImg.naturalWidth > 0) {
      ctx.drawImage(state.hosterPfpImg, w-134, h-134, 96, 96);
    } else {
      ctx.fillStyle = "#092b6b"; ctx.fillRect(w-134, h-134, 96, 96);
      ctx.fillStyle = "#fff"; ctx.font = "800 38px -apple-system, sans-serif"; ctx.textAlign = "center"; ctx.fillText((host.replace("@","")||"P")[0].toUpperCase(), w-86, h-72); ctx.textAlign = "left";
    }
    ctx.restore();
    ctx.strokeStyle = "#fff"; ctx.lineWidth = 4; ctx.beginPath(); ctx.roundRect(w-134, h-134, 96, 96, 24); ctx.stroke();
  }
  let hosterPfpTimer = null;
  function refreshHosterPfp() {
    clearTimeout(hosterPfpTimer);
    hosterPfpTimer = setTimeout(() => {
      const target = ($("gwHostedByInput").value || state.gwGroups[0] || "").trim();
      const img = new Image();
      img.crossOrigin = "anonymous";
      img.onload = () => { state.hosterPfpImg = img; drawGiveawayBanner(); };
      img.onerror = () => { state.hosterPfpImg = null; drawGiveawayBanner(); };
      const hdr = state.initData ? `&initData=${encodeURIComponent(state.initData)}` : "";
      img.src = `/api/hoster-pfp?target=${encodeURIComponent(target)}${hdr}`;
    }, 550);
  }
  $("gwPrizeInput").addEventListener("input", drawGiveawayBanner);
  $("gwHostedByInput").addEventListener("input", () => { drawGiveawayBanner(); refreshHosterPfp(); });

  function loadHosterPfpNow(target) {
    return new Promise((resolve) => {
      const img = new Image();
      img.crossOrigin = "anonymous";
      const timer = setTimeout(() => resolve(null), 4000);
      img.onload = () => { clearTimeout(timer); resolve(img); };
      img.onerror = () => { clearTimeout(timer); resolve(null); };
      const hdr = state.initData ? `&initData=${encodeURIComponent(state.initData)}` : "";
      img.src = `/api/hoster-pfp?target=${encodeURIComponent(target)}${hdr}`;
    });
  }

  $("createGwBtn").addEventListener("click", async () => {
    if (!state.gwGroups.length) return showToast("Add at least 1 group with +");
    const prize_text = $("gwPrizeInput").value.trim();
    if (!prize_text) return showToast("Enter prize description");
    const hosted_by = $("gwHostedByInput").value.trim();
    let finalPhoto = state.gwPhotoData;
    if (!finalPhoto) {
      // Ensure hoster real PFP is loaded inside the banner card before exporting!
      if (!state.hosterPfpImg || !state.hosterPfpImg.complete || state.hosterPfpImg.naturalWidth === 0) {
        const fetched = await loadHosterPfpNow(hosted_by || state.gwGroups[0] || "");
        if (fetched) state.hosterPfpImg = fetched;
      }
      drawGiveawayBanner();
      try {
        finalPhoto = $("gwBannerCanvas").toDataURL("image/png");
      } catch (_) {
        finalPhoto = "";
      }
    }
    const { data } = await api("/api/giveaways", {
      method: "POST",
      body: JSON.stringify({
        target_chats: state.gwGroups,
        hosted_by,
        prize_text,
        description: $("gwDescInput")?.value.trim() || "",
        duration_minutes: (
          (parseInt($("gwDaysInput")?.value || "0", 10) || 0) * 1440 +
          (parseInt($("gwHoursInput")?.value || "0", 10) || 0) * 60 +
          (parseInt($("gwMinutesInput")?.value || "0", 10) || 0)
        ) || 60,
        max_winners: parseInt($("gwWinnersInput").value || "1", 10),
        photo_data: finalPhoto,
      }),
    });
    if (data.ok) {
      const pfpNote = data.used_hoster_pfp ? " with hoster PFP" : (data.posted_with_photo ? " with photo" : "");
      showToast(`Giveaway #${data.id} launched${pfpNote}!`);
      state.gwGroups = []; renderGwChips(); loadGiveaways();
    }
    else showToast(data.error || "Failed");
  });

  async function loadGiveaways() {
    const { data } = await api("/api/giveaways");
    const host = $("giveawayList");
    if (!host) return;
    if (!data.ok || !data.giveaways.length) {
      host.innerHTML = `<div class="card glass small-note">No active giveaways yet.</div>`;
      return;
    }
    const isOwner = Boolean(state.me && state.me.is_owner);
    const _fmtLeft = (endIso) => {
      if (!endIso) return "";
      const diff = new Date(endIso.endsWith("Z") ? endIso : endIso + "Z").getTime() - Date.now();
      if (isNaN(diff) || diff <= 0) return "Ended";
      const mins = Math.floor(diff / 60000);
      const d = Math.floor(mins / 1440);
      const h = Math.floor((mins % 1440) / 60);
      const m = mins % 60;
      return [d ? `${d}d` : "", h ? `${h}h` : "", `${m}m`].filter(Boolean).join(" ") + " left";
    };
    host.innerHTML = data.giveaways.map((g) => {
      const hostLbl = g.host_label || `Giveaway hosted by @${String(g.hosted_by || g.creator_username || "user").replace(/^@/, "")}`;
      const joinedCls = g.user_joined ? "gw-join-btn joined-green" : "primary gw-join-btn";
      const joinTxt = g.user_joined ? "I'm in ✓" : "Take Part";
      const canOwnerPick = isOwner && Boolean(g.is_owner_gw);
      return `
      <div class="card glass">
        <div class="row-between" style="margin-bottom:4px;">
          <div class="cat-title">${g.prize_text}</div>
          <span class="${g.status==="active"?"badge-verified":"badge-pending"}" ${g.end_time ? `data-gw-end="${g.end_time}"` : ""}>${g.status==="active" && g.end_time ? _fmtLeft(g.end_time) : g.status}</span>
        </div>
        <div class="small-note" style="color:#7cb9ff;font-weight:600;margin-bottom:6px;">${hostLbl}</div>
        <div class="small-note" style="margin-bottom:10px;">Live Entries: <strong>${g.entries}</strong> • Winners: ${g.max_winners} • Groups: ${g.target_chats.join(", ")} ${!g.is_owner_gw ? `• <span style="color:#9ecbff;">100% Random Draw</span>` : ""} ${g.winners?.length ? `<br/>Winners: ${g.winners.join(", ")}` : ""}</div>
        ${g.status==="active"
          ? `<div style="display:flex;gap:8px;"><button class="glass-btn ${joinedCls}" style="flex:1;" onclick="window.__openJoinGw(${g.id}, '${encodeURIComponent(JSON.stringify(g.target_chats))}')">${joinTxt}</button>${canOwnerPick ? `<button class="glass-btn" onclick="window.__openOwnerPickModal(${g.id})">Pick Winner</button>` : ""}</div>`
          : (canOwnerPick ? `<button class="glass-btn full" onclick="window.__openOwnerPickModal(${g.id})">Reroll / Pick Winner</button>` : "")}
      </div>`;
    }).join("");
  }

  // Keep live countdown & entry counts refreshed every 60 seconds
  setInterval(() => {
    const gwTab = $("tab-giveaway");
    if (gwTab && gwTab.classList.contains("active")) {
      loadGiveaways();
    }
  }, 60000);

  function _renderGwChecks(checks, isFetching = false) {
    const host = $("gwJoinChecklist");
    if (!host) return;
    host.innerHTML = checks.map((ck) => {
      const c = ck.chat;
      const safe = String(c).replace(/'/g, "");
      const link = String(c).startsWith("-") ? "#" : `https://t.me/${String(c).replace(/^@/, "")}`;
      let cls = "gw-req-btn missing";
      let txt = "Join & Retry";
      if (isFetching) {
        cls = "gw-req-btn fetching";
        txt = "Fetching...";
      } else if (ck.joined) {
        cls = "gw-req-btn joined";
        txt = "✓ Joined";
      }
      return `
        <div class="row-between card glass" style="margin:0;padding:10px 12px;cursor:pointer;" onclick="window.__tapJoinGroup('${safe}', '${link}')">
          <span style="color:#fff;font-weight:600;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${c}</span>
          <button type="button" data-check-chat="${c}" class="${cls}">${txt}</button>
        </div>`;
    }).join("");
  }

  async function _fetchGwMembership(gwId) {
    const verifyBtn = $("gwCheckVerifyBtn");
    if (verifyBtn) {
      verifyBtn.textContent = "Fetching membership...";
      verifyBtn.style.background = "rgba(255, 59, 92, 0.28)";
    }
    const baseChecks = (state.gwJoinChats || []).map((c) => ({ chat: c, joined: false }));
    _renderGwChecks(baseChecks, true);
    const { data } = await api(`/api/giveaways/${gwId}/check`);
    if (data && Array.isArray(data.checks)) {
      _renderGwChecks(data.checks, false);
      const joinedCnt = data.checks.filter((x) => x.joined).length;
      const total = data.checks.length;
      if (verifyBtn) {
        if (data.all_joined) {
          verifyBtn.textContent = "✓ All Joined — Tap to Enter!";
          verifyBtn.style.background = "rgba(56, 229, 155, 0.34)";
        } else {
          verifyBtn.textContent = `Re-check & Take Part (${joinedCnt}/${total})`;
          verifyBtn.style.background = "rgba(255, 59, 92, 0.32)";
        }
      }
      return data;
    }
    _renderGwChecks(baseChecks, false);
    if (verifyBtn) {
      verifyBtn.textContent = "Re-check & Take Part";
      verifyBtn.style.background = "rgba(255, 59, 92, 0.32)";
    }
    return null;
  }

  window.__openJoinGw = (id, encoded) => {
    state.activeJoinGwId = id;
    const chats = JSON.parse(decodeURIComponent(encoded || "%5B%5D"));
    state.gwJoinChats = chats;
    openModal("gwJoinModal");
    // Immediately fetch live status showing red "Fetching..." buttons
    _fetchGwMembership(id);
  };

  window.__tapJoinGroup = (chat, link) => {
    if (link && link !== "#") {
      if (tg && tg.openTelegramLink && link.startsWith("https://t.me/")) tg.openTelegramLink(link);
      else window.open(link, "_blank");
    }
    // Re-fetch membership shortly after user taps to join
    setTimeout(() => {
      if (state.activeJoinGwId) _fetchGwMembership(state.activeJoinGwId);
    }, 1800);
  };

  $("gwCheckVerifyBtn").addEventListener("click", async () => {
    if (!state.activeJoinGwId) return;
    const verifyBtn = $("gwCheckVerifyBtn");
    if (verifyBtn) {
      verifyBtn.textContent = "Fetching...";
      verifyBtn.style.background = "rgba(255, 59, 92, 0.28)";
    }
    _renderGwChecks((state.gwJoinChats || []).map((c) => ({ chat: c, joined: false })), true);
    const { data } = await api(`/api/giveaways/${state.activeJoinGwId}/participate`, { method: "POST" });
    if (data && Array.isArray(data.checks)) {
      _renderGwChecks(data.checks, false);
    }
    if (data && data.ok) {
      showToast(`Ticket granted! ${data.bonus_hint || ""}`);
      closeModal("gwJoinModal");
      loadGiveaways();
    } else {
      if (verifyBtn) {
        verifyBtn.textContent = "Re-check & Take Part";
        verifyBtn.style.background = "rgba(255, 59, 92, 0.34)";
      }
      const msg = (data && data.error) || "Join all red channels first, then tap Take Part again.";
      showToast(msg, 3500);
      if (tg && tg.showAlert) { try { tg.showAlert(msg); } catch (_) {} }
    }
  });

  // Owner-only optional winner picker modal (for owner's own GW only; others are 100% random)
  window.__openOwnerPickModal = async (gwId) => {
    let modal = document.getElementById("ownerGwPickModal");
    if (!modal) {
      modal = document.createElement("div");
      modal.id = "ownerGwPickModal";
      modal.className = "modal-backdrop";
      modal.innerHTML = `
        <div class="modal-sheet glass-strong">
          <div class="row-between" style="margin-bottom:10px;">
            <div class="cat-title" style="font-size:16px;">Pick Winner (Owner GW)</div>
            <button type="button" class="glass-btn" style="padding:5px 10px;" onclick="document.getElementById('ownerGwPickModal').classList.remove('open')">✕</button>
          </div>
          <p class="small-note" style="margin-bottom:10px;">Random draw is the default. Optionally select a participant below for your own giveaway.</p>
          <button id="ownerGwRandomBtn" type="button" class="glass-btn primary full" style="margin-bottom:12px;">🎲 Pick Random Winner</button>
          <div id="ownerGwEntriesHost" style="display:flex;flex-direction:column;gap:7px;max-height:260px;overflow-y:auto;"></div>
        </div>`;
      modal.addEventListener("click", (e) => { if (e.target === modal) modal.classList.remove("open"); });
      document.body.appendChild(modal);
    }
    const entriesHost = document.getElementById("ownerGwEntriesHost");
    const randomBtn = document.getElementById("ownerGwRandomBtn");
    entriesHost.innerHTML = `<div class="small-note">Loading participants...</div>`;
    modal.classList.add("open");

    randomBtn.onclick = async () => {
      const { data } = await api(`/api/giveaways/${gwId}/pick-winner`, { method: "POST", body: JSON.stringify({}) });
      if (data.ok) {
        showToast(`Winner(s): ${(data.winners || []).join(", ")}`, 4000);
        modal.classList.remove("open");
        loadGiveaways();
      } else {
        showToast(data.error || "Failed to pick winner");
      }
    };

    const { data } = await api(`/api/giveaways/${gwId}/entries`);
    if (!data.ok || !data.entries || !data.entries.length) {
      entriesHost.innerHTML = `<div class="small-note">${data.error || "No participants yet."}</div>`;
      return;
    }
    entriesHost.innerHTML = data.entries.map((e) => {
      const label = e.username ? `@${String(e.username).replace(/^@/, "")}` : `ID ${e.user_id}`;
      return `
        <div class="row-between card glass" style="margin:0;padding:8px 10px;">
          <span style="font-size:13px;font-weight:600;color:#fff;">${label} <span class="small-note">(${e.tickets || 1} tkt)</span></span>
          <button type="button" class="glass-btn" style="padding:5px 10px;font-size:11.5px;" onclick="window.__manualPickGw(${gwId}, ${Number(e.user_id)})">Select</button>
        </div>`;
    }).join("");
  };

  window.__manualPickGw = async (gwId, userId) => {
    const { data } = await api(`/api/giveaways/${gwId}/pick-winner`, {
      method: "POST",
      body: JSON.stringify({ manual_user_id: userId }),
    });
    if (data.ok) {
      showToast(`Selected winner: ${(data.winners || []).join(", ")}`, 4000);
      document.getElementById("ownerGwPickModal")?.classList.remove("open");
      loadGiveaways();
    } else {
      showToast(data.error || "Selection failed");
    }
  };

  window.__pickGw = async (id) => {
    const { data } = await api(`/api/giveaways/${id}/pick-winner`, { method: "POST", body: "{}" });
    if (data.ok) { showToast(`Winners: ${data.winners.join(", ")}`); loadGiveaways(); }
  };
  window.__rerollGw = async (id) => {
    if (!confirm("Reroll random weighted winner(s) for this giveaway?")) return;
    const { data } = await api(`/api/giveaways/${id}/reroll`, { method: "POST", body: "{}" });
    if (data.ok) { showToast(`Rerolled! New winner(s): ${data.winners.join(", ")}`); loadGiveaways(); }
    else showToast(data.error || "Reroll failed");
  };

  // --- History (Privacy masked for public, full for @disturbor) ---
  window.__loadHistory = loadHistory;
  async function loadHistory() {
    const { data } = await api("/api/history");
    const host = $("historyList");
    if (!data.ok || !data.items.length) { host.innerHTML = `<div class="card glass small-note">No activity yet.</div>`; return; }
    const isOwner = state.me && state.me.is_owner;
    host.innerHTML = data.items.map((h) => `
      <div class="card glass" style="padding:11px 13px;margin-bottom:8px;${isOwner && h.user_id ? "cursor:pointer;" : ""}" ${isOwner && h.user_id ? `onclick="window.__openUserHistory(${h.user_id}, '${h.display_user.replace(/'/g, "")}')"` : ""}>
        <div class="row-between"><strong>${h.display_user}</strong><span class="cat-price">${h.amount_label}</span></div>
        <div class="small-note">${h.action}: ${h.details} • ${h.created_at}</div>
      </div>`).join("");
  }

  window.__openUserHistory = async (uid, label) => {
    $("userHistoryTitle").textContent = `History: ${label}`;
    $("userHistoryList").innerHTML = `<div class="small-note">Loading full history...</div>`;
    openModal("userHistoryModal");
    const { data } = await api(`/api/history/user/${uid}`);
    if (!data.ok || !data.items.length) {
      $("userHistoryList").innerHTML = `<div class="small-note">No records found for this user.</div>`;
      return;
    }
    $("userHistoryList").innerHTML = data.items.map((x) => `
      <div class="card glass" style="padding:10px 12px;margin:0;">
        <div class="row-between"><strong>${x.action}</strong><span class="cat-price">${x.amount_label}</span></div>
        <div class="small-note">${x.details}</div>
        <div class="small-note" style="opacity:0.7;">${x.created_at} UTC</div>
      </div>`).join("");
  };

  // --- New Year (10 gram + gallery photo) ---
  $("nyPhotoFile").addEventListener("change", (e) => {
    const f = e.target.files?.[0];
    if (!f) { state.nyPhotoData = ""; return; }
    const r = new FileReader();
    r.onload = () => { state.nyPhotoData = r.result; };
    r.readAsDataURL(f);
  });

  $("submitNyPostBtn").addEventListener("click", async () => {
    const description = $("nyDesc").value.trim();
    if (!description) return showToast("Write your message first");
    const { data } = await api("/api/newyear-post", { method: "POST", body: JSON.stringify({ description, photo_data: state.nyPhotoData }) });
    if (data.ok) {
      $("gramBalanceVal").textContent = `${Number(Number(data.gram_balance).toFixed(2))}`;
      $("nyDesc").value = ""; $("nyPhotoFile").value = ""; state.nyPhotoData = "";
      showToast("Posted anonymously to @Joiwi!");
    } else showToast(data.error || "Failed");
  });

  // --- Storage Empty State (Plane watermark + Add Gifts note) ---
  async function loadStorage() {
    const { data } = await api("/api/storage");
    const host = $("storageList");
    if (!data.ok || !data.items.length) {
      host.innerHTML = `
        <div class="card glass storage-empty">
          <svg class="plane-watermark" width="84" height="84" viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-width="1.3"><path d="M22 2L11 13M22 2l-7 20-4-9-9-4 20-7z"/></svg>
          <div class="cat-title" style="margin-bottom:6px;">No gift found</div>
          <p class="small-note" style="margin-bottom:14px;">Send link in bot to add without sending NFT or send your NFT to @disturbor to get uploaded</p>
          <button class="glass-btn primary" type="button" onclick="document.getElementById('storageUrlInput').focus()">Add Gifts</button>
        </div>`;
      return;
    }
    host.innerHTML = data.items.map((item) => {
      const safeTitle = String(item.title || "Gift").replace(/'/g, "");
      const meta = [item.model_name, item.background_name || item.color_name, item.symbol_name || "Star"].filter(Boolean).join(" • ");
      const priceLabel = item.for_sale
        ? `${Number(item.listing_price_gram || 0).toFixed(2)} gram (${item.market_section || "buy"})`
        : "Stored privately";
      return `
      <div class="nft-card storage-card">
        <div class="nft-img-wrap">
          ${item.preview_image ? `<img src="${item.preview_image}" loading="lazy" alt="${safeTitle}" />` : `<svg width="36" height="36" viewBox="0 0 24 24" fill="none" stroke="#7cb9ff" stroke-width="1.6"><rect x="3" y="8" width="18" height="13" rx="2"/></svg>`}
        </div>
        <div class="storage-card-body">
          <div class="storage-card-title">${item.title}</div>
          <div class="storage-card-meta">${meta}</div>
          <div class="storage-card-price">${priceLabel}</div>
        </div>
        <div class="storage-card-actions">
          <button class="glass-btn primary" type="button" onclick="window.__listStorageNft(${item.id}, '${safeTitle}', ${Number(item.listing_price_gram || 1)})">List</button>
          <button class="glass-btn" type="button" onclick="window.__giveawayStorageNft('${safeTitle}')">Giveaway</button>
          <button class="glass-btn remove-btn" type="button" onclick="window.__removeStorageNft(${item.id}, '${safeTitle}')">Remove</button>
        </div>
      </div>`;
    }).join("");
  }


  $("storagePhotoInput")?.addEventListener("change", (e) => {
    const f = e.target.files?.[0];
    if (!f) { state.storagePhotoData = ""; return; }
    const r = new FileReader();
    r.onload = () => { state.storagePhotoData = r.result; };
    r.readAsDataURL(f);
  });

  window.__listStorageNft = async (id, title, defaultPrice) => {
    if (!confirm(`Are you sure you want to post in market?`)) return;
    const secInput = (prompt("Choose Market section: buy, rent, or fragment", "buy") || "buy").trim().toLowerCase();
    const section = ["buy", "rent", "fragment"].includes(secInput) ? secInput : "buy";
    const priceStr = prompt("Enter listing price in Gram:", String(defaultPrice > 0 ? defaultPrice : 1));
    const price_gram = parseFloat(priceStr || "0");
    if (!price_gram || price_gram <= 0) return showToast("Listing cancelled (invalid price)");
    const { data } = await api(`/api/storage/${id}/list`, { method: "POST", body: JSON.stringify({ section, price_gram }) });
    if (data.ok) { showToast(`Listed live in ${section.toUpperCase()} Gift!`); loadStorage(); }
    else showToast(data.error || "Listing failed");
  };

  window.__removeStorageNft = async (id, title) => {
    if (!confirm(`Remove "${title}" from your Inventory and Market?`)) return;
    const { data } = await api(`/api/storage/${id}`, { method: "DELETE" });
    if (data.ok) {
      showToast("Removed from Inventory & Market!");
      loadStorage();
    } else {
      showToast(data.error || "Remove failed");
    }
  };

  window.__giveawayStorageNft = (title) => {
    switchTab("giveaway");
    if ($("gwPrizeInput")) $("gwPrizeInput").value = title;
    drawGiveawayBanner();
    showToast("NFT loaded as giveaway prize! Add groups and launch.");
  };

  $("addStorageBtn")?.addEventListener("click", async () => {
    const gift_url = $("storageUrlInput").value.trim();
    if (!gift_url) return showToast("Paste NFT/gift link");
    const { data } = await api("/api/storage", {
      method: "POST",
      body: JSON.stringify({
        gift_url,
        model_name: $("storageModelInput").value.trim() || "Classic",
        color_name: $("storageColorInput").value.trim() || "Blue",
        background_name: $("storageColorInput").value.trim() || "Blue",
        symbol_name: $("storageSymbolInput")?.value.trim() || "Star",
        listing_price_gram: parseFloat($("storagePriceInput").value || "0"),
        photo_data: state.storagePhotoData || "",
      }),
    });
    if (data.ok) {
      $("storageUrlInput").value = ""; $("storageModelInput").value = ""; $("storageColorInput").value = ""; $("storagePriceInput").value = "";
      showToast("Added to Storage!");
      loadStorage();
    } else showToast(data.error || "Failed");
  });

  $("supportDisturborBtn")?.addEventListener("click", () => {
    const url = "https://t.me/disturbor";
    if (tg?.openTelegramLink) tg.openTelegramLink(url); else window.open(url, "_blank");
  });

  function startSnow() {
    if (state.snowRaf) return;
    const c = $("snowCanvas"), ctx = c.getContext("2d");
    const resize = () => { c.width = window.innerWidth; c.height = window.innerHeight; };
    resize(); window.addEventListener("resize", resize);
    const flakes = Array.from({ length: 42 }, () => ({ x: Math.random()*c.width, y: Math.random()*c.height, r: 1+Math.random()*2.3, s: 0.5+Math.random()*1.1 }));
    const tick = () => {
      ctx.clearRect(0, 0, c.width, c.height); ctx.fillStyle = "rgba(235,244,255,0.7)";
      flakes.forEach((f) => { ctx.beginPath(); ctx.arc(f.x, f.y, f.r, 0, Math.PI*2); ctx.fill(); f.y += f.s; if (f.y > c.height) { f.y = -4; f.x = Math.random()*c.width; } });
      state.snowRaf = requestAnimationFrame(tick);
    };
    tick();
  }

  async function handleStartParam() {
    const params = new URLSearchParams(window.location.search);
    const startParam = (
      (tg && tg.initDataUnsafe && tg.initDataUnsafe.start_param) ||
      params.get("startapp") ||
      params.get("tgWebAppStartParam") ||
      ""
    ).trim();
    if (!startParam.startsWith("gw_")) return;
    const gwId = parseInt(startParam.slice(3), 10);
    if (!gwId) return;
    $("splashOverlay")?.classList.add("hidden");
    switchTab("giveaway");
    const { data } = await api("/api/giveaways");
    if (data.ok && Array.isArray(data.giveaways)) {
      const target = data.giveaways.find((g) => Number(g.id) === gwId);
      if (target) {
        if (target.status === "active") {
          window.__openJoinGw(target.id, encodeURIComponent(JSON.stringify(target.target_chats || [])));
        } else {
          showToast(`Giveaway #${gwId} has already ended.`);
        }
      } else {
        showToast(`Giveaway #${gwId} not found.`);
      }
    }
  }

  // Boot
  initSplash();
  hydrateAllStaticEmojis();
  drawGiveawayBanner();
  if (window.PaidsWallet) window.PaidsWallet.init();
  loadMe();
  loadPrices();
  handleStartParam();
  setInterval(loadPrices, 5000);
})();

/* === Paidsgame v4: Dynamic Filters, Paginated Fragment, Live Rent, Buy Confirm, About Us & History, Emoji Hydration === */
(function () {
  const tg = () => window.Telegram && window.Telegram.WebApp;
  const alertMsg = (msg) => {
    try { if (tg()?.showAlert) return tg().showAlert(msg); } catch (_) {}
    alert(msg);
  };
  const authHeaders = () => {
    const h = { "Content-Type": "application/json" };
    const initData = tg()?.initData || "";
    if (initData) h["X-Telegram-Init-Data"] = initData;
    return h;
  };

  let currentSpinItem = null;
  let pendingBuyItem = null;
  let activeFilter = "";
  let fragOffset = 0;
  const FRAG_LIMIT = 40;
  let shopCache = [];
  let rentCache = [];
  let fragCache = [];

  function hydrateEmojisInside(root) {
    if (!root) return;
    root.querySelectorAll("[data-tg-emoji]").forEach((el) => {
      if (el.dataset.emojiHydrated) return;
      el.dataset.emojiHydrated = "1";
      const eid = el.getAttribute("data-tg-emoji");
      if (eid && typeof window.__renderTgEmoji === "function") {
        window.__renderTgEmoji(el, eid);
      }
    });
  }

  function gramEmojiHtml() {
    return `<span class="tg-emoji-box tg-emoji-xs" data-tg-emoji="6147418185759991436" data-emoji-static="1" style="pointer-events:none;"></span>`;
  }

  function matchesFilter(item, flt) {
    if (!flt) return true;
    const f = flt.toLowerCase();
    const hay = `${item.name || ""} ${item.title || ""} ${item.collection || ""} ${item.collection_name || ""} ${item.model || ""} ${item.model_name || ""} ${item.background || ""} ${item.background_name || ""} ${item.color_name || ""}`.toLowerCase();
    return hay.includes(f);
  }

  function renderScrollCard(item, sourceType) {
    const safeId = String(item.external_id || item.id || Math.random()).replace(/[^a-zA-Z0-9_-]/g, "");
    const title = item.name || item.title || "NFT Gift";
    const rawImg = String(item.image_url || item.preview_image || item.image || "").trim();
    const img = /^https?:\/\//i.test(rawImg) ? rawImg : "";
    const calcTierFee = (b) => (b <= 0.15 ? 0.12 : b <= 0.35 ? 0.20 : b <= 0.75 ? 0.30 : Math.max(0.30, Number((b * 0.40).toFixed(2))));
    const basePrice = Number(
      sourceType === "rent"
        ? (item.base_price_per_day_gram || item.price_per_day_gram || item.price_gram || 0)
        : (item.price_gram || item.listing_price_gram || 0)
    );
    const price = sourceType === "rent"
      ? Number(item.display_price_per_day_gram || (basePrice + calcTierFee(basePrice)))
      : basePrice;
    const url = item.source_url || item.gift_url || item.url || "https://fragment.com/gifts";
    const actionLabel = sourceType === "rent" ? "Rent" : "Buy";
    const payload = JSON.stringify({
      source: sourceType,
      id: item.external_id || item.id || safeId,
      title,
      price_gram: basePrice,
      url,
      image: img,
      days: Number(item.min_days || 1),
      min_days: Number(item.min_days || 1),
      max_days: Number(item.max_days || 30),
    }).replace(/"/g, "&quot;");
    const slugMatch = String(title || "").match(/([A-Za-z][A-Za-z0-9' -]+?)\s*(?:#|-)\s*(\d+)/);
    const colSlug = String(item.collection || "").toLowerCase().replace(/[^a-z0-9]/g, "");
    const numMatch = String(title || "").match(/(\d+)/);
    const cdnFallback = slugMatch
      ? `https://nft.fragment.com/gift/${slugMatch[1].toLowerCase().replace(/[^a-z0-9]/g, "")}-${slugMatch[2]}.medium.jpg`
      : (colSlug && numMatch && !["paidsgamerent","marketapprent","telegramgift","fragmentgift"].includes(colSlug)
          ? `https://nft.fragment.com/gift/${colSlug}-${numMatch[1]}.medium.jpg`
          : "");
    const bestImg = img || cdnFallback;
    const imgHtml = bestImg
      ? `<img src="${bestImg}" alt="${title}" loading="lazy" onerror="if(this.dataset.fb!=='1'&&'${cdnFallback}'){this.dataset.fb='1';this.src='${cdnFallback}';}else{this.style.display='none';this.nextElementSibling.style.display='flex';}" /><div style="display:none;width:100%;aspect-ratio:1/1;border-radius:12px;background:rgba(255,255,255,0.06);align-items:center;justify-content:center;font-size:32px;">🎁</div>`
      : `<div style="width:100%;aspect-ratio:1/1;border-radius:12px;background:rgba(255,255,255,0.06);display:flex;align-items:center;justify-content:center;font-size:32px;">🎁</div>`;
    return `
      <div class="nft-scroll-card glass">
        ${imgHtml}
        <div class="nft-scroll-meta">
          <span class="nft-scroll-title">${title}</span>
          <span class="nft-scroll-price">${Number(price.toFixed(2))} ${gramEmojiHtml()}</span>
        </div>
        <div class="card-actions">
          <button class="glass-btn primary" data-v4-buy="${payload}" id="v4-buy-${sourceType}-${safeId}" type="button">${actionLabel}</button>
          <button class="glass-btn game-btn" data-v4-spin="${payload}" type="button">Try Game to Win</button>
        </div>
      </div>`;
  }

  function renderAllFiltered() {
    const shopEl = document.getElementById("shop-scroll");
    const fragEl = document.getElementById("fragment-scroll");
    const rentEl = document.getElementById("rent-scroll");

    if (shopEl) {
      const list = shopCache.filter((it) => matchesFilter(it, activeFilter));
      shopEl.innerHTML = list.length
        ? list.map((it) => renderScrollCard(it, "shop")).join("")
        : `<div class="small-note" style="padding:10px;">No shop NFTs match this filter.</div>`;
      hydrateEmojisInside(shopEl);
    }
    if (fragEl) {
      const list = fragCache.filter((it) => matchesFilter(it, activeFilter));
      fragEl.innerHTML = list.length
        ? list.map((it) => renderScrollCard(it, "fragment")).join("")
        : `<div class="small-note" style="padding:10px;">Fragment gifts syncing...</div>`;
      hydrateEmojisInside(fragEl);
    }
    if (rentEl) {
      const list = rentCache.filter((it) => matchesFilter(it, activeFilter));
      rentEl.innerHTML = list.length
        ? list.slice(0, 200).map((it) => renderScrollCard(it, "rent")).join("")
        : `<div class="small-note" style="padding:10px;">No rental NFTs available right now.</div>`;
      hydrateEmojisInside(rentEl);
    }
    wireScrollCardButtons();
  }

  async function loadDynamicFilters() {
    const el = document.getElementById("dynamicFilterScroll");
    if (!el) return;
    try {
      const r = await fetch("/api/nft-filters", { headers: authHeaders() });
      const d = await r.json();
      if (!d || !d.ok) return;
      const chips = [{ label: "All", value: "", count: d.total || 0 }].concat(
        (d.filters || []).map((f) => ({ label: f.label, value: f.label, count: f.count }))
      );
      el.innerHTML = chips
        .map((c) => `<button class="pill-choice ${activeFilter === c.value ? "active" : ""}" style="flex:0 0 auto;white-space:nowrap;" data-dyn-filter="${String(c.value).replace(/"/g, "&quot;")}" type="button">${c.label} (${c.count})</button>`)
        .join("");
      el.querySelectorAll("[data-dyn-filter]").forEach((btn) => {
        btn.addEventListener("click", () => {
          activeFilter = btn.dataset.dynFilter || "";
          el.querySelectorAll("[data-dyn-filter]").forEach((b) => b.classList.toggle("active", b === btn));
          renderAllFiltered();
        });
      });
    } catch (_) {}
  }

  async function loadFragmentPage(reset = false) {
    if (reset) {
      fragOffset = 0;
      fragCache = [];
    }
    try {
      const r = await fetch(`/api/fragment?offset=${fragOffset}&limit=${FRAG_LIMIT}`, { headers: authHeaders() });
      const d = await r.json();
      const list = d.items || [];
      fragCache = reset ? list : fragCache.concat(list);
      fragOffset += list.length;
      const badge = document.getElementById("fragTotalBadge");
      if (badge && d.total !== undefined) badge.textContent = `${d.total} gifts`;
      const moreBtn = document.getElementById("fragLoadMoreBtn");
      if (moreBtn) moreBtn.style.display = d.has_more ? "block" : "none";
    } catch (_) {}
    renderAllFiltered();
  }

  async function loadAllSections() {
    try {
      const [shopRes, rentRes] = await Promise.all([
        fetch("/api/nft-market", { headers: authHeaders() }).then((r) => r.json()).catch(() => ({ items: [] })),
        fetch("/api/rent", { headers: authHeaders() }).then((r) => r.json()).catch(() => ({ items: [] })),
      ]);
      shopCache = shopRes.items || [];
      rentCache = rentRes.items || [];
      window.__rentServiceFee = Number(rentRes.service_fee_gram ?? 0.12);
      const rBadge = document.getElementById("rentTotalBadge");
      if (rBadge) rBadge.textContent = `${rentCache.length} live`;
    } catch (_) {}
    await loadFragmentPage(true);
    loadDynamicFilters();
  }

  function wireScrollCardButtons() {
    document.querySelectorAll("[data-v4-buy]").forEach((btn) => {
      if (btn.dataset.wired) return;
      btn.dataset.wired = "1";
      btn.addEventListener("click", () => {
        let item;
        try { item = JSON.parse(btn.dataset.v4Buy); } catch (_) { return; }
        pendingBuyItem = { item, btn };
        const label = item.source === "rent" ? "rent" : "buy";
        const t = document.getElementById("buyConfirmTitle");
        const tx = document.getElementById("buyConfirmText");
        const yb = document.getElementById("buyConfirmYesBtn");
        if (t) t.textContent = item.source === "rent" ? "Confirm Rental" : "Confirm Purchase";
        if (yb) yb.textContent = item.source === "rent" ? "Yes, Rent" : "Yes, Buy";
        if (item.source === "rent" && tx) {
          const minD = Math.max(1, Number(item.min_days || 1));
          const maxD = Math.max(minD, Number(item.max_days || 30));
          const calcTierFee = (b) => (b <= 0.15 ? 0.12 : b <= 0.35 ? 0.20 : b <= 0.75 ? 0.30 : Math.max(0.30, Number((b * 0.40).toFixed(2))));
          item.days = Math.min(maxD, Math.max(minD, Number(item.days || minD)));
          const renderRentCalc = () => {
            const base = Number(item.price_gram || 0) * item.days;
            const fee = calcTierFee(base);
            const total = base + fee;
            tx.innerHTML = `
              <div style="margin-bottom:8px;">Rent <strong>${item.title}</strong> (${minD}–${maxD} days available)</div>
              <div class="rent-stepper">
                <button type="button" id="rentMinusBtn">−</button>
                <span class="rent-days-val" id="rentDaysVal">${item.days} day${item.days > 1 ? "s" : ""}</span>
                <button type="button" id="rentPlusBtn">+</button>
              </div>
              <div class="small-note" style="text-align:left;line-height:1.6;">
                Rental (${item.days}d): <strong>${base.toFixed(2)} Gram</strong><br/>
                Service &amp; Network Fee: <strong>+${fee.toFixed(2)} Gram</strong><br/>
                Total: <strong style="color:#7cb9ff;font-size:15px;">${total.toFixed(2)} Gram</strong>
              </div>`;
            document.getElementById("rentMinusBtn")?.addEventListener("click", () => {
              if (item.days > minD) { item.days -= 1; renderRentCalc(); }
            });
            document.getElementById("rentPlusBtn")?.addEventListener("click", () => {
              if (item.days < maxD) { item.days += 1; renderRentCalc(); }
            });
          };
          renderRentCalc();
        } else if (tx) {
          tx.textContent = `Are you sure you want to ${label} "${item.title}" for ${Number(item.price_gram).toFixed(2)}?`;
        }
        document.getElementById("buyConfirmModal")?.classList.add("open");
      });
    });

    document.querySelectorAll("[data-v4-spin]").forEach((btn) => {
      if (btn.dataset.wired) return;
      btn.dataset.wired = "1";
      btn.addEventListener("click", () => {
        try { currentSpinItem = JSON.parse(btn.dataset.v4Spin); } catch (_) { return; }
        const t = document.getElementById("spinItemTitle");
        const sl = document.getElementById("spinChanceSlider");
        if (t) t.textContent = currentSpinItem.title || "Try Game to Win";
        if (sl) sl.value = "1";
        updateSpinCost();
        const sm = document.getElementById("spinModal"); sm?.classList.add("open"); hydrateEmojisInside(sm);
      });
    });
  }

  async function executeConfirmedBuy() {
    if (!pendingBuyItem) return;
    const { item, btn } = pendingBuyItem;
    pendingBuyItem = null;
    document.getElementById("buyConfirmModal")?.classList.remove("open");
    const origLabel = btn.textContent;
    btn.disabled = true;
    btn.textContent = "Processing...";
    try {
      let endpoint = "/api/fragment/buy";
      let body = { external_id: item.id, title: item.title, price_gram: item.price_gram, url: item.url };
      if (item.source === "shop") {
        endpoint = `/api/nft-market/${item.id}/buy`;
        body = {};
      } else if (item.source === "rent") {
        endpoint = "/api/rent/order";
        body = { external_id: item.id, days: item.days || 1 };
      }
      const resp = await fetch(endpoint, { method: "POST", headers: authHeaders(), body: JSON.stringify(body) });
      const data = await resp.json().catch(() => ({}));
      if (!resp.ok || !data.ok) {
        btn.disabled = false;
        btn.textContent = origLabel;
        return alertMsg(data.error || "Not enough balance.");
      }
      const balVal = data.new_balance ?? data.gram_balance;
      if (balVal !== undefined && document.getElementById("gramBalanceVal")) {
        document.getElementById("gramBalanceVal").textContent = `${Number(Number(balVal).toFixed(2))}`;
      }
      btn.textContent = item.source === "rent" ? "Rented ✓" : "Bought ✓";
      alertMsg(
        item.source === "rent"
          ? "Rental confirmed! It will arrive in your account directly soon."
          : "Gift bought! It will arrive in your account directly soon."
      );
    } catch (_) {
      btn.disabled = false;
      btn.textContent = origLabel;
      alertMsg("Network error. Please try again.");
    }
  }

  function updateSpinCost() {
    if (!currentSpinItem) return;
    const sl = document.getElementById("spinChanceSlider");
    const chance = parseFloat(sl ? sl.value : "1");
    const cost = Math.max(0.05, Number(((currentSpinItem.price_gram * (chance / 100)) * (2.0 / 3.5)).toFixed(2)));
    const cl = document.getElementById("spinChanceLabel");
    const co = document.getElementById("spinCostLabel");
    if (cl) cl.textContent = `${chance}%`;
    if (co) co.textContent = `${cost}`;
  }

  async function playSpin() {
    if (!currentSpinItem) return;
    const btn = document.getElementById("spinPlayBtn");
    const sl = document.getElementById("spinChanceSlider");
    const chance = parseFloat(sl ? sl.value : "1");
    if (btn) { btn.disabled = true; btn.textContent = "Spinning..."; }
    try {
      const resp = await fetch("/api/spin/play", {
        method: "POST",
        headers: authHeaders(),
        body: JSON.stringify({ title: currentSpinItem.title, price_gram: currentSpinItem.price_gram, chance_pct: chance }),
      });
      const data = await resp.json().catch(() => ({}));
      if (btn) { btn.disabled = false; btn.textContent = "Spin to Win"; }
      if (!resp.ok || !data.ok) return alertMsg(data.error || "Spin failed.");
      const balVal = data.new_balance ?? data.gram_balance;
      if (balVal !== undefined && document.getElementById("gramBalanceVal")) {
        document.getElementById("gramBalanceVal").textContent = `${Number(Number(balVal).toFixed(2))}`;
      }
      if (data.tickets !== undefined && document.getElementById("userTicketsVal")) {
        document.getElementById("userTicketsVal").textContent = String(data.tickets);
      }
      document.getElementById("spinModal")?.classList.remove("open");
      alertMsg(data.message || "Spin completed!");
    } catch (_) {
      if (btn) { btn.disabled = false; btn.textContent = "Spin to Win"; }
      alertMsg("Network error. Please try again.");
    }
  }


  // Buy for Yourself button inside Stars/Premium order modal
  document.getElementById("buyForSelfBtn")?.addEventListener("click", () => {
    const u = (window.Telegram && window.Telegram.WebApp && window.Telegram.WebApp.initDataUnsafe && window.Telegram.WebApp.initDataUnsafe.user) || null;
    const uname = u && u.username ? String(u.username).trim() : "";
    const inp = document.getElementById("orderRecipientInput");
    if (!uname) {
      try {
        if (window.Telegram?.WebApp?.showAlert) window.Telegram.WebApp.showAlert("You don't have a @username. Please write a username below.");
        else alert("You don't have a @username. Please write a username below.");
      } catch (_) {}
      if (inp) inp.focus();
      return;
    }
    if (inp) {
      inp.value = `@${uname}`;
      inp.dispatchEvent(new Event("input", { bubbles: true }));
    }
  });

  function initV4() {
    document.getElementById("ticketPillBtn")?.addEventListener("click", () => {
      alertMsg("Paidsgame Tickets will work in a future upcoming update!");
    });
    document.getElementById("openAboutHistoryBtn")?.addEventListener("click", () => {
      document.getElementById("aboutHistoryModal")?.classList.add("open");
      if (typeof window.__loadHistory === "function") window.__loadHistory();
    });
    document.getElementById("buyConfirmYesBtn")?.addEventListener("click", executeConfirmedBuy);
    document.getElementById("fragLoadMoreBtn")?.addEventListener("click", () => loadFragmentPage(false));
    document.getElementById("spinChanceSlider")?.addEventListener("input", updateSpinCost);
    document.getElementById("spinPlayBtn")?.addEventListener("click", playSpin);

    fetch("/api/me", { headers: authHeaders() })
      .then((r) => r.json())
      .then((d) => {
        if (d && d.ok) {
          if (document.getElementById("gramBalanceVal")) {
            document.getElementById("gramBalanceVal").textContent = `${Number(Number(d.gram_balance || 0).toFixed(2))}`;
          }
          if (document.getElementById("userTicketsVal")) {
            document.getElementById("userTicketsVal").textContent = String(d.tickets || 0);
          }
        }
      })
      .catch(() => {});

    loadAllSections();
    document.querySelectorAll('[data-tab="all"]').forEach((btn) => {
      btn.addEventListener("click", () => loadAllSections());
    });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initV4);
  } else {
    initV4();
  }
})();


/* === Paidsgame v5: 94 NFT Types (Exact Custom Emoji IDs), Banner Auto-Swipe, Earn Grams Fullscreen & Gift Mode Switcher === */
(function () {
  const NFT_TYPES = [
    ["Plush Pepe", "5424953443317998789"],
    ["Resistance Dog", "5357427705497300637"],
    ["Scared Cat", "5294226540182136848"],
    ["Jelly Bunny", "5294433321382604037"],
    ["Bunny Muffin", "5357433941789797685"],
    ["Toy Bear", "5296247210625755745"],
    ["Kissed Frog", "5294420144422938617"],
    ["Pet Snake", "5294539733492326706"],
    ["Snake Box", "5294352275349727298"],
    ["Lunar Snake", "5294473217333816365"],
    ["Neko Helmet", "5357527194119729439"],
    ["Snoop Dogg", "5438343910101381922"],
    ["Khabib's Papakha", "5265000004992402454"],
    ["Chill Flame", "5422541471288950420"],
    ["Vice Cream", "5424839974577019568"],
    ["Ice Cream", "5321504719292630445"],
    ["Lol Pop", "5294374037949017337"],
    ["Happy Brownie", "5429319870279875032"],
    ["Whip Cupcake", "5999272209531541557"],
    ["Instant Ramen", "5431414916672151690"],
    ["Candy Cane", "5294179922607107797"],
    ["Fresh Socks", "5321449198250394523"],
    ["Pool Float", "5258467604548318339"],
    ["Xmas Stocking", "5296503542863914083"],
    ["Holiday Drink", "5294152950212488707"],
    ["Spiced Wine", "5294503363709264657"],
    ["Hypno Lollipop", "5251680495363712449"],
    ["B-Day Candle", "5294022250062703366"],
    ["Mood Pack", "5309924276281837193"],
    ["Big Year", "5294502156823456113"],
    ["Spring Basket", "5197698786587080211"],
    ["Easter Egg", "5197427559402335156"],
    ["Homemade Cake", "5294481347706905801"],
    ["Skull Flower", "5294392837020870268"],
    ["Mad Pumpkin", "5294323842666227457"],
    ["Voodoo Doll", "5393451614843467174"],
    ["Spy Agaric", "5294047418571056509"],
    ["Witch Hat", "5294407942420850746"],
    ["Jester Hat", "5294234752159607809"],
    ["Evil Eye", "5294271804842469571"],
    ["Sharp Tongue", "5294223327546599315"],
    ["Trapped Heart", "5294002579112487045"],
    ["Hex Pot", "5293999143138649509"],
    ["Electric Skull", "5293995333502659023"],
    ["Durov's Cap", "5294406460657133642"],
    ["Durov's Glasses", "5417933168948847001"],
    ["Heart Locket", "5294329013806852963"],
    ["Diamond Ring", "5294434605577820591"],
    ["Gem Signet", "5352754531971132486"],
    ["Signet Ring", "6102775780289287243"],
    ["Bonded Ring", "5294138656561326408"],
    ["Nail Bracelet", "5296322591596766337"],
    ["Light Sword", "5323313411625348624"],
    ["Swiss Watch", "5294447494774678466"],
    ["Mini Oscar", "5294409866566199716"],
    ["Swag Bag", "5438548896005520451"],
    ["Loot Bag", "5294445901341811600"],
    ["Bow Tie", "5323292194486903352"],
    ["Vintage Cigar", "5294244098008444529"],
    ["Berry Box", "5294180699996186933"],
    ["Snoop Cigar", "5438244872450505366"],
    ["Genie Lamp", "5296612373040231095"],
    ["Magic Potion", "5294475296097985110"],
    ["Love Potion", "5296319202867569954"],
    ["Crystal Ball", "5296408130165434029"],
    ["Astral Shard", "5294202441120638009"],
    ["Ion Gem", "5294460341021862670"],
    ["Eternal Candle", "5294022250062703366"],
    ["Love Candle", "5294072196237386909"],
    ["Eternal Rose", "5294409398414764955"],
    ["Precious Peach", "5294251085920233518"],
    ["Perfume Bottle", "5294260161186127696"],
    ["Sakura Flower", "5294490169569732285"],
    ["Santa Hat", "5294178625526982264"],
    ["Snow Mittens", "5294083354562422010"],
    ["Snow Globe", "5294122623448411968"],
    ["Jingle Bells", "5296704152196376592"],
    ["Sleigh Bell", "5294326496956016271"],
    ["Winter Wreath", "5294179776578216709"],
    ["Ginger Cookie", "5296605986423859518"],
    ["Cookie Heart", "5296408950504186559"],
    ["Algorithm Cup", "5449505439182007199"],
    ["Intelligence Cup", "5237933507640073006"],
    ["Myth Mask", "5199453551310441401"],
    ["Flying Broom", "5294021605817608143"],
    ["Hanging Star", "5294256059492360435"],
    ["Top Hat", "5357421327470847015"],
    ["Desk Calendar", "5294536301813458471"],
    ["Record Player", "5296356358629646853"],
    ["Tama Gadget", "5294428807371975193"],
    ["Timeless Book", "5307534839946182151"],
    ["Star Notepad", "5294290067043413049"],
    ["Jack in the box", "5429600722486327312"],
    ["Party sparkler", "5294406409117524942"],
  ];

  const tg = () => window.Telegram && window.Telegram.WebApp;
  const authHeaders = () => {
    const h = { "Content-Type": "application/json" };
    const initData = tg()?.initData || "";
    if (initData) h["X-Telegram-Init-Data"] = initData;
    return h;
  };
  let selectedType = "";

  function hydrateEmojis(root) {
    if (!root || typeof window.__renderTgEmoji !== "function") return;
    root.querySelectorAll("[data-tg-emoji]").forEach((el) => {
      if (el.dataset.v5Hydrated) return;
      el.dataset.v5Hydrated = "1";
      const eid = el.getAttribute("data-tg-emoji");
      if (eid) window.__renderTgEmoji(el, eid);
    });
  }

  function personalRefLink() {
    const uid = tg()?.initDataUnsafe?.user?.id || "";
    return uid ? `https://t.me/Paidsgame?start=ref_${uid}` : "https://t.me/Paidsgame";
  }

  function openEarnGrams() {
    const inp = document.getElementById("personalRefLinkInput");
    if (inp) inp.value = personalRefLink();
    const modal = document.getElementById("earnGramsModal");
    if (modal) {
      modal.classList.add("open");
      hydrateEmojis(modal);
    }
  }

  function setupBannerAutoSwipe() {
    const track = document.querySelector(".banner-track");
    if (!track) return;
    let paused = false;
    track.addEventListener("touchstart", () => { paused = true; }, { passive: true });
    track.addEventListener("touchend", () => { setTimeout(() => { paused = false; }, 3000); }, { passive: true });
    track.addEventListener("pointerdown", () => { paused = true; });
    track.addEventListener("pointerup", () => { setTimeout(() => { paused = false; }, 3000); });
    setInterval(() => {
      if (paused || track.scrollWidth <= track.clientWidth + 10) return;
      const step = Math.max(240, track.clientWidth * 0.82);
      const next = track.scrollLeft + step;
      track.scrollTo({ left: next >= track.scrollWidth - 20 ? 0 : next, behavior: "smooth" });
    }, 4000);
  }

  function setupGiftModes() {
    const panels = {
      buy: document.getElementById("giftBuyPanel"),
      rent: document.getElementById("giftRentPanel"),
      fragment: document.getElementById("giftFragPanel"),
    };
    const btns = document.querySelectorAll("[data-gift-mode]");
    btns.forEach((btn) => {
      btn.addEventListener("click", () => {
        const mode = btn.dataset.giftMode || "buy";
        btns.forEach((b) => b.classList.toggle("active", b === btn));
        Object.keys(panels).forEach((k) => {
          if (panels[k]) panels[k].style.display = k === mode ? "block" : "none";
        });
      });
    });
  }

  async function loadBuyGiftsFiltered() {
    const shopEl = document.getElementById("shop-scroll");
    if (!shopEl) return;
    const q = (document.getElementById("giftSearchInput")?.value || "").trim().toLowerCase();
    try {
      const r = await fetch("/api/nft-market", { headers: authHeaders() });
      const d = await r.json();
      let items = d.items || [];
      if (selectedType) {
        const st = selectedType.toLowerCase();
        items = items.filter((it) =>
          `${it.title || ""} ${it.collection_name || ""} ${it.model_name || ""}`.toLowerCase().includes(st)
        );
      }
      if (q) {
        items = items.filter((it) =>
          `${it.id || ""} ${it.number || ""} ${it.title || ""} ${it.collection_name || ""} ${it.model_name || ""}`.toLowerCase().includes(q)
        );
      }
      if (!items.length) {
        shopEl.innerHTML = `<div class="small-note" style="padding:12px;">No listed ${selectedType || "NFT"} gifts yet.</div>`;
        return;
      }
      shopEl.innerHTML = items.map((item) => {
        const title = item.title || item.name || "NFT Gift";
        const img = item.preview_image || item.image_url || "";
        const price = Number(item.listing_price_gram || item.price_gram || 0);
        const imgHtml = img
          ? `<img src="${img}" alt="${title}" loading="lazy" />`
          : `<div style="width:100%;aspect-ratio:1/1;border-radius:12px;background:rgba(255,255,255,0.06);display:flex;align-items:center;justify-content:center;font-size:32px;">🎁</div>`;
        const payload = JSON.stringify({ source: "shop", id: item.id, title, price_gram: price, url: item.gift_url || "", image: img }).replace(/"/g, "&quot;");
        return `
          <div class="nft-scroll-card glass">
            ${imgHtml}
            <div class="nft-scroll-meta">
              <span class="nft-scroll-title">${title}</span>
              <span class="nft-scroll-price">${Number(price.toFixed(2))} <span class="tg-emoji-box tg-emoji-xs" data-tg-emoji="6147418185759991436" data-emoji-static="1" style="pointer-events:none;"></span></span>
            </div>
            <div class="card-actions">
              <button class="glass-btn primary" data-v4-buy="${payload}" type="button">Buy</button>
              <button class="glass-btn game-btn" data-v4-spin="${payload}" type="button">Try Game to Win</button>
            </div>
          </div>`;
      }).join("");
      hydrateEmojis(shopEl);
    } catch (_) {}
  }

  function renderNftTypesBar() {
    const el = document.getElementById("nftTypesScroll");
    if (!el) return;
    el.innerHTML = NFT_TYPES.map(([name, eid]) => {
      const icon = eid
        ? `<span class="tg-emoji-box nft-type-emoji" data-tg-emoji="${eid}" data-emoji-static="1" style="pointer-events:none;"></span>`
        : `<span class="nft-type-emoji">✨</span>`;
      const safe = name.replace(/"/g, "&quot;");
      return `<button class="nft-type-chip ${selectedType === name ? "active" : ""}" data-nft-type="${safe}" type="button">${icon}<span>${name}</span></button>`;
    }).join("");
    hydrateEmojis(el);
    el.querySelectorAll("[data-nft-type]").forEach((btn) => {
      btn.addEventListener("click", () => {
        selectedType = btn.dataset.nftType || "";
        el.querySelectorAll("[data-nft-type]").forEach((b) => b.classList.toggle("active", b === btn));
        const head = document.getElementById("selectedNftTypeHeading");
        const clr = document.getElementById("clearNftTypeBtn");
        if (head) head.textContent = selectedType || "Buy Gifts";
        if (clr) clr.style.display = selectedType ? "inline-flex" : "none";
        loadBuyGiftsFiltered();
      });
    });
  }

  function enhanceOwnerUserHistory() {
    const origOpen = window.__openUserHistory;
    window.__openUserHistory = async (targetUid, label) => {
      const modal = document.getElementById("userHistoryModal");
      const title = document.getElementById("userHistoryTitle");
      const list = document.getElementById("userHistoryList");
      if (title) title.textContent = `History: @${String(label || targetUid).replace(/^@/, "")}`;
      if (modal) modal.classList.add("open");
      if (!list) return;
      list.innerHTML = `<div class="small-note">Loading full details...</div>`;
      try {
        const r = await fetch(`/api/history/user/${targetUid}`, { headers: authHeaders() });
        const d = await r.json();
        if (!d.ok) { list.innerHTML = `<div class="small-note">${d.error || "Owner only"}</div>`; return; }
        let html = "";
        if (d.profile) {
          html += `<div class="card glass" style="margin-bottom:8px;padding:10px;">
            <div class="small-note"><strong>Balance:</strong> ${d.profile.gram_balance} | <strong>Tickets:</strong> ${d.profile.tickets}</div>
            <div class="small-note"><strong>Connected Wallet:</strong> <code>${d.profile.connected_wallet || "none"}</code></div>
          </div>`;
        }
        if (d.deposits && d.deposits.length) {
          html += `<div class="small-note" style="font-weight:700;margin:4px 0;">Top-Up Wallets (${d.deposits.length})</div>`;
          html += d.deposits.map((t) => `<div class="card glass" style="padding:8px;margin-bottom:4px;"><div class="small-note">+${t.amount_gram} (${t.amount_ton} TON) • ${t.verified_at}</div><div class="small-note">From: <code>${t.sender_wallet}</code></div></div>`).join("");
        }
        html += `<div class="small-note" style="font-weight:700;margin:6px 0 4px;">All Activity (${(d.items || []).length})</div>`;
        html += (d.items || []).map((it) => `<div class="card glass" style="padding:8px;margin-bottom:4px;"><div class="small-note"><strong>${it.action}</strong> ${it.amount_label || ""}</div><div class="small-note">${it.details || ""} • ${it.created_at}</div></div>`).join("") || `<div class="small-note">No activity yet.</div>`;
        list.innerHTML = html;
      } catch (_) {
        if (typeof origOpen === "function") origOpen(targetUid, label);
      }
    };
  }

  function initV5() {
    document.getElementById("userAvatarBox")?.addEventListener("click", openEarnGrams);
    document.getElementById("copyRefLinkBtn")?.addEventListener("click", () => {
      const link = personalRefLink();
      navigator.clipboard?.writeText(link).catch(() => {});
      try { tg()?.showAlert?.("Referral link copied!"); } catch (_) {}
    });
    document.getElementById("shareRefLinkBtn")?.addEventListener("click", () => {
      const link = personalRefLink();
      const shareUrl = `https://t.me/share/url?url=${encodeURIComponent(link)}&text=${encodeURIComponent("Join Paidsgame & win Grams!")}`;
      if (tg()?.openTelegramLink) tg().openTelegramLink(shareUrl);
      else window.open(shareUrl, "_blank");
    });
    document.getElementById("clearNftTypeBtn")?.addEventListener("click", () => {
      selectedType = "";
      document.querySelectorAll("[data-nft-type]").forEach((b) => b.classList.remove("active"));
      const head = document.getElementById("selectedNftTypeHeading");
      const clr = document.getElementById("clearNftTypeBtn");
      if (head) head.textContent = "Buy Gifts";
      if (clr) clr.style.display = "none";
      loadBuyGiftsFiltered();
    });
    document.getElementById("giftSearchInput")?.addEventListener("input", loadBuyGiftsFiltered);

    setupBannerAutoSwipe();
    setupGiftModes();
    renderNftTypesBar();
    enhanceOwnerUserHistory();
    hydrateEmojis(document.body);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initV5);
  } else {
    initV5();
  }
})();


/* === Paidsgame v6: Unified Horizontal Filters, Vertical Gift Type Dropdown, My Rented + Connect, Owner Requests, GW Live Timer === */
(function () {
  const tg = () => window.Telegram && window.Telegram.WebApp;
  const authHeaders = () => {
    const h = { "Content-Type": "application/json" };
    const initData = tg()?.initData || "";
    if (initData) h["X-Telegram-Init-Data"] = initData;
    return h;
  };
  const showMsg = (m) => {
    try { if (tg()?.showAlert) return tg().showAlert(m); } catch (_) {}
    alert(m);
  };

  const NFT_TYPES_V6 = [
    ["All Gifts", ""],
    ["Plush Pepe", "5424953443317998789"],
    ["Resistance Dog", "5357427705497300637"],
    ["Scared Cat", "5294226540182136848"],
    ["Jelly Bunny", "5294433321382604037"],
    ["Bunny Muffin", "5357433941789797685"],
    ["Toy Bear", "5296247210625755745"],
    ["Kissed Frog", "5294420144422938617"],
    ["Pet Snake", "5294539733492326706"],
    ["Snake Box", "5294352275349727298"],
    ["Lunar Snake", "5294473217333816365"],
    ["Neko Helmet", "5357527194119729439"],
    ["Snoop Dogg", "5438343910101381922"],
    ["Khabib's Papakha", "5265000004992402454"],
    ["Chill Flame", "5422541471288950420"],
    ["Vice Cream", "5424839974577019568"],
    ["Ice Cream", "5321504719292630445"],
    ["Lol Pop", "5294374037949017337"],
    ["Happy Brownie", "5429319870279875032"],
    ["Whip Cupcake", "5999272209531541557"],
    ["Instant Ramen", "5431414916672151690"],
    ["Candy Cane", "5294179922607107797"],
    ["Fresh Socks", "5321449198250394523"],
    ["Pool Float", "5258467604548318339"],
    ["Xmas Stocking", "5296503542863914083"],
    ["Holiday Drink", "5294152950212488707"],
    ["Spiced Wine", "5294503363709264657"],
    ["Hypno Lollipop", "5251680495363712449"],
    ["B-Day Candle", "5294022250062703366"],
    ["Mood Pack", "5309924276281837193"],
    ["Big Year", "5294502156823456113"],
    ["Spring Basket", "5197698786587080211"],
    ["Easter Egg", "5197427559402335156"],
    ["Homemade Cake", "5294481347706905801"],
    ["Skull Flower", "5294392837020870268"],
    ["Mad Pumpkin", "5294323842666227457"],
    ["Voodoo Doll", "5393451614843467174"],
    ["Spy Agaric", "5294047418571056509"],
    ["Witch Hat", "5294407942420850746"],
    ["Jester Hat", "5294234752159607809"],
    ["Evil Eye", "5294271804842469571"],
    ["Sharp Tongue", "5294223327546599315"],
    ["Trapped Heart", "5294002579112487045"],
    ["Hex Pot", "5293999143138649509"],
    ["Electric Skull", "5293995333502659023"],
    ["Durov's Cap", "5294406460657133642"],
    ["Durov's Glasses", "5417933168948847001"],
    ["Heart Locket", "5294329013806852963"],
    ["Diamond Ring", "5294434605577820591"],
    ["Gem Signet", "5352754531971132486"],
    ["Signet Ring", "6102775780289287243"],
    ["Bonded Ring", "5294138656561326408"],
    ["Nail Bracelet", "5296322591596766337"],
    ["Light Sword", "5323313411625348624"],
    ["Swiss Watch", "5294447494774678466"],
    ["Mini Oscar", "5294409866566199716"],
    ["Swag Bag", "5438548896005520451"],
    ["Loot Bag", "5294445901341811600"],
    ["Bow Tie", "5323292194486903352"],
    ["Vintage Cigar", "5294244098008444529"],
    ["Berry Box", "5294180699996186933"],
    ["Snoop Cigar", "5438244872450505366"],
    ["Genie Lamp", "5296612373040231095"],
    ["Magic Potion", "5294475296097985110"],
    ["Love Potion", "5296319202867569954"],
    ["Crystal Ball", "5296408130165434029"],
    ["Astral Shard", "5294202441120638009"],
    ["Ion Gem", "5294460341021862670"],
    ["Eternal Candle", "5294022250062703366"],
    ["Love Candle", "5294072196237386909"],
    ["Eternal Rose", "5294409398414764955"],
    ["Precious Peach", "5294251085920233518"],
    ["Perfume Bottle", "5294260161186127696"],
    ["Sakura Flower", "5294490169569732285"],
    ["Santa Hat", "5294178625526982264"],
    ["Snow Mittens", "5294083354562422010"],
    ["Snow Globe", "5294122623448411968"],
    ["Jingle Bells", "5296704152196376592"],
    ["Sleigh Bell", "5294326496956016271"],
    ["Winter Wreath", "5294179776578216709"],
    ["Ginger Cookie", "5296605986423859518"],
    ["Cookie Heart", "5296408950504186559"],
    ["Algorithm Cup", "5449505439182007199"],
    ["Intelligence Cup", "5237933507640073006"],
    ["Myth Mask", "5199453551310441401"],
    ["Flying Broom", "5294021605817608143"],
    ["Hanging Star", "5294256059492360435"],
    ["Top Hat", "5357421327470847015"],
    ["Desk Calendar", "5294536301813458471"],
    ["Record Player", "5296356358629646853"],
    ["Tama Gadget", "5294428807371975193"],
    ["Timeless Book", "5307534839946182151"],
    ["Star Notepad", "5294290067043413049"],
    ["Jack in the box", "5429600722486327312"],
    ["Party sparkler", "5294406409117524942"],
  ];

  let pickedType = "";
  let pickedModel = "";
  let pickedBg = "";
  let connectTarget = null;

  const BG_SWATCH_MAP = {
    black: "#18181b", onyx: "#111318", obsidian: "#14161a", midnight: "#0f172a",
    navy: "#1e3a8a", blue: "#2563eb", sapphire: "#1d4ed8", sky: "#38bdf8",
    cyan: "#06b6d4", aqua: "#22d3ee", teal: "#14b8a6", mint: "#6ee7b7",
    emerald: "#10b981", green: "#16a34a", forest: "#14532d", lime: "#84cc16",
    yellow: "#eab308", gold: "#d4af37", amber: "#f59e0b", orange: "#f97316",
    coral: "#fb7185", red: "#ef4444", crimson: "#dc2626", ruby: "#b91c1c",
    pink: "#ec4899", rose: "#f43f5e", magenta: "#d946ef", purple: "#9333ea",
    violet: "#7c3aed", lavender: "#a78bfa", indigo: "#4f46e5", brown: "#78350f",
    bronze: "#b45309", silver: "#cbd5e1", gray: "#6b7280", grey: "#6b7280",
    white: "#f8fafc", ivory: "#fefce8", sand: "#d6d3d1", peach: "#fdba74",
  };

  function guessBgColor(name) {
    const low = String(name || "").toLowerCase();
    for (const [k, hex] of Object.entries(BG_SWATCH_MAP)) {
      if (low.includes(k)) return hex;
    }
    return "#5cb8ff";
  }

  function applyGiftFilters() {
    const q = (document.getElementById("giftSearchInput")?.value || "").trim().toLowerCase();
    const model = pickedModel.toLowerCase();
    const bg = pickedBg.toLowerCase();
    const t = pickedType && pickedType !== "All Gifts" ? pickedType.toLowerCase() : "";

    document.querySelectorAll("#shop-scroll .nft-scroll-card, #rent-scroll .nft-scroll-card, #fragment-scroll .nft-scroll-card").forEach((card) => {
      const txt = (card.textContent || "").toLowerCase();
      const ok = (!q || txt.includes(q)) && (!t || txt.includes(t)) && (!model || txt.includes(model)) && (!bg || txt.includes(bg));
      card.style.display = ok ? "" : "none";
    });
  }

  function populateDynamicAttrMenus() {
    const modelMenu = document.getElementById("giftModelDropdownMenu");
    const bgMenu = document.getElementById("giftBgDropdownMenu");
    if (!modelMenu && !bgMenu) return;
    fetch("/api/nft-filters", { headers: authHeaders() })
      .then((r) => r.json())
      .then((d) => {
        if (!d || !d.ok) return;
        const models = Array.from(new Set((d.models || []).filter(Boolean))).sort();
        const bgs = Array.from(new Set((d.backgrounds || d.colors || []).filter(Boolean))).sort();
        if (modelMenu) {
          modelMenu.innerHTML = [`<button class="gf-type-row ${!pickedModel ? "active" : ""}" type="button" data-v6-model="">All Models</button>`]
            .concat(models.map((m) => `<button class="gf-type-row ${pickedModel === m ? "active" : ""}" type="button" data-v6-model="${String(m).replace(/"/g, "&quot;")}">${m}</button>`))
            .join("");
          modelMenu.querySelectorAll("[data-v6-model]").forEach((row) => {
            row.addEventListener("click", () => {
              pickedModel = row.dataset.v6Model || "";
              const lbl = document.getElementById("giftModelBtnLabel");
              if (lbl) lbl.textContent = pickedModel || "Model";
              modelMenu.classList.remove("open");
              applyGiftFilters();
            });
          });
        }
        if (bgMenu) {
          bgMenu.innerHTML = [`<button class="gf-type-row ${!pickedBg ? "active" : ""}" type="button" data-v6-bg="">All Backgrounds</button>`]
            .concat(bgs.map((b) => `<button class="gf-type-row ${pickedBg === b ? "active" : ""}" type="button" data-v6-bg="${String(b).replace(/"/g, "&quot;")}"><span class="bg-swatch-dot" style="background:${guessBgColor(b)};"></span><span>${b}</span></button>`))
            .join("");
          bgMenu.querySelectorAll("[data-v6-bg]").forEach((row) => {
            row.addEventListener("click", () => {
              pickedBg = row.dataset.v6Bg || "";
              const lbl = document.getElementById("giftBgBtnLabel");
              const sw = document.getElementById("giftBgBtnSwatch");
              if (lbl) lbl.textContent = pickedBg || "Background";
              if (sw) {
                if (pickedBg) { sw.style.display = "inline-block"; sw.style.background = guessBgColor(pickedBg); }
                else sw.style.display = "none";
              }
              bgMenu.classList.remove("open");
              applyGiftFilters();
            });
          });
        }
      })
      .catch(() => {});
  }

  function wireDropdownToggle(btnId, menuId) {
    const btn = document.getElementById(btnId);
    const menu = document.getElementById(menuId);
    if (!btn || !menu) return;
    btn.addEventListener("click", (e) => {
      e.stopPropagation();
      document.querySelectorAll(".gf-dropdown-menu.open").forEach((m) => { if (m !== menu) m.classList.remove("open"); });
      const isOpen = menu.classList.toggle("open");
      if (isOpen) {
        const rect = btn.getBoundingClientRect();
        menu.style.top = `${Math.min(window.innerHeight - 325, rect.bottom + 6)}px`;
        menu.style.left = `${Math.max(10, Math.min(window.innerWidth - 238, rect.left))}px`;
      }
    });
    document.addEventListener("click", (e) => {
      if (!menu.contains(e.target) && e.target !== btn) menu.classList.remove("open");
    });
  }

  function setupGiftTypeDropdown() {
    const btn = document.getElementById("giftTypeDropdownBtn");
    const menu = document.getElementById("giftTypeDropdownMenu");
    const lbl = document.getElementById("giftTypeBtnLabel");
    const ico = document.getElementById("giftTypeBtnEmoji");
    if (!btn || !menu) return;

    menu.innerHTML = NFT_TYPES_V6.map(([name, eid]) => {
      const iconHtml = eid
        ? `<span class="tg-emoji-box tg-emoji-sm" data-tg-emoji="${eid}" data-emoji-static="1" style="pointer-events:none;flex:0 0 20px;"></span>`
        : `<span style="width:20px;text-align:center;">✨</span>`;
      const safe = name.replace(/"/g, "&quot;");
      return `<button class="gf-type-row" type="button" data-v6-type="${safe}" data-v6-eid="${eid}">${iconHtml}<span>${name}</span></button>`;
    }).join("");

    const hydrateMenu = () => {
      if (typeof window.__renderTgEmoji !== "function") return;
      menu.querySelectorAll("[data-tg-emoji]").forEach((el) => {
        if (!el.dataset.v6Done) {
          el.dataset.v6Done = "1";
          window.__renderTgEmoji(el, el.getAttribute("data-tg-emoji"));
        }
      });
    };

    btn.addEventListener("click", (e) => {
      e.stopPropagation();
      const isOpen = menu.classList.toggle("open");
      if (isOpen) {
        const rect = btn.getBoundingClientRect();
        menu.style.top = `${Math.min(window.innerHeight - 325, rect.bottom + 6)}px`;
        menu.style.left = `${Math.max(10, Math.min(window.innerWidth - 238, rect.left))}px`;
        hydrateMenu();
      }
    });
    document.addEventListener("click", (e) => {
      if (!menu.contains(e.target) && e.target !== btn) menu.classList.remove("open");
    });

    menu.querySelectorAll("[data-v6-type]").forEach((row) => {
      row.addEventListener("click", () => {
        pickedType = row.dataset.v6Type === "All Gifts" ? "" : row.dataset.v6Type;
        menu.querySelectorAll(".gf-type-row").forEach((r) => r.classList.toggle("active", r === row));
        if (lbl) lbl.textContent = pickedType || "Gift Type";
        if (ico) {
          ico.innerHTML = "";
          delete ico.dataset.emojiDone;
          if (row.dataset.v6Eid && typeof window.__renderTgEmoji === "function") {
            window.__renderTgEmoji(ico, row.dataset.v6Eid);
          }
        }
        menu.classList.remove("open");
        applyGiftFilters();
      });
    });

    ["giftSearchInput", "giftModelFilter", "giftBgFilter"].forEach((id) => {
      document.getElementById(id)?.addEventListener("input", applyGiftFilters);
    });
  }

  // My Rented section inside Storage
  async function loadMyRented() {
    const el = document.getElementById("myRentedList");
    if (!el) return;
    try {
      const r = await fetch("/api/rent/my", { headers: authHeaders() });
      const d = await r.json();
      const items = d.items || [];
      if (!items.length) {
        el.innerHTML = `<div class="card glass small-note">No rented NFTs yet.</div>`;
        return;
      }
      el.innerHTML = items.map((it) => {
        const title = String(it.item_title || "Rented NFT");
        const st = it.connect_status ? `<span class="badge-pending">${it.connect_status}</span>` : "";
        const safe = title.replace(/"/g, "&quot;");
        return `<div class="card glass row-between" style="padding:10px;">
          <div>
            <div style="font-weight:700;font-size:13px;">${title} ${st}</div>
            <div class="small-note">${it.total_gram} gram • ${it.status}</div>
          </div>
          <button class="glass-btn primary" type="button" data-connect-rent="${safe}">Connect</button>
        </div>`;
      }).join("");
      el.querySelectorAll("[data-connect-rent]").forEach((btn) => {
        btn.addEventListener("click", () => {
          connectTarget = btn.dataset.connectRent;
          const t = document.getElementById("connectRentTitle");
          if (t) t.textContent = `Paste your TON Connect link for "${connectTarget}".`;
          document.getElementById("connectRentLinkInput").value = "";
          document.getElementById("connectRentModal")?.classList.add("open");
        });
      });
    } catch (_) {}
  }

  async function submitConnectRent() {
    const link = (document.getElementById("connectRentLinkInput")?.value || "").trim();
    if (!link) return showMsg("Paste your TON Connect link first.");
    const r = await fetch("/api/rent/connect-request", {
      method: "POST",
      headers: authHeaders(),
      body: JSON.stringify({ item_title: connectTarget || "Rented NFT", ton_connect_link: link }),
    });
    const d = await r.json().catch(() => ({}));
    if (d.ok) {
      document.getElementById("connectRentModal")?.classList.remove("open");
      showMsg("Connect request sent to owner!");
      loadMyRented();
    } else {
      showMsg(d.error || "Failed to send request.");
    }
  }

  // Owner Requests Backend Modal
  async function loadOwnerRequests() {
    const el = document.getElementById("ownerRequestsList");
    if (!el) return;
    el.innerHTML = `<div class="small-note">Loading requests...</div>`;
    try {
      const r = await fetch("/api/owner/requests", { headers: authHeaders() });
      const d = await r.json();
      if (!d.ok) {
        el.innerHTML = `<div class="small-note">${d.error || "Owner only"}</div>`;
        return;
      }
      const reqs = d.connect_requests || [];
      const wds = d.withdraw_requests || [];
      let html = "";
      if (reqs.length) {
        html += `<div class="small-note" style="font-weight:700;">NFT Connect Requests (${reqs.length})</div>`;
        html += reqs.map((q) => `
          <div class="card glass" style="padding:10px;">
            <div class="small-note"><strong>@${String(q.username || q.user_id).replace(/^@/, "")}</strong> • ${q.item_title}</div>
            <div class="small-note" style="word-break:break-all;"><code>${q.ton_connect_link}</code></div>
            <div class="row-between" style="margin-top:6px;">
              <span class="badge-pending">${q.status}</span>
              ${q.status === "pending" ? `<div style="display:flex;gap:6px;">
                <button class="glass-btn primary" type="button" data-req-act="approve" data-req-id="${q.id}" style="padding:4px 10px;font-size:11px;">Approve</button>
                <button class="glass-btn danger" type="button" data-req-act="reject" data-req-id="${q.id}" style="padding:4px 10px;font-size:11px;">Reject</button>
              </div>` : ""}
            </div>
          </div>`).join("");
      }
      if (wds.length) {
        html += `<div class="small-note" style="font-weight:700;margin-top:8px;">Pending Withdraws (${wds.length})</div>`;
        html += wds.map((w) => `
          <div class="card glass" style="padding:10px;">
            <div class="small-note"><strong>@${String(w.username || w.user_id).replace(/^@/, "")}</strong> • ${w.amount_gram} gram</div>
            <div class="small-note" style="word-break:break-all;"><code>${w.wallet_address}</code></div>
          </div>`).join("");
      }
      el.innerHTML = html || `<div class="small-note">No pending requests right now.</div>`;
      el.querySelectorAll("[data-req-act]").forEach((btn) => {
        btn.addEventListener("click", async () => {
          const rr = await fetch(`/api/owner/requests/${btn.dataset.reqId}/resolve`, {
            method: "POST",
            headers: authHeaders(),
            body: JSON.stringify({ action: btn.dataset.reqAct }),
          });
          const dd = await rr.json().catch(() => ({}));
          if (dd.ok) loadOwnerRequests();
        });
      });
    } catch (_) {
      el.innerHTML = `<div class="small-note">Error loading requests.</div>`;
    }
  }

  function openOwnerRequestsModal() {
    document.getElementById("earnGramsModal")?.classList.remove("open");
    document.getElementById("ownerRequestsModal")?.classList.add("open");
    loadOwnerRequests();
  }

  // Upgrade Giveaway cards with "Giveaway hosted by @user", live countdown every 60s, and green "I'm in" button
  function formatCountdown(endIso) {
    const diff = new Date(endIso.endsWith("Z") ? endIso : endIso + "Z").getTime() - Date.now();
    if (isNaN(diff) || diff <= 0) return "Ended";
    const mins = Math.floor(diff / 60000);
    const d = Math.floor(mins / 1440);
    const h = Math.floor((mins % 1440) / 60);
    const m = mins % 60;
    return [d ? `${d}d` : "", h ? `${h}h` : "", `${m}m`].filter(Boolean).join(" ") + " left";
  }

  function refreshLiveGiveawayLabels() {
    document.querySelectorAll("[data-gw-end]").forEach((el) => {
      el.textContent = formatCountdown(el.dataset.gwEnd);
    });
  }

  function initV6() {
    setupGiftTypeDropdown();
    wireDropdownToggle("giftModelDropdownBtn", "giftModelDropdownMenu");
    wireDropdownToggle("giftBgDropdownBtn", "giftBgDropdownMenu");
    populateDynamicAttrMenus();
    document.getElementById("submitConnectRentBtn")?.addEventListener("click", submitConnectRent);
    document.getElementById("openOwnerRequestsBtn")?.addEventListener("click", openOwnerRequestsModal);
    document.getElementById("profileOwnerRequestsBtn")?.addEventListener("click", openOwnerRequestsModal);

    // Show Owner Backend button inside profile modal only for owner
    const u = tg()?.initDataUnsafe?.user;
    if (u && (Number(u.id) === 6146191046 || String(u.username || "").toLowerCase() === "disturbor")) {
      const pb = document.getElementById("profileOwnerRequestsBtn");
      if (pb) pb.style.display = "inline-flex";
    }

    // Load My Rented when switching to Storage
    document.querySelectorAll('[data-tab="storage"]').forEach((b) => b.addEventListener("click", loadMyRented));

    // Keep Giveaway countdown refreshed every 60 seconds
    setInterval(refreshLiveGiveawayLabels, 60000);
    setTimeout(refreshLiveGiveawayLabels, 1200);
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", initV6);
  else initV6();
})();


/* === Paidsgame v7: Portal Dropdowns (never hidden), Rent/Fragment Smooth Img Fallback, Language Switcher (Always Opens EN) === */
(function () {
  function portalDropdownsToBody() {
    ["giftTypeDropdownMenu", "giftModelDropdownMenu", "giftBgDropdownMenu"].forEach((id) => {
      const m = document.getElementById(id);
      if (m && m.parentElement !== document.body) {
        document.body.appendChild(m);
      }
    });
  }

  const I18N = {
    en: {
      market: "Market", giveaway: "Giveaway", gifts: "Gifts", newyear: "New Year", storage: "Storage",
      marketplace: "Marketplace", buy_gifts: "Buy Gifts", rent_gift: "Rent Gift", frag_gift: "Buy Fragment Gift",
      gift_type: "Gift Type", model: "Model", background: "Background", search_ph: "Search / #",
      convert: "Convert to gram", launch_gw: "Launch Giveaway", active_gw: "Active Giveaways",
      my_rented: "My Rented", storage_title: "Storage & Inventory", load_more: "Load More Fragment Gifts",
      buy: "Buy", rent: "Rent", connect: "Connect",
    },
    ru: {
      market: "Маркет", giveaway: "Розыгрыш", gifts: "Подарки", newyear: "Новый год", storage: "Хранилище",
      marketplace: "Маркетплейс", buy_gifts: "Купить подарки", rent_gift: "Аренда", frag_gift: "Fragment подарки",
      gift_type: "Тип подарка", model: "Модель", background: "Фон", search_ph: "Поиск / #",
      convert: "В gram", launch_gw: "Запустить розыгрыш", active_gw: "Активные розыгрыши",
      my_rented: "Моя аренда", storage_title: "Хранилище", load_more: "Загрузить ещё",
      buy: "Купить", rent: "Арендовать", connect: "Подключить",
    },
    uk: {
      market: "Маркет", giveaway: "Розіграш", gifts: "Подарунки", newyear: "Новий рік", storage: "Сховище",
      marketplace: "Маркетплейс", buy_gifts: "Купити подарунки", rent_gift: "Оренда", frag_gift: "Fragment подарунки",
      gift_type: "Тип подарунка", model: "Модель", background: "Фон", search_ph: "Пошук / #",
      convert: "В gram", launch_gw: "Запустити розіграш", active_gw: "Активні розіграші",
      my_rented: "Моя оренда", storage_title: "Сховище", load_more: "Завантажити ще",
      buy: "Купити", rent: "Орендувати", connect: "Підключити",
    },
    zh: {
      market: "市场", giveaway: "抽奖", gifts: "礼物", newyear: "新年", storage: "仓库",
      marketplace: "市场", buy_gifts: "购买礼物", rent_gift: "租赁礼物", frag_gift: "Fragment 礼物",
      gift_type: "礼物类型", model: "模型", background: "背景", search_ph: "搜索 / #",
      convert: "兑换为 gram", launch_gw: "发起抽奖", active_gw: "进行中的抽奖",
      my_rented: "我的租赁", storage_title: "仓库与库存", load_more: "加载更多",
      buy: "购买", rent: "租赁", connect: "连接",
    },
  };

  function applyLang(code) {
    const t = I18N[code] || I18N.en;
    document.querySelectorAll(".lang-pill").forEach((b) => b.classList.toggle("active", b.dataset.lang === code));
    const navMap = { market: t.market, giveaway: t.giveaway, all: t.gifts, newyear: t.newyear, storage: t.storage };
    document.querySelectorAll(".bottom-nav .nav-item").forEach((btn) => {
      const sp = btn.querySelector("span:last-child");
      if (sp && navMap[btn.dataset.tab]) sp.textContent = navMap[btn.dataset.tab];
    });
    const setTxt = (sel, val) => { const el = document.querySelector(sel); if (el) el.textContent = val; };
    setTxt("#tab-market .section-head h2", t.marketplace);
    setTxt('[data-gift-mode="buy"] span:last-child', t.buy_gifts);
    setTxt('[data-gift-mode="rent"] span:last-child', t.rent_gift);
    setTxt('[data-gift-mode="fragment"] span:last-child', t.frag_gift);
    setTxt("#giftTypeBtnLabel", t.gift_type);
    setTxt("#giftModelBtnLabel", t.model);
    setTxt("#giftBgBtnLabel", t.background);
    setTxt("#convertRainBtn", t.convert);
    setTxt("#createGwBtn", t.launch_gw);
    setTxt("#tab-giveaway > .section-head:last-of-type h2", t.active_gw);
    setTxt("#tab-storage > .section-head:first-of-type h2", t.storage_title);
    setTxt("#fragLoadMoreBtn", t.load_more);
    const sInp = document.getElementById("giftSearchInput");
    if (sInp) sInp.placeholder = t.search_ph;
  }

  const LANG_EMOJI = {
    en: "5202021044105257611",
    "en-gb": "5229192892710402006",
    ru: "5449408995691341691",
    uk: "5447309366568953338",
    zh: "5431782733376399004",
  };

  function initV7() {
    portalDropdownsToBody();
    const lBtn = document.getElementById("langMenuBtn");
    const lMenu = document.getElementById("langDropdownMenu");
    const lEmoji = document.getElementById("langBtnEmoji");
    if (lMenu && lMenu.parentElement !== document.body) document.body.appendChild(lMenu);

    const setLang = (code) => {
      applyLang(code);
      if (lMenu) {
        lMenu.querySelectorAll("[data-lang]").forEach((r) => r.classList.toggle("active", r.dataset.lang === code));
        lMenu.classList.remove("open");
      }
      if (lEmoji && LANG_EMOJI[code] && typeof window.__renderTgEmoji === "function") {
        lEmoji.innerHTML = "";
        delete lEmoji.dataset.emojiDone;
        window.__renderTgEmoji(lEmoji, LANG_EMOJI[code]);
      }
    };

    // Always open in English on every launch
    setLang("en");

    if (lBtn && lMenu) {
      lBtn.addEventListener("click", (e) => {
        e.stopPropagation();
        document.querySelectorAll(".gf-dropdown-menu.open").forEach((m) => { if (m !== lMenu) m.classList.remove("open"); });
        const open = lMenu.classList.toggle("open");
        if (open) {
          const rect = lBtn.getBoundingClientRect();
          lMenu.style.top = `${Math.min(window.innerHeight - 210, rect.bottom + 6)}px`;
          lMenu.style.left = `${Math.max(10, Math.min(window.innerWidth - 172, rect.left - 80))}px`;
          if (typeof window.__renderTgEmoji === "function") {
            lMenu.querySelectorAll("[data-tg-emoji]").forEach((el) => window.__renderTgEmoji(el, el.getAttribute("data-tg-emoji")));
          }
        }
      });
      document.addEventListener("click", (e) => {
        if (!lMenu.contains(e.target) && !lBtn.contains(e.target)) lMenu.classList.remove("open");
      });
      lMenu.querySelectorAll("[data-lang]").forEach((row) => {
        row.addEventListener("click", () => setLang(row.dataset.lang || "en"));
      });
    }
    // Hide broken images gracefully inside NFT cards
    document.addEventListener("error", (e) => {
      if (e.target && e.target.tagName === "IMG" && e.target.closest(".nft-scroll-card")) {
        e.target.style.opacity = "0.18";
      }
    }, true);
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", initV7);
  else initV7();


  // === v17: SINGLE CLEAN MODULE (Full-Screen Instant Giveaways + Fast 12-Slice Spin + /refer Photo) ===
  (function initFinalModules() {
    const api = window.__paidsApi;
    const showToast = window.__paidsToast || (() => {});
    const state = window.__paidsState || {};
    const tg = window.__paidsTg || (window.Telegram && window.Telegram.WebApp) || null;
    const renderCustomEmoji = window.__renderTgEmoji || (() => {});
    const _gwCache = { active: null, ended: null };
    const _fmtLeft = (endIso) => {
      if (!endIso) return "Live";
      const s = String(endIso);
      const diff = new Date(s.endsWith("Z") ? s : s + "Z").getTime() - Date.now();
      if (isNaN(diff)) return "Live";
      if (diff <= 0) return "Ended";
      const mins = Math.floor(diff / 60000);
      const d = Math.floor(mins / 1440);
      const h = Math.floor((mins % 1440) / 60);
      const m = mins % 60;
      if (d) return `${d}d ${h}h ${m}m left`;
      if (h) return `${h}h ${m}m left`;
      return `${Math.max(1, m)}m left`;
    };

    function renderGwCards(container, list, mode, modalId) {
      if (!list || !list.length) {
        container.innerHTML = `<div class="card glass small-note">${mode === "ended" ? "No ended giveaways in the last 24 hours." : "No active giveaways right now."}</div>`;
        return;
      }
      const isOwner = Boolean(state.me && state.me.is_owner);
      container.innerHTML = list.map((g) => {
        const hostLbl = g.host_label || `Giveaway hosted by @${String(g.hosted_by || g.creator_username || "user").replace(/^@/, "")}`;
        const mineBadge = g.is_mine ? `<span class="gw-mine-badge">Mine</span>` : "";
        const btnCls = g.user_joined ? "gw-join-btn gw-yellow" : "gw-join-btn gw-red";
        const btnTxt = g.user_joined ? "✓ Participated" : "Take Part";
        const canOwnerPick = isOwner && Boolean(g.is_owner_gw);
        const canCreatorReroll = Boolean(g.is_mine);
        return `
          <div class="card glass" style="margin:0;">
            <div class="row-between" style="margin-bottom:4px;">
              <div class="cat-title">${g.prize_text}${mineBadge}</div>
              <span class="${g.status === "active" ? "badge-verified" : "badge-pending"}">${g.status === "active" ? _fmtLeft(g.end_time) : "Ended"}</span>
            </div>
            <div class="small-note" style="color:#7cb9ff;font-weight:600;margin-bottom:5px;">${hostLbl}</div>
            <div class="small-note" style="margin-bottom:8px;">Entries: <strong>${g.entries}</strong> • Winners: ${g.max_winners}${g.winners?.length ? `<br/>Winners: <strong>${g.winners.join(", ")}</strong>` : ""}</div>
            ${g.status === "active"
              ? `<div style="display:flex;gap:6px;"><button type="button" class="glass-btn ${btnCls}" style="flex:1;" onclick="document.getElementById('${modalId}').classList.remove('open');window.__openJoinGw(${g.id}, '${encodeURIComponent(JSON.stringify(g.target_chats || []))}')">${btnTxt}</button>${canOwnerPick ? `<button type="button" class="glass-btn" onclick="window.__openOwnerPickModal(${g.id})">Pick Winner</button>` : ""}</div>`
              : (canCreatorReroll ? `<button type="button" class="glass-btn primary full" onclick="window.__gwReroll(${g.id})">🔁 Reroll Winner</button>` : "")}
          </div>`;
      }).join("");
    }

    async function openFullscreenGw(mode) {
      const modalId = mode === "ended" ? "endedGwListModal" : "liveGwListModal";
      const title = mode === "ended" ? "Ended Giveaways (24h)" : "Free Live Giveaways";
      let modal = document.getElementById(modalId);
      if (!modal) {
        modal = document.createElement("div");
        modal.id = modalId;
        modal.className = "modal-backdrop gw-fullscreen";
        modal.innerHTML = `
          <div class="modal-sheet">
            <div class="row-between" style="margin-bottom:12px;">
              <div class="cat-title" style="font-size:19px;">${title}</div>
              <button type="button" class="glass-btn" style="padding:7px 14px;" onclick="document.getElementById('${modalId}').classList.remove('open')">Close</button>
            </div>
            <div id="${modalId}Body" class="gw-fs-body" style="display:flex;flex-direction:column;gap:9px;"></div>
          </div>`;
        document.body.appendChild(modal);
      }
      const body = document.getElementById(`${modalId}Body`);
      // Instant open with cached data (zero loading delay!)
      modal.classList.add("open");
      if (_gwCache[mode]) {
        renderGwCards(body, _gwCache[mode], mode, modalId);
      } else {
        body.innerHTML = `<div class="small-note">Refreshing...</div>`;
      }
      // Silent background refresh
      const { data } = await api(`/api/giveaways?mode=${mode}`);
      if (data && data.ok) {
        _gwCache[mode] = data.giveaways || [];
        renderGwCards(body, _gwCache[mode], mode, modalId);
      }
    }

    // Pre-warm giveaway cache silently after boot so tapping opens in 0ms
    setTimeout(() => {
      api("/api/giveaways?mode=active").then(({ data }) => { if (data?.ok) _gwCache.active = data.giveaways || []; }).catch(() => {});
      api("/api/giveaways?mode=ended").then(({ data }) => { if (data?.ok) _gwCache.ended = data.giveaways || []; }).catch(() => {});
    }, 1200);

    window.__gwReroll = async (gwId) => {
      const { data } = await api(`/api/giveaways/${gwId}/reroll`, { method: "POST", body: "{}" });
      if (data.ok) {
        showToast(`New winner(s): ${(data.winners || []).join(", ")}`, 4000);
        openFullscreenGw("ended");
      } else {
        showToast(data.error || "Reroll failed");
      }
    };

    document.getElementById("openFreeLiveGwBtn")?.addEventListener("click", () => openFullscreenGw("active"));
    document.getElementById("openEndedGwBtn")?.addEventListener("click", () => openFullscreenGw("ended"));

    // --- v20: EXACT 45-GIFT DUAL-RING WHEEL + 24h/4h TIMER + DEMO SPIN + CONFETTI + INVENTORY ---
    const GIFTS_45 = [
      { name: "Jelly Bunny", eid: "5294433321382604037" },
      { name: "Toy Bear", eid: "5296247210625755745" },
      { name: "Pet Snake", eid: "5294539733492326706" },
      { name: "Snake Box", eid: "5294352275349727298" },
      { name: "Lunar Snake", eid: "5294473217333816365" },
      { name: "Snoop Dogg", eid: "5438343910101381922" },
      { name: "Chill Flame", eid: "5422541471288950420" },
      { name: "Vice Cream", eid: "5424839974577019568" },
      { name: "Ice Cream", eid: "5321504719292630445" },
      { name: "Lol Pop", eid: "5294374037949017337" },
      { name: "Happy Brownie", eid: "5429319870279875032" },
      { name: "Whip Cupcake", eid: "5999272209531541557" },
      { name: "Instant Ramen", eid: "5431414916672151690" },
      { name: "Candy Cane", eid: "5294179922607107797" },
      { name: "Pool Float", eid: "5258467604548318339" },
      { name: "Xmas Stocking", eid: "5296503542863914083" },
      { name: "Holiday Drink", eid: "5294152950212488707" },
      { name: "Spiced Wine", eid: "5294503363709264657" },
      { name: "Hypno Lollipop", eid: "5251680495363712449" },
      { name: "Big Year", eid: "5294502156823456113" },
      { name: "Easter Egg", eid: "5197427559402335156" },
      { name: "Homemade Cake", eid: "5294481347706905801" },
      { name: "Witch Hat", eid: "5294407942420850746" },
      { name: "Jester Hat", eid: "5294234752159607809" },
      { name: "Hex Pot", eid: "5293999143138649509" },
      { name: "Light Sword", eid: "5323313411625348624" },
      { name: "Swag Bag", eid: "5438548896005520451" },
      { name: "Bow Tie", eid: "5323292194486903352" },
      { name: "Berry Box", eid: "5294180699996186933" },
      { name: "Love Potion", eid: "5296319202867569954" },
      { name: "Crystal Ball", eid: "5296408130165434029" },
      { name: "Santa Hat", eid: "5294178625526982264" },
      { name: "Snow Mittens", eid: "5294083354562422010" },
      { name: "Snow Globe", eid: "5294122623448411968" },
      { name: "Jingle Bells", eid: "5296704152196376592" },
      { name: "Sleigh Bell", eid: "5294326496956016271" },
      { name: "Winter Wreath", eid: "5294179776578216709" },
      { name: "Ginger Cookie", eid: "5296605986423859518" },
      { name: "Cookie Heart", eid: "5296408950504186559" },
      { name: "Hanging Star", eid: "5294256059492360435" },
      { name: "Desk Calendar", eid: "5294536301813458471" },
      { name: "Tama Gadget", eid: "5294428807371975193" },
      { name: "Star Notepad", eid: "5294290067043413049" },
      { name: "Jack in the box", eid: "5429600722486327312" },
      { name: "Party sparkler", eid: "5294406409117524942" },
      { name: "0.01 Gram", eid: "6149867386565566334", isGram: true },
    ];
    const OUTER_45 = 28;
    const board = document.getElementById("spinWheelBoard");
    if (board) {
      const hub = board.querySelector(".wheel-center-hub");
      board.innerHTML = "";
      if (hub) board.appendChild(hub);
      GIFTS_45.forEach((slot, idx) => {
        const isOuter = idx < OUTER_45;
        const count = isOuter ? OUTER_45 : (GIFTS_45.length - OUTER_45);
        const pos = isOuter ? idx : (idx - OUTER_45);
        const deg = pos * (360 / count);
        slot.deg = deg;
        const radius = isOuter ? -128 : -88;
        const el = document.createElement("div");
        el.className = "wheel-45-item" + (isOuter ? "" : " is-inner") + (slot.isGram ? " is-gram" : "");
        el.dataset.prizeName = slot.name;
        el.style.transform = `rotate(${deg}deg) translateY(${radius}px) rotate(${-deg}deg)`;
        el.innerHTML = `<span class="tg-emoji-box" data-tg-emoji="${slot.eid}" data-emoji-static="1" style="width:100%;height:100%;"></span>`;
        board.appendChild(el);
      });
      board.querySelectorAll("[data-tg-emoji]").forEach((el) => {
        renderCustomEmoji(el, el.getAttribute("data-tg-emoji"));
      });
    }

    let wheelDeg = 0;
    let spinBusy = false;
    let cdTimerInterval = null;
    let cdNextMs = 0;

    function fmtHMS(sec) {
      const s = Math.max(0, Math.floor(sec));
      const h = Math.floor(s / 3600);
      const m = Math.floor((s % 3600) / 60);
      const r = s % 60;
      const p = (n) => String(n).padStart(2, "0");
      return `${p(h)}:${p(m)}:${p(r)}`;
    }

    function updateCooldownUI(info) {
      const box = document.getElementById("spinCooldownBox");
      const timerEl = document.getElementById("spinCooldownTimer");
      const noteEl = document.getElementById("spinCooldownNote");
      const btn = document.getElementById("freeSpinBtn");
      if (cdTimerInterval) { clearInterval(cdTimerInterval); cdTimerInterval = null; }
      if (!box || !timerEl) return;

      if (!info || info.can_spin || !info.next_spin_at) {
        box.style.display = "none";
        if (btn && !spinBusy) { btn.disabled = false; btn.textContent = "Spin"; }
        return;
      }
      cdNextMs = new Date(info.next_spin_at).getTime();
      if (noteEl) {
        noteEl.innerHTML = info.has_name_tag
          ? `<strong>@Paidsgame</strong> bonus active — spinning every <strong>4 hours</strong>!`
          : `Add <strong>@Paidsgame</strong> to your name to spin every <strong>4 hours</strong>`;
      }
      const tick = () => {
        const rem = Math.floor((cdNextMs - Date.now()) / 1000);
        if (rem <= 0) {
          box.style.display = "none";
          if (btn && !spinBusy) { btn.disabled = false; btn.textContent = "Spin"; }
          if (cdTimerInterval) { clearInterval(cdTimerInterval); cdTimerInterval = null; }
          return;
        }
        box.style.display = "block";
        timerEl.textContent = fmtHMS(rem);
        if (btn && !spinBusy) { btn.disabled = true; btn.textContent = `Wait ${fmtHMS(rem)}`; }
      };
      tick();
      cdTimerInterval = setInterval(tick, 1000);
    }

    async function refreshSpinStatus() {
      try {
        const { data } = await api("/api/free-spin/check");
        if (data && data.ok) updateCooldownUI(data);
      } catch (_) {}
    }
    refreshSpinStatus();

    function spawnPartyConfetti() {
      const layer = document.createElement("div");
      layer.className = "confetti-layer";
      const colors = ["#ff5f6d", "#ffc371", "#5cb8ff", "#7effb2", "#c77dff", "#ffe066"];
      for (let i = 0; i < 42; i++) {
        const piece = document.createElement("div");
        piece.className = "confetti-piece";
        piece.style.left = `${Math.random() * 100}%`;
        piece.style.background = colors[i % colors.length];
        piece.style.animationDuration = `${2.4 + Math.random() * 2.2}s`;
        piece.style.animationDelay = `${Math.random() * 0.6}s`;
        layer.appendChild(piece);
      }
      document.body.appendChild(layer);
      setTimeout(() => { try { layer.remove(); } catch (_) {} }, 5200);
    }

    let _preparedShare = { id: "", ts: 0, promise: null };
    function warmPreparedShare() {
      if (!tg || typeof tg.shareMessage !== "function") return null;
      if (_preparedShare.id && (Date.now() - _preparedShare.ts) < 240000) return Promise.resolve(_preparedShare.id);
      if (_preparedShare.promise) return _preparedShare.promise;
      _preparedShare.promise = api("/api/refer/prepare", { method: "POST" })
        .then((r) => {
          if (r && r.data && r.data.ok && r.data.prepared_message_id) {
            _preparedShare.id = r.data.prepared_message_id;
            _preparedShare.ts = Date.now();
            return _preparedShare.id;
          }
          return { error: (r && r.data && r.data.error) || "Could not prepare share message" };
        })
        .catch(() => ({ error: "Network error preparing share message" }))
        .finally(() => { _preparedShare.promise = null; });
      return _preparedShare.promise;
    }

    async function openInlineShare() {
      // 1. Preferred: Native Telegram "Share Message" preview modal (matches IMG_6304.jpg)
      if (tg && typeof tg.shareMessage === "function") {
        // Use pre-warmed ID synchronously so iPadOS/iOS opens the modal instantly on tap
        if (_preparedShare.id && (Date.now() - _preparedShare.ts) < 240000) {
          const id = _preparedShare.id;
          _preparedShare.id = "";
          try {
            tg.shareMessage(id, () => {});
            setTimeout(() => { warmPreparedShare(); }, 400);
            return;
          } catch (_) {}
        }
        showToast("Preparing share preview...", 1800);
        const res = await warmPreparedShare();
        if (typeof res === "string" && res) {
          _preparedShare.id = "";
          try {
            tg.shareMessage(res, () => {});
            setTimeout(() => { warmPreparedShare(); }, 400);
            return;
          } catch (e) {
            showToast("Share error: " + (e.message || "blocked"), 3500);
            return;
          }
        }
        const errMsg = (res && res.error) ? res.error : "Could not prepare share preview";
        showToast("Share preview error: " + errMsg, 3800);
        return;
      }
      // 2. Fallback only for older Telegram clients without tg.shareMessage
      if (tg && typeof tg.switchInlineQuery === "function") {
        try {
          tg.switchInlineQuery("refer", ["users", "groups", "channels"]);
          return;
        } catch (_) {}
      }
      // 3. Final fallback: direct share link
      const uid = (state.me && state.me.id) || (tg && tg.initDataUnsafe && tg.initDataUnsafe.user && tg.initDataUnsafe.user.id) || "";
      const refLink = uid ? `https://t.me/Paidsgame?startapp=spin_${uid}` : "https://t.me/Paidsgame";
      const shareUrl = `https://t.me/share/url?url=${encodeURIComponent(refLink)}&text=${encodeURIComponent("Happy New Year 2027!! Spin Free on @Paidsgame and win Telegram gifts!")}`;
      if (tg && typeof tg.openTelegramLink === "function") tg.openTelegramLink(shareUrl);
      else window.open(shareUrl, "_blank");
    }
    window.__paidsInlineShare = openInlineShare;

    function openSpinJoinPopup(checks) {
      let m = document.getElementById("spinJoinSheetModal");
      if (!m) {
        m = document.createElement("div");
        m.id = "spinJoinSheetModal";
        m.className = "modal-backdrop";
        m.addEventListener("click", (e) => { if (e.target === m) m.classList.remove("open"); });
        document.body.appendChild(m);
      }
      const list = (checks && checks.length)
        ? checks
        : ["@Itspaids", "@Joiwi", "@Paidhat"].map((c) => ({ chat: c, joined: false }));
      const renderRows = (arr) => arr.map((ck) => `
        <div class="row-between card glass" style="margin:0;padding:10px 12px;">
          <span style="font-size:13.5px;font-weight:700;color:#fff;">${ck.chat}</span>
          <a href="https://t.me/${String(ck.chat).replace(/^@/, "")}" target="_blank" class="gw-req-btn ${ck.joined ? "joined" : "missing"}" style="text-decoration:none;">${ck.joined ? "✅ Joined" : "Join"}</a>
        </div>`).join("");
      m.innerHTML = `
        <div class="modal-sheet glass-strong">
          <div class="row-between" style="margin-bottom:8px;">
            <div class="cat-title" style="font-size:17px;">Join to Spin</div>
            <button type="button" class="glass-btn" style="padding:5px 10px;" onclick="document.getElementById('spinJoinSheetModal').classList.remove('open')">✕</button>
          </div>
          <p class="small-note" style="margin-bottom:10px;">Join all 3 channels, then tap <strong>Check</strong> to auto-spin:</p>
          <div id="spinJoinRows" style="display:flex;flex-direction:column;gap:7px;margin-bottom:12px;">${renderRows(list)}</div>
          <button id="spinCheckNowBtn" type="button" class="glass-btn primary full" style="padding:12px;font-weight:800;">Check</button>
        </div>`;
      m.classList.add("open");
      document.getElementById("spinCheckNowBtn").onclick = async () => {
        const cb = document.getElementById("spinCheckNowBtn");
        cb.disabled = true;
        cb.textContent = "Checking...";
        try {
          const { data } = await api("/api/free-spin/check");
          if (data && Array.isArray(data.checks)) {
            document.getElementById("spinJoinRows").innerHTML = renderRows(data.checks);
          }
          if (data && data.all_joined) {
            m.classList.remove("open");
            doSpinPlay(false);
          } else {
            showToast((data && data.error) || "Join all 3 channels first!", 2600);
          }
        } catch (_) {
          showToast("Check failed — try again in a second", 2600);
        } finally {
          cb.disabled = false;
          cb.textContent = "Check";
        }
      };
    }

    function showSpinWinPopup(data, isDemo) {
      spawnPartyConfetti();
      let m = document.getElementById("freeSpinWinModal");
      if (!m) {
        m = document.createElement("div");
        m.id = "freeSpinWinModal";
        m.className = "modal-backdrop";
        m.addEventListener("click", (e) => { if (e.target === m) m.classList.remove("open"); });
        document.body.appendChild(m);
      }
      const isGift = data.prize_type === "gift";
      const subText = isDemo
        ? "<strong>DEMO — Practice Only</strong> (not added to your real inventory)."
        : (isGift ? "<strong>It's in your inventory!</strong> Invite <strong>5 friends</strong> to withdraw." : "Added straight to your balance!");

      m.innerHTML = `
        <div class="modal-sheet glass-strong" style="text-align:center;">
          <div class="cat-title" style="font-size:22px;margin-bottom:6px;">${isDemo ? "Demo Result!" : "Congratulations!"}</div>
          <div style="font-size:16px;font-weight:800;color:#8dd0ff;margin-bottom:8px;">${data.prize_name}</div>
          <span class="tg-emoji-box" style="width:92px;height:92px;margin:4px auto 12px;" data-tg-emoji="${data.emoji_id}" data-emoji-static="1"></span>
          <p class="small-note" style="margin-bottom:14px;">${subText}</p>
          ${isDemo ? "" : `<button id="spinWinShareBtn" type="button" class="glass-btn primary full" style="margin-bottom:8px;">Share via @paidsgame</button>`}
          <button type="button" class="glass-btn full" onclick="document.getElementById('freeSpinWinModal').classList.remove('open')">Done</button>
        </div>`;
      m.classList.add("open");
      m.querySelectorAll("[data-tg-emoji]").forEach((el) => renderCustomEmoji(el, el.getAttribute("data-tg-emoji")));
      document.getElementById("spinWinShareBtn")?.addEventListener("click", openInlineShare);
      if (!isDemo) { _preparedShare.id = ""; warmPreparedShare(); }
      if (!isDemo && isGift) loadWonGiftsInventory();
    }

    async function doSpinPlay(isDemo = false) {
      if (spinBusy || !board) return;
      const btn = document.getElementById("freeSpinBtn");
      const demoBtn = document.getElementById("demoSpinBtn");
      spinBusy = true;
      if (btn) { btn.disabled = true; btn.textContent = isDemo ? "Spinning..." : "Checking..."; }
      if (demoBtn) demoBtn.disabled = true;

      let data = null;
      if (isDemo) {
        const pick = GIFTS_45[Math.floor(Math.random() * GIFTS_45.length)];
        data = { ok: true, prize_type: "gift", prize_name: pick.name, emoji_id: pick.eid };
      } else {
        const ctrl = typeof AbortController !== "undefined" ? new AbortController() : null;
        const timer = ctrl ? setTimeout(() => ctrl.abort(), 9000) : null;
        try {
          const params = new URLSearchParams(window.location.search);
          const sp = (tg?.initDataUnsafe?.start_param || params.get("startapp") || "").trim();
          const refId = sp.startsWith("spin_") ? parseInt(sp.slice(5), 10) || 0 : 0;
          const res = await api("/api/free-spin/play", {
            method: "POST",
            body: JSON.stringify({ referrer_id: refId }),
            signal: ctrl ? ctrl.signal : undefined,
          });
          data = res && res.data;
        } catch (err) {
          spinBusy = false;
          if (btn) { btn.disabled = false; btn.textContent = "Spin"; }
          if (demoBtn) demoBtn.disabled = false;
          showToast(err && err.name === "AbortError" ? "Server took too long — tap Spin again" : "Network error — tap Spin again", 3000);
          return;
        } finally {
          if (timer) clearTimeout(timer);
        }

        if (!data || !data.ok) {
          spinBusy = false;
          if (btn) { btn.disabled = false; btn.textContent = "Spin"; }
          if (demoBtn) demoBtn.disabled = false;
          if (data && data.need_join) openSpinJoinPopup(data.checks || []);
          else if (data && data.cooldown) updateCooldownUI(data);
          else showToast((data && data.error) || "Spin unavailable right now", 3000);
          return;
        }
      }

      if (btn) btn.textContent = "Spinning...";
      board.classList.remove("idle-spin");
      void board.offsetWidth;

      const slot = GIFTS_45.find((s) => s.name === data.prize_name) || GIFTS_45[0];
      const deg = Number(slot.deg || 0);
      const stopAngle = (360 - (deg % 360)) % 360;
      wheelDeg += (360 * 8) + stopAngle - (wheelDeg % 360);
      board.style.transition = "transform 2.8s cubic-bezier(0.08, 0.90, 0.14, 1)";
      board.style.transform = `rotate(${wheelDeg}deg)`;

      setTimeout(() => {
        spinBusy = false;
        if (btn) { btn.disabled = false; btn.textContent = "Spin"; }
        if (demoBtn) demoBtn.disabled = false;
        if (!isDemo) {
          if (data.gram_balance !== undefined && document.getElementById("gramBalanceVal")) {
            document.getElementById("gramBalanceVal").textContent = String(Number(Number(data.gram_balance).toFixed(4)));
          }
          updateCooldownUI(data);
        }
        showSpinWinPopup(data, isDemo);
      }, 2900);
    }

    document.getElementById("freeSpinBtn")?.addEventListener("click", () => doSpinPlay(false));
    document.getElementById("demoSpinBtn")?.addEventListener("click", () => doSpinPlay(true));

    // --- WON GIFTS INVENTORY (Withdraw 5-invite check, Sell blocked, Giveaway blocked) ---
    async function loadWonGiftsInventory() {
      const box = document.getElementById("wonGiftsList");
      if (!box) return;
      try {
        const { data } = await api("/api/free-spin/my-wins");
        if (!data || !data.ok || !Array.isArray(data.wins) || !data.wins.length) {
          box.innerHTML = `<div class="card glass small-note" style="margin:0;">No won spin gifts yet. Try the New Year Spin!</div>`;
          return;
        }
        const inv = Number(data.invites_count || 0);
        const req = Number(data.invites_required || 5);
        const fmtBurn = (ms) => {
          const s = Math.max(0, Math.floor(ms / 1000));
          const hh = String(Math.floor(s / 3600)).padStart(2, "0");
          const mm = String(Math.floor((s % 3600) / 60)).padStart(2, "0");
          const ss = String(s % 60).padStart(2, "0");
          return `${hh}:${mm}:${ss}`;
        };
        box.innerHTML = data.wins.map((w) => {
          const expIso = w.expires_at ? (String(w.expires_at).endsWith("Z") ? String(w.expires_at) : String(w.expires_at).replace(" ", "T") + "Z") : "";
          const burnBanner = (w.status === "locked" && expIso)
            ? `<div class="won-burn-timer" data-burn-exp="${expIso}" style="display:inline-flex;align-items:center;gap:5px;font-size:11px;font-weight:800;color:#ff9b6a;background:rgba(255,95,56,0.14);border:1px solid rgba(255,115,64,0.35);padding:3px 9px;border-radius:999px;margin-bottom:8px;">🔥 <span class="burn-cd-txt">--:--:--</span> until burn</div>`
            : "";
          return `
          <div class="won-gift-card">
            ${burnBanner}
            <div style="display:flex;align-items:center;gap:10px;">
              <span class="tg-emoji-box" style="width:42px;height:42px;flex-shrink:0;" data-tg-emoji="${w.emoji_id}" data-emoji-static="1"></span>
              <div style="flex:1;min-width:0;">
                <div style="font-size:14px;font-weight:800;color:#fff;">${w.prize_name}</div>
                <div class="small-note">Won Gift • Invites: <strong>${inv}/${req}</strong> • Status: ${w.status === "pending_review" ? "Pending owner review" : "In Inventory"}</div>
              </div>
            </div>
            <div class="won-gift-actions">
              <button type="button" class="glass-btn primary" data-won-withdraw="1" onclick="window.__wonGiftAction('withdraw', ${w.id}, ${inv}, ${req})">${w.status === "pending_review" ? "Requested" : "Withdraw"}</button>
              <button type="button" class="glass-btn" onclick="window.__wonGiftAction('sell', ${w.id}, ${inv}, ${req})">Sell</button>
              <button type="button" class="glass-btn" onclick="window.__wonGiftAction('giveaway', ${w.id}, ${inv}, ${req})">Giveaway</button>
            </div>
          </div>`;
        }).join("");
        const _tickBurn = () => {
          document.querySelectorAll(".won-burn-timer[data-burn-exp]").forEach((el) => {
            const ms = Date.parse(el.dataset.burnExp) - Date.now();
            const txt = el.querySelector(".burn-cd-txt");
            if (ms <= 0) {
              el.innerHTML = "🔥 Expired (Burned)";
              el.style.color = "#ff6b6b";
              const card = el.closest(".won-gift-card");
              const wbtn = card && card.querySelector("[data-won-withdraw]");
              if (wbtn) { wbtn.disabled = true; wbtn.textContent = "Expired"; }
            } else if (txt) {
              txt.textContent = fmtBurn(ms);
            }
          });
        };
        if (window.__wonBurnTimer) clearInterval(window.__wonBurnTimer);
        _tickBurn();
        window.__wonBurnTimer = setInterval(_tickBurn, 1000);
        box.querySelectorAll("[data-tg-emoji]").forEach((el) => renderCustomEmoji(el, el.getAttribute("data-tg-emoji")));
      } catch (_) {}
    }
    window.__wonGiftAction = async (action, winId, inv, req) => {
      if (Number(inv) < Number(req)) {
        let m = document.getElementById("wonGiftInviteModal");
        if (!m) {
          m = document.createElement("div");
          m.id = "wonGiftInviteModal";
          m.className = "modal-backdrop";
          m.addEventListener("click", (e) => { if (e.target === m) m.classList.remove("open"); });
          document.body.appendChild(m);
        }
        const verb = action === "sell" ? "sell" : (action === "giveaway" ? "giveaway" : "withdraw");
        m.innerHTML = `
          <div class="modal-sheet glass-strong" style="text-align:center;">
            <div class="cat-title" style="font-size:18px;margin-bottom:8px;">Invite ${req} Friends</div>
            <p class="small-note" style="margin-bottom:14px;">You can <strong>${verb}</strong> this won gift only when you invite <strong>${req} people</strong> (Current: <strong>${inv}/${req}</strong>).</p>
            <button id="wonGiftShareNowBtn" type="button" class="glass-btn primary full" style="margin-bottom:8px;">Invite Friends (@paidsgame)</button>
            <button type="button" class="glass-btn full" onclick="document.getElementById('wonGiftInviteModal').classList.remove('open')">Close</button>
          </div>`;
        m.classList.add("open");
        document.getElementById("wonGiftShareNowBtn")?.addEventListener("click", openInlineShare);
        warmPreparedShare();
        return;
      }
      if (action === "sell") { showToast("Won gift can't sell", 2600); return; }
      if (action === "giveaway") { showToast("Won gift can't giveaway", 2600); return; }
      window.__withdrawWonGift(winId, inv, req);
    };
    window.__withdrawWonGift = async (winId, inv, req) => {
      if (Number(inv) < Number(req)) {
        showToast(`Invite ${req} people to withdraw (Current: ${inv}/${req})`, 3200);
        return;
      }
      try {
        const { data } = await api(`/api/free-spin/${winId}/claim`, { method: "POST" });
        if (data && data.ok) {
          showToast(data.message || "Withdrawal request sent!", 3200);
          loadWonGiftsInventory();
        } else {
          showToast((data && data.error) || "Unable to submit withdrawal", 3000);
        }
      } catch (_) {
        showToast("Network error — try again", 2600);
      }
    };
    window.__loadWonGiftsInventory = loadWonGiftsInventory;
    document.querySelector('[data-tab="storage"]')?.addEventListener("click", loadWonGiftsInventory);
    loadWonGiftsInventory();

  })();

})();
