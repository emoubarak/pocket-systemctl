#!/usr/bin/env python3
"""Heartbeat to Kuma for services that have no port to probe.

Each "type": "push" entry of the config that has a "unit" gets a heartbeat while that systemd user unit has been
active for at least a minute: a unit that loops (starts, dies, restarts) never sends one, and Kuma marks it DOWN after
`interval` seconds. Run it every minute from a timer (see push-units.timer). Standard library only.
Config: $KUMA_CONFIG, default ~/.config/pocket-systemctl/kuma.json.
"""
import json
import os
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

CONFIG = Path(os.environ.get("KUMA_CONFIG") or "~/.config/pocket-systemctl/kuma.json").expanduser()
STABLE_S = 60


def active_for(unit):
    """Seconds since the unit became active, None if it is not."""
    out = subprocess.run(["systemctl", "--user", "show", unit, "-p", "ActiveState", "-p", "ActiveEnterTimestampMonotonic"],
                         capture_output=True, text=True).stdout
    p = dict(l.split("=", 1) for l in out.splitlines() if "=" in l)
    if p.get("ActiveState") != "active":
        return None
    return time.monotonic() - int(p.get("ActiveEnterTimestampMonotonic") or 0) / 1e6


def main():
    cfg = json.loads(CONFIG.read_text(encoding="utf-8"))
    for s in cfg["services"]:
        if s.get("type") != "push" or not s.get("unit"):
            continue
        age = active_for(s["unit"])
        if age is None or age < STABLE_S:
            print(f"{s['unit']}: not active for a minute yet, no heartbeat")
            continue
        url = f"{cfg['kuma_url']}/api/push/{s['push_token']}?" + urllib.parse.urlencode(
            {"status": "up", "msg": f"active for {int(age // 60)} min"})
        try:
            urllib.request.urlopen(url, timeout=10).read()
        except OSError as exc:
            # Never fail the unit: a Kuma still starting or a monitor not declared yet would raise a false alert.
            # A dead Kuma has its own unit, and a missing heartbeat turns the monitor DOWN.
            print(f"{s['unit']}: heartbeat not delivered to Kuma ({exc})", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
