from cedh_brain.importers.text import parse_decklist


def test_reads_quantity_and_name():
    deck = parse_decklist("1 Sol Ring\n2x Island\n")
    assert deck.quantities() == {"Sol Ring": 1, "Island": 2}
    assert deck.importer == "text"
    assert [card.board for card in deck.cards] == ["main", "main"]


def test_a_line_without_a_quantity_counts_as_one():
    deck = parse_decklist("Forest\n")
    assert deck.quantities() == {"Forest": 1}


def test_commander_group_holds_the_commander():
    deck = parse_decklist("//Commander\n1 Kinnan, Bonder Prodigy\n//Mainboard\n1 Forest\n")
    assert [card.name for card in deck.commanders] == ["Kinnan, Bonder Prodigy"]
    assert deck.commanders[0].board == "commander"
    assert [card.name for card in deck.cards] == ["Forest"]


def test_other_groups_are_kept_as_extra_boards():
    deck = parse_decklist("1 Forest\n//Considering\n1 Carpet of Flowers\n")
    assert [card.name for card in deck.cards] == ["Forest"]
    assert list(deck.extra_boards) == ["considering"]
    assert [card.name for card in deck.extra_boards["considering"]] == ["Carpet of Flowers"]
    assert deck.extra_boards["considering"][0].board == "considering"


def test_set_and_collector_number_are_kept():
    deck = parse_decklist("1 Tropical Island (REM) 390\n")
    assert deck.cards[0].set_code == "REM"
    assert deck.cards[0].printing == "390"


def test_tags_are_kept():
    deck = parse_decklist("1 Sol Ring [ramp, staple]\n")
    assert deck.cards[0].tags == ("ramp", "staple")


def test_blank_and_comment_lines_are_skipped():
    deck = parse_decklist("\n# a note\n1 Forest\n")
    assert deck.quantities() == {"Forest": 1}


def test_source_url_is_recorded():
    deck = parse_decklist("1 Forest\n", source_url="https://example.test/decks/1")
    assert deck.source_url == "https://example.test/decks/1"
