"""
Shared configuration for SharePoint Agent scripts.

All Azure resource identifiers live here so every script stays in sync.
Override any value via the corresponding environment variable, or by
creating a ``.env`` file in the repository root (see ``.env.example``).
"""

import os
from pathlib import Path

from dotenv import load_dotenv

# Walk up from this file to find the repo root .env
_repo_root = Path(__file__).resolve().parents[2]  # src/sharepoint_agent/../../
load_dotenv(_repo_root / ".env")


# ── Azure AI Foundry ────────────────────────────────────────────────
ENDPOINT: str = os.getenv(
    "AGENT_ENDPOINT",
    "https://<your-ai-foundry-resource>.services.ai.azure.com/api/projects/<your-project>",
)

AGENT_ID: str = os.getenv(
    "AGENT_ID",
    "<your-agent-id>",
)

# ── Azure Subscription / Resource Group ─────────────────────────────
SUBSCRIPTION_ID: str = os.getenv(
    "AZURE_SUBSCRIPTION_ID",
    "<your-subscription-id>",
)

RESOURCE_GROUP: str = os.getenv(
    "AZURE_RESOURCE_GROUP",
    "<your-resource-group>",
)

# ── AI Foundry Project (the Cognitive Services account name) ────────
AI_SERVICES_ACCOUNT: str = os.getenv(
    "AI_SERVICES_ACCOUNT",
    "<your-ai-services-account>",
)

PROJECT_NAME: str = os.getenv(
    "AI_FOUNDRY_PROJECT",
    "proj-default",
)

# ── Entra ID / Tenant ───────────────────────────────────────────────
TENANT_ID: str = os.getenv(
    "MICROSOFT_APP_TENANT_ID",
    "<your-tenant-id>",
)

# ── SharePoint Connection ───────────────────────────────────────────
CONNECTION_NAME: str = os.getenv(
    "SHAREPOINT_CONNECTION_NAME",
    "SharePointOBO",
)

CONNECTION_ID: str = (
    f"/subscriptions/{SUBSCRIPTION_ID}"
    f"/resourceGroups/{RESOURCE_GROUP}"
    f"/providers/Microsoft.CognitiveServices"
    f"/accounts/{AI_SERVICES_ACCOUNT}"
    f"/projects/{PROJECT_NAME}"
    f"/connections/{CONNECTION_NAME}"
)

# ── Agent Instructions ──────────────────────────────────────────────
AGENT_INSTRUCTIONS: str = """\
You are a helpful assistant for Frontline Workers at your organisation.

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
