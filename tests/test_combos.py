"""Combos from Commander Spellbook: parsing, one cached request, and a comparison."""
import json
import urllib.error
from pathlib import Path

import pytest

from cedh_brain import combos
from cedh_brain.combos import (
    CREDIT,
    ComboComparison,
    ComboReport,
    compare_combos,
    find_combos,
    parse_combos,
)
from cedh_brain.deck import CardEntry, Deck
from cedh_brain.importers.spellbook import ImportFailed

FIXTURE = Path(__file__).parent / "fixtures" / "spellbook" / "find-my-combos-kinnan.json"
RETRIEVED = "2026-12-09T12:00:00+00:00"


def saved_payload():
    return json.loads(FIXTURE.read_text())


def report():
    return parse_combos(saved_payload(), RETRIEVED)


def combo_named(combo_id):
    return next(combo for combo in report().included if combo.id == combo_id)


def kinnan_deck(cards=None):
    return Deck(
        commanders=(CardEntry("Kinnan, Bonder Prodigy", 1, "commander", tags=None),),
        cards=cards
        if cards is not None
        else (
            CardEntry("Basalt Monolith", 1, "main", tags=None),
            CardEntry("Forest", 2, "main", tags=None),
            CardEntry("Basalt Monolith", 1, "main", tags=None),
        ),
    )


class RecordingFetch:
    def __init__(self, payload=None, status=200):
        self.payload = saved_payload() if payload is None else payload
        self.status = status
        self.calls = []

    def __call__(self, url, headers, body=None):
        self.calls.append({"url": url, "headers": headers, "body": json.loads(body)})
        if self.status != 200:
            raise urllib.error.HTTPError(url, self.status, "refused", None, None)
        return json.dumps(self.payload).encode()


def test_the_saved_response_holds_fifteen_included_combos():
    parsed = report()
    assert len(parsed.included) == 15
    assert parsed.retrieved_at == RETRIEVED
    assert parsed.source == "Commander Spellbook"
    assert {combo.status for combo in parsed.included} == {"OK"}
    assert CREDIT == "Combos from Commander Spellbook"


def test_the_first_combo_carries_every_saved_field():
    first = report().included[0]
    assert first.id == "129-4131"
    assert first.cards == ("Kinnan, Bonder Prodigy", "Basalt Monolith")
    assert first.produces == ("Infinite colorless mana",)
    assert first.bracket_tag == "R"
    assert first.popularity == 47424
    assert first.steps.startswith("Activate Basalt Monolith's first ability")
    assert first.identity == "GU"
    assert first.mana_value_needed == 0
    # The saved response holds an empty string for the mana needed, which is not zero.
    assert first.mana_needed is None
    assert first.templates == ()
    assert first.prerequisites == ""


def test_a_three_card_combo_lists_its_cards_in_the_order_of_uses():
    combo = combo_named("129-1247-6006")
    assert combo.cards == ("Kinnan, Bonder Prodigy", "Pili-Pala", "Enduring Vitality")


def test_templates_and_prerequisites_keep_the_saved_text():
    combo = combo_named("129-4222--140")
    assert combo.templates == ("Mana Dork or Mana Dork Creator",)
    assert combo.prerequisites == "Freed from the Real is attached to the mana dork.\nThe mana dork doesn't have summoning sickness."
    assert combo.mana_needed is None


def test_almost_included_holds_the_three_saved_variants():
    assert [combo.id for combo in report().almost_included] == ["513-5034--46", "513-2364--47", "513-3682"]


def test_easy_and_notable_prerequisites_are_joined_by_a_line_break():
    variant = {
        "id": "1-2",
        "status": "OK",
        "identity": "GU",
        "easyPrerequisites": "Both creatures are on the battlefield.",
        "notablePrerequisites": "Neither has summoning sickness.",
        "manaNeeded": None,
        "manaValueNeeded": "",
        "uses": [{"card": {"name": "Kinnan, Bonder Prodigy"}, "quantity": 1}],
        "requires": [],
        "produces": [{"feature": {"name": "Infinite mana"}}],
    }
    combo = parse_combos({"results": {"included": [variant]}}, RETRIEVED).included[0]
    assert combo.prerequisites == "Both creatures are on the battlefield.\nNeither has summoning sickness."
    assert combo.mana_needed is None
    assert combo.mana_value_needed is None
    assert combo.bracket_tag is None
    assert combo.popularity is None
    assert combo.steps == ""


def test_a_payload_without_results_is_refused():
    with pytest.raises(ValueError, match="unexpected Commander Spellbook response"):
        parse_combos({"count": 3}, RETRIEVED)


def test_results_without_included_is_an_empty_report():
    parsed = parse_combos({"results": {}}, RETRIEVED)
    assert parsed.included == ()
    assert parsed.almost_included == ()


def test_find_combos_posts_once_and_then_reads_the_cache(tmp_path):
    fetch = RecordingFetch()
    first = find_combos(kinnan_deck(), tmp_path, fetch)
    assert len(fetch.calls) == 1
    assert len(first.included) == 15
    assert first.retrieved_at

    second = find_combos(kinnan_deck(), tmp_path, RecordingFetch(status=500))
    assert len(fetch.calls) == 1
    assert [combo.id for combo in second.included] == [combo.id for combo in first.included]


def test_refresh_asks_again(tmp_path):
    fetch = RecordingFetch()
    find_combos(kinnan_deck(), tmp_path, fetch)
    find_combos(kinnan_deck(), tmp_path, fetch, refresh=True)
    assert len(fetch.calls) == 2


def test_the_cache_key_ignores_the_order_of_the_card_list(tmp_path):
    fetch = RecordingFetch()
    find_combos(kinnan_deck(), tmp_path, fetch)
    shuffled = kinnan_deck(cards=tuple(reversed(kinnan_deck().cards)))
    find_combos(shuffled, tmp_path, RecordingFetch(status=500))
    assert len(fetch.calls) == 1


def test_the_cache_key_separates_commander_designations(tmp_path):
    fetch = RecordingFetch()
    kinnan_commands = Deck(
        commanders=(CardEntry("Kinnan, Bonder Prodigy", 1, "commander", tags=None),),
        cards=(CardEntry("Basalt Monolith", 1, "main", tags=None),),
    )
    basalt_commands = Deck(
        commanders=(CardEntry("Basalt Monolith", 1, "commander", tags=None),),
        cards=(CardEntry("Kinnan, Bonder Prodigy", 1, "main", tags=None),),
    )
    find_combos(kinnan_commands, tmp_path, fetch)
    find_combos(basalt_commands, tmp_path, fetch)
    assert len(fetch.calls) == 2


def test_the_cache_key_keeps_the_commander_order(tmp_path):
    fetch = RecordingFetch()
    first = Deck(
        commanders=(CardEntry("Thrasios, Triton Hero", 1, "commander"), CardEntry("Tymna the Weaver", 1, "commander")),
        cards=(),
    )
    second = Deck(
        commanders=tuple(reversed(first.commanders)),
        cards=(),
    )
    find_combos(first, tmp_path, fetch)
    find_combos(second, tmp_path, fetch)
    assert len(fetch.calls) == 2


def test_the_cache_key_separates_quantities(tmp_path):
    fetch = RecordingFetch()
    find_combos(kinnan_deck(cards=(CardEntry("Forest", 1, "main", tags=None),)), tmp_path, fetch)
    find_combos(kinnan_deck(cards=(CardEntry("Forest", 2, "main", tags=None),)), tmp_path, fetch)
    assert len(fetch.calls) == 2


def test_the_post_lists_each_card_once_with_its_summed_quantity(tmp_path):
    fetch = RecordingFetch()
    find_combos(kinnan_deck(), tmp_path, fetch)
    call = fetch.calls[0]
    assert call["url"] == "https://backend.commanderspellbook.com/find-my-combos"
    assert call["headers"]["User-Agent"].startswith("cedh-brain/")
    assert call["headers"]["Accept"] == "application/json"
    assert call["headers"]["Content-Type"] == "application/json"
    assert call["body"] == {
        "commanders": [{"card": "Kinnan, Bonder Prodigy", "quantity": 1}],
        "main": [{"card": "Basalt Monolith", "quantity": 2}, {"card": "Forest", "quantity": 2}],
    }


def test_a_refused_request_names_the_status(tmp_path):
    with pytest.raises(ImportFailed, match="404"):
        find_combos(kinnan_deck(), tmp_path, RecordingFetch(status=404))


class RateLimitedFetch:
    def __init__(self, retry_after="3"):
        self.retry_after = retry_after
        self.calls = 0

    def __call__(self, url, headers, body=None):
        self.calls += 1
        if self.calls == 1:
            raise urllib.error.HTTPError(url, 429, "slow down", {"Retry-After": self.retry_after}, None)
        return json.dumps(saved_payload()).encode()


def test_a_rate_limited_request_waits_and_is_retried_once(tmp_path, monkeypatch):
    waited = []
    monkeypatch.setattr(combos, "wait", waited.append)
    fetch = RateLimitedFetch(retry_after="3")
    parsed = find_combos(kinnan_deck(), tmp_path, fetch)
    assert fetch.calls == 2
    assert waited == [3.0]
    assert len(parsed.included) == 15


def test_a_rate_limit_without_retry_after_waits_the_short_fallback(tmp_path, monkeypatch):
    waited = []
    monkeypatch.setattr(combos, "wait", waited.append)
    fetch = RateLimitedFetch(retry_after="Wed, 21 Oct 2015 07:28:00 GMT")
    find_combos(kinnan_deck(), tmp_path, fetch)
    assert waited == [1.0]


def test_a_second_rate_limit_is_an_error(tmp_path, monkeypatch):
    monkeypatch.setattr(combos, "wait", lambda seconds: None)

    def never(url, headers, body=None):
        raise urllib.error.HTTPError(url, 429, "slow down", {"Retry-After": "1"}, None)

    with pytest.raises(ImportFailed, match="429"):
        find_combos(kinnan_deck(), tmp_path, never)


def test_a_cache_directory_that_cannot_be_written_still_returns_the_report(tmp_path):
    blocker = tmp_path / "blocker"
    blocker.write_text("not a directory")
    parsed = find_combos(kinnan_deck(), blocker / "combos", RecordingFetch())
    assert len(parsed.included) == 15


def test_a_corrupt_cache_file_is_treated_as_a_miss_and_replaced(tmp_path):
    path = combos._cache_path(tmp_path, kinnan_deck())
    path.write_text("{not json")
    fetch = RecordingFetch()
    parsed = find_combos(kinnan_deck(), tmp_path, fetch)
    assert len(fetch.calls) == 1
    assert len(parsed.included) == 15
    assert "payload" in json.loads(path.read_text())


def test_a_truncated_cache_file_is_treated_as_a_miss_and_replaced(tmp_path):
    path = combos._cache_path(tmp_path, kinnan_deck())
    path.write_text('{"retrieved_at": "x", "payload": {"res')
    fetch = RecordingFetch()
    assert len(find_combos(kinnan_deck(), tmp_path, fetch).included) == 15
    assert len(fetch.calls) == 1


@pytest.mark.parametrize(("retry_after", "expected"), [("inf", 1.0), ("nan", 1.0), ("-5", 1.0), ("100000", 300.0)])
def test_an_unusable_or_huge_retry_after_is_bounded(tmp_path, monkeypatch, retry_after, expected):
    waited = []
    monkeypatch.setattr(combos, "wait", waited.append)
    parsed = find_combos(kinnan_deck(), tmp_path, RateLimitedFetch(retry_after=retry_after))
    assert waited == [expected]
    assert len(parsed.included) == 15


def test_compare_combos_splits_the_ids_and_keeps_every_combo():
    first = report()
    extra = first.almost_included[0]
    second = ComboReport(
        included=(first.included[0], first.included[2], extra),
        almost_included=(),
        retrieved_at="2026-12-10T12:00:00+00:00",
    )
    comparison = compare_combos(first, second)
    assert isinstance(comparison, ComboComparison)
    assert comparison.both == ("129-4131", "129-4222--140")
    assert comparison.only_second == (extra.id,)
    assert comparison.only_first == tuple(combo.id for combo in first.included if combo.id not in comparison.both)
    assert len(comparison.by_id) == 16
    assert comparison.by_id["129-4131"] is first.included[0]
    assert comparison.by_id[extra.id] is extra


def test_an_unexpected_response_is_its_own_kind_of_value_error():
    from cedh_brain.combos import UnexpectedComboResponse

    assert issubclass(UnexpectedComboResponse, ValueError)
    with pytest.raises(UnexpectedComboResponse):
        parse_combos({"count": 3}, RETRIEVED)


def test_a_response_that_is_not_an_object_is_an_unexpected_response(tmp_path):
    from cedh_brain.combos import UnexpectedComboResponse

    deck = Deck(commanders=(CardEntry("Kinnan, Bonder Prodigy", 1, "commander", tags=None),), cards=())
    with pytest.raises(UnexpectedComboResponse, match="unexpected Commander Spellbook response"):
        find_combos(deck, tmp_path, lambda url, headers, body=None: b"[1]")


def test_numbers_that_are_not_finite_are_left_out_not_a_crash():
    payload = json.loads('{"results": {"included": [{"id": "1", "popularity": 1e999, "manaValueNeeded": NaN}]}}')
    combo = parse_combos(payload, RETRIEVED).included[0]
    assert combo.popularity is None
    assert combo.mana_value_needed is None
