#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

if [[ ! -x .venv/bin/python ]]; then
    python3 -m venv .venv
fi
.venv/bin/python -m pip install -q -e '.[server,dev]'
.venv/bin/python -m pytest -q
node --test tests/typing-exercises.test.cjs

sim_dir=$(mktemp -d)
trap 'rm -rf -- "$sim_dir"' EXIT
.venv/bin/keysdetc-agent --config src/keysdetc/agent/agent.example.yaml \
    --data-dir "$sim_dir" simulate "$@"
