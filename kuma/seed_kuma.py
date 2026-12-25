#!/usr/bin/env python3
"""Declare Uptime Kuma monitors from a JSON file.

Kuma has no REST API for monitors: everything goes through socket.io. This script connects, creates the admin account
on the first run, then creates or updates one monitor per service of the config. It is idempotent: a monitor with the
same name is updated, never duplicated. Renaming: put the new name in "name" and the old one in "old_name" (monitor and
"ntfy" notification); "renamed_tags": {"old": "new"} does the same for tags. History is kept.

Config: $KUMA_CONFIG, default ~/.config/pocket-systemctl/kuma.json (see kuma/config.example.json).

    python3 seed_kuma.py [--dry-run] [--prune] [--password XXX] [--test-notification]

Needs python-socketio[client] (run.sh provides it with uv).
"""

import argparse
import json
import os
import secrets
import string
import subprocess
import sys
import threading
from pathlib import Path

import socketio

CONFIG_PATH = Path(os.environ.get("KUMA_CONFIG") or "~/.config/pocket-systemctl/kuma.json").expanduser()


def gen_password(length=24):
    """Random password (Kuma refuses weak ones)."""
    alphabet = string.ascii_letters + string.digits + "-_"
    return "".join(secrets.choice(alphabet) for _ in range(length))


def build_monitor(svc, defaults, notif_id=None):
    """A config entry as a Kuma monitor. notif_id: the ntfy notification, set on every monitor."""
    expect = svc.get("expect", 200)
    mtype = svc.get("type", "http")

    # Common base: the defaults of the web front end (EditMonitor.vue), so the monitor stays editable in the UI.
    interval = svc.get("interval", defaults["default_interval_s"])
    resend_s = svc.get("resend_interval_s", defaults.get("default_resend_s", 0))  # 0 = notify once, then never again
    monitor = {
        "name": svc["name"],
        "type": mtype,
        "parent": None,
        "method": "GET",
        "interval": interval,
        "retryInterval": svc.get("retry_interval", defaults["default_interval_s"]),
        "resendInterval": round(resend_s / interval) if resend_s else 0,
        "maxretries": svc.get("retries", defaults["default_retries"]),
        "retryOnlyOnStatusCodeFailure": False,
        "notificationIDList": {str(notif_id): True} if notif_id else {},
        "ignoreTls": bool(svc.get("ignore_tls", False)),
        "upsideDown": False,
        "expiryNotification": False,
        "domainExpiryNotification": False,
        "maxredirects": 10,
        "accepted_statuscodes": ["200-299"],
        "saveResponse": False,
        "saveErrorResponse": False,
        "responseMaxLength": 1024,
        "dns_resolve_type": "A",
        "dns_resolve_server": "",
        "proxyId": None,
        "basic_auth_user": "",
        "basic_auth_pass": "",
        "bearer_token": "",
        "authMethod": None,
        "httpBodyEncoding": "json",
        "description": svc.get("note", ""),
        "conditions": [],
        "kafkaProducerBrokers": [],
        "kafkaProducerSaslOptions": {"mechanism": "None"},
        "cacheBust": False,
        "kafkaProducerSsl": False,
        "kafkaProducerAllowAutoTopicCreation": False,
        "gamedigGivenPortOnly": True,
        "gamedigToken": "",
        "remote_browser": None,
        "screenshot_delay": 0,
        "rabbitmqNodes": [],
        "rabbitmqUsername": "",
        "rabbitmqPassword": "",
        "system_service_name": "",
        "sshAuthMethod": "password",
        "wsSubprotocol": "",
        "wsIgnoreSecWebsocketAcceptHeader": False,
        "ipFamily": None,
        "active": True,
    }

    # "push" monitor: the service calls <kuma_url>/api/push/<token>; without a call for `interval` seconds it is DOWN.
    if mtype == "push":
        monitor["pushToken"] = svc["push_token"]
        monitor["url"] = "https://"
    # A raw port: Kuma wants a URL on top of hostname and port.
    elif mtype == "port":
        monitor["url"] = f"{svc['host']}:{svc['port']}"
        monitor["hostname"] = svc["host"]
        monitor["port"] = svc["port"]
        # accepted_statuscodes stays mandatory: the server calls .every() on it for every type, "port" included.
    else:
        monitor["url"] = svc["url"]

    # Only for http (401 means alive): for json-query `expect` is the value expected in the JSON, not a status code.
    if mtype == "http" and expect != 200:
        monitor["accepted_statuscodes"] = [f"{expect}-{expect}"]

    # Chrome DevTools answers 200 with an empty body when the browser hangs: also check a JSON field. "contains" by
    # default, since $.Browser is "Chrome/<version>" and "==" would always fail.
    if mtype == "json-query" and "json_path" in svc:
        monitor["jsonPath"] = svc["json_path"]
        monitor["jsonPathOperator"] = svc.get("json_operator", "contains")
        monitor["expectedValue"] = str(expect)

    return monitor


def ntfy_notification(cfg):
    """The "ntfy" notification of the config; the topic is read from its own secrets file. None without the key."""
    n = cfg.get("ntfy")
    if not n:
        return None
    key = n.get("topic_key", "NTFY_TOPIC")
    topic = ""
    for line in Path(n["topic_file"]).expanduser().read_text(encoding="utf-8").splitlines():
        if line.startswith(key + "="):
            topic = line.split("=", 1)[1].strip().strip("'\"")
    if not topic:
        raise SystemExit(f"{key} missing from {n['topic_file']}")
    return {"name": n["name"], "type": "ntfy", "isDefault": True, "applyExisting": True, "active": True,
            "ntfyserverurl": n.get("server", "https://ntfy.sh"), "ntfytopic": topic,
            "ntfyPriority": n.get("priority", 4), "ntfyAuthenticationMethod": "none"}


def ensure_notification(sio, wanted, existing, old_name=None):
    """Create or update the ntfy notification (same name, or old_name after a rename); returns its id."""
    found = next((x for x in existing if x.get("name") == wanted["name"]), None) \
        or next((x for x in existing if old_name and x.get("name") == old_name), None)
    res = sio.call("addNotification", (wanted, found["id"] if found else None), timeout=20)
    if not res.get("ok"):
        raise SystemExit(f"ntfy notification refused: {res.get('msg')}")
    nid = found["id"] if found else res.get("id")
    print(f"{'updated' if found else 'created'} notification {wanted['name']} (id {nid}, default on every monitor)")
    return nid


TAG_COLOR = "#64748B"


def wanted_tags(svc):
    """Tags of an entry: "tags": [...], plus the "pc" and "categorie" keys."""
    return [t for t in [*svc.get("tags", []), svc.get("pc"), svc.get("categorie")] if t]


def old_name(entry):
    return entry.get("old_name") or entry.get("ancien_nom")


def rename_tags(sio, renames, dry_run=False):
    """Rename existing tags (their monitors keep them) instead of creating a second one next to them."""
    tags = {t["name"]: t for t in sio.call("getTags", timeout=20).get("tags", [])}
    changed = 0
    for old, new in renames.items():
        if old not in tags or new in tags:
            continue
        if dry_run:
            print(f"[dry-run] would rename tag {old} -> {new}")
            continue
        t = tags[old]
        res = sio.call("editTag", {"id": t["id"], "name": new, "color": t["color"]}, timeout=20)
        print(f"tag {old} -> {new}" + ("" if res.get("ok") else f"  FAILED {res.get('msg')}"))
        changed += 1 if res.get("ok") else 0
    return changed


def ensure_tags(sio, wanted, colors):
    """Create the missing tags; returns ({name: id}, number created)."""
    res = sio.call("getTags", timeout=20)
    ids = {t["name"]: t["id"] for t in res.get("tags", [])}
    created = 0
    for name in sorted(wanted - ids.keys()):
        res = sio.call("addTag", {"name": name, "color": colors.get(name, TAG_COLOR)}, timeout=20)
        if res.get("ok"):
            ids[name] = res["tag"]["id"]
            created += 1
            print(f"+ tag {name}")
        else:
            print(f"FAILED tag {name} -> {res.get('msg')}")
    return ids, created


def restart_kuma(unit):
    """Kuma's Prometheus metrics take their labels (tag names) at startup: a tag created or renamed afterwards makes it
    log a long error per monitor and per heartbeat. So restart it after any tag change."""
    print(f"Tags changed: restarting {unit} (Prometheus labels are read at startup)")
    res = subprocess.run(["systemctl", "--user", "restart", unit], capture_output=True, text=True)
    if res.returncode:
        print(f"FAILED to restart {unit}: {res.stderr.strip()}", file=sys.stderr)


def sync_monitor_tags(sio, monitor_id, names, tag_ids):
    """Attach to a monitor the wanted tags it does not have yet."""
    res = sio.call("getMonitor", monitor_id, timeout=20)
    have = {t["tag_id"] for t in res.get("monitor", {}).get("tags", [])}
    for name in names:
        if name in tag_ids and tag_ids[name] not in have:
            sio.call("addMonitorTag", (tag_ids[name], monitor_id, ""), timeout=20)


def set_paused(sio, monitor_id, svc):
    """"paused": true keeps the monitor and its history without alerts (a service stopped on purpose)."""
    paused = svc.get("paused", svc.get("en_pause"))
    res = sio.call("pauseMonitor" if paused else "resumeMonitor", monitor_id, timeout=20)
    if paused:
        print(f"     paused: {svc['name']}" + ("" if res.get("ok") else f"  -> {res.get('msg')}"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true", help="write nothing to Kuma")
    ap.add_argument("--prune", action="store_true", help="delete monitors no longer listed in the config")
    ap.add_argument("--password", help="admin password to use if the account does not exist yet")
    ap.add_argument("--test-notification", action="store_true",
                    help="send one test message through the ntfy notification")
    args = ap.parse_args()

    if not CONFIG_PATH.exists():
        print(f"{CONFIG_PATH} not found: copy kuma/config.example.json there.", file=sys.stderr)
        return 2

    cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    base = cfg["kuma_url"]
    user = cfg["kuma_user"]
    services = cfg["services"]

    # Password: the config one, else --password, else generated and written back to the config.
    password = cfg.get("kuma_pass")
    generated = False
    if not password or password == "CHANGE_ME":
        password = args.password or gen_password()
        generated = True

    # The server PUSHES "setup" (no account) or "loginRequired" right after the connection.
    state = {"needs_setup": False, "ready": threading.Event()}

    # getMonitorList() only returns {ok:true}: the list arrives in the "monitorList" event.
    listing = {"monitors": {}, "ready": threading.Event()}
    notifs = {"list": [], "ready": threading.Event()}

    sio = socketio.Client(logger=False, reconnection=False)

    @sio.on("setup")
    def _on_setup():
        state["needs_setup"] = True
        state["ready"].set()

    @sio.on("loginRequired")
    def _on_login_required():
        state["ready"].set()

    @sio.on("notificationList")
    def _on_notification_list(data):
        notifs["list"] = data or []
        notifs["ready"].set()

    @sio.on("monitorList")
    def _on_monitor_list(data):
        listing["monitors"] = data or {}
        listing["ready"].set()

    try:
        sio.connect(base, wait_timeout=15)
    except Exception as exc:
        print(f"Cannot connect to {base}: {exc}", file=sys.stderr)
        print("Is Kuma running?", file=sys.stderr)
        return 1

    try:
        if not state["ready"].wait(timeout=15):
            print("The server sent neither 'setup' nor 'loginRequired'.", file=sys.stderr)
            return 1

        if state["needs_setup"]:
            if args.dry_run:
                print(f"[dry-run] would create the admin account '{user}', then {len(services)} monitors")
                return 0
            else:
                # several handler arguments go in a tuple
                res = sio.call("setup", (user, password), timeout=30)
                if not res.get("ok"):
                    print(f"Account creation refused: {res.get('msg')}", file=sys.stderr)
                    return 1
                print(f"+ admin account '{user}' created")

        res = sio.call("login", {"username": user, "password": password}, timeout=15)
        if not res.get("ok"):
            if res.get("tokenRequired"):
                print("2FA is on for this account: turn it off or use the web interface.", file=sys.stderr)
            else:
                print(f"Login refused: {res.get('msg', res)}", file=sys.stderr)
            return 1

        if generated and not args.dry_run:
            cfg["kuma_pass"] = password
            CONFIG_PATH.write_text(json.dumps(cfg, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            CONFIG_PATH.chmod(0o600)

        notif_id = None
        wanted_notif = ntfy_notification(cfg)
        if wanted_notif and not args.dry_run:
            notifs["ready"].wait(timeout=15)   # pushed by the server right after login
            notif_id = ensure_notification(sio, wanted_notif, notifs["list"], old_name(cfg["ntfy"]))
            if args.test_notification:
                res = sio.call("testNotification", wanted_notif, timeout=30)
                print(f"ntfy test: {'sent' if res.get('ok') else 'FAILED'} ({res.get('msg')})")

        listing["ready"].clear()
        sio.call("getMonitorList", timeout=20)
        if not listing["ready"].wait(timeout=15):
            print("The monitor list never arrived.", file=sys.stderr)
            return 1
        existing = list(listing["monitors"].values())
        by_name = {m["name"]: m for m in existing}

        created = updated = 0
        tags_changed = rename_tags(sio, cfg.get("renamed_tags", cfg.get("tags_renommes", {})), args.dry_run)
        tag_ids, n = ({}, 0) if args.dry_run else ensure_tags(sio, {t for s in services for t in wanted_tags(s)}, cfg.get("tag_colors", {}))
        tags_changed += n
        for svc in services:
            monitor = build_monitor(svc, cfg, notif_id)
            found = by_name.get(svc["name"]) or by_name.get(old_name(svc))

            if args.dry_run:
                verb = "update" if found else "create"
                where = svc.get("url") or (f"{svc['host']}:{svc['port']}" if "host" in svc else svc.get("type", "?"))
                print(f"[dry-run] {verb} {svc['name']}  ({where})")
                continue

            if found:
                # editMonitor wants the whole object: start from the existing one
                res = sio.call("getMonitor", found["id"], timeout=20)
                if not res.get("ok"):
                    print(f"FAILED to read {svc['name']} -> {res.get('msg')}")
                    continue
                full = res["monitor"]
                full.update(monitor)
                full["id"] = found["id"]
                res = sio.call("editMonitor", full, timeout=20)
                ok = "updated" if res.get("ok") else "FAILED update"
                updated += 1 if res.get("ok") else 0
                print(f"{ok} {svc['name']}" + ("" if res.get("ok") else f"  -> {res.get('msg')}"))
                sync_monitor_tags(sio, found["id"], wanted_tags(svc), tag_ids)
                set_paused(sio, found["id"], svc)
            else:
                res = sio.call("add", monitor, timeout=20)
                ok = "created" if res.get("ok") else "FAILED"
                created += 1 if res.get("ok") else 0
                print(f"{ok}  {svc['name']}" + ("" if res.get("ok") else f"  -> {res.get('msg')}"))
                if res.get("ok"):
                    sync_monitor_tags(sio, res["monitorID"], wanted_tags(svc), tag_ids)
                    set_paused(sio, res["monitorID"], svc)

        if args.prune and not args.dry_run:
            managed = {s["name"] for s in services}
            for m in existing:
                if m["name"] not in managed:
                    sio.call("deleteMonitor", (m["id"], False), timeout=20)
                    print(f"deleted {m['name']}")

        print(f"\n{created} created, {updated} updated.")
        print(f"Dashboard: {base}")
        if generated:
            print(f"Admin password saved in {CONFIG_PATH} (chmod 600)")
    finally:
        sio.disconnect()
    if tags_changed and not args.dry_run:
        restart_kuma(cfg.get("kuma_unit", "kuma.service"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
