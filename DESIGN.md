---
name: pocket-systemctl
mode: operate
design_system: "Harness Design System v2.1 — Monochrome Precision"
colors:
  bg-rail: { light: "#f5f5f5", dark: "#050505" }
  bg-canvas: { light: "#fcfcfc", dark: "#09090b" }
  bg-surface: { light: "#f1f1f2", dark: "#121215" }
  bg-recessed: { light: "#f2f2f4", dark: "#0e0e11" }
  bg-control: { light: "rgba(9,9,11,0.06)", dark: "#1b1b1f" }
  border-hairline: { light: "rgba(9,9,11,0.08)", dark: "rgba(255,255,255,0.08)" }
  border-strong: { light: "rgba(9,9,11,0.15)", dark: "rgba(255,255,255,0.15)" }
  text-primary: { light: "#09090b", dark: "#fafafa" }
  text-secondary: { light: "#52525b", dark: "#a1a1aa" }
  text-faint: { light: "#63636e", dark: "#82828c" }
  action-primary: { light: "#09090b", dark: "#fafafa" }
  action-primary-ink: { light: "#fafafa", dark: "#09090b" }
  focus: { light: "rgba(9,9,11,0.35)", dark: "rgba(250,250,250,0.35)" }
  ok: { light: "#15803d", dark: "#22c55e" }
  warn: { light: "#b45309", dark: "#f59e0b" }
  danger: { light: "#dc2626", dark: "#ef4444" }
typography:
  body: '"Geist", -apple-system, BlinkMacSystemFont, "Segoe UI", system-ui, sans-serif'
  mono: '"Geist Mono", ui-monospace, "SF Mono", SFMono-Regular, Menlo, Consolas, monospace'
  weights: [400, 500, 600]
  scale: "title 22/600, section 13/500, body 14/400, row name 14/500, meta 12/400-500"
spacing: [4, 8, 10, 12, 14, 16, 20, 24, 32]
radii:
  control: "8px"
  surface: "12px"
  modal: "14px"
  chip: "6px"
icons: "inline Lucide-style SVG, 1.6px stroke, 14/16px, currentColor"
---

# Design System: pocket-systemctl

## North Star
A calm monochrome switchboard (Harness Design System v2.1 — Monochrome Precision): open canvas with
hairline-separated rows that scan in one pass, zero decorative blue, and only semantic state (running,
warning, failed) carrying color. The log is the signature surface: a recessed Geist Mono panel.

## Chrome vs Moments
- **Chrome (95 %)**: monochrome neutral ramp per theme (light canvas `#fcfcfc`, surface `#f1f1f2`; dark
  canvas `#09090b`, surface `#121215`, control `#1b1b1f`), hairline borders at 8% / 15% opacity, open
  canvas lists with hairline dividers (no heavy bordered boxes around flat list sections or folded
  accordions), `--bg-surface` reserved for modals, popovers, inputs, and empty states.
- **Moment signature**: the log dialog (`bg-recessed`, `Geist Mono`) and semantic state dots/chips.

## Token Intent (when to use / never)
- `action-primary` (`#fafafa` on `#09090b` in dark, inverted in light): primary dialog confirmation and
  monochrome focus/selection cues. Zero decorative blue anywhere.
- `ok` / `warn` / `danger`: real service state only (dot, state chip, failed log message), never decoration.
- `Geist Mono` (`tabular-nums`): counts, unit names, project names, logs and commands.

## Controls & Components
- Rows: open-canvas hairline list (`border-top`/`border-bottom` hairlines, no heavy outer box), 48 px
  minimum height (44 px touch), no nested cards or colored left stripe. Row actions: quiet links, repair
  button when stopped/partial, More menu.
- Pickers (theme, log container): one theme-matched popover (`.pick` + `#pickMenu`, role listbox,
  Enter/Space/Arrows/Home/End/Escape), never a native `<select>`.
- Filter: segmented All / Needs you / Stopped with tabular mono counts, plus search field (`/` focuses,
  Escape clears).
- States: loading skeleton, empty instance with Reload, empty search/filter with action, unreachable banner
  with Retry, disabled buttons with working state, destructive confirmation with Cancel focused.

## Non-negotiable Don'ts
- Zero raw color or font-family outside token blocks (`:root`, `[data-theme="dark"]`, dark media block).
- Zero decorative blue (`#0a84ff`, `#0071e3`, `#2f8fff`, `#54a2ff`).
- Zero Unicode glyph or emoji as a UI icon; one inline SVG set (stroke 1.6, currentColor).
- Zero native `<select>`, zero pure black canvas, zero font-weight 800/900, zero uppercase tracked labels.
- Zero card-in-card, zero colored left stripe, zero shadow on dark cards, zero `transition: all`.
