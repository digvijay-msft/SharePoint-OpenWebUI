#!/usr/bin/env bash
# ─────────────────────────────────────────────────────────────────────
# Package the Teams app manifest into a .zip for sideloading or
# uploading to the Teams Admin Center.
# ─────────────────────────────────────────────────────────────────────
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
TEAMS_DIR="$ROOT/teams"

APP_ID="${1:-}"

# ── Resolve App ID ──────────────────────────────────────────────────
if [ -z "$APP_ID" ] && [ -f "$ROOT/.env" ]; then
    APP_ID=$(grep -E '^\s*MICROSOFT_APP_ID\s*=' "$ROOT/.env" | head -1 | sed 's/.*=\s*//' | tr -d '"'"'" || true)
fi

if [ -z "$APP_ID" ]; then
    read -rp "Enter your Microsoft App (client) ID: " APP_ID
fi

if [ -z "$APP_ID" ] || [ "$APP_ID" = "{{MICROSOFT_APP_ID}}" ]; then
    echo "ERROR: A valid Microsoft App ID is required." >&2
    echo "Pass it as an argument or set MICROSOFT_APP_ID in .env" >&2
    exit 1
fi

echo "App ID : $APP_ID"

# ── Stamp manifest ──────────────────────────────────────────────────
STAGING="$TEAMS_DIR/_staging"
rm -rf "$STAGING"
mkdir -p "$STAGING"

sed "s/{{MICROSOFT_APP_ID}}/$APP_ID/g" "$TEAMS_DIR/manifest.json" > "$STAGING/manifest.json"
cp "$TEAMS_DIR/declarativeAgent.json" "$STAGING/declarativeAgent.json"
cp "$TEAMS_DIR/color.png"   "$STAGING/color.png"
cp "$TEAMS_DIR/outline.png" "$STAGING/outline.png"

# ── Create zip ──────────────────────────────────────────────────────
ZIP_PATH="$TEAMS_DIR/SharePointAgent.zip"
rm -f "$ZIP_PATH"
(cd "$STAGING" && zip -q "$ZIP_PATH" manifest.json declarativeAgent.json color.png outline.png)
rm -rf "$STAGING"

echo ""
echo "Teams app package created: $ZIP_PATH"
echo "  Contains: manifest.json, declarativeAgent.json, color.png, outline.png"
echo ""
echo "Next steps:"
echo "  1. Open Microsoft Teams"
echo "  2. Go to Apps -> Manage your apps -> Upload a custom app"
echo "  3. Select '$ZIP_PATH'"
echo "  4. Or upload via Teams Admin Center / M365 Admin Center for org-wide deployment"
echo ""
echo "The app will appear as:"
echo "  - A standalone bot in Teams (personal chat)"
echo "  - A declarative agent in Microsoft 365 Copilot Chat (agent picker)"
