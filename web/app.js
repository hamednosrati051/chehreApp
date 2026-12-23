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

let token = localStorage.getItem("chehre_token") || "";
let state = {
  worlds: [], categories: [], trends: [], announcements: [],
  settings: {}, packs: [], balance: null, me: null,
  tab: "home", categoryId: null, searchQ: "", selectedPack: null,
  customCoins: 10, gallery: [], likedIds: new Set(), customDraft: "",
};
let pendingFile = null, pendingPreview = "";
let customFile = null, customPreview = "", pickTarget = "world";

async function api(path, opts = {}) {
  const headers = Object.assign({}, opts.headers || {});
  if (token) headers["Authorization"] = "Bearer " + token;
  if (opts.json !== undefined) { headers["Content-Type"] = "application/json"; opts.body = JSON.stringify(opts.json); delete opts.json; }
  const res = await fetch(API + path, Object.assign({}, opts, { headers }));
  let data = null;
  try { data = await res.json(); } catch (e) { /* خالی */ }
  if (!res.ok) {
    const err = new Error((data && data.error) || ("http " + res.status));
    err.status = res.status; err.data = data;
    throw err;
  }
  return data;
}
function toast(msg, ms = 3400) {
  const t = $("#toast"); t.textContent = msg; t.classList.remove("hidden");
  clearTimeout(t._h); t._h = setTimeout(() => t.classList.add("hidden"), ms);
}
function openModal(html) { $("#modal-box").innerHTML = html; $("#modal").classList.remove("hidden"); }
function closeModal() { $("#modal").classList.add("hidden"); $("#modal-box").innerHTML = ""; }
$("#modal").addEventListener("click", e => { if (e.target.id === "modal") closeModal(); });

function coinPill() {
  if (!token) return `<button class="coinpill" onclick="openLogin()">ورود</button>`;
  const c = state.balance ? fa(state.balance.coins) : "…";
  const free = state.balance && state.balance.free_image > 0 ? ` · ${fa(state.balance.free_image)} رایگان` : "";
  return `<button class="coinpill" onclick="go('profile')">🪙 ${c} سکه${free}</button>`;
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
function iosGuide() {
  const isIos = /iPhone|iPad|iPod/.test(navigator.userAgent);
  const standalone = window.navigator.standalone || matchMedia("(display-mode: standalone)").matches;
  if (!isIos || standalone) return "";
  return `<div class="iosguide">📱 برای نصب روی آیفون: در Safari دکمه <b>اشتراک‌گذاری</b> را بزن و بعد <b>«Add to Home Screen»</b> را انتخاب کن تا چهره‌ساز مثل اپ روی صفحه اصلی بیاید.</div>`;
}

function renderHome() {
  const byId = Object.fromEntries(state.worlds.map(w => [w.id, w]));
  const ann = state.announcements[0];
  const chips = [`<button class="chip ${state.categoryId === null ? "on" : ""}" onclick="setCategory(null)">پیشنهادی</button>`]
    .concat(state.categories.map(c =>
      `<button class="chip ${state.categoryId === c.id ? "on" : ""}" onclick="setCategory(${c.id})">${esc(c.name)}</button>`)).join("");
  let body = "";
  let promoPlaced = false;
  if (state.categoryId !== null) {
    const list = state.worlds.filter(w => w.category_id === state.categoryId);
    const cat = state.categories.find(c => c.id === state.categoryId);
    body = `<div class="sec"><b>${esc(cat ? cat.name : "دنیاها")}</b></div>
      ${list.length ? `<div class="grid">${list.map(worldCard).join("")}</div>`
                    : `<div class="empty"><div class="big">🖼️</div>در این دسته دنیایی نیست.</div>`}`;
  } else {
    body = state.trends.map(t => {
      const ws = (t.world_ids || []).map(id => byId[id]).filter(Boolean);
      if (!ws.length) return "";
      const cards = t.display_type === "round"
        ? ws.map(w => `<button class="rcard" onclick="openWorld(${w.id})"><div class="ring"><img loading="lazy" src="${esc(imgUrl(w.sample_image_url))}" alt=""></div><div class="nm">${esc(w.name)}</div></button>`).join("")
        : ws.map(w => `<button class="tcard" onclick="openWorld(${w.id})"><img loading="lazy" src="${esc(imgUrl(w.sample_image_url))}" alt=""><span class="cap"><span>${esc(w.name)}</span><span class="badge">${fa(w.coin_price)} سکه</span></span></button>`).join("");
      const section = `<div class="sec"><b>${esc(t.name)}</b></div><div class="trendrow">${cards}</div>`;
      /* باکس تبلیغاتی نورا دقیقاً زیر ترند اول (مناسبت‌ها) */
      if (!promoPlaced) { promoPlaced = true; return section + nouraPromo() + secondPromo(); }
      return section;
    }).join("");
    const fresh = state.worlds.slice().sort((a, b) => b.id - a.id).slice(0, 20);
    body += `<div class="sec"><b>دنیاهای تازه</b><button onclick="go('search')">مشاهده همه</button></div>
      <div class="grid">${fresh.map(worldCard).join("")}</div>`;
  }
  view.innerHTML = `${header()}
    ${ann ? `<div class="announce">${esc(ann.title)}</div>` : ""}
    <div class="chips">${chips}</div>
    ${body}
    ${promoPlaced ? "" : nouraPromo() + secondPromo()}
    ${promoBanner()}
    ${iosGuide()}`;
}
function setCategory(id) { state.categoryId = id; renderHome(); window.scrollTo(0, 0); }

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
/* مودال هدیه ورود — عین اپ: فقط ثبت‌نام جدید و وقتی هدیه روشن است. */
function showGiftModal(next) {
  openModal(`<div class="giftmodal">
    <h3>۱ تصویر رایگان هدیه گرفتید!</h3>
    <p>همون عکس، دو کیفیت — ببین تفاوت رو:</p>
    <div class="giftpair">
      <div class="giftcol"><div class="giftim"><img src="assets/modal_free.jpg" alt="">
        <span class="giftchip free">کیفیت متوسط</span></div><small>مدل رایگان</small></div>
      <div class="giftcol"><div class="giftim paid"><img src="assets/modal_paid.jpg" alt="">
        <span class="giftchip paid">کیفیت بالا</span></div><small>مدل پولی</small></div>
    </div>
    <b>با سکه، چهره و جزئیات قشنگ‌تر می‌شه</b>
    <button class="cta" id="gift-start">شروع کن</button></div>`);
  $("#gift-start").onclick = () => {
    closeModal();
    if (typeof next === "function") next(); else go(state.tab);
  };
}
function openLogin(next) {
  openModal(`<h3>ورود به چهره‌ساز</h3>
    <p>${giftEnabled() ? "شماره موبایلت را وارد کن؛ با اولین ورود ۱ تصویر هدیه می‌گیری." : "شماره موبایلت را وارد کن."}</p>
    <div class="field"><label>شماره موبایل</label>
      <input id="login-mobile" dir="ltr" inputmode="tel" placeholder="09123456789" maxlength="11" autocomplete="tel"></div>
    <button class="cta" id="login-send">ارسال کد ورود</button>
    <button class="cta ghost" onclick="closeModal()">بستن</button>`);
  $("#login-send").onclick = async () => {
    const mobile = faDigits($("#login-mobile").value).replace(/\D/g, "");
    if (!/^09\d{9}$/.test(mobile)) return toast("شماره موبایل درست نیست.");
    const btn = $("#login-send"); btn.disabled = true; btn.textContent = "در حال ارسال…";
    try {
      /* ورود پیامکی شاخه بازار در ادمین خاموش است (503 sms_disabled)؛
         وب مثل نسخه مایکت با پیامک وارد می‌شود، پس درخواست کد با
         store=myket می‌رود. تأیید بدون store است تا ستون store کاربر
         دست نخورد. */
      await api("/auth/otp/request", { method: "POST", json: { mobile, store: "myket" } });
      openModal(`<h3>کد ورود</h3><p>کد پیامک‌شده به ${esc(mobile)} را وارد کن.</p>
        <div class="field"><label>کد ورود</label>
          <input id="login-code" dir="ltr" inputmode="numeric" placeholder="123456" maxlength="6" autocomplete="one-time-code"></div>
        <button class="cta" id="login-verify">ورود</button>
        <button class="cta ghost" onclick="openLogin()">تغییر شماره</button>`);
      $("#login-verify").onclick = async () => {
        const code = faDigits($("#login-code").value).replace(/\D/g, "");
        if (!code) return toast("کد را وارد کن.");
        const b2 = $("#login-verify"); b2.disabled = true; b2.textContent = "در حال بررسی…";
        try {
          const r = await api("/auth/otp/verify", { method: "POST", json: { mobile, code } });
          token = r.token; localStorage.setItem("chehre_token", token);
          await loadUser();
          if (r.is_new && giftEnabled()) { showGiftModal(next); return; }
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
  token = ""; localStorage.removeItem("chehre_token");
  state.balance = null; state.me = null;
  toast("خارج شدی."); go("home");
}

function openWorld(id) {
  const w = state.worlds.find(x => x.id === id);
  if (!w) return;
  state.tab = "world";
  document.querySelectorAll("#bottomnav button").forEach(b => b.classList.toggle("on", b.dataset.tab === "home"));
  const bal = state.balance ? fa(state.balance.coins) + " سکه" : "—";
  const hasGift = state.balance && state.balance.free_image > 0;
  const freeNote = hasGift
    ? `<div class="giftquality">رایگان با کیفیت استاندارد — با سکه کیفیت عالی</div>` : "";
  view.innerHTML = `
    <div class="back"><button class="arr" onclick="go('home')">→</button><b>${esc(w.name)}</b></div>
    <div class="poster"><img src="${esc(imgUrl(w.sample_image_url))}" alt="${esc(w.name)}"><span class="badge">${fa(w.coin_price)} سکه</span></div>
    <button class="selfie" onclick="pickPhoto()">
      <div class="avatar" id="selfie-avatar">${pendingPreview ? `<img src="${pendingPreview}" alt="">` :
        `<svg width="30" height="30" viewBox="0 0 24 24" fill="#fff"><circle cx="12" cy="8" r="4"/><path d="M4 21c0-4 3.6-6.5 8-6.5s8 2.5 8 6.5z"/></svg>`}</div>
      <div><b>عکس شما</b><small>${pendingFile ? esc(pendingFile.name) : "چهره‌تان در این دنیا ساخته می‌شود"}</small></div>
      <span class="change">${pendingFile ? "تغییر عکس" : "انتخاب عکس"}</span>
    </button>
    <div class="cost"><span>هزینه ساخت: <b>${fa(w.coin_price)} سکه</b></span><span>موجودی: ${bal}</span></div>
    <button class="cta" id="gen-btn" onclick="startGeneration(${w.id})">${hasGift ? `ساخت تصویر <span class="giftbadge">هدیه</span>` : `ساخت عکس ✦ ${fa(w.coin_price)} سکه`}</button>
    ${freeNote}
    <div class="note">عکس ساخته‌شده در «تصاویر من» ذخیره می‌شود</div>`;
  window.scrollTo(0, 0);
}
function pickPhoto(target) { pickTarget = target || "world"; $("#file-input").click(); }
$("#file-input").addEventListener("change", e => {
  const f = e.target.files[0];
  e.target.value = "";
  if (!f) return;
  if (f.size > 20 * 1024 * 1024) { toast("حجم عکس بیشتر از ۲۰ مگابایت است."); return; }
  if (pickTarget === "custom") {
    customFile = f;
    if (customPreview) URL.revokeObjectURL(customPreview);
    customPreview = URL.createObjectURL(f);
    renderCustom();
    return;
  }
  pendingFile = f;
  if (pendingPreview) URL.revokeObjectURL(pendingPreview);
  pendingPreview = URL.createObjectURL(f);
  const av = $("#selfie-avatar");
  if (av) { av.innerHTML = `<img src="${pendingPreview}" alt="">`; }
  const small = document.querySelector(".selfie small");
  if (small) small.textContent = f.name;
  const ch = document.querySelector(".selfie .change");
  if (ch) ch.textContent = "تغییر عکس";
});

async function startGeneration(worldId) {
  if (!requireLogin(() => openWorld(worldId))) return;
  if (!pendingFile) { toast("اول عکست را انتخاب کن."); pickPhoto(); return; }
  const btn = $("#gen-btn"); btn.disabled = true; btn.textContent = "در حال ارسال عکس…";
  const fd = new FormData();
  fd.append("file", pendingFile);
  fd.append("world_id", String(worldId));
  try {
    const created = await api("/generations/with_image", { method: "POST", body: fd });
    pollGeneration(created.id);
  } catch (e) {
    btn.disabled = false;
    if (e.status === 402) { toast("سکه کافی نداری؛ اول سکه بخر."); go("profile"); }
    else if (e.status === 401) { token = ""; localStorage.removeItem("chehre_token"); openLogin(() => openWorld(worldId)); }
    else if (e.status === 400) toast("عکس قبول نشد؛ عکس دیگری امتحان کن.");
    else toast("ساخت عکس شروع نشد؛ دوباره تلاش کن.");
    const w = state.worlds.find(x => x.id === worldId);
    if (w) btn.innerHTML = state.balance && state.balance.free_image > 0
      ? `ساخت تصویر <span class="giftbadge">هدیه</span>` : `ساخت عکس ✦ ${fa(w.coin_price)} سکه`;
  }
}
/* متن نتیجه عکس هدیه — عین اپ. */
function giftResultNote(isFree) {
  if (!isFree) return "";
  return `<div class="giftresult"><p>این تصویر با هدیه رایگان ساخته شد</p>
    <b>تصویر بعدی با سکه، کیفیت خیلی عالی دارد — چهره و حالت‌ها قشنگ‌تر</b>
    <span>هدیه را دانلود کن؛ فقط ۲۴ ساعت می‌ماند</span></div>`;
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
          <div class="nm">${esc(g.world_name || "عکس سفارشی")}${g.is_free ? " · رایگان" : ""}</div></button>`).join("")}</div>`
      : `<div class="empty"><div class="big">🖼️</div>هنوز عکسی نساخته‌ای.<br>از صفحه اصلی یک دنیا انتخاب کن.</div>`}`;
  } catch (e) {
    if (e.status === 401) { token = ""; localStorage.removeItem("chehre_token"); renderMine(); }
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
  const improveOn = String(state.settings.custom_prompt_improve_enabled ?? "1") !== "0";
  const bal = state.balance ? fa(state.balance.coins) + " سکه" : "—";
  view.innerHTML = `${header()}
    <div class="sec"><b>✦ عکس سفارشی</b></div>
    <p class="sub">پرامپتت را بنویس و عکس دلخواهت را بساز. عکس اختیاری است؛ اگر عکس بدهی، همان عکس با پرامپت تو ویرایش می‌شود.</p>
    <button class="selfie" onclick="pickPhoto('custom')">
      <div class="avatar">${customPreview ? `<img src="${customPreview}" alt="">` :
        `<svg width="30" height="30" viewBox="0 0 24 24" fill="#fff"><circle cx="12" cy="8" r="4"/><path d="M4 21c0-4 3.6-6.5 8-6.5s8 2.5 8 6.5z"/></svg>`}</div>
      <div><b>عکس شما (اختیاری)</b><small>${customFile ? esc(customFile.name) : "بدون عکس هم می‌شود ساخت"}</small></div>
      <span class="change">${customFile ? "تغییر عکس" : "انتخاب عکس"}</span>
    </button>
    ${customFile ? `<button class="linkbtn" onclick="clearCustomPhoto()">حذف عکس انتخاب‌شده</button>` : ""}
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
  customFile = null;
  if (customPreview) URL.revokeObjectURL(customPreview);
  customPreview = "";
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
    else if (e.status === 401) { token = ""; localStorage.removeItem("chehre_token"); openLogin(() => go("custom")); }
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
    let inputUrl = null;
    if (customFile) {
      const fd = new FormData(); fd.append("file", customFile);
      const up = await api("/uploads", { method: "POST", body: fd });
      inputUrl = up.url;
    }
    const created = await api("/generations/custom", { method: "POST", json: { prompt, input_url: inputUrl } });
    pollGeneration(created.id);
  } catch (e) {
    btn.disabled = false; btn.textContent = `ساخت عکس ✦ ${fa(state.customCoins)} سکه`;
    if (e.status === 402) { toast("سکه کافی نداری؛ اول سکه بخر."); go("profile"); }
    else if (e.status === 401) { token = ""; localStorage.removeItem("chehre_token"); openLogin(() => go("custom")); }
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
    else if (e.status === 401) { token = ""; localStorage.removeItem("chehre_token"); openLogin(() => go("gallery")); }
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
    <button class="cta" id="pay-btn" onclick="payZibal()">پرداخت با زیبال</button>
    <div class="rows">
      <button onclick="openHistory()">تاریخچه خرید <span>‹</span></button>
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
    const r = await api("/coins/purchases/zibal", { method: "POST", json: { pack_id: state.selectedPack, fallback: true, source: "web" } });
    if (!/^https:\/\//.test(String(r.payment_url || ""))) throw new Error("bad payment url");
    localStorage.setItem("chehre_pending_purchase", String(r.purchase_id));
    location.href = r.payment_url;
  } catch (e) {
    btn.disabled = false; btn.textContent = "پرداخت با زیبال";
    if (e.status === 403) toast("پرداخت زیبال برای این بسته فعلاً فعال نیست.");
    else if (e.status === 503) toast("درگاه پرداخت فعلاً در دسترس نیست.");
    else if (e.status === 401) { token = ""; localStorage.removeItem("chehre_token"); openLogin(() => go("profile")); }
    else toast("اتصال به درگاه ناموفق بود؛ دوباره تلاش کن.");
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

function go(tab) {
  state.tab = tab;
  document.querySelectorAll("#bottomnav button").forEach(b => b.classList.toggle("on", b.dataset.tab === tab));
  if (tab === "home") renderHome();
  else if (tab === "search") renderSearch();
  else if (tab === "custom") renderCustom();
  else if (tab === "gallery") renderGallery();
  else if (tab === "mine") renderMine();
  else if (tab === "profile") renderProfile();
  window.scrollTo(0, 0);
}
document.querySelectorAll("#bottomnav button").forEach(b =>
  b.addEventListener("click", () => go(b.dataset.tab)));

async function loadUser() {
  if (!token) return;
  try {
    const [bal, me] = await Promise.all([api("/coins/balance"), api("/auth/me")]);
    state.balance = bal; state.me = me;
  } catch (e) {
    if (e.status === 401) { token = ""; localStorage.removeItem("chehre_token"); state.balance = null; state.me = null; }
  }
}
let recheckRunning = false;
async function recheckPendingPurchase(retries = 5) {
  const pid = localStorage.getItem("chehre_pending_purchase");
  if (!pid || !token || recheckRunning) return;
  recheckRunning = true;
  try {
    for (let i = 0; i < retries; i++) {
      let r;
      try {
        r = await api(`/coins/purchases/${pid}/zibal/recheck`, { method: "POST" });
      } catch (e) {
        if (e.status === 404 || e.status === 400) {
          localStorage.removeItem("chehre_pending_purchase");
          return;
        }
        /* 502/503: درگاه در دسترس نیست؛ بعداً دوباره بررسی می‌شود. */
        if (i < retries - 1) await new Promise(res => setTimeout(res, 4000));
        continue;
      }
      /* بک‌اند وضعیت موفق را verified/consumed برمی‌گرداند، نه paid. */
      if (r.status === "verified" || r.status === "consumed" || r.already_credited) {
        localStorage.removeItem("chehre_pending_purchase");
        await loadUser();
        toast("پرداخت موفق بود؛ سکه‌ها اضافه شدند 🎉", 5000);
        if (state.tab === "profile") renderProfile();
        return;
      }
      if (r.status === "failed") {
        localStorage.removeItem("chehre_pending_purchase");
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
async function init() {
  view.innerHTML = `<div class="loading" style="padding-top:90px"><div class="spin"></div>در حال آوردن چهره‌ساز…</div>`;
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
