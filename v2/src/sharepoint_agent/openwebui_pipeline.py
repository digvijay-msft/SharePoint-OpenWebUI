"""
title: SharePoint Agent
author: SharePoint Agent Team
version: 2.1.0
license: MIT
description: Search SharePoint documents with per-user permissions via Azure AI Foundry + OBO flow.
required_open_webui_version: 0.4.0
"""

from __future__ import annotations

import logging
import os
from typing import Generator, Iterator, Union

from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)


class Pipeline:
    """OpenWebUI Pipeline — SharePoint Agent.

    Wraps the Azure AI Foundry Agent (with SharePoint Grounding) so
    OpenWebUI users can search SharePoint documents while respecting
    per-user permissions via the OBO (On-Behalf-Of) flow.

    **How it works:**

    1. OpenWebUI authenticates the user via Entra ID (OIDC).
    2. OpenWebUI forwards the user's ``access_token`` to this pipeline
       (requires ``ENABLE_OAUTH_TOKEN_FORWARDING=true`` in OpenWebUI).
    3. This pipeline exchanges the token (OBO) for an AI Foundry token
       scoped to Cognitive Services.
    4. The AI Foundry Agent runs as the user → SharePoint Grounding
       only returns documents the user has access to.

    **Admin configuration** — set these in the OpenWebUI Pipeline Valves
    UI or via environment variables:

    - ``AGENT_ENDPOINT`` — AI Foundry project endpoint
    - ``AGENT_ID`` — Agent ID (``asst_...``)
    - ``OPENWEBUI_CLIENT_ID`` — Entra app registration client ID
    - ``OPENWEBUI_CLIENT_SECRET`` — Entra app secret
    - ``MICROSOFT_APP_TENANT_ID`` — Entra tenant ID
    """

    # ── Valves (admin-configurable in OpenWebUI UI) ─────────────────
    class Valves(BaseModel):
        AGENT_ENDPOINT: str = Field(
            default=os.getenv("AGENT_ENDPOINT", ""),
            description="Azure AI Foundry project endpoint URL",
        )
        AGENT_ID: str = Field(
            default=os.getenv("AGENT_ID", ""),
            description="AI Foundry Agent ID (asst_…)",
        )
        ENTRA_TENANT_ID: str = Field(
            default=os.getenv("MICROSOFT_APP_TENANT_ID", ""),
            description="Entra ID tenant ID",
        )
        ENTRA_CLIENT_ID: str = Field(
            default=os.getenv("OPENWEBUI_CLIENT_ID", ""),
            description="Entra app registration client ID (shared with OpenWebUI OIDC)",
        )
        ENTRA_CLIENT_SECRET: str = Field(
            default=os.getenv("OPENWEBUI_CLIENT_SECRET", ""),
            description="Entra app registration client secret",
        )

    # ── init ────────────────────────────────────────────────────────
    def __init__(self) -> None:
        self.name = "SharePoint Agent"
        self.valves = self.Valves()
        self._token_store = None  # lazy init

    # ── lifecycle ───────────────────────────────────────────────────
    async def on_startup(self) -> None:
        if self.valves.ENTRA_CLIENT_ID and self.valves.ENTRA_CLIENT_SECRET:
            from sharepoint_agent.auth import UserCredentialStore

            self._token_store = UserCredentialStore(
                tenant_id=self.valves.ENTRA_TENANT_ID,
                client_id=self.valves.ENTRA_CLIENT_ID,
                client_secret=self.valves.ENTRA_CLIENT_SECRET,
            )
            logger.info("Pipeline: OBO credential store ready")
        else:
            logger.warning(
                "Pipeline: No ENTRA_CLIENT_ID / ENTRA_CLIENT_SECRET — "
                "falling back to DefaultAzureCredential (no per-user OBO)"
            )

    async def on_shutdown(self) -> None:
        pass

    # ── pipe (main entry point) ─────────────────────────────────────
    def pipe(
        self,
        user_message: str,
        model_id: str,
        messages: list,
        body: dict,
    ) -> Union[str, Generator, Iterator]:
        """Process one chat turn through the SharePoint Agent."""

        # ── extract user context ────────────────────────────────────
        user = body.get("user", {})
        user_id = user.get("id", "unknown")
        user_email = user.get("email", "")

        # OpenWebUI forwards the OAuth access_token when
        # ENABLE_OAUTH_TOKEN_FORWARDING=true is set.
        access_token: str | None = (
            user.get("access_token")
            or user.get("oauth_access_token")
            or body.get("access_token")
            or None
        )

        logger.info(
            "Pipeline request: user=%s email=%s has_token=%s",
            user_id[:8] if len(user_id) > 8 else user_id,
            user_email,
            bool(access_token),
        )

        # ── resolve credential ──────────────────────────────────────
        credential = self._get_credential(user_id, user_email, access_token)

        # ── resolve question ────────────────────────────────────────
        question = user_message
        if not question and messages:
            for msg in reversed(messages):
                if msg.get("role") == "user":
                    content = msg.get("content", "")
                    question = (
                        content
                        if isinstance(content, str)
                        else next(
                            (
                                p.get("text", "")
                                for p in content
                                if isinstance(p, dict) and p.get("type") == "text"
                            ),
                            "",
                        )
                    )
                    break

        if not question:
            return "Please ask a question and I'll search SharePoint for you."

        # ── call agent ──────────────────────────────────────────────
        try:
            return self._ask_agent(credential, question)
        except PermissionError as exc:
            logger.error("OBO auth failed for %s: %s", user_email, exc)
            return (
                "I couldn't authenticate on your behalf. "
                "Please sign out of OpenWebUI and sign back in, "
                "or contact your IT administrator.\n\n"
                f"Detail: {exc}"
            )
        except Exception as exc:
            logger.exception("Agent call failed for %s", user_email)
            return (
                "Sorry, something went wrong while searching SharePoint. "
                "Please try again."
            )

    # ── helpers ─────────────────────────────────────────────────────
    def _get_credential(self, user_id, user_email, access_token):
        if self._token_store:
            return self._token_store.get_credential(
                user_id=user_id,
                user_email=user_email,
                access_token=access_token,
            )
        from azure.identity import DefaultAzureCredential

        return DefaultAzureCredential()

    def _ask_agent(self, credential, question: str) -> str:
        """Thread → message → run → extract answer → cleanup."""
        from azure.ai.projects import AIProjectClient

        endpoint = self.valves.AGENT_ENDPOINT
        agent_id = self.valves.AGENT_ID

        if not endpoint or not agent_id:
            # Fall back to module-level config
            from sharepoint_agent.config import ENDPOINT, AGENT_ID

            endpoint = endpoint or ENDPOINT
            agent_id = agent_id or AGENT_ID

        client = AIProjectClient(endpoint=endpoint, credential=credential)
        thread = client.agents.threads.create()
        try:
            client.agents.messages.create(
                thread_id=thread.id,
                role="user",
                content=question,
            )

            run = client.agents.runs.create_and_process(
                thread_id=thread.id,
                agent_id=agent_id,
            )

            if run.status.value != "completed":
                logger.error("Run %s status=%s error=%s", run.id, run.status, run.last_error)
                return "The agent could not complete your request. Please try again later."

            # Extract assistant response
            for msg in client.agents.messages.list(thread_id=thread.id):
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
            try:
                client.agents.threads.delete(thread_id=thread.id)
            except Exception:
                logger.debug("Thread cleanup failed (non-critical)")
