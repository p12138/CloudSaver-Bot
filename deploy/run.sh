#!/usr/bin/env bash
# cron 调用入口：锁定工作目录、加载虚拟环境、防止并发重入
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

# 用 flock 防止上一轮没跑完又被触发（NAS 上搜索可能很慢）
LOCK="$ROOT/data/run.lock"
exec 9>"$LOCK"
if command -v flock >/dev/null 2>&1; then
  flock -n 9 || { echo "[$(date '+%F %T')] 上一轮仍在运行，跳过本次"; exit 0; }
fi

exec "$ROOT/.venv/bin/python" "$ROOT/watcher.py" "$@"
