# cedh.io reference notes (read from pages the owner saved by hand)

Provenance: the owner saved these cedh.io pages in a browser and handed them over: *How deck analysis works* (FAQ),
*Package Analysis* (empty form), *Sample Package Analysis* (Kinnan), *10 Card Package in Thrasios, Triton Hero / Tymna
the Weaver*, *Threat analysis* (four commanders) and one saved deck analysis of a non-Kinnan deck (Tayam, Luminous
Enigma), plus the cedh.io blog post "cedh.io Refactor and New Features" (13 Jan 2026). They were read once, locally.
No site was contacted, nothing is automated against cedh.io, and plain-text extracts live in the git-ignored
`docs/recon/reference/`. The page numbers below are cedh.io's own, quoted to understand what the features mean; we do
not copy their formulas or tune ours to match them.

## What cedh.io offers that this project does not have yet

| cedh.io feature | What it is | Where it goes here |
|---|---|---|
| **Commander pairs as one commander** | A "commander" is the exact pair, e.g. `Thrasios, Triton Hero / Tymna the Weaver`; `Kraum / Tymna` and `Thrasios / Yoshimaru` are different commanders. | **Plan 5, first.** Our `build_field` matches a single name, so a Thrasios/Tymna deck is currently compared with every Thrasios deck. 33% of decks with a list in our snapshot (31,129 of 94,781) are pairs, including the biggest (Kraum/Tymna 7,457, Rograkh/Thrasios 4,793, Rograkh/Silas 4,275). |
| **Tournament-size filter** | All, 16+, 30+, 50+, 100+, 250+ players, next to the time window (30/90/180/365 days, all). | Plan 5: `min_players` on the field next to `since_days`. |
| **Package analysis** | 2-10 cards per commander, each *Include*, *Exclude* or *Any*. Shows games and decks, inclusion rate (decks with the package / all decks), win rate and conversion score each against the commander average, combos that contain the package, win-rate and inclusion trends over time, best finishes with the package, and the same package in other commanders. | Plan 5. |
| **Deck composition vs the commander average** | Type breakdown and mana curve of the deck over the field average. | Plan 5 (needs the field's card data; Scryfall bulk, cached). |
| **Threat analysis** | Up to four commanders (a pod); for each, its combos ranked by play rate with win-rate delta and conversion delta, step-by-step "how it works", and "analyze as a package". Combos such as Thassa's Oracle + Tainted Pact are 97% played and carry about 0 delta, so the play rate and the delta must be read together. | Plan 6. |
| **Combos in the deck and near-combos** | Combos in the deck, and ones 1 or 2 cards away, grouped by missing cards, with the field's play rate and deltas. | Plan 6 (we already list combos and almost-included combos from Spellbook; the field statistics are new). |
| **Considering board** | A Moxfield "Considering" board is parsed and its cards get field statistics too. | Plan 7: our `Deck.extra_boards` already hold it; the workspace page treats it as the pending-suggestions list. |
| **Saved analyses, versions, sync from Moxfield** | Every analysis saved; versions to follow a deck; a sync button. | Plan 7, locally and without an account. |
| **Deck-vs-deck, package comparison, card tagging** | "Coming soon" there. Tagging (counterspell, ritual, draw, removal) we have in `deckstats/tags.py`. | Deck-vs-deck in Plan 6. |
| **Playtest link (eldrazi.gg)** | Opens Moxfield decks in a hand tester. | Not needed: `deckstats/hands.py` computes the odds locally. |

## What their wording tells us to keep or avoid

- *"A mirror, not a prescription"*: keep our "associated with" wording and the stated limits; their own FAQ says the
  same about small samples.
- Their "win rate vs average" description matches our design (a card starts at the commander's average and its own
  games pull it away; coloured only when unlikely to be luck and at least 1 point; a range is shown, for example
  "+3.1%, likely between +1.3% and +4.9%, from 360 decks"). Ours adds player clustering and a hold-out; nothing to change.
- Their **Deck Rating** (60% win rate, 40% conversion, scores above 2 optimised and below -2 needs work) is a composite
  we deliberately did not copy: our tiers are per card, with sample sizes shown. Not adopted.
- Their sample-size words for packages: under 10 decks anecdotal, 10-30 indicative, over 30 reliable; for conversion
  under 20 entries high variance, 20-50 moderately reliable, over 50 meaningful. We state our own counts and use
  confidence intervals; the words may appear as labels only with our thresholds.
- Decklist validation: they exclude lists that are not 100 cards or not legal. We already limit field statistics to
  complete 100-card lists (`is_complete`) and do not drop banned-card lists; legality is warned, never blocked.
- Data: TopDeck.gg since 1 June 2025 (their cut-off); combos from Commander Spellbook; nightly sync. Same sources as ours.

## Their numbers as sanity checks (not targets)

| Page | Their figure | Note |
|---|---|---|
| Sample package, Devoted Druid + Machine God's Effigy in Kinnan, 6 months | 6,231 games, 1,392 decks, inclusion 17.8%, win rate 21.6% (-0.12% vs 21.7% average), conv. 112 (-5 vs average) | Plan 5 package analysis on our Kinnan 180-day field should land close in decks and inclusion, since our deck count is within 2% of theirs. |
| Tayam deck page, all time | 1,564 decks, win rate 20.8%, conv. 102, 6,928 games, meta share 1.2% | Fixture check for a non-Kinnan, non-pair commander. |
| Thrasios/Tymna 10-card package, all time | 2,223 decks, inclusion 59.5%, win 20.3% (-0.14%), conv. 113 | Pair-aware field check. |
| Threat analysis, four commanders | Brain Freeze + Lotus Petal + Underworld Breach 99.8% played for Kraum/Tymna | A combo is "played" when the deck holds every card of it; checked against our counts. |

Their combo list is dominated by combos nearly every deck plays; ranking by play rate and showing each delta with its
interval is the only honest way to read it.
