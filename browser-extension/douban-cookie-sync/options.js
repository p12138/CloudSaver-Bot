// 选项页逻辑 (v1.0.5)
const $ = (id) => document.getElementById(id);
const DEFAULTS = {
  webui: "", token: "", doubanUrl: "https://www.douban.com/", intervalMin: 30, enabled: true,
};
const DOUBAN_ORIGINS = [
  "https://www.douban.com/*",
  "https://douban.com/*",
  "https://accounts.douban.com/*",
  "https://movie.douban.com/*",
];

async function load() {
  const cfg = await new Promise((r) => chrome.storage.sync.get(DEFAULTS, r));
  $("webui").value = cfg.webui || "";
  $("token").value = cfg.token || "";
  $("doubanUrl").value = cfg.doubanUrl || DEFAULTS.doubanUrl;
  $("intervalMin").value = cfg.intervalMin || 30;
  $("enabled").checked = cfg.enabled !== false;
}

function msg(text, err = false) {
  $("msg").textContent = text;
  $("msg").className = err ? "err" : "";
}

$("save").onclick = async () => {
  const webui = $("webui").value.trim().replace(/\/+$/, "");
  const doubanUrl = $("doubanUrl").value.trim() || DEFAULTS.doubanUrl;
  const intervalMin = Math.min(1440, Math.max(1, Number($("intervalMin").value) || 30));
  const enabled = $("enabled").checked;
  if (!webui) { msg("请填写 WebUI 地址", true); return; }

  // 一次性申请所有豆瓣域 + WebUI 域权限（关键修复：原来只申请单一 doubanUrl 域，
  // 导致 dbcl2 若设在裸域/movie 域则读不到）。
  const origins = [...new Set([...DOUBAN_ORIGINS, new URL(doubanUrl).origin + "/*", webui + "/*"])];
  try {
    const granted = await chrome.permissions.request({ origins });
    if (!granted) { msg("权限未授予，扩展无法读取豆瓣 Cookie 或推送到 WebUI", true); return; }
  } catch (e) { msg("申请权限出错：" + e.message, true); return; }

  await chrome.storage.sync.set({ webui, token: $("token").value.trim(), doubanUrl, intervalMin, enabled });
  msg("已保存并授权全部豆瓣站点。定时同步已按新配置启动。");
};

$("test").onclick = async () => {
  msg("正在同步…");
  const resp = await chrome.runtime.sendMessage({ type: "sync" });
  if (resp && resp.ok) msg("同步成功：" + (resp.count || 0) + " 项 Cookie");
  else msg("同步失败：" + ((resp && resp.error) || "未知错误") + "\n（可点「诊断 Cookie」看各域读到什么）", true);
};

$("diag").onclick = async () => {
  msg("诊断中…");
  const d = await chrome.runtime.sendMessage({ type: "diagnose" });
  if (!d) { msg("诊断失败：后台无响应", true); return; }
  const lines = [];
  lines.push("豆瓣域权限：" + (d.granted === true ? "已全部授予" : d.granted === false ? "未全部授予 ⚠" : "检测失败"));
  lines.push("共读到 " + d.total + " 个 Cookie；域名：" + (d.names.join(", ") || "(无)"));
  lines.push("登录态 Cookie：" + (d.loginFound.join(", ") || "未读到 dbcl2 ⚠"));
  lines.push("--- CDP 调试通道（Network.getAllCookies）---");
  if (d.debuggerInfo) {
    const di = d.debuggerInfo;
    lines.push("  " + (di.ok
      ? "成功，读到 " + di.count + " 项：" + ((di.names || []).join(", ") || "(无)")
      : "失败：" + (di.error || "未知")));
  } else {
    lines.push("  (本版本未启用)");
  }
  lines.push("--- 明细 name | domain | H=httpOnly S=secure O=hostOnly | PK=分区键 ---");
  for (const c of (d.detail || [])) {
    lines.push("  " + c.name + " | " + c.domain + " | H=" + (c.httpOnly?1:0) + " S=" + (c.secure?1:0) + " O=" + (c.hostOnly?1:0) + " | PK=" + (c.partitionKey || "-"));
  }
  lines.push("--- 逐 URL 读取 ---");
  for (const u of (d.perUrl || [])) {
    lines.push("  " + u.url + " → " + (u.error ? ("错误:" + u.error) : ((u.names || []).join(", ") || "(空)")));
  }
  lines.push("");
  lines.push("提示：" + (d.hint || ""));
  msg(lines.join("\n"));
};
load();
