#!/bin/bash
# Starts or stops one contender, on the server machine.
#   scripts/server.sh start NAME one|all
#   scripts/server.sh stop
#   scripts/server.sh usage    memory in KiB and CPU time in 1/100 s, for all its processes
set -euo pipefail
cd "$(dirname "$0")/.."
PORT=8000
PIDFILE=build/bench.pid

stop() {
  [ -f "$PIDFILE" ] || return 0
  pid=$(cat "$PIDFILE")
  kill -KILL -- "-$pid" 2>/dev/null || true  # the whole process group
  rm "$PIDFILE"
  for _ in $(seq 100); do kill -0 -- "-$pid" 2>/dev/null || return 0; sleep 0.05; done
  echo "the server did not stop" >&2; exit 1
}

uvicorn() {
  echo "build/venv/$1/bin/uvicorn --app-dir apps/$1 app:app --host 0.0.0.0 --port $PORT
    --workers $workers --loop uvloop --http httptools --no-access-log --log-level warning"
}

start() {
  stop
  ulimit -n 65535
  if [ "$2" = one ]; then workers=1 pin="taskset -c 1"; else workers=$(nproc) pin=; fi
  case "$1" in
    xito) cmd="build/bench-xito $PORT $workers" ;;
    axum) cmd="build/axum/release/bench-axum $PORT $workers" ;;
    starlette-uvicorn) cmd=$(uvicorn starlette) ;;
    starlette-granian) cmd="build/venv/starlette/bin/granian --working-dir apps/starlette --interface asgi
      --host 0.0.0.0 --port $PORT --workers $workers --loop uvloop --http 1 --no-ws --log-level warning app:app" ;;
    fastapi | fastapi-startkit) cmd=$(uvicorn "$1") ;;
    laravel) cmd="env APP_ENV=production APP_DEBUG=false SERVER_HOST=0.0.0.0 SERVER_PORT=$PORT
      TOKIO_WORKER_THREADS=$workers build/laravel/release/bench-laravel serve" ;;
    *) echo "unknown contender: $1" >&2; exit 1 ;;
  esac
  # shellcheck disable=SC2086  # split into words on purpose
  setsid $pin $cmd >build/bench.log 2>&1 </dev/null &
  echo $! >"$PIDFILE"
}

usage() {
  # Pss divides memory that several processes share between them, so it is counted once.
  for pid in $(pgrep -g "$(cat "$PIDFILE")"); do
    cat "/proc/$pid/smaps_rollup"
    sed 's/.*) //' "/proc/$pid/stat"
  done | awk '/^Pss:/ {memory += $2} /^[A-Z] / {cpu += $12 + $13} END {print memory, cpu}'
}

"$@"
