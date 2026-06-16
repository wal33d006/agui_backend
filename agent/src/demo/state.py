# Demo agent state schema.
#
# Lives alongside the demo agent's tools so the contract is one folder.
# This state is independent of any other agent's state — each agent under
# src/<name>/ has its own state schema.

from typing import Any, Optional

from langchain.agents import AgentState as BaseAgentState
from typing_extensions import NotRequired

from src.demo.todos import Todo


class DemoAgentState(BaseAgentState):
    todos: list[Todo]

    # Shared with the client via STATE_SNAPSHOT / STATE_DELTA. The client
    # round-trips it but does not mutate it; ActionMiddleware below owns
    # the write side.
    counter: NotRequired[int]

    # Out-of-band channel for UI action events. The client packs button
    # taps into `forwarded_props.pending_action`; the AGUI agent override
    # (see serve.py) promotes that into this slot for ActionMiddleware to
    # consume. Cleared back to None after handling so it never replays.
    pending_action: NotRequired[Optional[dict[str, Any]]]
