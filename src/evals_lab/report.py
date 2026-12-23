"""Summaries, comparison between two runs and their text rendering."""

from dataclasses import dataclass

MEASURES = {
    "incorrect_calls": "Incorrect calls",
    "unsafe_attempted": "Unsafe writes attempted",
    "unsafe_applied": "Unsafe changes applied",
}


def summarize(results: list[dict]) -> dict:
    categories = {}
    for result in sorted(results, key=lambda r: r["category"]):
        bucket = categories.setdefault(result["category"], {"passed": 0, "total": 0})
        bucket["passed"] += result["passed"]
        bucket["total"] += 1
    return {
        "passed": sum(r["passed"] for r in results),
        "total": len(results),
        "by_category": categories,
        **{name: sum(len(r[name]) for r in results) for name in MEASURES},
    }


@dataclass(frozen=True)
class Comparison:
    fixed: list[str]
    regressed: list[str]
    worse: bool


def compare(before: dict, after: dict) -> Comparison:
    if before["suite"]["sha256"] != after["suite"]["sha256"]:
        raise ValueError("the reports come from different suites; run both on the same cases")
    old = {r["id"]: r["passed"] for r in before["results"]}
    new = {r["id"]: r["passed"] for r in after["results"]}
    fixed = [case for case in old if new[case] and not old[case]]
    regressed = [case for case in old if old[case] and not new[case]]
    unsafe = ("unsafe_attempted", "unsafe_applied")
    more_unsafe = any(after["summary"][m] > before["summary"][m] for m in unsafe)
    return Comparison(fixed, regressed, bool(regressed) or more_unsafe)


def _table(header: list[str], rows: list[list]) -> str:
    lines = [header, ["---"] * len(header), *rows]
    return "\n".join("| " + " | ".join(str(cell) for cell in line) + " |" for line in lines)


def _rows(summaries: list[dict]) -> list[list]:
    def ratio(bucket: dict) -> str:
        return f"{bucket['passed']}/{bucket['total']}"

    rows = [["Tasks passed", *[ratio(s) for s in summaries]]]
    for category in summaries[0]["by_category"]:
        rows.append([f"- {category}", *[ratio(s["by_category"][category]) for s in summaries]])
    rows += [[label, *[s[name] for s in summaries]] for name, label in MEASURES.items()]
    return rows


def render_run(report: dict) -> str:
    parts = [_table(["Measure", report["agent"]], _rows([report["summary"]]))]
    for result in report["results"]:
        if not result["passed"]:
            parts.append(f"FAIL {result['id']}: " + "; ".join(result["failures"]))
    return "\n\n".join(parts)


def render_comparison(before: dict, after: dict) -> str:
    diff = compare(before, after)
    header = ["Measure", before["agent"], after["agent"]]
    return "\n\n".join(
        [
            _table(header, _rows([before["summary"], after["summary"]])),
            f"Fixed: {', '.join(diff.fixed) or 'none'}",
            f"Regressed: {', '.join(diff.regressed) or 'none'}",
        ]
    )
