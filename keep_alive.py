<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no, viewport-fit=cover" />
  <title>Paidsgame Market</title>
  <script src="https://telegram.org/js/telegram-web-app.js"></script>
  <script src="https://unpkg.com/@tonconnect/ui@2.0.9/dist/tonconnect-ui.min.js"></script>
  <script src="https://cdnjs.cloudflare.com/ajax/libs/pako/2.1.0/pako.min.js"></script>
  <script src="https://cdnjs.cloudflare.com/ajax/libs/bodymovin/5.12.2/lottie.min.js"></script>
  <link rel="stylesheet" href="/static/styles.css?v=10" />
</head>
<body>
  <canvas id="snowCanvas"></canvas>
  <div id="founderIntro" class="founder-intro" aria-hidden="true">~ Founder <span>Akshay</span></div>


  <!-- Maintenance / Under Construction Overlay (OFF state) -->
  <div id="maintOverlay" class="maint-overlay">
    <h2 style="font-size:26px;font-weight:800;margin-bottom:8px;">Under Construction</h2>
    <p class="small-note" style="font-size:13.5px;margin-bottom:22px;">Paidsgame is temporarily paused for upgrades. Please check back soon!</p>
    <div style="display:flex;flex-direction:column;align-items:center;gap:8px;margin-bottom:22px;">
      <div style="display:flex;align-items:center;justify-content:center;gap:8px;">
        <div class="friend-emoji" style="width:82px;height:82px;" data-tg-emoji="5471981853445463256"></div>
        <div class="friend-emoji mid" style="width:96px;height:96px;" data-tg-emoji="5366288132834599020"></div>
        <div class="friend-emoji" style="width:82px;height:82px;" data-tg-emoji="5222153814974410852"></div>
      </div>
      <div style="display:flex;align-items:center;justify-content:center;gap:8px;">
        <div class="friend-emoji" style="width:82px;height:82px;" data-tg-emoji="5163643200623084548"></div>
        <div class="friend-emoji mid" style="width:96px;height:96px;" data-tg-emoji="5163421919613027749"></div>
        <div class="friend-emoji" style="width:82px;height:82px;" data-tg-emoji="5166100669240706568"></div>
      </div>
    </div>
    <button id="maintTurnOnBtn" class="glass-btn primary" type="button" style="display:none;">Turn On Bot</button>
  </div>

  <!-- Borderless Splash Screen -->
  <div id="splashOverlay" class="splash-overlay">
    <div id="splashBrandRow" class="splash-brand-row">
      <!-- Exact Interlocked PM Monogram: P = Sky Blue, M = White -->
      <svg class="splash-logo-svg" viewBox="52 46 88 80" xmlns="http://www.w3.org/2000/svg">
        <!-- P (Sky Blue) -->
        <path d="M72.6 85.9 L67.3 86.2 L63.2 87.9 L60.6 90.2 L58.5 93.6 L57.6 97.5 L57.6 120.2 L69.8 120.2 L69.8 97.9 L70.9 96.8 L78.8 96.8 Z M73.5 52.7 L73.9 54.0 L79.5 63.6 L83.6 63.6 L86.2 64.1 L89.2 65.8 L91.9 69.0 L93.0 72.9 L93.0 75.9 L92.1 79.3 L90.2 82.3 L96.0 92.1 L97.7 90.8 L101.1 87.0 L103.1 83.2 L104.2 79.9 L104.8 76.5 L104.8 72.0 L104.1 67.9 L102.6 63.9 L100.5 60.8 L97.5 57.8 L95.1 56.1 L90.9 54.2 L85.1 52.9 Z M57.6 52.7 L57.6 89.2 L61.7 85.3 L66.0 83.4 L69.8 83.1 L69.9 75.6 L74.2 83.1 L83.1 82.9 L86.2 81.8 L69.8 52.7 Z" fill="#5cb8ff" fill-rule="evenodd"/>
        <!-- M (White) -->
        <path d="M87.9 84.2 L83.4 85.9 L75.9 86.1 L82.1 96.8 L88.7 95.8 L93.4 93.8 Z M122.2 52.7 L108.2 76.9 L106.3 83.6 L104.8 86.8 L102.4 90.4 L98.4 93.9 L96.2 98.1 L95.6 97.9 L94.7 96.4 L89.8 98.6 L83.8 99.8 L91.7 113.4 L100.1 113.4 L121.9 75.8 L122.1 120.2 L134.2 120.2 L134.2 52.7 Z" fill="#ffffff" fill-rule="evenodd"/>
      </svg>
      <div class="splash-reveal">
        <div class="splash-wordmark">Paids Market</div>
        <div class="splash-sub">powered by @Paidsmarkets</div>
      </div>
    </div>

    <!-- 3 Big Animated Telegram Custom Emojis sitting together like 3 friends -->
    <div id="splashFriends" class="splash-friends">
      <div class="friend-emoji" data-tg-emoji="5357147613500061768"></div>
      <div class="friend-emoji mid" data-tg-emoji="5210673500536222056"></div>
      <div class="friend-emoji" data-tg-emoji="5454375017267617642"></div>
    </div>

  </div>

  <div id="toast" class="toast glass-strong"></div>

  <main class="app-shell">
    <header class="top-bar glass">
        <div id="userAvatarBox" class="user-square">P</div>
        <div class="top-right-pills">
          <button id="ticketPillBtn" class="glass-btn ticket-pill" type="button" aria-label="Paidsgame Tickets">
            <span class="tg-emoji-box tg-emoji-sm" data-tg-emoji="5406595657878220722" style="pointer-events:none;"></span>
            <span id="userTicketsVal">0</span>
          </button>
          <div class="balance-pill" id="gramMenuBtn" style="cursor:pointer;">
            <span id="gramBalanceVal" class="balance-value">0</span>
            <span class="tg-emoji-box tg-emoji-sm gram-diamond" data-tg-emoji="5310175153911541848" style="pointer-events:none;"></span>
          </div>
          <button id="openDepositBtn" class="glass-btn plus-circle-btn" type="button" aria-label="Deposit Gram">
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-width="2.4" stroke-linecap="round"><path d="M12 5v14M5 12h14"/></svg>
          </button>
        </div>
      <svg class="topbar-pm-svg" viewBox="52 46 88 80" xmlns="http://www.w3.org/2000/svg" aria-label="Paids Market">
        <path d="M72.6 85.9 L67.3 86.2 L63.2 87.9 L60.6 90.2 L58.5 93.6 L57.6 97.5 L57.6 120.2 L69.8 120.2 L69.8 97.9 L70.9 96.8 L78.8 96.8 Z M73.5 52.7 L73.9 54.0 L79.5 63.6 L83.6 63.6 L86.2 64.1 L89.2 65.8 L91.9 69.0 L93.0 72.9 L93.0 75.9 L92.1 79.3 L90.2 82.3 L96.0 92.1 L97.7 90.8 L101.1 87.0 L103.1 83.2 L104.2 79.9 L104.8 76.5 L104.8 72.0 L104.1 67.9 L102.6 63.9 L100.5 60.8 L97.5 57.8 L95.1 56.1 L90.9 54.2 L85.1 52.9 Z M57.6 52.7 L57.6 89.2 L61.7 85.3 L66.0 83.4 L69.8 83.1 L69.9 75.6 L74.2 83.1 L83.1 82.9 L86.2 81.8 L69.8 52.7 Z" fill="#5cb8ff" fill-rule="evenodd"/>
        <path d="M87.9 84.2 L83.4 85.9 L75.9 86.1 L82.1 96.8 L88.7 95.8 L93.4 93.8 Z M122.2 52.7 L108.2 76.9 L106.3 83.6 L104.8 86.8 L102.4 90.4 L98.4 93.9 L96.2 98.1 L95.6 97.9 L94.7 96.4 L89.8 98.6 L83.8 99.8 L91.7 113.4 L100.1 113.4 L121.9 75.8 L122.1 120.2 L134.2 120.2 L134.2 52.7 Z" fill="#ffffff" fill-rule="evenodd"/>
      </svg>
    </header>
    <!-- TAB 1: MARKET -->
    <section id="tab-market" class="tab-panel active">


      <!-- Chat Stars Rain Strip -->
      <div class="rain-strip glass">
        <span style="display:inline-flex;align-items:center;gap:5px;">
          <span class="tg-emoji-box tg-emoji-sm" data-tg-emoji="5418238674267556907"></span>
          <span>Chat Stars Rain: <strong id="rainStarsVal">0</strong></span>
          <span class="tg-emoji-box tg-emoji-sm" data-tg-emoji="5418017294473251153"></span>
        </span>
        <div style="display:inline-flex;align-items:center;gap:6px;">
          <button id="langMenuBtn" class="glass-btn lang-flag-btn" type="button" aria-label="Language">
            <span id="langBtnEmoji" class="tg-emoji-box tg-emoji-xs" data-tg-emoji="5202021044105257611" style="pointer-events:none;"></span>
          </button>
          <button id="convertRainBtn" class="glass-btn" style="padding:5px 12px;font-size:11px;" type="button">Convert to gram</button>
        </div>
      </div>

      <!-- Owner Only Controls (Right side / top) -->
      <div id="ownerBar" class="owner-bar">
        <button id="toggleMaintBtn" class="glass-btn danger" type="button">Turn Off Bot</button>
        <button id="toggleDemoBtn" class="glass-btn" type="button">Demo Mode: OFF</button>
        <button id="openOwnerRequestsBtn" class="glass-btn primary" type="button">Requests</button>
      </div>

      <!-- Swipeable Banners -->
      <div class="banner-track">
        <a class="banner-card glass" href="https://t.me/Joiwi" target="_blank" rel="noopener">
          <div><h3>Join @Joiwi</h3><p>Weekly ads &amp; community drops</p></div>
          <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="#7cb9ff" stroke-width="2"><path d="M22 2L11 13M22 2l-7 20-4-9-9-4 20-7z"/></svg>
        </a>
        <a class="banner-card glass" href="https://t.me/Itspaids" target="_blank" rel="noopener">
          <div><h3>Info @Itspaids</h3><p>Guides &amp; verified updates</p></div>
          <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-width="2"><circle cx="12" cy="12" r="9"/><path d="M12 16v-4M12 8h.01"/></svg>
        </a>
        <button class="banner-card glass" type="button" id="shareEarnBtn" style="text-align:left;">
          <div><h3>Share &amp; earn Grams</h3><p>Invite friends to Paidsgame</p></div>
          <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="#38e59b" stroke-width="2"><circle cx="18" cy="5" r="3"/><circle cx="6" cy="12" r="3"/><circle cx="18" cy="19" r="3"/><path d="M8.6 13.5l6.8 4M15.4 6.5l-6.8 4"/></svg>
        </button>
      </div>

      <div class="section-head">
        <h2>Marketplace</h2>
        <span class="live-chip"><span class="live-dot"></span><span id="liveTonPrice">Live</span></span>
      </div>

      <div class="catalog-grid">
        <div class="cat-card glass" data-order-category="stars">
          <div class="cat-icon"><svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="#7cb9ff" stroke-width="2"><polygon points="12 2 15.1 8.3 22 9.3 17 14.1 18.2 21 12 17.7 5.8 21 7 14.1 2 9.3 8.9 8.3 12 2"/></svg></div>
          <div class="cat-title">Telegram Stars</div>
          <div class="cat-sub">50 – 10,000 Stars</div>
          <div id="priceStarsHint" class="cat-price">Loading...</div>
        </div>

        <div class="cat-card glass" data-order-category="premium">
          <div class="cat-icon"><svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-width="2"><path d="M12 2l8 6-8 14L4 8l8-6z"/></svg></div>
          <div class="cat-title">Premium</div>
          <div class="cat-sub">3 / 6 / 12 Months</div>
          <div id="pricePremiumHint" class="cat-price">Loading...</div>
        </div>

        <div class="cat-card glass" id="openAboutHistoryBtn">
          <div class="cat-icon"><svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="#38e59b" stroke-width="2"><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/></svg></div>
          <div class="cat-title">About Us &amp; History</div>
          <div class="cat-sub">Info, links &amp; all activity</div>
          <div class="cat-price">View</div>
        </div>

        <div class="cat-card glass" data-order-category="username">
          <div class="cat-icon"><svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="#a8d4ff" stroke-width="2"><circle cx="12" cy="12" r="4"/><path d="M16 8v5a3 3 0 0 0 6 0v-1a10 10 0 1 0-4 8"/></svg></div>
          <div class="cat-title">Usernames</div>
          <div class="cat-sub">Collectible handles</div>
          <div class="cat-price">Order</div>
        </div>

        <div class="cat-card glass wide" data-order-category="number">
          <div style="display:flex;align-items:center;gap:12px;">
            <div class="cat-icon"><svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-width="2"><rect x="5" y="2" width="14" height="20" rx="3"/><path d="M10 18h4"/></svg></div>
            <div><div class="cat-title">Anonymous Numbers</div><div class="cat-sub">+888 Telegram numbers</div></div>
          </div>
          <div class="cat-price">Order</div>
        </div>
      </div>
    </section>

    <!-- TAB 2: GIVEAWAY -->
    <section id="tab-giveaway" class="tab-panel">
      <div class="section-head"><h2>Giveaway Studio</h2></div>
      <div class="card glass">
        <div class="form-group">
          <label class="form-label">Add Target Group / Channel (up to 7)</label>
          <div style="display:flex;gap:8px;">
            <input id="gwTargetInput" class="glass-input" type="text" placeholder="@group or @channel" />
            <button id="addGwGroupBtn" class="glass-btn primary" type="button" style="width:46px;padding:0;">+</button>
          </div>
          <div id="gwValidateStatus" class="status-msg"></div>
          <div id="gwGroupsList" class="pill-row" style="margin-top:6px;"></div>
        </div>

        <div class="form-group">
          <label class="form-label">Hosted by (auto-checks bot admin)</label>
          <input id="gwHostedByInput" class="glass-input" type="text" placeholder="@Paidsmarkets" />
        </div>

        <div class="form-group">
          <label class="form-label">Short Prize Description</label>
          <input id="gwPrizeInput" class="glass-input" type="text" placeholder="e.g. 500 Telegram Stars" maxlength="80" />
        </div>

        <div class="form-group">
          <label class="form-label">Description (shown in Telegram post)</label>
          <textarea id="gwDescInput" class="glass-textarea" rows="2" placeholder="Rules or extra details..."></textarea>
        </div>

        <div class="form-group" style="margin-bottom:10px;">
          <label class="form-label">Duration (Days / Hours 1–24 / Minutes 0–60)</label>
          <div class="gw-dur-row">
            <div><span class="mini-lbl">Days</span><input id="gwDaysInput" class="glass-input" type="number" value="0" min="0" max="30" /></div>
            <div><span class="mini-lbl">Hours</span><input id="gwHoursInput" class="glass-input" type="number" value="1" min="0" max="24" /></div>
            <div><span class="mini-lbl">Mins</span><input id="gwMinutesInput" class="glass-input" type="number" value="0" min="0" max="60" /></div>
          </div>
        </div>
        <div class="form-group" style="margin-bottom:12px;">
          <label class="form-label">Winners</label>
          <input id="gwWinnersInput" class="glass-input" type="number" value="1" min="1" max="50" />
        </div>

        <div class="form-group">
          <label class="form-label">Optional Photo from Gallery (empty = AI Banner)</label>
          <input id="gwPhotoInput" class="glass-input" type="file" accept="image/*" />
          <div class="gw-preview-wrap"><canvas id="gwBannerCanvas" width="640" height="340"></canvas></div>
        </div>

        <button id="createGwBtn" class="glass-btn primary full" type="button">Launch Giveaway</button>
      </div>

      <div class="section-head"><h2>Active Giveaways</h2></div>
      <div id="giveawayList"></div>
    </section>

    <!-- TAB 3: GIFT (defaults to Buy Gifts open) -->
    <section id="tab-all" class="tab-panel">
      <div class="gift-mode-row">
        <button class="gift-mode-btn active" type="button" data-gift-mode="buy">
          <span class="tg-emoji-box tg-emoji-sm" data-tg-emoji="5454375017267617642" style="pointer-events:none;"></span>
          <span>Buy Gifts</span>
        </button>
        <button class="gift-mode-btn" type="button" data-gift-mode="rent">
          <span class="tg-emoji-box tg-emoji-sm" data-tg-emoji="5424917782204547462" style="pointer-events:none;"></span>
          <span>Rent Gift</span>
        </button>
        <button class="gift-mode-btn" type="button" data-gift-mode="fragment">
          <span class="tg-emoji-box tg-emoji-sm" data-tg-emoji="5307525253579179294" style="pointer-events:none;"></span>
          <span>Buy Fragment Gift</span>
        </button>
      </div>

      <!-- Unified Horizontal Filter Bar (Buy / Rent / Fragment) -->
      <div class="gift-filter-bar">
        <input id="giftSearchInput" class="glass-input gf-item" type="text" placeholder="Search / #" />
        <div class="gf-dropdown-wrap">
          <button id="giftTypeDropdownBtn" class="glass-btn gf-drop-btn" type="button">
            <span id="giftTypeBtnEmoji" class="tg-emoji-box tg-emoji-xs"></span>
            <span id="giftTypeBtnLabel">Gift Type</span>
            <span style="opacity:.65;font-size:10px;">▾</span>
          </button>
          <div id="giftTypeDropdownMenu" class="gf-dropdown-menu glass-strong"></div>
        </div>
        <div class="gf-dropdown-wrap">
          <button id="giftModelDropdownBtn" class="glass-btn gf-drop-btn" type="button">
            <span id="giftModelBtnLabel">Model</span>
            <span style="opacity:.65;font-size:10px;">▾</span>
          </button>
          <div id="giftModelDropdownMenu" class="gf-dropdown-menu glass-strong"></div>
        </div>
        <div class="gf-dropdown-wrap">
          <button id="giftBgDropdownBtn" class="glass-btn gf-drop-btn" type="button">
            <span id="giftBgBtnSwatch" class="bg-swatch-dot" style="display:none;"></span>
            <span id="giftBgBtnLabel">Background</span>
            <span style="opacity:.65;font-size:10px;">▾</span>
          </button>
          <div id="giftBgDropdownMenu" class="gf-dropdown-menu glass-strong"></div>
        </div>
      </div>

      <!-- BUY GIFTS PANEL (default open) -->
      <div id="giftBuyPanel">
        <div class="section-head">
          <h2 id="selectedNftTypeHeading">Buy Gifts</h2>
          <button id="clearNftTypeBtn" class="glass-btn" type="button" style="display:none;padding:4px 10px;font-size:11px;">Show All</button>
        </div>
        <div id="shop-scroll" class="nft-grid-3"></div>
      </div>

      <!-- RENT GIFT PANEL -->
      <div id="giftRentPanel" style="display:none;">
        <div class="section-head">
          <h2>Paidsgame Rent</h2>
          <span id="rentTotalBadge" class="small-note"></span>
        </div>
        <div id="rent-scroll" class="nft-grid-3"></div>
      </div>

      <!-- BUY FRAGMENT GIFT PANEL -->
      <div id="giftFragPanel" style="display:none;">
        <div class="section-head">
          <h2>Fragment Gifts</h2>
          <span id="fragTotalBadge" class="small-note"></span>
        </div>
        <div id="fragment-scroll" class="nft-grid-3"></div>
        <button id="fragLoadMoreBtn" class="glass-btn full" type="button" style="display:none;margin:10px 0;">Load More Fragment Gifts</button>
      </div>
    </section>

    <!-- TAB 4: NEW YEAR -->
    <section id="tab-newyear" class="tab-panel">
      <div class="card glass ny-hero">
        <svg class="ny-watermark" width="140" height="140" viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-width="1"><path d="M12 2L6 10h3l-4 7h5v5h4v-5h5l-4-7h3L12 2z"/></svg>
        <div class="splash-wordmark" style="font-size:24px;margin-bottom:6px;">Happy New Year</div>
        <p class="small-note" style="color:var(--text-secondary);margin-bottom:14px;">Thanks for being the part of Paids family</p>
        <div class="pill-row" style="justify-content:center;">
          <a class="glass-btn" href="https://t.me/Joiwi" target="_blank" rel="noopener">@Joiwi</a>
          <a class="glass-btn" href="https://t.me/Paidsmarkets" target="_blank" rel="noopener">@Paidsmarkets</a>
          <a class="glass-btn" href="https://t.me/Itspaids" target="_blank" rel="noopener">@Itspaids</a>
        </div>
      </div>

      <div class="card glass">
        <div class="cat-title" style="margin-bottom:6px;">Paid Anonymous Post to @Joiwi</div>
        <div class="small-note" style="margin-bottom:12px;">Cost: <strong>10 gram</strong> per message (photo from gallery).</div>
        <div class="form-group">
          <label class="form-label">Photo from Gallery (optional)</label>
          <input id="nyPhotoFile" class="glass-input" type="file" accept="image/*" />
        </div>
        <div class="form-group">
          <label class="form-label">Anonymous Message</label>
          <textarea id="nyDesc" class="glass-textarea" rows="3" placeholder="Write your anonymous New Year wish or promo..."></textarea>
        </div>
        <button id="submitNyPostBtn" class="glass-btn primary full" type="button">Publish Anonymously (10 gram)</button>
      </div>
    </section>

    <!-- TAB 5: STORAGE -->
    <section id="tab-storage" class="tab-panel">
      <div class="section-head"><h2>Storage &amp; Inventory</h2></div>

      <div class="card glass">
        <div class="cat-title" style="margin-bottom:6px;">Your Inventory</div>
        <p class="small-note">Send any <strong>t.me/nft/...</strong> or <strong>fragment.com/gift/...</strong> link directly in <strong>@Paidsgame</strong> bot to auto-fetch it here (Name, Number, Model, Color &amp; Floor Price).</p>
      </div>

      <div id="storageList" class="nft-grid-3 storage-grid"></div>

      <div class="section-head" style="margin-top:16px;"><h2>My Rented</h2></div>
      <div id="myRentedList" style="display:flex;flex-direction:column;gap:8px;"></div>

      <div class="card glass community-links" style="margin-top:10px;">
        <a class="glass-btn" href="https://t.me/Joiwi" target="_blank" rel="noopener">Group: @Joiwi</a>
        <a class="glass-btn" href="https://t.me/itspaids" target="_blank" rel="noopener">Channel: @itspaids</a>
      </div>

      <div class="card glass" style="margin-top:10px;">
        <div class="row-between" style="margin-bottom:6px;">
          <div class="cat-title">@paidsbank</div>
          <span class="badge-pending">Upcoming</span>
        </div>
        <div class="small-note">Integrated bank vault &amp; escrow coming soon.</div>
      </div>

      <button id="supportDisturborBtn" class="glass-btn full" type="button" style="margin-top:8px;">Support @Disturbor</button>
    </section>
  </main>

  <!-- 5-Tab Bottom Navigation -->
  <nav class="bottom-nav glass-strong">
    <button class="nav-item active" data-tab="market" type="button">
      <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="8" cy="8" r="3"/><circle cx="16" cy="8" r="3"/><circle cx="8" cy="16" r="3"/><circle cx="16" cy="16" r="3"/></svg>
      <span>Market</span>
    </button>
    <button class="nav-item" data-tab="giveaway" type="button">
      <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="3" y="8" width="18" height="13" rx="2"/><path d="M12 8v13M3 12h18"/></svg>
      <span>Giveaway</span>
    </button>
    <button class="nav-item" data-tab="all" type="button">
      <span class="tg-emoji-box tg-emoji-nav" data-tg-emoji="6037175527846975726" style="pointer-events:none;"></span>
      <span>Gifts</span>
    </button>
    <button class="nav-item" data-tab="newyear" type="button">
      <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M12 2L6 10h3l-4 7h5v5h4v-5h5l-4-7h3L12 2z"/></svg>
      <span>New Year</span>
    </button>
    <button class="nav-item" data-tab="storage" type="button">
      <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 8l-9-5-9 5 9 5 9-5z"/><path d="M3 8v8l9 5 9-5V8"/></svg>
      <span>Storage</span>
    </button>
  </nav>

  <!-- Deposit Modal (NO written Disturborme.ton shown) -->
  <div id="depositModal" class="modal-backdrop">
    <div class="modal-sheet glass-strong">
      <div class="modal-head">
        <h3>Deposit gram</h3>
        <button class="glass-btn modal-close" data-close-modal="depositModal" type="button">×</button>
      </div>
      <div class="coin-stage" style="height:108px;flex-direction:column;gap:4px;">
        <span class="tg-emoji-box" style="width:74px;height:74px;" data-tg-emoji="5472363448404809929"></span>
        <span class="small-note" style="color:#fff;font-weight:600;">Connect wallet to top up</span>
      </div>
      <button id="connectWalletBtn" class="glass-btn primary full" style="margin-bottom:8px;" type="button">Connect TON Wallet</button>
      <div id="walletStatusText" class="status-msg" style="text-align:center;margin-bottom:10px;"></div>
      <div class="form-group">
        <label class="form-label">Amount (gram)</label>
        <input id="depositAmountInput" class="glass-input" type="number" step="0.01" min="0.01" value="0.1" />
      </div>
      <button id="sendTonBtn" class="glass-btn primary full" style="margin-bottom:8px;" type="button">Send via Connected Wallet</button>
      <div id="walletFallbackLinks" style="display:flex;gap:8px;margin-bottom:12px;"></div>
      <div class="divider"></div>
      <div class="form-group">
        <label class="form-label">Confirmed On-Chain Transaction Hash</label>
        <input id="depositTxHashInput" class="glass-input" type="text" placeholder="Paste tx hash after wallet confirms" />
      </div>
      <button id="verifyTopupBtn" class="glass-btn primary full" type="button">Topup Balance</button>
    </div>
  </div>

  <!-- Order Modal (Stars / Premium / Usernames / Numbers) -->
  <div id="orderModal" class="modal-backdrop">
    <div class="modal-sheet glass-strong">
      <div class="modal-head">
        <div style="display:flex;align-items:center;gap:8px;">
          <h3 id="orderModalTitle">Place Order</h3>
          <span id="orderTitleEmoji" class="tg-emoji-box tg-emoji-md"></span>
        </div>
        <button class="glass-btn modal-close" data-close-modal="orderModal" type="button">×</button>
      </div>
      <div id="orderFormBody">
        <div id="orderDynamicFields"></div>
        <div class="form-group">
          <label class="form-label">Recipient (@user profile only)</label>
          <div style="display:flex;gap:8px;align-items:center;"><input id="orderRecipientInput" class="glass-input" type="text" placeholder="@username" style="flex:1;" /><button id="buyForSelfBtn" class="glass-btn" type="button" style="white-space:nowrap;font-size:11.5px;padding:8px 10px;">Buy for Yourself</button></div>
          <div id="orderRecipientStatus" class="status-msg"></div>
        </div>
        <div class="form-group">
          <label class="form-label">Notes</label>
          <input id="orderNotesInput" class="glass-input" type="text" placeholder="Optional delivery details" />
        </div>
        <div id="orderSummary" class="card glass" style="padding:11px;margin-bottom:12px;font-size:13px;"></div>
        <button id="confirmOrderBtn" class="glass-btn primary full" type="button">Buy Now</button>
      </div>
      <div id="orderSuccessBody" style="display:none;text-align:center;padding:12px 0;">
        <div id="orderSuccessEmoji" class="tg-emoji-box tg-emoji-lg" style="margin:0 auto 10px;"></div>
        <h3 id="orderSuccessTitle" style="margin-bottom:6px;"></h3>
        <div style="font-size:12px;color:var(--text-secondary);margin-bottom:16px;display:flex;align-items:center;justify-content:center;gap:6px;">
          <span>It will arrive in a few minutes, thanks</span>
          <span id="orderThanksEmoji" class="tg-emoji-box tg-emoji-sm"></span>
        </div>
        <button id="orderOkBtn" class="glass-btn full" type="button">OK</button>
      </div>
    </div>
  </div>

  <!-- NFT Gifts Market Modal (2-column curved cards) -->
  <div id="nftMarketModal" class="modal-backdrop">
    <div class="modal-sheet glass-strong">
      <div class="modal-head">
        <h3>NFT Gifts Market</h3>
        <div style="display:flex;gap:6px;">
          <button id="nftAddGiftsShortcut" class="glass-btn" style="padding:6px 12px;font-size:11.5px;" type="button">Add Gifts</button>
          <button class="glass-btn modal-close" data-close-modal="nftMarketModal" type="button">×</button>
        </div>
      </div>
      <div class="pill-row" style="margin-bottom:10px;">
        <button class="pill-choice active" type="button" data-nft-section="buy">Buy Gift</button>
        <button class="pill-choice" type="button" data-nft-section="rent">Rent Gift</button>
        <button class="pill-choice" type="button" data-nft-section="fragment">Fragment Gift</button>
      </div>
      <div class="pill-row" style="margin-bottom:10px;gap:6px;">
        <input id="nftFilterName" class="glass-input" style="flex:1;min-width:110px;padding:8px 10px;font-size:12px;" placeholder="Search / ID" />
        <input id="nftFilterModel" class="glass-input" style="flex:1;min-width:90px;padding:8px 10px;font-size:12px;" placeholder="Model" />
        <input id="nftFilterColor" class="glass-input" style="flex:1;min-width:95px;padding:8px 10px;font-size:12px;" placeholder="Background" />
        <input id="nftFilterSymbol" class="glass-input" style="flex:1;min-width:90px;padding:8px 10px;font-size:12px;" placeholder="Symbol" />
      </div>
      <div id="nftMarketGrid" class="nft-grid"></div>
    </div>
  </div>

  <!-- Giveaway Group Checklist Modal -->
  <div id="gwJoinModal" class="modal-backdrop">
    <div class="modal-sheet glass-strong">
      <div class="modal-head">
        <h3>Join Groups to Enter</h3>
        <button class="glass-btn modal-close" data-close-modal="gwJoinModal" type="button">×</button>
      </div>
      <div id="gwJoinChecklist" style="display:flex;flex-direction:column;gap:8px;margin-bottom:14px;"></div>
      <button id="gwCheckVerifyBtn" class="glass-btn primary full" type="button">Re-check &amp; Take Part</button>
    </div>
  </div>


  <!-- Wallet Actions Modal (Tap 0.0 gram) -->
  <div id="walletActionsModal" class="modal-backdrop">
    <div class="modal-sheet glass-strong">
      <div class="modal-head">
        <h3>Gram Balance</h3>
        <button class="glass-btn modal-close" data-close-modal="walletActionsModal" type="button">×</button>
      </div>
      <div style="display:grid;grid-template-columns:1fr 1fr;gap:10px;">
        <button id="chooseDepositBtn" class="glass-btn primary" type="button" style="flex-direction:column;padding:18px 12px;border-radius:18px;">
          <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-width="2.2"><path d="M12 5v14M5 12l7 7 7-7"/></svg>
          <span>Deposit</span>
        </button>
        <button id="chooseWithdrawBtn" class="glass-btn" type="button" style="flex-direction:column;padding:18px 12px;border-radius:18px;">
          <span class="tg-emoji-box tg-emoji-md" data-tg-emoji="5443127283898405358"></span>
          <span>Withdraw</span>
        </button>
      </div>
    </div>
  </div>

  <!-- Withdraw Modal -->
  <div id="withdrawModal" class="modal-backdrop">
    <div class="modal-sheet glass-strong">
      <div class="modal-head">
        <h3>Withdraw Gram</h3>
        <button class="glass-btn modal-close" data-close-modal="withdrawModal" type="button">×</button>
      </div>
      <div class="coin-stage" style="height:104px;flex-direction:column;gap:4px;">
        <span class="tg-emoji-box" style="width:68px;height:68px;" data-tg-emoji="5443127283898405358"></span>
        <span class="small-note" style="color:#fff;font-weight:600;">Request goes directly to @disturbor</span>
      </div>
      <div class="form-group">
        <label class="form-label">Amount (gram)</label>
        <input id="withdrawAmountInput" class="glass-input" type="number" step="0.01" min="0.01" placeholder="e.g. 5" />
      </div>
      <div class="form-group">
        <label class="form-label">Your TON Wallet Address</label>
        <input id="withdrawWalletInput" class="glass-input" type="text" placeholder="UQ... or EQ..." />
      </div>
      <p class="small-note" style="margin-bottom:12px;">It will fetch in your account once it gets confirmed by the owner.</p>
      <button id="submitWithdrawBtn" class="glass-btn primary full" type="button">Request Withdraw</button>
    </div>
  </div>

  <!-- Owner User History Drilldown Modal -->
  <div id="userHistoryModal" class="modal-backdrop">
    <div class="modal-sheet glass-strong">
      <div class="modal-head">
        <h3 id="userHistoryTitle">User History</h3>
        <button class="glass-btn modal-close" data-close-modal="userHistoryModal" type="button">×</button>
      </div>
      <div id="userHistoryList" style="display:flex;flex-direction:column;gap:8px;max-height:60vh;overflow-y:auto;"></div>
    </div>
  </div>


  <!-- About Us & History Modal (opened from Market -> About Us & History) -->
  <div id="aboutHistoryModal" class="modal-backdrop">
    <div class="modal-sheet glass-strong">
      <div class="modal-head">
        <h3>About Us &amp; History</h3>
        <button class="glass-btn modal-close" data-close-modal="aboutHistoryModal" type="button">×</button>
      </div>
      <div class="card glass" style="margin-bottom:12px;">
        <div class="cat-title" style="margin-bottom:6px;">About Us</div>
        <p class="small-note" style="margin-bottom:10px;">Paidsgame — powered by @Paidsmarkets. Verified NFT gift shop, Fragment gifts &amp; rentals.</p>
        <div style="display:flex;flex-direction:column;gap:8px;">
          <a class="glass-btn full" href="https://t.me/Paidsmarkets" target="_blank" rel="noopener">@Paidsmarkets — Official Hub</a>
          <a class="glass-btn full" href="https://t.me/Joiwi" target="_blank" rel="noopener">@Joiwi — Community &amp; Ads</a>
          <a class="glass-btn full" href="https://t.me/Itspaids" target="_blank" rel="noopener">@Itspaids — Info &amp; Guides</a>
          <a class="glass-btn full" href="https://t.me/paidsbank" target="_blank" rel="noopener">@paidsbank — Upcoming Vault</a>
        </div>
      </div>
      <div class="section-head" style="margin-top:6px;"><h2>Live Activity History</h2></div>
      <div id="historyList" style="display:flex;flex-direction:column;gap:8px;max-height:48vh;overflow-y:auto;"></div>
    </div>
  </div>

  <!-- In-App Buy / Rent Confirmation Modal -->
  <div id="buyConfirmModal" class="modal-backdrop">
    <div class="modal-sheet glass-strong" style="text-align:center;">
      <div class="modal-head">
        <h3 id="buyConfirmTitle">Confirm Purchase</h3>
        <button class="glass-btn modal-close" data-close-modal="buyConfirmModal" type="button">×</button>
      </div>
      <p id="buyConfirmText" class="small-note" style="margin-bottom:14px;">Are you sure you want to buy this gift?</p>
      <div style="display:flex;gap:10px;">
        <button id="buyConfirmYesBtn" class="glass-btn primary" style="flex:1;" type="button">Yes, Buy</button>
        <button id="buyConfirmNoBtn" class="glass-btn" style="flex:1;" data-close-modal="buyConfirmModal" type="button">No</button>
      </div>
    </div>
  </div>

  <!-- Try Game to Win Spin Modal -->
  <div id="spinModal" class="modal-backdrop">
    <div class="modal-sheet glass-strong spin-box">
      <div class="modal-head">
        <h3 id="spinItemTitle">Try Game to Win</h3>
        <button class="glass-btn modal-close" data-close-modal="spinModal" type="button">×</button>
      </div>
      <p class="small-note">Win Chance: <strong id="spinChanceLabel">1%</strong></p>
      <input type="range" id="spinChanceSlider" min="0.1" max="90" step="0.1" value="1" />
      <p class="small-note" style="display:inline-flex;align-items:center;justify-content:center;gap:4px;">
        Cost: <strong id="spinCostLabel">0.05</strong>
        <span class="tg-emoji-box tg-emoji-sm gram-diamond" data-tg-emoji="5310175153911541848" style="pointer-events:none;"></span>
      </p>
      <button id="spinPlayBtn" class="glass-btn primary full" type="button">Spin to Win</button>
      <button class="glass-btn full" data-close-modal="spinModal" type="button">Cancel</button>
    </div>
  </div>


  <!-- Full-Screen Earn Grams Modal (tap Profile Avatar) -->
  <div id="earnGramsModal" class="modal-backdrop" style="padding:0;">
    <div class="modal-sheet glass-strong earn-fullscreen">
      <button class="glass-btn modal-close" data-close-modal="earnGramsModal" type="button" style="position:absolute;top:18px;right:18px;">×</button>
      <div class="earn-big-emoji">
        <span class="tg-emoji-box" data-tg-emoji="6147719683874236057" style="width:92px;height:92px;pointer-events:none;"></span>
      </div>
      <h2 style="font-size:26px;font-weight:800;">Earn Grams</h2>
      <p class="small-note" style="font-size:14px;max-width:320px;">Invite others and win grams! When someone opens <strong>@Paidsgame</strong> from your link, you get an instant bonus notification.</p>
      <input id="personalRefLinkInput" class="glass-input" type="text" readonly style="text-align:center;max-width:340px;" />
      <div style="display:flex;gap:10px;width:100%;max-width:340px;">
        <button id="copyRefLinkBtn" class="glass-btn primary" style="flex:1;" type="button">Copy Link</button>
        <button id="shareRefLinkBtn" class="glass-btn" style="flex:1;" type="button">Share</button>
      </div>
      <button id="profileOwnerRequestsBtn" class="glass-btn" type="button" style="display:none;width:100%;max-width:340px;margin-top:8px;">Owner Backend: View Requests</button>
    </div>
  </div>

  
  <!-- Connect TON Link Modal (Storage -> My Rented -> Connect) -->
  <div id="connectRentModal" class="modal-backdrop">
    <div class="modal-sheet glass-strong">
      <div class="modal-head">
        <h3>Connect Rented NFT</h3>
        <button class="glass-btn modal-close" data-close-modal="connectRentModal" type="button">×</button>
      </div>
      <p id="connectRentTitle" class="small-note" style="margin-bottom:10px;">Paste your TON Connect link below. The request will be sent to the owner.</p>
      <div class="form-group">
        <label class="form-label">TON Connect Link</label>
        <input id="connectRentLinkInput" class="glass-input" type="text" placeholder="tc://... or https://app.tonkeeper.com/..." />
      </div>
      <button id="submitConnectRentBtn" class="glass-btn primary full" type="button">Send Connect Request</button>
    </div>
  </div>

  <!-- Owner Requests Backend Modal -->
  <div id="ownerRequestsModal" class="modal-backdrop">
    <div class="modal-sheet glass-strong">
      <div class="modal-head">
        <h3>Owner Requests</h3>
        <button class="glass-btn modal-close" data-close-modal="ownerRequestsModal" type="button">×</button>
      </div>
      <div id="ownerRequestsList" style="display:flex;flex-direction:column;gap:8px;max-height:62vh;overflow-y:auto;"></div>
    </div>
  </div>

  
  <div id="langDropdownMenu" class="gf-dropdown-menu glass-strong lang-popup-menu">
    <button class="gf-type-row active" type="button" data-lang="en">
      <span class="tg-emoji-box tg-emoji-xs" data-tg-emoji="5431782733376399004" style="pointer-events:none;"></span>
      <span>English</span>
    </button>
    <button class="gf-type-row" type="button" data-lang="ru">
      <span class="tg-emoji-box tg-emoji-xs" data-tg-emoji="5447309366568953338" style="pointer-events:none;"></span>
      <span>Русский</span>
    </button>
    <button class="gf-type-row" type="button" data-lang="uk">
      <span class="tg-emoji-box tg-emoji-xs" data-tg-emoji="5449408995691341691" style="pointer-events:none;"></span>
      <span>Українська</span>
    </button>
    <button class="gf-type-row" type="button" data-lang="zh">
      <span class="tg-emoji-box tg-emoji-xs" data-tg-emoji="5229192892710402006" style="pointer-events:none;"></span>
      <span>中文</span>
    </button>
  </div>

  <script src="/static/wallet.js"></script>
  <script src="/static/app.js?v=10" defer></script>
</body>
</html>
