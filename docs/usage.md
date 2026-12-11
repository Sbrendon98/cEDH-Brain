# Using cedh brain

A local page for competitive Commander (cEDH) deck statistics. It works for any commander, solo or a partner pair.
Everything is computed on this computer from the saved TopDeck.gg tournament snapshot; the only sites it ever asks are
Scryfall (card data) and Commander Spellbook (combos), through a cache and at a polite pace.

## Start

```
uv run scripts/topdeck_fetch.py          # once, and now and then: saves the tournament snapshot
uv run scripts/serve.py                   # prints http://127.0.0.1:8765 and the data credits
```

Open the address in a browser. The server listens on 127.0.0.1 only, so nothing else on the network can reach it.

`scripts/serve.py` takes `--port`, `--snapshot FILE`, `--data DIR` (where decks, suggestions and caches are kept) and
`--window-days N` (the window the page starts with; the default is 180 days before the newest tournament).

## What is kept where

All under the data folder (`data/`, or `CEDH_BRAIN_DATA`):

| Folder | Holds |
| --- | --- |
| `topdeck/snapshot.jsonl.gz` | the saved tournaments (read only by the page) |
| `cards/` | Scryfall answers, one file per card |
| `combos/` | Commander Spellbook answers, one file per request |
| `decks/<id>/` | your saved decks: one file per version, never rewritten |
| `suggestions/<id>/` | pending, applied, dismissed and stale suggestions |

Your browser also keeps, for each deck you are editing, the changes you have not saved yet.

## The screens

**Decks.** Paste a Moxfield, Archidekt or EDHTop16 link, or a list as text (one card per line, `1 Sol Ring`, the
commander under a `// Commander` line), and choose *Show statistics*. That is a read-only preview: nothing is saved
until you choose *Save as my deck*. Your saved decks are listed below, and a lookup shows any commander in the snapshot.

**One deck.** The bar at the top says what every number is based on: the commander, the deck and its version, the
snapshot (tournaments, dates, when it was saved), the window and size filters, and a warning when the field is small.
The window and size boxes change the bar and the numbers together. Below it: the cards by type with each card's play
rate, rating word and win difference; legality warnings (warned, never blocked); card ratings; four insight groups;
combos in the deck and one or two cards away; the deck against its field (the middle half of the field's decks marked on
each bar and on the mana curve); mana and opening hands; and associations. Click a card for its Oracle text, its rating
line with sample sizes, and its use in the field. Every chart has the same numbers as a table beneath it.

**Edit** (saved decks only). Search a card (names already known on this computer, ordered by how many decks of this
commander play them), add, remove, swap, change copies, or move a card to another board. Legality warnings update with
each change. *Save version* needs a one-line note and makes a new version; earlier versions are kept and can be opened
read-only or returned to (which makes another new version). Unsaved changes stay in this browser until you save or
discard them. Saving is refused, with the reason, if the deck changed since the version you started from.

**Suggestions.** Cards the builder, the judge or you propose to take out or put in, each with its reason. A suggestion
never changes the deck until you press *Apply*, which saves a new version; *Dismiss* keeps the deck as it is. A suggestion
whose cards no longer fit the deck is marked stale with the reason.

**Package.** The decks of one commander that hold (and do not hold) some cards, against the rest of their field, with a
trend by 30-day slice, the best results, and other commanders that play the package.

**Threats.** One to four commanders of a pod, a tab for each: what their decks can win with, the combos they play, and
combos shared by more than one commander.

**Compare.** Two decks side by side. The second can be a saved deck or a pasted list, and is read-only; *Make an editable
copy* saves it as your own deck.

## Where the numbers come from, and what the labels mean

Each figure carries a label and its sample size:

- **exact**: a count of saved records (decks, cards, tournaments).
- **counted**: a count or share taken over the decks of the window.
- **estimate**: a rate or difference inferred from those decks. It comes with its sample (decks, games or players), and
  often an interval; on hover or in a card's panel you see the sample and the likely range.

Words are careful on purpose: a card or package is *associated with* better or worse results, never the cause of them.
A difference between two groups is shown only when each side has enough players.

**n/a (reason)** means the number is unknown, and the reason is written out: no decks in the field, too few games, a card
the card data does not know, or a site that did not answer. It never means zero.

## The same data from the command line

The page and the scripts share one library, so they agree: `scripts/deck_ratings.py`, `scripts/package_analysis.py`
(`--json`), `scripts/threat_analysis.py` and `scripts/deck_compare.py` print the same reports.


## Mutation runs with a progress bar

Run mutation tests through the wrapper instead of calling the mutator directly:

```bash
.venv/bin/python scripts/mutate_progress.py src/cedh_brain/commanders.py --no-coverage --mutate-all
```

It first asks the mutator for the file's site total (`--scan`), then runs the mutator and shows one in-place line like
`[####------]  42% of 40 selected sites  17/40  killed 16, survived 1  elapsed 1m32s`, refreshed a few times a second (or once every 10 seconds when output is not a terminal). The percentage counts the sites selected for this run — every site under `--mutate-all --no-coverage`, but in a differential run only survivors and sites in changed functions — not the mutator's kill rate. Survivors are printed with their line numbers as they appear and repeated at the end. Several files give a bar per file plus an overall bar.

Exit codes are the mutator's own: `0` all killed, `2` baseline failed, `3` a mutant survived; any other code (a crashed or interrupted run) is returned as it is. If the site total cannot be determined, the bar shows counts without a percentage and says why.
