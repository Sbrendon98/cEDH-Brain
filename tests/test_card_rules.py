"""The card rules report: Oracle text, legality, rulings and rule text, each with the date of its saved data."""
from __future__ import annotations

import json
from pathlib import Path

from cedh_brain.cards.store import CardStore
from cedh_brain.rules.card_rules import card_rules_report
from tests.test_card_store import SavedResponses
from tests.test_card_rulings import KINNAN, RULINGS, RULINGS_URL

RULES_EXCERPT = Path(__file__).parent / "fixtures" / "rules" / "comprehensive-excerpt.txt"
NOT_FOUND = "https://api.scryfall.com/cards/named?exact=Not%20A%20Card"


def _store(tmp_path, responses):
    return CardStore(tmp_path / "cards", responses)


def _responses():
    return SavedResponses([("cards/named?exact=Kinnan", KINNAN), (NOT_FOUND, 404), (RULINGS_URL, RULINGS)])


def test_a_card_shows_its_oracle_text_legality_and_rulings_with_their_dates(tmp_path):
    report = card_rules_report(["Kinnan, Bonder Prodigy"], _store(tmp_path, _responses()), RULES_EXCERPT)
    card = report.cards[0]
    assert card.found
    assert card.type_line == "Legendary Creature — Human Druid"
    assert card.oracle_text.startswith("Whenever you tap a nonland permanent for mana")
    assert card.commander_legality == "legal"
    assert card.card_retrieved_at
    assert len(card.rulings) == 4
    assert card.rulings_reason is None


def test_an_unknown_name_is_reported_as_not_found_and_kept(tmp_path):
    report = card_rules_report(["Not A Card"], _store(tmp_path, _responses()), RULES_EXCERPT)
    assert [card.found for card in report.cards] == [False]
    assert report.cards[0].name == "Not A Card"
    assert report.cards[0].rulings is None
    assert "not found" in " ".join(report.sections()[0][2])


def test_a_rule_number_prints_its_text_with_the_copy_date(tmp_path):
    report = card_rules_report([], _store(tmp_path, _responses()), RULES_EXCERPT, rule_numbers=["704.5k", "704.5"])
    assert report.rules_effective == "November 6, 2026"
    assert [rule.number for rule in report.rules[0].lines] == ["704.5k"]
    assert [rule.number for rule in report.rules[1].lines][:2] == ["704.5", "704.5a"]


def test_a_rule_number_with_no_rule_is_n_a_not_an_error(tmp_path):
    report = card_rules_report([], _store(tmp_path, _responses()), RULES_EXCERPT, rule_numbers=["999.9"])
    assert report.rules[0].reason == "no rule with that number in the saved copy"


def test_a_missing_rules_copy_is_n_a_with_the_path(tmp_path):
    missing = tmp_path / "comprehensive-rules.txt"
    report = card_rules_report([], _store(tmp_path, _responses()), missing, rule_numbers=["704.5k"])
    assert report.rules_effective is None
    assert "no saved copy" in report.rules_reason
    assert str(missing) in report.rules_reason


def test_a_card_with_no_rulings_reports_an_empty_list(tmp_path):
    empty = {"object": "list", "has_more": False, "data": []}
    responses = SavedResponses([("cards/named?exact=Kinnan", KINNAN), (RULINGS_URL, empty)])
    report = card_rules_report(["Kinnan, Bonder Prodigy"], _store(tmp_path, responses), RULES_EXCERPT)
    assert report.cards[0].rulings == ()


def test_a_failed_rulings_request_is_n_a_with_the_reason(tmp_path):
    responses = SavedResponses([("cards/named?exact=Kinnan", KINNAN), (RULINGS_URL, 500)])
    report = card_rules_report(["Kinnan, Bonder Prodigy"], _store(tmp_path, responses), RULES_EXCERPT)
    assert report.cards[0].rulings is None
    assert "failed" in report.cards[0].rulings_reason


def test_json_has_the_same_facts_as_the_sections(tmp_path):
    report = card_rules_report(["Kinnan, Bonder Prodigy"], _store(tmp_path, _responses()), RULES_EXCERPT, rule_numbers=["704.5k"])
    data = json.loads(json.dumps(report.to_dict()))
    assert data["cards"][0]["name"] == "Kinnan, Bonder Prodigy"
    assert data["cards"][0]["rulings"][0]["published_at"] is None
    assert data["rules_effective"] == "November 6, 2026"
    assert data["rules"][0]["lines"][0]["number"] == "704.5k"
    titles = [title for title, _, _ in report.sections()]
    assert titles == ["Kinnan, Bonder Prodigy", "Comprehensive Rules"]


def test_the_rendered_card_shows_its_mana_cost_type_and_oracle_lines(tmp_path):
    report = card_rules_report(["Kinnan, Bonder Prodigy"], _store(tmp_path, _responses()), RULES_EXCERPT)
    text = "\n".join(report.sections()[0][2])
    assert "Mana cost {G}{U}; type Legendary Creature — Human Druid" in text
    assert "  Whenever you tap a nonland permanent for mana" in text


def test_two_reports_read_the_saved_rulings_without_asking_again(tmp_path):
    store = _store(tmp_path, _responses())
    card_rules_report(["Kinnan, Bonder Prodigy"], store, RULES_EXCERPT)
    card_rules_report(["Kinnan, Bonder Prodigy"], store, RULES_EXCERPT)
    fetch = store.fetch
    assert len(fetch.calls) == 2  # the card once, its rulings once
