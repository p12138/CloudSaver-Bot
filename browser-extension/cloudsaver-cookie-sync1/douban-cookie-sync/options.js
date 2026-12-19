// 选项页逻辑
const $ = (id) => document.getElementById(id);
const DEFAULTS = {
  webui: "", token: "", doubanUrl: "https://www.douban.com/", intervalMin: 30, enabled: true,
};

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

  // 申请豆瓣域与 WebUI 域权限（MV3 optional_host_permissions）
  const origins = [new URL(doubanUrl).origin + "/*", webui + "/*"];
  try {
    const granted = await chrome.permissions.request({ origins });
    if (!granted) { msg("权限未授予，扩展无法读取豆瓣 Cookie 或推送到 WebUI", true); return; }
  } catch (e) { msg("申请权限出错：" + e.message, true); return; }

  await chrome.storage.sync.set({ webui, token: $("token").value.trim(), doubanUrl, intervalMin, enabled });
  msg("已保存。定时同步已按新配置启动。");
};

$("test").onclick = async () => {
  msg("正在同步…");
  const resp = await chrome.runtime.sendMessage({ type: "sync" });
  if (resp && resp.ok) msg("同步成功：" + (resp.count || 0) + " 项 Cookie");
  else msg("同步失败：" + ((resp && resp.error) || "未知错误"), true);
};

load();
