import pytest

from data_server.utils.file_patterns import matches_file_patterns, normalize_file_patterns


def test_normalize_empty_returns_none():
    assert normalize_file_patterns(None) is None
    assert normalize_file_patterns([]) is None


def test_normalize_directory_pattern_appends_wildcard():
    assert normalize_file_patterns(["data/"]) == ["data/*"]


def test_normalize_backslash_and_whitespace():
    assert normalize_file_patterns(["  data\\a.csv "]) == ["data/a.csv"]


@pytest.mark.parametrize("bad", ["", "   ", "/etc/passwd", "C:/x.csv", "../x.csv", "data/../../x.csv"])
def test_normalize_rejects_unsafe_patterns(bad):
    with pytest.raises(ValueError):
        normalize_file_patterns([bad])


def test_exact_file_matches_only_that_file():
    patterns = ["data/a.csv"]
    assert matches_file_patterns("data/a.csv", patterns)
    assert not matches_file_patterns("data/b.csv", patterns)
    assert not matches_file_patterns("other/data/a.csv", patterns)


def test_star_crosses_directories_like_hub_allow_patterns():
    patterns = ["*.csv"]
    assert matches_file_patterns("x.csv", patterns)
    assert matches_file_patterns("sub/dir/x.csv", patterns)
    assert not matches_file_patterns("x.json", patterns)


def test_multiple_patterns_are_ored():
    patterns = ["data/a.csv", "*.jsonl"]
    assert matches_file_patterns("data/a.csv", patterns)
    assert matches_file_patterns("y/z.jsonl", patterns)
    assert not matches_file_patterns("data/b.csv", patterns)


def test_matching_is_case_sensitive():
    assert not matches_file_patterns("A.CSV", ["*.csv"])
