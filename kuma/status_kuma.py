#!/usr/bin/env python3
"""Monitor states from Kuma's database, read only. Volume: $KUMA_VOLUME (podman), default kuma-data.

    python3 status_kuma.py
"""

import os
import sqlite3
import subprocess
import sys

VOLUME = os.environ.get("KUMA_VOLUME") or "kuma-data"

# heartbeat status as Kuma stores it
STATE = {0: "DOWN", 1: "UP", 2: "PENDING", 3: "MAINTENANCE"}


def volume_path():
    """Host path of the podman volume holding kuma.db."""
    try:
        out = subprocess.run(
            ["podman", "volume", "inspect", VOLUME, "--format", "{{.Mountpoint}}"],
            capture_output=True, text=True, check=True,
        ).stdout.strip()
    except (subprocess.CalledProcessError, FileNotFoundError) as exc:
        print(f"podman volume '{VOLUME}' not found: {exc}", file=sys.stderr)
        print("Has Kuma been started once?", file=sys.stderr)
        return None
    return f"{out}/kuma.db"


def main():
    db = volume_path()
    if not db:
        return 1

    # mode=ro: never write to a database the container has open
    try:
        con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    except sqlite3.OperationalError as exc:
        print(f"cannot read {db}: {exc}", file=sys.stderr)
        return 1

    rows = list(con.execute(
        "SELECT id, name, type, url, active FROM monitor ORDER BY id"
    ))

    down = pending = 0
    for mid, name, mtype, url, active in rows:
        beat = con.execute(
            "SELECT status, ping, msg FROM heartbeat WHERE monitor_id = ? ORDER BY id DESC LIMIT 1",
            (mid,),
        ).fetchone()

        if not active:
            label = "PAUSED"
        elif beat is None:
            label = "PENDING"
        else:
            label = STATE.get(beat[0], "?")

        if label == "DOWN":
            down += 1
        elif label == "PENDING":
            pending += 1

        ping = f"{beat[1]} ms" if beat and beat[1] is not None else "-"
        print(f"{label:11} {ping:>8}  {name}")

        # on DOWN, the reason
        if label == "DOWN" and beat and beat[2]:
            print(f"            └─ {str(beat[2])[:100]}")

    con.close()
    print(f"\n{len(rows)} monitors, {down} DOWN, {pending} pending")
    return 0


if __name__ == "__main__":
    sys.exit(main())
