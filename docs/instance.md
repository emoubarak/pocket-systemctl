# Your instance

The engine is this repository; your list of services, names and secrets stay in a folder of your own.

`$POCKET_SYSTEMCTL_HOME` (default `~/.config/pocket-systemctl`) holds `config.toml` (or `config.json`, the same keys) and `services.json`. When it has no
`services.json`, the files of `examples/` are used.

## config.toml or config.json (every key optional)

`POCKET_SYSTEMCTL_CONFIG` names another file. With both files in the folder, a `config.toml` that sets at least one key wins.

| Key | Default | Meaning |
|---|---|---|
| `title` | `Services` | Page heading and app name |
| `description` | `Start, stop, read the log` | App manifest |
| `host` | `127.0.0.1` | Listening address; the `HOST` environment variable wins |
| `port` | `8440` | `PORT` wins |
| `allowed_hosts` | `[]` | Extra accepted `Host` names (localhost, the listening address and the host name are always accepted) |
| `env_file` | none | `KEY=VALUE` file (relative to the instance). `TAILNET_NAME` and `TAILNET_IP` in it give the placeholders `{tailnet}`, `{domain}` (also `{domaine}`) and `{tailnet_ip}`, and accept the node names |
| `vars` | `{}` | Your own `{name}` placeholders, usable in `services.json`, `host`, `allowed_hosts`, `hub_origin` |
| `worker_pattern` | none | Containers whose name contains it are started on demand: they do not count in a stack's state |
| `hub_origin` | none | Origin of a dashboard that embeds the page in an iframe and sends `postMessage({hub:"theme", theme:"dark"})` |

## services.json

`{"groups": [{"title": "...", "fold": false, "items": [...]}]}`. An item has `id`, `name`, `kind`, and:

- `kind: "systemd"`: `scope` (`user`, `system`, or `user:<account>`) and `unit` (service or timer).
- `kind: "stack"` (or `"pile"`): `project`, the podman-compose project name, and optionally `reconciler`, a user unit
  that manages its on-demand containers (stopped first, restarted with the stack).
- Optional: `desc`, `links` (`[{"name", "url"}]`, `{host}` is the host you are browsing), `confirm` (ask before restart),
  `readonly`, `noboot` (startup handled elsewhere, e.g. Quadlet), `private` (no journal).

`user:<account>` runs `sudo -n systemctl --user -M <account>@ ...`: list each exact command in sudoers, including the
`show <unit> -p <properties>` one (see `PROPS` in `server.py`).
Such a unit is asked for once an hour and after each action, because each call opens a login session that systemd may not
close. In between, a service's state comes from its control group; a timer keeps its last known state.

## Alerts (systemd/notify-failure)

```sh
D=~/.config/systemd/user
mkdir -p $D/service.d $D/notify-failure@.service.d
ln -s ~/pocket-systemctl/systemd/notify-failure@.service $D/
ln -s ~/pocket-systemctl/systemd/drop-ins/50-notify-failure.conf $D/service.d/
ln -s /dev/null $D/notify-failure@.service.d/50-notify-failure.conf
systemctl --user daemon-reload
```

Put `drop-ins/55-loop-limit.conf` in `<unit>.d/` for long-running services with `Restart=`.
Settings in `notify.json` of the instance folder (or `$NOTIFY_CONFIG`), all optional. To use your own notifier, set
`notify_command`, an argument list, there or in `config.toml`: it receives `{"tool", "title", "body", "url", "level"}` as
JSON on stdin. Telegram and ntfy are used when it is not set, or when it fails.

| Key | Meaning |
|---|---|
| `notify_command` | Your notifier, message as JSON on stdin |
| `telegram_env` | File with `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` (or `TELEGRAM_HOME_CHANNEL`) |
| `ntfy_env_files`, `ntfy_server` | Files with `NTFY_TOPIC`; used when Telegram is absent or refuses |
| `inbox_jsonl` | Append each Telegram alert to this file |
| `state_dir`, `cooldown_hours` (6), `loop_threshold` (4) | Deduplication and restart loops |
| `excluded_units`, `excluded_regex`, `watched_vendor_units` | What never alerts, and package units that should |
| `thresholds` | `{"unit": [failures, minutes]}` for units with passing failures |
| `immediate_messages` | `{"unit": ["journal text"]}` that alert at once despite a threshold |
| `already_reported_command` | `["cmd"]`, called with the unit; exit 0 means: do not alert |
| `repair_command`, `repair_skip_regex` | `["cmd"]`, called with unit and working directory, alert on stdin; its last output line goes into the message. It must handle repeats itself |

## Tailscale names (systemd/ts-name)

`~/.config/pocket-systemctl/ts-names.json`: `{"dashboard": 8443}` (name, https port already served by
`tailscale serve` on the main node). Install `systemd/ts-name@.service`, then `systemctl --user enable --now
ts-name@dashboard` and `systemd/ts-name connect dashboard`. Variables: `TS_NAMES_FILE`, `TS_NAMES_RUNTIME`,
`TS_NAMES_AUTHKEY`. The node identity lives in the unit's `StateDirectory`: renaming it means logging in again.

## Uptime Kuma (kuma/)

`~/.config/pocket-systemctl/kuma.json` (or `$KUMA_CONFIG`), from `kuma/config.example.json`. `kuma/run.sh` declares the
monitors (needs `uv`), `kuma/status_kuma.py` prints their state (`KUMA_VOLUME`, podman), `kuma/push_units.py` with its
timer sends heartbeats for units without a port. It writes the generated admin password into the config: `chmod 600`.

## Reusing the server from another program

Load `server.py` by path: `run`, `unit_state`, `job_failed`, `act`, `logs`, `TAILNET`. `index.html` has the comments
`HEAD`, `TOP`, `DIALOGS`, `HOOKS` for additions, reads `window.HOOKS` (`top(data)`, `extra(item, disabled, pending)`,
`phrases`), and two placeholders the host must fill: `/*INITIAL*/null` (status) and `/*HUB*/null` (optional).
