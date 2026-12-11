# Worked examples

Numbers below are placeholders in angle brackets. Every real answer takes them from the script output.

## A solo commander: "How is my Kinnan list doing, and is Sol Ring worth it?"

Commander: `Kinnan, Bonder Prodigy` (one name, no partner). Deck: the owner's text file or link.

1. The deck's own numbers, exact first:

   ```
   .venv/bin/python scripts/deck_report.py --json <deck>
   ```

   Quote the Mana and Composition sections (exact) and the Combos section (exact). Quote the Legality warnings if any.

2. The deck against its commander's field, with the window named:

   ```
   .venv/bin/python scripts/deck_ratings.py <deck> --since-days 180
   ```

   Quote the Field line (`decks: <N> (exact)`, `players: <N>`) first. Then the card ratings for the cards the question
   is about, each with its rating word, its win-rate difference, its likely range, and the decks behind it. Any figure
   from a field under the weak-field threshold carries that warning.

3. The package question, "Is Sol Ring worth it in Kinnan?":

   ```
   .venv/bin/python scripts/package_analysis.py --commander "Kinnan, Bonder Prodigy" --include "Sol Ring" --since-days 180
   ```

   Quote the Package count (counted) and Matching versus the rest (estimate): "decks with Sol Ring: <N>; win rate
   <x>% against <y>% without (likely range <lo> to <hi>); associated with, not caused by."

4. The answer:

   > Sol Ring appears in <N> of <M> decks of Kinnan in the window (counted). Those decks win <x>% of games against
   > <y>% for the rest; the likely range is <lo> to <hi> points, which <does / does not> clear zero (estimate). The
   > association is observed, not proven. This is an opinion about the list: <builder's reasoning, labelled Opinion>.
   >
   > Data: TopDeck.gg snapshot <first> to <last>, <T> tournaments; field window last 180 days, filters none; card data
   > <date>; deck <fingerprint or version>.

Use the builder agent only if the owner asks what to change (`agents.md`).

## A partner pair: "Thrasios, Triton Hero / Tymna the Weaver: what do the pod's Kinnan players do, and how does my list compare?"

Commander names: `Thrasios, Triton Hero` and `Tymna the Weaver`, passed as one partner pair with `/`.

1. The pair's package, from the pair's field:

   ```
   .venv/bin/python scripts/package_analysis.py --commander "Thrasios, Triton Hero / Tymna the Weaver" --include "Sol Ring" --json
   ```

2. The pod: two commanders in one threat report (give `--commander` twice; each is read in its own field over the
   same window):

   ```
   .venv/bin/python scripts/threat_analysis.py --commander "Thrasios, Triton Hero / Tymna the Weaver" --commander "Kinnan, Bonder Prodigy" --since-days 180
   ```

   Quote each commander's combos and play rates, and the shared combos (counted). A commander with no field data says
   so; say so too.

3. The owner's list against a top-cut list of the same pair: `deck_compare.py` (both decks, one commander set):

   ```
   .venv/bin/python scripts/deck_compare.py <owner's deck> <top-cut deck> --since-days 180 --json
   ```

   Quote Cards (exact), Combos (exact: in both, in one), and Field ratings (estimate) for the cards that differ.

4. Rules for a pair: a partner pair is a set of two commanders. Each commander's combos and each card's rulings are
   checked separately; a card that interacts with one commander only is answered for that commander.

## A rules question: "Does Kinnan's ability copy the tapped permanent's restrictions?"

```
.venv/bin/python scripts/card_rules.py "Kinnan, Bonder Prodigy" --rule 605.1 --json
```

Quote the Oracle text and the rulings that answer it, each with its date ("date not saved" when the saved copy has none),
and the rule text with the copy's effective date. Label the answer a rules answer. If a ruling is missing, say so; do
not infer one.
