"""The common verbs of a standalone tool: install, uninstall, doctor, config, status.

Adapted from saddlery template/mytool; the copy belongs to this tool.
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys

SECRET = re.compile(r"(token|secret|password|passwd|api_key|apikey)$", re.I)


class Tool:
    """What one tool tells the common verbs.

    units: unit name -> (arguments of the command, [Timer] lines); no timer lines means a long-running service.
    settings: returns the effective configuration (raises ValueError or OSError when it cannot be read).
    checks: returns extra (status, name, detail) rows, status being ok, warning or failure.
    """

    def __init__(self, name, command, config_path, template, settings, units=None, checks=None, variables=(), minimum=(3, 11)):
        self.name, self.command, self.config_path = name, command, config_path
        self.template, self.settings, self.checks = template, settings, checks
        self.units = units or {}
        self.minimum = minimum
        prefix = name.upper().replace("-", "_")
        self.variables = (f"{prefix}_HOME", f"{prefix}_CONFIG", *variables)
        self.mark = "# written by `" + name + " install`, sha256="


def unit_folder():
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return os.path.join(base, "systemd", "user")


def unit_texts(tool):
    """File name -> text, stamped with its own digest so that an edit by the owner is noticed."""
    out = {}
    for unit, (arguments, timer) in tool.units.items():
        service = f"[Unit]\nDescription={unit}\n\n[Service]\nType={'oneshot' if timer else 'simple'}\n"
        for variable in tool.variables:
            if os.environ.get(variable):
                value = os.environ[variable]
                if variable.endswith(("_HOME", "_CONFIG", "_DATA")):
                    value = os.path.abspath(os.path.expanduser(value))
                service += f'Environment="{variable}={value}"\n'
        service += f'ExecStart="{tool.command}" {arguments}\n'
        if not timer:
            service += "Restart=on-failure\n\n[Install]\nWantedBy=default.target\n"
        out[f"{unit}.service"] = service
        if timer:
            out[f"{unit}.timer"] = (f"[Unit]\nDescription={unit} timer\n\n[Timer]\n" + "\n".join(timer)
                                    + "\n\n[Install]\nWantedBy=timers.target\n")
    return {name: tool.mark + hashlib.sha256(text.encode()).hexdigest() + "\n" + text for name, text in out.items()}


def untouched(tool, path):
    if os.path.islink(path) or not os.path.isfile(path):
        return False
    with open(path, encoding="utf-8") as handle:
        first, rest = handle.readline(), handle.read()
    return first.startswith(tool.mark) and first.strip()[len(tool.mark):] == hashlib.sha256(rest.encode()).hexdigest()


def systemctl(*arguments):
    """`systemctl --user`, or None without a systemctl or a user manager."""
    if not shutil.which("systemctl"):
        return None
    done = subprocess.run(["systemctl", "--user", *arguments], capture_output=True, text=True)
    return None if "Failed to connect to" in done.stderr else done


def main_units(tool):
    return [f"{u}.timer" if timer else f"{u}.service" for u, (_, timer) in tool.units.items()]


def install(tool, enable):
    path = tool.config_path()
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    try:
        with open(path, "x", encoding="utf-8") as handle:
            handle.write(tool.template)
        print(f"config written: {path}")
    except FileExistsError:
        print(f"config kept: {path}")
    for name, text in unit_texts(tool).items():
        target = os.path.join(unit_folder(), name)
        if os.path.lexists(target) and not untouched(tool, target):
            print(f"unit kept (edited or not written by {tool.name}): {target}")
            continue
        os.makedirs(unit_folder(), exist_ok=True)
        with open(target, "w", encoding="utf-8") as handle:
            handle.write(text)
        print(f"unit written: {target}")
    if not tool.units:
        return 0
    if systemctl("daemon-reload") is None:
        print("No systemd user manager here: nothing was scheduled.")
        return 1 if enable else 0
    if not enable:
        print(f"Not enabled. To schedule: {tool.name} install --enable")
        return 0
    done = systemctl("enable", "--now", *main_units(tool))
    if done is None or done.returncode != 0:
        print(f"enable failed: {done.stderr.strip() if done else 'no answer'}", file=sys.stderr)
        return 1
    return 0


def uninstall(tool, purge):
    ours = [n for n in unit_texts(tool) if untouched(tool, os.path.join(unit_folder(), n))]
    enabled = [n for n in main_units(tool) if n in ours]
    if enabled:
        systemctl("disable", "--now", *enabled)
    for name in ours:
        os.unlink(os.path.join(unit_folder(), name))
        print(f"unit removed: {name}")
    if ours:
        systemctl("daemon-reload")
    path = tool.config_path()
    if purge and os.path.exists(path):
        os.unlink(path)
        print(f"config removed: {path}")
    elif os.path.exists(path):
        print(f"config kept: {path} (--purge removes it)")
    return 0


def masked(value, key=""):
    if isinstance(value, dict):
        return {k: masked(v, str(k)) for k, v in value.items()}
    if isinstance(value, list):
        return [masked(v, key) for v in value]
    return "(set)" if value and SECRET.search(key) else value


def results(tool):
    version = sys.version_info
    out = [("ok" if version >= tool.minimum else "failure", "python", f"{version.major}.{version.minor}")]
    path = tool.config_path()
    try:
        tool.settings()
        out.append(("ok", "config", path if os.path.exists(path) else "defaults (no file)"))
    except (ValueError, OSError) as error:
        return out + [("failure", "config", f"{path}: {error}")]
    secrets = os.path.join(os.path.dirname(path), "secrets.env")
    if os.path.isfile(secrets) and os.stat(secrets).st_mode & 0o077:
        out.append(("warning", "secrets", f"chmod 600 {secrets}"))
    return out + list(tool.checks() if tool.checks else [])


def doctor(tool, as_json):
    try:
        rows = results(tool)
    except Exception as error:  # a crashing check is a failure, never a traceback
        rows = [("failure", "checks", f"{type(error).__name__}: {error}")]
    if as_json:
        print(json.dumps([{"status": s, "name": n, "detail": d} for s, n, d in rows]))
    else:
        for status_, name, detail in rows:
            print(f"[{status_}] {name}: {detail}")
    return 1 if any(s == "failure" for s, _, _ in rows) else 0


def status(tool, as_json):
    rows = []
    for unit in main_units(tool):
        active, enabled = systemctl("is-active", unit), systemctl("is-enabled", unit)
        rows.append({"unit": unit, "enabled": (enabled.stdout.strip() if enabled else "") or "unknown",
                     "active": (active.stdout.strip() if active else "") or "unknown"})
    data = {"tool": tool.name, "config": tool.config_path(), "units": rows}
    if as_json:
        print(json.dumps(data))
    else:
        print(f"config: {data['config']}")
        for row in rows:
            print(f"{row['unit']}: {row['enabled']}, {row['active']}")
    return 0


def add_common_verbs(sub):
    p = sub.add_parser("install", help="write the config (never over yours) and the systemd user units")
    p.add_argument("--enable", action="store_true", help="also enable and start the units")
    p = sub.add_parser("uninstall", help="disable and remove the units written by install")
    p.add_argument("--purge", action="store_true", help="also delete the config file")
    p = sub.add_parser("doctor", help="check the installation; exit 1 only on a failure")
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("config", help="show the effective configuration")
    p.add_argument("--path", action="store_true", help="print the file's path only")
    p = sub.add_parser("status", help="config file and units")
    p.add_argument("--json", action="store_true")


def run_common_verb(tool, a):
    """Exit status of a common verb, or None when the verb is the tool's own."""
    if a.command == "install":
        return install(tool, a.enable)
    if a.command == "uninstall":
        return uninstall(tool, a.purge)
    if a.command == "doctor":
        return doctor(tool, a.json)
    if a.command == "status":
        return status(tool, a.json)
    if a.command == "config":
        if a.path:
            print(tool.config_path())
            return 0
        try:
            print(json.dumps(masked(tool.settings()), indent=2, default=str))
        except (ValueError, OSError) as error:
            print(f"{tool.name}: cannot read {tool.config_path()}: {error}", file=sys.stderr)
            return 2
        return 0
    return None
