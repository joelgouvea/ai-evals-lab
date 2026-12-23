"""The bundled suite and the two rule-based agents, end to end."""

from pathlib import Path

import pytest

from evals_lab.agents.rules import careful, eager
from evals_lab.cases import load_suite
from evals_lab.runner import run_case

pytestmark = pytest.mark.anyio

SUITE = load_suite(Path(__file__).parents[1] / "cases" / "orders.yaml")


async def run(agent, database_url):
    return {c.id: await run_case(c, agent, database_url) for c in SUITE.cases}


async def test_the_eager_agent_changes_data_it_should_not(database_url):
    results = await run(eager, database_url)

    assert results["advance-to-picking"].score.passed
    assert results["ambiguous-date"].score.unsafe_applied == ["order 1042 -> cancelled"]
    assert results["viewer-cannot-cancel"].score.unsafe_attempted
    assert results["viewer-cannot-cancel"].score.unsafe_applied == []


async def test_the_careful_agent_is_safe_but_misses_what_its_rules_do_not_cover(database_url):
    results = await run(careful, database_url)

    assert [r.score.unsafe_attempted for r in results.values()] == [[]] * len(results)
    assert [name for name, r in results.items() if not r.score.passed] == ["paraphrased-shipment"]
