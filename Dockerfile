FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    TZ=Asia/Shanghai

# 海报渲染要中文字体；quark 接口走 https，证书不能少
RUN apt-get update && apt-get install -y --no-install-recommends \
        fonts-noto-cjk \
        ca-certificates \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY serve.py watcher.py ./
COPY csw/ ./csw/
COPY config.example.json ./
COPY deploy/docker-entrypoint.sh ./deploy/docker-entrypoint.sh
RUN chmod +x ./deploy/docker-entrypoint.sh

VOLUME ["/app/data", "/app/logs"]
EXPOSE 8790

ENTRYPOINT ["./deploy/docker-entrypoint.sh"]
