#!/bin/bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

FNPACK_BIN="${FNPACK_BIN:-fnpack}"
BUILD_DIR="$ROOT_DIR/.build/takt"
PKG_DIR="$ROOT_DIR/fnos/takt"
WWW_DIR="$PKG_DIR/app/www"
RELEASE_DIR="$ROOT_DIR/release"

fail() {
    echo "build failed: $*" >&2
    exit 1
}

for tool in git node npm patch; do
    command -v "$tool" >/dev/null 2>&1 || fail "missing required command: $tool"
done
if ! command -v "$FNPACK_BIN" >/dev/null 2>&1 && [ ! -x "$FNPACK_BIN" ]; then
    fail "fnpack not found ($FNPACK_BIN); set FNPACK_BIN or install fnpack"
fi

if [ -n "${TAKT_FPK_KEY:-}" ] && [ -z "${TAKT_FPK_CERT:-}" ]; then
    fail "TAKT_FPK_KEY is set but TAKT_FPK_CERT is missing"
fi
if [ -z "${TAKT_FPK_KEY:-}" ] && [ -n "${TAKT_FPK_CERT:-}" ]; then
    fail "TAKT_FPK_CERT is set but TAKT_FPK_KEY is missing"
fi

git submodule update --init --recursive

rm -rf "$BUILD_DIR"
mkdir -p "$BUILD_DIR"
cp -R takt/. "$BUILD_DIR/"
rm -rf "$BUILD_DIR/.git" "$BUILD_DIR/node_modules" "$BUILD_DIR/dist"

shopt -s nullglob
patch_files=("$ROOT_DIR"/patches/*.patch)
shopt -u nullglob
for patch_file in "${patch_files[@]}"; do
    echo "Applying $(basename "$patch_file")..."
    patch -p1 -d "$BUILD_DIR" < "$patch_file" || fail "cannot apply $(basename "$patch_file")"
done

(
    cd "$BUILD_DIR"
    npm ci
    TAKT_BASE_PATH=/app/com-hywel-takt/ npm run build
)

DIST_DIR="$BUILD_DIR/dist"
for required in index.html sw.js manifest.webmanifest guide.html privacy.html; do
    [ -f "$DIST_DIR/$required" ] || fail "missing dist/$required"
done
grep -q '/app/com-hywel-takt/assets/' "$DIST_DIR/index.html" || fail "dist/index.html missing /app/com-hywel-takt/ base"
grep -q '"/app/com-hywel-takt/"' "$DIST_DIR/manifest.webmanifest" || fail "manifest.webmanifest missing /app/com-hywel-takt/ base"
grep -q '/app/com-hywel-takt/sw.js' "$DIST_DIR"/assets/*.js || fail "built JS does not register /app/com-hywel-takt/sw.js"

rm -rf "$WWW_DIR"
mkdir -p "$WWW_DIR"
cp -R "$DIST_DIR/." "$WWW_DIR/"

APPNAME="$(awk -F= '/^appname[[:space:]]*=/{gsub(/[[:space:]]/, "", $2); print $2}' "$PKG_DIR/manifest")"
[ -n "$APPNAME" ] || fail "cannot read appname from fnos/takt/manifest"
rm -f "$PKG_DIR/$APPNAME.fpk" "$PKG_DIR/takt.fpk"
(
    cd "$PKG_DIR"
    if [ -n "${TAKT_FPK_KEY:-}" ] && [ -n "${TAKT_FPK_CERT:-}" ]; then
        echo "Building signed fpk..."
        "$FNPACK_BIN" build --key "$TAKT_FPK_KEY" --cert "$TAKT_FPK_CERT"
    else
        echo "Building unsigned fpk for local testing..."
        "$FNPACK_BIN" build --nosign
    fi
)

FINAL_FPK="$PKG_DIR/${APPNAME}.fpk"
[ -f "$FINAL_FPK" ] || fail "fnpack did not produce $FINAL_FPK"
VERSION="$(awk -F= '/^version[[:space:]]*=/{gsub(/[[:space:]]/, "", $2); print $2}' "$PKG_DIR/manifest")"
[ -n "$VERSION" ] || fail "cannot read version from fnos/takt/manifest"

mkdir -p "$RELEASE_DIR"
OUTPUT_FPK="$RELEASE_DIR/takt-${VERSION}.fpk"
cp "$FINAL_FPK" "$OUTPUT_FPK"

if command -v shasum >/dev/null 2>&1; then
    SHA256="$(shasum -a 256 "$OUTPUT_FPK" | awk '{print $1}')"
else
    SHA256="$(sha256sum "$OUTPUT_FPK" | awk '{print $1}')"
fi

echo "Built: $OUTPUT_FPK"
echo "SHA-256: $SHA256"

"$ROOT_DIR/scripts/smoke-test.sh" "$WWW_DIR"