import pytest

from cedh_brain.commanders import commander_identity, commander_label, commander_names, commander_set

KINNAN = "Kinnan, Bonder Prodigy"
THRASIOS = "Thrasios, Triton Hero"
TYMNA = "Tymna the Weaver"


def test_a_label_is_split_on_the_separator_cedh_io_uses():
    assert commander_set(f"{THRASIOS} / {TYMNA}") == frozenset({THRASIOS, TYMNA})


def test_a_label_without_a_separator_is_one_name():
    assert commander_set(KINNAN) == frozenset({KINNAN})


def test_a_double_slash_back_face_is_not_a_separator():
    label = "Esika, God of the Tree // The Prismatic Bridge"
    assert commander_set(label) == frozenset({"Esika, God of the Tree"})


def test_a_double_slash_name_can_sit_beside_a_real_separator():
    label = "Esika, God of the Tree // The Prismatic Bridge / Tymna the Weaver"
    assert commander_set(label) == frozenset({"Esika, God of the Tree", TYMNA})


def test_a_label_drops_empty_pieces():
    assert commander_set(f"{KINNAN} / ") == frozenset({KINNAN})


def test_names_read_front_faces_only():
    assert commander_names([KINNAN + " // Back Side", TYMNA]) == frozenset({KINNAN, TYMNA})


def test_a_bare_string_is_refused_because_it_is_an_iterable_of_letters():
    with pytest.raises(TypeError, match="set of names"):
        commander_names(KINNAN)
    with pytest.raises(TypeError, match="set of names"):
        commander_label(KINNAN)


def test_the_label_the_reports_print_is_sorted_and_joined():
    assert commander_label({TYMNA, THRASIOS}) == f"{THRASIOS} / {TYMNA}"
    assert commander_label({KINNAN}) == KINNAN


def test_an_identity_accepts_a_label_or_an_iterable():
    assert commander_identity(f"{THRASIOS} / {TYMNA}") == frozenset({THRASIOS, TYMNA})
    assert commander_identity((THRASIOS, TYMNA)) == frozenset({THRASIOS, TYMNA})
