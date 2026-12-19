const tg = window.Telegram?.WebApp;
if (tg) { tg.ready(); tg.expand(); }

const state = {
  balance: 0, lang: "en", botEnabled: true,
  walletAddress: "Disturborme.ton", tonDepositAddress: "", isOwner: false,
  gramUsd: 2.42, starGramRate: 0.0082,
  premiumPlans: { 3: 5.4, 6: 9.8, 12: 16.5 },
  selectedPremiumMonths: 3, anonPostFee: 22,
};

const I18N = {
  en: { market:"Market", giveaway:"Giveaway", all:"All", newyear:"New Year", storage:"Storage", buyStars:"Buy Stars", buyPremium:"Buy Premium", nftGifts:"NFT Gifts", nftUsernames:"NFT Usernames", anonNumbers:"Anonymous Numbers", createGw:"Create Giveaway", publishGw:"Done — Publish Giveaway", allFeatures:"All Features", happyNy:"Happy New Year!", anonPostTitle:"Anonymous Post to @joiwi", payAndPost:"Pay & Post Anonymously", myStorage:"My Storage", deposit:"Deposit", topupBtn:"Topup Balance" },
  ru: { market:"Маркет", giveaway:"Розыгрыш", all:"Все", newyear:"Новый год", storage:"Склад", buyStars:"Купить звёзды", buyPremium:"Купить Premium", nftGifts:"NFT Подарки", nftUsernames:"NFT Юзернеймы", anonNumbers:"Анонимные номера", createGw:"Создать розыгрыш", publishGw:"Готово — Опубликовать", allFeatures:"Все функции", happyNy:"С Новым годом!", anonPostTitle:"Анонимный пост в @joiwi", payAndPost:"Оплатить и опубликовать", myStorage:"Мой склад", deposit:"Пополнить", topupBtn:"Пополнить баланс" },
  uk: { market:"Маркет", giveaway:"Розіграш", all:"Усі", newyear:"Новий рік", storage:"Склад", buyStars:"Купити зірки", buyPremium:"Купити Premium", nftGifts:"NFT Подарунки", nftUsernames:"NFT Юзернейми", anonNumbers:"Анонімні номери", createGw:"Створити розіграш", publishGw:"Готово — Опублікувати", allFeatures:"Усі функції", happyNy:"З Новим роком!", anonPostTitle:"Анонімний пост у @joiwi", payAndPost:"Оплатити та опублікувати", myStorage:"Мій склад", deposit:"Поповнити", topupBtn:"Поповнити баланс" },
};

let tonConnectUI = null;

function toast(msg) {
  const el = document.getElementById("toast");
  el.textContent = msg;
  el.classList.remove("hidden");
  clearTimeout(window.__toastTimer);
  window.__toastTimer = setTimeout(() => el.classList.add("hidden"), 2800);
}

async function api(path, options = {}) {
  const res = await fetch(path, {
    ...options,
    headers: { "Content-Type": "application/json", "X-Telegram-Init-Data": tg?.initData || "", ...(options.headers || {}) },
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || "Request failed");
  return data;
}

function applyLanguage(lang) {
  const code = I18N[lang] ? lang : "en";
  const t = I18N[code];
  state.lang = code;
  localStorage.setItem("paidsgame_lang", code);
  const sel = document.getElementById("langSelect");
  if (sel) sel.value = code;
  const navMap = { market:t.market, giveaway:t.giveaway, all:t.all, newyear:t.newyear, storage:t.storage };
  document.querySelectorAll(".nav-btn").forEach((b) => { const lbl = b.querySelector("span:last-child"); if (lbl && navMap[b.dataset.tab]) lbl.textContent = navMap[b.dataset.tab]; });
  const setText = (s, v) => { const el = document.querySelector(s); if (el) el.textContent = v; };
  setText('[data-open-modal="starsModal"] .mc-title', t.buyStars);
  setText('[data-open-modal="premiumModal"] .mc-title', t.buyPremium);
  setText("#openGiftsBtn .mc-title", t.nftGifts);
  setText("#openUsernamesBtn .mc-title", t.nftUsernames);
  setText("#openNumbersBtn .mc-title", t.anonNumbers);
  setText("#tab-giveaway h2", t.createGw);
  setText("#publishGwBtn", t.publishGw);
  setText("#tab-all h2", t.allFeatures);
  setText("#tab-newyear h2", t.happyNy);
  setText("#tab-newyear h3", t.anonPostTitle);
  setText("#sendAnonPostBtn", t.payAndPost);
  setText("#tab-storage h2", t.myStorage);
  setText("#depositModal h3", t.deposit);
  setText("#topupBalanceBtn", t.topupBtn);
}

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

async function loadMe() {
  const user = tg?.initDataUnsafe?.user;
  if (user?.photo_url) { const img = document.getElementById("userAvatar"); img.src = user.photo_url; img.style.display = "block"; document.getElementById("userAvatarFallback").style.display = "none"; }
  else if (user?.first_name) { document.getElementById("userAvatarFallback").textContent = user.first_name[0].toUpperCase(); }
  try {
    const data = await api("/api/me");
    state.balance = data.balance;
    state.botEnabled = data.bot_enabled !== false;
    state.walletAddress = data.wallet_address || "Disturborme.ton";
    state.tonDepositAddress = data.ton_deposit_address || "";
    state.isOwner = !!data.is_owner;
    state.anonPostFee = data.anon_post_fee ?? 22;
    document.getElementById("balanceValue").textContent = state.balance.toFixed(2);
    document.getElementById("anonFeeLabel").textContent = state.anonPostFee;
    if (data.lang) applyLanguage(data.lang);
    if (state.isOwner) { document.getElementById("ownerOverrideCard").classList.remove("hidden"); loadOwnerHistory(); }
  } catch (e) { console.warn(e.message); }
}

function startPriceEngine() {
  setInterval(() => {
    const delta = (Math.random() - 0.48) * 0.03;
    state.gramUsd = Math.max(0.2, state.gramUsd * (1 + delta));
    state.starGramRate = Math.max(0.002, state.starGramRate * (1 - delta * 0.5));
    const cls = delta >= 0 ? "tick-up" : "tick-down";
    const arrow = delta >= 0 ? "▲" : "▼";
    const pct = Math.abs(delta * 100).toFixed(2);
    document.getElementById("gramPriceTicker").innerHTML = `$${state.gramUsd.toFixed(3)} <em class="${cls}">${arrow} ${pct}%</em>`;
    updateOrderTotals();
  }, 5000);
}

function updateOrderTotals() {
  const starAmt = Math.min(10000, Math.max(50, Number(document.getElementById("starsAmount").value || 50)));
  document.getElementById("starsTotalGram").textContent = `${(starAmt * state.starGramRate).toFixed(2)} 💎✨`;
  document.getElementById("premiumTotalGram").textContent = `${state.premiumPlans[state.selectedPremiumMonths].toFixed(2)} 💎✨`;
}

function switchTab(tabName) {
  document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));
  document.querySelectorAll(".nav-btn").forEach((b) => b.classList.remove("active"));
  document.getElementById(`tab-${tabName}`)?.classList.add("active");
  document.querySelector(`.nav-btn[data-tab="${tabName}"]`)?.classList.add("active");
  if (tabName === "storage") loadStorage();
  if (tabName === "giveaway") drawGiveawayBanner();
  if (tabName === "all" && state.isOwner) loadOwnerHistory();
}

document.querySelectorAll(".nav-btn").forEach((b) => b.addEventListener("click", () => switchTab(b.dataset.tab)));
document.querySelectorAll("[data-nav]").forEach((b) => b.addEventListener("click", () => switchTab(b.dataset.nav)));
document.getElementById("langSelect")?.addEventListener("change", async (e) => {
  applyLanguage(e.target.value);
  try { await api("/api/lang", { method: "POST", body: JSON.stringify({ lang: e.target.value }) }); } catch {}
});
document.querySelectorAll("[data-open-modal]").forEach((b) => b.addEventListener("click", () => { updateOrderTotals(); document.getElementById(b.dataset.openModal).classList.remove("hidden"); }));
document.querySelectorAll("[data-close-modal]").forEach((b) => b.addEventListener("click", () => document.getElementById(b.dataset.closeModal).classList.add("hidden")));
document.getElementById("openDepositBtn").addEventListener("click", () => document.getElementById("depositModal").classList.remove("hidden"));

const track = document.getElementById("carouselTrack");
const dots = document.querySelectorAll("#carouselDots .dot");
track.addEventListener("scroll", () => { const idx = Math.round(track.scrollLeft / track.clientWidth); dots.forEach((d, i) => d.classList.toggle("active", i === idx)); });
document.querySelectorAll("[data-link]").forEach((el) => el.addEventListener("click", () => tg?.openTelegramLink ? tg.openTelegramLink(el.dataset.link) : window.open(el.dataset.link, "_blank")));
document.getElementById("shareRefBanner").addEventListener("click", () => {
  const url = `https://t.me/share/url?url=${encodeURIComponent(window.location.origin)}&text=${encodeURIComponent("Join Paidsgame!")}`;
  tg?.openTelegramLink ? tg.openTelegramLink(url) : window.open(url, "_blank");
});

try {
  if (window.TON_CONNECT_UI) {
    tonConnectUI = new TON_CONNECT_UI.TonConnectUI({
      manifestUrl: `${window.location.origin}/tonconnect-manifest.json`,
      buttonRootId: "tonConnectMount",
      actionsConfiguration: { twaReturnUrl: window.location.href },
    });
  }
} catch {}

document.getElementById("topupBalanceBtn").addEventListener("click", async () => {
  const amt = parseFloat(document.getElementById("depositAmount").value || "0.1");
  if (!amt || amt <= 0) return toast("Enter a valid deposit amount");
  try {
    let boc = "";
    if (tonConnectUI && state.tonDepositAddress) {
      if (!tonConnectUI.connected) await tonConnectUI.openModal();
      const tx = await tonConnectUI.sendTransaction({
        validUntil: Math.floor(Date.now() / 1000) + 300,
        network: "-239",
        messages: [{ address: state.tonDepositAddress, amount: String(Math.round(amt * 1e9)) }],
      });
      boc = tx?.boc || "";
    }
    const res = await api("/api/deposit/confirm", { method: "POST", body: JSON.stringify({ amount: amt, boc }) });
    state.balance = res.balance;
    document.getElementById("balanceValue").textContent = state.balance.toFixed(2);
    document.getElementById("depositModal").classList.add("hidden");
    toast(`Deposited ${amt.toFixed(2)} Grams!`);
  } catch (err) { toast(err.message || "Deposit cancelled"); }
});

document.getElementById("starsAmount").addEventListener("input", updateOrderTotals);
document.querySelectorAll(".plan-btn").forEach((b) => b.addEventListener("click", () => {
  document.querySelectorAll(".plan-btn").forEach((x) => x.classList.remove("active"));
  b.classList.add("active");
  state.selectedPremiumMonths = Number(b.dataset.months);
  updateOrderTotals();
}));

document.getElementById("confirmStarsBtn").addEventListener("click", async () => {
  const recipient = document.getElementById("starsRecipient").value.trim();
  const amount = Math.min(10000, Math.max(50, Number(document.getElementById("starsAmount").value || 0)));
  if (!recipient) return toast("Enter recipient @username");
  try {
    const res = await api("/api/order", { method: "POST", body: JSON.stringify({ item_type:"stars", recipient, detail:`${amount} Stars`, cost_gram:Number((amount * state.starGramRate).toFixed(4)) }) });
    state.balance = res.balance; document.getElementById("balanceValue").textContent = state.balance.toFixed(2);
    document.getElementById("starsModal").classList.add("hidden"); toast("Order successful!");
  } catch (err) { toast(err.message); }
});

document.getElementById("confirmPremiumBtn").addEventListener("click", async () => {
  const recipient = document.getElementById("premiumRecipient").value.trim();
  if (!recipient) return toast("Enter recipient @username");
  try {
    const res = await api("/api/order", { method: "POST", body: JSON.stringify({ item_type:"premium", recipient, detail:`${state.selectedPremiumMonths} Months`, cost_gram:state.premiumPlans[state.selectedPremiumMonths] }) });
    state.balance = res.balance; document.getElementById("balanceValue").textContent = state.balance.toFixed(2);
    document.getElementById("premiumModal").classList.add("hidden"); toast("Order successful!");
  } catch (err) { toast(err.message); }
});

async function loadListings(category, title, emptyText) {
  document.getElementById("listingsTitle").textContent = title;
  const content = document.getElementById("listingsContent");
  try {
    const data = await api(`/api/listings?category=${category}`);
    document.getElementById("listingsCount").textContent = data.items.length;
    if (!data.items.length) { content.innerHTML = emptyText; content.className = "empty-state"; return; }
    content.className = "";
    content.innerHTML = data.items.map((item) => `<div class="listing-item"><div><strong>${item.title}</strong><div class="muted tiny">Seller @${item.owner_username || "user"}</div></div><button class="btn-secondary" onclick="buyListing('${category}','${item.title}',${item.price_gram})">${item.price_gram} 💎</button></div>`).join("");
  } catch { content.innerHTML = emptyText; }
}

window.buyListing = async (category, title, price) => {
  const map = { gift:"nft_gift", username:"nft_username", number:"anon_number" };
  try {
    const res = await api("/api/order", { method: "POST", body: JSON.stringify({ item_type:map[category], recipient:title, detail:title, cost_gram:price }) });
    state.balance = res.balance; document.getElementById("balanceValue").textContent = state.balance.toFixed(2); toast(`Purchased ${title}!`);
  } catch (err) { toast(err.message); }
};

document.getElementById("openGiftsBtn").onclick = () => loadListings("gift", "NFT Gifts", "No gifts listed yet");
document.getElementById("openUsernamesBtn").onclick = () => loadListings("username", "NFT Usernames", "No usernames listed yet");
document.getElementById("openNumbersBtn").onclick = () => loadListings("number", "Anonymous Numbers (+888)", "No numbers listed yet");

function drawGiveawayBanner() {
  const canvas = document.getElementById("gwBannerCanvas");
  const ctx = canvas.getContext("2d");
  const W = canvas.width, H = canvas.height;
  ctx.fillStyle = "#07090e"; ctx.fillRect(0, 0, W, H);
  [["rgba(56,189,248,0.28)",530],["rgba(52,211,153,0.24)",570],["rgba(34,211,238,0.22)",610]].forEach(([c,y0],i) => {
    ctx.beginPath(); ctx.moveTo(0, H);
    for (let x = 0; x <= W; x += 24) ctx.lineTo(x, y0 + Math.sin(x/210 + i*1.1) * (28 + i*6));
    ctx.lineTo(W, H); ctx.closePath(); ctx.fillStyle = c; ctx.fill();
  });
  ctx.fillStyle = "#94ebff"; ctx.font = "bold 26px sans-serif"; ctx.fillText("PAIDSGAME GIVEAWAY", 82, 130);
  ctx.fillStyle = "#34d399"; ctx.fillRect(82, 148, 250, 3);
  const prize = (document.getElementById("gwPrize").value || "100 TON").toUpperCase().slice(0, 16);
  ctx.fillStyle = "#fff"; ctx.font = "bold 92px sans-serif"; ctx.fillText(prize, 80, 290);
  const host = document.getElementById("gwHost").value || "@Paidsmarkets";
  ctx.fillStyle = "#cbd5e1"; ctx.font = "34px sans-serif"; ctx.fillText(`Hosted by ${host}`, 82, 360);
  ctx.save(); ctx.shadowColor = "rgba(180,240,255,0.55)"; ctx.shadowBlur = 32;
  ctx.fillStyle = "rgba(14,18,26,0.95)"; ctx.strokeStyle = "rgba(255,255,255,0.88)"; ctx.lineWidth = 4;
  ctx.beginPath(); ctx.roundRect(850, 150, 310, 310, 48); ctx.fill(); ctx.stroke(); ctx.restore();
  ctx.fillStyle = "#fff"; ctx.font = "bold 124px sans-serif"; ctx.textAlign = "center"; ctx.textBaseline = "middle"; ctx.fillText("PM", 1005, 310);
  ctx.textAlign = "left"; ctx.textBaseline = "alphabetic";
}

["gwPrize","gwHost"].forEach((id) => document.getElementById(id).addEventListener("input", drawGiveawayBanner));
document.getElementById("gwJoinCount")?.addEventListener("input", (e) => {
  const n = Math.min(6, Math.max(0, Number(e.target.value || 0)));
  const box = document.getElementById("gwJoinBoxes"); box.innerHTML = "";
  for (let i = 1; i <= n; i++) { const inp = document.createElement("input"); inp.className = "input gw-join-input"; inp.placeholder = `Required group #${i} (@username)`; box.appendChild(inp); }
});

function fileToBase64(file) {
  return new Promise((resolve) => { if (!file) return resolve(""); const r = new FileReader(); r.onload = () => resolve(r.result); r.readAsDataURL(file); });
}

document.getElementById("publishGwBtn").onclick = async () => {
  const title = document.getElementById("gwTitle").value.trim();
  const prize = document.getElementById("gwPrize").value.trim();
  const post_target = document.getElementById("gwPostTarget").value.trim();
  if (!title || !prize || !post_target) return toast("Fill in Title, Prize, and Where to post (@username).");
  const colorMap = { green:"🟢", red:"🔴", blue:"🔵", white:"⚪️" };
  const btn = `${colorMap[document.getElementById("gwBtnColor").value] || "🔵"} ${document.getElementById("gwBtnLabel").value.trim() || "Participate"}`;
  const join_groups = Array.from(document.querySelectorAll(".gw-join-input")).map((el) => el.value.trim()).filter(Boolean);
  const imgFile = document.getElementById("gwImageInput").files[0];
  try {
    await api("/api/giveaway/create", { method:"POST", body:JSON.stringify({ title, prize, host_handle:document.getElementById("gwHost").value.trim() || "@Paidsmarkets", winners:Number(document.getElementById("gwWinners").value || 1), duration_hours:Number(document.getElementById("gwDuration").value || 24), button_text:btn, join_groups, target_chats:[post_target], image_b64:imgFile ? await fileToBase64(imgFile) : "" }) });
    toast("Giveaway queued!");
  } catch (err) { toast(err.message); }
};

document.getElementById("saveOverrideBtn")?.addEventListener("click", async () => {
  try { await api("/api/giveaway/override_winner", { method:"POST", body:JSON.stringify({ giveaway_id:Number(document.getElementById("overrideGwId").value || 0), winners:document.getElementById("overrideWinner").value.trim() }) }); toast("Manual winner saved."); } catch (err) { toast(err.message); }
});

document.getElementById("sendAnonPostBtn").addEventListener("click", async () => {
  const message = document.getElementById("nyMessage").value.trim();
  if (!message) return toast("Write your message first");
  const imgFile = document.getElementById("nyImageInput").files[0];
  try {
    const res = await api("/api/newyear/anon_post", { method:"POST", body:JSON.stringify({ message, image_b64:imgFile ? await fileToBase64(imgFile) : "" }) });
    state.balance = res.balance; document.getElementById("balanceValue").textContent = state.balance.toFixed(2); document.getElementById("nyMessage").value = ""; toast("Queued for @joiwi!");
  } catch (err) { toast(err.message); }
});

async function loadStorage() {
  const box = document.getElementById("storageList");
  try {
    const data = await api("/api/storage");
    if (!data.items.length) { box.className = "empty-state"; box.textContent = "No stored items yet"; return; }
    box.className = "";
    box.innerHTML = data.items.map((item) => `<div class="listing-item" style="flex-direction:column;align-items:stretch;"><div style="display:flex;justify-content:space-between;"><strong>${item.title}</strong><span class="muted tiny">${item.category}</span></div><div class="row-2"><input class="input" id="seller_${item.id}" type="text" placeholder="@seller" value="${item.owner_username || ""}" /><input class="input" id="price_${item.id}" type="number" step="0.1" value="${item.price_gram || 0}" /></div><button class="btn-secondary" onclick="saveStorageListing(${item.id})">Save & List in Market</button></div>`).join("");
  } catch { box.textContent = "Could not load storage"; }
}

window.saveStorageListing = async (id) => {
  try {
    await api("/api/storage/price", { method:"POST", body:JSON.stringify({ id, price_gram:Number(document.getElementById(`price_${id}`).value || 0), seller_username:document.getElementById(`seller_${id}`).value.trim() }) });
    toast("Saved!");
  } catch (err) { toast(err.message); }
};

async function loadOwnerHistory() {
  if (!state.isOwner) return;
  const panel = document.getElementById("ownerHistoryPanel");
  const list = document.getElementById("ownerHistoryList");
  panel.classList.remove("hidden");
  try {
    const data = await api("/api/history");
    state.botEnabled = data.bot_enabled !== false; updatePowerBadge();
    list.className = data.history.length ? "" : "empty-state";
    list.innerHTML = data.history.length ? data.history.map((h) => `<div class="history-row"><strong>${String(h.event_type || "").toUpperCase()}</strong> · @${h.actor_username || "user"} · ${Number(h.amount || 0).toFixed(2)}<br/><span class="muted">${h.chat_title || ""} — ${h.details || ""}</span></div>`).join("") : "No history yet";
  } catch (err) { list.textContent = err.message; }
}

function updatePowerBadge() {
  const b = document.getElementById("botPowerBadge");
  if (!b) return;
  b.textContent = state.botEnabled ? "BOT: ON" : "BOT: OFF";
  b.style.color = state.botEnabled ? "#34d399" : "#f87171";
}

async function setBotPower(enabled) {
  try { const res = await api("/api/owner/bot_power", { method:"POST", body:JSON.stringify({ enabled }) }); state.botEnabled = !!res.bot_enabled; updatePowerBadge(); toast(state.botEnabled ? "Bot ON" : "Bot OFF"); } catch (err) { toast(err.message); }
}

document.getElementById("botOnBtn")?.addEventListener("click", () => setBotPower(true));
document.getElementById("botOffBtn")?.addEventListener("click", () => setBotPower(false));

function startSnow() {
  const canvas = document.getElementById("snowCanvas");
  const ctx = canvas.getContext("2d");
  const resize = () => { canvas.width = canvas.offsetWidth || 480; canvas.height = canvas.offsetHeight || 560; };
  resize(); window.addEventListener("resize", resize);
  const flakes = Array.from({ length: 42 }, () => ({ x:Math.random()*canvas.width, y:Math.random()*canvas.height, r:1.5+Math.random()*2.5, s:.6+Math.random()*1.4 }));
  (function loop() {
    ctx.clearRect(0, 0, canvas.width, canvas.height); ctx.fillStyle = "rgba(255,255,255,0.75)";
    flakes.forEach((f) => { ctx.beginPath(); ctx.arc(f.x, f.y, f.r, 0, Math.PI*2); ctx.fill(); f.y += f.s; f.x += Math.sin(f.y/30)*0.4; if (f.y > canvas.height) { f.y = -5; f.x = Math.random()*canvas.width; } });
    requestAnimationFrame(loop);
  })();
}

applyLanguage(localStorage.getItem("paidsgame_lang") || "en");
runSplash(); loadMe(); startPriceEngine(); drawGiveawayBanner(); startSnow();
