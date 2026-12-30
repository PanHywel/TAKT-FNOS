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
        (cls.www / "index.html").write_text(
            'INDEX<script type="module" crossorigin src="/app/com-hywel-takt/assets/app-abc.js"></script>',
            encoding="utf-8",
        )
        (cls.www / "assets" / "app-abc.js").write_text("console.log(1)", encoding="utf-8")
        (cls.www / "sw.js").write_text("// sw", encoding="utf-8")
        (cls.www / "manifest.webmanifest").write_text('{"name":"TAKT"}', encoding="utf-8")
        (cls.www / "guide.html").write_text("<h1>Guide</h1>", encoding="utf-8")
        (root / "secret.txt").write_text("SECRET", encoding="utf-8")
        cls.socket_path = str(root / "app.sock")
        cls.sync_dir = root / "sync"

        env = os.environ.copy()
        env.update(
            {
                "GATEWAY_PREFIX": "/app/com-hywel-takt",
                "WWW_DIR": str(cls.www),
                "SOCKET_PATH": cls.socket_path,
                "SYNC_DIR": str(cls.sync_dir),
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

    def request(self, method: str, path: str, body=None, extra_headers=None):
        conn = UnixHTTPConnection(self.socket_path)
        try:
            headers = {"Host": "localhost"}
            if extra_headers:
                headers.update(extra_headers)
            if body is not None:
                headers["Content-Type"] = "application/json"
                headers["Content-Length"] = str(len(body))
            conn.request(method, path, body=body, headers=headers)
            resp = conn.getresponse()
            response_body = resp.read()
            return resp.status, {k.lower(): v for k, v in resp.getheaders()}, response_body
        finally:
            conn.close()

    def post_json(self, path: str, payload: object, user_id="1000"):
        import json

        body = json.dumps(payload).encode("utf-8")
        extra_headers = {"X-Trim-Userid": user_id} if user_id is not None else None
        status, headers, raw = self.request(
            "POST", path, body, extra_headers=extra_headers
        )
        try:
            parsed = json.loads(raw.decode("utf-8"))
        except ValueError:
            parsed = None
        return status, headers, parsed, raw

    def test_root_redirects_to_trailing_slash(self) -> None:
        status, headers, _ = self.request("GET", "/app/com-hywel-takt")
        self.assertEqual(status, 302)
        self.assertEqual(headers.get("location"), "/app/com-hywel-takt/")

    def test_index_and_spa_fallbacks(self) -> None:
        status, headers, body = self.request("GET", "/app/com-hywel-takt/")
        self.assertEqual(status, 200)
        self.assertIn(b"INDEX", body)
        self.assertIn(b"fnos-sync.js", body)
        self.assertIn(b"window.__TAKT_FNOS_SYNC_BOOT__", body)
        self.assertIn("no-cache", headers.get("cache-control", ""))

        status, _, body = self.request("GET", "/app/com-hywel-takt/builder")
        self.assertEqual(status, 200)
        self.assertIn(b"INDEX", body)

        status, _, body = self.request("GET", "/app/com-hywel-takt/history/abc?x=1")
        self.assertEqual(status, 200)
        self.assertIn(b"INDEX", body)

    def test_static_assets_headers_and_mime(self) -> None:
        status, headers, body = self.request("GET", "/app/com-hywel-takt/assets/app-abc.js")
        self.assertEqual(status, 200)
        self.assertEqual(body, b"console.log(1)")
        self.assertTrue(headers.get("content-type", "").startswith("text/javascript"))
        self.assertIn("immutable", headers.get("cache-control", ""))

        status, headers, _ = self.request("GET", "/app/com-hywel-takt/guide.html")
        self.assertEqual(status, 200)
        self.assertTrue(headers.get("content-type", "").startswith("text/html"))

        status, headers, _ = self.request("GET", "/app/com-hywel-takt/sw.js")
        self.assertEqual(status, 200)
        self.assertIn("no-cache", headers.get("cache-control", ""))

        status, headers, _ = self.request("GET", "/app/com-hywel-takt/manifest.webmanifest")
        self.assertEqual(status, 200)
        self.assertTrue(
            headers.get("content-type", "").startswith("application/manifest+json")
        )
        self.assertIn("no-cache", headers.get("cache-control", ""))

    def test_missing_asset_returns_404(self) -> None:
        status, _, _ = self.request("GET", "/app/com-hywel-takt/assets/missing.js")
        self.assertEqual(status, 404)

    def test_rejects_traversal_and_foreign_paths(self) -> None:
        for path in (
            "/secret.txt",
            "/app/com-hywel-takt/../secret.txt",
            "/app/com-hywel-takt/%2e%2e/secret.txt",
        ):
            with self.subTest(path=path):
                status, _, body = self.request("GET", path)
                self.assertEqual(status, 404)
                self.assertNotIn(b"SECRET", body)

    def test_head_has_no_body(self) -> None:
        status, headers, body = self.request("HEAD", "/app/com-hywel-takt/")
        self.assertEqual(status, 200)
        self.assertEqual(body, b"")
        self.assertGreater(int(headers.get("content-length", "0")), 0)

    def test_socket_permissions(self) -> None:
        mode = stat.S_IMODE(os.stat(self.socket_path).st_mode)
        self.assertEqual(mode, 0o666)


if __name__ == "__main__":
    unittest.main()


class SyncApiTest(GatewayServerTest):
    def test_sync_endpoint_serves_sync_script(self) -> None:
        status, headers, body = self.request("GET", "/app/com-hywel-takt/fnos-sync.js")
        self.assertEqual(status, 200)
        self.assertTrue(headers.get("content-type", "").startswith("text/javascript"))
        self.assertIn(b"beforeAppBoot", body)

    def test_sync_merges_newer_records_and_returns_dataset(self) -> None:
        payload = {
            "records": {
                "workoutPlans": {
                    "plan-1": {"updatedAt": 100, "value": {"id": "plan-1", "name": "A"}},
                },
                "kv": {
                    "takt:ui-settings-v1": {"updatedAt": 50, "value": "{\"showTenths\":true}"},
                },
            }
        }
        status, _, data, _ = self.post_json("/app/com-hywel-takt/api/sync", payload)
        self.assertEqual(status, 200)
        self.assertTrue(data["ok"])
        self.assertEqual(data["collections"]["workoutPlans"]["plan-1"]["value"]["name"], "A")

        older = {
            "records": {
                "workoutPlans": {
                    "plan-1": {"updatedAt": 90, "value": {"id": "plan-1", "name": "OLD"}},
                    "plan-2": {"updatedAt": 120, "value": {"id": "plan-2", "name": "B"}},
                }
            }
        }
        status, _, data, _ = self.post_json("/app/com-hywel-takt/api/sync", older)
        self.assertEqual(status, 200)
        self.assertEqual(data["collections"]["workoutPlans"]["plan-1"]["value"]["name"], "A")
        self.assertEqual(data["collections"]["workoutPlans"]["plan-2"]["value"]["name"], "B")

    def test_sync_stores_tombstones_and_returns_existing_data_on_empty_post(self) -> None:
        delete_payload = {
            "records": {
                "workoutPlans": {
                    "plan-2": {"updatedAt": 500, "deleted": True, "value": None},
                }
            }
        }
        status, _, _, _ = self.post_json("/app/com-hywel-takt/api/sync", delete_payload)
        self.assertEqual(status, 200)
        status, _, data, _ = self.post_json("/app/com-hywel-takt/api/sync", {"records": {}})
        self.assertEqual(status, 200)
        self.assertTrue(data["collections"]["workoutPlans"]["plan-2"]["deleted"])

    def test_sync_requires_user_identity_and_isolates_users(self) -> None:
        no_identity = self.post_json(
            "/app/com-hywel-takt/api/sync", {"records": {}}, user_id=None
        )
        self.assertEqual(no_identity[0], 401)
        invalid_identity = self.post_json(
            "/app/com-hywel-takt/api/sync", {"records": {}}, user_id="../evil"
        )
        self.assertEqual(invalid_identity[0], 401)

        payload_a = {
            "records": {
                "workoutPlans": {
                    "isolation-plan-a": {
                        "updatedAt": 300,
                        "value": {"id": "isolation-plan-a", "name": "User A"},
                    }
                }
            }
        }
        status, _, _, _ = self.post_json("/app/com-hywel-takt/api/sync", payload_a, user_id="1000")
        self.assertEqual(status, 200)
        payload_b = {
            "records": {
                "workoutPlans": {
                    "isolation-plan-b": {
                        "updatedAt": 300,
                        "value": {"id": "isolation-plan-b", "name": "User B"},
                    }
                }
            }
        }
        status, _, _, _ = self.post_json("/app/com-hywel-takt/api/sync", payload_b, user_id="1001")
        self.assertEqual(status, 200)

        status, _, data_a, _ = self.post_json(
            "/app/com-hywel-takt/api/sync", {"records": {}}, user_id="1000"
        )
        self.assertEqual(status, 200)
        plans_a = data_a["collections"]["workoutPlans"]
        self.assertIn("isolation-plan-a", plans_a)
        self.assertNotIn("isolation-plan-b", plans_a)

        status, _, data_b, _ = self.post_json(
            "/app/com-hywel-takt/api/sync", {"records": {}}, user_id="1001"
        )
        self.assertEqual(status, 200)
        plans_b = data_b["collections"]["workoutPlans"]
        self.assertIn("isolation-plan-b", plans_b)
        self.assertNotIn("isolation-plan-a", plans_b)

    def test_sync_rejects_malformed_payloads(self) -> None:
        status, _, _, _ = self.post_json("/app/com-hywel-takt/api/sync", {"records": []})
        self.assertEqual(status, 400)
        body = b"{broken"
        status, _, _ = self.request(
            "POST",
            "/app/com-hywel-takt/api/sync",
            body,
            extra_headers={"X-Trim-Userid": "1000"},
        )
        self.assertEqual(status, 400)
