# agui-backend

A Python LangGraph agent served by FastAPI over the [AG-UI](https://docs.copilotkit.ai) protocol.
It exposes a graph on `:8123` for any AG-UI client (e.g. a CopilotKit frontend) over HTTP/SSE.

## Layout

```
agent/
  serve.py            FastAPI server exposing the AG-UI endpoint on :8123
  langgraph.json      Registers the graphs for LangGraph Studio
  pyproject.toml      uv-managed dependencies
  src/
    demo/             CopilotKit tools showcase: todos, query, A2UI (default)
    minimal/          Bare-bones single-tool agent for observing raw AG-UI events
Dockerfile            python:3.12-slim + uv sync --no-dev
docker-compose.yml    Runs the agent on ${AGENT_PORT:-8123}
fixtures/             aimock responses for tests
```

## Which agent is served

`serve.py` serves one agent, selected via the `AGENT` env var:

| `AGENT` | Module | Purpose |
| --- | --- | --- |
| `demo` (default) | `src.demo.agent` | CopilotKit tools-showcase agent |
| `minimal` | `src.minimal.agent` | Bare-bones agent for raw AG-UI events |

## Run with Docker

Requires Docker and an OpenAI API key.

```bash
echo "OPENAI_API_KEY=sk-..." > .env
docker compose up --build
```

The agent is served at http://localhost:8123.

## Run locally

Requires Python 3.12+ and [uv](https://docs.astral.sh/uv/).

```bash
cd agent
uv sync
OPENAI_API_KEY=sk-... uv run python serve.py
```

Serves the agent at http://localhost:8123 (`/health` for a status check).

For visual graph debugging in LangGraph Studio (no AG-UI endpoint):

```bash
cd agent
uv run langgraph dev
```

## Environment

Set in `.env`:

| Var | Required | Purpose |
| --- | --- | --- |
| `OPENAI_API_KEY` | Yes | LLM access (use any sentinel for aimock tests). |
| `AGENT` | No | Which agent to serve. Defaults to `demo`. |
| `LITELLM_BASE_URL` | No | Proxy OpenAI calls through LiteLLM. |
| `LANGSMITH_API_KEY` | No | Tracing. |
| `AGENT_PORT` | No | Defaults to `8123`. |
| `CORS_ORIGINS` | No | Comma-separated; defaults to `*`. |

See `CLAUDE.md` for the graph internals, tools, and how to add a new tool.
