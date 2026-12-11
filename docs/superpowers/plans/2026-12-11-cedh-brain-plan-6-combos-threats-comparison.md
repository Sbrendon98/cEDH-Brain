# cedh brain, plan 6: combos with field statistics, pod threat analysis, deck against deck

> For the implementing agent: test-first (ub-mode). Tasks are behaviour; interfaces are yours to design, but reuse what
> plan 5 built (`field/package.py` `analyse_package`, `field/summary.py`, `field/pool.py`, `combos.py`). Figures marked
> *checked* were computed from real data.

**Goal.** Three things the cedh.io pages show that this project lacks, for any commander (solo or pair), none tied to Kinnan:
1. every combo of a commander's field with its **play rate** and the win-rate and conversion differences of the decks that run it;
2. **threat analysis**: up to four commanders (a pod), each with its most played combos, so the owner knows what to hold interaction for;
3. **deck against deck**: two decklists (same commander or not) compared card by card, combo by combo, composition by composition.
Also the owner's own deck: its combos in the deck, and the ones 1 or 2 cards away, each with the field's numbers.

**House rules unchanged.** Stdlib only; tests never touch the network (Spellbook is faked with the saved fixtures); unknown is
None / `n/a (reason)`, never 0; "associated with", never causal; a difference and an interval print only when each side
has at least `RatingRules().min_players` players (plan 5's rule: reuse the one comparison in `field/package.py`, never
a second formula); every figure labelled exact / counted / estimate with sample sizes; Spellbook credited; gates on every
task: crapper worst CC < 10, dryer, mutator `--no-coverage --mutate-all` all killed.

## Data facts (checked)

- A combo in Spellbook's `find-my-combos` response lists its card names (`Combo.cards`) and abstract requirements
  (`Combo.templates`, e.g. "any creature"); a combo can contain the commander itself. For a field, one request with the
  commander(s) and the pool cards of the field (`field/pool.field_combos`) returns the combos made only of those cards.
  The saved fixture `tests/fixtures/spellbook/find-my-combos-kinnan-pool.json` (471 pool cards) holds 158 included combos.
- A combo is "run" by a deck when the deck holds every named card; templates cannot be matched against a card list, so
  a combo with templates is reported with a note ("also needs: ...") and counted as run on its named cards only, stated.
- cedh.io's threat page shows combos at 99.8% / 97% play (Thassa's Oracle plus a tutor effect) with a delta near 0, so
  play rate and delta are shown together and ranking is by play rate; a combo played by almost every deck has no usable
  "rest" and prints `n/a`.
- Plan 5 fixtures: `tests/fixtures/field/pairs-sample.jsonl.gz` (Thrasios/Tymna 22, Kraum/Tymna 68, Thrasios/Yoshimaru 14,
  Tayam 12) and `kinnan-sample.jsonl.gz` (289).

---

## Task 1: field combo statistics

Behaviour:
- `field_combo_stats(field, combos, ...)`: for every included combo of the field's Spellbook report, the decks of the field
  running it (named cards all held, the field's own commanders counted as held), the play rate (decks running / field
  decks), and the matching-versus-rest win-rate and conversion comparison from plan 5's `Comparison` (so the 5-player
  rule and the evidence word come with it). Combos run by no deck are listed apart with their count, not as rows of zeros.
- Order: play rate high to low, ties by combo id. A top-N option and a minimum decks option exist; the report states both.
- A combo with templates carries them in the row (text) and a note that the field count uses the named cards only.
- No Spellbook data for the field (offline or error) gives no rows and the reason, never an empty success.
- Commander cards inside a combo are never "missing": the commander is held by every deck.
Acceptance: on the Kinnan sample with the saved pool response, the play rate of a combo equals the one-card or
multi-card `analyse_package` include result for the same cards (compare against plan 5's function, same numbers);
a combo naming the commander counts decks by its other cards; a combo with all pieces in no deck is in the unplayed list;
a 1-deck play shows evidence "anecdotal" and a `n/a` difference.

## Task 2: threat analysis

Behaviour:
- `threat_analysis(snapshot, commander_labels, ..., combos_for)`: 1 to 4 commander sets (labels `"A / B"`, same helper as
  elsewhere; more than 4 refused, duplicates refused). Each gets its field (window, `min_players` as everywhere), its combos
  (one cached Spellbook request per set through `field_combos`, injected `fetch`) and its Task 1 rows.
- Report per commander: field size and meta share (decks of the set / decks with a list), then the combos ranked by play
  rate, each with the evidence word; plus a "win conditions" line: the combos' produced features (`Combo.produces`) counted
  over the combos by the decks that run them (so "Infinite mana", "Win the game" are comparable), as counted facts.
- The pod summary: combos shared by two or more of the pod's commanders (same combo id) listed once with each commander's play rate.
- Each combo prints its Spellbook steps and prerequisites (text from the response) so "how it works" is available, and its id
  with the Spellbook link form `https://commanderspellbook.com/combo/<id>` printed as text, not fetched.
- `scripts/threat_analysis.py --commander "A / B" (1-4 times) [--since-days N | --all-time] [--min-players N] [--top N] [--json]`.
Acceptance: hand-made two-commander pod from the pairs fixture with a faked Spellbook fetcher: each commander's rows are its
own field's; the shared-combo list appears; five commanders refused; a commander with no field data says so and the other
sections still print; the script runs end to end on a temp data dir in text and `--json`; a Spellbook failure for one
commander does not stop the other (reason printed for that one).

## Task 3: the deck's combos with field numbers

Behaviour:
- For a loaded deck (any source `load_deck` accepts) and its commander's field: the combos in the deck (`ComboReport.included`)
  and the near-combos (`almost_included`) grouped by how many cards are missing (1, 2; more are counted not listed), each
  row with the field play rate of the combo, the win and conversion differences (Task 1 comparison), and for near-combos the
  missing cards by name with each missing card's own field play rate and rating label (plan 4 `CardStat`).
- Combos in the deck that no field deck runs are marked "not seen in this field".
- Added as a section "Combos against the field" to `deck_ratings.py` / `rating_report.py`; the existing combo-association
  section of plan 4 stays and is not duplicated: if plan 4's section already prints a combo, this section is the full
  list and the plan 4 section keeps only its guarded associations (state both in the report).
Acceptance: a Kinnan deck from `kinnan-decklist.txt` with the saved Spellbook fixtures (included and almost-included)
prints both groups; a missing card shows its play rate; a field with no data prints reasons; `to_dict` keys exist; existing
rating-report tests keep their meaning.

## Task 4: deck against deck

Behaviour:
- `compare_decks(first, second, ...)` takes two resolved decks (any commanders). Output: cards only in first / only in
  second / in both (name order, basics counted by quantity separately), a mana-value curve and type composition side by
  side (reuse `deckstats/composition.py`), pip and tag summaries side by side (reuse `deckstats/mana.py`, `tags.py`), the
  combos of each (`compare_combos`: both / only first / only second) and, when both decks have the same commander set,
  the field rating of each deck's unshared cards (plan 4 `CardStat`, best first) so the difference can be read in field terms.
- Different commanders: field ratings are shown per deck against its own field and the report says they are not comparable
  with each other.
- `scripts/deck_compare.py FIRST SECOND [--since-days N|--all-time] [--min-players N] [--json]`, sources as `load_deck`;
  a deck with unresolved cards says so and its numbers carry the missing names.
Acceptance: two hand-built decks with known overlap give exact only/both lists and curve differences; the same deck twice
gives no differences; two decks with different commanders print the not-comparable line; script end to end with text decks
and fakes, text and `--json`.

## Task 5: live checks and notes

On the real snapshot with one Spellbook request per commander (owner's machine; Spellbook documented API, cached):
1. Threat analysis of a four-commander pod such as the one on the saved cedh.io page (Kraum/Tymna, Kinnan, Thrasios/Yoshimaru,
   Tayam): our top combos and play rates against the saved page (Brain Freeze + Lotus Petal + Underworld Breach 99.8% for
   Kraum/Tymna; Thassa's Oracle + Tainted Pact 97%; Thassa's Oracle + Demonic Consultation 95.5%). Differences are findings.
2. The owner's Kinnan deck: combos section end to end, requests made and time.
3. Deck against deck: the owner's deck against another saved list.
Record under "Plan 6 live checks" in `docs/recon/2026-12-09-source-recon.md`.
