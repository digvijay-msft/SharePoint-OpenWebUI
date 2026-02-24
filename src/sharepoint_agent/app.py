"""
SharePoint Agent — aiohttp web server for Bot Framework.

Listens on ``/api/messages`` and forwards incoming activities to the
:class:`SharePointBot`.  Authenticates with Azure Bot Service using the
Microsoft App ID and password from environment / ``.env``.

Usage::

    # Local development (uses .env automatically):
    python -m sharepoint_agent.app

    # Or via the CLI entry-point:
    sp-serve
"""

from __future__ import annotations

import logging
import os
import sys

from aiohttp import web
from aiohttp.web import Request, Response

from botbuilder.core import (
    BotFrameworkAdapter,
    BotFrameworkAdapterSettings,
    TurnContext,
)
from botbuilder.schema import Activity

# Ensure config loads .env before we read env vars
from sharepoint_agent.config import _repo_root  # noqa: F401  (side-effect: loads dotenv)
from sharepoint_agent.config import TENANT_ID
from sharepoint_agent.bot import SharePointBot

logger = logging.getLogger(__name__)

# ── Settings ────────────────────────────────────────────────────────
APP_ID = os.getenv("MICROSOFT_APP_ID", "")
APP_PASSWORD = os.getenv("MICROSOFT_APP_PASSWORD", "")
PORT = int(os.getenv("PORT", "3978"))

# The Azure Bot is registered as SingleTenant — we MUST pass the tenant
# ID so the adapter validates incoming Bot Framework tokens correctly.
# Without this, all requests from Teams are silently rejected (401).
SETTINGS = BotFrameworkAdapterSettings(
    APP_ID,
    APP_PASSWORD,
    channel_auth_tenant=TENANT_ID,
)
ADAPTER = BotFrameworkAdapter(SETTINGS)
BOT = SharePointBot()


# ── Error handler ───────────────────────────────────────────────────
async def _on_error(context: TurnContext, error: Exception) -> None:
    logger.exception("Unhandled bot error: %s", error)
    await context.send_activity("Sorry, an internal error occurred.")


ADAPTER.on_turn_error = _on_error


# ── Routes ──────────────────────────────────────────────────────────
async def messages(req: Request) -> Response:
    """Bot Framework messaging endpoint: POST /api/messages."""
    if req.content_type != "application/json":
        return Response(status=415)

    body = await req.json()
    activity = Activity().deserialize(body)
    auth_header = req.headers.get("Authorization", "")

    response = await ADAPTER.process_activity(activity, auth_header, BOT.on_turn)
    if response:
        return Response(status=response.status, body=response.body)
    return Response(status=201)


async def health(req: Request) -> Response:
    """Health check endpoint: GET /.

    Returns a minimal 200 OK.  Does not reveal service name or version
    to unauthenticated callers (defense-in-depth).
    """
    return Response(text="OK")


# ── App factory ─────────────────────────────────────────────────────
def create_app() -> web.Application:
    app = web.Application()
    app.router.add_post("/api/messages", messages)
    app.router.add_get("/", health)
    return app


def main() -> None:
    """CLI entry-point: ``sp-serve``."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    if not APP_ID:
        logger.warning(
            "MICROSOFT_APP_ID is not set. Bot authentication is DISABLED. "
            "This is OK for local testing via Bot Framework Emulator, "
            "but MUST be set for production / Teams."
        )
    if not APP_PASSWORD:
        logger.warning("MICROSOFT_APP_PASSWORD is not set.")

    app = create_app()
    logger.info("Starting SharePoint Agent bot on port %d ...", PORT)
    logger.info("Messaging endpoint: http://localhost:%d/api/messages", PORT)
    web.run_app(app, host="0.0.0.0", port=PORT)
