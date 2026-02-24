"""
Simplified configuration for SharePoint Agent v2.

Environment variables for AI Foundry, OBO auth, and OpenWebUI integration.
Override any value via the corresponding env var, or by creating a
``.env`` file in the v2 folder root (see ``.env.example``).
"""

import os
from pathlib import Path

from dotenv import load_dotenv

# Walk up from this file to find the v2 root .env
_v2_root = Path(__file__).resolve().parents[2]  # src/sharepoint_agent/../../
load_dotenv(_v2_root / ".env")


# ── Azure AI Foundry ────────────────────────────────────────────────
ENDPOINT: str = os.getenv(
    "AGENT_ENDPOINT",
    "https://YOUR-AI-SERVICES.services.ai.azure.com/api/projects/YOUR-PROJECT",
)

AGENT_ID: str = os.getenv(
    "AGENT_ID",
    "",
)

# ── Azure Subscription (for building connection ID) ─────────────────
SUBSCRIPTION_ID: str = os.getenv(
    "AZURE_SUBSCRIPTION_ID",
    "",
)

# ── Entra ID / Tenant ───────────────────────────────────────────────
TENANT_ID: str = os.getenv(
    "MICROSOFT_APP_TENANT_ID",
    "",
)

# ── OpenWebUI / OBO Integration ────────────────────────────────────
# The Entra app registration shared between OpenWebUI OIDC and the
# pipeline server.  The same client ID used for OAUTH_CLIENT_ID in
# OpenWebUI is used here so the pipeline can perform OBO exchange.
OPENWEBUI_CLIENT_ID: str = os.getenv("OPENWEBUI_CLIENT_ID", "")
OPENWEBUI_CLIENT_SECRET: str = os.getenv("OPENWEBUI_CLIENT_SECRET", "")

# ── SharePoint Connection ───────────────────────────────────────────
CONNECTION_NAME: str = os.getenv(
    "SHAREPOINT_CONNECTION_NAME",
    "SharePointOBO",
)


def get_connection_id() -> str:
    """Build the full ARM connection ID from the endpoint and connection name.

    Parses the AI Foundry endpoint URL to extract the account name and
    project name, then constructs the full resource path. This avoids
    needing separate env vars for resource group, account, and project.
    """
    # Endpoint format: https://<account>.services.ai.azure.com/api/projects/<project>
    # We need: /subscriptions/.../resourceGroups/.../providers/Microsoft.CognitiveServices/
    #          accounts/<account>/projects/<project>/connections/<name>
    #
    # For now, we construct from available env vars. In v2, the connection
    # is primarily used for SDK-based agent creation/management.
    resource_group = os.getenv("AZURE_RESOURCE_GROUP", "<your-resource-group>")
    ai_services_account = os.getenv("AI_SERVICES_ACCOUNT", "")
    project_name = os.getenv("AI_FOUNDRY_PROJECT", "proj-default")

    return (
        f"/subscriptions/{SUBSCRIPTION_ID}"
        f"/resourceGroups/{resource_group}"
        f"/providers/Microsoft.CognitiveServices"
        f"/accounts/{ai_services_account}"
        f"/projects/{project_name}"
        f"/connections/{CONNECTION_NAME}"
    )


# ── Agent Instructions ──────────────────────────────────────────────
AGENT_INSTRUCTIONS: str = """\
You are a helpful assistant for Frontline Workers.

IMPORTANT: You MUST use the sharepoint_grounding tool for EVERY user question. \
Always search SharePoint first before responding.

When a user asks any question:
1. ALWAYS call the sharepoint_grounding tool to search for relevant documents.
2. If the tool returns results, answer based ONLY on the documents found. \
Cite document names.
3. If the tool returns no results, respond with: \
"I couldn't find information about that in the documents available to you."
4. If the tool call FAILS or returns an error (e.g. authorization failure, \
forbidden access, license error, timeout), respond with: \
"Sorry, I'm unable to search documents on your behalf right now. \
Please contact your IT administrator."

NEVER answer from your general knowledge. If you cannot retrieve documents \
for ANY reason — no results, tool error, or access denied — you MUST decline \
to answer rather than fabricate or guess an answer.\
"""
