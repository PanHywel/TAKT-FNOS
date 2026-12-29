import http.client
import os
import socket
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SERVER_SCRIPT = REPO_ROOT / "fnos" / "takt" / "app" / "server.py"


class UnixHTTPConnection(http.client.HTTPConnection):
    def __init__(self, socket_path: str):
        super().__init__("localhost")
        self.socket_path = socket_path

    def connect(self) -> None:
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(5)
        self.sock.connect(self.socket_path)


class GatewayServerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = tempfile.TemporaryDirectory()
        root = Path(cls.tmp.name)
        cls.www = root / "www"
        (cls.www / "assets").mkdir(parents=True)
        (cls.www / "index.html").write_text("INDEX", encoding="utf-8")
        (cls.www / "assets" / "app-abc.js").write_text("console.log(1)", encoding="utf-8")
        (cls.www / "sw.js").write_text("// sw", encoding="utf-8")
        (cls.www / "manifest.webmanifest").write_text('{"name":"TAKT"}', encoding="utf-8")
        (cls.www / "guide.html").write_text("<h1>Guide</h1>", encoding="utf-8")
        (root / "secret.txt").write_text("SECRET", encoding="utf-8")
        cls.socket_path = str(root / "app.sock")

        env = os.environ.copy()
        env.update(
            {
                "GATEWAY_PREFIX": "/app/takt",
                "WWW_DIR": str(cls.www),
                "SOCKET_PATH": cls.socket_path,
            }
        )
        cls.proc = subprocess.Popen(
            [sys.executable, str(SERVER_SCRIPT)],
            env=env,
            cwd="/",
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        deadline = time.time() + 5
        while time.time() < deadline:
            if cls.proc.poll() is not None:
                stderr = cls.proc.stderr.read().decode("utf-8", errors="replace")
                raise RuntimeError(f"server exited early: {stderr}")
            if os.path.exists(cls.socket_path):
                try:
                    probe = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                    probe.connect(cls.socket_path)
                    probe.close()
                    break
                except OSError:
                    pass
            time.sleep(0.05)
        else:
            raise RuntimeError("server socket did not become ready")

    @classmethod
    def tearDownClass(cls) -> None:
        if cls.proc.poll() is None:
            cls.proc.terminate()
            try:
                cls.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                cls.proc.kill()
                cls.proc.wait(timeout=5)
        cls.tmp.cleanup()

    def request(self, method: str, path: str):
        conn = UnixHTTPConnection(self.socket_path)
        try:
            conn.request(method, path, headers={"Host": "localhost"})
            resp = conn.getresponse()
            body = resp.read()
            return resp.status, {k.lower(): v for k, v in resp.getheaders()}, body
        finally:
            conn.close()

    def test_root_redirects_to_trailing_slash(self) -> None:
        status, headers, _ = self.request("GET", "/app/takt")
        self.assertEqual(status, 302)
        self.assertEqual(headers.get("location"), "/app/takt/")

    def test_index_and_spa_fallbacks(self) -> None:
        status, headers, body = self.request("GET", "/app/takt/")
        self.assertEqual(status, 200)
        self.assertEqual(body, b"INDEX")
        self.assertIn("no-cache", headers.get("cache-control", ""))

        status, _, body = self.request("GET", "/app/takt/builder")
        self.assertEqual(status, 200)
        self.assertEqual(body, b"INDEX")

        status, _, body = self.request("GET", "/app/takt/history/abc?x=1")
        self.assertEqual(status, 200)
        self.assertEqual(body, b"INDEX")

    def test_static_assets_headers_and_mime(self) -> None:
        status, headers, body = self.request("GET", "/app/takt/assets/app-abc.js")
        self.assertEqual(status, 200)
        self.assertEqual(body, b"console.log(1)")
        self.assertTrue(headers.get("content-type", "").startswith("text/javascript"))
        self.assertIn("immutable", headers.get("cache-control", ""))

        status, headers, _ = self.request("GET", "/app/takt/guide.html")
        self.assertEqual(status, 200)
        self.assertTrue(headers.get("content-type", "").startswith("text/html"))

        status, headers, _ = self.request("GET", "/app/takt/sw.js")
        self.assertEqual(status, 200)
        self.assertIn("no-cache", headers.get("cache-control", ""))

        status, headers, _ = self.request("GET", "/app/takt/manifest.webmanifest")
        self.assertEqual(status, 200)
        self.assertTrue(
            headers.get("content-type", "").startswith("application/manifest+json")
        )
        self.assertIn("no-cache", headers.get("cache-control", ""))

    def test_missing_asset_returns_404(self) -> None:
        status, _, _ = self.request("GET", "/app/takt/assets/missing.js")
        self.assertEqual(status, 404)

    def test_rejects_traversal_and_foreign_paths(self) -> None:
        for path in (
            "/secret.txt",
            "/app/takt/../secret.txt",
            "/app/takt/%2e%2e/secret.txt",
        ):
            with self.subTest(path=path):
                status, _, body = self.request("GET", path)
                self.assertEqual(status, 404)
                self.assertNotIn(b"SECRET", body)

    def test_head_has_no_body(self) -> None:
        status, headers, body = self.request("HEAD", "/app/takt/")
        self.assertEqual(status, 200)
        self.assertEqual(body, b"")
        self.assertGreater(int(headers.get("content-length", "0")), 0)

    def test_socket_permissions(self) -> None:
        mode = stat.S_IMODE(os.stat(self.socket_path).st_mode)
        self.assertEqual(mode, 0o666)


if __name__ == "__main__":
    unittest.main()