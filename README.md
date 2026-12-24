# pocket-systemctl

A phone-friendly web page to start, stop and restart systemd units and podman-compose stacks, and read their logs.
One Python file, one HTML file, no dependency, no database.

![The page on a phone: failed and stopped services first, the menu of a row, the confirmation before stopping](docs/page.png)

## What it does

- Failed, half-running and stopped services come first; a timer whose last job failed is flagged too.
- A row shows only the action that repairs it. Stop and Disable sit at the bottom of its menu and ask for confirmation.
- User units, system units (through polkit and sudoers), user units of another account, and podman-compose projects.
- Start at boot, last 150 lines of the journal or of any container.
- Installable as an app (PWA), light and dark, can live in an iframe of a dashboard.

## Security

There is **no login**. Keep it on `127.0.0.1` (the default) or on a private network such as a VPN. Never expose it
to the Internet. The browser only sends an identifier from your `services.json` and a known action: it can never
name a unit or a command. Requests with an unknown `Host` header are refused (DNS rebinding), and actions require a
custom header (cross-site forms).

## Quick start

Linux with systemd, Python 3.10 or later; podman only for stacks.

```sh
git clone https://github.com/emoubarak/pocket-systemctl ~/pocket-systemctl
cd ~/pocket-systemctl
python3 server.py                       # http://127.0.0.1:8440, with the list of examples/
mkdir -p ~/.config/pocket-systemctl
cp examples/config.json examples/services.json ~/.config/pocket-systemctl/   # then make them yours
```

Run it as a service with `deploy/pocket-systemctl.service`. For system units, adapt `deploy/polkit-50-pocket-systemctl.rules`
and `deploy/sudoers-pocket-systemctl`. All settings: [docs/instance.md](docs/instance.md).

## Optional companions

Each one works on its own and is off until you install it.

| Folder | What it does |
|---|---|
| `systemd/notify-failure` | Telegram or ntfy alert when any user unit fails, without the noise of transient units and restart loops |
| `systemd/ts-name` | One Tailscale name per app, so Android stops mixing up web apps served on different ports of one host |
| `kuma/` | Declare Uptime Kuma monitors from a JSON file, heartbeats for services without a port, states in the terminal |

## Scope

- Owns the web page over the units and stacks listed in your `services.json`: state, start, stop, restart, start at boot, logs.
- Does not create or edit units, manage anything you did not list, or provide a login.
- Needs systemd. Works with podman-compose stacks if `podman` is present.
- The companions below are optional. Without `notify-failure`, a failed unit sends no alert; the page still shows it.

## Data sources

Links checked 2026-12-24.

- Unit states and journals: local `systemctl` and `journalctl`.
- Containers: local `podman`.
- Alerts (`notify-failure`): official [Telegram Bot API](https://core.telegram.org/bots/api), with [ntfy](https://docs.ntfy.sh/publish/) as fallback. They carry the last journal lines of the failed unit.
- Tailscale names (`ts-name`): local `tailscale` command.
- Monitors (`kuma/`): your Uptime Kuma instance and its database.

## Tests

```sh
python3 -m unittest discover -s tests
```

They put stub `systemctl`, `podman` and `journalctl` commands on the `PATH`: no real unit is touched.

## Licence

MIT. The bundled Inter font is under the SIL Open Font License (`fonts/OFL.txt`).
