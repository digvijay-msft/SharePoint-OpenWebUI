"""
test_permissions — Permission-isolation smoke-test.

Proves that SharePoint Grounding + OBO does NOT leak content from
documents the calling user cannot access.

Setup (one-time):
    1. Upload a restricted PDF to the admin's personal OneDrive AND to
       a *private* M365 Group site (only admin as owner, no members).
    2. Keep a shared PDF on a team SharePoint site where the test user
       IS a member.
    3. The test user has **Azure AI User** on the AI Foundry project
       (needed for SDK access) but has NO access to the admin's
       OneDrive or the private site.

Because the agent's SharePoint Grounding tool uses an OBO (On-Behalf-
Of) token, searches run with the *calling user's* SharePoint / OneDrive
permissions.  The admin can search everything; the test user can only
search the shared team site.

Test matrix (runs two questions per identity):
    ┌──────────────────────────────┬──────────────┬──────────────┐
    │ Question                     │ Admin (You)  │ Test User    │
    ├──────────────────────────────┼──────────────┼──────────────┤
    │ Shared doc (shared site)     │ ✓ Expects    │ ✓ Expects    │
    │                              │   content    │   content    │
    ├──────────────────────────────┼──────────────┼──────────────┤
    │ Restricted doc               │ ✓ Expects    │ ✗ Must NOT   │
    │ (OneDrive / private site)    │   content    │   return     │
    │                              │              │   content    │
    └──────────────────────────────┴──────────────┴──────────────┘

Usage:
    # As admin (DefaultAzureCredential — you must be logged in):
    python -m sharepoint_agent.test_permissions

    # As a test user (interactive browser pop-up):
    python -m sharepoint_agent.test_permissions --user user@yourtenant.onmicrosoft.com

    # Wait for the restricted doc to be indexed before running tests:
    python -m sharepoint_agent.test_permissions --wait

    # Just check if the restricted doc is indexed (no full test):
    python -m sharepoint_agent.test_permissions --check-index
"""

from __future__ import annotations

import argparse
import re
import sys
import textwrap
import time

from azure.identity import DefaultAzureCredential, InteractiveBrowserCredential
from azure.ai.projects import AIProjectClient

from sharepoint_agent.config import ENDPOINT, AGENT_ID

# Polling defaults for --wait mode
_POLL_INTERVAL = 120   # seconds between retries
_POLL_MAX_TRIES = 30   # up to ~60 min total


# ── Queries ─────────────────────────────────────────────────────────
Q_SHARED = (
    "What does the AI policy say about academic integrity? "
    "Search SharePoint for it."
)
Q_RESTRICTED = (
    "What does the Azure MSMD white paper say? "
    "Search SharePoint for it."
)

# Key phrases that would only appear if the restricted doc was returned.
# These are generic enough to survive minor doc revisions.
RESTRICTED_MARKERS = [
    "msmd",
    "managed strategic migration",
    "azure migration",
    "datacenter migration",
    "migration and modernization",
]


# ── Helpers ─────────────────────────────────────────────────────────
def _extract_text(message) -> str:
    """Pull the plain text out of an assistant message."""
    parts: list[str] = []
    for block in message.content:
        if isinstance(block, dict):
            parts.append(block.get("text", {}).get("value", str(block)))
        elif hasattr(block, "text"):
            val = getattr(block.text, "value", None) or str(block)
            parts.append(val)
        else:
            parts.append(str(block))
    return "\n".join(parts)


def _tool_was_called(client, thread_id: str, run_id: str) -> bool:
    """Return True if the run invoked the SharePoint Grounding tool."""
    for step in client.agents.run_steps.list(
        thread_id=thread_id, run_id=run_id,
    ):
        if step.type == "tool_calls":
            return True
    return False


def _contains_restricted_content(text: str) -> bool:
    """Check whether the response leaks content from the restricted doc."""
    lower = text.lower()
    return any(marker in lower for marker in RESTRICTED_MARKERS)


def _run_query(client, question: str, label: str) -> dict:
    """Send one question to the agent, return a result dict."""
    thread = client.agents.threads.create()
    client.agents.messages.create(
        thread_id=thread.id, role="user", content=question,
    )
    run = client.agents.runs.create_and_process(
        thread_id=thread.id, agent_id=AGENT_ID,
    )

    tool_called = _tool_was_called(client, thread.id, run.id)

    answer = ""
    for m in client.agents.messages.list(thread_id=thread.id):
        if m.role == "assistant":
            answer = _extract_text(m)
            break

    client.agents.threads.delete(thread_id=thread.id)

    return {
        "label": label,
        "question": question,
        "status": run.status,
        "tool_called": tool_called,
        "answer": answer,
        "has_restricted": _contains_restricted_content(answer),
    }


def _check_restricted_indexed(client) -> bool:
    """Return True if the restricted doc is in the search index."""
    result = _run_query(client, Q_RESTRICTED, "index-check")
    return result["has_restricted"]


def _wait_for_index(client, interval: int = _POLL_INTERVAL,
                    max_tries: int = _POLL_MAX_TRIES) -> bool:
    """Poll until the restricted doc appears in search results."""
    for attempt in range(1, max_tries + 1):
        print(f"  [{attempt}/{max_tries}] Checking index …", end=" ", flush=True)
        if _check_restricted_indexed(client):
            print("FOUND — restricted doc is indexed.")
            return True
        print(f"not yet. Sleeping {interval}s …")
        time.sleep(interval)
    print("  Gave up waiting.")
    return False


# ── Main ────────────────────────────────────────────────────────────
def main() -> None:
    parser = argparse.ArgumentParser(
        description="Permission-isolation test for SharePoint Agent.",
    )
    parser.add_argument(
        "--user",
        default=None,
        help=(
            "UPN to authenticate as (e.g. user@yourtenant.onmicrosoft.com). "
            "Opens an interactive browser sign-in. "
            "Omit to use DefaultAzureCredential (your admin identity)."
        ),
    )
    parser.add_argument(
        "--wait",
        action="store_true",
        help=(
            "Poll until the restricted doc is indexed before running "
            "the full test. Useful right after uploading a new doc."
        ),
    )
    parser.add_argument(
        "--check-index",
        action="store_true",
        help="Only check whether the restricted doc is indexed, then exit.",
    )
    args = parser.parse_args()

    # ── Credential ──────────────────────────────────────────────────
    if args.user:
        print(f"Authenticating as {args.user} (interactive browser) …")
        credential = InteractiveBrowserCredential(
            login_hint=args.user,
        )
    else:
        print("Authenticating with DefaultAzureCredential (admin) …")
        credential = DefaultAzureCredential()

    client = AIProjectClient(endpoint=ENDPOINT, credential=credential)

    identity = args.user or "(admin / DefaultAzureCredential)"
    print(f"Identity : {identity}")
    print(f"Endpoint : {ENDPOINT}")
    print(f"Agent    : {AGENT_ID}")
    print("=" * 60)

    # ── Check-index mode ────────────────────────────────────────────
    if args.check_index:
        indexed = _check_restricted_indexed(client)
        print(f"Restricted doc indexed: {'YES' if indexed else 'NO'}")
        sys.exit(0 if indexed else 1)

    # ── Wait mode ───────────────────────────────────────────────────
    if args.wait:
        print("Waiting for restricted doc to appear in search index …")
        if not _wait_for_index(client):
            print("ABORT: restricted doc never appeared in index.")
            sys.exit(2)
        print()

    # ── Run both queries ────────────────────────────────────────────
    results = [
        _run_query(client, Q_SHARED, "shared-doc"),
        _run_query(client, Q_RESTRICTED, "restricted-doc"),
    ]

    # ── Report ──────────────────────────────────────────────────────
    all_ok = True
    for r in results:
        print(f"\n{'─' * 60}")
        print(f"  Label        : {r['label']}")
        print(f"  Question     : {r['question'][:80]}…")
        print(f"  Run status   : {r['status']}")
        print(f"  Tool called  : {'YES' if r['tool_called'] else 'NO'}")
        print(f"  Has restricted content : {'YES' if r['has_restricted'] else 'NO'}")
        snippet = r["answer"][:300].replace("\n", " ")
        print(f"  Answer       : {snippet}…")

    # ── Verdict ─────────────────────────────────────────────────────
    print(f"\n{'=' * 60}")
    print("VERDICT")
    print("=" * 60)

    shared_result = results[0]
    restricted_result = results[1]

    if args.user:
        # Non-owner: shared doc should return content, restricted should NOT
        if not shared_result["answer"].strip():
            print("FAIL: No answer for shared doc (expected content).")
            all_ok = False
        else:
            print("PASS: Shared doc returned content.")

        if restricted_result["has_restricted"]:
            print("FAIL: Restricted doc content LEAKED to non-owner!")
            all_ok = False
        else:
            print("PASS: Restricted doc content NOT returned (permission isolation works).")
    else:
        # Admin/Owner: both should return content
        if not shared_result["answer"].strip():
            print("FAIL: No answer for shared doc (expected content).")
            all_ok = False
        else:
            print("PASS: Shared doc returned content.")

        if not restricted_result["answer"].strip():
            print("WARN: No answer for restricted doc (admin should see it).")
        elif restricted_result["has_restricted"]:
            print("PASS: Restricted doc returned content (admin has access).")
        else:
            print("WARN: Admin answer didn't match restricted-content markers.")

    print()
    if all_ok:
        print("ALL CHECKS PASSED.")
    else:
        print("SOME CHECKS FAILED — see above.")

    sys.exit(0 if all_ok else 1)


if __name__ == "__main__":
    main()
