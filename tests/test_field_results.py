import dataclasses

from cedh_brain.field.results import BEST_RESULTS_LIMIT, best_results
from tests.helpers_field import entry, field_of


def cut_entry(i, *, wins=3, size=16, name="Event", cut=True, cards=frozenset({"A"}), record=True):
    base = entry(i, cards, wins, 5, cut=cut, player=f"p{i}", record=record)
    return dataclasses.replace(base, tournament_size=size, tournament_name=name, player_name=f"Player {i}")


def test_only_matching_decks_that_made_a_known_cut_are_results():
    field = field_of(
        [
            cut_entry(0, cut=True),
            cut_entry(1, cut=False),
            cut_entry(2, cut=None),
            cut_entry(3, cut=True, cards=frozenset({"B"})),
        ]
    )
    results = best_results(field, include=["A"])
    assert [r.player_name for r in results] == ["Player 0"]


def test_results_are_ordered_by_size_then_wins_then_tournament_name():
    field = field_of(
        [
            cut_entry(0, size=16, wins=2, name="Beta"),
            cut_entry(1, size=32, wins=0, name="Zulu"),
            cut_entry(2, size=16, wins=3, name="Alpha"),
            cut_entry(3, size=16, wins=3, name="Beta"),
        ]
    )
    names = [(r.tournament_size, r.wins, r.tournament_name) for r in best_results(field, include=["A"])]
    assert names == [(32, 0, "Zulu"), (16, 3, "Alpha"), (16, 3, "Beta"), (16, 2, "Beta")]


def test_an_unknown_record_ranks_after_every_known_record_of_its_size():
    field = field_of([cut_entry(0, wins=0, record=True), cut_entry(1, record=False)])
    results = best_results(field, include=["A"])
    assert [r.player_name for r in results] == ["Player 0", "Player 1"]
    assert results[1].wins is None


def test_at_most_ten_results_are_listed():
    field = field_of([cut_entry(i) for i in range(BEST_RESULTS_LIMIT + 3)])
    assert len(best_results(field, include=["A"])) == BEST_RESULTS_LIMIT == 10


def test_each_result_carries_the_tournament_player_size_and_record():
    field = field_of([cut_entry(0, wins=2, size=40, name="Event X")])
    (result,) = best_results(field, include=["A"])
    assert (result.tournament_name, result.tournament_size, result.player_name) == ("Event X", 40, "Player 0")
    assert (result.wins, result.draws, result.losses) == (2, 0, 3)
    assert result.started_at is not None
