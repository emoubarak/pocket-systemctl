#!/usr/bin/env python3
"""pocket-systemctl: a phone-friendly page to start, stop and restart systemd units and podman stacks and read their logs.

The browser only ever sends an identifier listed in services.json and a known action: no unit name and no command
comes from the client. There is no login: listen on localhost or on a private network (VPN), never on the Internet.

Configuration (see docs/instance.md): $POCKET_SYSTEMCTL_HOME (default ~/.config/pocket-systemctl) holds
config.toml (or config.json) and services.json. Without a services.json there, the files of examples/ are used.

Reusable from another program (load this file by path): run, unit_state, job_failed, act, logs, TAILNET. index.html
carries four HTML comments (HEAD, TOP, DIALOGS, HOOKS) and reads window.HOOKS (top, extra, phrases).
"""
import concurrent.futures
import datetime
import json
import os
import pwd
import socket
import subprocess
import sys
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

DIR = os.path.dirname(os.path.abspath(__file__))


def user_dir():
    """The instance folder: POCKET_SYSTEMCTL_HOME, else ~/.config/pocket-systemctl."""
    home = os.environ.get("POCKET_SYSTEMCTL_HOME") or os.path.join(
        os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "pocket-systemctl")
    return os.path.expanduser(home)


def instance_dir():
    """Where services.json is read from: the instance folder, else examples/."""
    home = user_dir()
    return home if os.path.isfile(os.path.join(home, "services.json")) else os.path.join(DIR, "examples")


HOME = instance_dir()


def config_file():
    """The configuration file: POCKET_SYSTEMCTL_CONFIG, else config.toml or config.json of the instance folder."""
    named = os.environ.get("POCKET_SYSTEMCTL_CONFIG")
    if named:
        return os.path.expanduser(named)
    toml, old = (os.path.join(user_dir(), n) for n in ("config.toml", "config.json"))
    # config.json is the older format and stays read; a config.toml next to it wins only if it sets something
    if os.path.isfile(old) and not (os.path.isfile(toml) and read_config(toml)):
        return old
    return toml


def read_config(path):
    """A .toml or .json configuration file; {} when it does not exist."""
    try:
        with open(path, "rb") as f:
            if path.endswith(".toml"):
                import tomllib  # Python 3.11
                return tomllib.load(f)
            return json.load(f)
    except FileNotFoundError:
        return {}


def settings():
    """The instance's configuration (every key is optional), else the one of examples/ when the folder has none."""
    path = config_file()
    if not os.path.isfile(path) and HOME != user_dir():
        return read_config(os.path.join(HOME, "config.json"))
    return read_config(path)


CONFIG = settings()


def path_in_home(p):
    return os.path.join(HOME, os.path.expanduser(p))


def read_env(path):
    """KEY=VALUE file (the format systemd's EnvironmentFile= reads). Missing file: empty."""
    env = {}
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                if "=" in line and not line.lstrip().startswith("#"):
                    k, v = line.strip().split("=", 1)
                    env[k] = v.strip("'\"")
    except FileNotFoundError:
        pass
    return env


TAILNET = read_env(path_in_home(CONFIG["env_file"])) if CONFIG.get("env_file") else {}


def variables():
    """{name} placeholders usable in services.json and allowed_hosts: config "vars", plus the Tailscale shortcuts when
    env_file defines TAILNET_NAME and TAILNET_IP."""
    out = {}
    name = TAILNET.get("TAILNET_NAME")
    if name:
        out["tailnet"] = name
        out["domain"] = out["domaine"] = name.split(".", 1)[-1]
    if TAILNET.get("TAILNET_IP"):
        out["tailnet_ip"] = TAILNET["TAILNET_IP"]
    out.update(CONFIG.get("vars", {}))
    return out


def fill(text):
    for k, v in variables().items():
        text = text.replace("{" + k + "}", str(v))
    return text


PORT = int(os.environ.get("PORT") or CONFIG.get("port") or 8440)
HOST = os.environ.get("HOST") or fill(CONFIG.get("host") or "127.0.0.1")
TITLE = CONFIG.get("title") or "Services"
DESCRIPTION = CONFIG.get("description") or "Start, stop, read the log"
WORKER_PATTERN = CONFIG.get("worker_pattern") or ""   # containers started on demand by a reconciler
ALLOWED_HOSTS = {HOST, "127.0.0.1", "localhost", socket.gethostname()}
if TAILNET.get("TAILNET_NAME"):
    ALLOWED_HOSTS |= {TAILNET["TAILNET_NAME"], TAILNET["TAILNET_NAME"].split(".")[0]}
ALLOWED_HOSTS |= {fill(h) for h in CONFIG.get("allowed_hosts", [])}


def config():
    """services.json, placeholders filled in. Read at every request: edit it, reload the page."""
    with open(os.path.join(HOME, "services.json"), encoding="utf-8") as f:
        return json.loads(fill(f.read()))


def items():
    return {it["id"]: it for g in config()["groups"] for it in g["items"]}


def run(cmd, timeout=60):
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return 124, f"{cmd[0]} is not responding (timed out after {timeout} s)"
    except OSError as e:
        return 127, f"{cmd[0]}: {e}"
    return p.returncode, (p.stdout + p.stderr).strip()


def detached(cmd):
    """Run cmd in its own systemd scope, so that stopping or restarting this page does not kill what it started."""
    return ["systemd-run", "--user", "--scope", "--collect", "--quiet", *cmd]


def sysctl(scope):
    if scope.startswith("user:"):   # user units of another account: sudoers lists each exact command
        return ["sudo", "-n", "/usr/bin/systemctl", "--user", "-M", scope[5:] + "@"]
    return ["systemctl", "--user"] if scope == "user" else ["systemctl", "--no-ask-password"]


CGROUP = "/sys/fs/cgroup"

# A sudoers rule for a "user:<name>" scope matches this exact string: changing it breaks existing rules.
PROPS = "ActiveState,SubState,UnitFileState,ActiveEnterTimestamp,MemoryCurrent,NextElapseUSecRealtime,LastTriggerUSec,Result,LoadState"


# Each `systemctl -M <account>@` opens a login session, and systemd may never close it (seen on 259: 8192 of them, the
# logind limit, after a week of polling). So another account's units are asked for rarely, and a service is read from its
# control group, which needs neither sudo nor a session.
OTHER_ACCOUNT_TTL = 3600
_other_account = {}
_other_lock = threading.Lock()


def _cgroup_state(account, unit):
    """State of another account's service read from the kernel; None when it cannot be told (timer, no user manager)."""
    if not unit.endswith(".service"):
        return None
    try:
        uid = pwd.getpwnam(account).pw_uid
        with os.scandir(f"{CGROUP}/user.slice/user-{uid}.slice/user@{uid}.service") as slices:
            found = [p for s in slices if s.is_dir() for p in (f"{s.path}/{unit}",) if os.path.isdir(p)]
    except (KeyError, OSError):
        return None
    if not found:
        return {"active": "inactive", "sub": "dead", "memory": None, "since": None}
    try:
        with open(f"{found[0]}/memory.current", encoding="utf-8") as f:
            memory = int(f.read())
    except (OSError, ValueError):
        memory = None
    since = datetime.datetime.fromtimestamp(int(os.stat(found[0]).st_mtime)).astimezone().isoformat()
    return {"active": "active", "sub": "running", "memory": memory, "since": since}


def _other_account_state(scope, unit):
    key = (scope, unit)
    with _other_lock:
        kept = _other_account.get(key)
        if not kept or time.monotonic() - kept[0] > OTHER_ACCOUNT_TTL:
            code, out = run(sysctl(scope) + ["show", unit, "-p", PROPS])
            kept = (time.monotonic(), _unit_dict(out if code == 0 else ""))
            _other_account[key] = kept
    state = dict(kept[1])
    live = _cgroup_state(scope[5:], unit)
    if live and not (live["active"] == "inactive" and state["active"] == "failed"):
        state.update(live)
    state["active"] = state["active"] or "unknown"
    return state


def unit_state(scope, unit):
    if scope.startswith("user:"):
        return _other_account_state(scope, unit)
    _, out = run(sysctl(scope) + ["show", unit, "-p", PROPS])
    return _unit_dict(out)


def unit_states(scope, units):
    """One `systemctl show` for many units (blocks in the order asked, one blank line apart). Another account's units
    (user:<name>) go one by one: sudoers allows that exact command only."""
    units = list(units)
    if scope.startswith("user:") or len(units) < 2:
        with concurrent.futures.ThreadPoolExecutor(4) as pool:
            return dict(zip(units, pool.map(lambda u: unit_state(scope, u), units)))
    code, out = run(sysctl(scope) + ["show", *units, "-p", PROPS])
    blocks = out.split("\n\n")
    if code != 0 or len(blocks) != len(units):
        return {u: unit_state(scope, u) for u in units}
    return dict(zip(units, map(_unit_dict, blocks)))


def iso(ts):
    """systemd prints server local time ("Thu 2026-12-24 10:00:00 CET"): make it an ISO date with its offset, so that
    a browser in another time zone reads the same instant."""
    if not ts:
        return None
    try:
        return datetime.datetime.strptime(" ".join(ts.split()[1:3]), "%Y-%m-%d %H:%M:%S").astimezone().isoformat()
    except ValueError:
        return ts


def _unit_dict(out):
    s = dict(l.split("=", 1) for l in out.splitlines() if "=" in l)
    mem = s.get("MemoryCurrent", "")
    return {
        "active": s.get("ActiveState"), "sub": s.get("SubState"), "boot": s.get("UnitFileState"),
        "since": iso(s.get("ActiveEnterTimestamp")), "result": s.get("Result"),
        "memory": int(mem) if mem.isdigit() else None,
        "next": iso(s.get("NextElapseUSecRealtime")), "last": iso(s.get("LastTriggerUSec")), "loaded": s.get("LoadState"),
    }


def job_failed(scope, unit):
    """True when the job of a timer (<name>.service) has failed while the timer itself stays "active".
    Not for another account: sudoers only allows the listed commands."""
    if not unit.endswith(".timer") or scope.startswith("user:"):
        return False
    return unit_state(scope, unit[:-len(".timer")] + ".service")["active"] == "failed"


def is_stack(it):
    return it["kind"] in ("stack", "pile")


def is_worker(name):
    return bool(WORKER_PATTERN) and WORKER_PATTERN in name


def stack_containers(project):
    _, out = run(["podman", "ps", "-a", "--filter", f"label=io.podman.compose.project={project}",
                  "--format", "{{.Names}}\t{{.State}}\t{{.Status}}"])
    rows = [l.split("\t") for l in out.splitlines() if l.count("\t") == 2]
    return [{"name": n, "state": st, "status": stat, "worker": is_worker(n)} for n, st, stat in rows]


def ports_down(project):
    """Published ports of running containers that do not answer (container "running" but port dead)."""
    _, out = run(["podman", "ps", "--filter", f"label=io.podman.compose.project={project}", "--format", "{{.Names}}\t{{.Ports}}"])
    down = []
    for line in out.splitlines():
        name, _, ports = line.partition("\t")
        if is_worker(name):
            continue
        for p in ports.split(", "):
            host = p.split("->")[0]
            if ":" not in host or "/tcp" not in p:
                continue
            addr, port = host.rsplit(":", 1)
            try:
                socket.create_connection((addr if addr not in ("", "0.0.0.0") else "127.0.0.1", int(port)), 0.4).close()
            except (OSError, ValueError):
                down.append(host)
    return down


def status():
    cfg = config()
    # one `systemctl show` per scope instead of one per unit: the page waits on this
    wanted = {(it["scope"], it["unit"]) for g in cfg["groups"] for it in g["items"] if it["kind"] == "systemd"}
    wanted |= {("user", it["reconciler"]) for g in cfg["groups"] for it in g["items"] if is_stack(it) and it.get("reconciler")}
    by_scope = {}
    for scope, unit in wanted:
        by_scope.setdefault(scope, []).append(unit)
    states = {}
    projects = list({it["project"] for g in cfg["groups"] for it in g["items"] if is_stack(it)})
    with concurrent.futures.ThreadPoolExecutor(8) as pool:
        stacks = pool.map(lambda p: (stack_containers(p), ports_down(p)), projects)
        for scope, got in zip(by_scope, pool.map(lambda sc: unit_states(sc, by_scope[sc]), by_scope)):
            states.update({(scope, u): v for u, v in got.items()})
        stacks = dict(zip(projects, stacks))
    groups = []
    for g in cfg["groups"]:
        out = []
        for it in g["items"]:
            s = dict(it)
            if it["kind"] == "systemd":
                s.update(states[(it["scope"], it["unit"])])
                s["job_failed"] = job_failed(it["scope"], it["unit"])
            else:
                s["kind"] = "pile"   # the name the page uses
                cs, down = stacks[it["project"]]
                s["containers"] = cs
                running = [c for c in cs if c["state"] == "running"]
                if it.get("reconciler"):
                    s["reconciler_state"] = states[("user", it["reconciler"])]
                core = [c for c in cs if not c["worker"]]
                s["active"] = "active" if core and all(c["state"] == "running" for c in core) else (
                    "partial" if running else "inactive")
                if s["active"] == "active" and down:
                    s["active"] = "partial"
                    s["desc"] = "Containers are running but some ports do not respond: try Restart"
            out.append(s)
        groups.append({"title": g["title"], "fold": g.get("fold", False), "items": out})
    return {"groups": groups}


def act(it, action, arg=None):
    try:
        return _act(it, action, arg)
    finally:   # another account's unit: read its new state, not the one kept from before the action
        with _other_lock:
            _other_account.pop((it.get("scope"), it.get("unit")), None)


def _act(it, action, arg=None):
    if it.get("readonly"):
        return 403, "This service is read-only here."
    if it["kind"] == "systemd":
        scope, unit = it["scope"], it["unit"]
        if action in ("start", "stop", "restart"):
            return run(sysctl(scope) + [action, unit], 120)
        if action in ("enable", "disable"):
            if it.get("noboot"):
                return 400, "Startup is managed elsewhere (Quadlet), it cannot be changed here."
            if scope != "system":
                return run(sysctl(scope) + [action, unit])
            return run(["sudo", "-n", "/usr/bin/systemctl", action, unit])
    if is_stack(it):
        names = [c["name"] for c in stack_containers(it["project"])]
        rec = it.get("reconciler")

        def stop_stack():
            if rec:
                run(["systemctl", "--user", "stop", rec])
            running = [c["name"] for c in stack_containers(it["project"]) if c["state"] == "running"]
            return run(["podman", "stop", *running], 180) if running else (0, "")

        def start_stack():
            # With a reconciler, it restarts the worker containers itself.
            core = [n for n in names if not (rec and is_worker(n))]
            rc, out = run(detached(["podman", "start", *core]), 180)
            if rec:
                rc2, out2 = run(["systemctl", "--user", "restart", rec])
                rc, out = rc or rc2, "\n".join(x for x in (out, out2) if x)
            return rc, out

        if action == "stop":
            return stop_stack()
        if action == "start":
            return start_stack()
        if action == "restart":
            rc, out = stop_stack()
            if rc:
                return rc, out
            # Let podman finish cleaning up (conmon, ports) before starting again, otherwise "conmon killed".
            for _ in range(20):
                if not any(c["state"] in ("running", "stopping") for c in stack_containers(it["project"])):
                    break
                time.sleep(0.5)
            time.sleep(3)
            return start_stack()
    return 400, "Unknown action."


def journal(cmd):
    """journalctl without the "Journal file ... is truncated, ignoring file." warning, repeated at every read while a
    journal file is damaged: it says nothing about the service and hides the last line."""
    return "\n".join(l for l in run(cmd)[1].splitlines()
                     if not (l.startswith("Journal file ") and l.endswith("is truncated, ignoring file.")))


def logs(it, container=None):
    if it.get("private"):
        return "Private log: it stays with its user, this page does not read it."
    if it["kind"] == "systemd":
        cmd = ["journalctl", "--no-pager", "-n", "150", "-o", "short-iso"]
        cmd += ["--user-unit", it["unit"]] if it["scope"] == "user" else ["-u", it["unit"]]
        return journal(cmd)
    names = [c["name"] for c in stack_containers(it["project"])]
    if container not in names:
        container = next((n for n in names if not is_worker(n)), None)
    if not container:
        return "No containers."
    out = run(["podman", "logs", "--tail", "150", container])[1]
    if it.get("reconciler"):
        out = journal(["journalctl", "--no-pager", "-n", "40", "-o", "short-iso", "--user-unit", it["reconciler"]]) \
            + "\n\n--- " + container + " ---\n" + out
    return out


def page():
    with open(os.path.join(DIR, "index.html"), encoding="utf-8") as f:
        html = f.read()
    title = TITLE.replace("&", "&amp;").replace("<", "&lt;")
    html = html.replace("<title>Services</title>", f"<title>{title}</title>").replace("<h1>Services</h1>", f"<h1>{title}</h1>")
    html = html.replace("/*HUB*/null", json.dumps(CONFIG.get("hub_origin") and fill(CONFIG["hub_origin"])).replace("</", "<\\/"))
    # The state is embedded in the page: it shows up complete at once, without a first call.
    return html.replace("/*INITIAL*/null", json.dumps(status()).replace("</", "<\\/"))


def manifest():
    icons = [{"src": f"/icons/icon-{n}.png", "sizes": f"{s}x{s}", "type": "image/png", "purpose": p}
             for n, s, p in (("192", 192, "any"), ("512", 512, "any"), ("maskable-512", 512, "maskable"))]
    return {"name": TITLE, "short_name": TITLE, "description": DESCRIPTION, "id": "/", "start_url": "/", "scope": "/",
            "display": "standalone", "lang": "en", "background_color": "#09090b", "theme_color": "#09090b", "icons": icons}


STATIC = {
    "/favicon.svg": ("favicon.svg", "image/svg+xml"), "/favicon.ico": ("favicon.svg", "image/svg+xml"),
    "/icons/icon-192.png": ("icons/icon-192.png", "image/png"), "/icons/icon-512.png": ("icons/icon-512.png", "image/png"),
    "/icons/icon-maskable-512.png": ("icons/icon-maskable-512.png", "image/png"),
    "/fonts/Geist.woff2": ("fonts/Geist.woff2", "font/woff2"),
    "/fonts/GeistMono.woff2": ("fonts/GeistMono.woff2", "font/woff2"),
    "/fonts/Inter.woff2": ("fonts/Inter.woff2", "font/woff2"),
}


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, body, ctype="application/json; charset=utf-8"):
        b = body if isinstance(body, bytes) else (body if isinstance(body, str) else json.dumps(body)).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def _host_ok(self):
        # Against DNS rebinding: only this machine's own addresses and names are accepted.
        host = (self.headers.get("Host") or "").split(":")[0]
        return host in ALLOWED_HOSTS

    def handle_one_request(self):
        try:
            super().handle_one_request()
        except Exception as e:  # a code error must never cut the connection without an answer
            try:
                self._send(500, {"error": f"{type(e).__name__}: {e}"})
            except Exception:
                pass

    def do_GET(self):
        if not self._host_ok():
            return self._send(403, {"error": "host refused"})
        if self.path in ("/", "/index.html"):
            return self._send(200, page(), "text/html; charset=utf-8")
        if self.path in STATIC:
            name, ctype = STATIC[self.path]
            with open(os.path.join(DIR, name), "rb") as f:
                return self._send(200, f.read(), ctype)
        if self.path == "/manifest.webmanifest":
            return self._send(200, manifest(), "application/manifest+json")
        if self.path == "/api/status":
            return self._send(200, status())
        if self.path.startswith("/api/logs/"):
            parts = self.path.split("/")[3:]
            it = items().get(parts[0])
            if not it:
                return self._send(404, {"error": "unknown"})
            return self._send(200, {"logs": logs(it, parts[1] if len(parts) > 1 else None)})
        self._send(404, {"error": "not found"})

    def do_POST(self):
        if not self._host_ok():
            return self._send(403, {"error": "host refused"})
        # A form posted from another site cannot set this header.
        if self.headers.get("X-Services") != "1":
            return self._send(403, {"error": "refused"})
        parts = self.path.split("/")  # /api/<id>/<action>[/<arg>]
        if len(parts) < 4 or parts[1] != "api":
            return self._send(404, {"error": "not found"})
        it = items().get(parts[2])
        if not it:
            return self._send(404, {"error": "unknown service"})
        code, out = act(it, parts[3], urllib.parse.unquote(parts[4]) if len(parts) > 4 else None)
        if code in (400, 403):
            return self._send(code, {"error": out})
        self._send(200 if code == 0 else 500, {"ok": code == 0, "output": out})

    def log_message(self, *a):
        pass


def main():
    if HOME == os.path.join(DIR, "examples"):
        print("No services.json in the instance folder: using examples/ (see docs/instance.md)", file=sys.stderr)
    ThreadingHTTPServer.request_queue_size = 128   # a burst of requests overflowed the default backlog of 5
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    print(f"{TITLE} on http://{HOST}:{PORT} (configuration: {HOME})", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
