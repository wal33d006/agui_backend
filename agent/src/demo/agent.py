# Demo agent graph.
#
# Composes the demo agent's tools, state schema, middleware, and system
# prompt into a single LangGraph `create_agent()` graph. Exposed as `graph`
# so serve.py (or langgraph dev) can import it directly.
#
# Strict isolation rule: this module must NOT import from src.food_discovery.
# If you find yourself wanting cross-agent imports, the abstraction is wrong.

import os

from copilotkit import CopilotKitMiddleware, StateStreamingMiddleware, StateItem
from langchain.agents import create_agent
from langchain_openai import ChatOpenAI

from src.demo.a2ui_dynamic_schema import generate_a2ui
from src.demo.a2ui_fixed_schema import search_flights
from src.demo.a2ui.user_profile_fixed_schema import get_user, get_button
from src.demo.a2ui.counter_fixed_schema import build_counter
from src.demo.action_middleware import ActionMiddleware
from src.demo.approval import approval_tools
from src.demo.prompt import DEMO_SYSTEM_PROMPT
from src.demo.query import query_data
from src.demo.state import DemoAgentState
from src.demo.todos import todo_tools
from src.demo.counter import counter_tools
from src.demo.cart import cart_tools
from src.demo.food import food_tools

LITELLM_BASE_URL = os.getenv("LITELLM_BASE_URL")

_model = ChatOpenAI(
    model="gpt-4.1",
    model_kwargs={"parallel_tool_calls": False},
    **({"base_url": LITELLM_BASE_URL} if LITELLM_BASE_URL else {}),
)

graph = create_agent(
    model=_model,
    tools=[query_data, *todo_tools, *counter_tools, *cart_tools, *food_tools, *approval_tools, generate_a2ui, search_flights, get_user, get_button, build_counter],
    middleware=[
        # ActionMiddleware first so deterministic UI actions (increment /
        # decrement) short-circuit the model before CopilotKit injects any
        # frontend tool list. Returns `jump_to: "end"` after handling, so
        # the LLM is never invoked for a click.
        ActionMiddleware(),
        CopilotKitMiddleware(),
        StateStreamingMiddleware(
            StateItem(state_key="todos", tool="manage_todos", tool_argument="todos")
        ),
    ],
    state_schema=DemoAgentState,
    system_prompt=DEMO_SYSTEM_PROMPT,
)
