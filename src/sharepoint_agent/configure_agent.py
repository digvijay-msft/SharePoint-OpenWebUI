"""
configure_agent — Add the SharePoint Grounding tool to the AI Foundry Agent.

The SharePoint Grounding tool can only be attached via SDK; the portal UI
does not expose it.  This script is idempotent: re-running it when the tool
is already present is a safe no-op.
"""

from azure.identity import DefaultAzureCredential
from azure.ai.projects import AIProjectClient
from azure.ai.agents.models import SharepointToolDefinition

from sharepoint_agent.config import ENDPOINT, AGENT_ID, CONNECTION_ID


def main() -> None:
    print("Authenticating with Azure...")
    credential = DefaultAzureCredential()

    print(f"Connecting to project: {ENDPOINT}")
    client = AIProjectClient(endpoint=ENDPOINT, credential=credential)

    # ── Retrieve agent ──────────────────────────────────────────────
    print(f"Retrieving agent: {AGENT_ID}")
    agent = client.agents.get_agent(agent_id=AGENT_ID)
    print(f"  Name : {agent.name}")
    print(f"  Model: {agent.model}")
    print(f"  Tools: {agent.tools}")

    # ── Check idempotency ───────────────────────────────────────────
    existing_tools = agent.tools or []
    already_has_sp = any(
        getattr(t, "type", None) == "sharepoint_grounding"
        for t in existing_tools
    )

    if already_has_sp:
        print("\nOK: SharePoint Grounding tool is already configured.")
        return

    # ── Attach the tool ─────────────────────────────────────────────
    sp_tool = SharepointToolDefinition(
        sharepoint_grounding={"connection_id": CONNECTION_ID},
    )
    updated_tools = existing_tools + [sp_tool]

    print("\nAdding SharePoint Grounding tool...")
    updated = client.agents.update_agent(agent_id=AGENT_ID, tools=updated_tools)
    print(f"OK: Agent updated.  Tools: {updated.tools}")


if __name__ == "__main__":
    main()
