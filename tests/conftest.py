import pytest

from tests.workspace_support import Client, combined_snapshot, start


@pytest.fixture(scope="session")
def snapshot_file(tmp_path_factory):
    """The Kinnan and Thrasios / Tymna samples as one snapshot, built once and copied for each test."""
    return combined_snapshot(tmp_path_factory.mktemp("snapshot") / "snapshot.jsonl.gz")


@pytest.fixture
def running(tmp_path, snapshot_file):
    server = start(tmp_path, snapshot_source=snapshot_file)
    yield server
    server.close()


@pytest.fixture
def api(running):
    return Client(running.base)

from tests.browser_fixtures import browser, page  # noqa: E402,F401  (fixtures of the browser tests)
