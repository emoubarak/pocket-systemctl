# Product: pocket-systemctl

## Surface & Mode
- Platform: web, standalone PWA and iframe in a hub (desktop 1440, phone 390, touch 448)
- Mode: Operate (phone dashboard: check state, repair, read a log)

## Users & Job
- Primary user: a self-hoster who starts, stops, restarts and inspects listed systemd units and
  podman-compose stacks from a phone or another machine without SSH.
- Core job: in one glance see what failed or stopped, repair it in one tap, open its page or read its log.
- Day-1 experience: the entries of `examples/` show up in a calm grouped list; with no services listed,
  an empty state says to add them to `services.json` and offers Reload.

## Mental Model (<= 3 objects)
1. Services: rows grouped under Needs you, Stopped, then the groups of `services.json` (a group marked
   `fold` starts closed); each row has a state dot, the one repair action, its links, Log and More.
2. Log: one dialog, with a container picker for stacks and a Retry when the journal or a container fails.
3. Actions and confirmations: Start at boot, Stop, Restart and Disable, destructive ones confirmed.

## Real Volume & Constraints (measured 2026-12-28 on the live instance)
- 37 services in 4 groups (3, 22, 6, 6 folded): 33 active, 4 stopped, 18 links, 2 readonly, 5 `confirm`,
  2 private, 2 podman stacks (1 to 3 containers), longest name 37 chars, longest desc 200 chars.
- One page, one POST endpoint per listed id/action, zero build step, stdlib server.
- Preserved capabilities: every action, link, boot checkbox, confirmation, readonly/private rule,
  container log choice, theme auto/light/dark, hub theme messages, `HOOKS` markers and `window.HOOKS`.
- Folded from the row: description, unit, project and the rare actions live in the row menu; a search
  field and the All / Needs you / Stopped filter narrow the list; Scheduled tasks stays folded until opened.

## Surfaces
- Standalone and `in-hub` iframe: hub owns the frame; title and theme picker hidden, search/filter stay.
- Touch: 44 px targets, row menu becomes a bottom sheet, 16 px search field to avoid zoom.
- Keyboard: `/` searches, Enter/Space/Arrows/Escape on pickers, native dialog, Escape closes menu and dialogs.
