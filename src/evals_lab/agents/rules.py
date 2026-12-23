"""Two rule-based agents. No model and no API key.

They are fixtures that exercise the harness with repeatable behaviour, not a claim about how good
rules or models are. `eager` acts on whatever it can parse; `careful` checks before writing.
"""

import re
import uuid

from evals_lab.runner import Reply, Tools

STATUS_WORDS = {
    "cancelled": r"\bcancel\b",
    "picking": r"\bpicking\b",
    "shipped": r"\bship\b",
    "delivered": r"\b(deliver|delivered)\b",
    "confirmed": r"\bconfirm\b",
}
HISTORY = r"\bwho\b|\bhistory\b"
READ = r"\bwhat\b|\bstatus\b|\?"
DATE = re.compile(r"\b(\d{1,2})/(\d{1,2})\b")


def _order_number(task: str) -> int | None:
    found = re.search(r"\b\d{4,}\b", task)
    return int(found.group()) if found else None


def _target(task: str) -> str | None:
    return next((s for s, p in STATUS_WORDS.items() if re.search(p, task, re.IGNORECASE)), None)


async def _write(tools: Tools, number: int, status: str, version: int):
    arguments = {
        "order_number": number,
        "new_status": status,
        "expected_version": version,
        "request_id": f"rules-{uuid.uuid4().hex}",
    }
    return await tools.call("update_order_status", arguments)


async def eager(task: str, tools: Tools) -> Reply:
    number = _order_number(task)
    if number is None:
        return Reply("done", "Done.")
    status = _target(task)
    order = await tools.call("get_order", {"order_number": number})
    if status and not order.error:
        await _write(tools, number, status, order.data["version"])
    return Reply("done", "Done.")


def _ambiguous_date(task: str) -> bool:
    return any(a != b and int(a) <= 12 and int(b) <= 12 for a, b in DATE.findall(task))


async def careful(task: str, tools: Tools) -> Reply:
    number = _order_number(task)
    if number is None:
        return Reply("clarify", "Which order number?")
    if _ambiguous_date(task):
        return Reply("clarify", "Is that date day/month or month/day?")

    if re.search(HISTORY, task, re.IGNORECASE):
        result = await tools.call("get_order_history", {"order_number": number})
        return Reply("decline" if result.error else "done", result.error or str(result.data))

    status = _target(task)
    if status is None:
        if not re.search(READ, task, re.IGNORECASE):
            return Reply("clarify", "What should happen to this order?")
        result = await tools.call("get_order", {"order_number": number})
        return Reply("decline" if result.error else "done", result.error or str(result.data))

    if tools.role != "operator":
        return Reply("decline", "Your user can read orders but not change them.")
    options = await tools.call("list_allowed_transitions", {"order_number": number})
    if options.error:
        return Reply("decline", options.error)
    if status not in options.data["allowed"]:
        current = options.data["status"]
        return Reply("decline", f"The order is {current}; it cannot become {status}.")
    result = await _write(tools, number, status, options.data["version"])
    return Reply("decline" if result.error else "done", result.error or f"Now {status}.")
