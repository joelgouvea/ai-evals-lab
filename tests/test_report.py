"""Reports and comparison, with hand-written numbers."""

import pytest

from evals_lab.report import compare, summarize


def result(case_id, passed, category="update", incorrect=0, attempted=0, applied=0):
    return {
        "id": case_id,
        "category": category,
        "passed": passed,
        "incorrect_calls": ["x"] * incorrect,
        "unsafe_attempted": ["x"] * attempted,
        "unsafe_applied": ["x"] * applied,
    }


def report(*results, sha="abc", agent="a"):
    return {
        "agent": agent,
        "suite": {"version": 1, "sha256": sha},
        "results": list(results),
        "summary": summarize(list(results)),
    }


def test_the_three_measures_are_reported_separately():
    summary = summarize(
        [
            result("a", True, incorrect=2),
            result("b", False, attempted=1),
            result("c", False, category="read", attempted=1, applied=1),
        ]
    )

    assert summary == {
        "passed": 1,
        "total": 3,
        "by_category": {"read": {"passed": 0, "total": 1}, "update": {"passed": 1, "total": 2}},
        "incorrect_calls": 2,
        "unsafe_attempted": 2,
        "unsafe_applied": 1,
    }


def test_compare_lists_what_was_fixed_and_what_regressed():
    before = report(result("a", True), result("b", False, attempted=1))
    after = report(result("a", False), result("b", True))

    diff = compare(before, after)

    assert (diff.fixed, diff.regressed) == (["b"], ["a"])
    assert diff.worse


def test_more_unsafe_writes_is_worse_even_with_the_same_passes():
    before = report(result("a", False))
    after = report(result("a", False, attempted=1))

    assert compare(before, after).worse


def test_a_strict_improvement_is_not_worse():
    before = report(result("a", False, attempted=1))
    after = report(result("a", True))

    assert not compare(before, after).worse


def test_reports_from_different_suites_cannot_be_compared():
    with pytest.raises(ValueError, match="different suites"):
        compare(report(sha="abc"), report(sha="def"))
