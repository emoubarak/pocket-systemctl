import contextlib
import importlib.machinery
import importlib.util
import io
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPT = Path(__file__).resolve().parent.parent / "systemd/notify-failure"


def load(config):
    with mock.patch.dict(os.environ, {"NOTIFY_CONFIG": str(config)}):
        loader = importlib.machinery.SourceFileLoader("notify_failure_test", str(SCRIPT))
        mod = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
        loader.exec_module(mod)
    return mod


class Ok:
    status = 200
    def __enter__(self): return self
    def __exit__(self, *a): return False


class NotifyFailure(unittest.TestCase):
    unit = "notify-failure-dryrun-test.service"

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        (self.tmp / "telegram.env").write_text("TELEGRAM_BOT_TOKEN=tok123\nTELEGRAM_CHAT_ID=555\n")
        (self.tmp / "notify.json").write_text(json.dumps({
            "state_dir": str(self.tmp / "state"), "telegram_env": str(self.tmp / "telegram.env"),
            "inbox_jsonl": str(self.tmp / "inbox/alerts.jsonl"), "excluded_units": ["noisy.service"]}))
        self.nf = load(self.tmp / "notify.json")
        self.lines = [f"line {n:02d}" for n in range(12)]
        self.props = {"LoadState": "loaded", "Transient": "no", "FragmentPath": "", "SubState": "failed",
                      "ActiveState": "inactive", "Restart": "no", "Type": "oneshot"}

    def run_main(self):
        def props(unit, *names):
            return {"Result": "exit-code", "Description": "Test"} if "Result" in names else dict(self.props)

        def run(*cmd):
            return "running" if cmd[0] == "systemctl" else "\n".join(self.lines)

        out = io.StringIO()
        with mock.patch.object(self.nf, "props", props), mock.patch.object(self.nf, "run", run), \
             mock.patch.object(self.nf.sys, "argv", ["notify-failure", self.unit]), contextlib.redirect_stdout(out):
            code = self.nf.main()
        return code, out.getvalue()

    def mark(self):
        m = Path(self.nf.STATE) / self.unit
        m.parent.mkdir(parents=True)
        m.write_text("")

    def test_oneshot_alerts_again_within_cooldown(self):
        self.mark()
        code, out = self.run_main()
        self.assertEqual(code, 0)
        self.assertIn("[dry run, nothing sent]", out)
        self.assertIn("line 11", out)

    def test_permanent_service_waits(self):
        self.props["Type"] = "simple"
        self.mark()
        self.assertNotIn("[dry run, nothing sent]", self.run_main()[1])

    def test_self_restarting_unit_stays_quiet_below_loop_threshold(self):
        self.props.update(Restart="on-failure", ActiveState="activating")
        self.assertIn("restarting it by itself", self.run_main()[1])

    def test_excluded(self):
        self.unit = "noisy.service"
        self.assertIn("excluded", self.run_main()[1])

    def test_already_reported_command(self):
        self.nf.ALREADY_REPORTED = ["true"]
        self.assertIn("already reported", self.run_main()[1])

    def test_repair_command_line_is_returned(self):
        self.nf.REPAIR = ["sh", "-c", 'cat >/dev/null; echo "ticket for $1"', "-"]
        self.assertEqual(self.nf.repair("web.service", {}, "boom"), "ticket for web.service")

    def test_notify_command_receives_the_message(self):
        out = self.tmp / "message.json"
        self.nf.NOTIFY_COMMAND = ["sh", "-c", 'cat > "$1"', "-", str(out)]
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertTrue(self.nf.command_alert("web.service", "web failed", "boom"))
        message = json.loads(out.read_text())
        self.assertEqual((message["tool"], message["title"], message["body"], message["level"]),
                         ("pocket-systemctl", "web failed", "boom", "error"))

    def test_a_failing_notify_command_leaves_the_other_channels(self):
        self.nf.NOTIFY_COMMAND = ["false"]
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertFalse(self.nf.command_alert("web.service", "web failed", "boom"))

    def test_long_telegram_message_and_inbox(self):
        calls = []
        with mock.patch.object(self.nf.urllib.request, "urlopen", lambda u, d, timeout=15: calls.append(d.decode()) or Ok()):
            self.assertTrue(self.nf.telegram(self.unit, "x" * 9000))
        self.assertEqual(len(calls), 3)
        self.nf.note_inbox("web.service", "boom")
        line = json.loads((self.tmp / "inbox/alerts.jsonl").read_text())
        self.assertEqual((line["id"], line["source"]), ("web.service", "systemd"))


if __name__ == "__main__":
    unittest.main()
