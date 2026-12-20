(() => {
  const tg = window.Telegram && window.Telegram.WebApp ? window.Telegram.WebApp : null;
  if (tg) {
    tg.ready();
    tg.expand();
    try { tg.setHeaderColor("#000000"); } catch (_) {}
    try { tg.setBackgroundColor("#000000"); } catch (_) {}
  }

  const state = {
    initData: tg ? tg.initData || "" : "",
    me: null,
    prices: null,
    depositAddress: "Disturborme.ton",
    tonConnectUI: null,
    connectedWallet: "",
    selectedGroupCount: 2,
    validatedTarget: null,
    orderCategory: null,
    snowRaf: null,
  };

  const $ = (id) => document.getElementById(id);

  function showToast(msg, duration = 2600) {
    const el = $("toast");
    el.textContent = msg;
    el.classList.add("show");
    clearTimeout(showToast._t);
    showToast._t = setTimeout(() => el.classList.remove("show"), duration);
  }

  async function api(path, options = {}) {
    const headers = Object.assign(
      { "Content-Type": "application/json" },
      options.headers || {}
    );
    if (state.initData) {
      headers["X-Telegram-Init-Data"] = state.initData;
    }
    const res = await fetch(path, { ...options, headers });
    const data = await res.json().catch(() => ({ ok: false, error: "Invalid server response" }));
    return { status: res.status, data };
  }

  // --- Splash Screen (~9s Non-Blocking) ---
  function initSplash() {
    const overlay = $("splashOverlay");
    const row = $("splashBrandRow");
    const slots = document.querySelectorAll(".slot-box");
    const dismiss = () => overlay.classList.add("hidden");

    $("skipSplashBtn").addEventListener("click", dismiss);

    setTimeout(() => row.classList.add("revealed"), 900);
    setTimeout(() => slots[0] && slots[0].classList.add("active"), 2200);
    setTimeout(() => slots[1] && slots[1].classList.add("active"), 4100);
    setTimeout(() => slots[2] && slots[2].classList.add("active"), 6000);
    setTimeout(dismiss, 8800);
  }

  // --- Navigation ---
  function initTabs() {
    const items = document.querySelectorAll(".nav-item");
    items.forEach((btn) => {
      btn.addEventListener("click", () => {
        const target = btn.dataset.tab;
        items.forEach((b) => b.classList.toggle("active", b === btn));
        document.querySelectorAll(".tab-panel").forEach((p) => {
          p.classList.toggle("active", p.id === `tab-${target}`);
        });
        $("snowCanvas").classList.toggle("visible", target === "newyear");
        if (target === "giveaway") loadGiveaways();
        if (target === "storage") loadStorage();
        if (target === "newyear") startSnow();
        if (tg && tg.HapticFeedback) {
          try { tg.HapticFeedback.selectionChanged(); } catch (_) {}
        }
      });
    });
  }

  // --- Modals ---
  function openModal(id) {
    const el = $(id);
    if (el) el.classList.add("open");
  }
  function closeModal(id) {
    const el = $(id);
    if (el) el.classList.remove("open");
  }
  document.querySelectorAll("[data-close-modal]").forEach((btn) => {
    btn.addEventListener("click", () => closeModal(btn.dataset.closeModal));
  });
  document.querySelectorAll(".modal-backdrop").forEach((backdrop) => {
    backdrop.addEventListener("click", (e) => {
      if (e.target === backdrop) backdrop.classList.remove("open");
    });
  });

  // --- Load User Profile & Balance ---
  async function loadMe() {
    const { data } = await api("/api/me");
    if (!data.ok) {
      // Fallback to Telegram client display data so UI shell still renders cleanly
      const tgUser = tg && tg.initDataUnsafe ? tg.initDataUnsafe.user : null;
      if (tgUser) {
        renderAvatar(tgUser.photo_url, tgUser.first_name || "P");
      }
      return;
    }
    state.me = data.user;
    state.depositAddress = data.deposit_address || "Disturborme.ton";
    state.connectedWallet = data.wallet_address || "";
    $("gramBalanceVal").textContent = Number(data.gram_balance || 0).toFixed(4);
    renderAvatar(data.user.photo_url, data.user.first_name || data.user.username || "P");
  }

  function renderAvatar(photoUrl, fallbackName) {
    const box = $("userAvatarBox");
    if (photoUrl) {
      box.innerHTML = `<img src="${photoUrl}" alt="avatar" />`;
    } else {
      box.textContent = (fallbackName || "P").charAt(0).toUpperCase();
    }
  }

  // --- Live Pricing (5-second UI refresh) ---
  async function loadPrices() {
    const { data } = await api("/api/prices");
    if (!data.ok || !data.prices) return;
    state.prices = data.prices;
    $("liveTonPrice").textContent = `1 Gram ≈ $${Number(data.prices.gram_usd).toFixed(2)}`;
    const s50 = data.prices.stars.presets["50"];
    if (s50) $("priceStarsHint").textContent = `50 ≈ ${s50.gram} Gram`;
    const p3 = data.prices.premium["3"];
    if (p3) $("pricePremiumHint").textContent = `3m ≈ ${p3.gram} Gram`;
    $("nyPostCost").textContent = Number(data.prices.newyear_anon_post_gram || 2).toFixed(2);
    if (state.orderCategory) updateOrderSummary();
  }

  // --- TON Connect UI v2 ---
  function initTonConnect() {
    if (!window.TON_CONNECT_UI) return;
    try {
      const manifestUrl = `${window.location.origin}/tonconnect-manifest.json`;
      state.tonConnectUI = new window.TON_CONNECT_UI.TonConnectUI({
        manifestUrl,
        buttonRootId: "tonConnectBtnHost",
        actionsConfiguration: {
          twaReturnUrl: window.location.href,
        },
      });
      state.tonConnectUI.onStatusChange(async (wallet) => {
        if (wallet && wallet.account && wallet.account.address) {
          state.connectedWallet = wallet.account.address;
          await api("/api/wallet/save", {
            method: "POST",
            body: JSON.stringify({ wallet_address: wallet.account.address }),
          });
          showToast("Wallet connected");
        }
      });
    } catch (e) {
      console.warn("TON Connect init error:", e);
    }
  }

  function updateWalletDeepLink() {
    const amt = Math.max(0.01, parseFloat($("depositAmountInput").value) || 0.1);
    const nano = Math.round(amt * 1e9);
    $("walletDeepLink").href = `ton://transfer/${encodeURIComponent(state.depositAddress)}?amount=${nano}&text=Paidsgame`;
  }

  $("openDepositBtn").addEventListener("click", () => {
    updateWalletDeepLink();
    openModal("depositModal");
  });
  $("depositAmountInput").addEventListener("input", updateWalletDeepLink);

  $("sendTonBtn").addEventListener("click", async () => {
    const amt = parseFloat($("depositAmountInput").value);
    if (!amt || amt <= 0) return showToast("Enter a valid Gram amount");
    if (!state.tonConnectUI || !state.tonConnectUI.connected) {
      showToast("Connect wallet first or tap Open Wallet");
      return;
    }
    try {
      const nano = Math.round(amt * 1e9).toString();
      const res = await state.tonConnectUI.sendTransaction({
        validUntil: Math.floor(Date.now() / 1000) + 300,
        messages: [{ address: state.depositAddress, amount: nano }],
      });
      showToast("Transfer signed. Paste confirmed tx hash to verify.");
      if (res && res.boc) {
        $("depositTxHashInput").placeholder = "Wait ~5s, then paste confirmed tx hash from explorer";
      }
    } catch (_) {
      showToast("Transaction cancelled or wallet unavailable");
    }
  });

  $("verifyTopupBtn").addEventListener("click", async () => {
    const txHash = $("depositTxHashInput").value.trim();
    const amount = parseFloat($("depositAmountInput").value);
    if (!txHash) return showToast("Paste the confirmed on-chain tx hash");
    if (!amount || amount <= 0) return showToast("Enter a valid deposit amount");

    $("verifyTopupBtn").disabled = true;
    $("verifyTopupBtn").textContent = "Verifying on-chain...";
    const { data } = await api("/api/topup/verify", {
      method: "POST",
      body: JSON.stringify({
        tx_hash: txHash,
        amount,
        sender_wallet: state.connectedWallet,
      }),
    });
    $("verifyTopupBtn").disabled = false;
    $("verifyTopupBtn").textContent = "Topup Balance";

    if (data.ok) {
      $("gramBalanceVal").textContent = Number(data.gram_balance).toFixed(4);
      $("depositTxHashInput").value = "";
      showToast(`Verified +${data.credited_gram} Gram`);
      closeModal("depositModal");
    } else {
      showToast(data.error || "Verification failed");
    }
  });

  // --- Share & Earn Banner ---
  $("shareEarnBtn").addEventListener("click", () => {
    const shareUrl = `https://t.me/share/url?url=${encodeURIComponent(window.location.origin)}&text=${encodeURIComponent("Join Paidsgame Market powered by @Paidsmarkets")}`;
    if (tg && tg.openTelegramLink) tg.openTelegramLink(shareUrl);
    else window.open(shareUrl, "_blank");
  });

  // --- Order Modal ---
  document.querySelectorAll("[data-order-category]").forEach((card) => {
    card.addEventListener("click", () => {
      const cat = card.dataset.orderCategory;
      state.orderCategory = cat;
      const titles = {
        stars: "Order Telegram Stars",
        premium: "Order Telegram Premium",
        nft: "Order NFT Gift",
        username: "Order Collectible Username",
        number: "Order Anonymous Number",
      };
      $("orderModalTitle").textContent = titles[cat] || "Place Order";
      const dyn = $("orderDynamicFields");
      if (cat === "stars") {
        dyn.innerHTML = `
          <div class="form-group">
            <label class="form-label">Stars Quantity (50 – 10,000)</label>
            <input id="orderQtyInput" class="glass-input" type="number" min="50" max="10000" value="100" />
          </div>`;
        $("orderQtyInput").addEventListener("input", updateOrderSummary);
      } else if (cat === "premium") {
        dyn.innerHTML = `
          <div class="form-group">
            <label class="form-label">Plan Duration</label>
            <select id="orderMonthsSelect" class="glass-select">
              <option value="3">3 Months</option>
              <option value="6">6 Months</option>
              <option value="12">12 Months</option>
            </select>
          </div>`;
        $("orderMonthsSelect").addEventListener("change", updateOrderSummary);
      } else {
        dyn.innerHTML = `
          <div class="form-group">
            <label class="form-label">Listing Name / Link</label>
            <input id="orderItemTitleInput" class="glass-input" type="text" placeholder="Getgems / Fragment URL or item name" />
          </div>
          <div class="form-group">
            <label class="form-label">Listing Price (Gram)</label>
            <input id="orderCustomPriceInput" class="glass-input" type="number" step="0.01" min="0.01" value="1" />
          </div>`;
        $("orderCustomPriceInput").addEventListener("input", updateOrderSummary);
      }
      updateOrderSummary();
      openModal("orderModal");
    });
  });

  function updateOrderSummary() {
    const cat = state.orderCategory;
    const sum = $("orderSummary");
    if (!state.prices) {
      sum.textContent = "Loading live prices...";
      return;
    }
    if (cat === "stars") {
      const qty = Math.max(50, Math.min(10000, parseInt($("orderQtyInput")?.value || "100", 10)));
      const total = (qty * state.prices.stars.gram_per_star).toFixed(4);
      sum.innerHTML = `<strong>${qty} Stars</strong> • Total: <strong>${total} Gram</strong>`;
    } else if (cat === "premium") {
      const m = $("orderMonthsSelect")?.value || "3";
      const p = state.prices.premium[m];
      sum.innerHTML = `<strong>Premium ${m} Months</strong> • Total: <strong>${p.gram} Gram</strong> ($${p.usd})`;
    } else {
      const price = parseFloat($("orderCustomPriceInput")?.value || "0") || 0;
      sum.innerHTML = `Total: <strong>${price.toFixed(4)} Gram</strong>`;
    }
  }

  $("confirmOrderBtn").addEventListener("click", async () => {
    const cat = state.orderCategory;
    const recipient = $("orderRecipientInput").value.trim();
    const delivery_details = $("orderNotesInput").value.trim();
    if (!recipient) return showToast("Enter a recipient @username or address");

    const payload = { category: cat, recipient, delivery_details };
    if (cat === "stars") payload.quantity = parseInt($("orderQtyInput").value || "100", 10);
    else if (cat === "premium") payload.months = $("orderMonthsSelect").value;
    else {
      payload.item_title = $("orderItemTitleInput").value.trim() || `${cat.toUpperCase()} Order`;
      payload.unit_price_gram = parseFloat($("orderCustomPriceInput").value || "0");
    }

    const { data } = await api("/api/orders", {
      method: "POST",
      body: JSON.stringify(payload),
    });
    if (data.ok) {
      $("gramBalanceVal").textContent = Number(data.gram_balance).toFixed(4);
      showToast(`Order #${data.order_id} placed`);
      closeModal("orderModal");
    } else {
      showToast(data.error || "Order failed");
    }
  });

  // --- Giveaway Studio: 1s Validator + AI Banner Canvas ---
  let validateTimer = null;
  $("gwTargetInput").addEventListener("input", () => {
    clearTimeout(validateTimer);
    const val = $("gwTargetInput").value.trim();
    const status = $("gwValidateStatus");
    if (!val) {
      status.textContent = "";
      state.validatedTarget = null;
      return;
    }
    status.className = "status-msg";
    status.textContent = "Checking chat...";
    validateTimer = setTimeout(async () => {
      const { data } = await api(`/api/validate-chat?target=${encodeURIComponent(val)}`);
      if (data.valid) {
        state.validatedTarget = data;
        status.className = "status-msg status-ok";
        status.innerHTML = `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6"><path d="M20 6L9 17l-5-5"/></svg> Verified ${data.type}: ${data.title}`;
        drawGiveawayBanner();
      } else {
        state.validatedTarget = null;
        status.className = "status-msg status-err";
        status.textContent = data.error || "Blocked or invalid chat";
      }
    }, 1000);
  });

  document.querySelectorAll("#gwCountRow .pill-choice").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll("#gwCountRow .pill-choice").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      state.selectedGroupCount = parseInt(btn.dataset.groups, 10);
    });
  });

  function drawGiveawayBanner() {
    const canvas = $("gwBannerCanvas");
    const ctx = canvas.getContext("2d");
    const w = canvas.width, h = canvas.height;
    const prize = ($("gwPrizeInput").value || "500 Telegram Stars").trim();
    const host = state.validatedTarget ? state.validatedTarget.title : "@Paidsmarkets";

    // Base dark blue gradient
    const g = ctx.createLinearGradient(0, 0, 0, h);
    g.addColorStop(0, "#000000");
    g.addColorStop(0.55, "#05132e");
    g.addColorStop(1, "#0c3b8c");
    ctx.fillStyle = g;
    ctx.fillRect(0, 0, w, h);

    // Curved dark wave overlay
    ctx.fillStyle = "rgba(9, 43, 107, 0.55)";
    ctx.beginPath();
    ctx.moveTo(0, h * 0.62);
    ctx.bezierCurveTo(w * 0.28, h * 0.42, w * 0.68, h * 0.85, w, h * 0.52);
    ctx.lineTo(w, h);
    ctx.lineTo(0, h);
    ctx.closePath();
    ctx.fill();

    // Subtle glass border frame
    ctx.strokeStyle = "rgba(255,255,255,0.22)";
    ctx.lineWidth = 2;
    ctx.strokeRect(10, 10, w - 20, h - 20);

    // Gemini sparkle badge (top left)
    ctx.fillStyle = "rgba(255,255,255,0.12)";
    ctx.beginPath();
    ctx.roundRect(28, 28, 128, 34, 17);
    ctx.fill();
    ctx.fillStyle = "#7cb9ff";
    ctx.beginPath();
    ctx.moveTo(46, 36);
    ctx.lineTo(49, 43);
    ctx.lineTo(56, 45);
    ctx.lineTo(49, 47);
    ctx.lineTo(46, 54);
    ctx.lineTo(43, 47);
    ctx.lineTo(36, 45);
    ctx.lineTo(43, 43);
    ctx.closePath();
    ctx.fill();
    ctx.fillStyle = "#f5f8ff";
    ctx.font = "600 13px -apple-system, sans-serif";
    ctx.fillText("AI Banner", 64, 50);

    // Title + Prize
    ctx.fillStyle = "#ffffff";
    ctx.font = "800 30px -apple-system, sans-serif";
    ctx.fillText("PAIDSGAME GIVEAWAY", 28, 128);

    ctx.fillStyle = "#7cb9ff";
    ctx.font = "700 28px -apple-system, sans-serif";
    ctx.fillText(prize.slice(0, 28), 28, 176);

    ctx.fillStyle = "rgba(226,236,255,0.82)";
    ctx.font = "500 16px -apple-system, sans-serif";
    ctx.fillText(`Hosted by ${host.slice(0, 32)}`, 28, 218);

    // Rounded white-bordered host avatar placeholder (right)
    ctx.fillStyle = "#092b6b";
    ctx.strokeStyle = "#ffffff";
    ctx.lineWidth = 4;
    ctx.beginPath();
    ctx.roundRect(w - 134, h - 134, 96, 96, 24);
    ctx.fill();
    ctx.stroke();
    ctx.fillStyle = "#ffffff";
    ctx.font = "800 38px -apple-system, sans-serif";
    ctx.textAlign = "center";
    ctx.fillText((host.replace("@", "") || "P").charAt(0).toUpperCase(), w - 86, h - 72);
    ctx.textAlign = "left";
  }

  $("gwPrizeInput").addEventListener("input", drawGiveawayBanner);

  $("createGwBtn").addEventListener("click", async () => {
    const rawTargets = $("gwTargetInput").value.trim();
    if (!rawTargets) return showToast("Enter target group(s) or channel(s)");
    const prize_text = $("gwPrizeInput").value.trim();
    if (!prize_text) return showToast("Enter a prize description");

    const targets = rawTargets.split(",").map((s) => s.trim()).filter(Boolean);
    const { data } = await api("/api/giveaways", {
      method: "POST",
      body: JSON.stringify({
        target_chats: targets,
        prize_text,
        duration_minutes: parseInt($("gwDurationInput").value || "60", 10),
        max_winners: parseInt($("gwWinnersInput").value || "1", 10),
        use_ai_banner: !$("gwPhotoInput").files.length,
      }),
    });
    if (data.ok) {
      showToast(`Giveaway #${data.id} launched`);
      loadGiveaways();
    } else {
      showToast(data.error || "Failed to launch giveaway");
    }
  });

  async function loadGiveaways() {
    const { data } = await api("/api/giveaways");
    const host = $("giveawayList");
    if (!data.ok || !data.giveaways.length) {
      host.innerHTML = `<div class="card glass small-note">No active mini-app giveaways yet.</div>`;
      return;
    }
    const isOwner = state.me && state.me.is_owner;
    host.innerHTML = data.giveaways
      .map(
        (g) => `
      <div class="card glass">
        <div class="row-between" style="margin-bottom:6px;">
          <div class="cat-title">${g.prize_text}</div>
          <span class="${g.status === "active" ? "badge-verified" : "badge-pending"}">${g.status}</span>
        </div>
        <div class="small-note" style="margin-bottom:10px;">
          Entries: ${g.entries} • Winners: ${g.max_winners} • Groups: ${g.target_chats.join(", ")}
          ${g.winners && g.winners.length ? `<br/>Winners: ${g.winners.join(", ")}` : ""}
        </div>
        ${
          g.status === "active"
            ? `<div style="display:flex;gap:8px;">
                <button class="glass-btn primary" style="flex:1;" onclick="window.__joinGw(${g.id})">Participate</button>
                ${isOwner ? `<button class="glass-btn" onclick="window.__pickGw(${g.id})">Pick Winner</button>` : ""}
              </div>`
            : ""
        }
      </div>`
      )
      .join("");
  }

  window.__joinGw = async (id) => {
    const { data } = await api(`/api/giveaways/${id}/participate`, { method: "POST" });
    if (data.ok) {
      showToast(`Entered! Total entries: ${data.entries}`);
      loadGiveaways();
    } else {
      showToast(data.error || "Could not join");
    }
  };

  window.__pickGw = async (id) => {
    const { data } = await api(`/api/giveaways/${id}/pick-winner`, { method: "POST", body: "{}" });
    if (data.ok) {
      showToast(`Winners: ${data.winners.join(", ")}`);
      loadGiveaways();
    } else {
      showToast(data.error || "Failed to pick winner");
    }
  };

  // --- New Year Snowfall & Anonymous Post ---
  function startSnow() {
    if (state.snowRaf) return;
    const canvas = $("snowCanvas");
    const ctx = canvas.getContext("2d");
    const resize = () => {
      canvas.width = window.innerWidth;
      canvas.height = window.innerHeight;
    };
    resize();
    window.addEventListener("resize", resize);
    const flakes = Array.from({ length: 42 }, () => ({
      x: Math.random() * canvas.width,
      y: Math.random() * canvas.height,
      r: 1 + Math.random() * 2.4,
      s: 0.5 + Math.random() * 1.1,
    }));
    const tick = () => {
      ctx.clearRect(0, 0, canvas.width, canvas.height);
      ctx.fillStyle = "rgba(235, 244, 255, 0.72)";
      flakes.forEach((f) => {
        ctx.beginPath();
        ctx.arc(f.x, f.y, f.r, 0, Math.PI * 2);
        ctx.fill();
        f.y += f.s;
        f.x += Math.sin(f.y * 0.01) * 0.4;
        if (f.y > canvas.height) {
          f.y = -4;
          f.x = Math.random() * canvas.width;
        }
      });
      state.snowRaf = requestAnimationFrame(tick);
    };
    tick();
  }

  $("submitNyPostBtn").addEventListener("click", async () => {
    const description = $("nyDesc").value.trim();
    const photo_url = $("nyPhotoUrl").value.trim();
    if (!description) return showToast("Write a message first");
    const { data } = await api("/api/newyear-post", {
      method: "POST",
      body: JSON.stringify({ description, photo_url }),
    });
    if (data.ok) {
      $("gramBalanceVal").textContent = Number(data.gram_balance).toFixed(4);
      $("nyDesc").value = "";
      $("nyPhotoUrl").value = "";
      showToast("Anonymous post queued for @Joiwi");
    } else {
      showToast(data.error || "Failed to publish");
    }
  });

  // --- Storage Tab ---
  async function loadStorage() {
    const { data } = await api("/api/storage");
    const host = $("storageList");
    if (!data.ok || !data.items.length) {
      host.innerHTML = `<div class="card glass small-note">No NFT gifts stored yet. Submit a link above or in bot DM.</div>`;
      return;
    }
    host.innerHTML = data.items
      .map(
        (item) => `
      <div class="card glass">
        <div class="row-between" style="margin-bottom:6px;">
          <div class="cat-title">${item.title}</div>
          ${
            item.verified
              ? `<span class="badge-verified"><svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6"><path d="M20 6L9 17l-5-5"/></svg> Verified</span>`
              : `<span class="badge-pending">Pending</span>`
          }
        </div>
        <div class="small-note" style="word-break:break-all;">${item.gift_url}</div>
        <div class="cat-price" style="margin-top:6px;">${Number(item.listing_price_gram || 0).toFixed(2)} Gram</div>
      </div>`
      )
      .join("");
  }

  $("addStorageBtn").addEventListener("click", async () => {
    const gift_url = $("storageUrlInput").value.trim();
    const listing_price_gram = parseFloat($("storagePriceInput").value || "0");
    if (!gift_url) return showToast("Paste an NFT/gift link");
    const { data } = await api("/api/storage", {
      method: "POST",
      body: JSON.stringify({ gift_url, listing_price_gram }),
    });
    if (data.ok) {
      $("storageUrlInput").value = "";
      $("storagePriceInput").value = "";
      showToast("Added to Storage (pending verification)");
      loadStorage();
    } else {
      showToast(data.error || "Failed to add item");
    }
  });

  $("supportDisturborBtn").addEventListener("click", () => {
    const url = "https://t.me/disturbor";
    if (tg && tg.openTelegramLink) tg.openTelegramLink(url);
    else window.open(url, "_blank");
  });

  // --- Boot ---
  initSplash();
  initTabs();
  drawGiveawayBanner();
  initTonConnect();
  loadMe();
  loadPrices();
  setInterval(loadPrices, 5000);
})();
