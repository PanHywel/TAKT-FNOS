#!/bin/bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
WWW_DIR="${1:-$ROOT_DIR/fnos/takt/app/www}"
if [ ! -d "$WWW_DIR" ]; then
    echo "WWW_DIR not found: $WWW_DIR" >&2
    exit 1
fi
WWW_DIR="$(cd "$WWW_DIR" && pwd)"

TMP_DIR="$(mktemp -d)"
SOCK="$TMP_DIR/app.sock"
SERVER_LOG="$TMP_DIR/server.log"
SERVER_SCRIPT="$ROOT_DIR/fnos/takt/app/server.py"
SERVER_PID=""

cleanup() {
    if [ -n "$SERVER_PID" ] && kill -0 "$SERVER_PID" 2>/dev/null; then
        kill -TERM "$SERVER_PID" 2>/dev/null || true
        wait "$SERVER_PID" 2>/dev/null || true
    fi
    rm -rf "$TMP_DIR"
}
trap cleanup EXIT

GATEWAY_PREFIX="/app/takt" WWW_DIR="$WWW_DIR" SOCKET_PATH="$SOCK" \
    python3 "$SERVER_SCRIPT" > "$SERVER_LOG" 2>&1 &
SERVER_PID=$!

for _ in $(seq 1 100); do
    if [ -S "$SOCK" ]; then
        break
    fi
    if ! kill -0 "$SERVER_PID" 2>/dev/null; then
        echo "server exited early:" >&2
        cat "$SERVER_LOG" >&2
        exit 1
    fi
    sleep 0.05
done
if [ ! -S "$SOCK" ]; then
    echo "server socket not ready: $SOCK" >&2
    cat "$SERVER_LOG" >&2
    exit 1
fi

http_code() {
    local path="$1"
    curl --silent --path-as-is --unix-socket "$SOCK" -o /dev/null -w '%{http_code}' \
        "http://localhost${path}"
}

expect_code() {
    local path="$1" expected="$2" actual
    actual="$(http_code "$path")"
    if [ "$actual" != "$expected" ]; then
        echo "FAIL: GET $path expected $expected, got $actual" >&2
        exit 1
    fi
    echo "ok: GET $path -> $actual"
}

expect_code "/app/takt/" 200
expect_code "/app/takt" 302
expect_code "/app/takt/builder" 200
expect_code "/app/takt/sw.js" 200
expect_code "/app/takt/assets/missing.js" 404
expect_code "/app/takt/../manifest" 404

shopt -s nullglob
assets=("$WWW_DIR"/assets/*.js)
shopt -u nullglob
if [ "${#assets[@]}" -eq 0 ]; then
    echo "FAIL: no built JS asset found under $WWW_DIR/assets" >&2
    exit 1
fi
asset_rel="${assets[0]#"$WWW_DIR"/}"
expect_code "/app/takt/$asset_rel" 200

echo "Smoke test passed for $WWW_DIR"