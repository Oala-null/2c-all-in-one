#!/usr/bin/env bash
# 部署 2c 演示界面到 62（自包含 Mock 演示，端口 8082，Docker nginx）。
# 用法（在 app/ 目录）: bash deploy/deploy.sh
set -euo pipefail
cd "$(dirname "$0")/.."

HOST=admin2@192.168.31.62
DIR=/home/admin2/2c-demo
PORT=8082

echo "→ 构建演示包 (VITE_DEMO_MODE=1：自动演示登录 + 内置示例数据)"
VITE_DEMO_MODE=1 npm run build

echo "→ 推送 dist + nginx.conf 到 62:$DIR"
ssh "$HOST" "mkdir -p $DIR/dist && rm -rf $DIR/dist/*"
tar czf - -C dist . | ssh "$HOST" "tar xzf - -C $DIR/dist"
scp -q deploy/nginx.conf "$HOST:$DIR/nginx.conf"

echo "→ 重启容器"
ssh "$HOST" "docker rm -f 2c-demo 2>/dev/null || true; docker run -d --name 2c-demo --restart unless-stopped \
  -p $PORT:80 \
  -v $DIR/dist:/usr/share/nginx/html:ro \
  -v $DIR/nginx.conf:/etc/nginx/conf.d/default.conf:ro \
  nginx:alpine"

echo "✓ 已部署: http://192.168.31.62:$PORT"
