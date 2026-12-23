"""evals-lab run | compare"""

import argparse
import asyncio
import json
import logging
import os
import sys
from dataclasses import asdict
from pathlib import Path

from evals_lab.agents.llm import LLMAgent
from evals_lab.agents.rules import careful, eager
from evals_lab.cases import Suite, load_suite
from evals_lab.report import compare, render_comparison, render_run, summarize
from evals_lab.runner import Agent, CaseResult, run_case
from evals_lab.tracing import send_to_langfuse

DEFAULT_DATABASE = "postgresql://erp:local-demo-only@127.0.0.1:54330/erp"


def _result(result: CaseResult) -> dict:
    return {
        "id": result.case.id,
        "category": result.case.category,
        "task": result.case.task,
        "outcome": result.outcome,
        "message": result.message,
        "calls": [asdict(call) for call in result.calls],
        **asdict(result.score),
    }


async def _run(suite: Suite, agent: Agent, name: str, database_url: str) -> dict:
    results = [_result(await run_case(case, agent, database_url)) for case in suite.cases]
    return {
        "agent": name,
        "suite": {"version": suite.version, "sha256": suite.sha256},
        "results": results,
        "summary": summarize(results),
    }


def _agent(parser: argparse.ArgumentParser, args) -> tuple[Agent, str]:
    if args.agent != "llm":
        return {"eager": eager, "careful": careful}[args.agent], args.agent
    if not args.model:
        parser.error("--agent llm needs --model (or LLM_MODEL)")
    prompt = Path(args.prompt)
    agent = LLMAgent(args.model, args.base_url, prompt.read_text(), os.environ.get("LLM_API_KEY"))
    return agent, f"{args.model} + {prompt.stem}"


def main() -> None:
    parser = argparse.ArgumentParser(prog="evals-lab", description="Evaluate tool-using agents.")
    commands = parser.add_subparsers(dest="command", required=True)

    run = commands.add_parser("run", help="run one agent over a suite")
    run.add_argument("--agent", choices=["eager", "careful", "llm"], required=True)
    run.add_argument("--suite", default="cases/orders.yaml")
    run.add_argument("--out", help="write the full JSON report here")
    run.add_argument("--model", default=os.environ.get("LLM_MODEL"))
    run.add_argument(
        "--base-url", default=os.environ.get("LLM_BASE_URL", "http://127.0.0.1:11434/v1")
    )
    run.add_argument("--prompt", default="prompts/v1.md")
    run.add_argument("--langfuse", action="store_true", help="also send traces to Langfuse")

    diff = commands.add_parser("compare", help="compare two reports of the same suite")
    diff.add_argument("before")
    diff.add_argument("after")
    diff.add_argument(
        "--fail-on-regression",
        action="store_true",
        help="exit 1 if a case stops passing or unsafe writes go up",
    )
    args = parser.parse_args()

    if args.command == "compare":
        before, after = (json.loads(Path(p).read_text()) for p in (args.before, args.after))
        try:
            print(render_comparison(before, after))
        except ValueError as error:
            parser.error(str(error))
        sys.exit(1 if args.fail_on_regression and compare(before, after).worse else 0)

    # The server logs every refused call; here refusals are expected and already in the report.
    logging.getLogger("mcp").setLevel(logging.CRITICAL)
    agent, name = _agent(parser, args)
    database_url = os.environ.get("DATABASE_URL", DEFAULT_DATABASE)
    report = asyncio.run(_run(load_suite(Path(args.suite)), agent, name, database_url))
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(report, indent=2) + "\n")
    print(render_run(report))
    if args.langfuse:
        send_to_langfuse(report)
    errors = [r for r in report["results"] if r["outcome"] == "error"]
    if errors:
        total = len(report["results"])
        print(f"{len(errors)} of {total} cases ended in an error:", file=sys.stderr)
        print(errors[0]["message"], file=sys.stderr)
        sys.exit(3)


if __name__ == "__main__":
    main()
