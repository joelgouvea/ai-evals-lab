#!/usr/bin/env sh
# Runs both rule-based agents on the same suite and compares them. No model, no API key.
set -eu
cd "$(dirname "$0")/.."
evals-lab run --agent eager --out runs/eager.json
evals-lab run --agent careful --out runs/careful.json
echo
echo "## eager -> careful"
evals-lab compare runs/eager.json runs/careful.json --fail-on-regression
