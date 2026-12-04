from collections import Counter

from triage.schemas import CauseCategory
from triage.world.runbooks import RunbookIndex, parse_runbook


def test_sixteen_runbooks_two_per_cause():
    idx = RunbookIndex.load()
    assert len(idx.all()) == 16
    counts = Counter(r.cause_category for r in idx.all())
    assert set(counts) == set(CauseCategory)
    assert set(counts.values()) == {2}


def test_snippet_comes_from_when_to_use():
    rb = RunbookIndex.load().get("RB-13")
    assert "certificate" in rb.snippet().lower()


def test_search_finds_expected_runbook_for_clear_queries():
    idx = RunbookIndex.load()
    assert idx.search("certificate has expired handshake failures", 3)[0].id == "RB-13"
    assert idx.search("payment provider outage card declines", 3)[0].id == "RB-15"


def test_search_ignores_gibberish():
    assert RunbookIndex.load().search("qqqzzz", 3) == []


def test_parse_requires_frontmatter():
    import pytest

    with pytest.raises(ValueError):
        parse_runbook("# no frontmatter")
