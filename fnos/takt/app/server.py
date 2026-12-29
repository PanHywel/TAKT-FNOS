#!/usr/bin/env python3

from __future__ import annotations

import mimetypes
import os
import posixpath
import sys
import urllib.parse
from http.server import BaseHTTPRequestHandler
from socketserver import ThreadingMixIn, UnixStreamServer

GATEWAY_PREFIX = "/" + os.environ.get("GATEWAY_PREFIX", "/app/takt").strip("/")
WWW_DIR = os.path.realpath(os.environ["WWW_DIR"])
SOCKET_PATH = os.environ["SOCKET_PATH"]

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


class TaktHandler(BaseHTTPRequestHandler):
    server_version = "TaktStatic/1.0"

    def address_string(self) -> str:
        return "unix"

    def do_GET(self) -> None:
        self._serve()

    def do_HEAD(self) -> None:
        self._serve()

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