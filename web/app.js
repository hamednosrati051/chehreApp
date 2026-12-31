"use strict";
/* چهره‌ساز — نسخه وب (آیفون/PWA). فرانت جدا؛ فقط به API فعلی وصل است.
   هیچ تغییر در اپ اندروید/بک‌اند لازم نیست. */
const API = "/api/v1";
const BAZAAR_URL = "https://cafebazaar.ir/app/ir.inourai.newapp";
const MYKET_URL = "https://myket.ir/app/ir.inourai.newapp";
const $ = (s, r) => (r || document).querySelector(s);
const view = $("#view");
const fa = n => Number(n || 0).toLocaleString("fa-IR");
/* فقط آدرس https یا مسیر نسبی؛ javascript:/data: از API رد می‌شود. */
const safeUrl = u => {
  const s = String(u || "").trim();
  return /^(https:\/\/|\/(?!\/))/.test(s) ? s : "";
};
const imgUrl = u => safeUrl(String(u || "").replace(/^https:\/\/chehre\.inourai\.ir/, ""));
const faDigits = s => String(s || "").replace(/[۰-۹]/g, d => "۰۱۲۳۴۵۶۷۸۹".indexOf(d)).replace(/[٠-٩]/g, d => "٠١٢٣٤٥٦٧٨٩".indexOf(d));
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));

/* برنامک ایتا: همان نسخه وب با ورود خودکار ایتا و نشست جدا. */
const IS_EITAA = !!window.__EITAA__ || location.pathname.startsWith("/eitaa") ||
  /Eitaa/i.test(navigator.userAgent || "") ||
  /[?&#](tgWebAppData|tgWebAppPlatform|tgWebAppVersion)=/.test(location.search + "#" + location.hash);
const TOKEN_KEY = IS_EITAA ? "chehre_eitaa_token" : "chehre_token";
const REFRESH_KEY = IS_EITAA ? "chehre_eitaa_refresh_token" : "chehre_refresh_token";
const PENDING_KEY = IS_EITAA ? "chehre_eitaa_pending_purchase" : "chehre_pending_purchase";
let token = localStorage.getItem(TOKEN_KEY) || "";
let refreshToken = localStorage.getItem(REFRESH_KEY) || "";
let state = {
  worlds: [], categories: [], trends: [], announcements: [],
  settings: {}, packs: [], balance: null, me: null, welcomePacket: null,
  tab: "home", categoryId: null, searchQ: "", selectedPack: null,
  customCoins: 10, gallery: [], likedIds: new Set(), customDraft: "",
};
let pendingFiles = [], pendingPreviews = []; /* v25: دنیاها تا ۴ عکس */
let customFiles = [], customPreviews = [], pickTarget = "world";
const WEB_VERSION_CODE = 25; /* نسخه وب برای ثبت نسخه/فعالیت در ادمین */

/* تنظیمات عمومی ممکن است رشته‌ای ("1"/"45") یا تایپ‌دار (true/45) بیایند. */
const settingOn = v => v === true || v === 1 ||
  (typeof v === "string" && (v === "1" || v.toLowerCase() === "true"));
const settingNum = v => {
  const n = Number(faDigits(v));
  return Number.isFinite(n) ? n : 0;
};
/* v25: چندعکسی دنیاها/عکس سفارشی از ادمین؛ نبودن کلید یعنی فعال،
   فقط «0» یعنی خاموش و سقف یک عکس. متن‌ها هم با همین عوض می‌شوند. */
const worldMultiPhoto = () => String(state.settings.world_multi_photo_enabled ?? "1") !== "0";
const customMultiPhoto = () => String(state.settings.custom_multi_photo_enabled ?? "1") !== "0";
const worldMaxPhotos = () => worldMultiPhoto() ? 4 : 1;
const customMaxPhotos = () => customMultiPhoto() ? 4 : 1;
function setSession(newToken, newRefresh) {
  token = newToken || "";
  if (token) localStorage.setItem(TOKEN_KEY, token);
  else localStorage.removeItem(TOKEN_KEY);
  if (newRefresh !== undefined) {
    refreshToken = newRefresh || "";
    if (refreshToken) localStorage.setItem(REFRESH_KEY, refreshToken);
    else localStorage.removeItem(REFRESH_KEY);
  }
}
function clearSession() { setSession("", ""); }

/* توکن تازه‌سازی: روی 401 یک‌بار refresh و تکرار همان درخواست.
   درخواست‌های هم‌زمان یک refresh مشترک دارند تا چرخش توکن، دومی را
   باطل نکند. توکن قدیمیِ بدون refresh مثل قبل 401 می‌گیرد. */
let refreshPromise = null;
function refreshSession() {
  if (!refreshToken) return Promise.resolve(false);
  if (!refreshPromise) {
    refreshPromise = (async () => {
      try {
        const res = await fetch(API + "/auth/refresh", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ refresh_token: refreshToken }),
        });
        let data = null;
        try { data = await res.json(); } catch (e) { /* خالی */ }
        if (!res.ok || !data || !data.token) {
          /* فقط رد قطعیِ refresh یعنی نشست تمام شده؛ خطای گذرا
             (شبکه/۵xx) کاربر را بیرون نمی‌اندازد. */
          if (res.status === 401 || res.status === 403) clearSession();
          return false;
        }
        setSession(data.token, data.refresh_token || refreshToken);
        return true;
      } catch (e) {
        return false;
      } finally {
        refreshPromise = null;
      }
    })();
  }
  return refreshPromise;
}
async function api(path, opts = {}, retried = false) {
  const headers = Object.assign({}, opts.headers || {});
  if (token) headers["Authorization"] = "Bearer " + token;
  if (IS_EITAA) headers["X-Chehre-Client"] = "eitaa";
  const fetchOpts = Object.assign({}, opts, { headers });
  if (opts.json !== undefined) {
    headers["Content-Type"] = "application/json";
    fetchOpts.body = JSON.stringify(opts.json);
    delete fetchOpts.json;
  }
  const res = await fetch(API + path, fetchOpts);
  let data = null;
  try { data = await res.json(); } catch (e) { /* خالی */ }
  if (!res.ok) {
    if (res.status === 401 && !retried && refreshToken &&
        !path.startsWith("/auth/otp") && path !== "/auth/refresh") {
      if (await refreshSession()) return api(path, opts, true);
    }
    const err = new Error((data && data.error) || ("http " + res.status));
    err.status = res.status; err.data = data;
    throw err;
  }
  return data;
}
/* ثبت فعالیت سبک وب (v25): ردیف «وب» با آخرین فعالیت در ادمین.
   حداکثر هر ۵ دقیقه یک بار، بی‌صدا؛ شکستش هیچ‌چیز را خراب نمی‌کند. */
let lastActivityPing = 0;
function pingActivity() {
  if (!token) return;
  const now = Date.now();
  if (now - lastActivityPing < 5 * 60 * 1000) return;
  lastActivityPing = now;
  api("/activity", { method: "POST", json: {
    platform: IS_EITAA ? "eitaa" : "web",
    app_version_code: WEB_VERSION_CODE,
  } }).catch(() => { lastActivityPing = 0; });
}
function toast(msg, ms = 3400) {
  const t = $("#toast"); t.textContent = msg; t.classList.remove("hidden");
  clearTimeout(t._h); t._h = setTimeout(() => t.classList.add("hidden"), ms);
}
function openModal(html, back) {
  if (back !== undefined) modalBack = back;
  $("#modal-box").innerHTML = html; $("#modal").classList.remove("hidden");
  syncBackButton();
}
function closeModal() {
  modalBack = null;
  $("#modal").classList.add("hidden"); $("#modal-box").innerHTML = "";
  syncBackButton();
}

/* دکمه بازگشت ایتا (BackButton): در صفحه‌های داخلی نشان داده می‌شود
   و به صفحه قبل برمی‌گردد؛ در خانه مخفی است. پشته‌ی ناوبری فقط
   صفحه‌ها را نگه می‌دارد و مودال لایه‌ی روی همان صفحه است. */
let navStack = [];
let currentScreen = { type: "tab", tab: "home" };
let modalBack = null;
let eitaaBackReady = false;
const screenKey = scr => JSON.stringify(scr);
function navigateTo(desc) {
  if (screenKey(desc) === screenKey(currentScreen)) return;
  if (navStack.length &&
      screenKey(navStack[navStack.length - 1]) === screenKey(desc)) {
    navStack.pop();
  } else {
    navStack.push(currentScreen);
    if (navStack.length > 30) navStack.shift();
  }
  currentScreen = desc;
}
function restoreScreen(desc) {
  currentScreen = desc;
  if (desc.type === "world") { openWorld(desc.id, false); return; }
  if (desc.type === "category") {
    state.tab = "home"; state.categoryId = desc.id;
    document.querySelectorAll("#bottomnav button").forEach(b =>
      b.classList.toggle("on", b.dataset.tab === "home"));
    renderHome(); window.scrollTo(0, 0); syncBackButton();
    return;
  }
  if (desc.tab === "home") state.categoryId = null;
  go(desc.tab, false);
}
function navBack() {
  if (!$("#modal").classList.contains("hidden")) {
    if (modalBack === "tickets") { openTickets(); return; }
    if (modalBack === "login") { openLogin(); return; }
    closeModal();
    return;
  }
  const prev = navStack.pop();
  if (prev) { restoreScreen(prev); return; }
  if (currentScreen.type !== "tab" || currentScreen.tab !== "home" ||
      state.categoryId !== null) {
    state.categoryId = null;
    go("home", false);
  }
}
function syncBackButton() {
  if (!IS_EITAA) return;
  loadEitaaScript().then(() => {
    const wa = window.Eitaa && window.Eitaa.WebApp;
    const bb = wa && wa.BackButton;
    if (!bb) return;
    if (!eitaaBackReady) {
      eitaaBackReady = true;
      try { bb.onClick(navBack); } catch (e) { /* بی‌اثر */ }
    }
    const modalOpen = !$("#modal").classList.contains("hidden");
    const internal = modalOpen || currentScreen.type !== "tab" ||
      currentScreen.tab !== "home" || state.categoryId !== null;
    try { if (internal) bb.show(); else bb.hide(); } catch (e) { /* بی‌اثر */ }
  });
}
$("#modal").addEventListener("click", e => { if (e.target.id === "modal") closeModal(); });

/* نشان سکه بالای صفحه (سمت چپ) + پاکت کوچکِ گرفته‌نشده کنارش.
   موجودی صفر با «+» می‌آید؛ ضربه روی نشان، خرید سکه را باز می‌کند. */
function coinPill() {
  if (!token) return `<span id="coin-area"><button class="coinpill" onclick="openLogin()">ورود</button></span>`;
  const coins = state.balance ? Number(state.balance.coins || 0) : null;
  const c = coins === null ? "…" : fa(coins);
  const plus = coins === 0 ? ` <span class="coinplus">+</span>` : "";
  const free = state.balance && state.balance.free_image > 0 ? ` · ${fa(state.balance.free_image)} رایگان` : "";
  const packet = welcomePacketVisible()
    ? `<button class="packetmini" onclick="showPacketModal()" aria-label="پاکت هدیه">🧧</button>` : "";
  return `<span id="coin-area">${packet}<button class="coinpill" onclick="go('profile')">🪙 ${c} سکه${plus}${free}</button></span>`;
}
/* بعد از claim/ورود، نشان سکه و پاکت کوچک بدون رندر دوباره‌ی صفحه
   (اسکرول و وضعیت صفحه می‌ماند) تازه می‌شوند. */
function refreshCoinArea() {
  const el = $("#coin-area");
  if (el) el.outerHTML = coinPill();
}
function header() {
  return `<div class="head"><div class="logo">چهره‌ساز <span>✦</span></div>
    <div class="headbtns"><button class="iconbtn" onclick="go('search')" aria-label="جستجو">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4"><circle cx="11" cy="11" r="7"/><path d="M21 21l-4.3-4.3"/></svg></button>
    ${coinPill()}</div></div>`;
}
function worldCard(w) {
  return `<button class="card" onclick="openWorld(${w.id})">
    <div class="im"><img loading="lazy" src="${esc(imgUrl(w.sample_image_url))}" alt="${esc(w.name)}"><span class="badge">${fa(w.coin_price)} سکه</span></div>
    <div class="nm">${esc(w.name)}</div></button>`;
}
function promoBanner() {
  if (IS_EITAA) return "";
  return `<div class="promo"><b>نسخه اندروید چهره‌ساز</b>
    <p>گوشی اندرویدی داری؟ اپ چهره‌ساز را از بازار یا مایکت بگیر.</p>
    <div class="btns"><a class="gold" href="${BAZAAR_URL}" target="_blank" rel="noopener">دریافت از بازار</a>
    <a href="${MYKET_URL}" target="_blank" rel="noopener">دریافت از مایکت</a></div></div>`;
}
function nouraPromo() {
  const s = state.settings;
  if (String(s.slot1_ad1_enabled) !== "1" || !s.slot1_ad1_title) return "";
  const link = safeUrl(s.slot1_ad1_site_url) || "https://inourai.ir";
  return `<a class="nourapromo" href="${esc(link)}" target="_blank" rel="noopener">
    ${s.slot1_ad1_icon_url ? `<img src="${esc(imgUrl(s.slot1_ad1_icon_url))}" alt="">` : ""}
    <div><b>${esc(s.slot1_ad1_title)}</b><p>${esc(s.slot1_ad1_body || "")}</p></div></a>`;
}
function secondPromo() {
  const s = state.settings;
  if (String(s.slot1_ad2_enabled) !== "1" || !s.slot1_ad2_image_url) return "";
  const link = safeUrl(s.slot1_ad2_site_url) || "#";
  return `<a class="ad2promo" href="${esc(link)}" target="_blank" rel="noopener"><img loading="lazy" src="${esc(imgUrl(s.slot1_ad2_image_url))}" alt="${esc(s.slot1_ad2_title || "")}"></a>`;
}
/* v24: باکس و بنر یکپارچه از promo_items — مرتب با sort_order، فقط
   enabled_web، کاروسل سوایپی دستی با نقطه‌ها مثل اپ (بدون پخش خودکار).
   promo_items نباشد (بک‌اند قدیمی) رفتار قبلی slot1_* می‌ماند. */
function promoItems() {
  let items = state.settings.promo_items;
  if (typeof items === "string") {
    try { items = JSON.parse(items); } catch (e) { return null; }
  }
  if (!Array.isArray(items)) return null;
  return items
    .filter(it => it && settingOn(it.enabled_web))
    .sort((a, b) => (settingNum(a.sort_order) - settingNum(b.sort_order)) ||
                    (settingNum(a.id) - settingNum(b.id)));
}
const linkAttrs = u => /^https:\/\//.test(u) ? ` target="_blank" rel="noopener"` : "";
function promoItemHtml(it) {
  if (String(it.type || "").toLowerCase() === "banner") {
    const img = imgUrl(it.image_url);
    if (!img) return "";
    const link = safeUrl(it.link_url);
    const pic = `<img loading="lazy" src="${esc(img)}" alt="${esc(it.title || "")}">`;
    const btnTitle = String(it.button_title || "").trim();
    const btn = btnTitle
      ? (link ? `<a class="promobtn fill" href="${esc(link)}"${linkAttrs(link)}>${esc(btnTitle)}</a>`
              : `<span class="promobtn fill">${esc(btnTitle)}</span>`)
      : "";
    return `<div class="promobanner">
      ${link ? `<a class="promobanner-img" href="${esc(link)}"${linkAttrs(link)}>${pic}</a>` : pic}
      ${btn ? `<div class="promobtns">${btn}</div>` : ""}</div>`;
  }
  /* باکس: آیکون + عنوان + متن + دکمه‌ی سایت و دکمه‌ی دلخواه.
     دکمه‌ی نصب (bazaar_url) در وب نمی‌آید؛ هر دکمه فقط با لینکش. */
  const icon = imgUrl(it.icon_url);
  const title = String(it.title || "").trim();
  const body = String(it.body || "").trim();
  const site = safeUrl(it.site_url);
  const customTitle = String(it.custom_button_title || "").trim();
  const customUrl = safeUrl(it.custom_button_url);
  if (!icon && !title && !body && !site && !(customTitle && customUrl)) return "";
  return `<div class="promobox">
    <div class="promobox-main">
      ${icon ? `<img src="${esc(icon)}" alt="">` : ""}
      <div>${title ? `<b>${esc(title)}</b>` : ""}${body ? `<p>${esc(body)}</p>` : ""}</div>
    </div>
    ${(site || (customTitle && customUrl)) ? `<div class="promobtns">
      ${site ? `<a class="promobtn" href="${esc(site)}"${linkAttrs(site)}>سایت</a>` : ""}
      ${customTitle && customUrl ? `<a class="promobtn fill" href="${esc(customUrl)}"${linkAttrs(customUrl)}>${esc(customTitle)}</a>` : ""}
    </div>` : ""}
  </div>`;
}
function promoSection() {
  if (IS_EITAA) return "";
  const items = promoItems();
  if (items === null) return nouraPromo() + secondPromo();
  const slides = items.map(promoItemHtml).filter(Boolean);
  if (!slides.length) return "";
  if (slides.length === 1) return `<div class="promoslot">${slides[0]}</div>`;
  return `<div class="promoslot">
    <div class="promocarousel" id="promo-carousel">${slides.map(s =>
      `<div class="promoslide">${s}</div>`).join("")}</div>
    <div class="promodots" id="promo-dots">${slides.map((_, i) =>
      `<button class="${i === 0 ? "on" : ""}" onclick="promoGo(${i})" aria-label="تبلیغ ${fa(i + 1)}"></button>`).join("")}</div>
  </div>`;
}
function promoGo(i) {
  const box = $("#promo-carousel");
  const slide = box && box.children[i];
  if (slide) slide.scrollIntoView({ behavior: "smooth", inline: "start", block: "nearest" });
}
function bindPromoCarousel() {
  const box = $("#promo-carousel"), dots = $("#promo-dots");
  if (!box || !dots) return;
  box.addEventListener("scroll", () => {
    const i = Math.round(Math.abs(box.scrollLeft) / box.clientWidth);
    dots.querySelectorAll("button").forEach((d, j) => d.classList.toggle("on", j === i));
  }, { passive: true });
}
function iosGuide() {
  if (IS_EITAA) return "";
  const isIos = /iPhone|iPad|iPod/.test(navigator.userAgent);
  const standalone = window.navigator.standalone || matchMedia("(display-mode: standalone)").matches;
  if (!isIos || standalone) return "";
  return `<div class="iosguide">📱 برای نصب روی آیفون: در Safari دکمه <b>اشتراک‌گذاری</b> را بزن و بعد <b>«Add to Home Screen»</b> را انتخاب کن تا چهره‌ساز مثل اپ روی صفحه اصلی بیاید.</div>`;
}

/* v24: ردیف دسته‌های خانه مثل اپ — «پیشنهادی» اول، پنج دسته‌ی اولِ
   فهرست مرتب‌شده‌ی دسته‌ها وسط، «همه دسته‌ها» آخر. */
const CATEGORY_ICONS = {
  "پرتره": "👤", "سینمایی": "🎬", "فانتزی": "🏰", "تاریخی": "🏛️", "بازی": "🎮",
  "دخترانه": "🎀", "کودک": "🧸", "مشاغل": "💼", "نوستالژی": "📼", "طبیعت": "🌿",
  "دهه ۸۰ میلادی": "📻", "انیمیشن": "🎞️", "هنری": "🎨", "کاربردی": "🛠️",
  "آینده‌نگر": "🚀", "ایرانی": "🇮🇷", "گردشگری": "🧳", "مناسبت‌ها": "🎉",
  "اینستاگرام": "📸", "عاشقانه": "💖", "ورزشی": "⚽", "تولد": "🎂",
};
function categoryCircle(label, iconUrl, icon, selected, onclick) {
  const img = imgUrl(iconUrl);
  return `<button class="catcircle ${selected ? "on" : ""}" onclick="${onclick}">
    <span class="catring">${img ? `<img loading="lazy" src="${esc(img)}" alt="">` : `<span class="caticon">${icon}</span>`}</span>
    <span class="catlabel">${esc(label)}</span></button>`;
}
function categoryRow() {
  const five = state.categories.slice(0, 5);
  return `<div class="catrow">
    ${categoryCircle("پیشنهادی", "", "✦", state.categoryId === null, "setCategory(null)")}
    ${five.map(c => categoryCircle(c.name, c.icon_url,
      CATEGORY_ICONS[c.name] || "🗂️", state.categoryId === c.id, `setCategory(${c.id})`)).join("")}
    ${categoryCircle("همه دسته‌ها", "", "▦", false, "openAllCategories()")}
  </div>`;
}
function openAllCategories() {
  openModal(`<h3>همه دسته‌ها</h3>
    <div class="allcats">
      ${categoryCircle("پیشنهادی", "", "✦", state.categoryId === null, "pickCategory(null)")}
      ${state.categories.map(c => categoryCircle(c.name, c.icon_url,
        CATEGORY_ICONS[c.name] || "🗂️", state.categoryId === c.id, `pickCategory(${c.id})`)).join("")}
    </div>
    <button class="cta ghost" onclick="closeModal()">بستن</button>`, null);
}
function pickCategory(id) { closeModal(); setCategory(id); }

function renderHome() {
  const byId = Object.fromEntries(state.worlds.map(w => [w.id, w]));
  const ann = state.announcements[0];
  let body = "";
  let promoPlaced = false;
  if (state.categoryId !== null) {
    const list = state.worlds.filter(w => w.category_id === state.categoryId);
    const cat = state.categories.find(c => c.id === state.categoryId);
    body = `<div class="sec"><b>${esc(cat ? cat.name : "دنیاها")}</b></div>
      ${list.length ? `<div class="grid">${list.map(worldCard).join("")}</div>`
                    : `<div class="empty"><div class="big">🖼️</div>در این دسته دنیایی نیست.</div>`}`;
  } else {
    /* جای باکس/بنر از تنظیم ادمین: زیر ترند چندم (۱ تا ۵،
       پیش‌فرض ۱؛ هر ترندی که آن‌جا باشد). ترند کمتر از عدد یعنی
       زیر آخرین ترند رندرشده. */
    const promoAfter = Math.min(5, Math.max(1,
      parseInt(state.settings.promo_items_after_trend, 10) || 1));
    const rendered = state.trends.filter(t =>
      (t.world_ids || []).some(id => byId[id]));
    const promoIdx = Math.min(promoAfter, rendered.length) - 1;
    body = rendered.map((t, idx) => {
      const ws = (t.world_ids || []).map(id => byId[id]).filter(Boolean);
      const cards = t.display_type === "round"
        ? ws.map(w => `<button class="rcard" onclick="openWorld(${w.id})"><div class="ring"><img loading="lazy" src="${esc(imgUrl(w.sample_image_url))}" alt=""></div><div class="nm">${esc(w.name)}</div></button>`).join("")
        : ws.map(w => `<button class="tcard" onclick="openWorld(${w.id})"><img loading="lazy" src="${esc(imgUrl(w.sample_image_url))}" alt=""><span class="cap"><span>${esc(w.name)}</span><span class="badge">${fa(w.coin_price)} سکه</span></span></button>`).join("");
      const section = `<div class="sec"><b>${esc(t.name)}</b></div><div class="trendrow">${cards}</div>`;
      if (idx === promoIdx) { promoPlaced = true; return section + promoSection(); }
      return section;
    }).join("");
    const fresh = state.worlds.slice().sort((a, b) => b.id - a.id).slice(0, 20);
    body += `<div class="sec"><b>دنیاهای تازه</b><button onclick="go('search')">مشاهده همه</button></div>
      <div class="grid">${fresh.map(worldCard).join("")}</div>`;
  }
  /* یکپارچه زیر ترند انتخابی ادمین (پیشنهادی)؛ در دسته‌ها نمی‌آید.
     هیچ ترندی نباشد، بالای بخش‌ها (tailPromo) می‌آید.
     بدون promo_items، جای قبلی slot1_* حتی در دسته‌ها می‌ماند. */
  const tailPromo = promoPlaced ? ""
    : state.categoryId === null ? promoSection()
    : promoItems() === null ? nouraPromo() + secondPromo() : "";
  view.innerHTML = `${header()}
    ${ann ? `<div class="announce"><div class="announce-title">${esc(ann.title)}</div>${ann.body ? `<div class="announce-body">${esc(ann.body)}</div>` : ""}</div>` : ""}
    ${categoryRow()}
    ${body}
    ${tailPromo}
    ${promoBanner()}
    ${iosGuide()}`;
  bindPromoCarousel();
}
function setCategory(id, record = true) {
  const desc = id === null ? { type: "tab", tab: "home" }
    : { type: "category", id };
  if (record) navigateTo(desc); else currentScreen = desc;
  state.tab = "home"; state.categoryId = id;
  renderHome(); window.scrollTo(0, 0); syncBackButton();
}

function renderSearch() {
  const q = state.searchQ.trim();
  const list = q ? state.worlds.filter(w => w.name.includes(q)) : state.worlds;
  view.innerHTML = `${header()}
    <div class="searchbox" style="margin-top:14px">🔍<input id="search-input" placeholder="جستجوی دنیا…" value="${esc(state.searchQ)}"></div>
    <div class="sec"><b>${q ? "نتیجه جستجو" : "همه دنیا‌ها"}</b><span style="color:var(--mut);font-size:13px">${fa(list.length)} دنیا</span></div>
    ${list.length ? `<div class="grid">${list.map(worldCard).join("")}</div>`
                  : `<div class="empty"><div class="big">🔍</div>دنیایی با این نام پیدا نشد.</div>`}`;
  const inp = $("#search-input");
  inp.addEventListener("input", () => {
    state.searchQ = inp.value;
    const pos = inp.selectionStart;
    renderSearch();
    const n = $("#search-input"); n.focus(); n.setSelectionRange(pos, pos);
  });
}

function requireLogin(next) {
  if (token) return true;
  openLogin(next);
  return false;
}
function giftEnabled() {
  const v = state.settings.entry_gift_enabled;
  return v === undefined || (String(v) !== "0" && String(v).toLowerCase() !== "false");
}
/* پاکت هدیه‌ی خوش‌آمد — وضعیت از پاسخ ورود/auth/me؛ سکه و متن از
   همان پاسخ یا تنظیمات عمومی. تا روی پاکت نزند سکه‌ای نیست؛ بستن
   بدون ضربه یعنی پاکت کوچک کنار نشان سکه می‌ماند، بدون انقضا.
   غیرفعال نمی‌آید، دوباره فعال شود برای گرفته‌نشده برمی‌گردد،
   گرفته‌شده دیگر نمی‌آید. */
function normalizeWelcomePacket(wp) {
  if (!wp || typeof wp !== "object") return null;
  return {
    eligible: wp.eligible === undefined ? true : settingOn(wp.eligible),
    claimed: settingOn(wp.claimed),
    enabled: wp.enabled === undefined ? undefined : settingOn(wp.enabled),
    coins: wp.coins === undefined ? undefined : settingNum(wp.coins),
    text: wp.text === undefined ? undefined : String(wp.text || ""),
  };
}
function welcomePacketInfo() {
  const wp = state.welcomePacket;
  if (!wp || !wp.eligible || wp.claimed) return null;
  const s = state.settings;
  const enabled = wp.enabled !== undefined ? wp.enabled
    : s.welcome_packet_enabled === undefined ? false
    : settingOn(s.welcome_packet_enabled);
  if (!enabled) return null;
  return {
    coins: wp.coins !== undefined ? wp.coins : settingNum(s.welcome_packet_coins),
    text: wp.text || String(s.welcome_packet_text || ""),
  };
}
function welcomePacketVisible() {
  return !!token && !!welcomePacketInfo();
}
function packetHtml(info) {
  return `<button class="welcomepacket" id="welcome-packet" aria-label="باز کردن پاکت هدیه">
      <span class="packetenv">🧧</span>
      <b>پاکت هدیه</b>
      ${info.text ? `<p>${esc(info.text)}</p>` : ""}
      ${info.coins > 0 ? `<span class="packetcoins">${fa(info.coins)} سکه</span>` : ""}
      <small>روی پاکت بزن تا سکه‌ها به حسابت بیاید</small>
    </button>`;
}
let claimingPacket = false;
async function claimWelcomePacket(onDone) {
  if (claimingPacket) return;
  claimingPacket = true;
  const btn = $("#welcome-packet");
  if (btn) { btn.disabled = true; btn.classList.add("opening"); }
  try {
    const r = await api("/me/welcome-packet/claim", { method: "POST" });
    const coins = settingNum(r && r.coins);
    if (state.welcomePacket) state.welcomePacket.claimed = true;
    if (r && typeof r.balance === "number" && state.balance) {
      state.balance.coins = r.balance;
    } else if (r && r.balance && typeof r.balance === "object") {
      state.balance = Object.assign({}, state.balance, r.balance);
      if (state.balance.coins === undefined && r.balance.balance !== undefined) {
        state.balance.coins = r.balance.balance;
      }
    }
    await loadUser();
    if (state.welcomePacket) state.welcomePacket.claimed = true;
    refreshCoinArea();
    openModal(`<div class="giftmodal">
      <div class="packetdone">🎉</div>
      <h3>${coins > 0 ? `${fa(coins)} سکه به حسابت اضافه شد!` : "سکه‌های پاکت هدیه به حسابت اضافه شد!"}</h3>
      <p>موجودی تو حالا ${state.balance ? fa(state.balance.coins) : "…"} سکه است.</p>
      <button class="cta" id="packet-done">شروع کن</button></div>`);
    $("#packet-done").onclick = () => {
      closeModal();
      if (typeof onDone === "function") onDone();
      else if (state.tab === "profile") renderProfile();
    };
  } catch (e) {
    toast("باز کردن پاکت ناموفق بود؛ دوباره تلاش کن.");
    if (btn) { btn.disabled = false; btn.classList.remove("opening"); }
    /* وضعیت سرور را تازه کن؛ اگر گرفته شده باشد پاکت خودش می‌رود. */
    loadUser().then(refreshCoinArea);
  } finally {
    claimingPacket = false;
  }
}
/* ضربه روی پاکت کوچک، مودال پاکت را باز می‌کند؛ ضربه روی خود پاکت
   claim است و بستن بدون ضربه، پاکت کوچک را سر جایش می‌گذارد. */
function showPacketModal() {
  const info = welcomePacketInfo();
  if (!info) { refreshCoinArea(); return; }
  openModal(`<div class="giftmodal">
    <h3>یک پاکت هدیه داری!</h3>
    ${packetHtml(info)}
    <button class="cta ghost" onclick="closeModal()">بستن</button></div>`);
  $("#welcome-packet").onclick = () => claimWelcomePacket();
}
/* مودال اولین ورود — چهار حالت مثل اپ: هر دو روشن نمونه‌ها + پاکت،
   عکس هدیه خاموش فقط پاکت، پاکت خاموش فقط نمونه‌ها، هر دو خاموش
   مودال نمی‌آید. فقط ثبت‌نام جدید. */
function showGiftModal(next, giftOn) {
  const info = welcomePacketInfo();
  if (!giftOn && !info) return false;
  openModal(`<div class="giftmodal">
    ${giftOn ? `<h3>۱ تصویر رایگان هدیه گرفتید!</h3>
    <p>همون عکس، دو کیفیت — ببین تفاوت رو:</p>
    <div class="giftpair">
      <div class="giftcol"><div class="giftim"><img src="assets/modal_free.jpg" alt="">
        <span class="giftchip free">کیفیت متوسط</span></div><small>مدل رایگان</small></div>
      <div class="giftcol"><div class="giftim paid"><img src="assets/modal_paid.jpg" alt="">
        <span class="giftchip paid">کیفیت بالا</span></div><small>مدل پولی</small></div>
    </div>
    <b>با سکه، چهره و جزئیات قشنگ‌تر می‌شه</b>` : `<h3>یک پاکت هدیه داری!</h3>`}
    ${info ? packetHtml(info) : ""}
    <button class="cta" id="gift-start">شروع کن</button></div>`);
  if (info) $("#welcome-packet").onclick = () => claimWelcomePacket(next);
  $("#gift-start").onclick = () => {
    closeModal();
    if (typeof next === "function") next(); else go(state.tab);
  };
  return true;
}
let eitaaScriptPromise = null;
function loadEitaaScript() {
  if (window.Eitaa && window.Eitaa.WebApp) return Promise.resolve(true);
  if (eitaaScriptPromise) return eitaaScriptPromise;
  eitaaScriptPromise = new Promise(resolve => {
    const s = document.createElement("script");
    const timer = setTimeout(() => resolve(false), 6000);
    s.src = "https://developer.eitaa.com/eitaa-web-app.js";
    s.onload = () => { clearTimeout(timer); resolve(!!(window.Eitaa && window.Eitaa.WebApp)); };
    s.onerror = () => { clearTimeout(timer); resolve(false); };
    document.head.appendChild(s);
  });
  return eitaaScriptPromise;
}
async function eitaaLogin() {
  await loadEitaaScript();
  const wa = window.Eitaa && window.Eitaa.WebApp;
  if (!wa || !wa.initData) return false;
  try {
    const r = await api("/auth/eitaa", { method: "POST", json: { init_data: wa.initData } });
    setSession(r.token, r.refresh_token || "");
    const wp = normalizeWelcomePacket(r.welcome_packet);
    if (wp) state.welcomePacket = wp;
    return true;
  } catch (e) { return false; }
}
function openLogin(next) {
  if (IS_EITAA) {
    eitaaLogin().then(async ok => {
      if (ok) { await loadUser(); closeModal(); if (typeof next === "function") next(); else go(state.tab); }
      else toast("ورود با ایتا انجام نشد؛ برنامک را ببند و دوباره باز کن.");
    });
    return;
  }
  const loginHint = giftEnabled()
    ? "شماره موبایلت را وارد کن؛ با اولین ورود ۱ تصویر هدیه می‌گیری."
    : settingOn(state.settings.welcome_packet_enabled)
      ? "شماره موبایلت را وارد کن؛ با اولین ورود پاکت هدیه می‌گیری."
      : "شماره موبایلت را وارد کن.";
  openModal(`<h3>ورود به چهره‌ساز</h3>
    <p>${loginHint}</p>
    <div class="field"><label>شماره موبایل</label>
      <input id="login-mobile" dir="ltr" inputmode="tel" placeholder="09123456789" maxlength="11" autocomplete="tel"></div>
    <button class="cta" id="login-send">ارسال کد ورود</button>
    <button class="cta ghost" onclick="closeModal()">بستن</button>`, null);
  $("#login-send").onclick = async () => {
    const mobile = faDigits($("#login-mobile").value).replace(/\D/g, "");
    if (!/^09\d{9}$/.test(mobile)) return toast("شماره موبایل درست نیست.");
    const btn = $("#login-send"); btn.disabled = true; btn.textContent = "در حال ارسال…";
    try {
      /* ورود پیامکی شاخه بازار در ادمین خاموش است (503 sms_disabled)؛
         وب مثل نسخه مایکت با پیامک وارد می‌شود، پس درخواست کد با
         store=myket می‌رود. تأیید بدون store است تا ستون store کاربر
         دست نخورد. */
      await api("/auth/otp/request", { method: "POST", json: { mobile, store: "myket", platform: "web", app_version_code: WEB_VERSION_CODE } });
      openModal(`<h3>کد ورود</h3><p>کد پیامک‌شده به ${esc(mobile)} را وارد کن.</p>
        <div class="field"><label>کد ورود</label>
          <input id="login-code" dir="ltr" inputmode="numeric" placeholder="123456" maxlength="6" autocomplete="one-time-code"></div>
        <button class="cta" id="login-verify">ورود</button>
        <button class="cta ghost" onclick="openLogin()">تغییر شماره</button>`, "login");
      $("#login-verify").onclick = async () => {
        const code = faDigits($("#login-code").value).replace(/\D/g, "");
        if (!code) return toast("کد را وارد کن.");
        const b2 = $("#login-verify"); b2.disabled = true; b2.textContent = "در حال بررسی…";
        try {
          const r = await api("/auth/otp/verify", { method: "POST", json: { mobile, code, platform: "web", app_version_code: WEB_VERSION_CODE } });
          setSession(r.token, r.refresh_token || "");
          const wp = normalizeWelcomePacket(r.welcome_packet);
          if (wp) state.welcomePacket = wp;
          else if (settingOn(r.is_new) && settingOn(state.settings.welcome_packet_enabled)) {
            /* بک‌اند قدیمی بدون welcome_packet: فقط برای ثبت‌نام جدید. */
            state.welcomePacket = { eligible: true, claimed: false, enabled: true };
          } else state.welcomePacket = null;
          await loadUser();
          const giftOn = r.entry_gift_enabled === undefined
            ? giftEnabled() : settingOn(r.entry_gift_enabled);
          if (settingOn(r.is_new)) {
            /* زیر مودال، صفحه با موجودی و پاکت کوچک تازه رندر شود تا
               بستن بدون ضربه هم پاکت را کنار نشان سکه نشان دهد. */
            if (typeof next !== "function" && state.tab !== "world") go(state.tab);
            else refreshCoinArea();
            if (showGiftModal(next, giftOn)) return;
          }
          closeModal(); toast("وارد شدی ✅");
          if (typeof next === "function") next(); else go(state.tab);
        } catch (e) { toast("کد اشتباه یا منقضی است."); b2.disabled = false; b2.textContent = "ورود"; }
      };
    } catch (e) {
      if (e.status === 429) toast("درخواست کد زیاد شده؛ یک ساعت دیگر تلاش کن.");
      else if (e.status === 503) toast("ورود با پیامک فعلاً خاموش است.");
      else if (e.status === 502) toast("پیامک ارسال نشد؛ دوباره تلاش کن.");
      else toast("ارسال کد ناموفق بود؛ دوباره تلاش کن.");
      btn.disabled = false; btn.textContent = "ارسال کد ورود";
    }
  };
}
function logout() {
  clearSession();
  state.balance = null; state.me = null; state.welcomePacket = null;
  toast("خارج شدی."); state.categoryId = null; go("home", false); navStack = [];
}

function openWorld(id, record = true) {
  if (!worldMultiPhoto() && pendingFiles.length > 1) {
    pendingPreviews.slice(1).forEach(src => URL.revokeObjectURL(src));
    pendingFiles = pendingFiles.slice(0, 1);
    pendingPreviews = pendingPreviews.slice(0, 1);
  }
  const w = state.worlds.find(x => x.id === id);
  if (!w) return;
  if (record) navigateTo({ type: "world", id });
  else currentScreen = { type: "world", id };
  state.tab = "world";
  document.querySelectorAll("#bottomnav button").forEach(b => b.classList.toggle("on", b.dataset.tab === "home"));
  const bal = state.balance ? fa(state.balance.coins) + " سکه" : "—";
  const hasGift = state.balance && state.balance.free_image > 0;
  const freeNote = hasGift
    ? `<div class="giftquality">رایگان با کیفیت استاندارد — با سکه کیفیت عالی</div>` : "";
  view.innerHTML = `
    <div class="back"><button class="arr" onclick="navBack()">→</button><b>${esc(w.name)}</b></div>
    <div class="poster"><img src="${esc(imgUrl(w.sample_image_url))}" alt="${esc(w.name)}"><span class="badge">${fa(w.coin_price)} سکه</span></div>
    <button class="selfie" onclick="pickPhoto()">
      <div class="avatar" id="selfie-avatar">${pendingPreviews.length ? `<img src="${pendingPreviews[0]}" alt="">` :
        `<svg width="30" height="30" viewBox="0 0 24 24" fill="#fff"><circle cx="12" cy="8" r="4"/><path d="M4 21c0-4 3.6-6.5 8-6.5s8 2.5 8 6.5z"/></svg>`}</div>
      <div><b>${worldMultiPhoto() ? "عکس‌های شما" : "عکس شما"}</b><small>${pendingFiles.length ? (worldMultiPhoto() ? fa(pendingFiles.length) + " عکس انتخاب شده؛ تا ۴ عکس می‌توانی بدهی" : "یک عکس انتخاب شده") : (worldMultiPhoto() ? "چهره‌تان در این دنیا ساخته می‌شود؛ تا ۴ عکس" : "چهره‌تان در این دنیا ساخته می‌شود")}</small></div>
      <span class="change">${worldMultiPhoto() && pendingFiles.length >= 4 ? "۴ عکس کامل" : pendingFiles.length ? (worldMultiPhoto() ? "افزودن عکس" : "تغییر عکس") : "انتخاب عکس"}</span>
    </button>
    ${pendingFiles.length ? `<div style="display:flex;gap:8px;margin-top:10px;flex-wrap:wrap">${pendingPreviews.map((src, i) => `<span style="position:relative;display:inline-block"><img src="${src}" alt="" style="width:64px;height:64px;object-fit:cover;border-radius:14px"><button class="linkbtn" style="position:absolute;top:-8px;inset-inline-end:-4px;margin:0;background:#fff;border-radius:50%;width:22px;height:22px;line-height:1" onclick="removeWorldPhoto(${i})" aria-label="حذف عکس">×</button></span>`).join("")}</div>` : ""}
    <div class="cost"><span>هزینه ساخت: <b>${fa(w.coin_price)} سکه</b></span><span>موجودی: ${bal}</span></div>
    <button class="cta" id="gen-btn" onclick="startGeneration(${w.id})">${hasGift ? `ساخت تصویر <span class="giftbadge">هدیه</span>` : `ساخت عکس ✦ ${fa(w.coin_price)} سکه`}</button>
    ${freeNote}
    <div class="note">عکس ساخته‌شده در «تصاویر من» ذخیره می‌شود</div>`;
  window.scrollTo(0, 0);
  syncBackButton();
}
function pickPhoto(target) {
  pickTarget = target || "world";
  /* v25: چندتایی بودن تابع تنظیم ادمین هر بخش است. */
  $("#file-input").multiple = pickTarget === "custom" ? customMultiPhoto() : worldMultiPhoto();
  $("#file-input").click();
}
$("#file-input").addEventListener("change", e => {
  const picked = Array.from(e.target.files || []);
  e.target.value = "";
  if (!picked.length) return;
  if (picked.some(f => f.size > 20 * 1024 * 1024)) { toast("حجم عکس بیشتر از ۲۰ مگابایت است."); return; }
  if (pickTarget === "custom") {
    if (!customMultiPhoto()) {
      customPreviews.forEach(src => URL.revokeObjectURL(src));
      customFiles = [picked[0]];
      customPreviews = [URL.createObjectURL(picked[0])];
    } else {
      for (const f of picked) {
        if (customFiles.length >= customMaxPhotos()) { toast("حداکثر ۴ عکس می‌توانی بدهی."); break; }
        customFiles.push(f);
        customPreviews.push(URL.createObjectURL(f));
      }
    }
    renderCustom();
    return;
  }
  if (!worldMultiPhoto()) {
    pendingPreviews.forEach(src => URL.revokeObjectURL(src));
    pendingFiles = [picked[0]];
    pendingPreviews = [URL.createObjectURL(picked[0])];
  } else {
    for (const f of picked) {
      if (pendingFiles.length >= worldMaxPhotos()) { toast("حداکثر ۴ عکس می‌توانی بدهی."); break; }
      pendingFiles.push(f);
      pendingPreviews.push(URL.createObjectURL(f));
    }
  }
  if (currentScreen && currentScreen.type === "world") openWorld(currentScreen.id, false);
});

function removeWorldPhoto(i) {
  if (pendingPreviews[i]) URL.revokeObjectURL(pendingPreviews[i]);
  pendingFiles.splice(i, 1);
  pendingPreviews.splice(i, 1);
  if (currentScreen && currentScreen.type === "world") openWorld(currentScreen.id, false);
}

async function startGeneration(worldId) {
  if (!requireLogin(() => openWorld(worldId))) return;
  if (!pendingFiles.length) { toast("اول عکست را انتخاب کن."); pickPhoto(); return; }
  const btn = $("#gen-btn"); btn.disabled = true; btn.textContent = "در حال ارسال عکس…";
  const fd = new FormData();
  for (const file of pendingFiles.slice(0, worldMaxPhotos())) fd.append("file", file);
  fd.append("world_id", String(worldId));
  try {
    const created = await api("/generations/with_image", { method: "POST", body: fd });
    pollGeneration(created.id);
  } catch (e) {
    btn.disabled = false;
    if (e.status === 402) { toast("سکه کافی نداری؛ اول سکه بخر."); go("profile"); }
    else if (e.status === 401) { clearSession(); openLogin(() => openWorld(worldId)); }
    else if (e.status === 400) toast("عکس قبول نشد؛ عکس دیگری امتحان کن.");
    else toast("ساخت عکس شروع نشد؛ دوباره تلاش کن.");
    const w = state.worlds.find(x => x.id === worldId);
    if (w) btn.innerHTML = state.balance && state.balance.free_image > 0
      ? `ساخت تصویر <span class="giftbadge">هدیه</span>` : `ساخت عکس ✦ ${fa(w.coin_price)} سکه`;
  }
}
/* برچسب نگهداری از تنظیمات عمومی: غیرفعال یا صفر یعنی برچسب آن
   بخش نمی‌آید؛ هر دو غیرفعال یعنی هیچ برچسبی نیست. تنظیمات قدیمیِ
   بدون این کلیدها: رایگان مثل قبل ۲۴ ساعت، پولی بدون برچسب. */
function retention(kind) {
  const s = state.settings;
  const enabledRaw = s[`retention_${kind}_enabled`];
  const amountRaw = s[kind === "paid" ? "retention_paid_days" : "retention_free_hours"];
  if (enabledRaw === undefined && amountRaw === undefined) {
    return kind === "free" ? 24 : 0;
  }
  const amount = settingNum(amountRaw);
  const enabled = enabledRaw === undefined ? amount > 0 : settingOn(enabledRaw);
  return enabled && amount > 0 ? amount : 0;
}
function retentionLabel(g) {
  if (g.is_free) {
    if (g.in_gallery) return "";
    const hours = retention("free");
    return hours ? `<div class="retention">تا ${fa(hours)} ساعت نگهداری می‌شود</div>` : "";
  }
  const days = retention("paid");
  return days ? `<div class="retention">تا ${fa(days)} روز نگهداری می‌شود</div>` : "";
}
/* متن نتیجه عکس هدیه — عین اپ؛ مدت ماندن از تنظیمات نگهداری. */
function giftResultNote(isFree) {
  if (!isFree) return "";
  const hours = retention("free");
  return `<div class="giftresult"><p>این تصویر با هدیه رایگان ساخته شد</p>
    <b>تصویر بعدی با سکه، کیفیت خیلی عالی دارد — چهره و حالت‌ها قشنگ‌تر</b>
    ${hours ? `<span>هدیه را دانلود کن؛ فقط ${fa(hours)} ساعت می‌ماند</span>` : ""}</div>`;
}
function pollGeneration(id) {
  openModal(`<div class="genstatus"><div class="spin"></div>
    <b>در حال ساخت عکس…</b><p>معمولاً کمتر از دو دقیقه طول می‌کشد.<br>این صفحه را نبند.</p></div>`);
  let tries = 0;
  const tick = async () => {
    tries++;
    try {
      const g = await api("/generations/" + id);
      if (g.status === "done" && g.output_url) {
        loadUser();
        openModal(`<h3>عکست آماده شد 🎉</h3>
          <img class="resultimg" src="${esc(imgUrl(g.output_url))}" alt="عکس ساخته‌شده">
          ${giftResultNote(g.is_free)}
          <a class="cta" style="display:block;text-decoration:none" href="${esc(imgUrl(g.output_url))}" target="_blank" rel="noopener">باز کردن / ذخیره عکس</a>
          <button class="cta ghost" onclick="submitToGallery(${id})">🖼️ ارسال به نگارخانه</button>
          <button class="cta ghost" onclick="closeModal();go('mine')">رفتن به تصاویر من</button>`);
        return;
      }
      if (g.status === "failed") {
        loadUser();
        const errText = String(g.error || "");
        const safety = errText.includes("content_policy_violation") ||
          errText.includes("مطابق با قوانین");
        openModal(`<h3>ساخت ناموفق بود</h3>
          <p>${safety
            ? "پرامپت مورد نظر مطابق با قوانین نیست لطفا پرامپت رو تغییر بدید"
            : "هزینه‌ای از تو کم نشده است. دنیای دیگری را امتحان کن یا دوباره تلاش کن."}</p>
          <button class="cta" onclick="closeModal()">باشه</button>`);
        return;
      }
    } catch (e) { /* ادامه پولینگ */ }
    if (tries > 90) {
      openModal(`<h3>ساخت طول کشید</h3><p>عکس در «تصاویر من» ظاهر می‌شود؛ چند لحظه دیگر آنجا را ببین.</p>
        <button class="cta" onclick="closeModal();go('mine')">تصاویر من</button>`);
      return;
    }
    setTimeout(tick, 3000);
  };
  tick();
}

async function renderMine() {
  if (!token) {
    view.innerHTML = `${header()}<div class="empty"><div class="big">🖼️</div>
      برای دیدن عکس‌هایت وارد شو.<br><button class="cta" style="max-width:280px;margin:14px auto 0" onclick="openLogin(()=>go('mine'))">ورود با موبایل</button></div>`;
    return;
  }
  view.innerHTML = `${header()}<div class="loading"><div class="spin"></div>در حال آوردن عکس‌ها…</div>`;
  try {
    const items = await api("/generations/mine");
    const done = items.filter(g => g.status === "done" && g.output_url);
    state.mineItems = done;
    const busy = items.filter(g => g.status !== "done" && g.status !== "failed");
    view.innerHTML = `${header()}
      <div class="sec"><b>تصاویر من</b><button onclick="openCustom()">✦ عکس سفارشی</button></div>
      ${busy.length ? `<div class="iosguide">⏳ ${fa(busy.length)} عکس در حال ساخت است؛ کمی بعد این صفحه را تازه کن.</div>` : ""}
      ${done.length ? `<div class="grid">${done.map((g, i) => `
        <button class="card" onclick="openResult(${i})">
          <div class="im"><img loading="lazy" src="${esc(imgUrl(g.output_url))}" alt=""></div>
          <div class="nm">${esc(g.world_name || "عکس سفارشی")}${g.is_free ? " · رایگان" : ""}</div>
          ${retentionLabel(g)}</button>`).join("")}</div>`
      : `<div class="empty"><div class="big">🖼️</div>هنوز عکسی نساخته‌ای.<br>از صفحه اصلی یک دنیا انتخاب کن.</div>`}`;
  } catch (e) {
    if (e.status === 401) { clearSession(); renderMine(); }
    else view.innerHTML = `${header()}<div class="empty">آوردن عکس‌ها ناموفق بود.<br><button class="cta" style="max-width:240px;margin:14px auto 0" onclick="renderMine()">تلاش دوباره</button></div>`;
  }
}
function openResult(i) {
  const g = (state.mineItems || [])[i];
  if (!g) return;
  const url = imgUrl(g.output_url), genId = g.id, inGallery = g.in_gallery;
  openModal(`<h3>${esc(g.world_name || "عکس من")}</h3><img class="resultimg" src="${esc(url)}" alt="">
    ${giftResultNote(g.is_free)}
    <a class="cta" style="display:block;text-decoration:none" href="${esc(url)}" target="_blank" rel="noopener">باز کردن / ذخیره عکس</a>
    ${genId ? (inGallery
      ? `<div class="note">این عکس به نگارخانه فرستاده شده است.</div>`
      : `<button class="cta ghost" onclick="submitToGallery(${genId})">🖼️ ارسال به نگارخانه</button>`) : ""}
    <button class="cta ghost" onclick="closeModal()">بستن</button>`);
}

function openCustom() { go("custom"); }

function renderCustom() {
  if (!customMultiPhoto() && customFiles.length > 1) {
    customPreviews.slice(1).forEach(src => URL.revokeObjectURL(src));
    customFiles = customFiles.slice(0, 1);
    customPreviews = customPreviews.slice(0, 1);
  }
  const improveOn = String(state.settings.custom_prompt_improve_enabled ?? "1") !== "0";
  const bal = state.balance ? fa(state.balance.coins) + " سکه" : "—";
  view.innerHTML = `${header()}
    <div class="sec"><b>✦ عکس سفارشی</b></div>
    <p class="sub">${customMultiPhoto() ? "پرامپتت را بنویس و عکس دلخواهت را بساز. عکس اختیاری است و تا ۴ عکس می‌توانی بدهی؛ اگر عکس بدهی، همان عکس‌ها با پرامپت تو ویرایش می‌شوند." : "پرامپتت را بنویس و عکس دلخواهت را بساز. عکس اختیاری است و یک عکس می‌توانی بدهی؛ اگر عکس بدهی، همان عکس با پرامپت تو ویرایش می‌شود."}</p>
    <button class="selfie" onclick="pickPhoto('custom')">
      <div class="avatar">${customPreviews.length ? `<img src="${customPreviews[0]}" alt="">` :
        `<svg width="30" height="30" viewBox="0 0 24 24" fill="#fff"><circle cx="12" cy="8" r="4"/><path d="M4 21c0-4 3.6-6.5 8-6.5s8 2.5 8 6.5z"/></svg>`}</div>
      <div><b>${customMultiPhoto() ? "عکس‌های شما (اختیاری)" : "عکس شما (اختیاری)"}</b><small>${customFiles.length ? (customMultiPhoto() ? fa(customFiles.length) + " عکس انتخاب شده" : "یک عکس انتخاب شده") : "بدون عکس هم می‌شود ساخت"}</small></div>
      <span class="change">${customMultiPhoto() && customFiles.length >= 4 ? "۴ عکس کامل" : customFiles.length ? (customMultiPhoto() ? "افزودن عکس" : "تغییر عکس") : "انتخاب عکس"}</span>
    </button>
    ${customFiles.length ? `<div style="display:flex;gap:8px;margin-top:10px;flex-wrap:wrap">${customPreviews.map((src, i) => `<span style="position:relative;display:inline-block"><img src="${src}" alt="" style="width:64px;height:64px;object-fit:cover;border-radius:14px"><button class="linkbtn" style="position:absolute;top:-8px;inset-inline-end:-4px;margin:0;background:#fff;border-radius:50%;width:22px;height:22px;line-height:1" onclick="removeCustomPhoto(${i})" aria-label="حذف عکس">×</button></span>`).join("")}</div>
    <button class="linkbtn" onclick="clearCustomPhoto()">حذف همه عکس‌های انتخاب‌شده</button>` : ""}
    <div class="field"><label>پرامپت</label>
      <textarea id="custom-prompt" rows="5" maxlength="500" placeholder="مثلاً: من کنار برج ایفل در غروب، لباس رسمی، نور طلایی…">${esc(state.customDraft)}</textarea></div>
    <div id="custom-history"></div>
    ${improveOn ? `<button class="cta ghost" id="improve-btn" onclick="improvePrompt()">✨ بهبود پرامپت</button>` : ""}
    <div class="cost"><span>هزینه ساخت: <b>${fa(state.customCoins)} سکه</b></span><span>موجودی: ${bal}</span></div>
    <button class="cta" id="custom-go" onclick="startCustom()">ساخت عکس ✦ ${fa(state.customCoins)} سکه</button>
    <div class="note">عکس سفارشی فقط با سکه ساخته می‌شود و در «تصاویر من» ذخیره می‌شود</div>`;
  const ta = $("#custom-prompt");
  ta.addEventListener("input", () => { state.customDraft = ta.value; });
  if (token) loadCustomHistory();
}
function clearCustomPhoto() {
  customPreviews.forEach(src => URL.revokeObjectURL(src));
  customFiles = [];
  customPreviews = [];
  renderCustom();
}
function removeCustomPhoto(i) {
  if (customPreviews[i]) URL.revokeObjectURL(customPreviews[i]);
  customFiles.splice(i, 1);
  customPreviews.splice(i, 1);
  renderCustom();
}
async function loadCustomHistory() {
  try {
    const prompts = await api("/generations/custom/prompts");
    const box = $("#custom-history");
    if (!box || !prompts.length) return;
    box.innerHTML = `<div class="sec" style="margin-top:12px"><b style="font-size:15px">پرامپت‌های قبلی تو</b></div>
      <div class="chips" style="flex-wrap:wrap;overflow:visible">${prompts.map((p, i) =>
        `<button class="chip" onclick="useOldPrompt(${i})">${esc(p.slice(0, 42))}${p.length > 42 ? "…" : ""}</button>`).join("")}</div>`;
    state.oldPrompts = prompts;
  } catch (e) { /* تاریخچه اختیاری است */ }
}
function useOldPrompt(i) {
  state.customDraft = (state.oldPrompts || [])[i] || "";
  renderCustom();
}
async function improvePrompt() {
  const prompt = ($("#custom-prompt").value || "").trim();
  if (!prompt) return toast("اول پرامپت را بنویس.");
  if (!requireLogin(() => go("custom"))) return;
  const btn = $("#improve-btn");
  btn.disabled = true; btn.textContent = "در حال بهبود پرامپت…";
  try {
    const r = await api("/custom-prompt/suggest", { method: "POST", json: { prompt } });
    const sugs = (r && r.suggestions) || [];
    if (!sugs.length) throw new Error("empty");
    state.suggestions = sugs;
    const box = (title, faText, enText, onclick) => `
      <button class="sugbox" onclick="${onclick}">
        <b>${title}</b>
        ${faText ? `<p>${esc(faText)}</p>` : ""}
        <span dir="ltr">${esc(enText)}</span>
      </button>`;
    openModal(`<h3>✨ بهبود پرامپت</h3>
      <p>یکی را انتخاب کن؛ تا انتخاب نکنی پرامپتت عوض نمی‌شود.</p>
      ${box("پرامپت خودم", "", prompt, "pickSuggestion(-1)")}
      ${sugs.map((s, i) => box("پیشنهاد " + fa(i + 1), s.fa || "", s.en || "", `pickSuggestion(${i})`)).join("")}
      <button class="cta ghost" onclick="closeModal()">بستن</button>`);
  } catch (e) {
    if (e.status === 403) toast("بهبود پرامپت فعلاً خاموش است.");
    else if (e.status === 401) { clearSession(); openLogin(() => go("custom")); }
    else if (e.data && e.data.error) toast(e.data.error);
    else toast("بهبود پرامپت ناموفق بود؛ دوباره تلاش کن.");
  } finally {
    const b = $("#improve-btn");
    if (b) { b.disabled = false; b.textContent = "✨ بهبود پرامپت"; }
  }
}
function pickSuggestion(i) {
  if (i >= 0 && state.suggestions && state.suggestions[i]) {
    state.customDraft = state.suggestions[i].en || state.customDraft;
    toast("پیشنهاد انتخاب شد ✅");
  }
  closeModal();
  renderCustom();
}
async function startCustom() {
  const prompt = ($("#custom-prompt").value || "").trim();
  if (!prompt) return toast("اول پرامپت را بنویس.");
  state.customDraft = prompt;
  if (!requireLogin(() => go("custom"))) return;
  const btn = $("#custom-go"); btn.disabled = true; btn.textContent = "در حال شروع…";
  try {
    const inputUrls = [];
    for (const file of customFiles.slice(0, customMaxPhotos())) {
      const fd = new FormData(); fd.append("file", file);
      const up = await api("/uploads", { method: "POST", body: fd });
      inputUrls.push(up.url);
    }
    /* input_url (عکس اول) هم فرستاده می‌شود تا بک‌اند قدیمی نشکند. */
    const created = await api("/generations/custom", { method: "POST", json: { prompt, input_url: inputUrls[0] || null, input_urls: inputUrls } });
    pollGeneration(created.id);
  } catch (e) {
    btn.disabled = false; btn.textContent = `ساخت عکس ✦ ${fa(state.customCoins)} سکه`;
    if (e.status === 402) { toast("سکه کافی نداری؛ اول سکه بخر."); go("profile"); }
    else if (e.status === 401) { clearSession(); openLogin(() => go("custom")); }
    else if (e.data && e.data.error) toast(e.data.error);
    else toast("ساخت شروع نشد؛ دوباره تلاش کن.");
  }
}

/* ---------------- نگارخانه ---------------- */
async function renderGallery() {
  view.innerHTML = `${header()}<div class="sec"><b>نگارخانه کاربران</b></div>
    <div class="loading"><div class="spin"></div>در حال آوردن نگارخانه…</div>`;
  try {
    const [items] = await Promise.all([
      api("/gallery/public"),
      token ? api("/image-likes").then(likes => {
        state.likedIds = new Set((likes || []).map(l => l.id));
      }).catch(() => {}) : Promise.resolve(),
    ]);
    state.gallery = items || [];
    view.innerHTML = `${header()}
      <div class="sec"><b>نگارخانه کاربران</b><span style="color:var(--mut);font-size:13px">${fa(state.gallery.length)} عکس</span></div>
      <p class="sub">عکس‌های تأییدشده کاربران چهره‌ساز. روی هر عکس بزن تا بزرگ ببینی.</p>
      ${state.gallery.length ? `<div class="ggrid">${state.gallery.map((g, i) => `
        <div class="gcard">
          <button class="gim" onclick="openGalleryItem(${i})">
            <img loading="lazy" src="${esc(imgUrl(g.image_url))}" alt="">
            ${g.is_free ? "" : `<span class="qchip">کیفیت بالا</span>`}
          </button>
          <div class="gnm"><span>${esc(g.world_name || "عکس سفارشی")}</span>
            <button class="heart ${state.likedIds.has(g.generation_id) ? "on" : ""}" id="heart-${g.generation_id}"
              onclick="toggleLike(${g.generation_id})" aria-label="پسندیدن">♥</button></div>
        </div>`).join("")}</div>`
      : `<div class="empty"><div class="big">🖼️</div>هنوز عکسی در نگارخانه منتشر نشده است.</div>`}
      ${promoBanner()}`;
  } catch (e) {
    view.innerHTML = `${header()}<div class="sec"><b>نگارخانه کاربران</b></div>
      <div class="empty">آوردن نگارخانه ناموفق بود.<br>
      <button class="cta" style="max-width:240px;margin:14px auto 0" onclick="renderGallery()">تلاش دوباره</button></div>`;
  }
}
function openGalleryItem(i) {
  const g = state.gallery[i];
  if (!g) return;
  const liked = state.likedIds.has(g.generation_id);
  openModal(`<h3>${esc(g.world_name || "عکس سفارشی")}</h3>
    <img class="resultimg" src="${esc(imgUrl(g.image_url))}" alt="">
    ${g.world_id ? `<button class="cta" onclick="closeModal();openWorld(${g.world_id})">ساخت عکس در همین دنیا</button>` : ""}
    <button class="cta ghost" id="modal-heart" onclick="toggleLike(${g.generation_id}, true)">${liked ? "♥ پسندیده‌ای" : "♡ پسندیدن"}</button>
    <button class="cta ghost" onclick="closeModal()">بستن</button>`);
}
async function toggleLike(genId, inModal) {
  if (!requireLogin(() => go("gallery"))) return;
  const liked = state.likedIds.has(genId);
  try {
    if (liked) {
      await api("/image-likes/" + genId, { method: "DELETE" });
      state.likedIds.delete(genId);
    } else {
      await api("/image-likes", { method: "POST", json: { generation_id: genId } });
      state.likedIds.add(genId);
    }
    const h = document.getElementById("heart-" + genId);
    if (h) h.classList.toggle("on", state.likedIds.has(genId));
    const mh = $("#modal-heart");
    if (mh) mh.textContent = state.likedIds.has(genId) ? "♥ پسندیده‌ای" : "♡ پسندیدن";
  } catch (e) {
    if (e.status === 404) toast("قلب فقط روی عکس‌های خودت کار می‌کند.");
    else if (e.status === 401) { clearSession(); openLogin(() => go("gallery")); }
    else toast("ثبت پسند ناموفق بود.");
  }
}
async function submitToGallery(genId) {
  if (!requireLogin(() => go("mine"))) return;
  try {
    const r = await api("/gallery/submit", { method: "POST", json: { generation_id: genId } });
    toast(r.duplicate ? "این عکس قبلاً به نگارخانه فرستاده شده است." : "فرستاده شد؛ بعد از تأیید در نگارخانه می‌آید ✅", 4500);
    closeModal();
    if (state.tab === "mine") renderMine();
  } catch (e) {
    toast("ارسال به نگارخانه ناموفق بود.");
  }
}

async function renderProfile() {
  if (!token) {
    view.innerHTML = `${header()}<div class="empty"><div class="big">👤</div>
      برای دیدن پروفایل و خرید سکه وارد شو.<br>
      <button class="cta" style="max-width:280px;margin:14px auto 0" onclick="openLogin(()=>go('profile'))">ورود با موبایل</button></div>
      ${promoBanner()}${iosGuide()}`;
    return;
  }
  const packs = state.packs.slice().sort((a, b) => a.sort_order - b.sort_order);
  if (!state.selectedPack && packs.length) state.selectedPack = (packs.find(p => p.badge) || packs[0]).id;
  view.innerHTML = `
    <div class="back"><b>پروفایل</b></div>
    <div class="prof">
      <div class="avatar"><svg width="34" height="34" viewBox="0 0 24 24" fill="#fff"><circle cx="12" cy="8" r="4"/><path d="M4 21c0-4 3.6-6.5 8-6.5s8 2.5 8 6.5z"/></svg></div>
      <div><b>کاربر چهره‌ساز</b><small dir="ltr">${esc(state.me ? state.me.mobile_masked : "")}</small></div>
    </div>
    <div class="balance"><div><small>موجودی سکه</small><b>${state.balance ? fa(state.balance.coins) : "…"} سکه</b>
      ${state.balance && state.balance.free_image > 0 ? `<small>عکس رایگان باقی‌مانده: ${fa(state.balance.free_image)}</small>` : ""}</div>
      <div class="coin">س</div></div>
    <div class="sec"><b>خرید سکه</b></div>
    ${packs.map(p => `<button class="pack ${state.selectedPack === p.id ? "on" : ""}" onclick="selectPack(${p.id})">
      <span class="radio"></span>
      <span><b>بسته ${esc(p.name)} — ${fa(p.coins)} سکه${p.badge ? " ⭐" : ""}</b>
      ${p.gift_coins ? `<small>+ ${fa(p.gift_coins)} سکه هدیه${p.gift_scope === "first" ? " (خرید اول)" : ""}</small>` : ""}</span>
      <span class="pr">${p.original_price_toman ? `<span class="orig">${fa(p.original_price_toman)} تومان</span>` : ""}${fa(p.price_toman)} تومان</span>
    </button>`).join("")}
    <button class="cta" id="pay-btn" onclick="payZibal()">پرداخت</button>
    ${IS_EITAA && settingOn(state.settings.eitaa_discount_enabled) ? `
    <!-- موقت برای بررسی انتشار ایتا: نمایش کد فقط در برنامک ایتاست و
         بعد از تأیید انتشار باید برداشته شود. -->
    <div style="margin-top:14px;padding:12px;border:1px solid var(--line);border-radius:14px;text-align:center">
      <small>کد تخفیف ۱۰۰٪ بررسی</small>
      <b dir="ltr" style="display:block;margin-top:4px;font-size:18px;letter-spacing:.5px">CHEHRE-EITAA-100</b>
    </div>
    <div class="field" style="margin-top:14px"><label>کد تخفیف</label>
      <input id="discount-code" dir="ltr" value="CHEHRE-EITAA-100" placeholder="کد تخفیف را وارد کن" autocomplete="off"></div>
    <button class="cta ghost" id="discount-btn" onclick="applyEitaaDiscount()">ثبت کد تخفیف</button>` : ""}
    <div class="rows">
      <button onclick="openHistory()">تاریخچه خرید <span>‹</span></button>
      <button onclick="openTickets()">پشتیبانی و تیکت‌ها <span>‹</span></button>
      <button class="logout" onclick="logout()">خروج از حساب <span>‹</span></button>
    </div>
    ${promoBanner()}
    ${iosGuide()}`;
}
function selectPack(id) { state.selectedPack = id; renderProfile(); }
async function payZibal() {
  if (!requireLogin(() => go("profile"))) return;
  if (!state.selectedPack) return toast("اول یک بسته سکه انتخاب کن.");
  const btn = $("#pay-btn"); btn.disabled = true; btn.textContent = "در حال اتصال به درگاه…";
  try {
    /* fallback=true: مسیر فعلی بک‌اند برای پرداخت زیبال وقتی پرچم
       مستقیم پک خاموش است ولی دکمه جایگزین روشن است. */
    const r = await api("/coins/purchases/zibal", { method: "POST", json: { pack_id: state.selectedPack, fallback: true, source: IS_EITAA ? "eitaa" : "web", store: IS_EITAA ? "eitaa" : undefined } });
    if (!/^https:\/\//.test(String(r.payment_url || ""))) throw new Error("bad payment url");
    localStorage.setItem(PENDING_KEY, String(r.purchase_id));
    const wa = window.Eitaa && window.Eitaa.WebApp;
    if (IS_EITAA && wa && wa.openLink) {
      /* درگاه زیبال باید خارج از ایتا باز شود؛ برگشت کاربر با
         visibilitychange وضعیت پرداخت را بررسی می‌کند. */
      wa.openLink(r.payment_url);
      btn.disabled = false; btn.textContent = "پرداخت";
      toast("درگاه پرداخت در مرورگر باز شد؛ بعد از پرداخت به ایتا برگرد.", 5000);
    } else location.href = r.payment_url;
  } catch (e) {
    btn.disabled = false; btn.textContent = "پرداخت";
    if (e.status === 403) toast("پرداخت برای این بسته فعلاً فعال نیست.");
    else if (e.status === 503) toast("درگاه پرداخت فعلاً در دسترس نیست.");
    else if (e.status === 401) { clearSession(); openLogin(() => go("profile")); }
    else toast("اتصال به درگاه ناموفق بود؛ دوباره تلاش کن.");
  }
}
/* کد تخفیف ۱۰۰٪ برنامک ایتا: سکه‌ی بسته‌ی انتخابی بدون پرداخت،
   اعتبارسنجی در سرور و فقط برای کاربر ایتا. */
async function applyEitaaDiscount() {
  if (!requireLogin(() => go("profile"))) return;
  const code = ($("#discount-code").value || "").trim();
  if (!code) return toast("کد تخفیف را وارد کن.");
  if (!state.selectedPack) return toast("اول یک بسته سکه انتخاب کن.");
  const btn = $("#discount-btn"); btn.disabled = true; btn.textContent = "در حال بررسی…";
  try {
    await api("/coins/purchases/eitaa-discount", { method: "POST", json: { pack_id: state.selectedPack, code } });
    await loadUser();
    toast("کد تخفیف ثبت شد؛ سکه‌ها اضافه شدند 🎉", 5000);
    renderProfile();
  } catch (e) {
    btn.disabled = false; btn.textContent = "ثبت کد تخفیف";
    if (e.status === 422) toast("کد تخفیف درست نیست.");
    else if (e.status === 409) toast("این کد دیگر قابل استفاده نیست.");
    else if (e.status === 403) toast("کد تخفیف فعلاً فعال نیست.");
    else toast("ثبت کد تخفیف ناموفق بود؛ دوباره تلاش کن.");
  }
}
async function openHistory() {
  openModal(`<h3>تاریخچه خرید</h3><div class="loading"><div class="spin"></div>در حال آوردن…</div>`);
  try {
    const items = await api("/coins/purchases/mine");
    const st = s => s === "paid" || s === "verified" || s === "completed"
      ? `<span class="st-ok">موفق</span>` : s === "pending"
      ? `<span class="st-pend">در انتظار</span>` : `<span class="st-bad">ناموفق</span>`;
    openModal(`<h3>تاریخچه خرید</h3>
      ${items.length ? `<div class="rows" style="margin-top:10px">${items.map(p => `
        <div class="hist"><div><b>${esc(p.pack_name)} — ${fa(p.coins)} سکه</b>
        <small>${esc(p.created_at_fa || "")} · ${fa(Math.round((p.amount_irr || 0) / 10))} تومان</small></div>${st(p.status)}</div>`).join("")}</div>`
      : `<p>هنوز خریدی ثبت نشده است.</p>`}
      <button class="cta ghost" onclick="closeModal()">بستن</button>`);
  } catch (e) {
    openModal(`<h3>تاریخچه خرید</h3><p>آوردن تاریخچه ناموفق بود.</p>
      <button class="cta ghost" onclick="closeModal()">بستن</button>`);
  }
}

/* تیکت پشتیبانی در پروفایل — همان API اپ؛ در سایت و برنامک ایتا. */
const ticketStatusFa = st => st === "closed" ? "بسته" : "باز";
async function openTickets() {
  if (!requireLogin(() => go("profile"))) return;
  openModal(`<h3>پشتیبانی و تیکت‌ها</h3><div class="loading"><div class="spin"></div>در حال آوردن…</div>`, null);
  try {
    const items = await api("/tickets");
    openModal(`<h3>پشتیبانی و تیکت‌ها</h3>
      ${items.length ? `<div class="rows" style="margin-top:10px">${items.map(t => `
        <button onclick="openTicket(${t.id})"><span class="ticketrow"><b>${esc(t.subject)}</b>
        <small>وضعیت: ${ticketStatusFa(t.status)}</small></span><span>‹</span></button>`).join("")}</div>`
      : `<p>هنوز تیکتی نداری؛ اگر سؤالی داری تیکت تازه بزن.</p>`}
      <button class="cta" onclick="openNewTicket()">تیکت تازه</button>
      <button class="cta ghost" onclick="closeModal()">بستن</button>`, null);
  } catch (e) {
    if (e.status === 401) { clearSession(); closeModal(); openLogin(() => go("profile")); return; }
    openModal(`<h3>پشتیبانی و تیکت‌ها</h3><p>آوردن تیکت‌ها ناموفق بود.</p>
      <button class="cta ghost" onclick="closeModal()">بستن</button>`, null);
  }
}
function openNewTicket() {
  openModal(`<h3>تیکت تازه</h3>
    <div class="field"><label>موضوع</label><input id="ticket-subject" maxlength="255" placeholder="موضوع پیامت"></div>
    <div class="field"><label>پیام</label><textarea id="ticket-message" maxlength="4000" rows="5" placeholder="پیامت را بنویس…"></textarea></div>
    <button class="cta" id="ticket-send" onclick="sendNewTicket()">ارسال تیکت</button>
    <button class="cta ghost" onclick="openTickets()">بازگشت</button>`, "tickets");
}
async function sendNewTicket() {
  const subject = $("#ticket-subject").value.trim();
  const message = $("#ticket-message").value.trim();
  if (!subject || !message) return toast("موضوع و پیام را بنویس.");
  const btn = $("#ticket-send"); btn.disabled = true; btn.textContent = "در حال ارسال…";
  try {
    const t = await api("/tickets", { method: "POST", json: { subject, message } });
    toast("تیکتت ارسال شد.");
    openTicket(t.id);
  } catch (e) {
    btn.disabled = false; btn.textContent = "ارسال تیکت";
    toast(e.status === 401 ? "اول وارد شو." : "ارسال تیکت انجام نشد.");
  }
}
async function openTicket(id) {
  openModal(`<h3>تیکت</h3><div class="loading"><div class="spin"></div>در حال آوردن…</div>`, "tickets");
  try {
    const t = await api("/tickets/" + id);
    const msgs = (t.messages || []).map(m => `
      <div class="ticketmsg ${m.sender === "admin" ? "admin" : "user"}">
        <b>${m.sender === "admin" ? "پشتیبانی" : "تو"}</b><p>${esc(m.body)}</p></div>`).join("");
    openModal(`<h3>${esc(t.subject)}</h3>
      <p>وضعیت: ${ticketStatusFa(t.status)}</p>
      <div class="ticketthread">${msgs || "<p>پیامی نیست.</p>"}</div>
      ${t.status === "closed" ? `<p>این تیکت بسته شده است؛ برای ادامه تیکت تازه بزن.</p>`
      : `<div class="field"><label>پاسخ تو</label><textarea id="ticket-reply" maxlength="4000" rows="4" placeholder="پاسخت را بنویس…"></textarea></div>
         <button class="cta" id="ticket-reply-send" onclick="sendTicketReply(${t.id})">ارسال پاسخ</button>`}
      <button class="cta ghost" onclick="openTickets()">بازگشت به تیکت‌ها</button>`, "tickets");
  } catch (e) {
    openModal(`<h3>تیکت</h3><p>آوردن تیکت ناموفق بود.</p>
      <button class="cta ghost" onclick="openTickets()">بازگشت</button>`, "tickets");
  }
}
async function sendTicketReply(id) {
  const body = $("#ticket-reply").value.trim();
  if (!body) return toast("پاسخت را بنویس.");
  const btn = $("#ticket-reply-send"); btn.disabled = true; btn.textContent = "در حال ارسال…";
  try {
    await api("/tickets/" + id + "/messages", { method: "POST", json: { body } });
    toast("پاسخت ارسال شد.");
    openTicket(id);
  } catch (e) {
    btn.disabled = false; btn.textContent = "ارسال پاسخ";
    toast(e.status === 422 ? "این تیکت بسته شده است." : "ارسال پاسخ انجام نشد.");
  }
}

function go(tab, record = true) {
  if (record) navigateTo({ type: "tab", tab });
  else currentScreen = { type: "tab", tab };
  state.tab = tab;
  document.querySelectorAll("#bottomnav button").forEach(b => b.classList.toggle("on", b.dataset.tab === tab));
  if (tab === "home") renderHome();
  else if (tab === "search") renderSearch();
  else if (tab === "custom") renderCustom();
  else if (tab === "gallery") renderGallery();
  else if (tab === "mine") renderMine();
  else if (tab === "profile") renderProfile();
  window.scrollTo(0, 0);
  syncBackButton();
}
document.querySelectorAll("#bottomnav button").forEach(b =>
  b.addEventListener("click", () => go(b.dataset.tab)));

async function loadUser() {
  if (!token && !refreshToken) return;
  try {
    const [bal, me] = await Promise.all([api("/coins/balance"), api("/auth/me")]);
    state.me = me;
    /* auth/me در v24 موجودی و اعتبار رایگان و پاکت را هم می‌دهد؛
       پاسخ coins/balance قدیمی هم همچنان خوانده می‌شود. */
    state.balance = {
      coins: bal && bal.coins !== undefined ? bal.coins
        : me && me.balance !== undefined ? me.balance : 0,
      free_image: bal && bal.free_image !== undefined ? bal.free_image
        : me && me.free_image_credits !== undefined ? me.free_image_credits : 0,
    };
    const wp = normalizeWelcomePacket(me && me.welcome_packet);
    if (wp) state.welcomePacket = wp;
    pingActivity();
  } catch (e) {
    if (e.status === 401) {
      clearSession();
      state.balance = null; state.me = null; state.welcomePacket = null;
    }
  }
}
let recheckRunning = false;
async function recheckPendingPurchase(retries = 5) {
  const pid = localStorage.getItem(PENDING_KEY);
  if (!pid || !token || recheckRunning) return;
  recheckRunning = true;
  try {
    for (let i = 0; i < retries; i++) {
      let r;
      try {
        r = await api(`/coins/purchases/${pid}/zibal/recheck`, { method: "POST" });
      } catch (e) {
        if (e.status === 404 || e.status === 400) {
          localStorage.removeItem(PENDING_KEY);
          return;
        }
        /* 502/503: درگاه در دسترس نیست؛ بعداً دوباره بررسی می‌شود. */
        if (i < retries - 1) await new Promise(res => setTimeout(res, 4000));
        continue;
      }
      /* بک‌اند وضعیت موفق را verified/consumed برمی‌گرداند، نه paid. */
      if (r.status === "verified" || r.status === "consumed" || r.already_credited) {
        localStorage.removeItem(PENDING_KEY);
        await loadUser();
        toast("پرداخت موفق بود؛ سکه‌ها اضافه شدند 🎉", 5000);
        if (state.tab === "profile") renderProfile();
        return;
      }
      if (r.status === "failed") {
        localStorage.removeItem(PENDING_KEY);
        await loadUser();
        toast("پرداخت کامل نشد؛ پولی از حسابت کم نشده است.", 5000);
        if (state.tab === "profile") renderProfile();
        return;
      }
      /* pending: ممکن است تسویه هنوز تمام نشده باشد؛ چند بار دیگر بپرس. */
      if (i < retries - 1) await new Promise(res => setTimeout(res, 4000));
    }
  } finally {
    recheckRunning = false;
  }
}
/* برگشت از درگاه: کالبک زیبال صفحه نتیجه بک‌اند را نشان می‌دهد و کاربر
   دستی به وب برمی‌گردد؛ با برگشت به تب، وضعیت پرداخت بررسی می‌شود. */
document.addEventListener("visibilitychange", () => {
  if (!document.hidden) recheckPendingPurchase(3);
});
window.addEventListener("focus", () => recheckPendingPurchase(3));
window.addEventListener("pageshow", () => recheckPendingPurchase(3));
/* برگشت از درگاه ایتا: WebView ممکن است رویداد برگشت ندهد؛ تا وقتی
   پرداخت معلق هست هر ۵ ثانیه وضعیت و موجودی بررسی می‌شود. */
setInterval(() => {
  if (!document.hidden && localStorage.getItem(PENDING_KEY)) recheckPendingPurchase(1);
}, 5000);
async function init() {
  view.innerHTML = `<div class="loading" style="padding-top:90px"><div class="spin"></div>در حال آوردن چهره‌ساز…</div>`;
  /* برنامک ایتا: لاگین یکپارچه پیش از نمایش صفحه (الزام انتشار ایتا). */
  if (IS_EITAA) {
    await eitaaLogin();
    const wa0 = window.Eitaa && window.Eitaa.WebApp;
    if (wa0) { try { wa0.ready(); wa0.expand(); } catch (e) { /* بی‌اثر */ } }
    syncBackButton();
  }
  try {
    const [worlds, categories, trends, announcements, settings, packs, cfg] = await Promise.all([
      api("/worlds"), api("/categories"), api("/trends"), api("/announcements"),
      api("/app/settings"), api("/coins/packs"), api("/app-config"),
    ]);
    state.worlds = worlds; state.categories = categories; state.trends = trends
      .slice().sort((a, b) => a.sort_order - b.sort_order);
    state.announcements = announcements; state.settings = settings || {};
    state.packs = packs; state.customCoins = (cfg && cfg.custom_prompt_coins) || 10;
  } catch (e) {
    view.innerHTML = `<div class="empty"><div class="big">📡</div>اتصال برقرار نشد.<br>
      <button class="cta" style="max-width:240px;margin:14px auto 0" onclick="init()">تلاش دوباره</button></div>`;
    return;
  }
  await loadUser();
  const q = new URLSearchParams(location.search);
  if (q.get("world")) openWorld(Number(q.get("world")));
  else go(["home", "search", "custom", "gallery", "mine", "profile"].includes(q.get("tab")) ? q.get("tab") : "home");
  recheckPendingPurchase();
}
init();
