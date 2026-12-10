# cedh brain, plan 5: fields for any commander, filters, package analysis, composition against the field

> For the implementing agent: build with test-first (ub-mode). Every task is behaviour, not code: the interfaces are
> yours to design, but the names named here are the ones later plans will call. Numbers marked *checked* were
> computed from the real snapshot or the saved fixtures; any other figure you need you compute from the fixtures.

**Goal.** The statistics must work for the owner's own deck whatever the commander is, including partner pairs.
Today `build_field` matches one commander *name*, so a Thrasios/Tymna deck is compared with every Thrasios deck
(Rograkh/Thrasios, Thrasios/Yoshimaru, ...). 33% of the decks with a list in the snapshot (31,129 of 94,781, *checked*)
have two commanders, and the three biggest commanders are pairs. This plan fixes that first, then adds what the
reference pages in `docs/recon/2026-12-11-cedh-io-reference-notes.md` show a deck tool needs: a tournament-size
filter, package analysis (include / exclude / any), and the deck's composition against the field average.

**Not in this plan** (later): combo statistics and pod threat analysis (plan 6), deck-vs-deck comparison (plan 6),
saved decks, versions, the editing page (plan 7), the omp skill and agents (plan 8).

**House rules that still hold.** Stdlib only, Python 3.12+; tests never touch the network; every figure carries its
label (exact / counted / estimate) and its sample size; unknown is `None`, never 0; wording is "associated with",
never causal; no new Scryfall traffic except the existing bulk `get_many` through the cache. Quality gates on every
task as before: crapper (worst CC < 10), dryer, mutator (`--no-coverage --mutate-all`, all mutants killed).

## Data facts this plan rests on (checked on the real snapshot)

- Commander order inside a deck is not stable: the same pair appears as `(Thrasios, Tymna)` 2,504 times and as
  `(Tymna, Thrasios)` 112 times. A commander is therefore a **set** of front-face names.
- 445 ordered tuples collapse to 368 sets among pairs; 1,710 commander sets have at least one list.
- New fixture `tests/fixtures/field/pairs-sample.jsonl.gz` (111 KB, ten whole real tournaments from the last 180 days
  of the snapshot, kept in snapshot record form). Tournament sizes are real (24, 24, 28, 51, 72, 82, 87, 89, 92, 100
  players, top cuts 4, 4, 10, 10, 16 x 6). Only decks of four commander sets keep their card list (116 decks);
  every other standing keeps its commanders and record but has no list, so it counts toward the tournament size
  without being a deck: Kraum / Tymna 68, Tayam 12, Thrasios / Yoshimaru 14, **Thrasios / Tymna 22** (all in the order
  Thrasios, Tymna). Thrasios / Tymna decks by tournament size, *checked*: 22 at any size, 18 in tournaments of 25+
  players, 16 of 50+, 12 of 80+, 5 of 90+. It has no solo Thrasios or solo Tymna deck: build those by hand where a
  test needs one. The fixture spans only 8 days, so a time window never removes anything from it.
- A cedh.io Kinnan page and our Kinnan 180-day field agree within 2% on decks (see plan 4's calibration); the pair
  numbers they show for Thrasios / Tymna (2,223 decks all time, 59.5% inclusion of a ten-card package) are a sanity
  target for the live check, not a test oracle: our snapshot holds 2,616 complete Thrasios / Tymna decks (*checked*).

---

## Task 1: a commander is a set of names

Behaviour:

- A commander identity is the set of front-face names of the deck's commanders, order and `//` back faces ignored.
  The field of `{Thrasios, Tymna}` holds exactly the decks whose commanders are those two, in either order. It holds
  no Rograkh / Thrasios, no Thrasios / Yoshimaru, no solo Thrasios, no solo Tymna deck. A solo `{Kinnan}` field holds
  only decks whose commander set is exactly Kinnan (a Kinnan deck with a second commander is not in it).
- `fieldstats.commander_entries`, `fieldstats.meta_share`, `field.build_field`, `field.normalise_cards` take the set
  (any iterable of names; a bare string is a mistake that raises `TypeError`, because a string is an iterable of
  letters). `CommanderField.commanders` is the sorted tuple of the names. `normalise_cards` removes **every**
  commander of the set from a deck's cards, not only the first.
- A helper turns a label into a set: `"Thrasios, Triton Hero / Tymna the Weaver"` (the form cedh.io and EDHTop16 show,
  names separated by ` / `) gives two names; a label with no ` / ` gives one. Card names that contain ` // ` are not
  split. The helper lives where scripts and the CLI can both use it, and the reverse (set to label, sorted names joined
  by ` / `) is what every report prints.
- Meta share of a set is decks of exactly that set / entries with a submitted deck, as now.
- Everything that read `deck.commanders[0]` or `field.commanders[0]` now uses the whole set: `rating_report.build`
  (the deck's set), `field.associations` (excludes all commanders from a deck's cards), `field.pool.field_combos`
  (already sends every commander to Spellbook; check it still does), `scripts/topdeck_compare.py --commander` (accepts a
  label), `scripts/deck_ratings.py`. A deck with no commander still raises the existing "names no commander" error.
- Every existing test of a single-commander field must pass unchanged in meaning: the Kinnan fixture's field is the
  same decks as before, because the Kinnan sample has no deck with a second commander. If one does, say so and keep
  the old expected numbers only if they still hold.

Acceptance, from the pair fixture:
- `build_field(snapshot, {"Thrasios, Triton Hero", "Tymna the Weaver"})` has 22 decks; the same with the two names
  reversed has the same 22; `{Thrasios}` alone has 0; `{Kraum, Tymna}` has 68; `{Tayam}` has 12.
- Reverse the commander order inside a copy of the fixture's decks for half of them: still 22.
- A hand-built tournament with a deck of Thrasios alone, Thrasios / Tymna, Tymna alone and Rograkh / Thrasios gives each
  of the four fields exactly its own deck.
- A deck report built for a Thrasios / Tymna list names `Thrasios, Triton Hero / Tymna the Weaver` and its field has
  22 decks (use the fixture and a decklist built from one of its decks).

## Task 2: tournament-size filter

Behaviour:
- `build_field(..., min_players=N)` keeps entries whose tournament had at least `N` players (the entries of its
  standings, whether or not they have a list, the same size `FieldEntry.tournament_size` already holds). Default `None`
  keeps all. `N` below 1 is refused, as `positive_int` refuses a window.
- `CommanderField` records `min_players` and the reports print it beside the window ("last 180 days, tournaments of 50+
  players").
- cedh.io offers All, 16+, 30+, 50+, 100+, 250+; any positive number is allowed here.
- The filter applies before every statistic of the field (ratings, insights, associations, package, composition).
- `scripts/deck_ratings.py` and `scripts/topdeck_compare.py` gain `--min-players`; `scripts/deck_ratings.py` accepts
  `--all-time` for "no window" if it does not already.

Acceptance: from the pair fixture, Thrasios / Tymna has 22, 18, 16, 12 and 5 decks at `min_players` 1 (None), 25, 50, 80
and 90 (*checked*); a filter that removes everything gives an empty field whose report says "0 decks" and shows no
estimate; `min_players=0` and `-3` are refused with a message that names the option.

## Task 3: the field's own figures

A field summary is the yardstick every analysis is read against.

Behaviour (the same definitions as the card ratings, so a package and a card can be compared):
- decks, players (clusters), games (wins + draws + losses over entries with a full record), win rate (wins / games,
  draws in the denominator) with a player-clustered 95% interval; entries with an unknown record add no games.
- conversion: entries with a known cut only; cut rate, expected cuts (sum of top cut size / tournament size over those
  entries), conversion score = 100 x cuts / expected cuts with a clustered interval (the ratio estimator with `x` = the
  entry's top cut size / tournament size). `None` where the denominator is 0 or there are fewer than two players.
- Each figure carries its counts, and the summary's `basis` says "counted" for the counts and "estimate" for the
  intervals.

Acceptance: on the Kinnan fixture the summary's decks, games and win rate equal what `fieldstats.entry_stats` gives for
the same entries; conversion score equals `entry_stats`'s. On hand-built entries the clustered interval equals
`estimates.ratio_estimate`'s (one implementation, not a second formula).

## Task 4: package analysis

A package is a set of cards from one field, each marked **include** (the deck must hold it), **exclude** (it must not)
or **any** (shown, never filters). Names are matched on the front face; a card seen in the field but not in the package's
filter is ignored.

Behaviour:
- Decks matching: all includes present, no exclude present. With no include and no exclude the match is the whole field.
- Reported, each with counts and a label:
  - decks matching, share of the field (inclusion rate = matching / decks), players, games;
  - win rate of the matching decks and of the rest of the field, the difference with its 95% interval (the existing
    clustered `estimates.difference`, matching versus the rest), and the field average beside them;
  - conversion score of the matching decks and of the rest, the same difference;
  - an **evidence word** from the decks matching, our own thresholds, stated in the output: fewer than 10 decks
    "anecdotal", 10 to 29 "indicative", 30 or more "solid"; no matching deck: no figures, `None`, never 0.
- cedh.io shows the delta against the commander average, which already contains the package decks. Ours is matching
  versus the rest; the field average is printed too, so both readings are possible. The reports say which is which.
- A package card that no deck of the field holds is named ("never seen in this field"); an include like that gives 0
  decks. A basic land or a commander of the set in the package is refused with a message (basics and the commander
  are not tracked; every deck has the commander).
- Any number of cards is allowed (cedh.io allows 2 to 10; here 1 or more, and none with a filter-free "any" list).
- Everything is stated as "decks that include / exclude these cards" and "associated with", never as causes.

Acceptance, from the pair fixture and hand-built fields:
- Including a card held by every Thrasios / Tymna deck gives all 22 decks and a difference of `None` (nothing to
  compare with: no deck without it). Excluding the same card gives 0 decks.
- Include A and exclude B returns exactly the decks with A and without B; `any` cards never change the count.
- With three hand-built players the clustered rules apply: two decks of one player count as one cluster, a package held
  by one player has no interval.
- The matching-versus-rest difference for one card equals the unshrunk difference `ratings.card_stats` measures for
  that card (same entries, same estimator), so a one-card package agrees with the card rating's raw numbers.

## Task 5: package trends, best results, the package in other commanders

Behaviour:
- **Trend**: slices of 30 days counted back from the newest entry date in the field, oldest first. Per slice: decks,
  decks matching, inclusion rate, win rate of the matching decks and the rest (None where a side has no games), games.
  Entries with no date are left out of the trend and their number is printed. A slice with no decks is kept, shown as
  empty, never dropped silently.
- **Best results**: the matching decks that made a known cut, ordered by tournament size (larger first), then record
  (more wins first), then tournament name; at most 10. Each line: tournament name, date, size, player, record
  (wins-draws-losses). `FieldEntry` gains `tournament_name` and `player_name` (empty-string defaults, last in the
  constructor so every existing positional call keeps working).
- **Elsewhere**: `package_elsewhere(snapshot, include, exclude, since_days, min_players, home)`: every other commander
  set with at least one matching deck, ordered by matching decks: set label, decks matching, decks, play rate, win
  difference and conversion difference (matching versus the rest of that set, `None` below two players on a side) and
  that set's decks. One pass over the snapshot, not one field build per commander. No pooled "all commanders" average:
  commanders differ and pooling them would confound the number; the reason is printed in the report.

Acceptance:
- The trend slices' deck counts add up to the field's dated decks; with two hand-built tournaments 31 days apart the
  decks fall into different slices and the boundary is inclusive at the older edge (state the rule and test the two sides).
- Best results never contain an entry whose cut is unknown or false; an unknown cut is not a miss and not a result.
- Elsewhere, on the pair fixture with a card played by Thrasios / Tymna and Kraum / Tymna decks, lists Kraum / Tymna and
  Thrasios / Yoshimaru with the right counts, excludes the home set, and a commander set with no matching deck is absent.

## Task 6: the deck's composition against the field

Behaviour:
- `FieldEntry` gains `basics`: the number of basic-land cards in the main deck (the quantities of the names in
  `BASIC_LANDS`), `None` when unknown. A deck's own composition counts basics as lands; the field cards still leave
  them out.
- With card data for the field's cards (the existing cached `get_many`, front-face names; cards Scryfall does not know
  are counted and named, not guessed) the field composition has, for each card type and for lands, nonlands and each
  mana value 0..6 and 7+ (the same buckets as `composition`): the field **mean** per deck and the **middle half**
  (25th to 75th percentile, linear interpolation, stated). The mean mana value of the nonland cards likewise.
  Only decks whose every card resolved take part; the report says "N of M decks compared".
- The deck's own `Composition` is shown beside it and the report marks each value "above the middle half", "inside",
  "below" the field. These are descriptions of where the deck sits, not advice.
- One function computes a deck's per-type and per-mana-value counts for both the deck report and the field, so the
  two cannot drift: for a field deck the numbers equal `composition()` of the same list (test on one fixture deck).

Acceptance: on hand-built decks with known types the means and quartiles are exact; a deck with 38 lands in a field
whose middle half is 35 to 37 is "above"; a field with no fully resolved deck reports no comparison, with the reason.

## Task 7: reports and scripts

- `scripts/package_analysis.py --commander "A / B" --include X --exclude Y --any Z [--since-days N | --all-time]
  [--min-players N] [--data ...]`: prints the package report (Task 4 and 5) with labels; `--commander` is also read
  from a deck source (`--deck SOURCE` loads the deck through `load_deck`, takes its commanders and its card names as
  the include list unless `--include` is given).
- `scripts/deck_ratings.py` gets a "Composition against the field" section (Task 6) and `--min-players`.
- JSON (`--json`) parity with the other reports: `to_dict` for the new reports, plain data only, because plan 7's page
  reads it.
- Credits line as everywhere: TopDeck.gg, Scryfall, Commander Spellbook where it was used.

## Task 8: live checks and notes

On the real snapshot (owner's machine, `CEDH_BRAIN_DATA` set; one Scryfall bulk request set for composition):
1. Thrasios / Tymna: field size against our 2,616 all-time decks; inclusion of the ten-card package from the saved
   cedh.io page (Demonic Tutor, Mystic Remora, Orcish Bowmasters, Scrubland, Flusterstorm, Tundra, Force of Will, Chord
   of Calling, Veil of Summer, Esper Sentinel) against their 59.5%; win rate against their 20.3%.
2. Kinnan: Devoted Druid + Machine God's Effigy, 180 days, against their 17.8% inclusion and 21.6% win rate.
3. Tayam (a solo, non-Kinnan commander): the deck report, ratings and composition run end to end.
4. The owner's Archidekt Kinnan deck: `deck_ratings.py` end to end, time and Scryfall requests recorded.
Record every number beside theirs in `docs/recon/2026-12-09-source-recon.md` under "Plan 5 live checks". A difference is
a finding to explain (our window, our snapshot, our lists), not something to tune away.
