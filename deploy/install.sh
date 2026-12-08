#!/usr/bin/env bash
# CloudSaver-Bot 一键部署（飞牛 / 群晖 / Debian 系 NAS 通用）
# 用法：在仓库根目录执行  bash deploy/install.sh
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

echo "=========================================="
echo " CloudSaver-Bot 部署"
echo " 目录: $ROOT"
echo "=========================================="

# ---------- 1. Python ----------
if ! command -v python3 >/dev/null 2>&1; then
  echo "[错误] 找不到 python3。飞牛可在 应用中心 装 Python3，或 apt install python3 python3-venv"
  exit 1
fi
echo "[1/5] Python: $(python3 --version)"

# ---------- 2. 虚拟环境 ----------
if [ ! -x "$ROOT/.venv/bin/python" ]; then
  echo "[2/5] 创建虚拟环境 .venv ..."
  python3 -m venv "$ROOT/.venv" || {
    echo "[错误] venv 创建失败，Debian 系需 apt install python3-venv"
    exit 1
  }
else
  echo "[2/5] 虚拟环境已存在，跳过"
fi

# ---------- 3. 依赖 ----------
echo "[3/5] 安装依赖 ..."
PIP_INDEX="${PIP_INDEX_URL:-https://pypi.tuna.tsinghua.edu.cn/simple}"
"$ROOT/.venv/bin/pip" install -q --index-url "$PIP_INDEX" -r "$ROOT/requirements.txt" || \
  "$ROOT/.venv/bin/pip" install -q -r "$ROOT/requirements.txt"

# ---------- 4. 配置 ----------
mkdir -p "$ROOT/data" "$ROOT/logs"
if [ ! -f "$ROOT/config.json" ]; then
  cp "$ROOT/config.example.json" "$ROOT/config.json"
  cat <<'TIP'
[4/5] 已生成 config.json，但里面的 example.com 全是占位符，必须改成你自己的地址：

  qas.base_url      你【自己部署】的 quark-auto-save 地址（本仓库不提供搜索服务，
                    必须先装 qas 并配好夸克 cookie；装好后在它 WebUI 的「系统配置 → API」
                    里生成 Token，填到 qas.token）
  notify.base_url   你的 AstrBot 地址；不想要通知就把 notify.enabled 改成 false
  notify.api_key    AstrBot WebUI 的 API Key（abk_ 开头）
  notify.umo        收信会话，形如 weixin_personal_xxx:FriendMessage:openid@im.wechat
  watch.items[].save_path   qas 里配置的保存根目录（不要带结尾斜杠）

填好后重新运行本脚本，才会安装定时任务。
TIP
  exit 0
else
  if grep -q "example.com" "$ROOT/config.json"; then
    echo "[4/5] 停止：config.json 里仍有 example.com 占位符，地址还没换成你自己的。"
    echo "      请改 qas.base_url 与 notify.base_url（启用了 cloudsaver 的话一并改它）。"
    echo "      改完再运行本脚本。"
    exit 1
  fi
  echo "[4/5] config.json 已存在，跳过"
fi

# ---------- 5. 定时任务 ----------
HOUR="${CSB_HOUR:-9,21}"   # 默认每天 09:00 和 21:00 各扫一次
CRON_LINE="0 ${HOUR} * * * ${ROOT}/deploy/run.sh >> ${ROOT}/logs/cron.log 2>&1"

echo "[5/5] 安装 cron: $CRON_LINE"
if command -v crontab >/dev/null 2>&1; then
  # 去掉本项目的旧行，避免重复安装
  (crontab -l 2>/dev/null || true) | grep -v "CSB-deploy-run" > "$ROOT/.crontab.new" || true
  # 用标记注释便于识别
  echo "# CSB-deploy-run CloudSaver-Bot watcher" >> "$ROOT/.crontab.new"
  echo "$CRON_LINE" >> "$ROOT/.crontab.new"
  crontab "$ROOT/.crontab.new"
  rm -f "$ROOT/.crontab.new"
  echo "      已安装。当前 crontab："
  crontab -l | grep -A1 "CSB-deploy-run" || true
else
  echo "      [提示] 没找到 crontab，请改用 systemd timer（见 deploy/cloudsaver-bot.timer），"
  echo "      或在 NAS 的定时任务界面里添加上面那条命令。"
fi

echo
echo "完成。验证命令："
echo "  cd $ROOT && .venv/bin/python watcher.py --dry-run"
echo "  cd $ROOT && .venv/bin/python watcher.py --list"
echo "  tail -f $ROOT/logs/cron.log"
