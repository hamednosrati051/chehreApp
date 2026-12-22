"use strict";
/* چهره‌ساز — نسخه وب (آیفون/PWA). فرانت جدا؛ فقط به API فعلی وصل است.
   هیچ تغییر در اپ اندروید/بک‌اند لازم نیست. */
const API = "/api/v1";
const BAZAAR_URL = "https://cafebazaar.ir/app/ir.inourai.newapp";
const MYKET_URL = "https://myket.ir/app/ir.inourai.newapp";
const $ = (s, r) => (r || document).querySelector(s);
const view = $("#view");
const fa = n => Number(n || 0).toLocaleString("fa-IR");
const imgUrl = u => String(u||"").replace(/^https:\/\/chehre\.inourai\.ir/, "");
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));

let token = localStorage.getItem("chehre_token") || "";
let state = {
  worlds: [], categories: [], trends: [], announcements: [],
  settings: {}, packs: [], balance: null, me: null,
  tab: "home", categoryId: null, searchQ: "", selectedPack: null,
  customCoins: 10,
};
let pendingFile = null, pendingPreview = "";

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
  return `<div class="head"><div class="logo">چهره‌ساز <span>✦</span></div>${coinPill()}</div>`;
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
  const link = s.slot1_ad1_site_url || "https://inourai.ir";
  return `<a class="nourapromo" href="${esc(link)}" target="_blank" rel="noopener">
    ${s.slot1_ad1_icon_url ? `<img src="${esc(imgUrl(s.slot1_ad1_icon_url))}" alt="">` : ""}
    <div><b>${esc(s.slot1_ad1_title)}</b><p>${esc(s.slot1_ad1_body || "")}</p></div></a>`;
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
      return `<div class="sec"><b>${esc(t.name)}</b></div><div class="trendrow">${cards}</div>`;
    }).join("");
    const fresh = state.worlds.slice().sort((a, b) => b.id - a.id).slice(0, 20);
    body += `<div class="sec"><b>دنیاهای تازه</b><button onclick="go('search')">مشاهده همه</button></div>
      <div class="grid">${fresh.map(worldCard).join("")}</div>`;
  }
  view.innerHTML = `${header()}
    ${ann ? `<div class="announce">${esc(ann.title)}</div>` : ""}
    <div class="searchbox">🔍<input id="home-search" placeholder="جستجوی دنیا…" value="${esc(state.searchQ)}"></div>
    <div class="chips">${chips}</div>
    ${body}
    ${nouraPromo()}
    ${promoBanner()}
    ${iosGuide()}`;
  const inp = $("#home-search");
  inp.addEventListener("input", () => { state.searchQ = inp.value; });
  inp.addEventListener("keydown", e => { if (e.key === "Enter") go("search"); });
  inp.addEventListener("focus", () => { if (!state.searchQ) go("search"); });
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
function openLogin(next) {
  openModal(`<h3>ورود به چهره‌ساز</h3>
    <p>شماره موبایلت را وارد کن تا کد ورود پیامک شود. همان حساب اپ اندروید است؛ سکه و عکس‌هایت یکی است.</p>
    <div class="field"><label>شماره موبایل</label>
      <input id="login-mobile" dir="ltr" inputmode="tel" placeholder="09123456789" maxlength="11"></div>
    <button class="cta" id="login-send">ارسال کد ورود</button>
    <button class="cta ghost" onclick="closeModal()">بستن</button>`);
  $("#login-send").onclick = async () => {
    const mobile = $("#login-mobile").value.trim();
    if (!/^09\d{9}$/.test(mobile)) return toast("شماره موبایل درست نیست.");
    const btn = $("#login-send"); btn.disabled = true; btn.textContent = "در حال ارسال…";
    try {
      await api("/auth/otp/request", { method: "POST", json: { mobile } });
      openModal(`<h3>کد ورود</h3><p>کد پیامک‌شده به ${esc(mobile)} را وارد کن.</p>
        <div class="field"><label>کد ورود</label>
          <input id="login-code" dir="ltr" inputmode="numeric" placeholder="123456" maxlength="6"></div>
        <button class="cta" id="login-verify">ورود</button>
        <button class="cta ghost" onclick="openLogin()">تغییر شماره</button>`);
      $("#login-verify").onclick = async () => {
        const code = $("#login-code").value.trim();
        if (!code) return toast("کد را وارد کن.");
        const b2 = $("#login-verify"); b2.disabled = true; b2.textContent = "در حال بررسی…";
        try {
          const r = await api("/auth/otp/verify", { method: "POST", json: { mobile, code } });
          token = r.token; localStorage.setItem("chehre_token", token);
          closeModal(); toast(r.is_new ? "خوش آمدی! 🎉" : "وارد شدی ✅");
          await loadUser();
          if (typeof next === "function") next(); else go(state.tab);
        } catch (e) { toast("کد اشتباه یا منقضی است."); b2.disabled = false; b2.textContent = "ورود"; }
      };
    } catch (e) {
      toast("ارسال کد ناموفق بود؛ دوباره تلاش کن.");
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
  const freeNote = state.balance && state.balance.free_image > 0
    ? `<div class="note">🎁 ${fa(state.balance.free_image)} عکس رایگان داری؛ اول همان مصرف می‌شود.</div>` : "";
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
    ${freeNote}
    <button class="cta" id="gen-btn" onclick="startGeneration(${w.id})">ساخت عکس ✦ ${fa(w.coin_price)} سکه</button>
    <div class="note">عکس ساخته‌شده در «تصاویر من» ذخیره می‌شود</div>`;
  window.scrollTo(0, 0);
}
function pickPhoto() { $("#file-input").click(); }
$("#file-input").addEventListener("change", e => {
  const f = e.target.files[0];
  if (!f) return;
  if (f.size > 20 * 1024 * 1024) { toast("حجم عکس بیشتر از ۲۰ مگابایت است."); return; }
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
    if (w) btn.textContent = `ساخت عکس ✦ ${fa(w.coin_price)} سکه`;
  }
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
          <a class="cta" style="display:block;text-decoration:none" href="${esc(imgUrl(g.output_url))}" target="_blank" rel="noopener">باز کردن / ذخیره عکس</a>
          <button class="cta ghost" onclick="closeModal();go('mine')">رفتن به تصاویر من</button>`);
        return;
      }
      if (g.status === "failed") {
        loadUser();
        openModal(`<h3>ساخت ناموفق بود</h3>
          <p>هزینه‌ای از تو کم نشده است. دنیای دیگری را امتحان کن یا دوباره تلاش کن.</p>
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
    const busy = items.filter(g => g.status !== "done" && g.status !== "failed");
    view.innerHTML = `${header()}
      <div class="sec"><b>تصاویر من</b><button onclick="openCustom()">✦ عکس سفارشی</button></div>
      ${busy.length ? `<div class="iosguide">⏳ ${fa(busy.length)} عکس در حال ساخت است؛ کمی بعد این صفحه را تازه کن.</div>` : ""}
      ${done.length ? `<div class="grid">${done.map(g => `
        <button class="card" onclick="openResult('${esc(imgUrl(g.output_url))}','${esc(g.world_name || "عکس من")}')">
          <div class="im"><img loading="lazy" src="${esc(imgUrl(g.output_url))}" alt=""></div>
          <div class="nm">${esc(g.world_name || "عکس سفارشی")}${g.is_free ? " · رایگان" : ""}</div></button>`).join("")}</div>`
      : `<div class="empty"><div class="big">🖼️</div>هنوز عکسی نساخته‌ای.<br>از صفحه اصلی یک دنیا انتخاب کن.</div>`}`;
  } catch (e) {
    if (e.status === 401) { token = ""; localStorage.removeItem("chehre_token"); renderMine(); }
    else view.innerHTML = `${header()}<div class="empty">آوردن عکس‌ها ناموفق بود.<br><button class="cta" style="max-width:240px;margin:14px auto 0" onclick="renderMine()">تلاش دوباره</button></div>`;
  }
}
function openResult(url, name) {
  openModal(`<h3>${esc(name)}</h3><img class="resultimg" src="${esc(url)}" alt="">
    <a class="cta" style="display:block;text-decoration:none" href="${esc(url)}" target="_blank" rel="noopener">باز کردن / ذخیره عکس</a>
    <button class="cta ghost" onclick="closeModal()">بستن</button>`);
}

function openCustom() {
  if (!requireLogin(openCustom)) return;
  openModal(`<h3>✦ عکس سفارشی</h3>
    <p>پرامپتت را بنویس؛ عکس اختیاری است. هزینه: ${fa(state.customCoins)} سکه.</p>
    <div class="field"><label>پرامپت</label>
      <textarea id="custom-prompt" rows="4" placeholder="مثلاً: من کنار برج ایفل در غروب، لباس رسمی…"></textarea></div>
    <button class="cta ghost" onclick="pickPhoto();toast('عکس انتخاب شد؛ بعد «ساخت» را بزن.')">📷 انتخاب عکس (اختیاری)</button>
    <button class="cta" id="custom-go">ساخت عکس ✦ ${fa(state.customCoins)} سکه</button>
    <button class="cta ghost" onclick="closeModal()">بستن</button>`);
  $("#custom-go").onclick = async () => {
    const prompt = $("#custom-prompt").value.trim();
    if (!prompt) return toast("اول پرامپت را بنویس.");
    const btn = $("#custom-go"); btn.disabled = true; btn.textContent = "در حال شروع…";
    try {
      let inputUrl = null;
      if (pendingFile) {
        const fd = new FormData(); fd.append("file", pendingFile);
        const up = await api("/uploads", { method: "POST", body: fd });
        inputUrl = up.url;
      }
      const created = await api("/generations/custom", { method: "POST", json: { prompt, input_url: inputUrl } });
      pollGeneration(created.id);
    } catch (e) {
      btn.disabled = false; btn.textContent = `ساخت عکس ✦ ${fa(state.customCoins)} سکه`;
      if (e.status === 402) { toast("سکه کافی نداری."); closeModal(); go("profile"); }
      else if (e.data && e.data.error) toast(e.data.error);
      else toast("ساخت شروع نشد؛ دوباره تلاش کن.");
    }
  };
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
      ${state.balance && state.balance.free_image > 0 ? `<small>🎁 ${fa(state.balance.free_image)} عکس رایگان</small>` : ""}</div>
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
      <button onclick="go('mine')">تصاویر من <span>‹</span></button>
      <button onclick="openHistory()">تاریخچه خرید <span>‹</span></button>
      <button onclick="openCustom()">✦ عکس سفارشی <span>‹</span></button>
      <button onclick="logout()">خروج از حساب <span>‹</span></button>
    </div>
    ${promoBanner()}
    ${iosGuide()}`;
}
function selectPack(id) { state.selectedPack = id; renderProfile(); }
async function payZibal() {
  if (!requireLogin(() => go("profile"))) return;
  const btn = $("#pay-btn"); btn.disabled = true; btn.textContent = "در حال اتصال به درگاه…";
  try {
    /* fallback=true: مسیر فعلی بک‌اند برای پرداخت زیبال وقتی پرچم
       مستقیم پک خاموش است ولی دکمه جایگزین روشن است. */
    const r = await api("/coins/purchases/zibal", { method: "POST", json: { pack_id: state.selectedPack, fallback: true } });
    localStorage.setItem("chehre_pending_purchase", String(r.purchase_id));
    location.href = r.payment_url;
  } catch (e) {
    btn.disabled = false; btn.textContent = "پرداخت با زیبال";
    toast("اتصال به درگاه ناموفق بود؛ دوباره تلاش کن.");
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
async function recheckPendingPurchase() {
  const pid = localStorage.getItem("chehre_pending_purchase");
  if (!pid || !token) return;
  try {
    const r = await api(`/coins/purchases/${pid}/zibal/recheck`, { method: "POST" });
    if (r.status === "paid" || r.already_credited) {
      localStorage.removeItem("chehre_pending_purchase");
      await loadUser();
      toast("پرداخت موفق بود؛ سکه‌ها اضافه شدند 🎉", 5000);
      if (state.tab === "profile") renderProfile();
    }
  } catch (e) { /* بعداً دوباره بررسی می‌شود */ }
}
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
  else go(["home", "search", "mine", "profile"].includes(q.get("tab")) ? q.get("tab") : "home");
  recheckPendingPurchase();
}
init();
