---
name: pocket-systemctl
description: Run and configure pocket-systemctl, a phone web page to start, stop and restart systemd units and podman stacks and read their logs, with an optional alert when a unit fails. Use to install it, add a service to the page, set up failure alerts, or find why a service does not show.
license: MIT
---

# pocket-systemctl

`pocket-systemctl --help` is the reference. All settings: `docs/instance.md`.

| Need | Command |
|---|---|
| Write a starting config and a systemd user unit | `pocket-systemctl install`, add `--enable` to start it |
| Run the page by hand | `pocket-systemctl serve` |
| Which file is read, and what it holds | `pocket-systemctl config --path`, `pocket-systemctl config` |
| Why a service or an alert is missing | `pocket-systemctl doctor --json` |
| Is the page running | `pocket-systemctl status --json` |

Add a service by editing `services.json` in the config folder; it is read at each request. The page has no login: keep
it on 127.0.0.1 or a private network. Failure alerts are a separate, opt-in unit (`systemd/`), see `docs/instance.md`.
