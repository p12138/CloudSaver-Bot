// CloudSaver 豆瓣 Cookie 同步 —— 后台 service worker (v1.0.5)
// 定时读取豆瓣 Cookie，POST 到用户配置的 WebUI /api/settings/media。

const DEFAULTS = {
  webui: "",
  token: "",
  doubanUrl: "https://www.douban.com/",
  intervalMin: 30,
  enabled: true,
};
const ALARM = "cs-douban-sync";

// 豆瓣登录 cookie 可能设在 www / 裸域 / accounts / movie 任一域下（host-only cookie
// 不会被其它 host 的查询返回），逐个查询再合并去重。
const DOUBAN_URLS = [
  "https://www.douban.com/",
  "https://douban.com/",
  "https://accounts.douban.com/",
  "https://movie.douban.com/",
];
// 需要申请的 origin（与 DOUBAN_URLS 对应）；options 页一次性全部申请。
const DOUBAN_ORIGINS = [
  "https://www.douban.com/*",
  "https://douban.com/*",
  "https://accounts.douban.com/*",
  "https://movie.douban.com/*",
];
// 只有这两个是真正的登录态；bid/ll/ck/_flame_wid 未登录也可能存在，不能当登录依据。
const LOGIN_COOKIES = ["dbcl2", "douban_user_id"];

function getCfg() {
  return new Promise((resolve) => chrome.storage.sync.get(DEFAULTS, resolve));
}

function joinCookies(cookies) {
  return cookies.map((c) => `${c.name}=${c.value}`).join("; ");
}

async function setStatus(text, ok = true) {
  await chrome.storage.local.set({ lastStatus: text, lastOk: ok, lastTime: Date.now() });
}

// 只认 douban.com 及其子域的 cookie（无论 host-only / domain / 分区 / 任意子域）
function isDoubanCookie(c) {
  const d = (c.domain || "").toLowerCase().replace(/^\.+/, "");
  return d === "douban.com" || d.endsWith(".douban.com");
}
// CDP 通道（v1.0.4 新增）：用 chrome.debugger 的 Network.getAllCookies 读取全部 cookie。
// 该接口返回当前浏览器 profile 的全部 cookie（含 HttpOnly、所有域），不受 chrome.cookies
// 的 host-permission 过滤影响，专门兜底「F12 看得到 dbcl2、扩展 API 却读不到」的盲区。
// 返回 { ok, error, cookies, names, count }；任何失败都吞掉，绝不影响原 chrome.cookies 通道。
async function readDoubanCookiesViaDebugger() {
  const info = { ok: false, error: "", cookies: [], names: [], count: 0 };
  let target = null;
  let attached = false;
  try {
    const tabs = await chrome.tabs.query({});
    const tab = tabs.find((t) => t.id && t.url && /^https?:\/\//.test(t.url));
    if (!tab) {
      info.error = "没有可附加调试器的普通标签页，请先打开任意网页（如豆瓣）";
      return info;
    }
    target = { tabId: tab.id };
    await chrome.debugger.attach(target, "1.3");
    attached = true;
    const res = await chrome.debugger.sendCommand(target, "Network.getAllCookies");
    const douban = ((res && res.cookies) || []).filter(isDoubanCookie);
    info.ok = true;
    info.cookies = douban;
    info.names = douban.map((c) => c.name);
    info.count = douban.length;
    return info;
  } catch (e) {
    info.error = String((e && e.message) || e);
    return info;
  } finally {
    if (attached && target) {
      try { await chrome.debugger.detach(target); } catch (_) {}
    }
  }
}
async function readDoubanCookies(cfgUrl) {
  const seen = new Set();
  const all = [];
  const perUrl = [];
  let lastErr = "";
  const add = (list, label) => {
    const names = [];
    for (const c of (list || [])) {
      names.push(c.name);
      const key = `${c.name}|${c.domain}|${c.path}|${c.partitionKey || ""}`;
      if (seen.has(key)) continue;
      seen.add(key);
      all.push(c);
    }
    perUrl.push({ url: label, names });
  };
  // 1) 无参数全量读取：绕开 getAll({url}) 对 host-only / 分区 cookie 的匹配盲区
  try {
    const list = await chrome.cookies.getAll({});
    add(list.filter(isDoubanCookie), "(getAll:all)");
  } catch (e) {
    lastErr = String((e && e.message) || e);
    perUrl.push({ url: "(getAll:all)", error: lastErr });
  }
  // 2) 逐域补充（保留原逻辑，双保险）
  const urls = Array.from(new Set([cfgUrl, ...DOUBAN_URLS].filter(Boolean)));
  for (const url of urls) {
    try {
      const list = await chrome.cookies.getAll({ url });
      add(list.filter(isDoubanCookie), url);
    } catch (e) {
      lastErr = String((e && e.message) || e);
      perUrl.push({ url, error: lastErr });
    }
  }
  // 3) CDP 调试通道（v1.0.4）：chrome.cookies 看不到 dbcl2 时，用 Network.getAllCookies 兜底
  const dbg = await readDoubanCookiesViaDebugger();
  if (dbg.ok) {
    add(dbg.cookies, "(cdp:Network.getAllCookies)");
  } else {
    perUrl.push({ url: "(cdp:Network.getAllCookies)", error: dbg.error || "未读到" });
  }
  return {
    cookies: all,
    lastErr,
    perUrl,
    debuggerInfo: { ok: dbg.ok, count: dbg.count, names: dbg.names, error: dbg.error },
  };
}
async function permissionStatus() {
  try {
    const has = await new Promise((resolve) =>
      chrome.permissions.contains({ origins: DOUBAN_ORIGINS }, resolve)
    );
    return has;
  } catch (e) {
    return null;
  }
}

async function diagnose() {
  const cfg = await getCfg();
  const { cookies, perUrl, lastErr, debuggerInfo } = await readDoubanCookies(cfg.doubanUrl);
  const granted = await permissionStatus();
  const names = [...new Set(cookies.map((c) => c.name))];
  const detail = cookies.map((c) => ({
    name: c.name, domain: c.domain, path: c.path,
    httpOnly: !!c.httpOnly, secure: !!c.secure, hostOnly: !!c.hostOnly,
    sameSite: c.sameSite || "", partitionKey: c.partitionKey || "",
  }));
  const dbgNames = (debuggerInfo && debuggerInfo.names) || [];
  const loginAnywhere = names.some((n) => LOGIN_COOKIES.includes(n)) ||
    dbgNames.some((n) => LOGIN_COOKIES.includes(n));
  return {
    granted,
    total: cookies.length,
    names,
    loginFound: names.filter((n) => LOGIN_COOKIES.includes(n)),
    perUrl,
    lastErr,
    detail,
    debuggerInfo,
    hint: loginAnywhere
      ? "已读到登录态 Cookie，可正常同步（若来自 CDP 通道，点「立即同步」即可推送）"
      : !granted
        ? "豆瓣域权限未全部授予：请打开扩展设置，重新点「保存并授权」并允许全部站点权限"
        : "两个通道都读不到 dbcl2：请在扩展所在的这个浏览器普通窗口重新登录豆瓣，不要用无痕窗口",
  };
}
async function syncNow() {
  const cfg = await getCfg();
  if (!cfg.enabled) { await setStatus("已暂停", true); return { ok: true, skipped: true }; }
  if (!cfg.webui) { await setStatus("未配置 WebUI 地址", false); return { ok: false, error: "no webui" }; }

  const { cookies, lastErr, perUrl } = await readDoubanCookies(cfg.doubanUrl);
  const names = cookies.map((c) => c.name);
  if (!cookies.length) {
    const tip = lastErr
      ? `读取豆瓣 Cookie 失败：${lastErr}`
      : "读到 0 个豆瓣 Cookie：请在普通窗口登录豆瓣、点扩展「设置→保存并授权」允许全部豆瓣站点权限、且不要用无痕模式";
    await setStatus(tip, false);
    return { ok: false, error: "no cookies" };
  }
  const hasLogin = cookies.some((c) => LOGIN_COOKIES.includes(c.name));
  if (!hasLogin) {
    const granted = await permissionStatus();
    const tip = `读到 ${cookies.length} 个 Cookie（${[...new Set(names)].join(",")}）但无登录态 dbcl2。` +
      (granted === false ? "【豆瓣域权限未全部授予，请重新点保存并授权】" : "请在同一个浏览器的普通窗口重新登录豆瓣");
    await setStatus(tip, false);
    return { ok: false, error: "no login cookie: " + [...new Set(names)].join(",") };
  }

  const doubanCookie = joinCookies(cookies);
  const url = cfg.webui.replace(/\/+$/, "") + "/api/settings/media";
  const headers = { "Content-Type": "application/json" };
  if (cfg.token) headers["Authorization"] = "Bearer " + cfg.token;
  try {
    const resp = await fetch(url, {
      method: "POST",
      headers,
      credentials: "include",
      body: JSON.stringify({ douban_cookie: doubanCookie }),
    });
    if (!resp.ok) {
      const txt = await resp.text();
      await setStatus(`同步失败 HTTP ${resp.status}：${txt.slice(0, 60)}`, false);
      return { ok: false, error: "HTTP " + resp.status };
    }
    await setStatus(`已同步 ${cookies.length} 项 Cookie`, true);
    return { ok: true, count: cookies.length };
  } catch (e) {
    await setStatus("推送失败：" + e.message, false);
    return { ok: false, error: String(e) };
  }
}

async function schedule() {
  const cfg = await getCfg();
  await chrome.alarms.clear(ALARM);
  if (cfg.enabled && cfg.intervalMin > 0) {
    chrome.alarms.create(ALARM, { periodInMinutes: cfg.intervalMin });
  }
}

chrome.runtime.onInstalled.addListener(() => { schedule(); syncNow(); });
chrome.runtime.onStartup.addListener(() => { schedule(); });
chrome.alarms.onAlarm.addListener((a) => { if (a.name === ALARM) syncNow(); });
chrome.storage.onChanged.addListener((changes, area) => {
  if (area === "sync" && (changes.intervalMin || changes.enabled)) schedule();
});
// WebUI 页面查询扩展版本；未授权 externally_connectable 时页面 fetch marker.json 兜底。
if (chrome.runtime.onMessageExternal) {
  chrome.runtime.onMessageExternal.addListener((msg, sender, sendResponse) => {
    if (msg && (msg.type === "version" || msg.type === "ping")) {
      sendResponse({ type: "version", version: "1.0.5", ok: true });
    }
  });
}
chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  if (msg.type === "sync") { syncNow().then(sendResponse); return true; }
  if (msg.type === "diagnose") { diagnose().then(sendResponse); return true; }
  if (msg.type === "status") {
    chrome.storage.local.get({ lastStatus: "尚未同步", lastOk: true, lastTime: 0 }, sendResponse);
    return true;
  }
});
