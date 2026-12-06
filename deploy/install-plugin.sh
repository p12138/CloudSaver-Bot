#!/usr/bin/env bash
# CloudSaver-Bot / AstrBot 插件安装器
#
# 做四件事：
#   1. 找到 AstrBot 的数据目录（自动探测，或 --astrbot-data 指定）
#   2. 把 astrbot-plugin/ 复制成 <data>/plugins/cloud_saver_watch（旧版本先备份）
#   3. 把 repo_path 写进 <data>/config/cloud_saver_watch_config.json
#   4. 清 __pycache__ 并调用 AstrBot 的 reload 接口
#
# 用法：
#   bash deploy/install-plugin.sh                 # 自动探测
#   bash deploy/install-plugin.sh --dry-run       # 只打印会做什么
#   bash deploy/install-plugin.sh --astrbot-data /volume1/docker/astrbot/data
#   bash deploy/install-plugin.sh --no-reload     # 装完不重载（自己去 WebUI 点）
#
# 注意：插件目录里的 main.py 是拷贝，不是软链。以后 git pull 不会自动生效，
#       重新跑一次本脚本即可（可重复执行，幂等）。

set -euo pipefail

PLUGIN_ID="cloud_saver_watch"
SRC_DEFAULT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

REPO=""
ASTRBOT_DATA="${ASTRBOT_DATA:-}"
DRY_RUN=0
DO_RELOAD=1
ASSUME_YES=0

usage() {
  awk 'NR==1{next} /^#/{sub(/^# ?/,""); print; next} {exit}' "${BASH_SOURCE[0]}"
  exit 0
}

while [ $# -gt 0 ]; do
  case "$1" in
    --astrbot-data) ASTRBOT_DATA="${2:-}"; shift 2 ;;
    --repo)         REPO="${2:-}"; shift 2 ;;
    --no-reload)    DO_RELOAD=0; shift ;;
    --dry-run)      DRY_RUN=1; shift ;;
    -y|--yes)       ASSUME_YES=1; shift ;;
    -h|--help)      usage ;;
    *) echo "未知参数: $1（用 --help 看用法）" >&2; exit 2 ;;
  esac
done

REPO="${REPO:-$SRC_DEFAULT}"
REPO="$(cd "$REPO" && pwd)"
SRC="$REPO/astrbot-plugin"

say()  { printf '%s\n' "$*"; }
step() { printf '\n[%s] %s\n' "$1" "$2"; }
die()  { printf '[错误] %s\n' "$*" >&2; exit 1; }

# ---------------------------------------------------------------- 前置检查

[ -f "$SRC/main.py" ] || die "找不到 $SRC/main.py，--repo 指错了？"
[ -f "$REPO/csw/config.py" ] || die "找不到 $REPO/csw/，仓库不完整"
if [ ! -f "$REPO/config.json" ]; then
  say "[警告] $REPO/config.json 不存在。插件能装上，但搜片/追更会失败。"
  say "       先跑 bash deploy/install.sh 生成并填写它。"
fi

# ---------------------------------------------------------------- 找 AstrBot

looks_like_astrbot() {
  [ -d "$1" ] && { [ -d "$1/plugins" ] || [ -f "$1/cmd_config.json" ]; }
}

detect_data_dir() {
  local c
  for c in \
    "/vol1/@appdata/astrbot/data" \
    "/volume1/@appdata/astrbot/data" \
    "/volume1/docker/astrbot/data" \
    "/opt/astrbot/data" \
    "/root/astrbot/data" \
    "$HOME/astrbot/data" \
    "$HOME/AstrBot/data" \
    "/app/data" \
    "/AstrBot/data"
  do
    if looks_like_astrbot "$c"; then echo "$c"; return 0; fi
  done
  return 1
}

step "1/4" "定位 AstrBot 数据目录"
if [ -z "$ASTRBOT_DATA" ]; then
  if ASTRBOT_DATA="$(detect_data_dir)"; then
    say "      自动探测到: $ASTRBOT_DATA"
  else
    say "      没有在常见路径找到 AstrBot 数据目录。"
    if command -v docker >/dev/null 2>&1; then
      containers="$(docker ps --format '{{.Names}}' 2>/dev/null | grep -i astrbot || true)"
      if [ -n "$containers" ]; then
        say "      检测到容器: $(echo "$containers" | tr '\n' ' ')"
        say "      用下面这条查宿主机上的数据目录，再用 --astrbot-data 指定："
        say "        docker inspect -f '{{range .Mounts}}{{.Source}} -> {{.Destination}}{{\"\\n\"}}{{end}}' <容器名>"
        say "      通常把 <宿主机路径>/data 传给 --astrbot-data。"
      fi
    fi
    die "请用 --astrbot-data /path/to/astrbot/data 指定（目录下应有 plugins/）"
  fi
fi
[ -d "$ASTRBOT_DATA" ] || die "目录不存在: $ASTRBOT_DATA"
[ -d "$ASTRBOT_DATA/plugins" ] || die "$ASTRBOT_DATA 下没有 plugins/，这不像 AstrBot 数据目录"
say "      仓库: $REPO"
say "      数据目录: $ASTRBOT_DATA"

DST="$ASTRBOT_DATA/plugins/$PLUGIN_ID"
CFG="$ASTRBOT_DATA/config/${PLUGIN_ID}_config.json"

# 防止把仓库自己当成目标（软链或 --astrbot-data 指错时）
if [ -d "$DST" ] && [ "$(cd "$DST" && pwd -P)" = "$(cd "$SRC" && pwd -P)" ]; then
  die "目标目录就是仓库里的 astrbot-plugin，拒绝覆盖"
fi

if [ "$DRY_RUN" = "0" ] && [ ! -w "$ASTRBOT_DATA/plugins" ]; then
  die "$ASTRBOT_DATA/plugins 当前用户不可写。AstrBot 通常以专用用户运行（如 docker-astrbot），
      请用 sudo -u <该用户> 执行，或用 root 执行本脚本。"
fi

# ---------------------------------------------------------------- 复制插件

step "2/4" "安装插件文件 -> $DST"
if [ "$DRY_RUN" = "1" ]; then
  say "      [dry-run] 会备份旧目录（如有）后复制 $SRC -> $DST"
else
  if [ -d "$DST" ]; then
    # 备份放到 plugins/ 之外，避免 AstrBot 把备份目录也当成插件扫描
    BACKUP_DIR="$ASTRBOT_DATA/plugin-backups/${PLUGIN_ID}-$(date +%Y%m%d-%H%M%S)"
    mkdir -p "$BACKUP_DIR"
    cp -a "$DST/." "$BACKUP_DIR/" 2>/dev/null || true
    if [ ! -f "$BACKUP_DIR/main.py" ]; then
      die "备份旧插件失败（$BACKUP_DIR 里没有 main.py），已中止，原目录未改动"
    fi
    say "      旧版本已备份到: $BACKUP_DIR"
    # 只保留最近 3 份，避免反复更新时堆积
    stale="$(ls -1dt "$ASTRBOT_DATA/plugin-backups/${PLUGIN_ID}-"* 2>/dev/null | tail -n +4 || true)"
    if [ -n "$stale" ]; then
      echo "$stale" | while IFS= read -r old; do rm -rf "$old"; done
      say "      已清理更早的备份（保留最近 3 份）"
    fi
    rm -rf "$DST"
  fi
  mkdir -p "$DST"
  cp -a "$SRC/." "$DST/"
  say "      已复制 $(find "$DST" -type f | wc -l) 个文件"
fi

# ---------------------------------------------------------------- 写 repo_path

step "3/4" "写入 repo_path -> $CFG"
if [ "$DRY_RUN" = "1" ]; then
  say "      [dry-run] 会把 repo_path 设为 $REPO"
else
  mkdir -p "$ASTRBOT_DATA/config"
  PY_JSON="$(command -v python3 || command -v python || true)"
  [ -n "$PY_JSON" ] || die "找不到 python3，无法写入插件配置"
  "$PY_JSON" - "$CFG" "$REPO" <<'PY'
import io, json, sys

path, repo = sys.argv[1], sys.argv[2]
try:
    raw = io.open(path, encoding="utf-8-sig").read()
    data = json.loads(raw) if raw.strip() else {}
except FileNotFoundError:
    data = {}
except ValueError:
    data = {}
if not isinstance(data, dict):
    data = {}
data["repo_path"] = repo
io.open(path, "w", encoding="utf-8", newline="\n").write(
    json.dumps(data, ensure_ascii=False, indent=2) + "\n"
)
PY
  say "      当前内容: $(cat "$CFG" | tr -d '\n' | sed 's/  */ /g')"
fi

# ---------------------------------------------------------------- 清缓存 + 重载

step "4/4" "清理字节码并重载插件"
if [ "$DRY_RUN" = "1" ]; then
  say "      [dry-run] 会删除 __pycache__，然后 POST /api/v1/plugins/reload"
else
  find "$REPO/csw" -name __pycache__ -type d -exec rm -rf {} + 2>/dev/null || true
  find "$DST" -name __pycache__ -type d -exec rm -rf {} + 2>/dev/null || true
  say "      已清理 __pycache__（csw.* 是动态加载的，旧字节码会盖住新代码）"
fi

pick_jwt_python() {
  local c
  local -a candidates=(
    "${ASTRBOT_PYTHON:-}"
    "$ASTRBOT_DATA/../penv/bin/python3"
    "$ASTRBOT_DATA/../venv/bin/python3"
    "$(dirname "${ASTRBOT_DATA/@appdata/@apphome}")/penv/bin/python3"
    "$(command -v python3 2>/dev/null || true)"
  )
  for c in "${candidates[@]}"; do
    [ -n "$c" ] && [ -x "$c" ] || continue
    if "$c" -c "import jwt" >/dev/null 2>&1; then echo "$c"; return 0; fi
  done
  return 1
}

if [ "$DO_RELOAD" = "0" ]; then
  say "      跳过重载（--no-reload）"
elif [ "$DRY_RUN" = "1" ]; then
  say "      [dry-run] 会找 AstrBot 的 python 生成 JWT，再 POST /api/v1/plugins/reload"
elif ! PY="$(pick_jwt_python)"; then
  say "      [提示] 没找到带 PyJWT 的 python，无法自动重载。"
  say "             去 AstrBot WebUI → 插件 → 找到 cloud_saver_watch 点「重载」即可。"
  say "             或用 ASTRBOT_PYTHON=<AstrBot 的 python 路径> 重跑本脚本。"
else
  PORT="$("$PY" -c "
import json,sys
c=json.load(open(sys.argv[1],encoding='utf-8-sig'))
d=c.get('dashboard') or {}
print(d.get('port') or 6185)" "$ASTRBOT_DATA/cmd_config.json" 2>/dev/null || echo 6185)"
  TOKEN="$("$PY" -c "
import json,sys,datetime
import jwt
c=json.load(open(sys.argv[1],encoding='utf-8-sig'))
d=c.get('dashboard') or {}
secret=d.get('jwt_secret')
if not secret:
    sys.exit(4)
exp=datetime.datetime.now(datetime.timezone.utc)+datetime.timedelta(minutes=10)
print(jwt.encode({'username': d.get('username') or 'admin', 'exp': exp}, secret, algorithm='HS256'))
" "$ASTRBOT_DATA/cmd_config.json" 2>/dev/null)" || TOKEN=""

  if [ -z "$TOKEN" ]; then
    say "      [提示] 读不到 dashboard.jwt_secret，跳过自动重载，请去 WebUI 手动重载。"
  else
    CODE="$(curl -s -o /tmp/csb_reload.out -w '%{http_code}' -m 30 \
      -X POST "http://127.0.0.1:${PORT}/api/v1/plugins/reload" \
      -H "Authorization: Bearer $TOKEN" \
      -H "Content-Type: application/json" \
      -d "{\"plugin_id\":\"$PLUGIN_ID\"}" 2>/dev/null || echo 000)"
    if [ "$CODE" = "200" ]; then
      say "      重载成功（HTTP 200，端口 $PORT）"
    else
      say "      重载返回 HTTP $CODE，请去 WebUI 手动确认。响应:"
      sed 's/^/        /' /tmp/csb_reload.out 2>/dev/null | head -5 || true
    fi
    rm -f /tmp/csb_reload.out
  fi
fi

# ---------------------------------------------------------------- 收尾

say ""
say "完成。接下来在微信 / QQ 里发一句："
say "  目录"
say "应当回「/来自：分享/影视（共 N 项 …）」——说明插件拿到了 repo_path 并连上了网盘。"
say ""
say "如果没反应，按顺序查："
say "  1. WebUI 插件列表里 cloud_saver_watch 是否在运行、日志有没有报错"
say "  2. $CFG 里的 repo_path 是否等于 $REPO"
say "  3. 该目录下是否有 config.json 与 csw/（插件按 repo_path 动态加载 csw.*）"
say "  4. 重载会清空内存状态，之前「目录」的视图与待确认的移动都会丢，重新发一次即可"
