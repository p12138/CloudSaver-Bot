#!/bin/sh
set -e

# 没有 config.json 就先给一份模板，服务能起来，Web UI 里再慢慢改
if [ ! -f /app/config.json ] && [ -f /app/config.example.json ]; then
    cp /app/config.example.json /app/config.json
    echo "[entrypoint] 已用 config.example.json 生成 config.json，记得填 cookie 和通知地址"
fi

mkdir -p /app/data /app/logs

# 容器内必须监听 0.0.0.0，否则宿主机端口映射不进来
set -- web --config /app/config.json --host 0.0.0.0 --port 8790
if [ -n "${CS_BOT_ID:-}" ]; then
    oldifs=$IFS
    IFS=','
    for bot in $CS_BOT_ID; do
        set -- "$@" --bot "$bot"
    done
    IFS=$oldifs
fi

exec python serve.py "$@"
