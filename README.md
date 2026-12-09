# CloudSaver-Bot

把「搜索资源」和「quark-auto-save 追更」缝在一起的最小胶水层。

追更支持两种模式：keyword 按关键词搜片；share 盯一个夸克分享链接（pan.quark.cn/s/...），定时增量转存新增文件。

一句话：**定时搜关键词 → 发现没见过的资源 → 在 quark-auto-save 建一条追更任务 → 推微信通知。**

<p align="center">
  <b>定时搜索</b> → <b>快照比对</b> → <b>建 qas 任务</b> → <b>微信/QQ 通知</b>
</p>

---

## 它解决什么问题

quark-auto-save（下称 qas）的追更是「盯住一个分享链接，比对里面有没有新文件」。
这在**合集型分享**（整季塞在一个链接里）下很完美，但遇到**散帖型分享**（每集一个新链接）就失效——
它盯的那个链接永远不会有新文件。

CloudSaver 能搜到资源，但没有定时/订阅能力。
官方内置的「夸克自动转存」推送理论上能把两者连起来，但在本环境实测从未触发（日志为空），
而且它只会机械地为每次转存建任务，做不到去重与配额控制。

所以这个仓库只做 qas 和 CloudSaver 都没做的那一段：**定时发现 + 受控建任务**。

```
定时器(本仓库) → 搜索 → 快照 diff → 建 qas 任务 → qas 定时增量转存 → 通知
```

## 设计取舍

| 决定 | 原因 |
| --- | --- |
| 搜索优先走 qas `/task_suggestions` | 返回结构直接就是「可建任务的候选」，`shareurl` 可直接用，省掉一整层解析 |
| 同标题、同链接的资源去重 | 实测同一部剧被几十个频道重复收录成上百个**不同** `pwd_id`；标题用于识别重复资源，链接变化仍会作为新资源追更 |
| 标题必须含关键词 | 聚合源是泛匹配，搜「赘婿」返回 1608 条，真正相关的只有 31 条 |
| 快照存 JSON 文件 | 数据量小，`cp` 一个文件就是备份，不引入数据库依赖 |
| 首次运行只建基线 | 否则第一次跑就会把搜到的几十条历史资源全建成任务，瞬间灌满 qas |
| 建任务只传三个必填字段 | qas 会自动补 `addition`；多余字段（尤其 `runweek: null`）会引发执行期 TypeError |

## 前置依赖（本仓库不含搜索服务）

本仓库只是一层胶水，**它自己不会搜索、不会转存、也不会发消息**。用之前先准备好：

| 组件 | 作用 | 是否必需 |
|---|---|---|
| [PanSou](https://github.com/fish2018/pansou) | 搜索网盘资源，仓库内置客户端（`search.sources=["pansou"]`） | **必需**（或可连公共实例 `https://so.252035.xyz`） |
| 夸克 cookie | 只能自己提供：搜索时探测分享是否失效、转存、追更都靠它 | **必需**，填进 `search.quark_cookie`，见下文 |
| [quark-auto-save](https://github.com/Cp0204/quark-auto-save)（qas） | 旧方案：搜索 + 建转存任务 + 真实转存 | 可选，只有 `save.engine="qas"` 或 `search.sources` 含 `qas` 时才需要 |
| AstrBot | 通知通道（`POST /api/v1/im/messages`），也是微信指令的宿主 | **必需**（不用通知可关掉 `notify.enabled`，只留日志） |
| CloudSaver | 备选搜索源 | 可选，默认关闭，需某个监听项写 `"source": "cloudsaver"` |

`config.example.json` 里的 `example.com` 全是占位符，装完必须换成你自己的地址，
否则连不上；`install.sh` 检测到占位符未改会直接拒绝安装定时任务。

## Web UI（可选）
安装可选依赖后，可以在同一个进程里同时跑 FastAPI 管理页面和现有微信 IM 服务：

```bash
python -m pip install "fastapi>=0.110" "uvicorn>=0.27"
python serve.py web --config config.json --host 127.0.0.1 --port 8765
```

浏览器打开 `http://127.0.0.1:8765/`：

- **首次打开**是「初始化管理员账号」页，填一个用户名和密码（密码至少 6 位，需二次确认），
  提交即创建账号并直接登录。
- **之后**打开是「账号登录」页，用账号密码登录即可。会话写在 HttpOnly cookie `csw_session` 里
  （7 天有效，`SameSite=Lax`），浏览器不保存密码，也不用再往地址栏塞令牌。
- 右上角有「退出」按钮，退出会作废当前会话；在页面里改密码会作废该账号的其他会话。
- 同一 IP 5 分钟内连续 5 次密码错误会被临时拒绝（429），防暴力破解。

账号数据默认存在 `config.json` 同级的 `data/web_auth.json`，密码用 PBKDF2-HMAC-SHA256
（200000 轮 + 随机盐）存哈希，文件权限 0600，**不含明文**。删掉这个文件就回到「首次初始化」状态。

`WEB_TOKEN` / `--token` 仍然可用，但降级为**脚本和自动化的直连方式**：带上
`Authorization: Bearer <token>` 的请求会被当作内部主会话（origin 记为 `web:master`），
适合 curl、定时任务；日常用浏览器不需要它。不设置令牌也能启动 Web UI。

FastAPI/uvicorn 是**可选依赖**：安装前 `serve.py` 的 `bind/list/run` 等命令不受影响；
Web UI 只在本机测试环境中按可选依赖跳过测试，不影响其他功能。

页面分六个标签：
- 模型配置：选择主流厂商预设，填写 API Key，支持 OpenAI 兼容端点、保存和测试连接；Key 只显示前后各 4 位。
- 微信绑定：后台扫码、二维码展示、配对码提交、状态查询、账号列表与解绑；二维码 5 分钟有效，同时只允许一个绑定任务。
- 搜索转存：按片名搜索豆瓣信息和夸克资源，展示标题、年份、评分、海报和链接，可按序号转存。
- 追更：增删改关键词、保存路径、来源与每轮上限，并展示 StateStore 快照统计。
- 网盘管理：白名单目录浏览、分享、移动、重命名和删除。
- 设置：配置 pansou 搜索源地址与超时、qas 追更凭据、夸克网盘 cookie，并可一键校验夸克登录是否有效；密码/令牌/cookie 只回显首尾掩码，输入框留空表示不修改。CloudSaver 已从设置页下线（它的搜索靠 Telegram 频道抓取，国内不可用），qas 也不再作为搜索源，仅用于追更任务与提供夸克 cookie。

**删除安全设计**：`/api/drive/delete` 只按登录会话（或 token 主会话）把待删项写入内存 pending 状态（10 分钟过期），
绝不直接调用删除；前端必须再次确认，`/api/drive/delete/confirm` 才会执行 `delete_sync` 把文件移入夸克回收站，
`/api/drive/delete/cancel` 只清除 pending。所有路径都先经过 `config.manage.roots` 白名单校验，
白名单根目录本身禁止删除。

## 快速开始

```bash
python -m pip install -r requirements.txt

cp config.example.json config.json
# 编辑 config.json，填 qas token、AstrBot api_key / umo、要追的关键词

python watcher.py --dry-run    # 先看会发生什么，不写任何东西
python watcher.py              # 首次运行会自动建基线，不建任务
python watcher.py              # 第二次开始，发现新资源就建任务并通知
python watcher.py --list       # 查看快照统计
```

## 配置说明

```jsonc
{
  "qas": {
    "base_url": "https://qs.example.com",   // quark-auto-save 地址
    "token": "..."                           // WebUI「系统配置 → API」里的 Token
  },
  "cloudsaver": {
    "enabled": false,                        // 备选搜索源，默认关闭
    "base_url": "https://cloud.example.com",
    "username": "",                          // CloudSaver 账号
    "password": ""                           // 建议改用环境变量 CLOUDSAVER_PASSWORD
  },
  "notify": {
    "enabled": true,
    "base_url": "https://bot.example.com",   // AstrBot 地址
    "api_key": "abk_xxx",                    // AstrBot OpenAPI Key，需要 im scope
    "umo": "weixin_personal_suvy:FriendMessage:xxxx@im.wechat"
  },
  "filter": {
    "require_title_match": true,             // 标题必须含关键词
    "max_age_days": 60,                      // 只看最近 N 天发布的，0 表示不限
    "dedupe_by_title": true                  // 同名资源只留最新一条
  },
  "watch": {
    "task_enddate_days": 30,                 // 任务到期日；0 表示永不过期
    "state_file": "data/state.json",
    "items": [
      {
        "keyword": "赘婿",
        "save_path": "/来自：分享/影视",      // 保存根目录（夸克网盘路径），不要带结尾斜杠
        "source": "auto",                    // auto 跟随 search.sources（推荐）| pansou | qas | cloudsaver
        "max_new_per_run": 3,                // 每轮最多建几个任务，防止一次灌爆
        "enabled": true
      }
    ]
  }
}
```

### UMO 怎么填

AstrBot 的会话地址，格式 `bot_id:MessageType:user_id`。

- **第一段必须是 bot_id**（如 `weixin_personal_suvy`、`娃哈哈`），不是适配器类型名（写 `weixin_oc` 会报 `Bot not found`）
- 个人微信：`weixin_personal_suvy:FriendMessage:<openid>@im.wechat`
- QQ 群：`娃哈哈:GroupMessage:<group_openid>`
- 拿法：AstrBot WebUI 左侧「会话」页面直接可复制

### 环境变量覆盖

凭证可以只放在环境里，不进配置文件：

| 变量 | 覆盖项 |
| --- | --- |
| `QAS_BASE_URL` / `QAS_TOKEN` | `qas.base_url` / `qas.token` |
| `QUARK_COOKIE` | `search.quark_cookie`（夸克 cookie，也可以直接写进配置文件） |
| `CLOUDSAVER_PASSWORD` | `cloudsaver.password` |
| `ASTRBOT_API_KEY` / `ASTRBOT_UMO` | `notify.api_key` / `notify.umo` |

### 夸克 cookie 填在哪（三处入口，优先级从高到低）

搜索探测、转存、追更都要用同一份夸克 cookie，按你的使用方式选一处填即可：

| 入口 | 适用场景 | 怎么填 |
| --- | --- | --- |
| **AstrBot WebUI → 插件 → CloudSaver 追更 → `quark_cookie`** | 用 AstrBot 当微信宿主（推荐，填完保存即生效） | 登录 `pan.quark.cn`，开发者工具里复制整段 Cookie 粘进那个多行输入框 |
| `config.json` 的 `search.quark_cookie` | 不走 AstrBot、只用命令行 / cron 追更 | 直接编辑文件，或用下面的脚本 |
| 环境变量 `QUARK_COOKIE` | 容器化部署，凭证不进配置文件 | `QUARK_COOKIE="..." ./deploy/run.sh` |

WebUI 里那一栏**优先于** `config.json`；都为空时才回落到 qas 取 cookie（旧方案）。

同一个面板里还有 **`pansou_base_url`**（搜索服务地址），规则一样：填了就以 WebUI 为准，
留空用 `config.json` 的 `search.pansou_base_url`，再空用环境变量 `PANSOU_BASE_URL`。
自建的填 `http://127.0.0.1:8888` 这类地址，没有自建可以填公共实例 `https://so.252035.xyz`。

cookie 过期时的症状：搜索结果全部标「失效」、或转存报分享解析失败。改文件的话用脚本最省事：

```bash
python deploy/update-cookie.py                 # 从现有 qas 配置里抄一份
python deploy/update-cookie.py --string "..."  # 或直接粘浏览器里复制的 cookie
python deploy/update-cookie.py --check         # 只看当前有没有、指纹对不对
python deploy/update-cookie.py --verify        # 用夸克接口验证这份 cookie 还能用
```

脚本只打印长度和 sha256 指纹；写文件是**原地覆写同一个 inode**，所以 `docker-astrbot`
的读权限（ACL）不会被弄丢——用临时文件 rename 会丢，别改那样。

### qas 现在还剩什么用

转存默认已改成直连夸克（`save.engine = "quark"`），qas **不再**用来建追更任务。
它现在只剩两件事：

1. **当 cookie 供应商**。`search.quark_cookie` 为空时会回落到 qas 接口取 cookie，
   而 qas 会自己续期——这是它现在最大的价值。所以 `config.json` 里的 `qas` 段
   **不要删**，除非你已经把 cookie 固化进 `search.quark_cookie` 或 `QUARK_COOKIE`。
2. **跑它自己的任务**。你手动加进 qas 的固定分享链接追更（`quark_config.json` 里的
   `tasklist`）还是它在管，按它自己的 crontab 跑，跟本项目互不干扰。

**关于重复推送**：qas 自带 Server酱 / Push 通道（`push_config.PUSH_KEY`），本项目的
`notify` 走 AstrBot 推微信，两套互相独立。只要**同一部剧不要既在 qas 的 tasklist 里、
又在 watch 关键词里**，就不会重复；一旦重叠，就会转存两份、通知两条。想彻底避开就
只用一边管：要么把它从 watch 关键词里拿掉，要么把那条任务从 qas 里删掉。

## 基线机制（重要）

第一次扫某个关键词时，**只记录快照，不建任务**：

```
第一次:  搜索 31 条 → 全部记为 baseline → 建 0 个任务
第二次:  搜索 31 条 → 都是老朋友 → 建 0 个任务
第 N 次: 搜索 33 条 → 多出 2 条 → 建 2 个任务 + 推微信
```

想跳过这个保护、立刻把现有结果建成任务：

```bash
python watcher.py --force
```

⚠️ `--force` 会按 `max_new_per_run` 建任务，不会一次全建，但仍然建议先 `--dry-run` 看一眼。

## 不用 AstrBot：个人微信直连（iLink）

只想装这一个项目、**不装 AstrBot 也不用企业微信**，用个人微信直接发指令：仓库自带的
`serve.py` 就是宿主，扫码绑定你自己的微信后常驻即可，指令走的是同一套路由
（「我想看赘婿」「保存 3」「清理垃圾文件」都支持）。

1. 打开 `config.json`，把 `im.enabled` 改成 `true`（`base_url` 默认
   `https://ilinkai.weixin.qq.com`，`accounts_file` 默认 `data/im_accounts.json`；
   `allow_from` 留空表示不限制谁能用）：

   ```json
   "im": { "enabled": true, "base_url": "https://ilinkai.weixin.qq.com" }
   ```

2. 扫码绑定：

   ```bash
   python serve.py bind
   ```

   终端会打印二维码图片路径（`data/bind-qr.png`）、可直接扫的终端二维码、以及原始 URL，
   用手机微信扫任意一种，5 分钟内有效。绑定信息会存进 `accounts_file`。

3. 看账号 / 发测试消息：

   ```bash
   python serve.py list                                  # 列出已绑定账号的 bot_id
   python serve.py test <bot_id> --text "测试一下"        # 给这个账号自己发一条
   ```

4. 常驻接收指令：

   ```bash
   python serve.py run
   ```

   开机自启用 systemd（路径按你的实际位置改）：

   ```ini
   [Unit]
   Description=CloudSaver-Bot IM service
   After=network-online.target

   [Service]
   WorkingDirectory=/volume1/docker/CloudSaver-Bot
   ExecStart=/volume1/docker/CloudSaver-Bot/.venv/bin/python serve.py run --config /volume1/docker/CloudSaver-Bot/config.json
   Restart=always

   [Install]
   WantedBy=multi-user.target
   ```

> ⚠️ 个人微信通道（iLink）走的是微信官方开放能力，但仍有账号风控风险，建议用**小号**试。

### LLM 管家（自然语言优先）

配置好 LLM 后，直接在微信里说话就行，不用记斜杠指令。命令没接住的普通聊天会交给大模型，
它可以通过工具直接帮你搜片、转存、浏览网盘、分享、移动、重命名、追更、发起删除——
把小号微信变成夸克网盘管家。常用中文快捷词也可以直接发：`目录`、`追更列表`、`追更状态`、`清理`、`取消`。

```json
"llm": {
  "enabled": true,
  "base_url": "https://api.example.com/v1",
  "api_key": "sk-REPLACE_ME",
  "model": "example-model",
  "max_tool_rounds": 4
}
```

- `base_url` 是 OpenAI 兼容端点（不带 `/v1` 会自动补）；任何支持
  function calling 的服务商都可以。未配置或调用失败时自动降级为普通回复。
- 会话记忆按聊天对象保留最近 10 轮，10 分钟无活动即过期，纯内存、重启即清。

**工具清单（13 个）**：`search_resource`（搜夸克资源）、`save_resource`（按序号转存）、
`list_drive`（列网盘目录）、`share_file`（创建分享链接）、`request_delete`（发起删除）、
`list_watch` / `add_watch` / `remove_watch` / `run_follow`（追更列表、添加、移除、立即执行）、
`move_file` / `copy_file` / `rename_file`（移动、复制、重命名）、`scan_junk`（只读扫描垃圾）。

**删除必须二次确认**：模型没有任何直接删除的工具，它只能发起 `request_delete`；
你回复「确认删除」才会真正执行（文件进夸克回收站），「取消删除」放弃，
待确认状态 10 分钟过期。`origin` 由服务端强制注入并覆盖模型传参，
模型无法伪造别人的会话来确认删除。

**批量清理**：`scan_junk` 只读，不会删除文件；要清理时说「清理网盘垃圾」走命令链路，
扫描完成后再回「确认清理」执行。

### 个人微信服务（systemd）

在 NAS（Debian 12 / systemd 252）上建议直接用仓库自带的 unit 常驻，开机自启，
进程崩了 5 秒内自动拉起：

```bash
sudo cp deploy/cloudsaver-im.service /etc/systemd/system/ && sudo systemctl daemon-reload && sudo systemctl enable --now cloudsaver-im.service
```

先停掉以前用 `setsid nohup` 手工起的旧进程，避免两个进程抢同一条消息游标：

```bash
pkill -f '[s]erve.py run'
```

> ⚠️ 别写成 `pkill -f "serve.py run"`：`[s]` 这个写法是为了避免匹配到包含该
> 字符串的自身 shell 命令行，否则会把当前 shell 一起杀掉。

看状态 / 日志：

```bash
systemctl status cloudsaver-im
journalctl -u cloudsaver-im -f
```

日志同时落在 `logs/im-service.log`（由 systemd 的 `append:` 写入）。

> ⚠️ unit 里硬编码了小号 `--bot 4106a43aadbf@im.bot`，因为 `data/im_accounts.json`
> 里还有 AstrBot 正在用的主号 `6ef9cbae6375@im.bot`，两个进程不能同时拉同一个 bot。
> 将来主号从 AstrBot 迁出后，删掉 unit 里的 `--bot ...` 参数即可让服务跑全部账号；
> 换绑新号时也要同步改这里。

## 部署到 NAS（推荐用一键脚本）

适用飞牛 / 群晖 / Debian 系 NAS，不需要容器。

```bash
cd /volume1/docker/CloudSaver-Bot        # 换成你实际的路径
bash deploy/install.sh                   # 建 venv、装依赖、生成 config、装 cron
```

脚本第一次运行会生成 `config.json` 后停下。填好里面的 `qas.base_url`（**你自己部署的**
quark-auto-save 地址）、`qas.token`、`notify.base_url` / `notify.api_key` / `notify.umo`、
`watch.items` 后**再跑一次** `install.sh`，它才会安装定时任务（默认每天 09:00 / 21:00）。
`config.json` 里还留着 `example.com` 占位符时，脚本会拒绝继续。

改时间用环境变量：`CSB_HOUR="8,20" bash deploy/install.sh`。

验证与排障：

```bash
.venv/bin/python watcher.py --dry-run    # 看会建什么任务
.venv/bin/python watcher.py --list       # 看快照统计
tail -f logs/cron.log                    # 看定时运行日志
```

`deploy/run.sh` 用 `flock` 防止上一轮没跑完就被再次触发；日志已由 cron 行重定向到 `logs/cron.log`。

### systemd timer（备选，无 crontab 的系统）

把 `deploy/cloudsaver-bot.service` 和 `deploy/cloudsaver-bot.timer` 里的
`/opt/CloudSaver-Bot` 全部替换成实际路径，再：

```bash
sudo cp deploy/cloudsaver-bot.* /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now cloudsaver-bot.timer
systemctl list-timers cloudsaver-bot.timer
```

timer 默认每天 09:00 / 21:00，带 2 分钟随机延迟，错过的任务开机后补跑。

### 手动 cron

```cron
0 9,21 * * * /path/to/CloudSaver-Bot/deploy/run.sh >> /path/to/CloudSaver-Bot/logs/cron.log 2>&1
```

## AstrBot 插件（微信 / QQ 指令）

`astrbot-plugin/` 目录是 AstrBot 插件，让用户能在微信 / QQ 里直接下指令。

**安装（推荐，一条命令）**：

```bash
bash deploy/install-plugin.sh                      # 自动探测 AstrBot 数据目录
bash deploy/install-plugin.sh --dry-run            # 只打印会做什么
bash deploy/install-plugin.sh --astrbot-data /path/to/astrbot/data   # 探测不到时指定
bash deploy/install-plugin.sh --no-reload          # 装完不重载，自己去 WebUI 点
```

脚本会依次：备份旧插件 → 复制 `astrbot-plugin/` 到 `<data>/plugins/cloud_saver_watch/` →
把 `repo_path` 写进 `<data>/config/cloud_saver_watch_config.json` → 清 `__pycache__` →
调用 AstrBot 的 `/api/v1/plugins/reload`。可重复执行，每次都会先备份到 `<data>/plugin-backups/`。

**手动安装**（脚本不适用时）：把整个 `astrbot-plugin/` 目录复制到
`<AstrBot>/data/plugins/cloud_saver_watch/`，在 WebUI 插件页重载；到插件配置里填
`repo_path` = **CloudSaver-Bot 仓库的绝对路径**（该目录下要有 `config.json` 和 `csw/`），
保存并关闭后**再重载一次**。

### 指令

> 日常优先直接说中文（见上文「LLM 管家」）；下面的斜杠指令是兼容旧用法的快捷方式。

| 指令 | 作用 |
| --- | --- |
| `目录` / `追更列表` / `追更状态` / `清理` / `取消` | 中文快捷词，不用加斜杠 |
| `/搜索 关键词` | 搜索资源并显示前 8 条分享链接 |
| `/保存 夸克分享链接 [任务名]` | 创建 qas 任务并请求立即执行 |
| `/追更 关键词` | 立即搜索并为未建过任务的新资源建 qas 任务（受 `max_new_per_run` 限流） |
| `/追更列表` / `/追更状态` | 列出监听词 / 查看基线、已建、待建、失败数量 |
| `我想看 片名` | 交互搜片：豆瓣海报 + 评分 + 最多 6 条按相关度排序的夸克资源 |
| `1` / `2`… | 保存上一条搜索结果里的第 N 条；`/取消` 退出 |
| `/目录 [路径或短名] [页码]` | 浏览网盘目录，每页 30 项，序号是**全量序号** |
| `下一页` / `上一页` / `第 3 页` | 翻页（搜片结果与目录视图都支持） |
| `/新建 名字` | 在当前目录下建子目录 |
| `/移动 源 到 目标` | 支持 `1,3`、`1-5`、`*.mp4`、真实文件名（含空格）、短名目录 |
| `/复制 源 到 目标` | 同上，不删除源 |
| `/重命名 序号 新名字` | 重命名当前视图里的第 N 项 |
| `/确认操作` / `/取消操作` | 移动/复制/重命名的两段式确认，5 分钟内有效 |
| `/归位` → `/确认归位` | 把根目录散落的视频连同 `.nfo`、海报归入同名目录 |
| `/清理` → `/确认清理` | 扫描并删除 `.nfo`/`.url`/`.log` 等垃圾文件 |

底层 `QuarkDrive` 另提供 `delete()` / `delete_sync()`（删除到回收站，异步任务可等待）
和 `share()`（创建永久分享并返回 `ShareResult`，含分享链接、提取码、标题、share_id）。

安全边界：所有写操作只允许在 `manage.roots` 白名单内；不能把目录移进自己的子目录；
`清空/删除/格式化 整个网盘` 这类指令直接拒绝。

插件和 cron watcher **共用同一份快照**（`data/state.json`），所以两边不会重复建任务。
关键词必须先写进 `config.json` 的 `watch.items`，插件才接受它——这是为了防止有人随便发个词就灌一堆任务。
`/搜索` 可搜索任意关键词；`/保存` 面向夸克链接，按 `watch.items` 第一项的保存目录保存（没有监听项时保存到根目录下的同名文件夹）。

## 命令行

| 参数 | 作用 |
| --- | --- |
| `--dry-run` | 只打印将要做的事，不建任务、不发通知、不写状态文件 |
| `--force` | 跳过首次运行的基线保护 |
| `--keyword 赘婿` | 只跑指定关键词 |
| `--list` | 打印快照统计（总数 / 已建 / 基线 / 待建 / 失败） |
| `-v` | 打印调试日志 |

退出码：`0` 正常，`1` 有失败项，`2` 配置错误，`3` 未预期异常。

## 已知限制

- **搜索质量取决于聚合源。** qas 的 `/task_suggestions` 实测走 PanSou，是泛匹配；标题过滤是必要手段，不是可选项。
- **同标题换链接会触发新任务。** 快照同时比较标题和链接指纹：同标题、同链接会去重，同标题换了分享链接（如作者重发）会识别为新资源并新建任务；每个新链接都可能增加 qas 任务。
- **任务会累积。** 默认给任务设 30 天到期日，但没有自动清理。定期用 `--list` 看 `created` 数量，必要时在 qas WebUI 手动清理。
- **CloudSaver 源未经生产验证。** `/api/search` 的结构是从线上前端 JS 里逆出来的，字段解析写了多候选容错，但没在真实登录态下跑过完整链路。
- **凭证风险。** qas 的 `/data` 接口会返回夸克 cookie 原文，AstrBot 的 `bot` scope 会返回 QQ AppSecret 和微信 token。`config.json` 已在 `.gitignore` 里，别提交。

## 目录结构

```
CloudSaver-Bot/
├── watcher.py          主程序：搜索 → diff → 建任务 → 通知
├── csw/
│   ├── config.py       配置加载（JSON + 环境变量覆盖 + 脱敏视图）
│   ├── models.py       统一的资源条目模型
│   ├── qas.py          quark-auto-save 客户端
│   ├── cloudsaver.py   CloudSaver 客户端（备选源）
│   ├── notify.py       AstrBot 通知客户端
│   ├── store.py        快照存储（原子写）
│   └── utils.py        分享码提取、文件名清洗
├── config.example.json
├── data/               快照（gitignore）
└── logs/
```

## 许可

本仓库只通过 HTTP 接口调用 quark-auto-save 与 CloudSaver，不修改也不内嵌它们的代码。
注意 qas 本身是 AGPL-3.0：若你修改 qas 源码并对公网提供服务，需要开源你的修改。
