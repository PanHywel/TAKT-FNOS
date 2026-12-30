#!/usr/bin/env python3

from __future__ import annotations

import json
import mimetypes
import os
import posixpath
import re
import sys
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler
from socketserver import ThreadingMixIn, UnixStreamServer

GATEWAY_PREFIX = "/" + os.environ.get("GATEWAY_PREFIX", "/app/com-hywel-takt").strip("/")
WWW_DIR = os.path.realpath(os.environ["WWW_DIR"])
SOCKET_PATH = os.environ["SOCKET_PATH"]
SYNC_DIR = (
    os.path.realpath(os.environ["SYNC_DIR"]) if os.environ.get("SYNC_DIR") else None
)
USER_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
SYNC_COLLECTIONS = ("workoutPlans", "workoutSessions", "userSettings", "kv")
SYNC_LOCK = threading.Lock()
MAX_SYNC_BODY_BYTES = 5 * 1024 * 1024
APP_DIR = os.path.dirname(os.path.abspath(__file__))
SYNC_SCRIPT_PATH = os.path.join(APP_DIR, "fnos-sync.js")
MODULE_SCRIPT_RE = re.compile(
    r'<script type="module"[^>]*\ssrc="([^"]+)"[^>]*></script>'
)

MIME_OVERRIDES = {
    ".webmanifest": "application/manifest+json",
    ".js": "text/javascript; charset=utf-8",
    ".mjs": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".html": "text/html; charset=utf-8",
    ".svg": "image/svg+xml",
    ".json": "application/json",
    ".png": "image/png",
}

NO_CACHE_FILES = {"/index.html", "/sw.js", "/registerSW.js", "/manifest.webmanifest"}
IMMUTABLE_CACHE = "public, max-age=31536000, immutable"


def normalize_request_path(raw_path: str) -> str:
    path = raw_path.split("?", 1)[0].split("#", 1)[0]
    return urllib.parse.unquote(path)


def resolve_fs_path(relative_path: str) -> str | None:
    if any(part == ".." for part in relative_path.split("/")):
        return None
    normalized = posixpath.normpath(relative_path)
    if not normalized.startswith("/") or normalized == "/":
        return None
    target = os.path.realpath(os.path.join(WWW_DIR, normalized.lstrip("/")))
    try:
        if os.path.commonpath([WWW_DIR, target]) != WWW_DIR:
            return None
    except ValueError:
        return None
    return target


def content_type_for(path: str) -> str:
    ext = posixpath.splitext(path)[1].lower()
    if ext in MIME_OVERRIDES:
        return MIME_OVERRIDES[ext]
    guessed, _ = mimetypes.guess_type(path)
    return guessed or "application/octet-stream"


def cache_control_for(normalized: str, file_path: str) -> str:
    basename = posixpath.basename(normalized)
    if normalized.startswith("/assets/"):
        return IMMUTABLE_CACHE
    if basename.startswith("workbox-") and basename.endswith(".js"):
        return IMMUTABLE_CACHE
    if normalized in NO_CACHE_FILES:
        return "no-cache"
    return "public, max-age=3600"



def inject_sync_boot(html: bytes) -> bytes:
    """在构建后的 index.html 中把模块脚本改为：先等待同步桥完成预启动合并，再加载应用。"""
    text = html.decode("utf-8")
    match = MODULE_SCRIPT_RE.search(text)
    if not match:
        return html
    app_src = match.group(1)
    boot_src = f"{GATEWAY_PREFIX}/fnos-sync.js"
    replacement = (
        "<script>window.__TAKT_FNOS_SYNC_BOOT__=(async()=>{"
        f'try{{const m=await import("{boot_src}");await m.beforeAppBoot();}}'
        'catch(e){console.warn("TAKT fnOS sync pre-boot skipped",e);}'
        "})();</script>"
        '<script type="module">'
        "await (window.__TAKT_FNOS_SYNC_BOOT__||Promise.resolve());"
        f'await import("{app_src}");'
        f'try{{const m=await import("{boot_src}");m.afterAppBoot();}}catch(e){{}}'
        "</script>"
    )
    return (text[:match.start()] + replacement + text[match.end():]).encode("utf-8")


def empty_sync_store() -> dict:
    return {
        "schemaVersion": 1,
        "collections": {name: {} for name in SYNC_COLLECTIONS},
    }


def sync_store_path(user_id: str) -> str:
    assert SYNC_DIR is not None
    return os.path.join(SYNC_DIR, f"user-{user_id}.json")


def load_sync_store(user_id: str) -> dict:
    path = sync_store_path(user_id)
    if not os.path.exists(path):
        return empty_sync_store()
    with open(path, "r", encoding="utf-8") as file:
        raw = json.load(file)
    store = empty_sync_store()
    if isinstance(raw, dict) and isinstance(raw.get("collections"), dict):
        for name in SYNC_COLLECTIONS:
            values = raw["collections"].get(name)
            if isinstance(values, dict):
                store["collections"][name] = values
    return store


def save_sync_store(user_id: str, store: dict) -> None:
    assert SYNC_DIR is not None
    os.makedirs(SYNC_DIR, exist_ok=True)
    path = sync_store_path(user_id)
    tmp_path = f"{path}.{os.getpid()}.tmp"
    with open(tmp_path, "w", encoding="utf-8") as file:
        json.dump(store, file, ensure_ascii=False)
    os.replace(tmp_path, path)


def validate_sync_records(records: object) -> str | None:
    if records is None:
        return None
    if not isinstance(records, dict):
        return "records 必须是对象"
    for collection, entries in records.items():
        if collection not in SYNC_COLLECTIONS:
            return f"未知集合: {collection}"
        if not isinstance(entries, dict):
            return f"集合 {collection} 必须是对象"
        for key, entry in entries.items():
            if not isinstance(key, str) or len(key) > 256:
                return "记录 key 非法"
            if not isinstance(entry, dict):
                return "记录必须是对象"
            updated_at = entry.get("updatedAt")
            if not isinstance(updated_at, (int, float)) or isinstance(updated_at, bool):
                return "updatedAt 必须是数字"
            if not isinstance(entry.get("deleted", False), bool):
                return "deleted 必须是布尔值"
    return None


def merge_sync_records(store: dict, records: dict) -> bool:
    changed = False
    for collection, entries in records.items():
        target = store["collections"][collection]
        for key, entry in entries.items():
            updated_at = entry["updatedAt"]
            deleted = bool(entry.get("deleted", False))
            value = entry.get("value")
            current = target.get(key)
            if current is not None:
                current_updated = current.get("updatedAt", 0)
                if not isinstance(current_updated, (int, float)):
                    current_updated = 0
                if updated_at < current_updated:
                    continue
                if (
                    updated_at == current_updated
                    and bool(current.get("deleted", False)) == deleted
                    and current.get("value") == value
                ):
                    continue
                if updated_at == current_updated:
                    continue
            target[key] = {
                "value": None if deleted else value,
                "updatedAt": updated_at,
                "deleted": deleted,
            }
            changed = True
    return changed


class TaktHandler(BaseHTTPRequestHandler):
    server_version = "TaktStatic/1.0"

    def address_string(self) -> str:
        return "unix"

    def do_GET(self) -> None:
        self._serve()

    def do_HEAD(self) -> None:
        self._serve()

    def do_POST(self) -> None:
        path = normalize_request_path(self.path)
        if path == GATEWAY_PREFIX + "/api/sync":
            self._handle_sync()
            return
        self._send_text(404, "Not Found\n")

    def _send_json(self, status: int, payload: object) -> None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def _handle_sync(self) -> None:
        if SYNC_DIR is None:
            self._send_json(503, {"ok": False, "error": "sync disabled"})
            return
        raw_user_id = self.headers.get("X-Trim-Userid")
        user_id = raw_user_id.strip() if isinstance(raw_user_id, str) else ""
        if not USER_ID_RE.match(user_id):
            self._send_json(401, {"ok": False, "error": "unauthorized"})
            return
        raw_length = self.headers.get("Content-Length")
        try:
            length = int(raw_length or "")
        except ValueError:
            self._send_text(400, "Bad Request\n")
            return
        if length < 0 or length > MAX_SYNC_BODY_BYTES:
            self._send_text(413, "Payload Too Large\n")
            return
        raw = self.rfile.read(length) if length > 0 else b"{}"
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            self._send_text(400, "Bad Request\n")
            return
        if not isinstance(payload, dict):
            self._send_text(400, "Bad Request\n")
            return
        records = payload.get("records", {})
        error = validate_sync_records(records)
        if error is not None:
            self._send_json(400, {"ok": False, "error": error})
            return
        incoming = records if isinstance(records, dict) else {}
        try:
            with SYNC_LOCK:
                store = load_sync_store(user_id)
                changed = merge_sync_records(store, incoming)
                if changed:
                    save_sync_store(user_id, store)
                result = store["collections"]
        except OSError:
            self._send_json(500, {"ok": False, "error": "sync storage failed"})
            return
        self._send_json(200, {"ok": True, "collections": result})

    def _send_text(self, status: int, text: str, extra_headers: dict[str, str] | None = None) -> None:
        body = text.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        if extra_headers:
            for key, value in extra_headers.items():
                self.send_header(key, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _serve(self) -> None:
        path = normalize_request_path(self.path)

        if path == GATEWAY_PREFIX:
            self.send_response(302)
            self.send_header("Location", GATEWAY_PREFIX + "/")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return

        if not path.startswith(GATEWAY_PREFIX + "/"):
            self._send_text(404, "Not Found\n")
            return

        relative = path[len(GATEWAY_PREFIX):] or "/"
        if relative == "/":
            relative = "/index.html"

        if relative == "/fnos-sync.js":
            try:
                with open(SYNC_SCRIPT_PATH, "rb") as file:
                    script_data = file.read()
            except OSError:
                self._send_text(404, "Not Found\n")
                return
            self.send_response(200)
            self.send_header("Content-Type", "text/javascript; charset=utf-8")
            self.send_header("Content-Length", str(len(script_data)))
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(script_data)
            return

        target = resolve_fs_path(relative)
        if target is None:
            self._send_text(404, "Not Found\n")
            return

        normalized = "/" + os.path.relpath(target, WWW_DIR).replace(os.sep, "/")
        if not os.path.isfile(target):
            last_segment = posixpath.basename(normalized)
            if "." in last_segment:
                self._send_text(404, "Not Found\n")
                return
            fallback = resolve_fs_path("/index.html")
            if fallback is None or not os.path.isfile(fallback):
                self._send_text(404, "Not Found\n")
                return
            target = fallback
            normalized = "/index.html"

        try:
            with open(target, "rb") as file:
                data = file.read()
        except OSError:
            self._send_text(404, "Not Found\n")
            return

        if normalized == "/index.html":
            data = inject_sync_boot(data)

        self.send_response(200)
        self.send_header("Content-Type", content_type_for(target))
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", cache_control_for(normalized, target))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)


class TaktServer(ThreadingMixIn, UnixStreamServer):
    daemon_threads = True


def main() -> int:
    if os.path.exists(SOCKET_PATH):
        os.unlink(SOCKET_PATH)
    with TaktServer(SOCKET_PATH, TaktHandler) as httpd:
        os.chmod(SOCKET_PATH, 0o666)
        sys.stderr.write(
            f"TAKT static server listening on {SOCKET_PATH} (prefix {GATEWAY_PREFIX})\n"
        )
        sys.stderr.flush()
        httpd.serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())