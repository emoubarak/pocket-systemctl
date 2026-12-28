---
name: pocket-systemctl
mode: operate
colors:
  bg-canvas: { light: "#f5f5f6", dark: "#141414" }
  bg-surface: { light: "#ffffff", dark: "#1a1a1a" }
  bg-recessed: { light: "#f1f1f3", dark: "#181818" }
  bg-control: { light: "rgba(20,20,20,0.06)", dark: "rgba(255,255,255,0.07)" }
  border-hairline: { light: "rgba(20,20,20,0.075)", dark: "rgba(255,255,255,0.065)" }
  border-strong: { light: "rgba(20,20,20,0.13)", dark: "rgba(255,255,255,0.11)" }
  text-primary: { light: "#1c1c1e", dark: "#f2f2f2" }
  text-secondary: { light: "#5f5f64", dark: "#a3a3a7" }
  text-faint: { light: "#66666b", dark: "#8c8c91" }
  action-primary: { light: "#1a1a1a", dark: "#f0f0f0" }
  action-primary-ink: { light: "#ffffff", dark: "#141414" }
  accent: { light: "#0068d9", dark: "#2f8fff" }
  ok: { light: "#1a7f45", dark: "#4cc38a" }
  warn: { light: "#9a5208", dark: "#e8a13d" }
  danger: { light: "#c42b23", dark: "#ff6b63" }
typography:
  body: "InterVar, -apple-system, BlinkMacSystemFont, 'SF Pro Text', 'Segoe UI', system-ui, sans-serif"
  mono: "ui-monospace, 'SF Mono', SFMono-Regular, Menlo, Consolas, monospace"
  weights: [400, 500, 600]
  scale: "title 22/600, section 13/500, body 14/400, row name 14/500, meta 12/400-500"
spacing: [4, 8, 10, 12, 14, 16, 20, 24, 32]
radii:
  control: "8px"
  card: "14px"
  modal: "16px"
  chip: "6px"
icons: "inline Lucide-style SVG, 1.6px stroke, 14/16px, currentColor"
---

# Design System: pocket-systemctl

## North Star
A calm switchboard: neutral chrome, dense rows that scan in one pass, and only state (running, warning,
failed) plus links carry color. The log is the signature surface: a recessed monospace panel.

## Chrome vs Moments
- **Chrome (95 %)**: one neutral ramp per theme (light canvas `#f5f5f6`, surface `#ffffff`; dark canvas
  `#141414`, surface `#1a1a1a`), hairline borders 6.5 to 13 % opacity, no shadow on cards in either theme,
  quiet row buttons, one solid neutral action reserved for the main confirmation.
- **Moment signature**: the log dialog (`bg-recessed`, monospace) and real links; state dots and tinted
  chips keep ok/warn/danger meaning.

## Token Intent (when to use / never)
- `accent`: links, focus ring, active picker check, selected search/filter state. Never as a button fill.
- `ok` / `warn` / `danger`: real service state only (dot, state chip, failed log message), never decoration.
- `mono`: unit names, project names, logs and commands. Never on labels.
- `action-primary`: the single confirm in a dialog; row repair buttons stay quiet (`bg-control`).

## Controls & Components
- Rows: flat list inside one bordered card, 48 px minimum height (44 px touch), hairline separators, no
  nested cards or colored left stripe. Row actions: links, repair button when stopped/partial, More menu.
- Pickers (theme, log container): one theme-matched popover (`.pick` + `#pickMenu`, role listbox,
  Enter/Space/Arrows/Home/End/Escape), never a native `<select>`.
- Filter: segmented All / Needs you / Stopped with counts, plus a search field (`/` focuses, Escape clears).
- States: loading skeleton, empty instance with Reload, empty search/filter with action, unreachable banner
  with Retry, disabled buttons with working state, destructive confirmation with Cancel focused.
- Text stays readable: muted/faint calibrated to at least 4.5:1 on canvas and card both themes; nothing
  below 12 px; sentence case; no em-dash, no "A · B · C" chains.

## Non-negotiable Don'ts
- Zero raw color or font-family outside token blocks (`:root`, `[data-theme="dark"]`, dark media block).
- Zero Unicode glyph or emoji as a UI icon; one inline SVG set (stroke 1.6, currentColor).
- Zero native `<select>`, zero pure black canvas, zero font-weight 800/900, zero uppercase tracked labels.
- Zero card-in-card, zero colored left stripe, zero shadow on dark cards, zero `transition: all`.
