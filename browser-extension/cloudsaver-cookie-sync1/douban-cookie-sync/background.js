// CloudSaver 豆瓣 Cookie 同步 —— 后台 service worker
// 定时读取豆瓣 Cookie，POST 到用户配置的 WebUI /api/settings/media。

const DEFAULTS = {
  webui: "",
  token: "",
  doubanUrl: "https://www.douban.com/",
  intervalMin: 30,
  enabled: true,
};
const ALARM = "cs-douban-sync";

// 豆瓣登录 cookie 可能设在 www / 裸域 / accounts 任一域下（host-only cookie
// 不会被其它 host 的查询返回），必须逐个查询再合并去重。
const DOUBAN_URLS = [
  "https://www.douban.com/",
  "https://douban.com/",
  "https://accounts.douban.com/",
];
// 只有这两个是真正的登录态；bid/ll/ck 未登录也可能存在，不能当登录依据。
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

async function readDoubanCookies(cfgUrl) {
  const urls = Array.from(new Set([cfgUrl, ...DOUBAN_URLS].filter(Boolean)));
  const seen = new Set();
  const all = [];
  let lastErr = "";
  for (const url of urls) {
    try {
      const list = await chrome.cookies.getAll({ url });
      for (const c of (list || [])) {
        const key = `${c.name}|${c.domain}|${c.path}`;
        if (seen.has(key)) continue;
        seen.add(key);
        all.push(c);
      }
    } catch (e) {
      lastErr = String((e && e.message) || e);
    }
  }
  return { cookies: all, lastErr };
}

async function syncNow() {
  const cfg = await getCfg();
  if (!cfg.enabled) { await setStatus("已暂停", true); return { ok: true, skipped: true }; }
  if (!cfg.webui) { await setStatus("未配置 WebUI 地址", false); return { ok: false, error: "no webui" }; }

  const { cookies, lastErr } = await readDoubanCookies(cfg.doubanUrl);
  const names = cookies.map((c) => c.name);
  if (!cookies.length) {
    const tip = lastErr
      ? `读取豆瓣 Cookie 失败：${lastErr}`
      : "读到 0 个豆瓣 Cookie：请确认已在普通窗口登录豆瓣、站点权限允许 douban.com、且不是无痕模式";
    await setStatus(tip, false);
    return { ok: false, error: "no cookies" };
  }
  const hasLogin = cookies.some((c) => LOGIN_COOKIES.includes(c.name));
  if (!hasLogin) {
    const tip = `读到 ${cookies.length} 个 Cookie（${names.join(",")}）但无登录态 dbcl2：请在普通窗口重新登录豆瓣`;
    await setStatus(tip, false);
    return { ok: false, error: "no login cookie: " + names.join(",") };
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
chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  if (msg.type === "sync") { syncNow().then(sendResponse); return true; }
  if (msg.type === "status") {
    chrome.storage.local.get({ lastStatus: "尚未同步", lastOk: true, lastTime: 0 }, sendResponse);
    return true;
  }
});
