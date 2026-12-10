# Plan 1 implementation deltas

The committed plan's code was amended during execution by review rulings and live data. This file is the authoritative record of those deltas; the plan text stays as originally approved.

## Deck model

- `CardEntry.tags` is `tuple[str, ...] | None`, default `()`. The Spellbook importer stores `tags=None` because the route cannot know them (a field an importer cannot supply is null, never defaulted).

## Text importer

- `parse_decklist` assigns each entry's `board` from the group it was imported under: main groups give `"main"`, a group containing `commander` gives `"commander"`, any other group gives the lower-cased group name. The plan's original code hard-coded `"main"`.

## Legality

- Matchers read real Scryfall Oracle text with reminder text: `^Partner\b(?! with)`, `^Friends forever\b`, `^Doctor's companion\b`, case-insensitive `^Choose a Background\b`; a Background is identified by `"Background" in type_line`.
- `allowed_copies` also handles `A deck can have up to <N> cards named …` (words and digits).
- The colour-identity check runs only when every commander is known.
- A commander is a legendary creature, a Background, or has `can be your commander` in Oracle text. Shorikai-style commanders still warn (their phrase is absent from Scryfall Oracle) — parked.
- Known limitation: Doctor's companion is modelled symmetrically (both cards carry the keyword), not as a Doctor + companion; real Doctor/companion decks would warn. Exotic, deferred.

## Card data

- `CardData.from_scryfall` reads double-faced cards: `oracle_text` from `card_faces` joined with `\n`, `mana_cost` from face 0, `image_uri` from face 0's images falling back to top-level images.
- Fixtures are saved real Scryfall responses under `tests/fixtures/scryfall/` (thrasios, wilson, folk-hero, seven-dwarves, boseiju, esika, shorikai); tests make no network calls.

## Link import

- `import_deck_url` raises `ImportFailed` for HTTP errors, `URLError` (offline/timeout), `OSError`/`http.client.HTTPException` (timeouts, incomplete reads), non-JSON, and a body missing `commanders`/`main`.

## TopDeck.gg (live data)

- The documented 180-day query does not complete. `POST /v2/tournaments`: `last=30` → 200 (1380 tournaments, 81 MB); `last=45` → 200 (2118, 112 MB); `last=60` → HTTP 500; `last=90` → client timeout. The API is available but the payload is large. The next plan must fetch with `start`/`end` windows (or the narrowest documented columns) into local snapshots, with response-size and time limits.

## Quality gates

- All three ran: complexity worst 8 (functions split), duplication clean, mutation 34/34 killed on `legality.py`.
