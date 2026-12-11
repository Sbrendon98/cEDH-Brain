import json
from pathlib import Path

import pytest

from cedh_brain.snapshot import (
    Skipped,
    Snapshot,
    Standing,
    Tournament,
    from_records,
    front_face,
    is_complete,
    normalise,
    to_records,
)

FIXTURES = Path(__file__).parent / "fixtures" / "topdeck"


def load(name):
    return json.loads((FIXTURES / name).read_text())


def kinnan_entry(wins=2, draws=1, losses=1):
    return Standing("Ana", "p1", wins, draws, losses, ("Kinnan, Bonder Prodigy",), (("Forest", "0c", 99),))


def test_normalise_reads_a_real_standings_response():
    by_tid = {t.tid: t for t in normalise(load("standings-sample.json"), now=1_800_000_000)}
    kinnan = by_tid["cdh-hobby-quest-5"]
    assert kinnan.top_cut == 4
    assert kinnan.standings[0].commanders == ("Kinnan, Bonder Prodigy",)
    assert kinnan.standings[0].cards[0][1]
    assert is_complete(kinnan.standings[0]) is False  # the saved sample keeps only the first 12 cards of each deck


def test_a_tournament_dated_after_now_is_left_out():
    raw = load("standings-sample.json")
    raw[0]["startDate"] = 1_900_000_000
    tids = {t.tid for t in normalise(raw, now=1_800_000_000)}
    assert raw[0]["TID"] not in tids
    assert len(tids) == len(raw) - 1


def test_cut_players_come_from_the_top_rounds():
    tournaments = normalise(load("standings-sample.json"), load("rounds-sample.json"), now=1_800_000_000)
    kinnan = next(t for t in tournaments if t.tid == "cdh-hobby-quest-5")
    in_cut = [s for s in kinnan.standings if s.player_id in kinnan.cut_player_ids]
    assert 0 < len(in_cut) <= kinnan.top_cut


def test_an_entry_with_no_submitted_deck_keeps_none_cards():
    raw = load("standings-sample.json")
    raw[0]["standings"][0].pop("deckObj")
    first = normalise(raw, now=1_800_000_000)[0].standings[0]
    assert first.cards is None
    assert is_complete(first) is False


def test_is_complete_needs_a_commander_and_100_cards():
    short = Standing("Bo", "p2", 0, 0, 0, ("Kinnan, Bonder Prodigy",), (("Forest", "0c", 98),))
    assert is_complete(kinnan_entry()) is True
    assert is_complete(short) is False


def test_merge_is_idempotent_by_tournament_id(tmp_path):
    path = tmp_path / "snapshot.jsonl.gz"
    snapshot = Snapshot(path)
    one = [Tournament("t1", "Weekly", 1_700_000_000, 0, (kinnan_entry(),), frozenset())]
    assert snapshot.merge(one) == 1
    assert snapshot.merge(one) == 0
    assert snapshot.merge(one + one) == 0
    snapshot.save()
    reloaded = Snapshot(path).tournaments()
    assert [t.tid for t in reloaded] == ["t1"]
    assert len(reloaded[0].standings) == 1


def test_records_round_trip(tmp_path):
    path = tmp_path / "s.jsonl.gz"
    cut = Tournament("t2", "Cup", 1_700_000_000, 4, (kinnan_entry(4, 0, 1),), frozenset({"p1"}))
    snapshot = Snapshot(path)
    snapshot.merge([cut])
    snapshot.save()
    assert Snapshot(path).tournaments()[0] == cut
    assert snapshot.span() == (1_700_000_000, 1_700_000_000)


def test_an_empty_snapshot_has_no_span(tmp_path):
    assert Snapshot(tmp_path / "none.jsonl.gz").span() is None
    assert to_records([]) == []
    assert from_records([]) == []


def test_commander_names_keep_the_front_face():
    assert front_face("Etali, Primal Conqueror // Etali, Primal Sickness") == "Etali, Primal Conqueror"
    assert front_face("Kinnan, Bonder Prodigy") == "Kinnan, Bonder Prodigy"


def test_normalise_keeps_the_front_face_of_a_double_faced_commander():
    raw = load("standings-sample.json")
    raw[0]["standings"][0]["deckObj"]["Commanders"] = {"Ral, Monsoon Mage // Ral, Leyline Prodigy": {"id": "x", "count": 1}}
    assert normalise(raw, now=1_800_000_000)[0].standings[0].commanders == ("Ral, Monsoon Mage",)


def test_only_top_rounds_contribute_cut_players():
    raw = [{"TID": "t1", "topCut": 4, "standings": []}]
    rounds = [
        {
            "TID": "t1",
            "rounds": [
                {"round": 1, "tables": [{"players": [{"id": "a"}, {"id": "b"}, {"id": "c"}, {"id": "d"}]}]},
                {"round": "Top 4", "tables": [{"players": [{"id": "e"}, {"id": "f"}]}]},
            ],
        }
    ]
    assert normalise(raw, rounds, now=1_800_000_000)[0].cut_player_ids == frozenset({"e", "f"})


def test_a_record_without_cut_known_loads_as_known():
    record = {"tid": "t1", "name": "Weekly", "started_at": 1_700_000_000, "top_cut": 0, "cut": [], "standings": []}
    assert from_records([record])[0].cut_known is True


def test_cut_known_false_round_trips(tmp_path):
    path = tmp_path / "s.jsonl.gz"
    unknown = Tournament("t1", "Cup", 1_700_000_000, 4, (kinnan_entry(),), frozenset(), cut_known=False)
    snapshot = Snapshot(path)
    snapshot.merge([unknown])
    snapshot.save()
    assert Snapshot(path).tournaments()[0] == unknown


def test_a_partner_deck_of_two_commanders_and_98_cards_is_complete():
    partner = Standing("Ana", "p1", 0, 0, 0, ("Kinnan, Bonder Prodigy", "Tymna the Weaver"), (("Forest", "0c", 98),))
    assert is_complete(partner) is True


def synthetic_raw(top_cut=4):
    return [
        {
            "TID": "t1",
            "topCut": top_cut,
            "startDate": 1_700_000_000,
            "standings": [
                {
                    "id": "p1",
                    "name": "Ana",
                    "wins": 1,
                    "draws": 0,
                    "losses": 0,
                    "deckObj": {
                        "Commanders": {"Kinnan, Bonder Prodigy": {"id": "c1", "count": 1}},
                        "Mainboard": {"Forest": {"id": "f1", "count": 99}},
                    },
                }
            ],
        }
    ]


def test_a_declared_cut_with_only_swiss_rounds_is_unknown():
    rounds = [{"TID": "t1", "rounds": [{"round": 1, "tables": [{"players": [{"id": "p1"}]}]}]}]
    assert normalise(synthetic_raw(), rounds, now=1_800_000_000)[0].cut_known is False


def test_a_declared_cut_with_its_top_round_is_known():
    rounds = [{"TID": "t1", "rounds": [{"round": "Top 4", "tables": [{"players": [{"id": "p1"}]}]}]}]
    assert normalise(synthetic_raw(), rounds, now=1_800_000_000)[0].cut_known is True


def test_no_declared_cut_is_known_without_rounds():
    assert normalise(synthetic_raw(top_cut=0), now=1_800_000_000)[0].cut_known is True


def test_a_declared_cut_without_rounds_for_it_is_unknown():
    assert normalise(synthetic_raw(), now=1_800_000_000)[0].cut_known is False


def test_absent_tournament_fields_stay_unknown():
    raw = [{"TID": "t1", "standings": [{"id": "p1", "name": "Ana", "deckObj": {}}]}]
    tournament = normalise(raw, now=1_800_000_000)[0]
    assert tournament.top_cut is None
    assert tournament.started_at is None
    assert tournament.cut_known is False
    assert tournament.standings[0].wins is None
    assert tournament.standings[0].draws is None
    assert tournament.standings[0].losses is None


def test_span_ignores_unknown_start_dates(tmp_path):
    snapshot = Snapshot(tmp_path / "s.jsonl.gz")
    snapshot.merge(
        [
            Tournament("t1", "A", 1_700_000_000, None, (), frozenset(), cut_known=False),
            Tournament("t2", "B", None, None, (), frozenset(), cut_known=False),
        ]
    )
    assert snapshot.span() == (1_700_000_000, 1_700_000_000)
    assert [t.tid for t in snapshot.tournaments()] == ["t1", "t2"]


def test_unknown_records_round_trip(tmp_path):
    path = tmp_path / "s.jsonl.gz"
    unknown = Standing("a", "a", None, None, None, (), None)
    tournament = Tournament("t1", "Cup", None, None, (unknown,), frozenset(), cut_known=False)
    snapshot = Snapshot(path)
    snapshot.merge([tournament])
    snapshot.save()
    assert Snapshot(path).tournaments()[0] == tournament


def test_old_records_without_the_new_fields_still_load():
    tournament = from_records([{"tid": "t1", "name": "Weekly", "standings": []}])[0]
    assert tournament.top_cut is None
    assert tournament.started_at is None


def test_a_card_without_an_id_keeps_its_name():
    raw = [{"TID": "t1", "standings": [{"id": "p1", "deckObj": {"Mainboard": {"Forest": {"count": 99}}}}]}]
    assert normalise(raw)[0].standings[0].cards == (("Forest", None, 99),)


def test_a_card_without_a_name_or_count_is_skipped():
    raw = [
        {
            "TID": "t1",
            "standings": [
                {
                    "id": "p1",
                    "deckObj": {"Mainboard": {"": {"id": "x", "count": 1}, "Forest": {"id": "f"}, "Island": {"id": "i", "count": 1}}},
                }
            ],
        }
    ]
    skipped = Skipped()
    standing = normalise(raw, skipped=skipped)[0].standings[0]
    assert standing.cards == (("Island", "i", 1),)
    assert skipped.count == 2


def test_a_tournament_without_an_id_is_skipped():
    skipped = Skipped()
    assert normalise([{"standings": []}], skipped=skipped) == []
    assert skipped.count == 1


def test_loaded_decks_share_repeated_card_tuples(tmp_path):
    path = tmp_path / "s.jsonl.gz"
    decks = tuple(
        Standing(f"p{i}", f"p{i}", 1, 1, 1, ("Kinnan, Bonder Prodigy",), (("Forest", "0c", 99),)) for i in range(2)
    )
    snapshot = Snapshot(path)
    snapshot.merge([Tournament("t1", "Cup", 1_700_000_000, 0, decks, frozenset())])
    snapshot.save()
    first, second = Snapshot(path).tournaments()[0].standings
    assert first.cards == second.cards
    assert first.cards[0] is second.cards[0]


def test_saving_without_new_tournaments_does_not_rewrite_the_file(tmp_path, monkeypatch):
    import cedh_brain.snapshot as snapshot_module

    path = tmp_path / "s.jsonl.gz"
    tournament = Tournament("t1", "Cup", 1_700_000_000, 0, (kinnan_entry(),), frozenset())
    snapshot = Snapshot(path)
    snapshot.merge([tournament])
    snapshot.save()
    before = path.read_bytes()
    reloaded = Snapshot(path)
    assert reloaded.merge([tournament]) == 0

    def refuse(*args, **kwargs):
        raise AssertionError("save must not rewrite an unchanged snapshot")

    monkeypatch.setattr(snapshot_module.gzip, "open", refuse)
    reloaded.save()
    assert path.read_bytes() == before


def test_a_cut_whose_players_match_no_standing_is_unknown_not_a_miss():
    raw = synthetic_raw()
    raw[0]["standings"][0].pop("id")
    rounds = [{"TID": "t1", "rounds": [{"round": "Top 4", "tables": [{"players": [{"id": "p1"}]}]}]}]
    assert normalise(raw, rounds, now=1_800_000_000)[0].cut_known is False


def test_since_keeps_tournaments_from_that_time_onwards_and_leaves_the_original_alone(tmp_path):
    snapshot = Snapshot(tmp_path / "s.jsonl.gz")
    snapshot.merge(
        [
            Tournament("old", "Old", 100, 0, (), frozenset()),
            Tournament("edge", "Edge", 200, 0, (), frozenset()),
            Tournament("new", "New", 300, 0, (), frozenset()),
            Tournament("undated", "Undated", None, 0, (), frozenset()),
        ]
    )
    window = snapshot.since(200)
    assert [t.tid for t in window.tournaments()] == ["edge", "new"]
    assert window.span() == (200, 300)
    assert len(snapshot.tournaments()) == 4


def test_min_players_keeps_tournaments_whose_standings_reach_that_size_and_leaves_the_original_alone(tmp_path):
    def event(tid, size):
        return Tournament(tid, tid, 100, 0, tuple(kinnan_entry() for _ in range(size)), frozenset())

    snapshot = Snapshot(tmp_path / "s.jsonl.gz")
    snapshot.merge([event("three", 3), event("four", 4), event("five", 5)])
    assert {t.tid for t in snapshot.min_players(4).tournaments()} == {"four", "five"}
    assert {t.tid for t in snapshot.min_players(1).tournaments()} == {"three", "four", "five"}
    assert snapshot.min_players(6).tournaments() == []
    assert len(snapshot.tournaments()) == 3


@pytest.mark.parametrize("count", [0, -1, True, "5", None, 2.0])
def test_a_card_whose_count_is_not_a_positive_integer_is_skipped_and_counted(count):
    raw = synthetic_raw()
    raw[0]["standings"][0]["deckObj"]["Mainboard"] = {"Forest": {"id": "f1", "count": 98}, "Sol Ring": {"id": "s", "count": count}}
    skipped = Skipped()
    (standing,) = normalise(raw, now=1_800_000_000, skipped=skipped)[0].standings
    assert skipped.count == 1
    assert [name for name, _, _ in standing.cards] == ["Forest"]


def test_a_tournament_without_a_name_has_an_empty_name():
    raw = synthetic_raw()
    assert normalise(raw, now=1_800_000_000)[0].name == ""
    raw[0]["tournamentName"] = "Cup"
    assert normalise(raw, now=1_800_000_000)[0].name == "Cup"


def test_an_undeclared_cut_is_unknown_even_when_a_top_round_lists_a_player():
    raw = synthetic_raw(top_cut=None)
    rounds = [{"TID": "t1", "rounds": [{"round": "Top 4", "tables": [{"players": [{"id": "p1"}]}]}]}]
    assert normalise(raw, rounds, now=1_800_000_000)[0].cut_known is False


def test_a_tournament_that_started_exactly_now_is_kept_and_a_later_one_is_not():
    raw = synthetic_raw()
    assert len(normalise(raw, now=1_700_000_000)) == 1
    assert normalise(raw, now=1_699_999_999) == []


def test_saving_creates_missing_folders_and_forgets_what_it_wrote(tmp_path):
    path = tmp_path / "deep" / "er" / "s.jsonl.gz"
    snapshot = Snapshot(path)
    snapshot.merge([Tournament("t1", "Weekly", 1_700_000_000, 0, (kinnan_entry(),), frozenset())])
    snapshot.save()
    assert path.exists()
    path.unlink()
    snapshot.save()  # nothing is unsaved any more, so nothing is written
    assert not path.exists()


def test_tournaments_come_oldest_first_with_undated_ones_last_in_id_order(tmp_path):
    snapshot = Snapshot(tmp_path / "s.jsonl.gz")
    snapshot.merge(
        [
            Tournament("z-undated", "Z", None, 0, (), frozenset()),
            Tournament("new", "New", 300, 0, (), frozenset()),
            Tournament("a-undated", "A", None, 0, (), frozenset()),
            Tournament("old", "Old", 100, 0, (), frozenset()),
        ]
    )
    assert [t.tid for t in snapshot.tournaments()] == ["old", "new", "a-undated", "z-undated"]
