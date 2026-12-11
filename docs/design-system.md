# cedh brain design system

The page mirrors the saved cedh.io pages' visual language with our own code. The night theme takes cedh.io's dark
values; the day theme derives from cedh.io's light semantic tokens. Two additions make the mirror meet WCAG AA:
`--primary-text` (orange as text in the day theme) and `--border-strong` (interactive edges). Values are recorded
with their measured WCAG contrast.

## Themes

Three-block theming: light values on `:root`, dark under `@media (prefers-color-scheme: dark)` for
`:root:not([data-theme])`, and an explicit `[data-theme="dark"]` / `[data-theme="light"]` override from the toggle.
`color-scheme` follows the theme (form controls, scrollbars, dialog backdrops match). The toggle writes
`cedh-theme` to `localStorage`; with no stored value the system preference applies.

## Core tokens

| Token | Night | Day | Role |
|---|---|---|---|
| `--bg` | `#0f0f11` | `#fafafb` | page background |
| `--surface` | `#141416` | `#ffffff` | cards, panels, table header |
| `--surface-2` | `#1b1b1e` | `#f1f1f3` | muted fills, chart plot area |
| `--surface-3` | `#1f1f22` | `#f0f0f2` | secondary buttons, hover |
| `--hover` | `#1f1f23` | `#ececef` | hover rows/items |
| `--text` | `#d4d4d7` | `#18181b` | body text |
| `--text-mute` | `#85858d` | `#64646b` | secondary text, captions |
| `--primary` | `#e9884d` | `#dd7537` | primary buttons, active states, fills |
| `--primary-text` | `#e9884d` | `#a85a10` | primary colour used as text/links |
| `--primary-ink` | `#1d100a` | `#1d100a` | text on primary fills |
| `--ok` | `#74bf87` | `#006e32` | positive deltas, valid states |
| `--warn` | `#e5ab59` | `#965900` | warnings, small-sample notice |
| `--bad` | `#ef4444` | `#e40015` | errors, illegality, negative deltas |
| `--info` | `#6bb6ee` | `#00669f` | informational accents |
| `--border` | `#222224` | `#dddde1` | decorative separators (see note) |
| `--border-strong` | `#85858d` | `#64646b` | interactive edges: inputs, focusable borders |
| `--ring` | `#e9884d` | `#dd7537` | focus ring |
| `--shadow` | `0 1px 2px rgb(0 0 0 / .4), 0 4px 16px rgb(0 0 0 / .3)` | `0 1px 2px rgb(20 24 33 / .06), 0 4px 16px rgb(20 24 33 / .06)` | cards, dialogs |

Border note: cedh.io's borders (`#222224` / `#dddde1`) are decorative separators and are below 3:1 by design; they
carry no information on their own. Every edge that marks an interactive boundary (inputs, buttons, focusable
cards) uses `--border-strong`, which meets 3:1.

## Measured contrast (WCAG 2.x)

Text ≥ 4.5:1; large text (≥ 18.66 px bold / 24 px) and UI edges ≥ 3:1. Measured against `--surface` and `--bg`.

| Pair | Night | Day |
|---|---|---|
| `--text` on surface / bg | 12.44 / 12.95 | 17.72 / 16.98 |
| `--text-mute` on surface / bg | 5.03 / 5.23 | 5.87 / 5.63 |
| `--primary-text` on surface / bg | 7.09 / 7.38 | 5.08 / 4.87 |
| `--primary-ink` on `--primary` | 7.16 | 5.90 |
| `--ok` on surface / bg | 8.36 / 8.70 | 6.41 / 6.14 |
| `--warn` on surface / bg | 9.02 / 9.39 | 5.64 / 5.40 |
| `--bad` on surface / bg | 4.89 / 5.09 | 4.87 / 4.67 |
| `--info` on surface / bg | 8.37 / 8.71 | 6.17 / 5.92 |
| `--border-strong` on surface (UI edge) | 5.03 | 5.87 |
| `--ring` focus ring on surface / bg | 7.09 / 7.38 | 3.15 / 3.02 |

The day focus ring at 3.15:1 meets the 3:1 non-text requirement; for extra visibility the ring is drawn 2 px wide
with a 2 px offset plus a subtle dark outline in the day theme.

## Chart palette

cedh.io's chart hues, saved as-is: both themes already meet ≥ 3:1 against the card surface the charts sit on.
Order of use: orange, cyan, green, neutral grey, violet. The hue set is colour-blind-safe (no red/green pairing;
grey is the neutral reference). Series identity is stable across charts; every series is also named in a legend or
the text table under the chart, so colour never carries meaning alone. Middle-half bands and confidence intervals
are low-opacity fills of the series colour with a dashed edge at series strength.

| Series | Night | Day |
|---|---|---|
| orange | `#e9884d` (7.09) | `#dd7537` (3.15) |
| cyan | `#30b1c4` (7.19) | `#008799` (4.26) |
| green | `#69ba7c` (7.81) | `#429c5a` (3.42) |
| grey (reference/neutral) | `#71717a` (3.81) | `#71717a` (4.83) |
| violet | `#8b5cf6` (4.35) | `#7c3aed` (5.70) |

Values in parentheses are the contrast against `--surface` in that theme. Delta colouring (positive green /
negative red) follows the library's significance rule and always pairs with a sign glyph.

## Typography

System font stack in place of cedh.io's Geist (the page must work offline):
`system-ui, -apple-system, "Segoe UI", Roboto, sans-serif`; monospace for combo/quantity codes:
`ui-monospace, "SF Mono", Menlo, monospace`. Scale matches cedh.io's Tailwind steps: 0.75 xs, 0.875 sm, 1 base,
1.125 lg, 1.25 xl, 1.5 2xl, 1.875 3xl, 2.25 4xl; line-height 1.5 body, 1.2 headings; weights 400/500/600/700.
`font-variant-numeric: tabular-nums` on all figures and tables. The dashboard deck title is the 3xl step;
figure values are the 2xl step; figure labels and sample lines are sm/xs in `--text-mute`.

## Space, radii, motion

Spacing 4 px base: 4, 8, 12, 16, 20, 24, 32, 48, 64 (cedh.io's Tailwind rhythm). Radius: 0.5rem base
(`--radius`), 0.75rem cards and dialogs, 999 px pills and chips. One shadow per theme as above. Transitions 150 ms
ease-out on colour and transform only, wrapped in `@media (prefers-reduced-motion: no-preference)`.

## Component states

- Focus: `:focus-visible` 2 px `--ring` ring, 2 px offset, on every interactive element.
- Inputs: `--surface` background, `--border-strong` edge, `--ring` on focus; `:user-valid`/`:user-invalid` tints
  with `--ok`/`--bad` plus a text status (never colour alone).
- Buttons: primary (primary fill, `--primary-ink`), secondary (`--surface-3` fill, `--border-strong` edge), ghost
  (transparent, text colour), danger text (`--bad`); hover `--hover`; disabled 50 % opacity + `cursor: not-allowed`.
- Chips (include/exclude/any, commander picks): pill with 1 px `--border-strong` edge, state glyph + text.
- Tabs: text tabs with a 2 px `--primary` underline on the active tab; `role="tablist"` semantics.
- Tables: sticky header on `--surface`; hover `--hover`; sortable header buttons with `aria-sort` and an arrow.
- Dialogs: native `<dialog>` with `::backdrop`, focus trap, Escape closes.
- Cards: `--surface`, 0.75rem radius, 1px `--border`, `--shadow`; stat figures with the value in 2xl and the
  label/sample line in sm `--text-mute`.
- Charts: `--surface-2` plot area, axis lines/ticks in `--border-strong`, labels `--text-mute`, series from the
  chart palette, dashed average lines in the series colour at 60 % opacity; `role="img"` + descriptive
  `aria-label`; text table under every chart.
