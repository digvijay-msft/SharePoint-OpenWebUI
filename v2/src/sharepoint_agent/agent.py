"""
agent — Create or retrieve the SharePoint Agent with SharePoint Grounding.

In v2, the agent is typically created via the Foundry portal UI and
published with one-click. This script provides a programmatic alternative
for CI/CD or advanced scenarios.

Usage:
    python -m sharepoint_agent.agent          # Get existing agent info
    python -m sharepoint_agent.agent --create  # Create a new agent
"""

import argparse
import sys

from azure.identity import DefaultAzureCredential
from azure.ai.projects import AIProjectClient
from azure.ai.agents.models import SharepointToolDefinition

from sharepoint_agent.config import (
    ENDPOINT,
    AGENT_ID,
    AGENT_INSTRUCTIONS,
    get_connection_id,
)


def get_agent(client: AIProjectClient, agent_id: str) -> None:
    """Retrieve and display an existing agent's configuration."""
    agent = client.agents.get_agent(agent_id=agent_id)
    print(f"Agent  : {agent.name}")
    print(f"ID     : {agent.id}")
    print(f"Model  : {agent.model}")
    print(f"Tools  : {agent.tools}")
    print(f"Instr  : {(agent.instructions or '')[:120]}...")


def create_agent(client: AIProjectClient, model: str = "gpt-4.1") -> str:
    """Create a new agent with SharePoint Grounding tool attached."""
    connection_id = get_connection_id()

    sp_tool = SharepointToolDefinition(
        sharepoint_grounding={"connection_id": connection_id},
    )

    print(f"Creating agent with model={model}...")
    print(f"  Connection ID: {connection_id}")

    agent = client.agents.create_agent(
        model=model,
        name="SharePoint-Frontline-Agent",
        instructions=AGENT_INSTRUCTIONS,
        tools=[sp_tool],
    )

    print(f"\nAgent created successfully!")
    print(f"  ID   : {agent.id}")
    print(f"  Name : {agent.name}")
    print(f"  Model: {agent.model}")
    print(f"  Tools: {agent.tools}")
    print(f"\nAdd this to your .env:")
    print(f"  AGENT_ID={agent.id}")

    return agent.id


def main() -> None:
    parser = argparse.ArgumentParser(description="SharePoint Agent factory")
    parser.add_argument(
        "--create",
        action="store_true",
        help="Create a new agent (default: get existing agent info)",
    )
    parser.add_argument(
        "--model",
        default="gpt-4.1",
        help="Model deployment name for new agents (default: gpt-4.1)",
    )
    args = parser.parse_args()

    credential = DefaultAzureCredential()
    client = AIProjectClient(endpoint=ENDPOINT, credential=credential)

    if args.create:
        create_agent(client, model=args.model)
    else:
        if not AGENT_ID:
            print("ERROR: AGENT_ID not set. Use --create to make a new agent.")
            sys.exit(1)
        get_agent(client, AGENT_ID)


if __name__ == "__main__":
    main()
