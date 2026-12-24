import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ENGINE = Path(__file__).resolve().parent.parent
TOOL = str(ENGINE / "pocket-systemctl")


class Cli(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        fake = self.home / "fake-bin" / "systemctl"   # never the live user manager
        fake.parent.mkdir()
        fake.write_text("#!/bin/sh\nexit 0\n")
        fake.chmod(0o755)
        env = {k: v for k, v in os.environ.items() if not k.startswith(("POCKET_", "XDG_", "NOTIFY_"))}
        env.pop("HOST", None)
        env.pop("PORT", None)
        self.env = dict(env, HOME=str(self.home), PATH=f"{fake.parent}{os.pathsep}{env['PATH']}")

    def run_tool(self, *args, **env):
        return subprocess.run([sys.executable, TOOL, *args], capture_output=True, text=True,
                              env={**self.env, **env}, timeout=60)

    def port(self, **env):
        return json.loads(self.run_tool("config", **env).stdout)["port"]

    def test_install_keeps_your_config(self):
        self.assertEqual(self.run_tool("install").returncode, 0)
        config = self.home / ".config/pocket-systemctl/config.toml"
        config.write_text("port = 9999\n")
        self.run_tool("install")
        self.assertEqual(self.port(), 9999)

    def test_config_json_keeps_working_after_install(self):
        folder = self.home / "instance"
        folder.mkdir()
        (folder / "config.json").write_text('{"port": 8123, "api_token": "s3cret"}')
        env = {"POCKET_SYSTEMCTL_HOME": str(folder)}
        self.run_tool("install", **env)
        self.assertEqual(self.port(**env), 8123)
        self.assertNotIn("s3cret", self.run_tool("config", **env).stdout)
        (folder / "config.toml").write_text("port = 8124\n")
        self.assertEqual(self.port(**env), 8124)

    def test_doctor_reports_a_broken_config(self):
        self.assertEqual(self.run_tool("doctor", "--json").returncode, 0)
        config = self.home / ".config/pocket-systemctl/config.json"
        config.parent.mkdir(parents=True)
        config.write_text("{")
        done = self.run_tool("doctor", "--json")
        self.assertEqual(done.returncode, 1)
        self.assertEqual(json.loads(done.stdout)[0]["status"], "failure")


if __name__ == "__main__":
    unittest.main()
