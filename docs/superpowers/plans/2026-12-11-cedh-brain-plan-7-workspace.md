# cedh brain, plan 7: the workspace (saved decks, versions, suggestions, local server and page)

> For the implementing agent: test-first (ub-mode). Tasks state behaviour; interfaces are yours to design. Everything
> the page shows is computed by the existing library (plans 1-6); the page and server contain no statistics of their own.

**Goal.** An interactive local page for any commander and any deck the owner builds or imports (Moxfield, Archidekt,
EDHTop16 or pasted text): load a deck, see its statistics, ratings, insights, combos and composition against its field,
edit it (add or remove a card, return to an earlier version), review pending suggestions, run a package analysis, a pod
threat analysis and a deck-against-deck comparison. Spec sections 5, 9 and the "Pending suggestions" flow of section 10.

**Not in this plan.** The omp skill and the judge and builder agents (plan 8) write suggestions through the suggestion
store built here. The calibration lab (plan 6b) follows. No accounts, no network exposure: the server binds 127.0.0.1 only.

**House rules.** Stdlib only for the library and server; the page is plain HTML, CSS and JavaScript, no framework, no
external scripts or fonts (works offline); tests never contact a site (Scryfall and Spellbook are faked) ; unknown is
`n/a (reason)`, never 0; every number on the page carries its label (exact / counted / estimate), sample size and the
data window; "associated with", never causal; legality warned never blocked; only the owner's own deck is editable, a
comparison deck is read-only until the owner makes an editable copy; edits never touch Moxfield or Archidekt; each change
is a new version and earlier versions are kept. Quality gates on every library task: crapper (worst CC < 10), dryer,
mutator `--no-coverage --mutate-all` all killed. JavaScript is checked by the browser tests (task 6), not by mutation.

## What exists

`Deck`/`CardEntry` (`deck.py`), `load_deck(source)` (`importers/load.py`), `resolve_deck`/`CardStore` (`cards/`),
`legality_warnings`, `deckstats.*`, `field/*` (ratings, insights, package, trend, elsewhere, combo_stats, threat,
deck_combos, deck_compare, composition vs field), `rating_report`/`package_report`/`threat`/`deck_compare` with
`to_dict()`, the Plan 2 read-only server (`server.py`, `page.py`, `scripts/serve.py`), data folder `CEDH_BRAIN_DATA`
(`config.py`). Playwright's Chromium is installed on the owner's machine (`uv run --with playwright`).

---

## Task 1: the deck store (saved decks and versions)

Behaviour:
- A saved deck has a stable id (slug of the name plus a short counter, no personal data), a name, a source note
  (where it came from, or "built here"), creation time and a list of versions numbered from 1.
- A version is immutable: the full `Deck` (commanders, cards, extra boards such as Considering, import warnings, printing
  and tags, nothing dropped), a timestamp, a one-line change note and a machine-readable change (cards added and removed
  against the previous version). The round trip `Deck -> JSON -> Deck` is lossless for every field (test on the Kinnan
  decklist fixture and a deck with extra boards, partners, printings and unknown optional fields = None).
- Operations: create from a loaded deck (version 1); list decks (id, name, commanders label, latest version, updated);
  load a version (latest by default); save a new version from a changed deck with a note; **revert** = a new version whose
  cards equal an earlier version (the history is never rewritten; the note says which version it returns to); rename;
  delete a saved deck (asks for the id again as a parameter, to avoid accidents; history gone with it); make an editable
  copy of a deck (imported comparison deck -> saved deck, version 1).
- A saved deck is the owner's editable deck; an imported deck not saved is read-only by construction (nothing in the
  store holds it).
- Files under `data/decks/<id>/` one JSON per version plus a small index; writes are atomic (temp file then rename) and
  safe against two writers (a lock file or compare-and-swap on the latest version number: saving with a stale base
  version is refused with a clear message, not merged).
- A damaged or hand-edited version file is reported by name and skipped in listings; it never crashes a listing.
Acceptance: round trip tests, version numbering and immutability, revert gives a new version equal to the old cards,
stale-base refusal, atomic write (a failure while writing leaves the previous state intact), damaged file skipped.

## Task 2: edits and legality on a saved deck

Behaviour:
- Pure functions over a `Deck`: `add_card(deck, name, board="main", quantity=1)`, `remove_card(deck, name)`,
  `swap(deck, out, in)`, `set_quantity`, `move_to_board`. Names are matched on front face; adding a name already present
  raises a clear refusal unless the card allows many copies (the legality helper decides, only warned, never blocked:
  the edit is applied and a warning returned). Removing a card that is not in the deck is an error with the name.
- Every edit returns the new deck and the legality warnings for it (plan 3's `legality_warnings`, plus "unknown card" for
  a name Scryfall does not know) so the page can show them beside the saved version; the saved version records
  `legal: false` when any warning exists ("a draft may be saved with warnings and is labelled not legal").
- Card search for "add a card": a local-only suggestion list: prefix then substring match over card names already known
  locally (the card cache, the cards seen in the deck's own field, the deck itself), with the field play rate of each
  hit; plus exact lookup of a typed full name through the card store (one bulk request, existing 429 handling). No
  autocomplete traffic to Scryfall.
Acceptance: each edit's result and warnings on hand-built decks; swap equals remove plus add; a banned card, an
off-colour card, a second copy of a non-relentless card, a 101-card deck each give the matching warning and are still
applied; search ordering (prefix before substring, then play rate, then name) on a hand-built cache.

## Task 3: the suggestion store

Behaviour (spec section 10, "Pending suggestions"):
- A suggestion: id, deck id, base version, card out, card in (either may be empty for a pure cut or add), reason text,
  author (`builder`, `judge`, `owner`, free text), created time, status `pending` / `applied` / `dismissed`, and for
  applied ones the version it created. Stored under `data/suggestions/<deck id>/`.
- Create (agents call this through the library in plan 8); list by deck and status; apply; dismiss (with optional note).
- Applying saves a new version of the owner's deck through the deck store; allowed when the card out is still in the
  deck at the latest version and the card in is not already there; if the deck moved on and the swap still makes
  sense it applies with a note that the base version differed; if not, the suggestion is marked `stale` with the reason
  and nothing is changed. Applying twice is refused.
- A suggestion never edits a deck by itself; creating it changes nothing about the deck.
Acceptance: lifecycle tests, stale and double-apply refusal, apply creates exactly one new version with the suggestion id
in its note, dismiss changes nothing, concurrent create does not lose a suggestion.

## Task 4: the local API

Behaviour: extend the server (keep `scripts/serve.py`, plan 2's summary and commander endpoints continue to work) with
JSON endpoints over the library; all computation goes through existing report objects' `to_dict()`.
- Decks: list; create from `source` (any `load_deck` source, URL or pasted text) saved immediately or returned as a read-only
  preview; load a version; edit (one of Task 2's operations on the latest version, with `base_version`); revert; rename;
  delete; copy-to-editable.
- Analysis, each taking `deck` (saved id plus optional version, or an unsaved preview token) and the field filters
  `since_days` / `all_time` / `min_players`: rating report (ratings, insights, associations, combos against the field,
  composition against the field), deck combos, package analysis (commander label, include/exclude/any), threat analysis (1-4
  commander labels), deck comparison (two decks), card detail (Oracle text from the card store, rating row, usage).
- Suggestions: create, list, apply, dismiss.
- Provenance on every analysis response: snapshot span, tournaments, window, filters, data source credits, whether the
  numbers are small-sample, and the deck version, so the page's top bar is filled from the response, not recomputed.
- Safety: binds 127.0.0.1 only; mutating requests need `Content-Type: application/json` and a matching `Host` and `Origin`
  (so a web page elsewhere cannot post to it); bodies capped in size; every error is JSON `{error, detail}` with the right
  status (400 bad input, 404 unknown id, 409 stale base version, 422 unloadable deck, 502 a data source failed with its
  reason); no stack traces; a long analysis does not block other requests (threading server, a per-key lock so the same
  expensive analysis is not run twice at once); results of an analysis are cached in memory by (deck version, filters,
  snapshot mtime) and the cache never serves stale data after a deck edit.
- Network use is injected (a `fetch` for Spellbook and Scryfall) so tests run offline against the saved fixtures.
Acceptance: server tests with `urllib` against a server started on port 0 with fakes: every endpoint's success and its main
failure; the CSRF-style refusals (wrong Origin, wrong content type); edit then analyse shows the edit; a second identical
analysis is served from the cache without calling the fakes; a Spellbook failure gives 502 for the combos part while the
rest of a rating report still returns.

## Task 5: the page, first half (load, one deck, details)

Plain `index.html`, CSS and JS files served by the server (one file each is fine; no build step, no external resources).
- A bar on every screen: commander label (or pair), deck name and version, the data behind the numbers (source, date range,
  window and size filters, snapshot freshness) and the small-sample warning where the response says so. Filters (window,
  size) change the bar and the numbers together.
- Screen 1, load: paste a link or text, or open a saved deck; a preview of an unsaved deck is read-only and offers "save as
  my deck". Import failures show the reason and what to try.
- Screen 2, one deck: cards by group (type or board) with each card's play rate, rating word and win difference with the
  evidence label; sections for ratings, the four insight groups, combos (in the deck, one and two cards away), composition
  against the field as bars with the middle half marked, mana and hand statistics, legality warnings. Clicking a card
  opens a panel with the Oracle text, its rating line with sample sizes and its usage in the field.
- Every number shows its label and, on hover or in the detail panel, its sample size and interval; "n/a (reason)" is
  shown as written, never as 0 or blank.
- Charts are inline SVG made from the response data (bars, a mana curve with the field's middle half band, a trend
  line); no chart library; each chart has a text table version beneath (accessibility and testing).
Acceptance: Playwright tests (task 7 sets up the harness; write these tests here) against a server with fakes: load by
pasted text, see the bar and the sections, click a card and see its panel, change the window filter and see the bar and a
number change, an import failure message.

## Task 6: the page, second half (edit, versions, suggestions, analyses)

- Screen 4, edit (only for saved decks): search box with the local suggestions of Task 2, add, remove, swap, quantities;
  legality warnings shown live beside the edit; "Save version" with a note; the version list with the change of each
  version, open an old version read-only, "return to this version" (a revert, a new version); unsaved changes are shown and
  survive a reload of the page until saved or discarded (kept in the page's local storage, keyed by deck id and base
  version, with a clear "unsaved changes" mark).
- Screen 5, suggestions: pending list per deck (card out, card in, reason, author, age, base version), apply and dismiss,
  a stale one shows its reason; applying reloads the deck at the new version.
- Package screen (include / exclude / any per card, the report with trend and best results and other commanders), threat
  screen (up to four commanders, tabs), comparison screen (two decks side by side, the second read-only with "make an
  editable copy").
- Keyboard use: forms are real forms, all controls reachable, visible focus, labelled inputs.
Acceptance: Playwright tests: add and remove a card and see the warning and the new version; revert to an earlier version;
reload with unsaved changes and find them; apply one suggestion and dismiss another (created through the library) and see the
version list; package analysis from the page equals `package_analysis.py --json` for the same filter (compare the
numbers); comparison page makes an editable copy; a read-only comparison deck offers no edit controls.

## Task 7: harness, scripts and live run

- Browser test harness: `uv run --with playwright` Chromium, pytest fixtures that start the server on a free port with fakes
  and a small fixture snapshot, a clean data dir per test; tests marked so they run by default when Chromium is installed
  and are reported (not silently passed) when it is missing: a missing browser fails the browser tests with an install hint
  instead of skipping.
- `scripts/serve.py` serves the workspace (snapshot path, port, data dir, default window); prints the URL and the data credits.
- `docs/usage.md`: how to start, load a deck, the data files, what each screen shows, where numbers come from, what
  "n/a" means; short.
- Live run on the owner's machine: serve the real snapshot, load the owner's Archidekt Kinnan deck and a pair-commander deck
  (Thrasios / Tymna sample list), apply the spec's end-to-end steps 1-6 through the page in a real browser (screenshots
  saved under `docs/recon/`), note the numbers matching the report scripts. Record requests made and timings under
  "Plan 7 live run" in `docs/recon/2026-12-09-source-recon.md`.
