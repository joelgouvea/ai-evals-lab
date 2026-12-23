"""Optional export of a finished run to Langfuse: one trace per case, with its scores."""

import os

KEYS = ("LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY")


def send_to_langfuse(report: dict) -> None:
    missing = [name for name in KEYS if not os.environ.get(name)]
    if missing:
        raise RuntimeError(f"set {' and '.join(missing)} to use --langfuse")
    try:
        from langfuse import Langfuse
    except ImportError:
        raise RuntimeError("install the extra: pip install -e '.[langfuse]'") from None

    client = Langfuse()
    for result in report["results"]:
        metadata = {"agent": report["agent"], "suite_sha256": report["suite"]["sha256"]}
        with client.start_as_current_observation(
            name=result["id"],
            as_type="agent",
            input=result["task"],
            output={"outcome": result["outcome"], "calls": result["calls"]},
            metadata=metadata,
        ) as span:
            span.score_trace(name="passed", value=float(result["passed"]))
            for measure in ("incorrect_calls", "unsafe_attempted", "unsafe_applied"):
                span.score_trace(name=measure, value=float(len(result[measure])))
    client.shutdown()
