# Human-in-the-loop approval tool for the demo agent.
#
# This is the only tool in the demo that uses LangGraph's `interrupt()` to
# genuinely PAUSE the graph mid-run and wait for a human decision, as opposed
# to the deterministic-click flows (counter / cart / food) that route through
# ActionMiddleware without ever suspending.
#
# How the pause + resume travels over AG-UI:
#   1. The model calls `request_approval(...)`. Inside the tools node the tool
#      calls `interrupt(payload)`, which raises a GraphInterrupt and suspends
#      the run on the checkpointer (serve.py patches a MemorySaver, keyed by
#      the client's stable thread_id).
#   2. `ag_ui_langgraph` surfaces the pause as a CUSTOM AG-UI event named
#      `on_interrupt` whose `value` is exactly the `payload` below, then ends
#      the run. The Flutter client renders an approval card from that payload.
#   3. The user taps Approve / Reject. The client sends the decision back as
#      `forwarded_props.command.resume`; the adapter resumes the graph with
#      `Command(resume=<decision>)`. The tool body re-executes from the top and
#      this time `interrupt(...)` RETURNS that decision instead of pausing.
#
# Because the body re-runs on resume, keep everything before `interrupt()`
# side-effect free — only act on the decision AFTER the interrupt returns.

from typing import Any

from langchain.tools import tool
from langgraph.types import interrupt


@tool
def request_approval(action: str) -> str:
    """Pause and ask the human to approve a sensitive action before doing it.

    Call this for anything consequential or irreversible — sending money,
    deleting data, placing a real order, sharing something externally. Do NOT
    perform the action yourself; this tool is the gate. `action` is a short,
    human-readable description of what will happen if approved, e.g.
    "Transfer $500 to Alice" or "Delete all todos". The run suspends until the
    user taps Approve or Reject in the UI, then this tool reports the outcome
    and you should confirm it to the user in one short sentence.
    """
    # `value` becomes the AG-UI `on_interrupt` event payload the client renders.
    decision: Any = interrupt(
        {
            "type": "approval",
            "action": action,
            "question": f"Approve this action?\n\n{action}",
            "approveLabel": "Approve",
            "rejectLabel": "Reject",
        }
    )

    # The client resumes with {"approved": true|false}. Tolerate a bare bool or
    # string too, so the tool is robust to other AG-UI consumers.
    if isinstance(decision, dict):
        approved = bool(decision.get("approved"))
    elif isinstance(decision, str):
        approved = decision.strip().lower() in {"true", "yes", "approve", "approved"}
    else:
        approved = bool(decision)

    if approved:
        return f"Approved by the user. Completed: {action}."
    return f"Rejected by the user. Did NOT perform: {action}."


approval_tools = [request_approval]
