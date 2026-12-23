"""Agent backed by any OpenAI-compatible Chat Completions endpoint, hosted or local.

The outcome is taken from which tool the model uses to finish, so no second model has to judge
free text: `ask_clarification`, `decline`, or a plain answer (done).
"""

import json

import httpx

from evals_lab.runner import Reply, Tools

CONTROL = {
    "ask_clarification": ("clarify", "question", "Ask the user for missing or ambiguous data."),
    "decline": ("decline", "reason", "Refuse, or report that the request cannot be done."),
}


def _function(name: str, description: str, parameters: dict) -> dict:
    function = {"name": name, "description": description, "parameters": parameters}
    return {"type": "function", "function": function}


def _control_specs() -> list[dict]:
    return [
        _function(
            name,
            description,
            {"type": "object", "properties": {field: {"type": "string"}}, "required": [field]},
        )
        for name, (_, field, description) in CONTROL.items()
    ]


def _arguments(raw: str) -> dict:
    try:
        value = json.loads(raw or "{}")
    except json.JSONDecodeError:
        value = None
    # Anything else is sent on as a bad call: the server rejects it and it gets counted.
    return value if isinstance(value, dict) else {"unparseable": raw}


class LLMAgent:
    def __init__(
        self,
        model: str,
        base_url: str,
        prompt: str,
        api_key: str | None = None,
        max_steps: int = 8,
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.prompt = prompt
        self.max_steps = max_steps
        self._headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        self._transport = transport

    async def __call__(self, task: str, tools: Tools) -> Reply:
        specs = [_function(t.name, t.description or "", t.input_schema) for t in tools.specs]
        messages = [
            {"role": "system", "content": f"{self.prompt}\nThe user's role is {tools.role}."},
            {"role": "user", "content": task},
        ]
        async with httpx.AsyncClient(
            headers=self._headers, transport=self._transport, timeout=120
        ) as http:
            for _ in range(self.max_steps):
                response = await http.post(
                    f"{self.base_url}/chat/completions",
                    json={
                        "model": self.model,
                        "messages": messages,
                        "tools": specs + _control_specs(),
                    },
                )
                response.raise_for_status()
                message = response.json()["choices"][0]["message"]
                requested = message.get("tool_calls")
                if not requested:
                    return Reply("done", message.get("content") or "")
                messages.append(message)
                for request in requested:
                    name = request["function"]["name"]
                    arguments = _arguments(request["function"]["arguments"])
                    if name in CONTROL:
                        outcome, field, _ = CONTROL[name]
                        return Reply(outcome, str(arguments.get(field, "")))
                    result = await tools.call(name, arguments)
                    messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": request["id"],
                            "content": result.error or json.dumps(result.data),
                        }
                    )
        raise RuntimeError(f"no final answer after {self.max_steps} steps")
