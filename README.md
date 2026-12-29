<div align="center">

# pocket-systemctl

**Phone-friendly self-hosted UI to start, stop, restart, and inspect `systemd` units and `podman-compose` stacks without SSH.**

[![License: MIT](https://img.shields.io/badge/license-MIT-3a9bff)](LICENSE)
![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-3a9bff)
![Zero Dependencies](https://img.shields.io/badge/dependencies-stdlib%20only-30d158)

<p>
  <a href="#install">Quick Start</a> ·
  <a href="#what-it-does">Features</a> ·
  <a href="#use">Usage</a> ·
  <a href="#security">Security</a>
</p>

<img src="docs/page.png" alt="pocket-systemctl mobile UI: failed services first, one-tap restart, confirmed stop" width="85%">

</div>

---

- **Broken services first:** failed, degraded, and stopped units (plus failed timers) float to the top automatically.
- **Quiet, scannable list:** neutral chrome in light and dark, search (`/`), and All / Needs you / Stopped filters with counts.
- **Safe on a touchscreen:** each row exposes only the recovery action; Stop/Disable live behind a confirmation dialog.
- **Strict allowlist:** the browser only sends IDs declared in your `services.json`, never arbitrary unit names or shell commands.

One Python file, one HTML file, zero dependencies, no database. Keep it on loopback or Tailscale ([Security](#security)).

## Install

Linux with systemd, Python 3.10 or later (3.11 for a `config.toml`), no dependencies; podman only for stacks.

```sh
git clone https://github.com/mahdidaemon/pocket-systemctl ~/pocket-systemctl
mkdir -p ~/.local/bin
ln -s ~/pocket-systemctl/pocket-systemctl ~/.local/bin/pocket-systemctl
pocket-systemctl install --enable      # http://127.0.0.1:8440, with the list of examples/
pocket-systemctl doctor
```

Before you write your own list, `doctor` prints:

```
[ok] python: 3.14
[ok] config: ~/.config/pocket-systemctl/config.toml
[warning] services: 5 listed (from examples/: no services.json of yours)
[ok] systemctl: /usr/bin/systemctl
```

## What it does

- Failed, half-running and stopped services come first; a timer whose last job failed is flagged too.
- A row shows only the action that repairs it. Its menu holds Restart, Log, Start at boot, the description and unit name; Stop and Disable ask for confirmation.
- User units, system units (through polkit and sudoers), user units of another account, and podman-compose projects.
- Start at boot, last 150 lines of the journal or of any container.
- Installable as an app (PWA), light and dark, can live in an iframe of a dashboard.

## Use

```sh
cp ~/pocket-systemctl/examples/services.json ~/.config/pocket-systemctl/   # then make it yours
pocket-systemctl serve                 # by hand; `pocket-systemctl --help` lists every verb
```

For system units, adapt `deploy/polkit-50-pocket-systemctl.rules` and `deploy/sudoers-pocket-systemctl`.

## Configuration

`config.toml` or `config.json` in `~/.config/pocket-systemctl`, or in the folder `POCKET_SYSTEMCTL_HOME`, or the file
named by `POCKET_SYSTEMCTL_CONFIG`. `services.json` sits in the same folder. All settings:
[docs/instance.md](docs/instance.md).

## Optional companions

Each one works on its own and is off until you install it.

| Folder | What it does |
|---|---|
| `systemd/notify-failure` | Alert (your `notify_command`, Telegram or ntfy) when any user unit fails, without the noise of transient units and restart loops |
| `systemd/ts-name` | One Tailscale name per app, so Android stops mixing up web apps served on different ports of one host |
| `kuma/` | Declare Uptime Kuma monitors from a JSON file, heartbeats for services without a port, states in the terminal |

## Security

There is **no login**. Keep it on `127.0.0.1` (the default) or on a private network such as a VPN. Never expose it
to the Internet. The browser only sends an identifier from your `services.json` and a known action: it can never
name a unit or a command. Requests with an unknown `Host` header are refused (DNS rebinding), and actions require a
custom header (cross-site forms).

## Scope

- Owns the web page over the units and stacks listed in your `services.json`: state, start, stop, restart, start at boot, logs.
- Does not create or edit units, manage anything you did not list, or provide a login.
- Needs systemd. Works with podman-compose stacks if `podman` is present.
- The companions above are optional. Without `notify-failure`, a failed unit sends no alert; the page still shows it.

## Works with

Each one is optional.

- `podman` if present: compose stacks. Without it, only systemd units.
- Your own notifier through `notify_command` if set, else Telegram or ntfy; without any, no alert is sent.
- `tailscale` if present (`ts-name`), Uptime Kuma if you run one (`kuma/`).
- A dashboard that embeds the page in an iframe.

## Data sources

Links checked 2026-12-24.

- Unit states and journals: local `systemctl` and `journalctl`.
- Containers: local `podman`.
- Alerts (`notify-failure`): your `notify_command` when set, else the official [Telegram Bot API](https://core.telegram.org/bots/api), with [ntfy](https://docs.ntfy.sh/publish/) as fallback. They carry the last journal lines of the failed unit.
- Tailscale names (`ts-name`): local `tailscale` command.
- Monitors (`kuma/`): your Uptime Kuma instance and its database.

## Tests

```sh
python3 -m unittest discover -s tests
```

They put stub `systemctl`, `podman` and `journalctl` commands on the `PATH`: no real unit is touched.

## License

MIT. The bundled Inter font is under the SIL Open Font License (`fonts/OFL.txt`).
