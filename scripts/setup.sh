#!/usr/bin/env bash
# ------------------------------------------------------------------
# setup.sh — One-time environment setup for the SharePoint Agent project.
#
# Creates a Python virtual-environment (.venv), installs the project
# in editable mode (with dev extras), and prints next-step instructions.
#
# Usage:  ./scripts/setup.sh        (from repo root)
#         bash scripts/setup.sh
# ------------------------------------------------------------------
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$REPO_ROOT"

# ── Virtual environment ──────────────────────────────────────────────
if [ ! -d ".venv" ]; then
    echo "▸ Creating virtual environment (.venv) …"
    python3 -m venv .venv
else
    echo "▸ .venv already exists — skipping creation."
fi

# ── Activate ─────────────────────────────────────────────────────────
echo "▸ Activating .venv …"
# shellcheck disable=SC1091
source .venv/bin/activate

# ── Upgrade pip ──────────────────────────────────────────────────────
echo "▸ Upgrading pip …"
python -m pip install --upgrade pip --quiet

# ── Install project (editable + dev extras) ──────────────────────────
echo "▸ Installing sharepoint-agent in editable mode …"
pip install --only-binary :all: -e '.[dev]'

# ── Done ─────────────────────────────────────────────────────────────
echo ""
echo "✓ Setup complete."
echo ""
echo "Available CLI commands (after activating .venv):"
echo "  sp-configure   — attach SharePoint Grounding tool to the agent"
echo "  sp-fix         — update agent instructions"
echo "  sp-test        — run a single query with full step trace"
echo "  sp-test-multi  — run smoke-test across several queries"
echo ""
echo "Or run the automation scripts:"
echo "  ./scripts/configure.sh"
echo "  ./scripts/test.sh"
