"""
fix_agent — Update the agent's system instructions.

gpt-4.1 requires very explicit instructions to consistently invoke the
SharePoint Grounding tool.  This script writes the proven instruction set
from ``sharepoint_agent.config.AGENT_INSTRUCTIONS``.
"""

from azure.identity import DefaultAzureCredential
from azure.ai.projects import AIProjectClient

from sharepoint_agent.config import ENDPOINT, AGENT_ID, AGENT_INSTRUCTIONS


def main() -> None:
    credential = DefaultAzureCredential()
    client = AIProjectClient(endpoint=ENDPOINT, credential=credential)

    agent = client.agents.get_agent(agent_id=AGENT_ID)
    print(f"Current instructions:\n  {agent.instructions[:120]}...\n")

    print("Updating instructions...")
    updated = client.agents.update_agent(
        agent_id=AGENT_ID,
        instructions=AGENT_INSTRUCTIONS,
    )
    print(f"OK: Updated:\n  {updated.instructions[:120]}...")


if __name__ == "__main__":
    main()
