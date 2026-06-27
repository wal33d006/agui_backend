# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

# Backend — LangGraph agents served over AG-UI

Standalone FastAPI process (no Node, no frontend in this repo) that wraps a LangGraph
`create_agent()` graph and exposes **one** agent at a time over the [AG-UI](https://docs.copilotkit.ai)
protocol on `:8123` (HTTP/SSE). The client is an AG-UI consumer — in practice a Flutter
app and/or a CopilotKit frontend living in a sibling repo.

## Commands

Run everything from `agent/` (that's where `pyproject.toml` and `langgraph.json` live):

```bash
cd agent
uv sync                              # install deps (lockfile-driven)
uv sync --no-dev                     # production install (matches Dockerfile)
OPENAI_API_KEY=sk-... uv run python serve.py   # serve selected agent on :8123 via AG-UI
AGENT=minimal uv run python serve.py # serve a different agent (see "Which agent")
uv run langgraph dev                 # LangGraph Studio dev server — graph debugging only, no AG-UI endpoint
uv lock --upgrade-package <name>     # bump a single dep
```

Docker (from repo root): `docker compose up --build` → agent on `${AGENT_PORT:-8123}`,
health at `/health`. There are no Python unit tests in this repo; `docker-compose.test.yml`
references a parent showcase repo (paths like `../docker/Dockerfile.agent`) and is **not**
runnable standalone — treat it as reference only.

## Multi-agent architecture (the key concept)

This repo holds several fully-isolated agents under `agent/src/<name>/`. `serve.py` exposes
exactly **one**, chosen at startup by the `AGENT` env var (default `demo`):

| `AGENT` | Module | Purpose |
| --- | --- | --- |
| `demo` (default) | `src.demo.agent` | Tools-showcase agent — flights, todos, charts, A2UI, counter, cart, food ordering, human-in-the-loop approval |
| `minimal` | `src.minimal.agent` | One tool (`add_numbers`), CopilotKitMiddleware only — for observing raw AG-UI events |

**Strict isolation rule** (stated in each agent's `agent.py`): a module under `src/<name>/`
must NOT import from another agent's package. Each agent owns its `agent.py` (the graph),
`state.py` (state schema), `prompt.py`, and tools. If you want to share code across agents,
the abstraction is wrong — don't reach across the boundary.

Every agent module exposes a module-level `graph = create_agent(...)`. `serve.py` imports it
by string, and `langgraph.json` registers them by path (`./src/<name>/agent.py:graph`).

## The demo graph

`src/demo/agent.py` composes one `create_agent(...)`:

- **Model** — `ChatOpenAI(model="gpt-4.1", model_kwargs={"parallel_tool_calls": False})`.
  If `LITELLM_BASE_URL` is set, calls route through a LiteLLM proxy via `base_url`; otherwise
  straight to OpenAI. Tool calls are deliberately serialized because A2UI streaming assumes one
  tool at a time.
- **Tools** — `query_data`, `*todo_tools`, `*counter_tools`, `*cart_tools`, `*food_tools`,
  `*approval_tools`, `generate_a2ui`, `search_flights`, `get_user`, `get_button`, `build_counter`.
- **State** — `DemoAgentState` in `src/demo/state.py` extends `langchain.agents.AgentState`.
  Adds `todos`, plus `NotRequired` mirrored fields: `counter`, `cart`, `food_cart`,
  `selected_restaurant_id`, and the two action-routing slots `pending_action` /
  `action_tool_pending` (see below). The client mirrors state read-only and echoes it back each
  turn, so the **backend stays the source of truth** across stateless runs.
- **Middleware** (order matters) — `ActionMiddleware()`, then `CopilotKitMiddleware()`, then
  `StateStreamingMiddleware(StateItem(state_key="todos", tool="manage_todos", tool_argument="todos"))`.
  The streamer pipes partial tool args into `state.todos` *during* generation so the UI animates.

## UI clicks → tools: ActionMiddleware + the pending_action override

Deterministic UI taps (increment, toggle cart item, select restaurant, …) are handled WITHOUT
invoking the LLM. The mechanism spans two files:

1. **`serve.py`** — the client packs a tap into `forwarded_props.pending_action`.
   `_ForwardedActionAGUIAgent` overrides `langgraph_default_merge_state` to let the *current*
   `forwarded_props.pending_action` win over the client's *previous* mirrored value (which
   ag_ui_langgraph would otherwise prefer), so a fresh click is never lost.
2. **`src/demo/action_middleware.py`** — its `before_model` hook reads `state["pending_action"]`,
   looks the action name up in `ACTION_TOOL_MAP`, injects a synthetic `AIMessage` carrying a
   `tool_call` to the matching internal tool, sets `action_tool_pending=True`, clears
   `pending_action`, and returns `jump_to: "tools"`. After the tool runs, the next `before_model`
   tick sees `action_tool_pending` and returns `jump_to: "end"` — so the model is never called.

Routing through the real tools node means `ag_ui_langgraph` emits the standard
`TOOL_CALL_START/ARGS/END/RESULT` events for free, and one `Command` in the tool body does state
mutation + A2UI refresh + event emission. The same tool works from chat ("set the counter to 7")
and from clicks. **To add a silent UI action:** add a `@tool`, register it in `tools=[…]`, and add
a `"actionName": "tool_name"` entry to `ACTION_TOOL_MAP`. The action's `context` becomes the tool args.

## Human-in-the-loop: true `interrupt()` / resume (the approval flow)

Distinct from the click→tool path above: `src/demo/approval.py` (`request_approval`)
is the **only** tool that genuinely PAUSES the graph mid-run with LangGraph's
`interrupt(payload)`, instead of short-circuiting before the model. Use it for
consequential/irreversible actions (the prompt instructs the model to gate those
through it and do nothing else).

The pause/resume travels over AG-UI with **no custom serve.py wiring** — the
`ag_ui_langgraph` adapter handles both directions:

1. The tool calls `interrupt({...})` → raises `GraphInterrupt`, suspending the run on
   the checkpointer (keyed by the client's stable `thread_id`).
2. The adapter surfaces the pause as a **`CUSTOM` event named `on_interrupt`** whose
   `value` is exactly the dict passed to `interrupt(...)`, then ends the run.
3. The client renders an approval card from that payload and sends the decision back
   as **`forwarded_props.command.resume`**; the adapter resumes via `Command(resume=…)`.
4. The tool body **re-executes from the top** on resume, and this time `interrupt(...)`
   *returns* the decision instead of pausing — so keep everything before the
   `interrupt()` call side-effect free, and act only on the returned value.

The resume decision is `{"approved": true|false}` (the tool also tolerates a bare
bool/string). **Requires a checkpointer** — `serve.py`'s in-process `MemorySaver`
is enough for a single process, but resume won't survive restarts or span multiple
workers; switch to a persistent checkpointer there for production. To add another
HITL gate: write a `@tool` that calls `interrupt(payload)`, register it in `tools=[…]`,
and have the client render whatever `payload` shape you choose.

## A2UI from the backend side

A2UI surfaces are rendered against a frontend catalog (`copilotkit://app-dashboard-catalog`).
Two styles, both in `src/demo/`:

- **Fixed schema** — load a JSON schema from `src/demo/a2ui/schemas/*.json` once at import time,
  then `a2ui.render([create_surface, update_components(SCHEMA), update_data_model(data)])`.
  Examples: `a2ui_fixed_schema.py` (`search_flights`), `a2ui/user_profile_fixed_schema.py`,
  `a2ui/counter_fixed_schema.py`, `cart.py`, `food.py`. Tool docstrings carry prompt guidance for
  the LLM — keep them prose-shaped.
- **Dynamic schema** — `a2ui_dynamic_schema.py` (`generate_a2ui`) spins up a secondary `ChatOpenAI`
  with a structured `render_a2ui` tool that picks the component tree at runtime. Output is returned
  as `a2ui_operations`, which `CopilotKitMiddleware` detects and streams.

To add a component: register it in the frontend catalog first, then reference it from a new JSON
schema (fixed) or it becomes available to the dynamic LLM automatically.

## Adding a tool

1. Define `@tool` in a file under the agent's package (e.g. `src/demo/`). Mutating shared state →
   return `Command(update={...})`; producing a value → return it. Use `ToolRuntime` for
   `runtime.state` / `runtime.tool_call_id`.
2. Add it to the `tools=[...]` list in that agent's `agent.py`.
3. New state key → add the field to that agent's `state.py` (use `NotRequired` if it should be
   mirrored without breaking fresh threads).
4. Add a one-line usage hint to the agent's `prompt.py`, matching the existing tool-category shape.
5. Silent UI action → also wire `ACTION_TOOL_MAP` (see ActionMiddleware above).

## Serving internals

`serve.py` patches a `MemorySaver` checkpointer onto the graph because `create_agent()` graphs ship
without one outside LangGraph Platform. If you switch to a persistent checkpointer (Postgres/SQLite),
do it there — `langgraph dev` provides its own. CORS allow-origins come from `CORS_ORIGINS`
(default `*`).

`query.py` reads `db.csv` at **import time**, not per call — LangGraph Cloud sandboxes tool execution
and file I/O at call time can fail. Keep that pattern for any fixture-loading tool.

## Environment

Set in `agent/.env` (read by `serve.py` and, per `langgraph.json`, from `../.env` for `langgraph dev`):

| Var | Required | Purpose |
| --- | --- | --- |
| `OPENAI_API_KEY` | Yes | LLM access (any sentinel works against aimock). |
| `AGENT` | No | Which agent `serve.py` exposes. Defaults to `demo`. |
| `LITELLM_BASE_URL` | No | Proxy OpenAI calls through LiteLLM. |
| `LANGSMITH_API_KEY` | No | Tracing. |
| `AGENT_PORT` | No | Defaults to `8123`. |
| `CORS_ORIGINS` | No | Comma-separated; defaults to `*`. Tighten in production. |

## Tech stack

Python 3.12 · uv · `langchain==1.2.15` · `langgraph==1.1.6` · `langchain-openai` ·
`langchain-anthropic` (installed, not wired) · `copilotkit==0.1.87`
(`CopilotKitMiddleware`, `StateStreamingMiddleware`, `a2ui`, `LangGraphAGUIAgent`) ·
`ag-ui-langgraph` (`add_langgraph_fastapi_endpoint`) · FastAPI · uvicorn.
</content>
</invoke>
