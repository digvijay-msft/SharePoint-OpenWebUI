"""
test_agent — Run a single query and dump the full step trace.

Useful for verifying that the SharePoint Grounding tool is actually
invoked (step type ``TOOL_CALLS``) before the model creates a message.
"""

from azure.identity import DefaultAzureCredential
from azure.ai.projects import AIProjectClient

from sharepoint_agent.config import ENDPOINT, AGENT_ID


def main(question: str | None = None) -> None:
    question = question or "What is the AI Policy? Search SharePoint for it."

    credential = DefaultAzureCredential()
    client = AIProjectClient(endpoint=ENDPOINT, credential=credential)

    # ── Agent info ──────────────────────────────────────────────────
    agent = client.agents.get_agent(agent_id=AGENT_ID)
    print(f"Agent : {agent.name}")
    print(f"Model : {agent.model}")
    print(f"Tools : {agent.tools}")
    print(f"Instr : {(agent.instructions or '')[:100]}...")
    print("-" * 60)

    # ── Thread → message → run ──────────────────────────────────────
    thread = client.agents.threads.create()
    print(f"Thread: {thread.id}")

    msg = client.agents.messages.create(
        thread_id=thread.id, role="user", content=question,
    )
    print(f"Msg   : {msg.id}")

    print("Running agent …")
    run = client.agents.runs.create_and_process(
        thread_id=thread.id, agent_id=AGENT_ID,
    )
    print(f"Run   : {run.id}  status={run.status}")
    if run.last_error:
        print(f"ERROR : {run.last_error}")

    # ── Steps ───────────────────────────────────────────────────────
    print("\n" + "=" * 60)
    print("RUN STEPS")
    print("=" * 60)
    for step in client.agents.run_steps.list(
        thread_id=thread.id, run_id=run.id,
    ):
        print(f"\n  Step   : {step.id}")
        print(f"  Type   : {step.type}")
        print(f"  Status : {step.status}")
        if step.step_details:
            print(f"  Details: {step.step_details}")
        if step.last_error:
            print(f"  ERROR  : {step.last_error}")

    # ── Response ────────────────────────────────────────────────────
    print("\n" + "=" * 60)
    print("RESPONSE")
    print("=" * 60)
    for m in client.agents.messages.list(thread_id=thread.id):
        if m.role == "assistant":
            for block in m.content:
                print(f"  {block}")

    client.agents.threads.delete(thread_id=thread.id)
    print("\nDone.")


if __name__ == "__main__":
    main()
