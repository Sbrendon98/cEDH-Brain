import pytest

from cedh_brain.cli import NO_CARDS, SourceError, print_report, read_source


class FakeReport:
    def sections(self):
        return [("Field", "exact", ["a: 1", "b: 2"])]

    credits = ("Credit one", "Credit two")


def test_an_empty_source_is_an_error_with_the_stated_message():
    with pytest.raises(SourceError) as error:
        read_source("   \n")
    assert str(error.value) == "no cards found in the deck list"
    assert NO_CARDS == "no cards found in the deck list"


def test_a_missing_file_names_the_path(tmp_path):
    path = tmp_path / "nope.txt"
    with pytest.raises(SourceError) as error:
        read_source(str(path))
    assert str(error.value) == f"no such file: {path}"


def test_pasted_text_and_links_pass_through_and_stdin_is_read(monkeypatch):
    assert read_source("1 Sol Ring\n1 Forest\n") == "1 Sol Ring\n1 Forest\n"
    link = "https://archidekt.com/decks/1/example"
    assert read_source(link) == link
    monkeypatch.setattr("sys.stdin", type("In", (), {"read": staticmethod(lambda: "1 Sol Ring\n")})())
    assert read_source("-") == "1 Sol Ring\n"


def test_print_report_is_byte_identical_to_the_scripts_old_output(capsys):
    print_report(FakeReport())
    assert capsys.readouterr().out == "== Field [exact] ==\na: 1\nb: 2\n\nCredit one\nCredit two\n"


def test_a_stat_error_reports_its_strerror(monkeypatch):
    import errno

    def broken(path):
        raise OSError(errno.EACCES, "Permission denied")

    monkeypatch.setattr("cedh_brain.cli.os.stat", broken)
    with pytest.raises(SourceError) as error:
        read_source("/some/file")
    assert str(error.value) == "cannot read /some/file: Permission denied"


def test_a_read_error_reports_its_strerror(monkeypatch, tmp_path):
    from pathlib import Path

    path = tmp_path / "f.txt"
    path.write_text("1 Sol Ring\n")

    def broken(self, encoding=None):
        raise OSError(5, "Input/output error")

    monkeypatch.setattr(Path, "read_text", broken)
    with pytest.raises(SourceError) as error:
        read_source(str(path))
    assert str(error.value) == f"cannot read {path}: Input/output error"
