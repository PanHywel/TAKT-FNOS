import os
import shutil
import stat
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
MAIN_SCRIPT = REPO_ROOT / "fnos" / "takt" / "cmd" / "main"
SERVER_SCRIPT = REPO_ROOT / "fnos" / "takt" / "app" / "server.py"


class LifecycleMainTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.pkgdest = root / "target"
        self.pkgvar = root / "var"
        (self.pkgdest / "www").mkdir(parents=True)
        self.pkgvar.mkdir()
        shutil.copy2(SERVER_SCRIPT, self.pkgdest / "server.py")
        (self.pkgdest / "www" / "index.html").write_text("INDEX", encoding="utf-8")
        self.socket_path = self.pkgdest / "app.sock"
        self.pid_file = self.pkgvar / "app.pid"
        self.log_file = self.pkgvar / "app.log"
        self.temp_logfile = root / "user-visible-error.log"
        self.env = os.environ.copy()
        self.env.update(
            {
                "TRIM_APPDEST": str(self.pkgdest),
                "TRIM_PKGVAR": str(self.pkgvar),
                "TRIM_TEMP_LOGFILE": str(self.temp_logfile),
            }
        )

    def tearDown(self) -> None:
        self.run_main("stop")
        self.tmp.cleanup()

    def run_main(self, command: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [str(MAIN_SCRIPT), command],
            env=self.env,
            capture_output=True,
            text=True,
            timeout=15,
        )

    def _is_socket(self) -> bool:
        try:
            return stat.S_ISSOCK(os.stat(self.socket_path).st_mode)
        except FileNotFoundError:
            return False

    def wait_for(self, predicate, timeout: float = 5.0) -> None:
        deadline = time.time() + timeout
        while time.time() < deadline:
            if predicate():
                return
            time.sleep(0.05)
        self.fail("condition not met before timeout")

    def test_status_before_start_reports_not_running(self) -> None:
        result = self.run_main("status")
        self.assertEqual(result.returncode, 3)

    def test_start_creates_socket_permissions_and_is_idempotent(self) -> None:
        stale_socket = self.socket_path
        stale_socket.write_text("stale", encoding="utf-8")

        first = self.run_main("start")
        self.assertEqual(first.returncode, 0, first.stderr)
        self.wait_for(lambda: self.pid_file.exists() and self._is_socket())
        mode = stat.S_IMODE(os.stat(self.socket_path).st_mode)
        self.assertEqual(mode, 0o666)
        self.assertEqual(self.run_main("status").returncode, 0)
        first_pid = self.pid_file.read_text(encoding="utf-8").strip()
        self.assertTrue(first_pid.isdigit())

        second = self.run_main("start")
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertEqual(self.pid_file.read_text(encoding="utf-8").strip(), first_pid)

    def test_stale_pid_is_cleaned_by_status(self) -> None:
        self.pid_file.write_text("999999", encoding="utf-8")
        result = self.run_main("status")
        self.assertEqual(result.returncode, 3)
        self.assertFalse(self.pid_file.exists())

    def test_stop_cleans_pid_and_socket(self) -> None:
        start = self.run_main("start")
        self.assertEqual(start.returncode, 0, start.stderr)
        self.wait_for(lambda: self.pid_file.exists() and self.socket_path.exists())
        pid = int(self.pid_file.read_text(encoding="utf-8").strip())

        stop = self.run_main("stop")
        self.assertEqual(stop.returncode, 0, stop.stderr)
        self.assertFalse(self.pid_file.exists())
        self.assertFalse(self.socket_path.exists())
        self.assertEqual(self.run_main("status").returncode, 3)
        with self.assertRaises(ProcessLookupError):
            os.kill(pid, 0)

    def test_unknown_command_writes_temp_log_and_fails(self) -> None:
        result = self.run_main("bogus")
        self.assertEqual(result.returncode, 1)
        self.assertIn("Unknown command: bogus", self.temp_logfile.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()