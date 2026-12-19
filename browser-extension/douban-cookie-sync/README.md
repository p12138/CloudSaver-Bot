# CloudSaver 豆瓣 Cookie 同步扩展

把浏览器里豆瓣的登录态 Cookie 定时推送到 CloudSaver WebUI，解决"账号密码登录豆瓣会触发验证码"的问题。

## 原理

1. 你在浏览器登录豆瓣（验证码自己过一次）。
2. 本扩展用 Chrome 的 `cookies` API 读取豆瓣域 Cookie（含 HttpOnly，网页 JS 读不到，扩展可以）。
3. 定时（默认每 30 分钟）把 Cookie POST 到 CloudSaver WebUI 的 `POST /api/settings/media`（`douban_cookie` 字段）。
4. WebUI 的海报墙"我的想看 / 每日推荐"就能用这个登录态。

Cookie 只发往你在选项页填写的 WebUI 地址，不会发到别处。

## 安装（Chrome / Edge）

1. 打开 `chrome://extensions`，开启右上角「开发者模式」。
2. 点「加载已解压的扩展程序」，选择本目录（`douban-cookie-sync`）。
3. 点扩展卡片上的「设置」（或工具栏图标 → 设置）打开选项页。

## 配置

- **WebUI 地址**：如 `http://192.168.1.x:8790` 或 `https://bott.fnfwq.xyz`，不带结尾斜杠。
- **访问 Token**：**留空即可（推荐）**——先在同一个浏览器登录你的 WebUI，扩展会自动带上 `csw_session` 登录 Cookie。
  - 若登录态频繁过期：从浏览器开发者工具（F12 → Application/应用 → Cookies）复制 `csw_session` 的值填到这里，作为固定 Token。
  - 注意：NAS `data/web.env` 里的 `WEB_TOKEN` 目前**未注入 Docker 容器**，填它无效（实测 401）。若想用固定 master token，需先把它接进 compose 环境变量后重建。
- **豆瓣 Cookie 来源地址**：默认 `https://www.douban.com/`。v1.0.2 会同时读取 www / 裸域 / accounts / movie 四个豆瓣域，覆盖 `dbcl2` 设在任意子域的情况。
- **同步间隔**：分钟，建议 20~60，太小易触发豆瓣风控。
- 点「保存并授权」，会一次性申请**全部豆瓣域** + WebUI 域权限，务必允许（v1.0.2 关键修复：旧版只申请单一 www 域，导致其它域的 `dbcl2` 读不到）。
- 点「立即同步一次」验证：显示"已同步 N 项 Cookie"即成功，再去 WebUI 设置页看"豆瓣 已配置"。

## 常见问题

- **提示"no login cookie: _flame_wid"之类（只读到追踪 Cookie）**：点选项页的「诊断 Cookie」，会列出每个豆瓣域读到的 Cookie 名与权限状态。两种原因：① 豆瓣域权限未全部授予 → 重新点「保存并授权」并允许全部站点；② 装扩展的**这个浏览器**没登录豆瓣或用了无痕窗口 → 在普通窗口登录豆瓣（右上角显示头像）后再同步。注意扩展读的是**当前浏览器**的 Cookie，和手机端/其它浏览器上的登录无关。
- **提示 HTTP 401**：浏览器没登录 WebUI，或填了无效的 Token。先在同一浏览器登录 WebUI、Token 留空重试；仍失败则复制 `csw_session` 值填入。
- **提示推送失败/网络错误**：检查 WebUI 地址是否能访问、端口是否正确。
- **Cookie 过期**：豆瓣登录态过期后，重新登录豆瓣，扩展下次同步会自动用新 Cookie。

## 文件

- `manifest.json` — MV3 清单
- `background.js` — 定时器 + 读 Cookie + 推送
- `options.html` / `options.js` — 配置页
- `popup.html` / `popup.js` — 工具栏弹窗
