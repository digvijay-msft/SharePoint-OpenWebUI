"""
SharePoint Bot — Bot Framework bridge to AI Foundry Agent.

Receives messages from Microsoft Teams (via Azure Bot Service), forwards
them to the AI Foundry Agent, and sends the agent's response back to the
user.

The bot authenticates to AI Foundry using ``DefaultAzureCredential``
(system-assigned managed identity in App Service).  SharePoint security
trimming is handled by the **SharePointOBO** connection in AI Foundry,
not by the bot itself.
"""

from __future__ import annotations

import logging

from botbuilder.core import ActivityHandler, TurnContext
from botbuilder.schema import Activity, ActivityTypes

from azure.identity import DefaultAzureCredential
from azure.ai.projects import AIProjectClient

from sharepoint_agent.config import ENDPOINT, AGENT_ID

logger = logging.getLogger(__name__)


class SharePointBot(ActivityHandler):
    """Teams bot that relays every user message to the AI Foundry agent."""

    def __init__(self) -> None:
        super().__init__()
        self._credential = DefaultAzureCredential()
        self._client = AIProjectClient(
            endpoint=ENDPOINT,
            credential=self._credential,
        )
        logger.info("SharePointBot initialised (endpoint=%s, agent=%s)", ENDPOINT, AGENT_ID)

    # ── Message handler ─────────────────────────────────────────────
    async def on_message_activity(self, turn_context: TurnContext) -> None:
        user_text = turn_context.activity.text or ""
        if not user_text.strip():
            await turn_context.send_activity("Please send a question and I'll search SharePoint for you.")
            return

        logger.info("User question: %s", user_text[:200])

        # Show typing indicator while processing
        await turn_context.send_activity(Activity(type=ActivityTypes.typing))

        try:
            answer = await self._ask_agent(user_text)
        except Exception:
            logger.exception("Agent call failed")
            answer = "Sorry, something went wrong while searching SharePoint. Please try again."

        await turn_context.send_activity(answer)

    # ── Agent call ──────────────────────────────────────────────────
    async def _ask_agent(self, question: str) -> str:
        """Create a thread, run the agent, extract the answer, clean up."""
        client = self._client

        # Each conversation turn gets its own thread (stateless)
        thread = client.agents.threads.create()
        try:
            client.agents.messages.create(
                thread_id=thread.id,
                role="user",
                content=question,
            )

            run = client.agents.runs.create_and_process(
                thread_id=thread.id,
                agent_id=AGENT_ID,
            )

            if run.status.value != "completed":
                logger.error("Run status: %s  error: %s", run.status, run.last_error)
                return "The agent could not complete your request. Please try again later."

            # Extract assistant response
            messages = client.agents.messages.list(thread_id=thread.id)
            for msg in messages:
                if msg.role == "assistant":
                    parts = []
                    for block in msg.content:
                        if hasattr(block, "text") and hasattr(block.text, "value"):
                            parts.append(block.text.value)
                        else:
                            parts.append(str(block))
                    return "\n".join(parts) if parts else "No response from the agent."

            return "No response from the agent."
        finally:
            # Clean up the thread
            try:
                client.agents.threads.delete(thread_id=thread.id)
            except Exception:
                logger.debug("Thread cleanup failed (non-critical)")
