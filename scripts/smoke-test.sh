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

GATEWAY_PREFIX="/app/com.hywel.takt" WWW_DIR="$WWW_DIR" SOCKET_PATH="$SOCK" \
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

header_value() {
    local path="$1" name="$2"
    curl --silent --path-as-is --unix-socket "$SOCK" -D - -o /dev/null \
        "http://localhost${path}" | tr -d '\r' | awk -v name="$(printf '%s' "$name" | tr '[:upper:]' '[:lower:]')" '
            index(tolower($0), name ":") == 1 {
                sub(/^[^:]*:[ \t]*/, "")
                print
                exit
            }'
}

expect_header_contains() {
    local path="$1" header="$2" needle="$3" value
    value="$(header_value "$path" "$header")"
    case "$value" in
        *"$needle"*)
            echo "ok: $path $header contains $needle"
            ;;
        *)
            echo "FAIL: $path $header expected to contain '$needle', got '$value'" >&2
            exit 1
            ;;
    esac
}

content_type() {
    local path="$1"
    curl --silent --path-as-is --unix-socket "$SOCK" -o /dev/null \
        -w '%{content_type}' "http://localhost${path}"
}

expect_content_type() {
    local path="$1" expected="$2" actual
    actual="$(content_type "$path")"
    case "$actual" in
        "$expected"*)
            echo "ok: $path Content-Type starts with $expected"
            ;;
        *)
            echo "FAIL: $path Content-Type expected '$expected*', got '$actual'" >&2
            exit 1
            ;;
    esac
}

expect_code "/app/com.hywel.takt/" 200
expect_code "/app/com.hywel.takt" 302
expect_code "/app/com.hywel.takt/builder" 200
expect_code "/app/com.hywel.takt/guide.html" 200
expect_code "/app/com.hywel.takt/privacy.html" 200
expect_code "/app/com.hywel.takt/sw.js" 200
expect_code "/app/com.hywel.takt/manifest.webmanifest" 200
expect_code "/app/com.hywel.takt/assets/missing.js" 404
expect_code "/app/com.hywel.takt/../manifest" 404

expect_header_contains "/app/com.hywel.takt/" "Cache-Control" "no-cache"
expect_header_contains "/app/com.hywel.takt/sw.js" "Cache-Control" "no-cache"
expect_header_contains "/app/com.hywel.takt/manifest.webmanifest" "Cache-Control" "no-cache"
expect_content_type "/app/com.hywel.takt/manifest.webmanifest" "application/manifest+json"
expect_content_type "/app/com.hywel.takt/guide.html" "text/html"
expect_content_type "/app/com.hywel.takt/privacy.html" "text/html"
expect_content_type "/app/com.hywel.takt/favicon.svg" "image/svg+xml"
expect_content_type "/app/com.hywel.takt/icons/icon-192.png" "image/png"

shopt -s nullglob
assets=("$WWW_DIR"/assets/*.js)
css_assets=("$WWW_DIR"/assets/*.css)
workbox_assets=("$WWW_DIR"/workbox-*.js)
shopt -u nullglob
if [ "${#assets[@]}" -eq 0 ]; then
    echo "FAIL: no built JS asset found under $WWW_DIR/assets" >&2
    exit 1
fi
if [ "${#css_assets[@]}" -eq 0 ]; then
    echo "FAIL: no built CSS asset found under $WWW_DIR/assets" >&2
    exit 1
fi
if [ "${#workbox_assets[@]}" -eq 0 ]; then
    echo "FAIL: no workbox runtime found under $WWW_DIR" >&2
    exit 1
fi
asset_rel="${assets[0]#"$WWW_DIR"/}"
css_rel="${css_assets[0]#"$WWW_DIR"/}"
workbox_rel="${workbox_assets[0]#"$WWW_DIR"/}"
expect_code "/app/com.hywel.takt/$asset_rel" 200
expect_content_type "/app/com.hywel.takt/$asset_rel" "text/javascript"
expect_header_contains "/app/com.hywel.takt/$asset_rel" "Cache-Control" "immutable"
expect_code "/app/com.hywel.takt/$css_rel" 200
expect_content_type "/app/com.hywel.takt/$css_rel" "text/css"
expect_header_contains "/app/com.hywel.takt/$css_rel" "Cache-Control" "immutable"
expect_code "/app/com.hywel.takt/$workbox_rel" 200
expect_header_contains "/app/com.hywel.takt/$workbox_rel" "Cache-Control" "immutable"

echo "Smoke test passed for $WWW_DIR"