import json
from pathlib import Path

from cedh_brain.field.field import BASIC_LANDS, build_field
from cedh_brain.field.pool import field_combos, pool_cards
from cedh_brain.snapshot import Snapshot
from tests.helpers_field import KINNAN

SAMPLE = Path(__file__).parent / "fixtures" / "field" / "kinnan-sample.jsonl.gz"
PAIRS = Path(__file__).parent / "fixtures" / "field" / "pairs-sample.jsonl.gz"
COMBOS = Path(__file__).parent / "fixtures" / "spellbook" / "find-my-combos-kinnan-pool.json"


def sample_field():
    return build_field(Snapshot(SAMPLE), {KINNAN})


def test_pool_cards_are_the_cards_in_at_least_ten_decks_sorted_without_basics():
    field = sample_field()
    pool = pool_cards(field)
    counts = {}
    for entry in field.entries:
        for card in entry.cards:
            counts[card] = counts.get(card, 0) + 1
    assert pool == tuple(sorted(card for card, count in counts.items() if count >= 10))
    assert all(counts[card] >= 10 for card in pool)
    assert BASIC_LANDS.isdisjoint(pool) and KINNAN not in pool
    assert pool_cards(field, min_decks=100) == tuple(card for card in pool if counts[card] >= 100)
    assert len(pool_cards(field, min_decks=100)) < len(pool)


def test_field_combos_makes_one_request_then_uses_the_cache(tmp_path):
    field = sample_field()
    calls = []

    def fetch(url, headers, body=None):
        calls.append((url, body))
        assert "commanderspellbook" in url
        return COMBOS.read_bytes()

    report = field_combos(field, tmp_path, fetch)
    assert len(calls) == 1
    body = json.loads(calls[0][1])
    assert [item["card"] for item in body["commanders"]] == [KINNAN]
    assert len(body["main"]) == len(pool_cards(field))
    assert all(item["quantity"] == 1 for item in body["main"])
    assert len(report.included) == 158  # the saved trimmed pool response
    rest = field_combos(field, tmp_path, fetch)
    assert len(calls) == 1  # the second call is a cache read
    assert rest.included == report.included


def test_the_pool_deck_puts_the_commander_once(tmp_path):
    import json

    field = sample_field()
    calls = []

    def fetch(url, headers, body=None):
        calls.append(body)
        return COMBOS.read_bytes()

    field_combos(field, tmp_path, fetch)
    body = json.loads(calls[0])
    (commander,) = body["commanders"]
    assert commander["card"] == KINNAN and commander["quantity"] == 1


def test_a_pair_field_sends_both_commanders_to_the_combo_request(tmp_path):
    field = build_field(Snapshot(PAIRS), {"Thrasios, Triton Hero", "Tymna the Weaver"}, since_days=None)
    calls = []

    def fetch(url, headers, body=None):
        calls.append(body)
        return COMBOS.read_bytes()

    field_combos(field, tmp_path, fetch)
    body = json.loads(calls[0])
    assert [item["card"] for item in body["commanders"]] == ["Thrasios, Triton Hero", "Tymna the Weaver"]
    assert not {"Thrasios, Triton Hero", "Tymna the Weaver"} & {item["card"] for item in body["main"]}
