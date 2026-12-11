# Labels: how to read every number

Every section the scripts print has a label in brackets, and every line that carries a number ends in its basis and
sample size. Quote the label with the number.

| Label | Meaning | Examples |
|---|---|---|
| **exact** | Computed directly from a list or a record: nothing is modelled. | mana curve, colored pips, land sources, card types, legality warnings, combo lists, the field's deck count |
| **counted** | Counted from records, with the condition that counts it shown in the line. | counterspells and removal, interaction without mana, composition against the field, the package count, shared combos |
| **estimate** | Modelled from the records, with the reasons and confidence printed. | card ratings, insights, associations, combo speed, play style, "matching versus the rest", elsewhere |

Two more markers:
- `n/a (reason)` means the number cannot be computed, and the reason is printed after it (for example
  `n/a (no commander in the deck list)` or `n/a (no saved copy of the Comprehensive Rules at ...)`). Quote it as written.
  Never turn an unknown into 0, a blank or "none".
- A number with `(N decks, exact)` or `(N players ...)` gives its sample size. Report the sample size with the number.

## Sample sizes and small samples

- The field's deck count and player count are printed with the field. A rating is withheld ("Not enough data" or
  "no ratings: field too small") when the field is below the printed minimum.
- A field under the weak-field threshold gets a warning on the rating and association figures ("rating and association
  figures are weak below N decks"). Repeat the warning when you give those figures.
- A card rating needs enough decks with the card and without it; the report prints the decks behind each number. A
  Strong or Sub-optimal rating also needs a likely range that clears zero. Quote the range.
- Associations need a minimum number of decks and players, and a clustered interval counts a player's decks together.
  Quote the decks and players printed with each association.
- With a small sample, say so in the answer even when the script does not: "only N decks run this card".

## Likely ranges and differences

- A difference is "win rate with the card minus win rate without", in percentage points, unless the line says otherwise.
- A likely range is an interval around the estimate. "Likely range includes 0" means the data does not separate the two
  groups. Do not describe such a difference as a gain or a loss.
- Shrinkage: a difference for a card run in few decks is pulled toward the commander's average. Say "shrunk toward the
  average" when quoting a shrunk figure.

## Wording rules

- **"Associated with", never "causes".** A card or package that goes with a better result is "associated with" it. The
  reports say observation, not proof; say the same.
- **Ratings are observations** about tournament decks, not about what the card does in the owner's deck.
- **Legality is warned, never blocked.** Quote the warning ("Legality [exact]: warnings: N") and continue.
- **Combo results are computed from source data** (Commander Spellbook). An agent's opinion never overrides them.
- **Play style and combo speed are estimates** with stated reasons: quote the reasons the report prints.

## When a label or number looks wrong

If a printed number contradicts another printed number (for example, a count that does not add up), report the two
figures with their labels and say which one you could not reproduce. Do not silently correct it. Re-run the script
with `--json` to confirm the figure before reporting it.
