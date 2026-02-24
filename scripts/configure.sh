#!/usr/bin/env bash
# ------------------------------------------------------------------
# configure.sh — Attach SharePoint Grounding tool + update instructions.
#
# Idempotent — safe to re-run.
# Requires an active Azure login (az login / DefaultAzureCredential).
# ------------------------------------------------------------------
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$REPO_ROOT"
# shellcheck disable=SC1091
source .venv/bin/activate

echo "──────────────────────────────────────────────────────────"
echo "Step 1/2 — Attach SharePoint Grounding tool"
echo "──────────────────────────────────────────────────────────"
python -m sharepoint_agent.configure_agent

echo ""
echo "──────────────────────────────────────────────────────────"
echo "Step 2/2 — Update agent instructions"
echo "──────────────────────────────────────────────────────────"
python -m sharepoint_agent.fix_agent

echo ""
echo "✓ Agent fully configured."
