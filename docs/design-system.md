# cedh brain design system

The page is plain HTML, CSS and JavaScript. This document defines the tokens both themes share and records the
measured WCAG contrast for every pair that carries text or a UI edge. Values were computed with the WCAG 2.x
relative-luminance formula at build time (plan 9).

## Theming

Three blocks in CSS:

1. `:root` — light values, `color-scheme: light`.
2. `@media (prefers-color-scheme: dark) { :root:not([data-theme="light"]) }` — dark values, `color-scheme: dark`.
3. `[data-theme="dark"]` / `[data-theme="light"]` — explicit override from the toggle; `color-scheme` follows.

The toggle writes `cedh-theme` to `localStorage`. With no stored value the system preference applies. `color-scheme`
makes form controls, scrollbars and `<dialog>` backdrops match the theme.

## Core tokens

| Token | Day | Night | Role |
|---|---|---|---|
| `--bg` | `#fbfaf7` | `#1e2025` | page background |
| `--surface` | `#ffffff` | `#272a30` | cards, panels, table header |
| `--surface-2` | `#f3f1ec` | `#2e3239` | inset areas, code, chart background |
| `--hover` | `#eef0f6` | `#323740` | hover rows/items |
| `--text` | `#2d323b` | `#e6e9f0` | body text |
| `--text-mute` | `#5d6169` | `#a6a9b1` | secondary text, captions |
| `--accent` | `#4064c0` | `#83a7f7` | links, active nav, primary buttons, focus ring |
| `--accent-ink` | `#f2f6fc` | `#071820` | text on accent fills |
| `--ok` | `#298448` | `#7ac68b` | positive status text |
| `--warn` | `#955b1d` | `#deb469` | warnings, small-sample notice |
| `--bad` | `#b03b3b` | `#f0857e` | errors, illegality |
| `--border` | `#878c96` | `#70747c` | UI edges (inputs, table rules) |
| `--border-strong` | `#6b7079` | `#82868f` | emphasized edges |
| `--shadow` | `0 1px 2px rgb(20 24 33 / .08), 0 4px 16px rgb(20 24 33 / .06)` | `0 1px 2px rgb(0 0 0 / .4), 0 4px 16px rgb(0 0 0 / .3)` | cards, dialogs |

## Measured contrast (WCAG 2.x)

Text pairs must be ≥ 4.5:1 (AA); large text (≥ 18.66 px bold or 24 px) and UI edges ≥ 3:1.

| Pair | Day | Night |
|---|---|---|
| `--text` on `--surface` | 12.88 | 11.83 |
| `--text` on `--bg` | 12.34 | 13.41 |
| `--text-mute` on `--surface` | 6.21 | 6.12 |
| `--text-mute` on `--bg` | 5.95 | 6.93 |
| `--accent` on `--surface` | 5.52 | 6.05 |
| `--accent` on `--bg` | 5.29 | 6.86 |
| `--accent-ink` on `--accent` | 5.09 | 7.61 |
| `--ok` on `--surface` | 4.68 | 7.04 |
| `--warn` on `--surface` | 5.54 | 7.42 |
| `--bad` on `--surface` | 5.94 | 5.73 |
| `--border` on `--surface` (UI edge) | 3.38 | 3.07 |
| `--border-strong` on `--surface` (UI edge) | 4.98 | 3.94 |
| `--accent` focus ring on `--surface`/`--bg` | 5.52 / 5.29 | 6.05 / 6.86 |

## Chart palette

Okabe–Ito hues (colour-blind safe), lightness adjusted per theme so every series keeps ≥ 3:1 against the chart
surface (`--surface`). Order of use: blue, orange, green, sky, vermillion, purple, yellow, grey — the most
distinguishable first. Series identity is stable across charts; each series is also named in a legend or table, so
colour never carries meaning alone. Middle-half bands and confidence intervals are low-opacity fills of the series
colour with a dashed edge line at series strength, so the band edge meets 3:1.

| Series | Day | Night |
|---|---|---|
| blue | `#0072B2` (5.19) | `#4f93cf` (4.39) |
| orange | `#c98700` (3.02) | `#E69F00` (6.39) |
| green | `#009E73` (3.42) | `#009E73` (4.20) |
| sky | `#419dce` (3.03) | `#56B4E9` (6.23) |
| vermillion | `#D55E00` (3.87) | `#D55E00` (3.72) |
| purple | `#CC79A7` (3.06) | `#CC79A7` (4.70) |
| yellow | `#a39700` (3.01) | `#F0E442` (10.88) |
| grey (reference/neutral) | `#959494` (3.03) | `#999999` (5.05) |

## Typography

System font stack, no external fonts: `system-ui, -apple-system, "Segoe UI", Roboto, sans-serif`; tabular numerals
(`font-variant-numeric: tabular-nums`) on all numbers and tables. Scale (rem): 0.75 caption, 0.8125 small, 0.875
body-small, 1 body, 1.125 emphasis, 1.25 h4/sub-title, 1.5 h3, 1.875 h2, 2.25 h1; line-height 1.5 body, 1.2 headings;
body weight 400, headings 600.

## Space, radii, motion

Spacing scale 4 px base: 4, 8, 12, 16, 24, 32, 48. Radii: 6 px controls, 10 px cards, 999 px pills. Shadows as above,
one per theme. Transitions 150 ms ease-out on colour and transform only; everything wrapped in
`@media (prefers-reduced-motion: no-preference)`.

## Component states

- Focus: `:focus-visible` 2 px `--accent` ring with 2 px offset, on every interactive element.
- Inputs: `--surface` background, `--border` edge, accent border on focus; `:user-valid`/`:user-invalid` tints with
  `--ok`/`--bad` plus a text status (never colour alone).
- Buttons: primary (accent fill, `--accent-ink`), secondary (surface fill, `--border-strong` edge), danger text
  (`--bad`); hover `--hover`, disabled 50 % opacity plus `cursor: not-allowed`.
- Tables: sticky header on `--surface`; zebra off, hover `--hover` on; sortable header buttons with `aria-sort` and
  an arrow glyph beside the text.
- Dialogs: native `<dialog>` with `::backdrop`; focus trapped; Escape closes.
- Charts: `--surface-2` plot area, axis lines and ticks in `--border-strong`, labels in `--text-mute` (≥ 4.5:1),
  series from the chart palette; `role="img"` with a descriptive `aria-label`; a text table under every chart.
