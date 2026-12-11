# Agents: judge, builder, and pending suggestions

Two agents answer the questions that need judgment. The skill routes to them; it does not answer those questions itself.
Both live in `.omp/agents/` (`judge.md`, `builder.md`); each file says which files it may read and which tools it has.

## When to route

| The owner asks | Route to | Why |
|---|---|---|
| What does a card or an interaction do under the rules? Is a line legal? What does a ruling say? | `judge` | Rules answers are checked against the Oracle text, Scryfall rulings and the saved Comprehensive Rules. |
| Should this deck change? Why is this card in? What would I swap? Write the primer's narrative. | `builder` | Deck-building opinions use the statistics and are labelled as opinions. |
| Summarise the numbers | not an agent | The skill answers from the scripts. |

## Boundaries

- **Labels differ.** A rules answer is labelled "Rules answer" and quotes its source with a date. A deck-building answer
  is labelled "Opinion" and cites the statistics it used.
- **Nothing overrides a warning or a computed result.** An agent's opinion never overrides a legality warning, a banned
  card, or a combo computed from source data.
- **No deck changes.** No agent edits a deck. The builder proposes; the owner applies or dismisses. Agents do not run
  `topdeck_fetch.py`, do not refresh card data, and do not start the page.
- **Only the files the question needs.** Pass the agent the script output it needs, not the whole data folder.

## Pending suggestions

1. The builder proposes a swap in chat with its reason, and records it with
   `scripts/suggest.py add DECK_ID --out CARD --in CARD --reason TEXT --author builder`
   (`list DECK_ID [--status pending]` and `show DECK_ID SUGGESTION_ID` to read the list).
2. The suggestion appears in the pending list of the deck on the page.
3. The owner applies or dismisses it on the page. Applying saves a new version of the owner's deck, with the
   suggestion's id in its note.
4. A suggestion whose card is no longer in the deck is marked stale with the reason, and nothing changes.

Creating a suggestion changes nothing about the deck. The builder cannot apply or dismiss one.

## The primer's narrative

- `scripts/primer.py DECK` prints the mock primer: calculated sections (regenerated on every run) and narrative sections.
- The builder writes a narrative section only when the owner asks for a rewrite, with
  `scripts/primer.py DECK --narrative PATH --set-section TITLE --text-file -`, stamped with the deck fingerprint.
- An edit to the deck never triggers a rewrite. A narrative written for an older deck is printed as STALE, with the text
  it had, until the owner asks for it to be written again.
