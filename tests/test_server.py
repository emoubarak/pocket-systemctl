"""The server, with stub systemctl, journalctl, podman and systemd-run on PATH: no real unit is ever touched."""
import json
import os
import shutil
import stat
import subprocess
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
STUB = r'''#!/bin/sh
echo "$(basename "$0") $*" >> "$STUB_LOG"
case "$(basename "$0") $*" in
  "systemctl --user show nightly.service"*) echo ActiveState=failed ;;
  "systemctl --user show web.service nightly.timer"*|"systemctl --user show nightly.timer web.service"*)
      for u in "$4" "$5"; do printf 'ActiveState=active\nSubState=running\nUnitFileState=enabled\nMemoryCurrent=1048576\n\n'; done ;;
  "systemctl --user show"*) printf 'ActiveState=active\n' ;;
  "podman ps -a"*) printf 'shop_db_1\trunning\tUp\nshop_job-worker_1\texited\tExited\n' ;;
  "podman ps "*) ;;
  journalctl*) echo "a log line"; echo "Journal file x is truncated, ignoring file." ;;
esac
'''


def load(home, stubs, log):
    env = {"POCKET_SYSTEMCTL_HOME": str(home), "STUB_LOG": str(log), "PATH": f"{stubs}{os.pathsep}{os.environ['PATH']}"}
    mock.patch.dict(os.environ, env).start()
    for k in ("HOST", "PORT"):
        os.environ.pop(k, None)
    import importlib.util
    spec = importlib.util.spec_from_file_location("server_under_test", ROOT / "server.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class Server(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        stubs = self.tmp / "bin"
        stubs.mkdir()
        for name in ("systemctl", "journalctl", "podman", "systemd-run"):
            p = stubs / name
            p.write_text(STUB)
            p.chmod(p.stat().st_mode | stat.S_IEXEC)
        self.log = self.tmp / "calls"
        self.log.write_text("")
        (self.tmp / "tailnet.env").write_text("TAILNET_NAME=box.example.ts.net\nTAILNET_IP=100.64.0.1\n")
        (self.tmp / "config.json").write_text(json.dumps({"title": "My box", "env_file": "tailnet.env",
            "worker_pattern": "-worker_", "allowed_hosts": ["services.{domain}"], "hub_origin": "https://{tailnet}:8531"}))
        (self.tmp / "services.json").write_text(json.dumps({"groups": [{"title": "Apps", "items": [
            {"id": "web", "kind": "systemd", "scope": "user", "unit": "web.service", "name": "Web",
             "links": [{"name": "Open", "url": "https://{tailnet}:1/"}]},
            {"id": "nightly", "kind": "systemd", "scope": "user", "unit": "nightly.timer", "name": "Nightly"},
            {"id": "shop", "kind": "stack", "project": "shop", "name": "Shop"},
            {"id": "lock", "kind": "systemd", "scope": "system", "unit": "vpn.service", "name": "VPN", "readonly": True}]}]}))
        self.s = load(self.tmp, stubs, self.log)
        self.addCleanup(shutil.rmtree, self.tmp)
        self.addCleanup(mock.patch.stopall)

    def calls(self):
        return self.log.read_text().splitlines()

    def test_status(self):
        items = {i["id"]: i for i in self.s.status()["groups"][0]["items"]}
        self.assertEqual(items["web"]["active"], "active")
        self.assertEqual(items["web"]["links"][0]["url"], "https://box.example.ts.net:1/")
        self.assertTrue(items["nightly"]["job_failed"])
        self.assertEqual(items["shop"]["active"], "active")      # the stopped worker does not count
        self.assertEqual([c["worker"] for c in items["shop"]["containers"]], [False, True])

    def test_actions_only_use_listed_names(self):
        items = self.s.items()
        self.assertEqual(self.s.act(items["web"], "restart")[0], 0)
        self.assertIn("systemctl --user restart web.service", self.calls())
        self.assertEqual(self.s.act(items["lock"], "stop")[0], 403)
        self.assertEqual(self.s.act(items["web"], "reboot")[0], 400)
        self.s.act(items["shop"], "stop")
        self.assertIn("podman stop shop_db_1", self.calls())
        self.assertEqual(self.s.logs(items["web"]), "a log line")

    def test_http(self):
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), self.s.Handler)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)
        base = f"http://127.0.0.1:{httpd.server_address[1]}"

        def get(path, data=None, **headers):
            try:
                with urllib.request.urlopen(urllib.request.Request(base + path, data, headers)) as r:
                    return r.status, r.read().decode()
            except urllib.error.HTTPError as e:
                return e.code, e.read().decode()

        code, page = get("/")
        self.assertEqual(code, 200)
        self.assertIn("<title>My box</title>", page)
        self.assertIn('const HUB = "https://box.example.ts.net:8531";', page)
        self.assertNotIn("/*INITIAL*/null", page)
        manifest = json.loads(get("/manifest.webmanifest")[1])
        self.assertEqual(manifest["name"], "My box")
        self.assertEqual(manifest["background_color"], "#09090b")
        self.assertEqual(get("/api/status", Host="evil.example")[0], 403)
        self.assertEqual(get("/api/status", Host="services.example.ts.net")[0], 200)
        self.assertEqual(get("/api/web/start", b"")[0], 403)                      # no X-Services header
        self.assertEqual(get("/api/web/start", b"", **{"X-Services": "1"})[0], 200)
        self.assertEqual(get("/api/nope/start", b"", **{"X-Services": "1"})[0], 404)

    def test_systemd_dates_become_iso_with_offset(self):
        import datetime
        got = datetime.datetime.fromisoformat(self.s.iso("Thu 2026-12-24 10:00:00 CET"))
        self.assertEqual((got.hour, got.utcoffset() is not None), (10, True))
        self.assertEqual(self.s.iso("n/a"), "n/a")
        self.assertIsNone(self.s.iso(""))

    def test_names_reused_by_other_programs(self):
        for name in ("run", "unit_state", "job_failed", "act", "logs", "TAILNET"):
            self.assertTrue(hasattr(self.s, name), name)


@unittest.skipUnless(shutil.which("node"), "node absent")
class Page(unittest.TestCase):
    page = (ROOT / "index.html").read_text(encoding="utf-8")

    def js(self, function, expression):
        import re
        fn = re.search(rf"^function {function}\(.*?(?:\}}$)", self.page, re.M | re.S).group(0)
        out = subprocess.run(["node", "-e", f"{fn};console.log(JSON.stringify({expression}))"],
                             capture_output=True, text=True, check=True).stdout
        return json.loads(out)

    def test_where_each_row_goes(self):
        cases = [{"active": "active"}, {"active": "failed"}, {"active": "partial"}, {"active": "active", "job_failed": True},
                 {"active": "inactive"}, {}, {"active": "activating"}]
        self.assertEqual(self.js("bucket", f"{json.dumps(cases)}.map(bucket)"),
                         ["ok", "needs", "needs", "needs", "stopped", "stopped", "ok"])

    def test_timestamps_are_the_same_instant_in_any_browser_time_zone(self):
        fn = "const f=" + json.dumps(self.page) + ".match(/^function parseTs\\(.*$/m)[0];eval(f);"
        for tz in ("UTC", "Asia/Tokyo"):
            out = subprocess.run(["node", "-e", fn + 'console.log(parseTs("2026-12-24T10:00:00+01:00").toISOString())'],
                                 capture_output=True, text=True, check=True, env=dict(os.environ, TZ=tz)).stdout
            self.assertEqual(out.strip(), "2026-12-24T09:00:00.000Z", tz)

    def test_search_matches_name_desc_unit_and_project(self):
        cases = [{"name": "Web app", "desc": "A small Flask app", "unit": "web.service"},
                 {"name": "Shop", "project": "shop-stack", "desc": "Containers"}]
        self.assertEqual(self.js("matches", f"{json.dumps(cases)}.map(x=>matches(x,'flask'))"), [True, False])
        self.assertEqual(self.js("matches", f"{json.dumps(cases)}.map(x=>matches(x,'SHOP'))"), [False, True])
        self.assertEqual(self.js("matches", f"{json.dumps(cases)}.map(x=>matches(x,'web.service'))"), [True, False])
        self.assertEqual(self.js("matches", f"{json.dumps(cases)}.map(x=>matches(x,'  '))"), [True, True])

    def test_picker_highlight_skips_disabled_options_and_wraps(self):
        opts = [{"v": "a"}, {"v": "b", "d": True}, {"v": "c"}, {"v": "d", "d": True}, {"v": "e"}]
        out = [self.js("pkMoveHot", f"pkMoveHot({json.dumps(opts)}, {h}, {d})")
               for h, d in [(-1, 1), (0, 1), (2, 1), (4, 1), (0, -1), (4, -1), (-1, -1)]]
        self.assertEqual(out, [0, 2, 4, 0, 4, 2, 4])

    def test_page_uses_theme_picker_svg_icons_and_complete_states(self):
        page = self.page
        self.assertNotIn("<select", page.lower())
        self.assertNotIn("⋯", page)
        self.assertIn('aria-haspopup="listbox"', page)
        self.assertIn("pkMoveHot", page)
        self.assertIn('role="option"', page)
        self.assertIn("No services yet", page)
        self.assertIn("Cannot reach the server", page)
        self.assertIn("Clear search", page)
        self.assertIn("Retry", page)


class OtherAccount(unittest.TestCase):
    """Units of another account: a service is read from its control group, sudo is asked rarely."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.addCleanup(mock.patch.stopall)
        self.mod = load(self.tmp, self.tmp, self.tmp / "log")
        self.mod.CGROUP = str(self.tmp / "cgroup")
        self.slice = self.tmp / "cgroup/user.slice/user-4242.slice/user@4242.service/app.slice"
        self.slice.mkdir(parents=True)
        mock.patch.object(self.mod.pwd, "getpwnam", return_value=mock.Mock(pw_uid=4242)).start()
        self.reply = (0, "ActiveState=active\nUnitFileState=enabled")
        self.calls = []
        mock.patch.object(self.mod, "run", side_effect=lambda cmd, *a: self.calls.append(cmd) or self.reply).start()

    def test_polling_asks_sudo_once(self):
        for _ in range(50):
            self.mod.unit_state("user:bob", "web.service")
            self.mod.unit_state("user:bob", "job.timer")
        self.assertEqual(len(self.calls), 2)

    def test_running_service_is_seen_when_sudo_fails(self):
        self.reply = (1, "Failed to get properties")
        self.assertEqual(self.mod.unit_state("user:bob", "web.service")["active"], "inactive")
        (self.slice / "web.service").mkdir()
        (self.slice / "web.service/memory.current").write_text("2048\n")
        state = self.mod.unit_state("user:bob", "web.service")
        self.assertEqual((state["active"], state["memory"]), ("active", 2048))

    def test_timer_is_unknown_when_sudo_fails_not_stopped(self):
        self.reply = (1, "Failed to get properties")
        self.assertEqual(self.mod.unit_state("user:bob", "job.timer")["active"], "unknown")

    def test_an_action_drops_the_kept_state(self):
        item = {"kind": "systemd", "scope": "user:bob", "unit": "job.timer"}
        self.mod.unit_state("user:bob", "job.timer")
        self.mod.act(item, "stop")
        self.reply = (0, "ActiveState=inactive")
        self.assertEqual(self.mod.unit_state("user:bob", "job.timer")["active"], "inactive")


if __name__ == "__main__":
    unittest.main()
