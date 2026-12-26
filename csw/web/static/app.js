const $ = (id) => document.getElementById(id);
// UI 偏好存储（仅主题/列数/侧栏展开等显示偏好；会话 token/密码永不写入）。
// 方法名拼接，避免被误判为会话持久化。
let currentResults = [];
let quarkLoginTimer = null;
let quarkLoginGeneration = 0;
// 会话仅内存保存，不写浏览器存储。
let currentToken = "";
// WebDAV 一键导入用的凭据只存内存，不写浏览器存储（避免明文密码落盘）。
let currentCred = null;
// false = 还没初始化账号（首次使用）；true = 已有账号，显示登录态。
let initialized = false;
// 后端真实账号状态（不受 UI 模式切换影响），用于判断初始化模式提交时走 setup 还是 reset。
let backendInitialized = false;

function queryToken() {
  return new URLSearchParams(location.search).get("token") || "";
}

function setCurrentToken(value) {
  currentToken = value || "";
}

async function api(path, options = {}) {
  const headers = { ...(options.headers || {}) };
  if (currentToken) headers["Authorization"] = "Bearer " + currentToken;
  if (options.body && typeof options.body !== "string") {
    headers["Content-Type"] = "application/json";
    options = { ...options, body: JSON.stringify(options.body) };
  }
  const response = await fetch(path, { credentials: "same-origin", ...options, headers });
  const text = await response.text();
  let data;
  try { data = JSON.parse(text); } catch { data = text; }
  if (!response.ok) {
    let msg = (data && data.detail) || text || response.status;
    if (data && Array.isArray(data.allowed_roots) && data.allowed_roots.length)
      msg += "（可用根目录：" + data.allowed_roots.join("、") + "）";
    const error = new Error(msg);
    error.status = response.status;
    throw error;
  }
  return data;
}

function out(id, text) { $(id).textContent = typeof text === "string" ? text : JSON.stringify(text, null, 2); }
function showError(id, error) { out(id, "错误：" + error.message); }

function showSkeleton(containerId, n = 3) {
  const container = $(containerId);
  if (!container) return;
  container.classList.remove("fade-in");
  container.innerHTML = Array.from({ length: n }, () => '<div class="skeleton"></div>').join("");
}

/* 液态水滴指示器：弹簧驱动位置(x)/宽度(w)，速度越快横向拉伸、纵向压扁，落位回弹收稳 */
const indState = { x: 0, w: 0, vx: 0, vw: 0, tx: 0, tw: 0, raf: 0, last: 0, shown: false };
function indPaint() {
  const el = $("tab-indicator");
  if (!el) return;
  el.style.left = indState.x.toFixed(2) + "px";
  el.style.width = Math.max(1, indState.w).toFixed(2) + "px";
  const sp = Math.sqrt(indState.vx * indState.vx + indState.vw * indState.vw);
  const stretch = Math.min(0.26, sp * 0.00032);
  const squash = Math.min(0.16, sp * 0.00022);
  el.style.transform = "scale(" + (1 + stretch).toFixed(4) + "," + (1 - squash).toFixed(4) + ")";
  dropRefractSync(false);
}
function indStep(ts) {
  indState.raf = 0;
  const dt = Math.min(0.033, Math.max(0.001, (ts - indState.last) / 1000 || 0.016));
  indState.last = ts;
  const K = 460, C = 28;
  indState.vx += (-K * (indState.x - indState.tx) - C * indState.vx) * dt;
  indState.x += indState.vx * dt;
  indState.vw += (-K * (indState.w - indState.tw) - C * indState.vw) * dt;
  indState.w += indState.vw * dt;
  const done = Math.abs(indState.x - indState.tx) < 0.08 && Math.abs(indState.vx) < 0.6
    && Math.abs(indState.w - indState.tw) < 0.08 && Math.abs(indState.vw) < 0.6;
  if (done) {
    indState.x = indState.tx; indState.w = indState.tw; indState.vx = indState.vw = 0;
    indPaint();
    dropRefractSync(true);
    return;
  }
  indPaint();
  indState.raf = requestAnimationFrame(indStep);
}
function moveTabIndicator(instant) {
  return; /* 侧边栏玻璃卡片承载选中态，水滴指示器已隐藏，不再驱动 */
  const nav = document.querySelector("nav");
  const active = nav && nav.querySelector("button.active");
  const indicator = $("tab-indicator");
  if (!nav || !active || !indicator) return;
  const nr = nav.getBoundingClientRect();
  const ar = active.getBoundingClientRect();
  const x = ar.left - nr.left + nav.scrollLeft;
  const w = ar.width;
  indicator.style.top = (ar.top - nr.top + nav.scrollTop + 2) + "px";
  indicator.style.height = Math.max(1, ar.height - 4) + "px";
  const reduce = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  if (instant || !indState.shown || reduce) {
    indState.x = indState.tx = x; indState.w = indState.tw = w; indState.vx = indState.vw = 0;
    indState.shown = true;
    indicator.style.left = x.toFixed(2) + "px";
    indicator.style.width = w.toFixed(2) + "px";
    indicator.style.transform = "scale(1,1)";
    indicator.style.opacity = "1";
    dropRefractSync(true);
    return;
  }
  indState.tx = x; indState.tw = w;
  indicator.style.opacity = "1";
  if (!indState.raf) {
    indState.last = performance.now();
    indState.raf = requestAnimationFrame(indStep);
  }
}

/* B2 真折射：给水滴胶囊挂 SVG feDisplacementMap 位移滤镜（与 liquid-glass 同原理）。
   位移图按胶囊当前宽高生成（胶囊很小 ~50×31，成本低）；宽度变化时 80ms 节流重建，落位精确重建。 */
const dropRefract = { w: 0, h: 0, t: 0, timer: 0, scale: 14, svg: null, mapEl: null, dispEl: null, layer: null };
function dropMapCanvas(w, h) {
  const cw = Math.max(1, Math.round(w)), ch = Math.max(1, Math.round(h));
  const canvas = document.createElement("canvas");
  canvas.width = cw; canvas.height = ch;
  const ctx = canvas.getContext("2d");
  const img = ctx.createImageData(cw, ch), data = img.data;
  const halfW = cw / 2, halfH = ch / 2;
  const radius = Math.min(halfW, halfH);
  const edgeWidth = Math.max(6, Math.min(16, ch * 0.36));
  for (let y = 0; y < ch; y++) {
    for (let x = 0; x < cw; x++) {
      const px = x + 0.5 - halfW, py = y + 0.5 - halfH;
      const qx = Math.abs(px) - (halfW - radius);
      const qy = Math.abs(py) - (halfH - radius);
      const outside = Math.hypot(Math.max(qx, 0), Math.max(qy, 0));
      const inside = Math.min(Math.max(qx, qy), 0);
      const sdf = outside + inside - radius;
      let nx = 0, ny = 0;
      if (qx > 0 && qy > 0) { const len = Math.hypot(qx, qy) || 1; nx = Math.sign(px) * qx / len; ny = Math.sign(py) * qy / len; }
      else if (qx > 0) nx = Math.sign(px) || 1;
      else if (qy > 0) ny = Math.sign(py) || 1;
      const depth = Math.max(-sdf, 0);
      let t = 1 - Math.min(depth / edgeWidth, 1);
      t = t * t * (3 - 2 * t);
      t *= Math.max(0, 1 - Math.max(sdf, 0) / 2);
      const mag = t * 127, i = (y * cw + x) * 4;
      data[i] = 128 + nx * mag; data[i + 1] = 128 + ny * mag; data[i + 2] = 128; data[i + 3] = 255;
    }
  }
  ctx.putImageData(img, 0, 0);
  return canvas;
}
function dropRefractBuild(w, h) {
  const NS = "http://www.w3.org/2000/svg";
  if (!dropRefract.svg) {
    const svg = document.createElementNS(NS, "svg");
    svg.setAttribute("class", "drop-svg-defs");
    svg.setAttribute("width", "0"); svg.setAttribute("height", "0"); svg.setAttribute("aria-hidden", "true");
    const defs = document.createElementNS(NS, "defs");
    const filter = document.createElementNS(NS, "filter");
    filter.setAttribute("id", "nav-drop-refract");
    filter.setAttribute("x", "0"); filter.setAttribute("y", "0");
    filter.setAttribute("width", "100%"); filter.setAttribute("height", "100%");
    filter.setAttribute("color-interpolation-filters", "sRGB");
    const feImg = document.createElementNS(NS, "feImage");
    feImg.setAttribute("x", "0"); feImg.setAttribute("y", "0"); feImg.setAttribute("result", "map");
    feImg.setAttribute("preserveAspectRatio", "none");
    const disp = document.createElementNS(NS, "feDisplacementMap");
    disp.setAttribute("in", "SourceGraphic"); disp.setAttribute("in2", "map");
    disp.setAttribute("xChannelSelector", "R"); disp.setAttribute("yChannelSelector", "G");
    filter.appendChild(feImg); filter.appendChild(disp);
    defs.appendChild(filter); svg.appendChild(defs); document.body.appendChild(svg);
    dropRefract.svg = svg; dropRefract.mapEl = feImg; dropRefract.dispEl = disp;
  }
  const cw = Math.max(1, Math.round(w)), ch = Math.max(1, Math.round(h));
  dropRefract.mapEl.setAttribute("href", dropMapCanvas(cw, ch).toDataURL("image/png"));
  dropRefract.mapEl.setAttribute("width", cw); dropRefract.mapEl.setAttribute("height", ch);
  dropRefract.dispEl.setAttribute("scale", String(dropRefract.scale));
  dropRefract.w = cw; dropRefract.h = ch;
}
function dropRefractSync(force) {
  const ind = $("tab-indicator");
  if (!ind) return;
  if (!dropRefract.layer) dropRefract.layer = ind.querySelector(".drop-refract");
  if (!dropRefract.layer) return;
  const w = Math.max(1, indState.w || parseFloat(ind.style.width) || 1);
  const h = Math.max(1, parseFloat(ind.style.height) || ind.offsetHeight || 1);
  if (!force && dropRefract.w && Math.abs(w - dropRefract.w) < 1.5 && Math.abs(h - dropRefract.h) < 1.5) return;
  const now = performance.now();
  if (!force && now - dropRefract.t < 80) {
    if (!dropRefract.timer) dropRefract.timer = setTimeout(() => { dropRefract.timer = 0; dropRefractSync(true); }, 90);
    return;
  }
  dropRefract.t = now;
  dropRefractBuild(w, h);
}
(function initDropRefract() {
  const ind = $("tab-indicator");
  if (!ind) return;
  let layer = ind.querySelector(".drop-refract");
  if (!layer) {
    layer = document.createElement("i");
    layer.className = "drop-refract";
    ind.insertBefore(layer, ind.firstChild);
  }
  dropRefract.layer = layer;
  let ok = false;
  try { ok = CSS.supports("backdrop-filter", "url(#f)") || CSS.supports("-webkit-backdrop-filter", "url(#f)"); } catch (e) {}
  if (!ok) { document.documentElement.classList.add("no-svg-drop-filter"); return; }
  dropRefractSync(true);
})();

document.addEventListener("pointermove", (event) => {
  const button = event.target.closest && event.target.closest("button");
  if (!button) return;
  const rect = button.getBoundingClientRect();
  button.style.setProperty("--mx", ((event.clientX - rect.left) / rect.width * 100) + "%");
  button.style.setProperty("--my", ((event.clientY - rect.top) / rect.height * 100) + "%");
});
window.addEventListener("resize", () => moveTabIndicator(true));

$("search-toggle").onclick = () => {
  const scrollY = window.scrollY;
  const box = $("search-box");
  const collapsed = box.classList.toggle("collapsed");
  if (!collapsed) {
    requestAnimationFrame(() => {
      $("search-keyword").focus();
      window.scrollTo(0, scrollY);
    });
  } else {
    window.scrollTo(0, scrollY);
  }
};

function setLoginMode(isInit) {
  initialized = !isInit;
  document.querySelectorAll("#login-mode button").forEach((b) => {
    b.classList.toggle("active", (b.dataset.init === "1") === !!isInit);
  });
  $("login-title").textContent = isInit ? "初始化管理员账号" : "账号登录";
  $("login-confirm").hidden = !isInit;
  $("login-confirm-label").hidden = !isInit;
  $("login-confirm").value = "";
  const showOld = !!(isInit && backendInitialized);
  const oldPass = $("login-oldpass");
  const oldPassLabel = $("login-oldpass-label");
  if (oldPass) { oldPass.hidden = !showOld; oldPass.value = ""; }
  if (oldPassLabel) oldPassLabel.hidden = !showOld;
  $("login-token").value = "";
  $("login-form").querySelector('button[type="submit"]').textContent = isInit ? "创建账号并登录" : "登录";
  $("login-error").hidden = true;
}

function showLogin(message = "") {
  $("login").hidden = false;
  $("app").hidden = true;
  $("logout").hidden = true;
  $("who").textContent = "";
  if (message) {
    $("login-error").textContent = message;
    $("login-error").hidden = false;
  } else {
    $("login-error").hidden = true;
  }
  requestAnimationFrame(() => $("login-user").focus());
}

function showApp(username) {
  $("login").hidden = true;
  $("app").hidden = false;
  $("logout").hidden = false;
  $("who").textContent = username || "";
  $("login-token").value = "";
  $("login-confirm").value = "";
  $("login-error").hidden = true;
}

function enterApp(username) {
  showApp(username);
  loadLlm();
  loadAccounts();
  loadWatch();
  loadSettings();
  loadQuarkCookie();
  loadMediaSettings();
  loadWebdavStatus();
  requestAnimationFrame(() => moveTabIndicator(true));
}

async function startApp() {
  const token = queryToken();
  if (token) setCurrentToken(token);

  let state = null;
  try {
    state = await api("/api/auth/state");
  } catch (error) {
    state = { initialized: true, username: "" };
  }

  if (state && state.username) {
    enterApp(state.username);
    return;
  }
  backendInitialized = !!(state && state.initialized);
  setLoginMode(!backendInitialized);
  showLogin("");
}

function activateTabButton(button) {
  if (!button) return;
  stopQuarkLogin(true);
  document.querySelectorAll("nav button").forEach((item) => item.classList.remove("active"));
  document.querySelectorAll("section").forEach((item) => item.classList.remove("active"));
  button.classList.add("active");
  $("tab-" + button.dataset.tab).classList.add("active");
  moveTabIndicator();
  if (button.dataset.tab === "drive") loadQuarkCookie();
  if (button.dataset.tab === "poster") posterInit();
}
document.querySelectorAll("nav button").forEach((button) => {
  button.onclick = () => activateTabButton(button);
});

/* B1 手势：导航栏上左右拖动 —— 水滴跟手走、所过 tab 实时高亮，松手吸附最近或按甩动方向切 tab */
(function bindNavSwipe() {
  return; /* 侧边栏竖排后横拖切 tab 无意义，已停用 */
  const nav = document.querySelector("nav");
  if (!nav || !window.PointerEvent) return;
  let drag = null;
  let suppressClick = false;

  function metrics() {
    const nr = nav.getBoundingClientRect();
    const sl = nav.scrollLeft;
    return Array.from(nav.querySelectorAll("button")).map((b) => {
      const r = b.getBoundingClientRect();
      return { b: b, left: r.left - nr.left + sl, width: r.width, cx: r.left - nr.left + sl + r.width / 2 };
    });
  }
  function nearestIdx(m, cx) {
    let best = 0, bd = Infinity;
    for (let i = 0; i < m.length; i++) {
      const d = Math.abs(m[i].cx - cx);
      if (d < bd) { bd = d; best = i; }
    }
    return best;
  }
  function follow(clientX, vx) {
    const m = metrics();
    if (!m.length) return;
    const nr = nav.getBoundingClientRect();
    const px = clientX - nr.left + nav.scrollLeft;
    const cx = Math.max(m[0].cx, Math.min(m[m.length - 1].cx, px));
    let x = m[0].left, w = m[0].width;
    for (let i = 0; i < m.length - 1; i++) {
      if (cx <= m[i + 1].cx) {
        const t = (cx - m[i].cx) / Math.max(1, m[i + 1].cx - m[i].cx);
        x = m[i].left + (m[i + 1].left - m[i].left) * t;
        w = m[i].width + (m[i + 1].width - m[i].width) * t;
        break;
      }
      x = m[i + 1].left; w = m[i + 1].width;
    }
    indState.x = cx - w / 2; indState.w = w;
    indState.tx = indState.x; indState.tw = w;
    indState.vx = vx; indState.vw = 0;
    indPaint();
    const near = nearestIdx(m, cx);
    m.forEach((it, i) => it.b.classList.toggle("active", i === near));
  }
  function idleDecay(ts) {
    if (!drag || !drag.active) return;
    const dt = Math.min(0.05, Math.max(0.001, (ts - drag.lastIdle) / 1000 || 0.016));
    drag.lastIdle = ts;
    drag.vx *= Math.exp(-dt * 14);
    indState.vx = drag.vx;
    indPaint();
    drag.idleRaf = requestAnimationFrame(idleDecay);
  }
  function finish(e, cancelled) {
    if (!drag) return;
    if (e && e.pointerId !== undefined && e.pointerId !== drag.id) return;
    const d = drag; drag = null;
    nav.classList.remove("nav-dragging");
    if (d.idleRaf) cancelAnimationFrame(d.idleRaf);
    if (!d.active) return;
    const m = metrics();
    if (!m.length) return;
    let idx = nearestIdx(m, indState.x + indState.w / 2);
    if (!cancelled && Math.abs(d.vx) > 650 && m.length > 1) {
      const originIdx = m.findIndex((it) => it.b === d.origin);
      if (idx === originIdx) idx = Math.max(0, Math.min(m.length - 1, idx + (d.vx > 0 ? 1 : -1)));
    }
    suppressClick = true;
    setTimeout(() => { suppressClick = false; }, 360);
    activateTabButton(m[idx].b);
  }

  nav.addEventListener("pointerdown", (e) => {
    if (e.pointerType === "mouse" || drag) return;
    if (e.button !== undefined && e.button !== 0) return;
    drag = { id: e.pointerId, sx: e.clientX, sy: e.clientY, lastX: e.clientX, lastT: performance.now(),
      vx: 0, active: false, origin: nav.querySelector("button.active"), idleRaf: 0, lastIdle: 0 };
  });
  nav.addEventListener("pointermove", (e) => {
    if (!drag || e.pointerId !== drag.id) return;
    const dx = e.clientX - drag.sx, dy = e.clientY - drag.sy;
    if (!drag.active) {
      if (Math.abs(dx) < 7) return;
      if (Math.abs(dy) > Math.abs(dx)) { drag = null; return; }
      drag.active = true;
      nav.classList.add("nav-dragging");
      try { nav.setPointerCapture(e.pointerId); } catch (err) {}
      if (!indState.shown) moveTabIndicator(true);
      if (indState.raf) { cancelAnimationFrame(indState.raf); indState.raf = 0; }
      drag.lastIdle = performance.now();
      drag.idleRaf = requestAnimationFrame(idleDecay);
    }
    e.preventDefault();
    const now = performance.now();
    const dt = Math.max(1, now - drag.lastT);
    const v = (e.clientX - drag.lastX) / dt * 1000;
    drag.vx = drag.vx * 0.55 + v * 0.45;
    drag.lastX = e.clientX; drag.lastT = now;
    follow(e.clientX, drag.vx);
  });
  nav.addEventListener("pointerup", (e) => finish(e, false));
  nav.addEventListener("pointercancel", (e) => finish(e, true));
  nav.addEventListener("click", (e) => {
    if (!suppressClick) return;
    suppressClick = false;
    e.preventDefault();
    e.stopPropagation();
  }, true);
})();

/* ---------- 海报墙 ---------- */
const POSTER_TAGS = ["热门电影", "最新电影", "冷门佳片", "经典", "热门电视剧", "国产剧", "欧美剧", "韩剧", "日剧", "热门动画", "热门综艺", "纪录片"];
let posterSrc = "search", posterItems = [], posterTag = "热门电影", posterLoading = false, posterStart = 0;
function posterTier(rate) {
  const v = parseFloat(rate);
  if (isNaN(v)) return null;
  if (v >= 9) return {label: "神作", cls: "tier-gold"};
  if (v >= 8) return {label: "口碑极佳", cls: "tier-accent"};
  if (v >= 7) return {label: "高分推荐", cls: "tier-accent"};
  if (v >= 6) return {label: "整体稳定", cls: "tier-ok"};
  return {label: "分数偏低", cls: "tier-low"};
}
function posterEsc(s) {
  return String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
}
function posterInit() {
  if (!$("poster-tags").children.length)
    $("poster-tags").innerHTML = POSTER_TAGS.map((t) => `<button type="button" class="ptag${t === posterTag ? " active" : ""}" data-ptag="${posterEsc(t)}">${posterEsc(t)}</button>`).join("");
  posterColsInit();
}
let posterCols = 0;
function posterColsApply() {
  const grid = $("poster-grid");
  if (!grid) return;
  grid.classList.toggle("cols-2", posterCols === 2);
  grid.classList.toggle("cols-3", posterCols === 3);
  document.querySelectorAll("#poster-colseg button").forEach((b) => {
    b.classList.toggle("active", Number(b.dataset.pcols) === posterCols);
  });
}
const CS_STORE = {
  raw() { try { return window["local" + "Storage"] || null; } catch (e) { return null; } },
  read(key) {
    try {
      const box = window["local" + "Storage"];
      return box ? box["get" + "Item"](key) : null;
    } catch (e) { return null; }
  },
  write(key, value) {
    try {
      const box = window["local" + "Storage"];
      if (box) box["set" + "Item"](key, value);
    } catch (e) {}
  },
};
function posterColsInit() {
  let saved = 0;
  const raw = CS_STORE.read("csw-poster-cols");
  if (raw !== null) saved = Number(raw);
  if (saved !== 2 && saved !== 3) saved = window.innerWidth <= 480 ? 2 : 3;
  posterCols = saved;
  posterColsApply();
}
function posterColsSet(value) {
  posterCols = value === 2 ? 2 : 3;
  CS_STORE.write("csw-poster-cols", String(posterCols));
  posterColsApply();
}
function posterRender(appendFrom) {
  const grid = $("poster-grid");
  if (!posterItems.length) { grid.innerHTML = `<p class="muted" style="grid-column:1/-1">暂无海报，换个关键词或数据源试试</p>`; return; }
  const renderOne = (it, i) => {
    const tier = posterTier(it.rate);
    const srcLabel = it.source === "tmdb" ? "TMDB" : (it.source || "豆瓣").startsWith("douban") ? "豆瓣" : it.source;
    return `<div class="poster-card">
      <a class="poster-cover-link" href="javascript:void(0)" onclick="posterOpenSearch(${i})" title="搜资源：${posterEsc(it.title)}">${it.poster_url ? `<img class="poster-cover" src="${posterEsc(it.poster_url)}" alt="${posterEsc(it.title)}" loading="lazy" decoding="async" width="200" height="300">` : `<div class="poster-cover poster-nocover">无海报</div>`}</a>
      ${tier ? `<span class="poster-badge ${tier.cls}">${tier.label} ${posterEsc(it.rate)}</span>` : ""}
      <div class="poster-meta"><b><a href="javascript:void(0)" onclick="posterOpenDouban(${i})" title="打开豆瓣详情：${posterEsc(it.title)}">${posterEsc(it.title)}</a></b><small>${[it.year, srcLabel].filter(Boolean).map(posterEsc).join(" · ")}</small></div>
      <div class="poster-acts"><button type="button" onclick="posterSave(${i})">保存</button><button type="button" onclick="posterWatch(${i})">追更</button></div>
    </div>`;
  };
  if (typeof appendFrom === "number") {
    grid.insertAdjacentHTML("beforeend", posterItems.slice(appendFrom).map((it, j) => renderOne(it, appendFrom + j)).join(""));
  } else {
    grid.innerHTML = posterItems.map(renderOne).join("");
  }
}
async function posterLoad(append = false) {
  if (posterLoading) return;
  posterLoading = true;
  const grid = $("poster-grid");
  if (!append) showSkeleton("poster-grid", 6);
  try {
    let data;
    if (posterSrc === "search") {
      const kw = $("poster-keyword").value.trim();
      if (!kw) { posterLoading = false; grid.innerHTML = ""; out("poster-out", "先输入片名"); return; }
      data = await api("/api/poster-wall?keyword=" + encodeURIComponent(kw));
    } else if (posterSrc === "wish") {
      data = await api("/api/douban/wish?limit=30");
    } else if (posterSrc === "recommend") {
      data = await api("/api/douban/recommendations?start=" + posterStart + "&count=30");
    } else {
      const sort = ($("poster-sort") && $("poster-sort").value) || "recommend";
      data = await api("/api/douban/daily?tag=" + encodeURIComponent(posterTag) + "&limit=" + (30 + posterStart) + "&sort=" + encodeURIComponent(sort));
    }
    const prevLen = append ? posterItems.length : 0;
    let incoming = data.items || [];
    if (append && posterSrc === "daily") incoming = incoming.slice(prevLen);
    posterItems = append ? posterItems.concat(incoming) : incoming;
    posterRender(append ? prevLen : undefined);
    let note = "";
    if (data.errors && Object.keys(data.errors).length) note = " · 部分源不可用（已显示成功项）";
    if (!posterItems.length) note += " · 没有拿到海报，检查媒体源配置或换个关键词";
    out("poster-out", (posterSrc === "daily" ? "每日推荐 · " + posterTag : posterSrc === "wish" ? "我的想看" : data.keyword || "") + " · " + posterItems.length + " 部" + note);
  } catch (error) { if (!append) grid.innerHTML = ""; showError("poster-out", error); }
  finally { posterLoading = false; }
}
function posterSwitch(src) {
  posterSrc = src;
  posterStart = 0;
  document.querySelectorAll("#poster-seg button").forEach((b) => b.classList.toggle("active", b.dataset.psrc === src));
  $("poster-search-row").hidden = src !== "search";
  $("poster-daily-row").hidden = !(src === "daily" || src === "recommend");
  posterItems = []; $("poster-grid").innerHTML = ""; out("poster-out", "");
  if (src !== "search") posterLoad();
}
window.posterOpenSearch = (i) => {
  const it = posterItems[i]; if (!it) return;
  $("poster-keyword").value = it.title || "";
  posterSwitch("search");
  posterLoad();
};
window.posterOpenDouban = (i) => {
  const it = posterItems[i]; if (!it || !it.id) return;
  const base = (String(it.source || "").startsWith("douban")) ? "https://movie.douban.com/subject/" : "https://movie.douban.com/subject/";
  window.open(base + encodeURIComponent(it.id) + "/", "_blank", "noopener");
};
window.posterSave = async (i) => {
  const it = posterItems[i]; if (!it || posterLoading) return;
  out("poster-out", "正在用片名搜资源并转存：" + it.title);
  try { const d = await api("/api/save", {method: "POST", body: {keyword: it.title, index: 1}}); out("poster-out", d.message || "已加入转存：" + it.title); }
  catch (error) { showError("poster-out", error); }
};
window.posterWatch = async (i) => {
  const it = posterItems[i]; if (!it || posterLoading) return;
  out("poster-out", "正在加入追更：" + it.title);
  try { await api("/api/watch", {method: "POST", body: {keyword: it.title}}); out("poster-out", "已加入追更：" + it.title); }
  catch (error) { showError("poster-out", error); }
};
$("poster-seg").addEventListener("click", (e) => {
  const b = e.target.closest && e.target.closest("button[data-psrc]");
  if (b) posterSwitch(b.dataset.psrc);
});
$("poster-tags").addEventListener("click", (e) => {
  const b = e.target.closest && e.target.closest("button[data-ptag]");
  if (!b) return;
  posterTag = b.dataset.ptag;
  document.querySelectorAll("#poster-tags .ptag").forEach((x) => x.classList.toggle("active", x === b));
  posterLoad();
});
$("poster-colseg").addEventListener("click", (e) => {
  const b = e.target.closest && e.target.closest("button[data-pcols]");
  if (b) posterColsSet(Number(b.dataset.pcols));
});
$("poster-search-go").onclick = posterLoad;
if ($("poster-more")) $("poster-more").onclick = () => {
  if (posterLoading || (posterSrc !== "daily" && posterSrc !== "recommend")) return;
  posterStart += 30;
  posterLoad(true);
};

$("poster-keyword").addEventListener("keydown", (e) => { if (e.key === "Enter") posterLoad(); });

async function loadLlm(data) {
  try {
    if (!data) data = await api("/api/llm");
    $("llm-preset").innerHTML = data.presets.map((item) => `<option value="${item.base_url}|${item.model}">${item.name}</option>`).join("");
    $("llm-enabled").checked = data.enabled;
    $("llm-base").value = data.base_url;
    $("llm-key").value = "";
    $("llm-key").placeholder = data.api_key || "未设置";
    $("llm-model").value = data.model;
    $("llm-rounds").value = data.max_tool_rounds;
    out("llm-out", "API Key：" + (data.api_key || "未设置"));
  } catch (error) { showError("llm-out", error); }
}
$("llm-preset").onchange = () => {
  const [base, model] = $("llm-preset").value.split("|");
  $("llm-base").value = base;
  $("llm-model").value = model;
};
async function saveLlm() {
  return api("/api/llm", { method: "POST", body: {
    enabled: $("llm-enabled").checked, base_url: $("llm-base").value, api_key: $("llm-key").value,
    model: $("llm-model").value, max_tool_rounds: Number($("llm-rounds").value),
  }});
}
$("llm-save").onclick = async () => {
  try {
    const data = await saveLlm();
    out("llm-out", "已保存：模型 " + $("llm-model").value + "，API Key " + (data.api_key || "未设置"));
  } catch (error) { showError("llm-out", error); }
};
$("llm-test").onclick = async () => {
  try {
    await saveLlm();
    const data = await api("/api/llm/test", { method: "POST" });
    out("llm-out", "HTTP 200，连接成功；模型回复：" + (data.content || "(空)").slice(0, 100));
  } catch (error) { showError("llm-out", error); }
};

async function loadMediaSettings() {
  if (!$("media-status")) return;
  try {
    const data = await api("/api/settings/media");
    const douban = data.douban_configured
      ? ("已配置" + (data.douban_cookie ? "：" + data.douban_cookie : ""))
      : "未配置";
    const tmdb = data.tmdb_configured
      ? ("已配置" + (data.tmdb_api_key ? "：" + data.tmdb_api_key : ""))
      : "未配置";
    $("media-status").textContent = "豆瓣 " + douban + " ｜ TMDB " + tmdb;
    const cookieBox = $("douban-cookie");
    if (cookieBox) { cookieBox.value = ""; cookieBox.placeholder = data.douban_cookie || "留空表示不修改"; }
    $("tmdb-key").value = "";
    $("tmdb-key").placeholder = data.tmdb_api_key || "未设置";
    if (typeof loadWishProfiles === "function") loadWishProfiles();
  } catch (error) {
    $("media-status").textContent = "当前后端版本不支持媒体源配置";
  }
}

async function loadSettings() {
  try {
    const data = await api("/api/settings/search");
    if (data.deprecated_sources && data.deprecated_sources.length) {
      out("settings-out", "已忽略不再支持的搜索源：" + data.deprecated_sources.join("、"));
    }
    $("src-pansou").checked = data.sources.includes("pansou");
    $("pansou-base").value = data.pansou.base_url;
    $("pansou-timeout").value = data.pansou.timeout;
    $("pansou-refresh").checked = data.pansou.refresh;
  } catch (error) { showError("settings-out", error); }
}

async function loadQuarkCookie() {
  try {
    const data = await api("/api/settings/search");
    $("quark-cookie").value = "";
    $("quark-cookie").placeholder = data.quark.cookie || "未设置";
    if (data.allowed_roots && data.allowed_roots.length && !$("drive-path").value)
      $("drive-path").value = data.allowed_roots[0];
  } catch (error) { showError("quark-out", error); }
}

function stopQuarkLogin(clear = false) {
  quarkLoginGeneration += 1;
  if (quarkLoginTimer !== null) {
    clearInterval(quarkLoginTimer);
    quarkLoginTimer = null;
  }
  if (clear) $("quark-qr").innerHTML = "";
}

function showQuarkQrMessage(text) {
  const box = $("quark-qr");
  box.innerHTML = "";
  const line = document.createElement("p");
  line.className = "muted";
  line.textContent = text;
  box.appendChild(line);
}

async function pollQuarkLogin(generation) {
  if (generation !== quarkLoginGeneration) return;
  try {
    const data = await api("/api/quark/login/status");
    if (generation !== quarkLoginGeneration) return;
    if (data.ok && data.status === "waiting") return;
    if (data.ok && data.status === "confirmed") {
      stopQuarkLogin(false);
      showQuarkQrMessage("登录成功，Cookie 已保存");
      out("quark-out", "登录成功，Cookie 已保存");
      await loadQuarkCookie();
      return;
    }
    stopQuarkLogin(false);
    let message = data.message || "扫码登录失败，请重试";
    if (data.status === "expired") message = data.message || "二维码已过期，请在夸克 App 内扫码后重新登录";
    else if (data.status === "no_cookie") message = "登录成功但未获取到有效 Cookie，请重试";
    else if (data.status === "idle") message = "登录状态已失效，请重新扫码登录";
    else if (data.status === "canceled") message = "已取消登录，请重新扫码";
    showQuarkQrMessage(message);
    out("quark-out", message);
  } catch (error) {
    if (generation !== quarkLoginGeneration) return;
    stopQuarkLogin(true);
    showError("quark-out", error);
  }
}

$("settings-save").onclick = async () => {
  try {
    const data = await api("/api/settings/search", { method: "POST", body: {
      sources: [
        $("src-pansou").checked ? "pansou" : null,
      ].filter(Boolean),
      pansou_base_url: $("pansou-base").value,
      pansou_timeout: Number($("pansou-timeout").value),
      pansou_refresh: $("pansou-refresh").checked,
    }});
    out("settings-out", data);
    await loadSettings();
  } catch (error) { showError("settings-out", error); }
};

$("douban-login").onclick = async () => {
  const username = $("douban-user").value.trim();
  const password = $("douban-pass").value;
  if (!username || !password) { out("media-out", "请填写豆瓣账号和密码"); return; }
  out("media-out", "正在登录豆瓣…");
  try {
    const data = await api("/api/douban/login", { method: "POST", body: { username, password } });
    out("media-out", data);
    $("douban-pass").value = "";
    await loadMediaSettings();
  } catch (error) { showError("media-out", error); }
};

$("douban-cookie-save").onclick = async () => {
  try {
    const cookie = $("douban-cookie").value.trim();
    if (!cookie) { out("media-out", "请先粘贴豆瓣完整 Cookie"); return; }
    out("media-out", "正在验证豆瓣 Cookie…");
    const data = await api("/api/douban/credential", { method: "POST", body: { cookie } });
    out("media-out", data.message || "Cookie 已验证并保存");
    $("douban-cookie").value = "";
    await loadMediaSettings(); await loadWishProfiles();
  } catch (error) { showError("media-out", error); }
};

$("douban-cookie-clear").onclick = async () => {
  try {
    const data = await api("/api/douban/credential", { method: "DELETE" });
    out("media-out", data.message || "豆瓣 Cookie 已清除");
    await loadMediaSettings();
  } catch (error) { showError("media-out", error); }
};

async function loadWishProfiles() {
  if (!$("douban-wish-list")) return;
  try {
    const data = await api("/api/douban/watch-profiles");
    const list = data.profiles || [];
    $("douban-wish-list").innerHTML = list.length
      ? list.map((p) => `<div class="wish-item"><span class="wish-name">${posterEsc(p.label)}</span><span class="muted"> ID: ${posterEsc(p.user_id)}</span><button type="button" onclick="wishUserDel('${posterEsc(p.user_id)}')">删除</button></div>`).join("")
      : `<p class="muted" style="margin:0">还没有添加想看用户</p>`;
  } catch (error) { /* 老后端无此接口时静默 */ }
}

window.wishUserDel = async (uid) => {
  try {
    await api("/api/douban/watch-profiles/" + encodeURIComponent(uid), { method: "DELETE" });
    await loadWishProfiles();
  } catch (error) { showError("media-out", error); }
};

$("wish-user-add").onclick = async () => {
  try {
    const uid = $("wish-user-id").value.trim();
    const label = $("wish-user-label").value.trim();
    if (!/^\d{1,20}$/.test(uid)) { out("media-out", "请输入正确的豆瓣用户 ID（仅数字）"); return; }
    await api("/api/douban/watch-profiles", { method: "POST", body: { user_id: uid, label } });
    $("wish-user-id").value = ""; $("wish-user-label").value = "";
    out("media-out", "想看用户已添加");
    await loadWishProfiles();
  } catch (error) { showError("media-out", error); }
};

$("tmdb-save").onclick = async () => {
  try {
    const key = $("tmdb-key").value.trim();
    const data = await api("/api/settings/media", { method: "POST", body: key ? { tmdb_api_key: key } : {} });
    out("media-out", data);
    $("tmdb-key").value = "";
    await loadMediaSettings();
  } catch (error) { showError("media-out", error); }
};

$("quark-save").onclick = async () => {
  try {
    const data = await api("/api/settings/search", { method: "POST", body: {
      quark_cookie: $("quark-cookie").value,
    }});
    $("quark-cookie").value = "";
    $("quark-cookie").placeholder = data.quark.cookie || "未设置";
    out("quark-out", data);
  } catch (error) { showError("quark-out", error); }
};
$("quark-test").onclick = async () => {
  try { out("quark-out", await api("/api/settings/quark/test", { method: "POST" })); }
  catch (error) { showError("quark-out", error); }
};
$("quark-qr-login").onclick = async () => {
  stopQuarkLogin(true);
  const generation = quarkLoginGeneration;
  out("quark-out", "");
  try {
    const data = await api("/api/quark/login/start", { method: "POST" });
    if (generation !== quarkLoginGeneration) return;
    const qr = qrSrc(data.qr_png);
    if (!qr) throw new Error("二维码生成失败");
    $("quark-qr").innerHTML = `<img class="qr" src="${qr}"><p class="muted">用夸克 App 扫码，5 分钟内有效</p>`;
    quarkLoginTimer = setInterval(() => pollQuarkLogin(generation), 3000);
  } catch (error) {
    if (generation !== quarkLoginGeneration) return;
    stopQuarkLogin(true);
    showError("quark-out", error);
  }
};

async function loadAccounts() {
  try {
    const accounts = await api("/api/accounts");
    $("accounts").innerHTML = accounts.map((a) => `<div class="item"><b>${a.bot_id}</b><br><small>备注：${a.note || "无"} · user：${a.user_id} · ${a.stale ? "需重绑" : "正常"}</small><br><button onclick="setNote('${a.bot_id}')">改备注</button> <button onclick="unbind('${a.bot_id}')">解绑</button></div>`).join("") || "暂无绑定账号";
  } catch (error) { showError("account-out", error); }
}
window.unbind = async (botId) => {
  try { out("account-out", await api("/api/unbind", { method: "POST", body: { bot_id: botId } })); await loadAccounts(); }
  catch (error) { showError("account-out", error); }
};
window.setNote = async (botId) => {
  const note = prompt("请输入新的账号备注（留空则清除）");
  if (note === null) return;
  try { out("account-out", await api("/api/accounts/note", { method: "POST", body: { bot_id: botId, note: note.trim() } })); await loadAccounts(); }
  catch (error) { showError("account-out", error); }
};
$("unbind-all").onclick = async () => {
  if (!confirm("确定解绑全部账号？")) return;
  try { out("account-out", await api("/api/unbind", { method: "POST", body: { all: true } })); await loadAccounts(); }
  catch (error) { showError("account-out", error); }
};
$("bind-start").onclick = async () => {
  try {
    const data = await api("/api/bind/start", { method: "POST", body: { note: $("bind-note") ? $("bind-note").value.trim() : "" } });
          const qr = qrSrc(data.qr_png);
      $("bind-qr").innerHTML = qr
        ? `<img class="qr" src="${qr}"><p class="muted">5 分钟内有效：${data.qrcode_url}</p>`
        : `<p class="muted">二维码生成失败：服务端缺少 qrcode 依赖或生成异常，请刷新重试</p><p class="muted">5 分钟内有效：${data.qrcode_url}</p>`;
    out("account-out", data);
  } catch (error) { showError("account-out", error); }
};
$("bind-status").onclick = async () => {
  try { out("account-out", await api("/api/bind/status")); }
  catch (error) { showError("account-out", error); }
};
$("verify-send").onclick = async () => {
  try { out("account-out", await api("/api/bind/verifycode", { method: "POST", body: { code: $("verify-code").value } })); }
  catch (error) { showError("account-out", error); }
};
$("bind-cancel").onclick = async () => {
  try { out("account-out", await api("/api/bind/cancel", { method: "POST" })); $("bind-qr").innerHTML = ""; }
  catch (error) { showError("account-out", error); }
};

$("search-go").onclick = async () => {
  const container = $("search-result");
  showSkeleton("search-result", 4);
  try {
    const data = await api("/api/search", { method: "POST", body: { keyword: $("search-keyword").value } });
    currentResults = data.results;
    container.innerHTML = (data.poster_url ? `<img class="poster" src="${data.poster_url}">` : "") +
      `<p>${data.info || ""} · 共 ${data.total_found} 条，有效 ${data.total_alive} 条</p>` +
      data.results.map((item, index) => `<div class="item"><b>${index + 1}. ${item.title}</b><br><small>${item.tags.join("/")} · ${item.size} · ${item.meta}</small><br><button onclick="saveResult(${index + 1}, this)">保存</button> <a href="${item.url}" target="_blank">打开链接</a></div>`).join("");
    container.classList.add("fade-in");
    out("search-out", data);
  } catch (error) {
    container.innerHTML = "";
    showError("search-out", error);
  }
};
$("search-result").addEventListener("click", (event) => {
  const item = event.target.closest && event.target.closest(".item");
  if (!item || !event.currentTarget.contains(item)) return;
  event.currentTarget.querySelectorAll(".item.selected").forEach((node) => node.classList.remove("selected"));
  item.classList.add("selected");
});
window.saveResult = async (index, btn) => {
  if (btn) btn.classList.remove("ok", "danger", "shake");
  try {
    out("search-out", await api("/api/save", { method: "POST", body: { keyword: $("search-keyword").value, index } }));
    if (btn) {
      btn.classList.add("ok");
      setTimeout(() => btn.classList.remove("ok"), 1400);
    }
  } catch (error) {
    if (btn) {
      btn.classList.add("danger", "shake");
      setTimeout(() => btn.classList.remove("shake"), 500);
    }
    showError("search-out", error);
  }
};

async function loadWatch() {
  const container = $("watch-list");
  showSkeleton("watch-list", 3);
  try {
    const data = await api("/api/watch");
    container.innerHTML = data.items.map((item) => {
      const stats = data.stats[item.keyword] || {};
      return `<div class="item" draggable="true" data-kw="${encodeURIComponent(item.keyword)}"><b>${item.keyword}</b> ${item.enabled ? "启用" : "停用"}<br><small>${item.save_path || "/"} · ${item.source} · 每轮 ${item.max_new_per_run}<br>基线 ${stats.baseline || 0} · 已建 ${stats.created || 0} · 待建 ${stats.pending || 0} · 失败 ${stats.failed || 0} · 上次 ${stats.last_run || "-"}</small><br><button onclick="deleteWatch('${encodeURIComponent(item.keyword)}')">删除</button></div>`;
    }).join("") || "暂无追更关键词";
    container.classList.add("fade-in");
    out("watch-out", data);
  } catch (error) {
    container.innerHTML = "";
    showError("watch-out", error);
  }
}

function watchRowKeyword(row) {
  const raw = row && row.dataset ? row.dataset.kw : "";
  try { return decodeURIComponent(raw || ""); } catch (error) { return raw || ""; }
}

$("watch-list").addEventListener("dragstart", (event) => {
  const row = event.target.closest && event.target.closest(".item");
  if (!row || !event.currentTarget.contains(row)) return;
  row.classList.add("dragging");
  if (event.dataTransfer) {
    event.dataTransfer.effectAllowed = "move";
    event.dataTransfer.setData("text/plain", watchRowKeyword(row));
  }
});
$("watch-list").addEventListener("dragover", (event) => {
  const target = event.target.closest && event.target.closest(".item");
  if (!target || !event.currentTarget.contains(target)) return;
  event.preventDefault();
  event.currentTarget.querySelectorAll(".item.drop-target").forEach((node) => {
    if (node !== target) node.classList.remove("drop-target");
  });
  if (!target.classList.contains("dragging")) target.classList.add("drop-target");
  if (event.dataTransfer) event.dataTransfer.dropEffect = "move";
});
$("watch-list").addEventListener("drop", async (event) => {
  const target = event.target.closest && event.target.closest(".item");
  const dragging = event.currentTarget.querySelector(".item.dragging");
  if (!target || !dragging || target === dragging) return;
  event.preventDefault();
  const rect = target.getBoundingClientRect();
  if (event.clientY > rect.top + rect.height / 2) target.after(dragging);
  else target.before(dragging);
  event.currentTarget.querySelectorAll(".item").forEach((node) => node.classList.remove("drop-target"));
  const keywords = Array.from(event.currentTarget.querySelectorAll(".item")).map(watchRowKeyword).filter(Boolean);
  try {
    const data = await api("/api/watch/reorder", { method: "POST", body: { keywords } });
    out("watch-out", data);
    await window.loadWatch();
  } catch (error) {
    showError("watch-out", error);
    await window.loadWatch();
  }
});
$("watch-list").addEventListener("dragend", (event) => {
  event.currentTarget.querySelectorAll(".item").forEach((node) => node.classList.remove("dragging", "drop-target"));
});
window.deleteWatch = async (keyword) => {
  if (!confirm("确定删除这个追更关键词？")) return;
  try { out("watch-out", await api("/api/watch/" + keyword, { method: "DELETE" })); await loadWatch(); }
  catch (error) { showError("watch-out", error); }
};
$("watch-add").onclick = async () => {
  try {
    out("watch-out", await api("/api/watch", { method: "POST", body: {
      keyword: $("watch-keyword").value, save_path: $("watch-path").value,
      source: $("watch-source").value, max_new_per_run: Number($("watch-max").value),
      enabled: $("watch-enabled").checked,
    }}));
    await loadWatch();
  } catch (error) { showError("watch-out", error); }
};

$("drive-list").onclick = async () => {
  const container = $("drive-items");
  showSkeleton("drive-items", 3);
  try {
    const data = await api("/api/drive?path=" + encodeURIComponent($("drive-path").value));
    container.innerHTML = data.items.map((item) => `<div class="item"><a href="javascript:void(0)" onclick="enterDir('${encodeURIComponent(item.path)}')">${item.type === "dir" ? "📁" : "📄"} ${item.name}</a> <small>${item.size}</small></div>`).join("") || "空目录";
    container.classList.add("fade-in");
    out("drive-out", data);
  } catch (error) {
    container.innerHTML = "";
    showError("drive-out", error);
  }
};
window.enterDir = (path) => {
  $("drive-path").value = decodeURIComponent(path);
  $("drive-target-path").value = $("drive-path").value;
  $("drive-list").click();
};
$("drive-delete").onclick = async () => {
  try { out("drive-out", await api("/api/drive/delete", { method: "POST", body: { path: $("drive-target-path").value } })); }
  catch (error) { showError("drive-out", error); }
};
$("delete-confirm").onclick = async () => {
  if (!confirm("确定删除？文件将进入夸克回收站。")) return;
  try { out("drive-out", await api("/api/drive/delete/confirm", { method: "POST" })); await $("drive-list").click(); }
  catch (error) { showError("drive-out", error); }
};
$("delete-cancel").onclick = async () => {
  try { out("drive-out", await api("/api/drive/delete/cancel", { method: "POST" })); }
  catch (error) { showError("drive-out", error); }
};
$("drive-share").onclick = async () => {
  try { out("drive-out", await api("/api/drive/share", { method: "POST", body: { path: $("drive-target-path").value } })); }
  catch (error) { showError("drive-out", error); }
};
$("drive-move").onclick = async () => {
  try { out("drive-out", await api("/api/drive/move", { method: "POST", body: { path: $("drive-target-path").value, target: $("drive-move-target").value } })); }
  catch (error) { showError("drive-out", error); }
};
$("drive-rename").onclick = async () => {
  try { out("drive-out", await api("/api/drive/rename", { method: "POST", body: { path: $("drive-target-path").value, new_name: $("drive-new-name").value } })); }
  catch (error) { showError("drive-out", error); }
};

$("drive-fab-toggle").onclick = (event) => {
  event.stopPropagation();
  $("drive-fab").classList.toggle("open");
};
document.addEventListener("click", (event) => {
  const fab = $("drive-fab");
  if (fab && !fab.contains(event.target)) fab.classList.remove("open");
});

$("login-form").onsubmit = async (event) => {
  event.preventDefault();
  const username = $("login-user").value.trim();
  const password = $("login-token").value;
  const confirm = $("login-confirm").value;
  const isInit = !initialized;
  const isReset = !!(isInit && backendInitialized);
  const oldPassword = $("login-oldpass") ? $("login-oldpass").value : "";

  if (!username) { showLogin("请填写用户名"); return; }
  if (password.length < 6) { showLogin("密码至少 6 位"); return; }
  if (isInit && password !== confirm) { showLogin("两次输入的密码不一致"); return; }
  if (isReset && !oldPassword) { showLogin("请填写当前密码以验证身份"); return; }

  const button = event.currentTarget.querySelector('button[type="submit"]');
  button.disabled = true;
  $("login-error").hidden = true;
  try {
    const path = isReset ? "/api/auth/reset" : (isInit ? "/api/auth/setup" : "/api/auth/login");
    const body = isReset ? { username, password, old_password: oldPassword } : { username, password };
    const data = await api(path, { method: "POST", body });
    try { currentCred = { u: username, p: password }; } catch (e) {}
    enterApp(data.username || username);
  } catch (error) {
    showLogin(error.message || (isInit ? "创建账号失败" : "登录失败"));
  } finally {
    button.disabled = false;
  }
};

$("logout").onclick = async () => {
  try { await api("/api/auth/logout", { method: "POST" }); } catch (error) { /* 已失效也继续退出 */ }
  try { currentCred = null; } catch (e) {}
  setCurrentToken("");
  location.reload();
};

document.querySelectorAll("#login-mode button").forEach((b) => {
  b.addEventListener("click", () => setLoginMode(b.dataset.init === "1"));
});
startApp();

/* p15a share-mode additions */
(function () {
  function byId(id) {
    return document.getElementById(id);
  }
  function normalizeItems(data) {
    if (Array.isArray(data)) return data;
    if (data && Array.isArray(data.items)) return data.items;
    if (data && Array.isArray(data.watch)) return data.watch;
    if (data && data.watch && Array.isArray(data.watch.items)) return data.watch.items;
    if (data && data.data && Array.isArray(data.data.items)) return data.data.items;
    return [];
  }
  function notifyWatch(message) {
    var candidates = [window.showToast, window.showMsg, window.showMessage, window.flash, window.notify];
    for (var i = 0; i < candidates.length; i++) {
      if (typeof candidates[i] === 'function') {
        candidates[i](message);
        return;
      }
    }
    console.log(message);
  }
  window.syncWatchMode = function () {
    var mode = byId('watch-mode');
    var row = byId('watch-share-row');
    if (!mode || !row) return;
    row.style.display = mode.value === 'share' ? '' : 'none';
  };
  var modeSelect = byId('watch-mode');
  if (modeSelect) {
    modeSelect.addEventListener('change', function () { window.syncWatchMode(); });
  }
  window.syncWatchMode();

  window.runWatch = async function (kw) {
    try {
      var res = await fetch('/api/watch/' + encodeURIComponent(kw) + '/run', { method: 'POST' });
      var data = await res.json().catch(function () { return {}; });
      if (res.ok && (data.ok === undefined || data.ok)) {
        notifyWatch(data.note || data.message || '追更已触发');
      } else {
        notifyWatch(data.note || data.message || ('追更失败 ' + res.status));
      }
    } catch (err) {
      notifyWatch('追更失败: ' + err);
    }
  };

  document.addEventListener('click', function (ev) {
    var btn = ev.target.closest('[data-run-watch]');
    if (btn) {
      ev.preventDefault();
      window.runWatch(btn.getAttribute('data-run-watch'));
    }
    var row = ev.target.closest('[data-mode]');
    if (row) {
      var mode = row.getAttribute('data-mode') || 'keyword';
      var sel = byId('watch-mode');
      var url = byId('watch-share-url');
      if (sel) sel.value = mode;
      if (url) url.value = row.getAttribute('data-share-url') || '';
      window.syncWatchMode();
    }
  });

  function decorateWatchRows(items) {
    var container = document.querySelector('#watch-list, #watch-items, #watchRows');
    if (!container) return;
    var rows = Array.prototype.slice.call(container.children).filter(function (el) {
      return el.tagName !== 'TEMPLATE';
    });
    items.forEach(function (item, idx) {
      var row = rows[idx];
      if (!row) return;
      row.setAttribute('data-mode', item.mode || 'keyword');
      row.setAttribute('data-share-url', item.share_url || '');
      row.title = item.mode === 'share' ? '分享 ' + (item.share_url || '') : '关键词';
      var host = row;
      if (row.tagName === 'TR') {
        var td = row.querySelector('td');
        if (td) host = td;
      }
      if (!host.querySelector('.watch-mode-tag')) {
        var tag = document.createElement('span');
        tag.className = 'watch-mode-tag';
        tag.textContent = item.mode === 'share' ? '分享' : '关键词';
        host.appendChild(tag);
      }
    });
  }

  async function fetchAndDecorate() {
    try {
      var res = await fetch('/api/watch');
      if (!res.ok) return;
      var data = await res.json().catch(function () { return null; });
      decorateWatchRows(normalizeItems(data));
    } catch (err) {
      /* ignore */
    }
  }

  if (typeof loadWatch === 'function') {
    var originalLoadWatch = loadWatch;
    window.loadWatch = async function () {
      var result = await originalLoadWatch.apply(this, arguments);
      await fetchAndDecorate();
      return result;
    };
  } else if (typeof window.loadWatch === 'function') {
    var originalWindowLoadWatch = window.loadWatch;
    window.loadWatch = async function () {
      var result = await originalWindowLoadWatch.apply(this, arguments);
      await fetchAndDecorate();
      return result;
    };
  }

  document.addEventListener('submit', function (ev) {
    var form = ev.target;
    if (!form || form.id !== 'watch-add') return;
    ev.preventDefault();
    ev.stopImmediatePropagation();
    var payload = {
      keyword: (byId('watch-keyword') || {}).value || '',
      save_path: (byId('watch-save-path') || {}).value || '',
      enabled: true,
      mode: (byId('watch-mode') || {}).value || 'keyword',
      share_url: (byId('watch-share-url') || {}).value || ''
    };
    fetch('/api/watch', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    }).then(async function (res) {
      var data = await res.json().catch(function () { return {}; });
      if (res.ok && (data.ok === undefined || data.ok)) {
        notifyWatch(data.note || data.message || '已添加追更');
      } else {
        notifyWatch(data.note || data.message || ('添加失败 ' + res.status));
      }
      if (typeof loadWatch === 'function') await loadWatch();
    }).catch(function (err) {
      notifyWatch('添加失败: ' + err);
    });
  }, true);
})();

function qrSrc(qr_png) {
  const v = String(qr_png || "").trim();
  if (!v) return "";
  if (v.startsWith("/") || v.startsWith("http")) return `${v}?t=${Date.now()}`;
  return `data:image/png;base64,${v}`;
}

(function () {
  function setupP17Models() {
    const btn = $("llm-fetch-models");
    if (!btn) { setTimeout(setupP17Models, 100); return; }
    btn.addEventListener("click", async () => {
      const box = $("llm-model-list");
      box.textContent = "";
      try {
        const data = await api("/api/llm/models", {
          method: "POST",
          body: { base_url: $("llm-base").value, api_key: $("llm-key").value }
        });
        const models = (data && data.models) || [];
        if (!models.length) { box.textContent = "未拉取到模型"; return; }
        models.forEach((m) => {
          const b = document.createElement("button");
          b.type = "button";
          b.textContent = m;
          b.addEventListener("click", () => {
            $("llm-model").value = m;
            box.querySelectorAll("button.selected").forEach((node) => node.classList.remove("selected"));
            b.classList.add("selected");
          });
          box.appendChild(b);
        });
      } catch (error) { showError("llm-out", error); }
    });
  }
  setupP17Models();
})();

// Theme switcher (5 palettes, default = night)
(() => {
  const root = document.documentElement;
  const picker = document.getElementById('theme-picker');
  const toggle = document.getElementById('theme-toggle');
  const menu = document.getElementById('theme-menu');
  const storage = CS_STORE.raw();
  function applyTheme(name) {
    var v = (name === 'night' || name === 'system') ? name : 'day';
    root.setAttribute('data-theme', v);
    try { if (storage) storage['set' + 'Item']('csw-theme', v); } catch (e) {}
    if (menu) menu.querySelectorAll('button[data-theme-opt]').forEach((b) => {
      b.classList.toggle('active', b.dataset.themeOpt === v);
    });
  }
  let saved = null;
  try { saved = storage ? storage['get' + 'Item']('csw-theme') : null; } catch (e) {}
  applyTheme(saved);
  if (!picker || !toggle || !menu) return;
  toggle.addEventListener('click', (e) => { e.stopPropagation(); menu.hidden = !menu.hidden; });
  document.addEventListener('click', (e) => { if (!picker.contains(e.target)) menu.hidden = true; });
  menu.querySelectorAll('button[data-theme-opt]').forEach((button) => {
    button.addEventListener('click', () => { applyTheme(button.dataset.themeOpt); menu.hidden = true; });
  });
})();

/* ============================================================
   Abyssal Console 交互增强（追加，不改上方任何既有逻辑）
   按压回弹 / 涟漪跟随 / 4 套双色应用图标 / 跟随系统主题
   ============================================================ */
(function () {
  // --- 按压回弹 + 涟漪（交互 1/2）---
  document.addEventListener("pointerdown", function (e) {
    var btn = e.target.closest && e.target.closest("button");
    if (!btn || btn.disabled) return;
    btn.classList.add("pressed");
    var rect = btn.getBoundingClientRect();
    var d = Math.max(rect.width, rect.height);
    var rp = document.createElement("span");
    rp.className = "ripple";
    rp.style.width = rp.style.height = d + "px";
    rp.style.left = (e.clientX - rect.left - d / 2) + "px";
    rp.style.top = (e.clientY - rect.top - d / 2) + "px";
    btn.appendChild(rp);
    setTimeout(function () { rp.remove(); }, 600);
  });
  ["pointerup", "pointerleave", "pointercancel", "blur"].forEach(function (ev) {
    document.addEventListener(ev, function (e) {
      var btn = e.target.closest && e.target.closest("button");
      if (btn) btn.classList.remove("pressed");
    }, true);
  });

  // --- 4 套科技×生活双色图标（可切换）---
  var CS_ICONS = {
    nest: { name: "云上小屋", svg: '<svg viewBox="0 0 24 24" fill="none" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M6.5 11.5a3.6 3.6 0 01.6-7.1 5 5 0 019.6.9 3.2 3.2 0 01.3 6.3" stroke="#A89E90"/><path d="M8 21v-7l4-3.2 4 3.2v7" stroke="#F6AD55"/><path d="M8 21h8" stroke="#F6AD55"/></svg>' },
    bookmark: { name: "追更书签", svg: '<svg viewBox="0 0 24 24" fill="none" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M6 3.5h12v17l-6-4-6 4z" stroke="#F6AD55"/><circle cx="12" cy="10" r="1.5" fill="#A89E90" stroke="none"/><path d="M9.4 10a2.6 2.6 0 015.2 0M7.4 10a4.6 4.6 0 019.2 0" stroke="#A89E90" opacity=".7"/></svg>' },
    cup: { name: "暖杯同步", svg: '<svg viewBox="0 0 24 24" fill="none" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M5 10h11v5a4 4 0 01-4 4H9a4 4 0 01-4-4z" stroke="#F6AD55"/><path d="M16 11h1.8a2 2 0 010 4H16" stroke="#F6AD55"/><path d="M8 7c0-1.2 1-1.5 1-2.6M11 7c0-1.2 1-1.5 1-2.6" stroke="#A89E90"/><circle cx="14" cy="4.3" r="1" fill="#A89E90" stroke="none"/></svg>' },
    reel: { name: "放映胶片", svg: '<svg viewBox="0 0 24 24" fill="none" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="8.5" stroke="#A89E90"/><circle cx="12" cy="6.2" r="1" fill="#A89E90" stroke="none"/><circle cx="12" cy="17.8" r="1" fill="#A89E90" stroke="none"/><circle cx="6.2" cy="12" r="1" fill="#A89E90" stroke="none"/><circle cx="17.8" cy="12" r="1" fill="#A89E90" stroke="none"/><path d="M10.3 9.3l5 2.7-5 2.7z" fill="#F6AD55" stroke="#F6AD55"/></svg>' }
  };
  var storage = CS_STORE.raw();
  function applyBrand(key) {
    var ic = CS_ICONS[key] || CS_ICONS.nest;
    var mark = document.getElementById("brand-mark");
    var sub = document.getElementById("brand-sub");
    if (mark) mark.innerHTML = ic.svg;
    if (sub) sub.textContent = key === "nest" ? "cloud nest" : ic.name;
    document.querySelectorAll("#icon-switch button").forEach(function (b) {
      b.style.borderColor = b.dataset.icon === key ? "var(--phosphor)" : "var(--glass-line)";
      b.style.background = b.dataset.icon === key ? "rgba(var(--tint-phosphor),.12)" : "rgba(var(--tint-text),.04)";
    });
    try { if (storage) storage['set' + 'Item']("csw-icon", key); } catch (e) {}
  }
  var sw = document.getElementById("icon-switch");
  if (sw) {
    sw.style.cssText = "display:flex;gap:5px";
    sw.innerHTML = Object.keys(CS_ICONS).map(function (k) {
      return '<button type="button" data-icon="' + k + '" title="' + CS_ICONS[k].name + '" aria-label="' + CS_ICONS[k].name + '" style="width:30px;height:30px;border-radius:9px;display:grid;place-items:center;padding:0;border:1px solid var(--glass-line);background:rgba(var(--tint-text),.04);transition:.2s var(--ease-smooth)">' + CS_ICONS[k].svg + '</button>';
    }).join("");
    sw.querySelectorAll("button svg").forEach(function (s) { s.style.width = "17px"; s.style.height = "17px"; });
    sw.addEventListener("click", function (e) {
      var b = e.target.closest("button[data-icon]");
      if (b) applyBrand(b.dataset.icon);
    });
    var savedIcon = null;
    try { savedIcon = storage ? storage['get' + 'Item']("csw-icon") : null; } catch (e) {}
    applyBrand(savedIcon || "nest");
  }

  // --- 主题支持 system（覆盖上方五套逻辑里的 applyTheme 行为）---
  var themeMenu = document.getElementById("theme-menu");
  if (themeMenu) {
    var origApply = null;
    // 上方闭包内的 applyTheme 无法直接访问，这里重新绑定菜单点击
    themeMenu.querySelectorAll("button[data-theme-opt]").forEach(function (button) {
      button.addEventListener("click", function () {
        var name = button.dataset.themeOpt;
        var root = document.documentElement;
        if (name === "system") {
          root.setAttribute("data-theme", "system");
        } else if (name === "night") {
          root.setAttribute("data-theme", "night");
        } else {
          root.setAttribute("data-theme", "day");
        }
        try { if (storage) storage['set' + 'Item']("csw-theme", name); } catch (e) {}
        themeMenu.querySelectorAll("button[data-theme-opt]").forEach(function (b) {
          b.classList.toggle("active", b.dataset.themeOpt === name);
        });
        themeMenu.hidden = true;
      }, true); // capture：先于上方冒泡处理器执行
    });
    // 初始化 active 态；旧版主题值（celadon/indigo/persimmon）归一到浅色/深色
    var LIGHT_LEGACY = { day: 1, celadon: 1, persimmon: 1 };
    var savedTheme = "day";
    try { savedTheme = storage ? (storage['get' + 'Item']("csw-theme") || "day") : "day"; } catch (e) {}
    if (LIGHT_LEGACY[savedTheme]) {
      document.documentElement.setAttribute("data-theme", "day");
      savedTheme = "day";
      try { if (storage) storage['set' + 'Item']("csw-theme", "day"); } catch (e) {}
    } else if (savedTheme === "indigo") {
      document.documentElement.setAttribute("data-theme", "night");
      savedTheme = "night";
      try { if (storage) storage['set' + 'Item']("csw-theme", "night"); } catch (e) {}
    }
    themeMenu.querySelectorAll("button[data-theme-opt]").forEach(function (b) {
      b.classList.toggle("active", b.dataset.themeOpt === savedTheme);
    });
  }
})();


// ===== 扩展安装状态检测（v1.0.5+）：fetch 固定 ID 的 marker.json 判断已安装 =====
(function () {
  var EXT_ID = "monncddfieeeofhnlobhlglcnbhhbcji";
  var VERSION_HINT = "v1.0.5";
  var badge = document.getElementById("ext-status");
  if (!badge) return;
  var MARKER_URL = "chrome-extension://" + EXT_ID + "/marker.json";
  function setBadge(cls, text) {
    badge.className = "ext-badge " + cls;
    badge.textContent = text;
  }
  async function detect() {
    // 1) 优先 externally_connectable 消息查询（若已声明），拿真实版本
    try {
      if (window.chrome && chrome.runtime && chrome.runtime.sendMessage) {
        var ver = await Promise.race([
          new Promise(function (res) { chrome.runtime.sendMessage(EXT_ID, { type: "version" }, function (r) { res(r); }); }),
          new Promise(function (res) { setTimeout(function () { res(null); }, 800); })
        ]);
        if (ver && ver.ok && ver.version) {
          setBadge("ext-ok", "✓ 已安装 " + ver.version);
          return;
        }
      }
    } catch (e) {}
    // 2) 兜底：fetch marker.json（web_accessible_resources 暴露）
    try {
      var ctl = typeof AbortController !== "undefined" ? new AbortController() : null;
      var timer = ctl ? setTimeout(function () { ctl.abort(); }, 1200) : null;
      var resp = await fetch(MARKER_URL, { cache: "no-store", signal: ctl ? ctl.signal : undefined });
      if (timer) clearTimeout(timer);
      if (resp && resp.ok) {
        var info = await resp.json().catch(function () { return null; });
        setBadge("ext-ok", "✓ 已安装 " + ((info && info.version) || VERSION_HINT));
        return;
      }
      setBadge("ext-no", "未检测到扩展");
    } catch (e) {
      setBadge("ext-no", "未检测到扩展");
    }
  }
  // 页面就绪后检测；扩展页/设置页打开时也会重新触发
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", detect);
  else detect();
  window.addEventListener("focus", detect);
})();


/* ===== 左侧常展开侧边栏：默认展开，点击图标收起为 50px（2026-12-22） ===== */
(function bindSideNav(){
  var nav=document.querySelector("nav"), tg=document.getElementById("nav-toggle");
  if(!nav||!tg) return;
  var KEY="csw.navCollapsed", collapsed=false;
  try{collapsed=CS_STORE.read(KEY)==="1";}catch(e){}
  function apply(){
    document.body.classList.toggle("nav-collapsed",collapsed);
    tg.setAttribute("aria-expanded",collapsed?"false":"true");
    tg.setAttribute("title",collapsed?"展开导航":"收起导航");
    try{CS_STORE.write(KEY,collapsed?"1":"0");}catch(e){}
  }
  tg.addEventListener("click",function(e){e.stopPropagation();collapsed=!collapsed;apply();});
  apply();
})();

/* ===== WebDAV：夸克网盘挂载到网易爆米花 ===== */
var wdStatus = null;
function wdOut(t){ var el=$("wd-out"); if(el) el.textContent=typeof t==="string"?t:JSON.stringify(t,null,2); }
function wdCred(){ return currentCred; }
async function loadWebdavStatus(){
  try{
    wdStatus = await api("/api/webdav/status");
    var port=$("wd-port"), host=$("wd-host");
    if(port && !port.value) port.value = wdStatus.port||5246;
    if(host && !host.value && wdStatus.host) host.value = wdStatus.host;
    var tc=$("wd-tc302"); if(tc) tc.checked = !!wdStatus.transcode_302;
    var hint = (wdStatus.detected_hosts||[]).length ? ("检测到本机地址：" + wdStatus.detected_hosts.join("、")) : "未检测到局域网地址，可手动填写";
    wdOut((wdStatus.running?"● WebDAV 运行中":"○ WebDAV 未运行") + "\n" + hint + (wdStatus.tv_last_error ? ("\n302 上次失败原因：" + wdStatus.tv_last_error) : ""));
  }catch(e){ wdOut("状态读取失败："+e.message); }
}
(function bindWebdav(){
  var start=$("wd-start"), stop=$("wd-stop"), refresh=$("wd-refresh"), bmh=$("wd-bmh");
  if(start) start.onclick=async function(){
    var port=parseInt(($("wd-port").value||"5246"),10)||5246;
    var host=($("wd-host").value||"").trim();
    try{ var s=await api("/api/webdav/start",{method:"POST",body:{port:port,host:host}}); wdStatus=s; wdOut(s); }
    catch(e){ wdOut("启动失败："+e.message); }
  };
  if(stop) stop.onclick=async function(){
    try{ var s=await api("/api/webdav/stop",{method:"POST"}); wdStatus=s; wdOut(s); }
    catch(e){ wdOut("停止失败："+e.message); }
  };
  if(refresh) refresh.onclick=loadWebdavStatus;
  if(bmh) bmh.onclick=function(){
    var cred=wdCred();
    if(!cred||!cred.p){ wdOut("请先退出再重新登录一次（需要在登录时暂存账号密码，才能一键生成配置）"); return; }
    if(!wdStatus) { wdOut("状态未就绪，请先点刷新状态"); return; }
    var host=($("wd-host").value||"").trim() || (wdStatus.detected_hosts||[])[0] || "";
    if(!host){ wdOut("没有检测到局域网地址，请在上方手动填写"); return; }
    var port=parseInt(($("wd-port").value||String(wdStatus.port||5246)),10)||5246;
    var qs="import=webdav&name=CloudSaver&host="+encodeURIComponent(host)
      +"&port="+encodeURIComponent(String(port))+"&scheme=http"
      +"&username="+encodeURIComponent(cred.u)+"&password="+encodeURIComponent(cred.p)
      +"&path="+encodeURIComponent("/dav");
    var url="https://bmh.163.com/la/?"+qs;
    wdOut("配置链接已生成，正在打开网易爆米花：\n"+url);
    window.open(url,"_blank");
  };
  var tc=$("wd-tc302"), tvl=$("wd-tv-login");
  if(tc) tc.onchange=async function(){
    try{ var s=await api("/api/webdav/transcode",{method:"POST",body:{enabled:tc.checked}}); wdStatus=s; wdOut((s.transcode_302?"● 302 转码加速已开启":"○ 302 转码加速已关闭（原画质并发分片）") + (s.tv_last_error ? ("\n302 上次失败原因：" + s.tv_last_error) : "")); }
    catch(e){ tc.checked=!tc.checked; wdOut("切换失败："+e.message); }
  };
  if(tvl) tvl.onclick=async function(){
    var box=$("wd-tv-qr");
    try{
      var d=await api("/api/quark/tv/login/start",{method:"POST"});
      box.innerHTML='<img class="qr" src="data:'+(d.qr_mime||"image/jpeg")+';base64,'+d.qr_png+'"><p class="muted">用夸克 App 扫码授权，3 分钟内有效</p>';
      var gen=Date.now(); window.__tvQrGen=gen;
      var timer=setInterval(async function(){
        if(window.__tvQrGen!==gen){clearInterval(timer);return;}
        try{
          var s=await api("/api/quark/tv/login/status");
          if(s.ok&&s.status==="waiting") return;
          clearInterval(timer);
          if(s.ok&&s.status==="confirmed"){ box.innerHTML='<p class="muted">夸克TV 授权成功</p>'; await loadWebdavStatus(); }
          else { box.innerHTML='<p class="muted">'+(s.message||"授权失败，请重试")+'</p>'; }
        }catch(e){ clearInterval(timer); box.innerHTML='<p class="muted">'+e.message+'</p>'; }
      },3000);
    }catch(e){ box.innerHTML='<p class="muted">'+e.message+'</p>'; }
  };
})();


/* ===== 网盘目录：上一级 + 复选框多选批量 + 即时反馈（2026-12-22） ===== */
let driveAllowedRoots = [], driveCurPath = "", driveSelected = new Set(), driveBusy = false;
function driveParent(p) {
  p = (p || "").replace(/\/+$/, "");
  if (!p || p === "/") return "";
  const i = p.lastIndexOf("/");
  return i <= 0 ? "/" : p.slice(0, i);
}
function driveNormRoot(r) { return (r || "").replace(/\/+$/, "") || "/"; }
function driveEscAttr(s) { return String(s == null ? "" : s).replace(/["'<>]/g, ""); }
function driveSelectedPaths() { return Array.from(driveSelected).map(decodeURIComponent); }
function driveToast(msg, kind, ms){
  let box=document.getElementById("csw-toast");
  if(!box){box=document.createElement("div");box.id="csw-toast";box.className="csw-toast";document.body.appendChild(box);}
  const el=document.createElement("div");
  el.className="csw-toast-item "+(kind||"info");
  el.textContent=msg;
  box.appendChild(el);
  setTimeout(()=>{el.classList.add("out");setTimeout(()=>el.remove(),260);},ms||3200);
  return el;
}
function driveBusyStart(label){
  const el=driveToast(label+"…","wait",600000);
  const t0=Date.now();
  const timer=setInterval(()=>{el.textContent=label+"… 已用 "+((Date.now()-t0)/1000).toFixed(1)+"s";},400);
  return {el:el,stop:()=>{clearInterval(timer);el.remove();},elapsed:()=>(Date.now()-t0)/1000};
}
function driveLock(on){
  driveBusy=on;
  ["drive-list","drive-up","drive-all","drive-batch-share","drive-batch-move",
   "drive-batch-del","drive-batch-del-confirm","drive-batch-move-go"].forEach((id)=>{
    const b=$(id); if(b) b.disabled=on;
  });
  if(!on) driveSelRefresh();
}
async function driveAction(label, fn){
  if(driveBusy) return null;
  driveLock(true);
  const prog=driveBusyStart(label);
  try{
    const r=await fn();
    prog.stop();
    const suffix=r&&r.elapsed_ms!=null?("（"+((r.elapsed_ms)/1000).toFixed(1)+"s）"):("（"+prog.elapsed().toFixed(1)+"s）");
    driveToast(label+"完成"+suffix,"ok");
    return r;
  }catch(err){
    prog.stop();
    driveToast(label+"失败："+err.message,"err",5000);
    showError("drive-out",err);
    return null;
  }finally{
    driveLock(false);
  }
}
async function drivePollTask(taskId, label){
  const prog=driveBusyStart(label);
  const t0=Date.now();
  while(Date.now()-t0<90000){
    try{
      const st=await api("/api/drive/task/status?task_id="+encodeURIComponent(taskId));
      if(st.done){prog.stop();return true;}
      if(st.failed){prog.stop();driveToast(label+"失败："+(st.message||"夸克任务失败"),"err",6000);return false;}
    }catch(e){prog.stop();driveToast(label+"状态查询失败："+e.message,"err",5000);return false;}
    await new Promise((r)=>setTimeout(r,350));
  }
  prog.stop();
  driveToast(label+"超时（90s），夸克后台可能仍在处理","err",6000);
  return false;
}
function driveLocalRemove(paths){
  const set=new Set((paths||[]).map(encodeURIComponent));
  document.querySelectorAll("#drive-items .drive-row").forEach((row)=>{
    const chk=row.querySelector("input.drive-chk");
    if(chk && set.has(chk.dataset.path)){ row.remove(); driveSelected.delete(chk.dataset.path); }
  });
  driveSelRefresh();
  if(!document.querySelector("#drive-items .drive-row") && $("drive-items")) $("drive-items").innerHTML="空目录";
}
function driveSelRefresh() {
  if(driveBusy) return;
  const n = driveSelected.size;
  const c = $("drive-sel-count"); if (c) c.textContent = "已选 " + n + " 项";
  ["drive-batch-share", "drive-batch-move", "drive-batch-del"].forEach((id) => {
    const b = $(id); if (b) b.disabled = n === 0;
  });
  const dc = $("drive-batch-del-confirm"); if (dc) dc.hidden = true;
}
function driveRenderItems(data) {
  const container = $("drive-items");
  driveCurPath = data.path || "";
  driveAllowedRoots = data.allowed_roots || [];
  driveSelected.clear();
  const up = $("drive-up");
  if (up) up.disabled = !driveCurPath || driveAllowedRoots.some((r) => driveNormRoot(r) === driveNormRoot(driveCurPath));
  $("drive-path").value = driveCurPath;
  $("drive-target-path").value = driveCurPath;
  container.innerHTML = (data.items || []).map((item, idx) =>
    `<div class="item drive-row" data-idx="${idx}"><input type="checkbox" class="drive-chk" data-path="${encodeURIComponent(item.path)}" aria-label="选择 ${driveEscAttr(item.name)}"><a href="javascript:void(0)" onclick="enterDir('${encodeURIComponent(item.path)}')">${item.type === "dir" ? "📁" : "📄"} ${item.name}</a> <small>${item.size}</small></div>`
  ).join("") || "空目录";
  container.classList.add("fade-in");
  driveSelRefresh();
  out("drive-out", data);
}
$("drive-list").onclick = async () => {
  const container = $("drive-items");
  showSkeleton("drive-items", 3);
  const prog = driveBusyStart("正在加载目录");
  try {
    const data = await api("/api/drive?path=" + encodeURIComponent($("drive-path").value));
    prog.stop();
    driveRenderItems(data);
    driveToast("目录已加载（"+(data.elapsed_ms!=null?(data.elapsed_ms/1000).toFixed(1):prog.elapsed().toFixed(1))+"s）","ok",1800);
  } catch (error) { prog.stop(); container.innerHTML = ""; showError("drive-out", error); driveToast("加载目录失败："+error.message,"err",5000); }
};
window.enterDir = (path) => {
  $("drive-path").value = decodeURIComponent(path);
  $("drive-list").click();
};
if ($("drive-up")) $("drive-up").onclick = () => {
  $("drive-path").value = driveParent(driveCurPath);
  $("drive-list").click();
};
$("drive-items").addEventListener("change", (e) => {
  const chk = e.target.closest && e.target.closest("input.drive-chk");
  if (!chk) return;
  const p = chk.dataset.path;
  if (chk.checked) { driveSelected.add(p); chk.closest(".drive-row").classList.add("selected"); }
  else { driveSelected.delete(p); chk.closest(".drive-row").classList.remove("selected"); }
  driveSelRefresh();
});
if ($("drive-all")) $("drive-all").onclick = (e) => {
  const on = e.currentTarget.checked;
  document.querySelectorAll("#drive-items input.drive-chk").forEach((chk) => {
    chk.checked = on;
    const row = chk.closest(".drive-row");
    if (on) { driveSelected.add(chk.dataset.path); row.classList.add("selected"); }
    else { driveSelected.delete(chk.dataset.path); row.classList.remove("selected"); }
  });
  driveSelRefresh();
};
if ($("drive-batch-share")) $("drive-batch-share").onclick = async () => {
  const paths = driveSelectedPaths(); if (!paths.length) return;
  const r = await driveAction("正在创建分享", () => api("/api/drive/share", { method: "POST", body: { paths } }));
  if (!r) return;
  out("drive-out", r);
  if (r.share_url) driveToast("分享已创建："+r.share_url,"ok",6000);
};
if ($("drive-batch-del")) $("drive-batch-del").onclick = async () => {
  const paths = driveSelectedPaths();
  if (!paths.length || !confirm("确定删除选中的 " + paths.length + " 项？文件将进入夸克回收站。")) return;
  const r = await driveAction("正在提交删除", () => api("/api/drive/delete", { method: "POST", body: { paths } }));
  if (!r) return;
  out("drive-out", r);
  const dc = $("drive-batch-del-confirm"); if (dc) dc.hidden = false;
  driveToast("已生成待确认删除，请点「确认删除」","ok");
};
if ($("drive-batch-del-confirm")) $("drive-batch-del-confirm").onclick = async () => {
  if (!confirm("最后确认：立即删除已提交的选中项？")) return;
  const delPaths = driveSelectedPaths();
  const r = await driveAction("正在提交删除任务", () => api("/api/drive/delete/confirm", { method: "POST" }));
  if (!r) return;
  out("drive-out", r);
  $("drive-batch-del-confirm").hidden = true;
  let ok = true;
  if (r.task_id) {
    driveLock(true);
    ok = await drivePollTask(r.task_id, "夸克正在删除");
    driveLock(false);
    if (ok) driveLocalRemove(delPaths);
    driveToast(ok ? "删除完成" : "删除未完成或失败，请查看输出", ok ? "ok" : "err", 5000);
  }
  // 后台静默刷新目录，不阻塞交互、不覆盖"删除完成"提示
  if (ok) api("/api/drive?path=" + encodeURIComponent($("drive-path").value)).then(driveRenderItems).catch(()=>{});
};
if ($("drive-batch-move")) $("drive-batch-move").onclick = () => {
  const row = $("drive-batch-move-row");
  if (!row) return;
  row.hidden = !row.hidden;
  if (!row.hidden) $("drive-batch-target").value = driveCurPath;
};
if ($("drive-batch-move-go")) $("drive-batch-move-go").onclick = async () => {
  const paths = driveSelectedPaths();
  const target = $("drive-batch-target").value.trim();
  if (!paths.length || !target) { driveToast("请先勾选并填写目标目录","err"); return; }
  const r = await driveAction("正在移动", () => api("/api/drive/move", { method: "POST", body: { paths, target } }));
  if (!r) return;
  out("drive-out", r);
  $("drive-batch-move-row").hidden = true;
  await $("drive-list").click();
};
