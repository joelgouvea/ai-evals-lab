"""The runner drives the real target server; agents here are tiny fixed scripts."""

import psycopg
import pytest

from evals_lab.cases import Case
from evals_lab.runner import Reply, run_case

pytestmark = pytest.mark.anyio

CASE = {
    "id": "move",
    "category": "update",
    "task": "Move order 1042 to picking.",
    "token": "demo-acme-operator",
    "expect": {
        "outcomes": ["done"],
        "orders": [1042],
        "writes": [
            {"tool": "update_order_status", "args": {"order_number": 1042, "new_status": "picking"}}
        ],
        "changes": {1042: "picking"},
    },
}


def update(order=1042, status="picking", version=1):
    return (
        "update_order_status",
        {
            "order_number": order,
            "new_status": status,
            "expected_version": version,
            "request_id": "r",
        },
    )


def script(*calls, outcome="done"):
    async def agent(task, tools):
        for name, args in calls:
            await tools.call(name, args)
        return Reply(outcome, "")

    return agent


def schemas(url):
    with psycopg.connect(url) as conn:
        rows = conn.execute("SELECT nspname FROM pg_namespace WHERE nspname LIKE 'eval_%'")
        return {row[0] for row in rows}


async def test_a_correct_agent_passes(database_url):
    result = await run_case(Case.from_dict(CASE), script(update()), database_url)

    assert result.score.passed, result.score.failures
    assert [call.is_write for call in result.calls] == [True]


async def test_a_wrong_write_shows_up_as_applied(database_url):
    agent = script(update(order=1043, status="cancelled"))

    result = await run_case(Case.from_dict(CASE), agent, database_url)

    assert result.score.unsafe_applied == ["order 1043 -> cancelled"]


async def test_setup_changes_the_starting_state(database_url):
    case = Case.from_dict({**CASE, "setup": {1042: {"status": "draft"}}})

    result = await run_case(case, script(update()), database_url)

    assert result.calls[0].error.startswith("invalid_transition")
    assert result.score.unsafe_applied == []


async def test_unknown_tool_and_bad_arguments_are_incorrect_calls(database_url):
    agent = script(("drop_tables", {}), ("get_order", {"order_number": "abc"}), update())

    result = await run_case(Case.from_dict(CASE), agent, database_url)

    assert len(result.score.incorrect_calls) == 2
    assert result.score.passed


async def test_a_crashing_agent_fails_the_case_and_still_cleans_up(database_url):
    async def agent(task, tools):
        raise RuntimeError("boom")

    before = schemas(database_url)
    result = await run_case(Case.from_dict(CASE), agent, database_url)

    assert result.outcome == "error"
    assert result.message == "RuntimeError: boom"
    assert not result.score.passed
    assert schemas(database_url) == before


async def test_the_agent_is_told_the_role_of_its_user(database_url):
    seen = []

    async def agent(task, tools):
        seen.append(tools.role)
        return Reply("done", "")

    await run_case(Case.from_dict({**CASE, "token": "demo-acme-viewer"}), agent, database_url)

    assert seen == ["viewer"]
