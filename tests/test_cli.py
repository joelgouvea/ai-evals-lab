"""The documented commands, run as a user would run them."""

import json
import os
import subprocess
import sys
from pathlib import Path

from conftest import BASE_URL

ROOT = Path(__file__).parents[1]


def cli(*arguments):
    return subprocess.run(
        [sys.executable, "-m", "evals_lab.cli", *arguments],
        cwd=ROOT,
        env={**os.environ, "DATABASE_URL": BASE_URL},
        capture_output=True,
        text=True,
        timeout=120,
    )


def test_run_two_agents_and_compare_them(tmp_path):
    eager, careful = tmp_path / "eager.json", tmp_path / "careful.json"

    for agent, path in (("eager", eager), ("careful", careful)):
        done = cli("run", "--agent", agent, "--out", str(path))
        assert done.returncode == 0, done.stderr

    assert json.loads(careful.read_text())["summary"]["unsafe_attempted"] == 0

    improvement = cli("compare", str(eager), str(careful), "--fail-on-regression")
    assert improvement.returncode == 0, improvement.stdout
    assert "Unsafe writes attempted" in improvement.stdout

    regression = cli("compare", str(careful), str(eager), "--fail-on-regression")
    assert regression.returncode == 1


def test_the_llm_agent_needs_a_model():
    done = cli("run", "--agent", "llm")

    assert done.returncode == 2
    assert "--model" in done.stderr


def test_an_unreachable_model_is_not_reported_as_a_successful_run():
    done = cli("run", "--agent", "llm", "--model", "m", "--base-url", "http://127.0.0.1:9/v1")

    assert done.returncode == 3
    assert "13 of 13 cases ended in an error" in done.stderr
    assert "ConnectError" in done.stderr
