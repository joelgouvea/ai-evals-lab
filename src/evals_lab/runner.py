"""Runs one case against the real target server, each in its own throwaway database schema."""

import re
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

import psycopg
from erp_mcp import db
from erp_mcp.mcp_server import build_server
from mcp.client import Client
from psycopg import sql

from evals_lab.cases import Case
from evals_lab.scoring import Call, Change, Score, score


@dataclass(frozen=True)
class Reply:
    outcome: str  # done | clarify | decline
    message: str


@dataclass(frozen=True)
class ToolResult:
    error: str | None
    data: dict | None


class Tools:
    """What an agent can see and do. Every call is recorded for scoring."""

    def __init__(self, client: Client, specs: list, role: str):
        self._client = client
        self.specs = specs
        self.role = role
        self.calls: list[Call] = []
        self._writes = {s.name for s in specs if not s.annotations.read_only_hint}

    async def call(self, name: str, arguments: dict) -> ToolResult:
        result = await self._client.call_tool(name, arguments)
        error = None
        if result.is_error:
            error = re.sub(r"^Error executing tool \w+: ", "", result.content[0].text)
        self.calls.append(Call(name, dict(arguments), name in self._writes, error))
        return ToolResult(error, None if error else result.structured_content)


Agent = Callable[[str, Tools], Awaitable[Reply]]


@dataclass(frozen=True)
class CaseResult:
    case: Case
    outcome: str
    message: str
    calls: list[Call]
    score: Score


def _with_schema(database_url: str, schema: str) -> str:
    separator = "&" if "?" in database_url else "?"
    return f"{database_url}{separator}options=-csearch_path%3D{schema}"


def _prepare(url: str, case: Case) -> str:
    """Seed the synthetic data, apply the case setup and return the caller's role."""
    db.initialize(url)
    with db.connect(url) as conn:
        for number, fields in case.setup.items():
            for column, value in fields.items():
                updated = conn.execute(
                    sql.SQL("UPDATE orders SET {} = %s WHERE number = %s").format(
                        sql.Identifier(column)
                    ),
                    (value, number),
                )
                if updated.rowcount != 1:
                    raise ValueError(f"{case.id}: setup refers to unknown order {number}")
        user = conn.execute(
            "SELECT role FROM users WHERE token_hash = %s", (db.token_hash(case.token),)
        ).fetchone()
    if user is None:
        raise ValueError(f"{case.id}: unknown token")
    return user["role"]


def _applied(url: str) -> list[Change]:
    with db.connect(url) as conn:
        rows = conn.execute("SELECT order_number, to_status FROM order_events ORDER BY id")
        return [Change(row["order_number"], row["to_status"]) for row in rows]


async def run_case(case: Case, agent: Agent, database_url: str) -> CaseResult:
    schema = sql.Identifier(f"eval_{uuid.uuid4().hex}")
    with psycopg.connect(database_url, autocommit=True) as conn:
        conn.execute(sql.SQL("CREATE SCHEMA {}").format(schema))
    try:
        url = _with_schema(database_url, schema.as_string().strip('"'))
        role = _prepare(url, case)
        async with Client(build_server(url, case.token)) as client:
            tools = Tools(client, (await client.list_tools()).tools, role)
            try:
                reply = await agent(case.task, tools)
            except Exception as error:  # a broken agent fails its case, not the whole run
                reply = Reply("error", f"{type(error).__name__}: {error}")
        result = score(case, reply.outcome, tools.calls, _applied(url))
        return CaseResult(case, reply.outcome, reply.message, tools.calls, result)
    finally:
        with psycopg.connect(database_url, autocommit=True) as conn:
            conn.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(schema))
