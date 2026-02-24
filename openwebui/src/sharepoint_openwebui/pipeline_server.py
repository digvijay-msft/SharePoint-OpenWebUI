"""
pipeline_server — OpenAI-compatible API wrapping the v1 SharePoint Agent.

Run this alongside OpenWebUI.  OpenWebUI must be configured with
``system_oauth`` auth type so it forwards the user's Entra OAuth
access_token as ``Authorization: Bearer <token>`` on every request.

Endpoints:

- ``GET  /``                    → pipeline manifest (model list)
- ``GET  /v1/models``           → model list
- ``POST /v1/chat/completions`` → chat completions (OpenAI format)

The model metadata includes ``"pipeline": {"type": "manifold"}`` so
OpenWebUI also injects ``body.user`` with the caller's identity
(name, id, email, role) for logging.

Usage::

    python -m sharepoint_openwebui.pipeline_server

    # Then in OpenWebUI Admin → Connections → OpenAI-compatible:
    #   URL:  http://localhost:9099/v1
    #   Key:  <your PIPELINE_API_KEY>
    #   auth_type: system_oauth  (set via Admin API)
"""

from __future__ import annotations

import json
import logging
import time
from typing import Optional

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import StreamingResponse
import uvicorn

from sharepoint_openwebui.auth import PassthroughCredential
from sharepoint_openwebui.config import (
    ENDPOINT,
    AGENT_ID,
    PIPELINE_PORT,
    PIPELINE_API_KEY,
)

logger = logging.getLogger(__name__)

app = FastAPI(
    title="Agent Pipeline Server",
    description="OpenAI-compatible API wrapping the SharePoint Agent",
    version="2.0.0",
)


@app.on_event("startup")
def _startup() -> None:
    logger.info(
        "Pipeline server ready (direct token pass-through to AI Foundry)"
    )


# ── Models ──────────────────────────────────────────────────────────

_MODEL = {
    "id": "sharepoint-agent",
    "object": "model",
    "created": 1700000000,
    "owned_by": "sharepoint-agent-team",
    "name": "SharePoint Agent",
    "description": "Search your SharePoint documents with per-user permissions.",
    # "pipeline" flag tells OpenWebUI to inject body.user = { name, id, email, role }
    "pipeline": {"type": "manifold"},
}


@app.get("/")
def root():
    return {"data": [_MODEL]}


@app.get("/v1/models")
def list_models():
    return {"object": "list", "data": [_MODEL]}


@app.get("/models")
def list_models_alt():
    """Some OpenWebUI versions probe /models without /v1 prefix."""
    return {"object": "list", "data": [_MODEL]}


# ── Pipeline filter stubs ───────────────────────────────────────────
# OpenWebUI sends filter requests as {"user": {...}, "body": {payload}}
# and expects the filter to return just the inner payload (body) back.
# We pass it through unchanged.

@app.post("/v1/{pipeline_id}/filter/inlet")
@app.post("/{pipeline_id}/filter/inlet")
async def filter_inlet(pipeline_id: str, request: Request):
    """Pre-processing filter — pass through unchanged."""
    data = await request.json()
    return data.get("body", data)


@app.post("/v1/{pipeline_id}/filter/outlet")
@app.post("/{pipeline_id}/filter/outlet")
async def filter_outlet(pipeline_id: str, request: Request):
    """Post-processing filter — pass through unchanged."""
    data = await request.json()
    return data.get("body", data)


# ── Helpers ─────────────────────────────────────────────────────────

def _extract_bearer_token(request: Request) -> Optional[str]:
    """Extract the OAuth access_token from the Authorization header.

    OpenWebUI's ``system_oauth`` auth type sends::

        Authorization: Bearer <user's Entra OAuth access_token>

    Returns ``None`` if the header is missing or contains only the
    static pipeline API key (which is not an OAuth token).
    """
    auth = request.headers.get("authorization", "")
    if not auth.lower().startswith("bearer "):
        return None
    token = auth[7:].strip()
    # Ignore the static pipeline API key — it's not an OAuth token
    if token == PIPELINE_API_KEY:
        return None
    # OAuth JWTs are always >100 chars; reject obviously short values
    if len(token) < 100:
        return None
    return token


def _extract_user_info(body: dict) -> tuple[str, str]:
    """Extract (user_id, user_email) from the request body.

    OpenWebUI injects ``body.user`` for models with the ``pipeline`` flag.
    """
    user = body.get("user", {})
    if isinstance(user, str):
        return user, ""
    return user.get("id", "anonymous"), user.get("email", "")


# ── Chat completions ───────────────────────────────────────────────

@app.post("/v1/chat/completions")
@app.post("/chat/completions")
async def chat_completions(request: Request):
    body = await request.json()
    messages = body.get("messages", [])
    stream = body.get("stream", False)

    user_id, user_email = _extract_user_info(body)

    # ── Extract the per-user OAuth token from the Authorization header
    access_token = _extract_bearer_token(request)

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
        raise HTTPException(400, "No user message found")

    # ── Resolve credential ──────────────────────────────────────────
    if not access_token:
        raise HTTPException(
            401,
            "No OAuth access_token received. "
            "Ensure the OpenWebUI connection uses auth_type: system_oauth "
            "and the user signed in via Entra ID (not a local account).",
        )

    # The access_token already has aud=https://ai.azure.com — issued
    # directly by Azure AD during the user's OIDC login.  No OBO needed.
    credential = PassthroughCredential(access_token)

    # ── Call agent ──────────────────────────────────────────────────
    try:
        answer = _ask_agent(credential, question)
    except PermissionError as exc:
        logger.error("Auth failed for %s: %s", user_email, exc)
        answer = (
            "I couldn't authenticate on your behalf. "
            "Please sign out of OpenWebUI and sign back in, "
            "or contact your IT administrator.\n\n"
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

def _resolve_annotations(client, text_value: str, annotations) -> str:
    """Replace raw citation markers (e.g. [3:1†source]) with real filenames/URLs."""
    if not annotations:
        return text_value

    from azure.ai.agents.models import (
        MessageTextFileCitationAnnotation,
        MessageTextUrlCitationAnnotation,
    )

    # Sort reverse by start_index so replacements don't shift positions
    sorted_anns = sorted(
        annotations,
        key=lambda a: getattr(a, "start_index", 0) or 0,
        reverse=True,
    )
    citation_list = []  # (index, label, url_or_quote)

    for i, ann in enumerate(sorted_anns, 1):
        marker = getattr(ann, "text", "")
        logger.info("Annotation %d: type=%s marker=%r", i, type(ann).__name__, marker[:80] if marker else "")

        if isinstance(ann, MessageTextUrlCitationAnnotation):
            url_cite = getattr(ann, "url_citation", None)
            url = getattr(url_cite, "url", "") if url_cite else ""
            title = getattr(url_cite, "title", "") if url_cite else ""
            label = title or url or "source"
            if url:
                replacement = f" [[{label}]]({url})"
            else:
                replacement = f" [{label}]"
            citation_list.append((label, url))

        elif isinstance(ann, MessageTextFileCitationAnnotation):
            file_cite = getattr(ann, "file_citation", None)
            file_id = getattr(file_cite, "file_id", "") if file_cite else ""
            filename = "source"
            if file_id:
                try:
                    file_info = client.agents.files.get(file_id=file_id)
                    filename = getattr(file_info, "filename", "source") or "source"
                except Exception:
                    pass
            replacement = f" [{filename}]"
            citation_list.append((filename, ""))
        else:
            continue

        if marker and marker in text_value:
            text_value = text_value.replace(marker, replacement)

    return text_value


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

        # Log run steps (debug-level) to confirm SharePoint grounding was invoked
        try:
            for step in client.agents.run_steps.list(thread_id=thread.id, run_id=run.id):
                logger.debug("Step type=%s status=%s", step.type, step.status)
        except Exception:
            pass

        for msg in client.agents.messages.list(thread_id=thread.id):
            if msg.role == "assistant":
                parts = []
                for block in msg.content:
                    if hasattr(block, "text") and hasattr(block.text, "value"):
                        raw = block.text.value
                        annotations = getattr(block.text, "annotations", None)
                        logger.debug("Annotations count=%d",
                                     len(annotations) if annotations else 0)
                        parts.append(_resolve_annotations(client, raw, annotations))
                    else:
                        parts.append(str(block))
                return "\n".join(parts) if parts else "No response from the agent."

        return "No response from the agent."
    finally:
        try:
            client.agents.threads.delete(thread_id=thread.id)
        except Exception:
            pass


# ── Streaming ───────────────────────────────────────────────────────

async def _stream_response(text: str):
    """Emit *text* as SSE in OpenAI streaming format."""
    chunk_id = f"chatcmpl-sp-{int(time.time())}"
    chunk_size = 40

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

    data = {
        "id": chunk_id,
        "object": "chat.completion.chunk",
        "created": int(time.time()),
        "model": "sharepoint-agent",
        "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}],
    }
    yield f"data: {json.dumps(data)}\n\n"
    yield "data: [DONE]\n\n"


# ── CLI ─────────────────────────────────────────────────────────────

def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    logger.info("Starting Agent Pipeline Server on port %d", PIPELINE_PORT)
    logger.info("  Endpoint : %s", ENDPOINT)
    logger.info("  Agent    : %s", AGENT_ID)
    logger.info("  Auth     : direct token pass-through (no OBO)")
    uvicorn.run(app, host="0.0.0.0", port=PIPELINE_PORT)


if __name__ == "__main__":
    main()
