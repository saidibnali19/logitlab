"""Checks that render.yaml (what the host runs) agrees with the code. Run from packages/engine:
python -m unittest discover -s ../../apps/api/tests."""

import re
import shlex
import socket
import subprocess
import sys
import time
import unittest
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
API = ROOT / "apps" / "api"
BLUEPRINT = (ROOT / "render.yaml").read_text(encoding="utf-8")

sys.path.insert(0, str(API))
import main  # noqa: E402


def blueprint_value(key: str) -> str:
    """The value of a top-level key of the one service, read without a YAML library (the service has none)."""
    found = re.search(rf"^\s+{key}:\s*(.+?)\s*$", BLUEPRINT, re.MULTILINE)
    assert found, f"render.yaml has no {key}"
    return found.group(1).strip("\"'")


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


class BlueprintTests(unittest.TestCase):
    def test_health_check_is_a_route_that_answers(self):
        path = blueprint_value("healthCheckPath")
        routes = {route.path for route in main.app.routes}
        self.assertIn(path, routes)

    def test_every_setting_it_names_is_one_the_service_reads(self):
        read = set(re.findall(r'"(LOGITLAB_[A-Z_]+)"', (API / "settings.py").read_text(encoding="utf-8")))
        named = set(re.findall(r"key:\s*(LOGITLAB_[A-Z_]+)", BLUEPRINT))
        self.assertTrue(named)
        self.assertLessEqual(named, read)

    def test_the_origin_it_allows_is_one_the_service_accepts(self):
        origin = re.search(r"key:\s*LOGITLAB_ORIGINS\s+value:\s*(\S+)", BLUEPRINT)
        self.assertIsNotNone(origin)
        from settings import _origins

        self.assertEqual(_origins(origin.group(1)), [origin.group(1)])

    def test_the_build_installs_with_the_pins(self):
        self.assertIn("-c apps/api/constraints.txt", blueprint_value("buildCommand"))

    def test_the_pins_cover_every_library_the_service_asks_for(self):
        pinned = {
            re.split(r"==", line)[0].lower().replace("_", "-")
            for line in (API / "constraints.txt").read_text(encoding="utf-8").splitlines()
            if "==" in line
        }
        wanted = set()
        for name in ("requirements.txt", ROOT / "packages" / "engine" / "requirements.txt"):
            path = API / name if isinstance(name, str) else name
            for line in path.read_text(encoding="utf-8").splitlines():
                package = re.match(r"[A-Za-z0-9_.-]+", line)
                if package and not line.startswith("-"):
                    wanted.add(package.group(0).lower().replace("_", "-"))
        self.assertLessEqual(wanted, pinned, "a library the service installs is not pinned")

    def test_the_start_command_serves_the_health_check(self):
        """Runs the blueprint's own start command (with this Python's uvicorn) and asks it for /health."""
        command = blueprint_value("startCommand")
        self.assertTrue(command.startswith("cd packages/engine && uvicorn "))
        port = free_port()
        arguments = shlex.split(command.split("&&", 1)[1].replace("$PORT", str(port)).replace("0.0.0.0", "127.0.0.1"))
        arguments[0] = "uvicorn"
        server = subprocess.Popen(
            [sys.executable, "-m", *arguments],
            cwd=ROOT / "packages" / "engine",
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        try:
            body = None
            for _ in range(60):
                try:
                    with urllib.request.urlopen(f"http://127.0.0.1:{port}{blueprint_value('healthCheckPath')}", timeout=2) as reply:
                        body = reply.read().decode()
                    break
                except OSError:
                    if server.poll() is not None:
                        self.fail("the start command exited: " + (server.stdout.read() or b"").decode()[-500:])
                    time.sleep(0.5)
            self.assertIsNotNone(body, "the service never answered its health check")
            self.assertIn('"status":"ok"', body.replace(" ", ""))
        finally:
            server.terminate()
            server.wait(timeout=10)
            server.stdout.close()


if __name__ == "__main__":
    unittest.main()
