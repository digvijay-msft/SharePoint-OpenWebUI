"""
Configuration for SharePoint Agent OpenWebUI integration.

Reads environment variables from ``.env`` (if present) and requires
explicit values for AI Foundry settings.  No hardcoded defaults.
"""

import os
from pathlib import Path

from dotenv import load_dotenv

# Load .env from the openwebui/ folder
_openwebui_root = Path(__file__).resolve().parents[2]  # src/sharepoint_openwebui/../../
load_dotenv(_openwebui_root / ".env")

# Also load the repo-root .env if it exists (v1 config)
_repo_root = _openwebui_root.parent
load_dotenv(_repo_root / ".env")


# -- Azure AI Foundry -------------------------------------------------
ENDPOINT: str = os.getenv("AGENT_ENDPOINT", "")
AGENT_ID: str = os.getenv("AGENT_ID", "")

if not ENDPOINT or not AGENT_ID:
    import warnings

    warnings.warn(
        "AGENT_ENDPOINT and AGENT_ID are not set. "
        "Copy .env.example → .env and fill in your AI Foundry values, "
        "or run setup-entra-app.ps1 to generate .env.docker. "
        "The pipeline server will fail at runtime until these are configured.",
        stacklevel=2,
    )

# -- Pipeline Server --------------------------------------------------
PIPELINE_PORT: int = int(os.getenv("PIPELINE_PORT", "9099"))
PIPELINE_API_KEY: str = os.getenv("PIPELINE_API_KEY", "")
