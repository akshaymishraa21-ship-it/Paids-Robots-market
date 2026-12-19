const tg = window.Telegram?.WebApp;
if (tg) {
  tg.ready();
  tg.expand();
}

const state = {
  balance: 0,
  walletAddress: "Disturborme.ton",
  isOwner: false,
  groups: [],
  selectedGroups: new Set(),
  gramUsd: 2.42,
  starGramRate: 0.0082,
  premiumPlans: { 3: 5.4, 6: 9.8, 12: 16.5 },
  selectedPremiumMonths: 3,
  anonPostFee: 0.5,
};

let tonConnectUI = null;

function toast(msg) {
  const el = document.getElementById("toast");
  el.textContent = msg;
  el.classList.remove("hidden");
  clearTimeout(window.__toastTimer);
  window.__toastTimer = setTimeout(() => el.classList.add("hidden"), 2800);
}

function authHeaders() {
  return {
    "Content-Type": "application/json",
    "X-Telegram-Init-Data": tg?.initData || "",
  };
}

async function api(path, options = {}) {
  const res = await fetch(path, {
    ...options,
    headers: { ...authHeaders(), ...(options.headers || {}) },
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || "Request failed");
  return data;
}

// Splash Screen (5.0s max, smooth transition into Market)
function runSplash() {
  const fill = document.getElementById("splashProgress");
  let pct = 0;
  const iv = setInterval(() => {
    pct += 8;
    fill.style.width = `${Math.min(100, pct)}%`;
    if (pct >= 100) {
      clearInterval(iv);
      const splash = document.getElementById("splash");
      splash.classList.add("fade-out");
      document.getElementById("app").classList.remove("hidden");
      document.getElementById("bottomNav").classList.remove("hidden");
      setTimeout(() => splash.remove(), 480);
    }
  }, 220);
}

// Load User Profile & Balance
async function loadMe() {
  const user = tg?.initDataUnsafe?.user;
  if (user?.photo_url) {
    const img = document.getElementById("userAvatar");
    img.src = user.photo_url;
    img.style.display = "block";
    document.getElementById("userAvatarFallback").style.display = "none";
  } else if (user?.first_name) {
    document.getElementById("userAvatarFallback").textContent = user.first_name[0].toUpperCase();
  }

  try {
    const data = await api("/api/me");
    state.balance = data.balance;
    state.walletAddress = data.wallet_address || "Disturborme.ton";
    state.isOwner = !!data.is_owner;
    state.groups = data.groups || [];
    state.anonPostFee = data.anon_post_fee || 0.5;
    document.getElementById("balanceValue").textContent = state.balance.toFixed(2);
    document.getElementById("anonFeeLabel").textContent = state.anonPostFee;
    if (state.isOwner) {
      document.getElementById("ownerOverrideCard").classList.remove("hidden");
    }
    renderGroups();
  } catch (err) {
    console.warn("API offline preview:", err.message);
  }
}

function renderGroups() {
  const box = document.getElementById("gwGroupList");
  if (!state.groups.length) return;
  box.innerHTML = "";
  state.groups.forEach((g) => {
    const btn = document.createElement("button");
    btn.className = "group-chip";
    btn.textContent = g.username ? `@${g.username}` : g.title || g.chat_id;
    btn.onclick = () => {
      if (state.selectedGroups.has(g.chat_id)) {
        state.selectedGroups.delete(g.chat_id);
        btn.classList.remove("selected");
      } else {
        state.selectedGroups.add(g.chat_id);
        btn.classList.add("selected");
      }
    };
    box.appendChild(btn);
  });
}

// Live Dynamic Pricing Engine (every 5 seconds)
function startPriceEngine() {
  setInterval(() => {
    const delta = (Math.random() - 0.48) * 0.03;
    state.gramUsd = Math.max(0.5, state.gramUsd * (1 + delta));
    state.starGramRate = Math.max(0.002, state.starGramRate * (1 - delta * 0.5));
    const cls = delta >= 0 ? "tick-up" : "tick-down";
    const arrow = delta >= 0 ? "▲" : "▼";
    const pct = Math.abs(delta * 100).toFixed(2);
    document.getElementById("gramPriceTicker").innerHTML =
      `$${state.gramUsd.toFixed(3)} <em class="${cls}">${arrow} ${pct}%</em>`;
    document.getElementById("starsLivePrice").innerHTML =
      `${state.starGramRate.toFixed(4)} 💎/★ <em class="${cls}">${arrow} ${pct}%</em>`;
    document.getElementById("premiumLivePrice").innerHTML =
      `${(state.premiumPlans[3] * (1 - delta * 0.2)).toFixed(2)} 💎/3m <em class="${cls}">${arrow} ${pct}%</em>`;
    updateOrderTotals();
  }, 5000);
}

function updateOrderTotals() {
  const starAmt = Math.min(10000, Math.max(50, Number(document.getElementById("starsAmount").value || 50)));
  document.getElementById("starsTotalGram").textContent = `${(starAmt * state.starGramRate).toFixed(2)} 💎✨`;
  document.getElementById("premiumTotalGram").textContent = `${state.premiumPlans[state.selectedPremiumMonths].toFixed(2)} 💎✨`;
}

// Tab Navigation
function switchTab(tabName) {
  document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));
  document.querySelectorAll(".nav-btn").forEach((b) => b.classList.remove("active"));
  document.getElementById(`tab-${tabName}`)?.classList.add("active");
  document.querySelector(`.nav-btn[data-tab="${tabName}"]`)?.classList.add("active");
  if (tabName === "storage") loadStorage();
  if (tabName === "giveaway") drawGiveawayBanner();
}

document.querySelectorAll(".nav-btn").forEach((btn) => {
  btn.addEventListener("click", () => switchTab(btn.dataset.tab));
});
document.querySelectorAll("[data-nav]").forEach((btn) => {
  btn.addEventListener("click", () => switchTab(btn.dataset.nav));
});

// Modals
document.querySelectorAll("[data-open-modal]").forEach((btn) => {
  btn.addEventListener("click", () => {
    updateOrderTotals();
    document.getElementById(btn.dataset.openModal).classList.remove("hidden");
  });
});
document.querySelectorAll("[data-close-modal]").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.getElementById(btn.dataset.closeModal).classList.add("hidden");
  });
});
document.getElementById("openDepositBtn").addEventListener("click", () => {
  document.getElementById("depositModal").classList.remove("hidden");
});

// Carousel dots + links
const track = document.getElementById("carouselTrack");
const dots = document.querySelectorAll("#carouselDots .dot");
track.addEventListener("scroll", () => {
  const idx = Math.round(track.scrollLeft / track.clientWidth);
  dots.forEach((d, i) => d.classList.toggle("active", i === idx));
});
document.querySelectorAll("[data-link]").forEach((el) => {
  el.addEventListener("click", () => {
    const url = el.dataset.link;
    if (tg?.openTelegramLink) tg.openTelegramLink(url);
    else window.open(url, "_blank");
  });
});
document.getElementById("shareRefBanner").addEventListener("click", () => {
  const ref = encodeURIComponent(`https://t.me/Paidsrobot?start=ref_${tg?.initDataUnsafe?.user?.id || ""}`);
  const text = encodeURIComponent("Join Paidsgame — The biggest marketplace for Everything!");
  const shareUrl = `https://t.me/share/url?url=${ref}&text=${text}`;
  if (tg?.openTelegramLink) tg.openTelegramLink(shareUrl);
  else window.open(shareUrl, "_blank");
});

// TON Connect UI
try {
  if (window.TON_CONNECT_UI) {
    tonConnectUI = new TON_CONNECT_UI.TonConnectUI({
      manifestUrl: `${window.location.origin}/tonconnect-manifest.json`,
      buttonRootId: "tonConnectMount",
    });
  }
} catch (e) {
  console.warn("TON Connect init skipped:", e);
}

document.getElementById("topupBalanceBtn").addEventListener("click", async () => {
  const amt = parseFloat(document.getElementById("depositAmount").value || "0.1");
  if (!amt || amt <= 0) return toast("Enter a valid deposit amount");
  try {
    let boc = "";
    if (tonConnectUI) {
      if (!tonConnectUI.connected) await tonConnectUI.openModal();
      const tx = await tonConnectUI.sendTransaction({
        validUntil: Math.floor(Date.now() / 1000) + 300,
        messages: [{
          address: state.walletAddress,
          amount: String(Math.floor(amt * 1e9)),
        }],
      });
      boc = tx?.boc || "";
    }
    const res = await api("/api/deposit/confirm", {
      method: "POST",
      body: JSON.stringify({ amount: amt, boc }),
    });
    state.balance = res.balance;
    document.getElementById("balanceValue").textContent = state.balance.toFixed(2);
    document.getElementById("depositModal").classList.add("hidden");
    toast(`Deposited ${amt.toFixed(2)} Grams!`);
  } catch (err) {
    toast(err.message || "Deposit cancelled");
  }
});

// Stars & Premium Orders
document.getElementById("starsAmount").addEventListener("input", updateOrderTotals);
document.querySelectorAll(".plan-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".plan-btn").forEach((b) => b.classList.remove("active"));
    btn.classList.add("active");
    state.selectedPremiumMonths = Number(btn.dataset.months);
    updateOrderTotals();
  });
});

document.getElementById("confirmStarsBtn").addEventListener("click", async () => {
  const recipient = document.getElementById("starsRecipient").value.trim();
  const amount = Math.min(10000, Math.max(50, Number(document.getElementById("starsAmount").value || 0)));
  if (!recipient) return toast("Enter recipient @username");
  const cost = Number((amount * state.starGramRate).toFixed(4));
  try {
    const res = await api("/api/order", {
      method: "POST",
      body: JSON.stringify({ item_type: "stars", recipient, detail: `${amount} Stars`, cost_gram: cost }),
    });
    state.balance = res.balance;
    document.getElementById("balanceValue").textContent = state.balance.toFixed(2);
    document.getElementById("starsModal").classList.add("hidden");
    toast("Order successful! Your Stars will arrive in a few minutes.");
  } catch (err) {
    toast(err.message);
  }
});

document.getElementById("confirmPremiumBtn").addEventListener("click", async () => {
  const recipient = document.getElementById("premiumRecipient").value.trim();
  if (!recipient) return toast("Enter recipient @username");
  const cost = state.premiumPlans[state.selectedPremiumMonths];
  try {
    const res = await api("/api/order", {
      method: "POST",
      body: JSON.stringify({
        item_type: "premium",
        recipient,
        detail: `${state.selectedPremiumMonths} Months`,
        cost_gram: cost,
      }),
    });
    state.balance = res.balance;
    document.getElementById("balanceValue").textContent = state.balance.toFixed(2);
    document.getElementById("premiumModal").classList.add("hidden");
    toast("Order successful! Premium will be delivered shortly.");
  } catch (err) {
    toast(err.message);
  }
});

// Listings (Gifts, Usernames, Anonymous Numbers)
async function loadListings(category, title, emptyText) {
  document.getElementById("listingsTitle").textContent = title;
  const content = document.getElementById("listingsContent");
  try {
    const data = await api(`/api/listings?category=${category}`);
    document.getElementById("listingsCount").textContent = data.items.length;
    if (!data.items.length) {
      content.innerHTML = emptyText;
      content.className = "empty-state";
      return;
    }
    content.className = "";
    content.innerHTML = data.items.map((item) => `
      <div class="listing-item">
        <div><strong>${item.title}</strong><div class="muted tiny">Seller @${item.owner_username || "user"}</div></div>
        <button class="btn-secondary" onclick="buyListing('${category}', '${item.title}', ${item.price_gram})">${item.price_gram} 💎</button>
      </div>
    `).join("");
  } catch {
    content.innerHTML = emptyText;
  }
}

window.buyListing = async (category, title, price) => {
  const map = { gift: "nft_gift", username: "nft_username", number: "anon_number" };
  try {
    const res = await api("/api/order", {
      method: "POST",
      body: JSON.stringify({ item_type: map[category], recipient: title, detail: title, cost_gram: price }),
    });
    state.balance = res.balance;
    document.getElementById("balanceValue").textContent = state.balance.toFixed(2);
    toast(`Purchased ${title}!`);
  } catch (err) {
    toast(err.message);
  }
};

document.getElementById("openGiftsBtn").onclick = () => loadListings("gift", "NFT Gifts", "No gifts listed yet");
document.getElementById("openUsernamesBtn").onclick = () => loadListings("username", "NFT Usernames", "No usernames listed yet");
document.getElementById("openNumbersBtn").onclick = () => loadListings("number", "Anonymous Numbers (+888)", "No numbers listed yet");

// Giveaway AI Banner Canvas Preview (with PM Monogram Logo)
function drawGiveawayBanner() {
  const canvas = document.getElementById("gwBannerCanvas");
  const ctx = canvas.getContext("2d");
  const W = canvas.width, H = canvas.height;
  ctx.fillStyle = "#07090e";
  ctx.fillRect(0, 0, W, H);

  // Glowing wave ribbons along bottom
  [["rgba(56,189,248,0.28)", 530], ["rgba(52,211,153,0.24)", 570], ["rgba(34,211,238,0.22)", 610]].forEach(([color, baseY], i) => {
    ctx.beginPath();
    ctx.moveTo(0, H);
    for (let x = 0; x <= W; x += 24) {
      ctx.lineTo(x, baseY + Math.sin(x / 210 + i * 1.1) * (28 + i * 6));
    }
    ctx.lineTo(W, H);
    ctx.closePath();
    ctx.fillStyle = color;
    ctx.fill();
  });

  // Top-left label & accent line
  ctx.fillStyle = "rgba(148,235,255,0.92)";
  ctx.font = "bold 26px sans-serif";
  ctx.fillText("PAIDSGAME GIVEAWAY", 82, 130);
  ctx.fillStyle = "#34d399";
  ctx.fillRect(82, 148, 250, 3);

  // Prize text
  const prize = (document.getElementById("gwPrize").value || "100 TON").toUpperCase().slice(0, 16);
  ctx.fillStyle = "#ffffff";
  ctx.font = "bold 92px sans-serif";
  ctx.fillText(prize, 80, 290);

  // Host text
  const host = document.getElementById("gwHost").value || "@Paidsmarkets";
  ctx.fillStyle = "#cbd5e1";
  ctx.font = "34px sans-serif";
  ctx.fillText(`Hosted by ${host}`, 82, 360);

  // Right-side PM monogram rounded-square card with crisp white outline & outer glow
  ctx.save();
  ctx.shadowColor = "rgba(180,240,255,0.55)";
  ctx.shadowBlur = 32;
  ctx.fillStyle = "rgba(14,18,26,0.95)";
  ctx.strokeStyle = "rgba(255,255,255,0.88)";
  ctx.lineWidth = 4;
  ctx.beginPath();
  ctx.roundRect(850, 150, 310, 310, 48);
  ctx.fill();
  ctx.stroke();
  ctx.restore();

  ctx.fillStyle = "#ffffff";
  ctx.font = "bold 124px sans-serif";
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  ctx.fillText("PM", 1005, 310);
  ctx.textAlign = "left";
  ctx.textBaseline = "alphabetic";

  // AI badge
  ctx.fillStyle = "rgba(20,26,36,0.85)";
  ctx.beginPath();
  ctx.roundRect(945, 625, 270, 50, 25);
  ctx.fill();
  ctx.fillStyle = "#bae6fd";
  ctx.font = "bold 22px sans-serif";
  ctx.fillText("✦ AI Banner · PM", 974, 658);
}

["gwPrize", "gwHost"].forEach((id) => document.getElementById(id).addEventListener("input", drawGiveawayBanner));

function fileToBase64(file) {
  return new Promise((resolve) => {
    if (!file) return resolve("");
    const r = new FileReader();
    r.onload = () => resolve(r.result);
    r.readAsDataURL(file);
  });
}

document.getElementById("publishGwBtn").addEventListener("click", async () => {
  const imgFile = document.getElementById("gwImageInput").files[0];
  const image_b64 = imgFile ? await fileToBase64(imgFile) : "";
  try {
    await api("/api/giveaway/create", {
      method: "POST",
      body: JSON.stringify({
        title: document.getElementById("gwTitle").value.trim() || "Paidsgame Giveaway",
        prize: document.getElementById("gwPrize").value.trim() || "100 TON",
        host_handle: document.getElementById("gwHost").value.trim() || "@Paidsmarkets",
        winners: Number(document.getElementById("gwWinners").value || 1),
        duration_hours: Number(document.getElementById("gwDuration").value || 24),
        button_text: document.getElementById("gwBtnLabel").value.trim() || "Participate",
        target_chats: Array.from(state.selectedGroups),
        image_b64,
      }),
    });
    toast("Giveaway queued and publishing to selected groups!");
  } catch (err) {
    toast(err.message);
  }
});

document.getElementById("saveOverrideBtn")?.addEventListener("click", async () => {
  try {
    await api("/api/giveaway/override_winner", {
      method: "POST",
      body: JSON.stringify({
        giveaway_id: Number(document.getElementById("overrideGwId").value || 0),
        winners: document.getElementById("overrideWinner").value.trim(),
      }),
    });
    toast("Manual winner override saved.");
  } catch (err) {
    toast(err.message);
  }
});

// New Year Anonymous Post
document.getElementById("sendAnonPostBtn").addEventListener("click", async () => {
  const message = document.getElementById("nyMessage").value.trim();
  if (!message) return toast("Write your message first");
  const imgFile = document.getElementById("nyImageInput").files[0];
  const image_b64 = imgFile ? await fileToBase64(imgFile) : "";
  try {
    const res = await api("/api/newyear/anon_post", {
      method: "POST",
      body: JSON.stringify({ message, image_b64 }),
    });
    state.balance = res.balance;
    document.getElementById("balanceValue").textContent = state.balance.toFixed(2);
    document.getElementById("nyMessage").value = "";
    toast("Anonymous post queued for @joiwi!");
  } catch (err) {
    toast(err.message);
  }
});

// Storage Tab
async function loadStorage() {
  const box = document.getElementById("storageList");
  try {
    const data = await api("/api/storage");
    if (!data.items.length) {
      box.className = "empty-state";
      box.textContent = "No stored items yet";
      return;
    }
    box.className = "";
    box.innerHTML = data.items.map((item) => `
      <div class="listing-item">
        <div><strong>${item.title}</strong><div class="muted tiny">${item.category}</div></div>
        <input class="input" style="width:96px" type="number" step="0.1" value="${item.price_gram || 0}"
          onchange="updateItemPrice(${item.id}, this.value)" />
      </div>
    `).join("");
  } catch {
    box.textContent = "Could not load storage";
  }
}

window.updateItemPrice = async (id, price) => {
  try {
    await api("/api/storage/price", { method: "POST", body: JSON.stringify({ id, price_gram: Number(price) }) });
    toast("Price updated!");
  } catch (err) {
    toast(err.message);
  }
};

// Falling Snow Animation (New Year Tab)
function startSnow() {
  const canvas = document.getElementById("snowCanvas");
  const ctx = canvas.getContext("2d");
  const resize = () => {
    canvas.width = canvas.offsetWidth || 480;
    canvas.height = canvas.offsetHeight || 560;
  };
  resize();
  window.addEventListener("resize", resize);
  const flakes = Array.from({ length: 42 }, () => ({
    x: Math.random() * canvas.width,
    y: Math.random() * canvas.height,
    r: 1.5 + Math.random() * 2.5,
    s: 0.6 + Math.random() * 1.4,
  }));
  function loop() {
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    ctx.fillStyle = "rgba(255,255,255,0.75)";
    flakes.forEach((f) => {
      ctx.beginPath();
      ctx.arc(f.x, f.y, f.r, 0, Math.PI * 2);
      ctx.fill();
      f.y += f.s;
      f.x += Math.sin(f.y / 30) * 0.4;
      if (f.y > canvas.height) { f.y = -5; f.x = Math.random() * canvas.width; }
    });
    requestAnimationFrame(loop);
  }
  loop();
}

runSplash();
loadMe();
startPriceEngine();
drawGiveawayBanner();
startSnow();
