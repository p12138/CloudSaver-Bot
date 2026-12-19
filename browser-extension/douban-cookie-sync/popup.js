const $ = (id) => document.getElementById(id);

async function render() {
  const s = await chrome.runtime.sendMessage({ type: "status" });
  const el = $("status");
  if (!s || !s.lastTime) { el.textContent = "尚未同步，点「立即同步」试试"; el.className = ""; return; }
  const t = new Date(s.lastTime).toLocaleString("zh-CN");
  el.textContent = t + "\n" + (s.lastStatus || "");
  el.className = s.lastOk ? "ok" : "err";
}

$("sync").onclick = async () => {
  $("status").textContent = "同步中…";
  await chrome.runtime.sendMessage({ type: "sync" });
  await render();
};
$("opts").onclick = () => chrome.runtime.openOptionsPage();

render();
