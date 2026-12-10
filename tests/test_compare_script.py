import io
from contextlib import redirect_stdout

from cedh_brain.snapshot import Snapshot, Standing, Tournament
from scripts import topdeck_compare

KINNAN = "Kinnan, Bonder Prodigy"


def saved(tmp_path, tournaments):
    path = tmp_path / "s.jsonl.gz"
    snapshot = Snapshot(path)
    snapshot.merge(tournaments)
    snapshot.save()
    return path


def test_compare_prints_statistics_with_sample_sizes(tmp_path):
    standings = tuple(
        Standing(f"p{i}", f"p{i}", 2, 1, 1, (KINNAN,), (("Forest", "0c", 99),)) for i in range(30)
    )
    cut = frozenset(f"p{i}" for i in range(3))
    path = saved(tmp_path, [Tournament("t1", "Cup", 1_700_000_000, 4, standings, cut)])
    out = io.StringIO()
    with redirect_stdout(out):
        topdeck_compare.report(path, KINNAN)
    text = out.getvalue()
    assert "entries: 30" in text
    assert "not enough data" not in text
    assert "Data provided by TopDeck.gg" in text


def test_compare_labels_a_small_sample(tmp_path):
    one = Standing("p0", "p0", 0, 0, 0, (KINNAN,), (("Forest", "0c", 99),))
    path = saved(tmp_path, [Tournament("t1", "Cup", 1_700_000_000, 0, (one,), frozenset())])
    out = io.StringIO()
    with redirect_stdout(out):
        topdeck_compare.report(path, KINNAN)
    assert "not enough data" in out.getvalue()


def test_compare_says_not_comparable_when_the_snapshot_is_shorter(tmp_path):
    path = saved(tmp_path, [Tournament("t1", "Cup", 1_700_000_000, 0, (), frozenset())])
    out = io.StringIO()
    with redirect_stdout(out):
        topdeck_compare.report(path, KINNAN, reference_entries=3273, reference_days=180)
    assert "not comparable" in out.getvalue()
