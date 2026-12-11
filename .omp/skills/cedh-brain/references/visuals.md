# Visuals in the chat

Use one form per idea. Numbers always come from a script's output; a chart never adds a number of its own.

- **A rating list drawn:** `scripts/chart.py ratings DECK [--since-days N | --all-time] [--min-players N]` prints
  the forest of shrunk win-rate differences (inline SVG) with its text table beneath; `--json` prints the chart data.
- **Composition against the field drawn:** `scripts/chart.py composition DECK`; the mana curve with the field's
  middle half: `scripts/chart.py curve DECK`. One picture per question, at most, and always the table beneath it.
- **A comparison of two decks:** a table with one row per statistic, columns for each deck and the difference, and the
  label in the row name or a separate column. Keep "n/a (reason)" as written.
- **A rating list:** a table of card, rating word, win-rate difference with its likely range, decks behind it.
- **A composition against the field:** a table of type, the deck's count, the field's middle half. A bar only when the
  owner asks for a picture.
- **A mana curve:** a table of mana value against the count, with the field's middle half beside it when the report
  prints it.

Mermaid or inline SVG can show the same table as a picture. Use one picture per question, at most, and always print the
table beneath it. The table is the source of truth.

Layout:

1. The answer in one sentence.
2. The table (or picture with its table).
3. The data line (`data.md`).

Keep the chat free of long code blocks: put a command in a code block only when the owner asks how to run it.
