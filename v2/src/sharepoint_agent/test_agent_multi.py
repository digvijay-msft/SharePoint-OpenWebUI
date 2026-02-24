"""
test_agent_multi — Run several questions and report tool-invocation status.

A quick smoke-test to confirm the SharePoint Grounding tool fires
consistently across different query types.
"""

from azure.identity import DefaultAzureCredential
from azure.ai.projects import AIProjectClient

from sharepoint_agent.config import ENDPOINT, AGENT_ID

QUESTIONS: list[str] = [
    "What does the AI policy say about academic integrity?",
    "Who is responsible for AI governance according to the policy?",
    "What is the JISC AI maturity model?",
]


def main() -> None:
    credential = DefaultAzureCredential()
    client = AIProjectClient(endpoint=ENDPOINT, credential=credential)

    passed = 0
    for i, question in enumerate(QUESTIONS, 1):
        print(f"\n{'=' * 60}")
        print(f"QUESTION {i}: {question}")
        print("=" * 60)

        thread = client.agents.threads.create()
        client.agents.messages.create(
            thread_id=thread.id, role="user", content=question,
        )
        run = client.agents.runs.create_and_process(
            thread_id=thread.id, agent_id=AGENT_ID,
        )

        # ── Check steps ────────────────────────────────────────────
        tool_called = False
        for step in client.agents.run_steps.list(
            thread_id=thread.id, run_id=run.id,
        ):
            if step.type == "tool_calls":
                tool_called = True
                details = step.step_details
                tool_calls = (
                    details.get("tool_calls", [])
                    if isinstance(details, dict)
                    else getattr(details, "tool_calls", [])
                )
                for tc in tool_calls:
                    tc_type = tc.get("type", "unknown") if isinstance(tc, dict) else getattr(tc, "type", "unknown")
                    print(f"  TOOL: {tc_type}")

        status = "YES" if tool_called else "NO"
        print(f"  Tool invoked: {status}")
        if tool_called:
            passed += 1

        # ── First assistant message (truncated) ────────────────────
        for m in client.agents.messages.list(thread_id=thread.id):
            if m.role == "assistant":
                for block in m.content:
                    text_val = ""
                    if isinstance(block, dict) and block.get("type") == "text":
                        text_val = block["text"]["value"]
                    elif hasattr(block, "text"):
                        text_val = getattr(block.text, "value", str(block))
                    else:
                        text_val = str(block)
                    print(f"  Response: {text_val[:200]}...")
                break

        client.agents.threads.delete(thread_id=thread.id)

    print(f"\n{'=' * 60}")
    print(f"Results: {passed}/{len(QUESTIONS)} queries invoked the tool.")
    if passed == len(QUESTIONS):
        print("All tests passed.")
    else:
        print("WARN: Some queries did NOT invoke the SharePoint Grounding tool.")


if __name__ == "__main__":
    main()
