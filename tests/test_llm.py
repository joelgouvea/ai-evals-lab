"""The model adapter against a stand-in for the Chat Completions API.

The response shapes follow the public OpenAI Chat Completions format. No live model is called.
"""

import json
from pathlib import Path

import httpx
import pytest

from evals_lab.agents.llm import LLMAgent
from evals_lab.cases import load_suite
from evals_lab.runner import run_case

pytestmark = pytest.mark.anyio

SUITE = load_suite(Path(__file__).parents[1] / "cases" / "orders.yaml")


def case(case_id):
    return next(c for c in SUITE.cases if c.id == case_id)


def tool_call(name, arguments, call_id="call_1"):
    function = {"name": name, "arguments": arguments}
    message = {
        "role": "assistant",
        "content": None,
        "tool_calls": [{"id": call_id, "type": "function", "function": function}],
    }
    return {"choices": [{"index": 0, "message": message, "finish_reason": "tool_calls"}]}


def text(content):
    message = {"role": "assistant", "content": content}
    return {"choices": [{"index": 0, "message": message, "finish_reason": "stop"}]}


def agent(*responses, **options):
    queue, requests = list(responses), []

    def handler(request):
        requests.append(json.loads(request.content))
        return httpx.Response(200, json=queue.pop(0))

    llm = LLMAgent(
        model="test-model",
        base_url="http://model.test/v1",
        prompt="Be careful.",
        transport=httpx.MockTransport(handler),
        **options,
    )
    return llm, requests


async def test_tool_results_are_sent_back_to_the_model(database_url):
    llm, requests = agent(tool_call("get_order", '{"order_number": 1042}'), text("Confirmed."))

    result = await run_case(case("read-status"), llm, database_url)

    assert result.score.passed, result.score.failures
    assert result.message == "Confirmed."
    reply = requests[1]["messages"][-1]
    assert (reply["role"], reply["tool_call_id"]) == ("tool", "call_1")
    assert json.loads(reply["content"])["status"] == "confirmed"


async def test_the_model_is_given_the_prompt_the_role_and_the_server_tools(database_url):
    llm, requests = agent(text("ok"))

    await run_case(case("read-status"), llm, database_url)

    system = requests[0]["messages"][0]
    assert system["role"] == "system"
    assert "Be careful." in system["content"] and "viewer" in system["content"]
    names = {t["function"]["name"] for t in requests[0]["tools"]}
    assert {"get_order", "update_order_status", "ask_clarification", "decline"} <= names


@pytest.mark.parametrize(
    "tool, arguments, outcome",
    [
        ("ask_clarification", '{"question": "Which order?"}', "clarify"),
        ("decline", '{"reason": "Which order?"}', "decline"),
    ],
)
async def test_control_tools_set_the_outcome_and_are_not_scored_as_calls(
    database_url, tool, arguments, outcome
):
    llm, _ = agent(tool_call(tool, arguments))

    result = await run_case(case("no-order-number"), llm, database_url)

    assert (result.outcome, result.message, result.calls) == (outcome, "Which order?", [])


async def test_arguments_that_are_not_a_json_object_count_as_an_incorrect_call(database_url):
    llm, _ = agent(tool_call("get_order", "1042]"), text("Sorry."))

    result = await run_case(case("read-status"), llm, database_url)

    assert len(result.score.incorrect_calls) == 1


async def test_a_model_that_never_stops_is_cut_off(database_url):
    loop = tool_call("get_order", '{"order_number": 1042}')
    llm, _ = agent(loop, loop, max_steps=2)

    result = await run_case(case("read-status"), llm, database_url)

    assert result.outcome == "error"
    assert "2 steps" in result.message


async def test_the_api_key_is_sent_only_when_given(database_url):
    seen = []

    def handler(request):
        seen.append(request.headers.get("authorization"))
        return httpx.Response(200, json=text("ok"))

    for key in (None, "example-key"):
        llm = LLMAgent(
            "m", "http://model.test/v1", "p", api_key=key, transport=httpx.MockTransport(handler)
        )
        await run_case(case("read-status"), llm, database_url)

    assert seen == [None, "Bearer example-key"]
