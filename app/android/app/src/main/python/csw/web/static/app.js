const $ = (id) => document.getElementById(id);
let currentResults = [];
let quarkLoginTimer = null;
let quarkLoginGeneration = 0;
// 仅用于 ?token= 兼容（脚本/自动化），只存内存，不落 localStorage。
let currentToken = "";
// false = 还没初始化账号（首次使用）；true = 已有账号，显示登录态。
let initialized = false;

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
    const error = new Error((data && data.detail) || text || response.status);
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

function moveTabIndicator() {
  const nav = document.querySelector("nav");
  const active = nav && nav.querySelector("button.active");
  const indicator = $("tab-indicator");
  if (!nav || !active || !indicator) return;
  indicator.style.left = active.offsetLeft + "px";
  indicator.style.width = active.offsetWidth + "px";
}

document.addEventListener("pointermove", (event) => {
  const button = event.target.closest && event.target.closest("button");
  if (!button) return;
  const rect = button.getBoundingClientRect();
  button.style.setProperty("--mx", ((event.clientX - rect.left) / rect.width * 100) + "%");
  button.style.setProperty("--my", ((event.clientY - rect.top) / rect.height * 100) + "%");
});
window.addEventListener("resize", moveTabIndicator);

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
  $("login-title").textContent = isInit ? "初始化管理员账号" : "账号登录";
  $("login-confirm").hidden = !isInit;
  $("login-confirm-label").hidden = !isInit;
  $("login-confirm").value = "";
  $("login-token").value = "";
  $("login-form").querySelector("button").textContent = isInit ? "创建账号并登录" : "登录";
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
  requestAnimationFrame(moveTabIndicator);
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
  setLoginMode(!(state && state.initialized));
  showLogin("");
}

document.querySelectorAll("nav button").forEach((button) => {
  button.onclick = () => {
    stopQuarkLogin(true);
    document.querySelectorAll("nav button").forEach((item) => item.classList.remove("active"));
    document.querySelectorAll("section").forEach((item) => item.classList.remove("active"));
    button.classList.add("active");
    $("tab-" + button.dataset.tab).classList.add("active");
    moveTabIndicator();
    if (button.dataset.tab === "drive") loadQuarkCookie();
  };
});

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
    if (data.status === "expired") message = "二维码已过期，请重新扫码登录";
    else if (data.status === "no_cookie") message = "登录成功但未获取到有效 Cookie，请重试";
    else if (data.status === "idle") message = "登录状态已失效，请重新扫码登录";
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
    $("accounts").innerHTML = accounts.map((a) => `<div class="item"><b>${a.bot_id}</b><br><small>备注：${a.note || "无"} · user：${a.user_id} · ${a.stale ? "需重绑" : "正常"}</small><br><button onclick="unbind('${a.bot_id}')">解绑</button></div>`).join("") || "暂无绑定账号";
  } catch (error) { showError("account-out", error); }
}
window.unbind = async (botId) => {
  try { out("account-out", await api("/api/unbind", { method: "POST", body: { bot_id: botId } })); await loadAccounts(); }
  catch (error) { showError("account-out", error); }
};
$("unbind-all").onclick = async () => {
  if (!confirm("确定解绑全部账号？")) return;
  try { out("account-out", await api("/api/unbind", { method: "POST", body: { all: true } })); await loadAccounts(); }
  catch (error) { showError("account-out", error); }
};
$("bind-start").onclick = async () => {
  try {
    const data = await api("/api/bind/start", { method: "POST" });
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

  if (!username) { showLogin("请填写用户名"); return; }
  if (password.length < 6) { showLogin("密码至少 6 位"); return; }
  if (isInit && password !== confirm) { showLogin("两次输入的密码不一致"); return; }

  const button = event.currentTarget.querySelector("button");
  button.disabled = true;
  $("login-error").hidden = true;
  try {
    const path = isInit ? "/api/auth/setup" : "/api/auth/login";
    const data = await api(path, { method: "POST", body: { username, password } });
    enterApp(data.username || username);
  } catch (error) {
    showLogin(error.message || (isInit ? "创建账号失败" : "登录失败"));
  } finally {
    button.disabled = false;
  }
};

$("logout").onclick = async () => {
  try { await api("/api/auth/logout", { method: "POST" }); } catch (error) { /* 已失效也继续退出 */ }
  setCurrentToken("");
  location.reload();
};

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
  const storage = (() => { try { return window.localStorage; } catch (e) { return null; } })();
  function applyTheme(name) {
    if (name && name !== 'night') root.setAttribute('data-theme', name);
    else root.removeAttribute('data-theme');
    try { if (storage) storage.setItem('csw-theme', name || 'night'); } catch (e) {}
    if (menu) menu.querySelectorAll('button[data-theme-opt]').forEach((b) => {
      b.classList.toggle('active', b.dataset.themeOpt === (name || 'night'));
    });
  }
  let saved = null;
  try { saved = storage ? storage.getItem('csw-theme') : null; } catch (e) {}
  applyTheme(saved);
  if (!picker || !toggle || !menu) return;
  toggle.addEventListener('click', (e) => { e.stopPropagation(); menu.hidden = !menu.hidden; });
  document.addEventListener('click', (e) => { if (!picker.contains(e.target)) menu.hidden = true; });
  menu.querySelectorAll('button[data-theme-opt]').forEach((button) => {
    button.addEventListener('click', () => { applyTheme(button.dataset.themeOpt); menu.hidden = true; });
  });
})();
