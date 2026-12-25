"""Kuma helpers and ts-name, without a Kuma, a systemd unit or a Tailscale node."""
import importlib.machinery
import importlib.util
import json
import shutil
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent


def load(path):
    loader = importlib.machinery.SourceFileLoader(path.replace("/", "_"), str(ROOT / path))
    mod = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    loader.exec_module(mod)
    return mod


class Kuma(unittest.TestCase):
    def test_monitors_from_config(self):
        with mock.patch.dict(sys.modules, {"socketio": types.ModuleType("socketio")}):
            seed = load("kuma/seed_kuma.py")
        cfg = json.loads((ROOT / "kuma/config.example.json").read_text())
        built = [seed.build_monitor(s, cfg, 3) for s in cfg["services"]]
        self.assertEqual([m["type"] for m in built], ["http", "http", "push"])
        self.assertEqual(built[0]["notificationIDList"], {"3": True})
        self.assertEqual(seed.wanted_tags({"tags": ["a"], "pc": "b", "categorie": "c"}), ["a", "b", "c"])
        self.assertEqual((seed.old_name({"old_name": "x"}), seed.old_name({"ancien_nom": "y"})), ("x", "y"))

    def test_resend_interval_is_daily_when_configured(self):
        with mock.patch.dict(sys.modules, {"socketio": types.ModuleType("socketio")}):
            seed = load("kuma/seed_kuma.py")
        cfg = {"default_interval_s": 60, "default_retries": 2, "default_resend_s": 86400}
        self.assertEqual(seed.build_monitor({"name": "x", "type": "http", "url": "http://x", "interval": 120}, cfg, 3)["resendInterval"], 720)
        self.assertEqual(seed.build_monitor({"name": "x", "type": "http", "url": "http://x"}, cfg, 3)["resendInterval"], 1440)
        self.assertEqual(seed.build_monitor({"name": "x", "type": "http", "url": "http://x"}, {**cfg, "default_resend_s": 0}, 3)["resendInterval"], 0)
        self.assertEqual(seed.build_monitor({"name": "x", "type": "http", "url": "http://x", "resend_interval_s": 3600}, cfg, 3)["resendInterval"], 60)

    def test_heartbeat_only_for_a_stable_unit(self):
        push = load("kuma/push_units.py")
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp)
        push.CONFIG = tmp / "kuma.json"
        push.CONFIG.write_text(json.dumps({"kuma_url": "http://kuma", "services": [
            {"type": "push", "unit": "up.service", "push_token": "t1"},
            {"type": "push", "unit": "young.service", "push_token": "t2"}]}))
        with mock.patch.object(push, "active_for", lambda u: 600 if u == "up.service" else 5), \
             mock.patch.object(push.urllib.request, "urlopen") as urlopen, mock.patch("builtins.print"):
            self.assertEqual(push.main(), 0)
        self.assertEqual(urlopen.call_count, 1)
        self.assertIn("/api/push/t1?", urlopen.call_args[0][0])

    def test_status_compiles(self):
        load("kuma/status_kuma.py")


class TsName(unittest.TestCase):
    def test_target_is_read_from_the_main_node(self):
        ts = load("systemd/ts-name")
        served = {"Web": {"box.example.ts.net:8443": {"Handlers": {"/": {"Proxy": "http://127.0.0.1:8420"}}}}}
        with mock.patch.object(ts, "names", lambda: {"dash": 8443}), \
             mock.patch.object(ts.subprocess, "run", return_value=types.SimpleNamespace(stdout=json.dumps(served))):
            self.assertEqual(ts.target("dash"), "http://127.0.0.1:8420")


if __name__ == "__main__":
    unittest.main()
