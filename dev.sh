#!/usr/bin/env bash
# Start backend (auto-reload) and Vite dev server together; Ctrl+C stops both.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
BACKEND_PORT=8000
FRONTEND_PORT="${VOWFRAME_WEB_PORT-5173}"

if ! [[ "$FRONTEND_PORT" =~ ^[0-9]{1,5}$ ]] ||
  (( 10#$FRONTEND_PORT < 1 || 10#$FRONTEND_PORT > 65535 )); then
  echo "VOWFRAME_WEB_PORT 必须是 1 到 65535 之间的端口号" >&2
  exit 1
fi
FRONTEND_PORT=$((10#$FRONTEND_PORT))
if (( FRONTEND_PORT == BACKEND_PORT )); then
  echo "前后端不能使用同一个端口：$BACKEND_PORT" >&2
  exit 1
fi
if ! command -v ss >/dev/null; then
  echo "缺少 ss，请安装 iproute2 后再运行开发启动脚本" >&2
  exit 1
fi

if [ ! -x "$ROOT/backend/.venv/bin/uvicorn" ]; then
  echo "缺少后端虚拟环境：backend/.venv（见 backend/README.md）" >&2
  exit 1
fi
if [ ! -d "$ROOT/frontend/node_modules" ]; then
  echo "安装前端依赖…"
  (cd "$ROOT/frontend" && npm install)
fi

release_port() {
  local port="$1" listeners listener signal attempt
  local owner_pattern='\("[^"]*",pid=([1-9][0-9]*),fd=[0-9]+\)'
  local owners_pattern="^${owner_pattern}(,${owner_pattern})*\)[[:space:]]*$"
  local -a pids

  listeners="$(ss -H -ltnp "sport = :$port")" || return 1
  for signal in TERM KILL; do
    [[ -n "$listeners" ]] || return 0
    pids=()
    while IFS= read -r listener; do
      listener="${listener#*" users:("}"
      if ! [[ "$listener" =~ $owners_pattern ]]; then
        echo "端口 $port 已被占用，无法读取监听进程的 PID" >&2
        return 1
      fi
      while [[ "$listener" =~ $owner_pattern ]]; do
        pids+=("${BASH_REMATCH[1]}")
        listener="${listener#*"${BASH_REMATCH[0]}"}"
      done
    done <<< "$listeners"

    echo "端口 $port 已被占用，向监听进程发送 $signal（PID：${pids[*]}）"
    kill -s "$signal" "${pids[@]}" 2>/dev/null || true
    for ((attempt = 0; attempt < 20; attempt++)); do
      sleep 0.1
      listeners="$(ss -H -ltnp "sport = :$port")" || return 1
      [[ -n "$listeners" ]] || return 0
    done
  done

  echo "端口 $port 未能释放，请检查占用进程和权限" >&2
  return 1
}

release_port "$BACKEND_PORT"
release_port "$FRONTEND_PORT"

cleanup() {
  trap - INT TERM EXIT
  kill 0 2>/dev/null || true
}
trap cleanup INT TERM EXIT

(cd "$ROOT/backend" && exec .venv/bin/uvicorn app.main:app \
  --host 127.0.0.1 --port "$BACKEND_PORT" --reload --reload-dir app) &
(cd "$ROOT/frontend" && exec npx vite) &

echo "前端：http://localhost:$FRONTEND_PORT   后端：http://127.0.0.1:$BACKEND_PORT   按 Ctrl+C 全部停止"
# Exit as soon as either process dies, so a crashed backend is not hidden.
wait -n
