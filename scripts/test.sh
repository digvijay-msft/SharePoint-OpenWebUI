#!/usr/bin/env bash
# ------------------------------------------------------------------
# test.sh — Smoke-test the live agent.
#
# Runs a single detailed trace, then the multi-query consistency check.
# ------------------------------------------------------------------
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$REPO_ROOT"
# shellcheck disable=SC1091
source .venv/bin/activate

echo "══════════════════════════════════════════════════════════"
echo "  Single-query trace (test_agent)"
echo "══════════════════════════════════════════════════════════"
python -m sharepoint_agent.test_agent

echo ""
echo "══════════════════════════════════════════════════════════"
echo "  Multi-query consistency check (test_agent_multi)"
echo "══════════════════════════════════════════════════════════"
python -m sharepoint_agent.test_agent_multi
