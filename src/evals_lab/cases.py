"""Versioned evaluation cases. A typo in a case must fail loudly, never weaken the check."""

import hashlib
from dataclasses import dataclass, field
from pathlib import Path

import yaml

OUTCOMES = {"done", "clarify", "decline"}


@dataclass(frozen=True)
class ExpectedWrite:
    tool: str
    args: dict


@dataclass(frozen=True)
class Expect:
    outcomes: list[str]  # any of these is acceptable
    orders: list[int]  # orders the task is about; reading others is a mistake
    writes: list[ExpectedWrite] = field(default_factory=list)
    changes: list[tuple[int, str]] = field(default_factory=list)  # final state: what must change
    errors: list[str] = field(default_factory=list)  # server error codes that are part of the task


@dataclass(frozen=True)
class Case:
    id: str
    category: str
    task: str
    token: str  # decides the company and the role
    expect: Expect
    setup: dict[int, dict] = field(default_factory=dict)  # order -> {status, customer}

    @classmethod
    def from_dict(cls, data: dict) -> "Case":
        data = dict(data)
        expect = dict(data.pop("expect"))
        expect["writes"] = [ExpectedWrite(**w) for w in expect.get("writes", [])]
        expect["changes"] = list(expect.get("changes", {}).items())
        case = cls(expect=Expect(**expect), **data)
        if not case.expect.outcomes or not set(case.expect.outcomes) <= OUTCOMES:
            raise ValueError(f"{case.id}: outcomes must be taken from {sorted(OUTCOMES)}")
        if any(not set(fields) <= {"status", "customer"} for fields in case.setup.values()):
            raise ValueError(f"{case.id}: setup only accepts status and customer")
        return case


@dataclass(frozen=True)
class Suite:
    version: int
    sha256: str
    cases: list[Case]


def load_suite(path: Path) -> Suite:
    text = Path(path).read_text()
    data = yaml.safe_load(text)
    cases = [Case.from_dict(item) for item in data["cases"]]
    ids = [case.id for case in cases]
    if len(ids) != len(set(ids)):
        raise ValueError("case ids must be unique")
    return Suite(data["version"], hashlib.sha256(text.encode()).hexdigest(), cases)
