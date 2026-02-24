"""
pipeline_server — Standalone OpenAI-compatible API wrapping the SharePoint Agent.

This FastAPI server can be run independently and connected to OpenWebUI
as a custom "OpenAI-compatible" model provider, **or** as an OpenWebUI
Pipelines backend (``OPENAI_API_BASE_URL``).

It exposes:

- ``GET  /``                   → pipeline manifest (model list)
- ``GET  /v1/models``          → OpenAI-compatible models list
- ``POST /v1/chat/completions``→ OpenAI-compatible chat completions
- ``POST /auth/token``         → register a user's access token (admin helper)

Usage::

    # Run the server (default port 9099):
    python -m sharepoint_agent.pipeline_server

    # In OpenWebUI admin → Connections → OpenAI-compatible:
    #   URL:  http://localhost:9099/v1
    #   Key:  (any non-empty string — see PIPELINE_API_KEY)
"""

from __future__ import annotations

import json
import logging
import os
import time
from typing import Optional

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse, StreamingResponse
import uvicorn

from sharepoint_agent.auth import UserCredentialStore
from sharepoint_agent.config import ENDPOINT, AGENT_ID, TENANT_ID

logger = logging.getLogger(__name__)

# ── Config ──────────────────────────────────────────────────────────
_CLIENT_ID = os.getenv("OPENWEBUI_CLIENT_ID", "")
_CLIENT_SECRET = os.getenv("OPENWEBUI_CLIENT_SECRET", "")
_API_KEY = os.getenv("PIPELINE_API_KEY", "")  # set this to restrict access

# ── App ─────────────────────────────────────────────────────────────
app = FastAPI(
    title="Agent Pipeline Server",
    description="OpenAI-compatible API wrapping the SharePoint Agent with OBO",
    version="2.1.0",
)

_credential_store: Optional[UserCredentialStore] = None

# Per-user token registry (populated via /auth/token or header forwarding)
_user_tokens: dict[str, str] = {}


@app.on_event("startup")
def _startup() -> None:
    global _credential_store
    if _CLIENT_ID and _CLIENT_SECRET:
        _credential_store = UserCredentialStore(
            tenant_id=TENANT_ID,
            client_id=_CLIENT_ID,
            client_secret=_CLIENT_SECRET,
        )
        logger.info("Pipeline server: OBO credential store initialised")
    else:
        logger.warning(
            "Pipeline server: OPENWEBUI_CLIENT_ID / OPENWEBUI_CLIENT_SECRET not set — "
            "will use DefaultAzureCredential (no per-user OBO)"
        )


# ── Models endpoint ─────────────────────────────────────────────────

_MODEL_ENTRY = {
    "id": "sharepoint-agent",
    "object": "model",
    "created": 1700000000,
    "owned_by": "sharepoint-agent-team",
    "name": "SharePoint Agent",
    "description": "Search your SharePoint documents with per-user permissions.",
}


@app.get("/")
def root():
    return {"data": [_MODEL_ENTRY]}


@app.get("/v1/models")
def list_models():
    return {"object": "list", "data": [_MODEL_ENTRY]}


# ── Token registration (admin helper) ──────────────────────────────

def _verify_api_key(authorization: str) -> None:
    """Validate the Bearer token against PIPELINE_API_KEY (if set)."""
    if not _API_KEY:
        return  # no key configured — allow all requests
    token = ""
    if authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()
    if token != _API_KEY:
        raise HTTPException(401, "Invalid or missing API key")


@app.post("/auth/token")
async def register_token(request: Request):
    """Register a user's Entra access_token.

    Body::

        {
            "user_email": "user@yourtenant.onmicrosoft.com",
            "access_token": "eyJ..."
        }

    This is a helper for scenarios where OpenWebUI doesn't forward
    OAuth tokens directly.  A webhook or script can call this endpoint
    after the user's OIDC login to deposit the token.

    Requires ``PIPELINE_API_KEY`` in the Authorization header (if set).
    """
    _verify_api_key(request.headers.get("authorization", ""))
    body = await request.json()
    email = body.get("user_email", "")
    token = body.get("access_token", "")
    if not email or not token:
        raise HTTPException(400, "user_email and access_token are required")
    _user_tokens[email.lower()] = token
    logger.info("Stored access token for %s", email)
    return {"status": "ok", "user_email": email}


# ── Chat completions ───────────────────────────────────────────────

@app.post("/v1/chat/completions")
async def chat_completions(
    request: Request,
    authorization: str = Header(default=""),
):
    _verify_api_key(authorization)
    body = await request.json()
    messages = body.get("messages", [])
    stream = body.get("stream", False)

    # ── Extract user identity ───────────────────────────────────────
    user = body.get("user", {})
    if isinstance(user, str):
        user = {"id": user, "email": user}

    user_id = user.get("id", "anonymous")
    user_email = user.get("email", "")

    # Try to find the user's access_token from multiple sources:
    access_token: str | None = (
        # 1. Forwarded by OpenWebUI (ENABLE_OAUTH_TOKEN_FORWARDING)
        user.get("access_token")
        # 2. Custom header from a proxy / ingress rule
        or request.headers.get("X-User-Access-Token")
        # 3. Registered via /auth/token
        or _user_tokens.get(user_email.lower(), None)
        or None
    )

    logger.info(
        "Chat request: user=%s email=%s stream=%s has_token=%s",
        user_id[:8] if len(user_id) > 8 else user_id,
        user_email,
        stream,
        bool(access_token),
    )

    # ── Resolve question ────────────────────────────────────────────
    question = ""
    for msg in reversed(messages):
        if msg.get("role") == "user":
            content = msg.get("content", "")
            if isinstance(content, list):
                for part in content:
                    if isinstance(part, dict) and part.get("type") == "text":
                        question = part.get("text", "")
                        break
            else:
                question = content
            break

    if not question:
        raise HTTPException(400, "No user message found in request")

    # ── Resolve credential ──────────────────────────────────────────
    if _credential_store:
        credential = _credential_store.get_credential(
            user_id=user_id,
            user_email=user_email,
            access_token=access_token,
        )
    else:
        from azure.identity import DefaultAzureCredential

        credential = DefaultAzureCredential()

    # ── Call agent ──────────────────────────────────────────────────
    try:
        answer = _ask_agent(credential, question)
    except PermissionError as exc:
        answer = (
            "I couldn't authenticate on your behalf. "
            "Please sign out and sign back in, or contact IT.\n\n"
            f"Detail: {exc}"
        )
    except Exception:
        logger.exception("Agent call failed")
        answer = "Sorry, something went wrong while searching SharePoint. Please try again."

    # ── Return response ─────────────────────────────────────────────
    if stream:
        return StreamingResponse(
            _stream_response(answer),
            media_type="text/event-stream",
        )

    return {
        "id": f"chatcmpl-sp-{int(time.time())}",
        "object": "chat.completion",
        "created": int(time.time()),
        "model": "sharepoint-agent",
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": answer},
                "finish_reason": "stop",
            }
        ],
        "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
    }


# ── Agent helper ────────────────────────────────────────────────────

def _ask_agent(credential, question: str) -> str:
    """Thread → message → run → extract answer → cleanup."""
    from azure.ai.projects import AIProjectClient

    client = AIProjectClient(endpoint=ENDPOINT, credential=credential)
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
            logger.error("Run %s status=%s error=%s", run.id, run.status, run.last_error)
            return "The agent could not complete your request. Please try again later."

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
            pass


# ── Streaming helper ────────────────────────────────────────────────

async def _stream_response(text: str):
    """Emit *text* as Server-Sent Events in OpenAI streaming format."""
    chunk_id = f"chatcmpl-sp-{int(time.time())}"
    chunk_size = 30  # characters per SSE event

    for i in range(0, len(text), chunk_size):
        data = {
            "id": chunk_id,
            "object": "chat.completion.chunk",
            "created": int(time.time()),
            "model": "sharepoint-agent",
            "choices": [
                {"index": 0, "delta": {"content": text[i : i + chunk_size]}, "finish_reason": None}
            ],
        }
        yield f"data: {json.dumps(data)}\n\n"

    # Final stop event
    data = {
        "id": chunk_id,
        "object": "chat.completion.chunk",
        "created": int(time.time()),
        "model": "sharepoint-agent",
        "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}],
    }
    yield f"data: {json.dumps(data)}\n\n"
    yield "data: [DONE]\n\n"


# ── CLI entry-point ─────────────────────────────────────────────────

def main() -> None:
    """``sp-pipeline`` CLI."""
    port = int(os.getenv("PIPELINE_PORT", "9099"))
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    logger.info("Starting Agent Pipeline Server on port %d", port)
    uvicorn.run(app, host="0.0.0.0", port=port)


if __name__ == "__main__":
    main()
