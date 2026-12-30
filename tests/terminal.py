"""Linux terminal tests. All profiles, executables and locks are temporary."""
import fcntl
import json
import os
from pathlib import Path
import pty
import runpy
import select
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch

CLI = Path(__file__).resolve().parents[1] / "cli/vibegateway-cli"


class Terminal(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.env = dict(HOME=str(self.root), XDG_CONFIG_HOME=str(self.root / "conf"),
                        XDG_DATA_HOME=str(self.root / "data"), TERM="xterm-256color")
        self.enterContext(patch.dict(os.environ, self.env))
        self.api = runpy.run_path(str(CLI))["main"].__globals__
        self.lib = self.api["lib"]
        self.enterContext(patch.multiple(self.lib, CONFIG=self.root / "conf", DATA=self.root / "data",
            INDEX=self.root / "data/vibegateway-native/library.json", CLI=str(self.root / "codex")))
        self.api["ORCA"] = self.lib.INDEX.parent / "orca"
        self.api["ADAPTER"] = self.api["ORCA"] / "vibegateway-orca"
        self.api["SOURCE"] = self.api["OFFICIAL"] = Path(self.lib.CLI)
        Path(self.lib.CLI).write_text('''#!/usr/bin/python3
import os, sys, json
from pathlib import Path
assert "OPENAI_API_KEY" not in os.environ
home = Path(os.environ["CODEX_HOME"])
assert home.is_relative_to(Path(os.environ["HOME"]))
if sys.argv[1:2] == ["login"]:
    assert Path.cwd() == home
    (home / "marker").write_text(str(sys.argv[1:]))
    sys.exit(int(os.getenv("FAKE_FAILURE", "0")))
if sys.argv[1:] == ["logout"]:
    (home / "marker").unlink()
    sys.exit(0)
if sys.argv[1:] == []:
    print(home.name)
    sys.exit(0)
assert sys.argv[1] == "app-server"
for line in sys.stdin:
    req = json.loads(line)
    if "id" not in req: continue
    result = {}
    if req["id"] == 2 and (home / "marker").exists():
        result["account"] = dict(type="chatgpt",email="private@example.test",planType="plus")
    if req["id"] == 3:
        result["rateLimits"] = dict(primary=dict(usedPercent=27,windowDurationMins=300))
    print(json.dumps(dict(id=req["id"], result=result)),flush=True)
''')
        Path(self.lib.CLI).chmod(0o700)

    def test_login_quota_duplicate_and_logout(self):
        with patch.dict(os.environ, OPENAI_API_KEY="fake"):
            self.api["login"]("Equipe", True)
        key, (_, home) = list(self.api["profiles"]().items())[-1]
        self.assertIn("--device-auth", (home / "marker").read_text())
        self.assertEqual(home.stat().st_mode & 0o077, 0)
        for live in (False, True):
            rows = self.api["accounts"](live)
            self.assertNotIn("private@", json.dumps(rows))
            self.assertIn("73% livre", self.api["bars"](rows[-1])[0])
        with self.assertRaisesRegex(ValueError, "vinculada"):
            self.api["login"]("Outra", False)
        self.assertEqual(list(home.parent.parent.iterdir()), [home.parent])
        self.api["logout"](key)
        self.assertFalse(self.api["read_account"](key)["connected"])

    def test_cancel(self):
        with patch.dict(os.environ, FAKE_FAILURE="1"), self.assertRaises(ValueError):
            self.api["login"]("Cancelado", False)
        self.assertFalse(self.lib.INDEX.exists())
        self.assertEqual(list((self.lib.INDEX.parent / "profiles").iterdir()), [])

    def test_orca(self):
        self.api["install_orca"]()
        self.assertEqual(self.api["ADAPTER"].stat().st_mode & 0o777, 0o700)
        for path in (self.api["ORCA"] / "leases/test", self.lib.INDEX.parent / "active/1.json"):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps([dict(client="Orca", account="demo", prompt="secret"),
                                        dict(client="Desktop", account="other")]))
            stream = self.enterContext(path.open())
            fcntl.flock(stream, fcntl.LOCK_EX)
        status = self.api["orca_status"]()
        self.assertEqual(status["reserved"], 1)
        self.assertEqual(len(status["agents"]), 1)
        self.assertNotIn("secret", json.dumps(status))
        stream.close()
        self.assertEqual(self.api["orca_status"]()["agents"], [])

    def test_noninteractive(self):
        data = subprocess.check_output([CLI, "profiles", "--json"], env=os.environ)
        self.assertEqual(json.loads(data)[0]["id"], "chatgpt-default")
        self.assertNotIn(b"\x1b", data)

    def test_navigation(self):
        master, slave = pty.openpty()
        self.addCleanup(os.close, master)
        self.addCleanup(os.close, slave)
        app = subprocess.Popen([CLI], stdin=slave, stdout=slave, stderr=slave)
        self.addCleanup(app.wait)
        self.addCleanup(app.kill)

        def wait_for(text):
            data = b""
            until = time.monotonic() + 4
            while time.monotonic() < until and text.encode() not in data:
                if select.select([master], [], [], .1)[0]:
                    data += os.read(master, 8192)
            self.assertIn(text.encode(), data)

        wait_for("Perfis e cotas")
        os.write(master, b"jjj\r")
        wait_for("Monitorar agentes")
        os.write(master, b"\r")
        wait_for("· agentes")
        os.write(master, b"q")
        self.assertEqual(app.wait(timeout=3), 0)


if __name__ == "__main__":
    unittest.main()
