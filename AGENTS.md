# AGENTS.md — CloudSaver-Bot
## 跨项目铁律（2026-12-25 用户明确要求写入，最高优先级）

- **没有用户明确命令，绝不擅自推真机**：禁止自行 `adb install` / `adb push` / 往手机装包 / 跑 monkey 或任何真机操作，除非用户在本轮明确说「推真机」「装机」「推真机测试」。
- **老规矩流程**：改 UI 先出 / 更新 **HTML** 给用户确认 → 确认后落 RN 并只做本地 `tsc` / 单测 / 本地打包验证（不碰真机）→ 等用户明确下推真机命令才上真机。
- 同样不擅自 git commit / push / 发布。多义词先问清再动手。

本文件是给在本机执行任务的 AI 代理（Codex 等）的硬约束。**先读完再动手，违反这些约束会直接卡住。**

## 0. 30 秒速览

- 系统是 **Windows 11 + PowerShell 5.1**，不是 Linux/bash。命令由单次 `exec_command` 执行，**没有 `apply_patch` 工具**。
- 改文件只有一种可靠方式：**PowerShell here-string + `[IO.File]::WriteAllText`**（见 §2）。
- 仓库路径含中文（`H:\个人\项目\CloudSaver-Bot`），**命令里不许出现中文绝对路径**。
- 验收唯一标准：`python -m unittest discover -s tests` 全绿（当前 259 项）。

## 1. 环境事实（别去验证，直接信）

| 项 | 值 |
| --- | --- |
| Shell | PowerShell 5.1，编码默认 GBK/ASCII |
| Python | `python` → 3.13，已装 `requests` / `httpx` / `Pillow` / `qrcode` |
| 测试框架 | 只有 `unittest`，**没有 pytest** |
| 工作目录 | 默认已是仓库根，直接用相对路径即可 |

**不要做的事（每条都在以前的会话里浪费过 10 分钟以上）：**

1. **不要找 `apply_patch`。** 本机 PATH 上没有可用的 `apply_patch`，内置提示词里那个工具在这里不存在。不要 `where apply_patch`、不要 `Get-ChildItem` 递归搜、不要读 `~/.codex`（那目录是 Codex 自己的运行时，读了也没用）。
2. **命令里不要出现含中文的绝对路径。** `H:\个人\...` 经过 PowerShell/cmd 后常被转成 `H:\??\...`，必然 ENOENT。用相对路径；必须先切目录就 `Set-Location` 一次。
3. **不要用管道喂 Python：** `@'...'@ | python -`、`echo ... | python` 会把中文变成 `?`（按系统代码页编码）。要跑脚本就先落盘再执行（§2.2）。
4. **不要 `pip install`。** 依赖已就绪。真缺库就停下来在结果里说明，让人决定。
5. **不要进交互式会话**（`python` 裸跑、`more`、分页器、任何等输入的命令）。非交互环境下会一直挂着直到超时。
6. **不要 `git commit` / `git push` / `git reset` / `git checkout`。** 版本操作由人来做。

## 2. 改文件（照抄模板）

### 2.1 整文件写入 —— 默认用这个

```powershell
$c = @'
<这里是文件全文>
'@
[IO.File]::WriteAllText('csw\example.py', $c, (New-Object System.Text.UTF8Encoding($false)))
```

规则：
- 结束标记 `'@` 必须**顶格在第 0 列**，前面不能有空格。
- 用**单引号** here-string（`@'`）：不做变量展开，代码里的 `$x`、`$(...)` 原样保留。
- 永远写 `UTF8Encoding($false)`（无 BOM）。带 BOM 会让 Python 源码/JSON 解析出问题。
- 换行用 `\n` 还是 `\r\n` 都行，Python 能处理；但**不要混用**。

改几行也要整文件覆写——文件超过约 400 行时才用 §2.2。

### 2.2 大文件精确改动 —— 落临时脚本再跑

先写一个一次性脚本，再执行它。中文全程留在 UTF-8 文件里，不经命令行。

```powershell
$s = @'
# -*- coding: utf-8 -*-
import io
p = r'csw\big_module.py'
s = io.open(p, encoding='utf-8').read()
old = "旧的一行"
new = "新的一行"
assert s.count(old) == 1, ('anchor count', s.count(old))
io.open(p, 'w', encoding='utf-8', newline='\n').write(s.replace(old, new, 1))
print('patched', p)
'@
[IO.File]::WriteAllText("$env:TEMP\patch_1.py", $s, (New-Object System.Text.UTF8Encoding($false)))
python "$env:TEMP\patch_1.py"
```

- **必须写 `assert count == 1`**：锚点不唯一或不存在时立刻失败，不要盲改。
- 一次脚本只改一处；多处锚点就写多条 `assert + replace`，或分次跑。

### 2.3 读文件（别一次全打出来）

```powershell
Get-Content -LiteralPath 'csw\config.py' -TotalCount 60          # 前 60 行
Get-Content -LiteralPath 'csw\config.py' | Select-Object -Skip 120 -First 40   # 120-160 行
Select-String -Path 'csw\*.py' -Pattern 'apply_runtime_overrides' -List        # 搜符号
```

## 3. 项目地图

```
csw/                 核心库（纯 Python，可单测）
  config.py          AppConfig / 配置加载与运行时覆盖
  douban.py          豆瓣元数据（需 UA + Referer）
  card.py            海报卡片合成
  rank.py            搜片相关性排序
  quark_save.py      夸克分享转存（QuarkDrive + QuarkShareProbe）
  store.py           快照存储，version=2，顶层键 keywords
  commands/          指令实现（search / write / netdisk）
  im/qr.py           二维码生成，qrcode 是可选依赖，缺失时返回 None 不抛
astrbot-plugin/      AstrBot 插件壳（main.py + _conf_schema.json）
serve.py             CLI 入口（bind 扫码绑定等）
watcher.py           追更；save_one() 可单测
deploy/              部署脚本（.sh 必须保持 100755）
tests/               单测，python -m unittest discover -s tests
```

配置优先级：**AstrBot WebUI > config.json > 环境变量**。改配置走 `apply_runtime_overrides()`，不要绕过。
插件里所有网络调用必须 `await asyncio.to_thread(...)`，否则阻塞事件循环导致微信侧超时。

## 4. 完成前自检

```powershell
python -m unittest discover -s tests
```

必须在沙箱里也 **259 项全绿、约 2–3 秒**。不要设 `TMP`/`TEMP`，不要把临时
目录指到别处，也不需要任何额外参数。

如果出现成片的 `PermissionError`（`tempfile` / `...\Temp\tmpXXXX` 路径），只有
一个常见原因：`csw/_wincompat.py` 没有生效（`csw/__init__.py` 里 import 它，
它负责把 `tempfile.mkdtemp` 从 `mode=0o700` 改成默认 mode，避免 chmod 重写
DACL 把沙箱令牌挡在外面）。先确认这个 import 还在，再谈别的。

**不要**通过改测试、改业务代码、重定向临时目录来绕过报错——那会把真实问题
藏起来，是本项目历史上浪费最多时间的一类错误。

### 验收

- 单测全绿（259 项），条数不得减少。
- `git status --porcelain` 里只应出现你本来要改的文件。
- 在最终回复里写清楚：改了哪些文件、为什么、测试结果、还有什么没做。
