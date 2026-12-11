# cedh brain, plan 9: the redesigned responsive workspace page

> For the implementing agent: test-first (ub-mode) for every behaviour change. The page shows only numbers the
> library computed; the redesign changes presentation and interaction, never a statistic, its label, or its sample size.

**Goal.** Rebuild the plan 7 page as a polished, responsive, accessible interface: day and night themes with a toggle
(system preference by default, choice remembered), a consistent top bar and navigation on every screen, legible charts
with labelled axes and basis labels, sortable searchable card tables, sensible loading and empty states, keyboard
operation throughout, and a compare-decks flow where either deck can come from a link, pasted text or a saved deck.

**Depends on.** Plan 7 (branch `plan-7-workspace`) merged to master. This plan starts from a worktree branched off
master before the merge; the merge of master brings plan 7 in, and the redesign begins from what plan 7 actually built.

**House rules.** Plain HTML, CSS and JavaScript, no framework, served by the existing stdlib server; no CDN, external
fonts or scripts — the page works fully offline; tests never contact a site; unknown is `n/a (reason)`, never 0;
every number keeps its label (exact / counted / estimate), sample size and data window; "associated with", never
causal; legality warned never blocked; only saved decks are editable; edits never touch Moxfield or Archidekt; the
server keeps binding 127.0.0.1 only with the CSRF-style Origin/Host/content-type checks.

## Design system (docs/design-system.md)

- Colour tokens as CSS custom properties in oklch-derived hex, three-block theming: light values on `:root`,
  dark under `@media (prefers-color-scheme: dark)` for `:root:not([data-theme])`, and an explicit
  `[data-theme="dark"]` / `[data-theme="light"]` override set from the toggle. `color-scheme` follows the theme so
  form controls and scrollbars match. The chosen theme is stored in `localStorage` (`cedh-theme`); with no stored
  choice the system preference applies.
- Measured WCAG values for every text/background pair in both themes are recorded in the design system doc; all text
  pairs ≥ 4.5:1, all large-text and UI-edge pairs ≥ 3:1.
- Chart palette: Okabe–Ito hues, lightness adjusted per theme so every series colour meets ≥ 3:1 against the chart
  surface in both themes (values in the design system doc). Series identity is stable across charts; colour is never
  the only carrier of meaning (series are also labelled directly or in a legend and text table).
- Type scale on the system font stack; spacing and radius tokens; one shadow style per theme; focus ring token
  (≥ 3:1) with `:focus-visible` everywhere; `prefers-reduced-motion` disables transitions.

## Architecture

- Same delivery as plan 7: static files under `src/cedh_brain/web/` served by `server.py`; no build step.
- Hash-based routing (`#/load`, `#/deck`, `#/edit`, `#/suggestions`, `#/package`, `#/threats`, `#/compare`) so every
  screen has a URL, back/forward works and a reload restores the screen. Deck id, version and analysis filters are
  part of the route/state and survive a reload (with plan 7's unsaved-edit storage unchanged in behaviour).
- One shared CSS file with the token layer and component classes; JS split by feature module (no bundler, plain ES
  modules served as static files).

## Screens and components

Top bar on every screen: commander(s), deck name and version, the data behind the numbers (source, date range, window
and tournament-size filters, snapshot freshness), small-sample warning when the response says so, theme toggle, deck
switcher. Below it a persistent navigation marking the current screen (`aria-current="page"`), horizontally scrollable
on phones. Keyboard shortcuts: `1`–`7` switch screens (when not typing in a field), `?` shows the shortcut list.

- Load: link or pasted text entry, saved-deck list, clear import-failure messages with what to try, loading state.
- One deck: a **summary dashboard** at the top (owner requirement, below), then cards by group; ratings; four insight
  groups; combos; composition against the field; mana and hand statistics; legality warnings; card detail panel (a
  `<dialog>` with Oracle text, rating line, usage).

Summary dashboard (beside the commander's card image, cedh.io-like):

- Left: the commander card image (one per commander, "A / B" label for a partner pair), loaded directly by the
  browser from the image URL the library's cached Scryfall card record holds (exposed through the existing card API;
  add the URL to the response if it is not there yet, together with the card's Scryfall page URL). No server image
  endpoint or proxy; the page makes no other external requests. Where there is no image URL, or the image fails to
  load, show a styled placeholder card with the commander's name and colour identity and a link to the card's
  Scryfall page (new tab); the placeholder is the fallback everywhere a card image appears. Images load lazily
  (`loading="lazy"`) with explicit width and height so the layout does not jump. Colour icons come from the
  commanders' colour identity.
- Commander name with colour icons, deck name as the large title, then two rows of four figures:
  - "Decklist stats": Deck Rating (an honest deck-level summary derived from the card ratings — the share of rated
    cards that are Strong / Average / Sub-optimal, with that share and the number of rated cards stated under it and
    the derivation said in the UI; no composite score, no cedh.io formula); Win Rate delta (deck against its
    commander field: the existing package comparison — the deck's non-basic cards as the package, matching decks
    versus the rest — where enough decks match, otherwise the deck's own figures against the field average where the
    library provides them, otherwise `n/a (reason)`); Conv. delta (same rule); Cards Analyzed (deck cards with field
    statistics, out of the deck's card count, e.g. "87 of 99").
  - "Commander stats": Meta Share (share of all snapshot decks for this commander set); Commander Win Rate (with the
    number of decks); Conv. Score (top-cut performance); Total Games (recorded matches).
- Below the rows: the window and tournament-size selectors ("Showing data from [Past 6 Months] in [All Events]"),
  which change the dashboard and every other number on the page together.
- Every figure comes from the library through the API with its label (exact / counted / estimate) and sample size;
  unknown is `n/a (reason)`, never 0.
- Library additions (test-first, offline): `src/cedh_brain/field/summary.py` — a field summary for a commander set
  (commander win rate, conversion score, total games, deck count, meta share of all decks); cards-analysed counts from
  the existing field data; the deltas above assembled from existing report objects.
- Edit: search with suggestions, add/remove/swap/quantity, live legality warnings, save version with note, version
  list, revert, unsaved-changes banner surviving reload.
- Suggestions: pending list, apply/dismiss, stale reason, applied version link.
- Package: include/exclude/any per card, trend, best results, other commanders.
- Threats: up to four commanders, tabbed, accessible tab semantics.
- Compare: two decks side by side (details below).

Components: stat cards, section headers, charts, data tables, dialogs, toasts for errors, skeletons/spinners for slow
analyses (the rating report can take 30+ seconds: progress indicator plus elapsed time, never a frozen page), empty
states with the next action.

### Charts (every graph)

- Title says what is shown; axes labelled with units; basis label (exact / counted / estimate) and sample size
  visible with the chart; the field's middle half drawn as a legible band; intervals drawn as ranges, not points.
- Inline SVG from response data (no chart library needed at any size), with a text table beneath each chart.
- Tooltips/tap details on marks; `role="img"` with a descriptive `aria-label` per chart; the table carries the same
  numbers for screen readers.
- No unknown value is ever drawn as zero: the mark area shows "n/a (reason)" text instead.

### Tables (card lists, comparisons, versions)

- Real `<table>` semantics; sticky header within its scroll container; sortable columns via buttons with
  `aria-sort`; a search/filter input above long tables; row tap targets ≥ 44 px on touch; responsive: the table
  scrolls horizontally in its container at phone width rather than overflowing the page.

## Compare decks (owner requirement)

- Both slots accept a link, pasted text, or a saved deck; the first slot is not limited to saved decks.
- A deck that is not saved shows as a read-only preview in the comparison, marked "preview — not saved", with
  "save as my deck" available (plan 7's copy-to-editable); no edit controls on an unsaved deck.
- If the API rejects an unsaved preview deck for comparison or analysis, add the smallest library-style extension
  that accepts it (tested offline, existing endpoints unchanged) rather than forcing a save.

## Accessibility and responsive acceptance

- Real forms and buttons; every control has an accessible name; landmarks (`header`, `nav`, `main`) and headings in
  order; visible focus on every interactive element; full keyboard operation of nav, tables, dialogs (focus trap in
  dialogs, Escape closes) and charts (table fallback).
- 4.5:1 text contrast and 3:1 UI-edge contrast in both themes, including chart colours against their background
  (measured values recorded in the design system doc); no information by colour alone.
- `prefers-reduced-motion` respected; `prefers-color-scheme` default honoured.
- No horizontal overflow at 360 px and 768 px on every main screen; layouts adapt at phone, tablet and wide desktop;
  touch targets ≥ 44 px.

## Tests (test-first; existing Playwright tests kept passing or deliberately updated)

- Theme: toggle switches both themes (computed styles checked, not just the attribute); persistence across reload;
  system preference default with no stored choice; contrast-relevant tokens applied.
- Responsive: at 360 px and 768 px, no horizontal overflow on each main screen.
- Compare: first slot from a link or pasted deck shows a read-only preview and "save as my deck"; saved-vs-saved and
  preview-vs-saved comparisons render numbers; unsaved deck shows no edit controls.
- Keyboard: nav reachable and operable by keyboard alone; dialog focus trap and Escape; sortable table via keyboard.
- Existing plan 7 behaviours (load, edit, versions, suggestions, package, threat) still pass, updated where the DOM
  changed deliberately.
- A missing browser fails the browser tests with an install hint, never skips.

## Gates

Crapper worst CC under 10, dryer, and the mutation wrapper for each new or changed Python file under `src`
(`python scripts/mutate_progress.py --no-coverage --mutate-all <file>`); JavaScript verified by the browser tests and
a real-browser pass on the owner's data (screens at 360/768/1440 px, both themes, every screen, before/after
screenshots under `docs/recon/plan9-*.png`, recorded in the source-recon doc). Whole suite green before each commit.
