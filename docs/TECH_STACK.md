# Tech stack

- `backend/`: FastAPI, with a router for each part of the API. Every API operation has an `operation_id`, a one-line docstring and no optional inputs. Paying a claim is a separate operation that takes the amount. The policy wording and the claims manual are served by numbered section, never whole.
  - The database is Supabase (Postgres) when `DATABASE_URL` is in the backend's environment, and SQLite when it isn't. `npm run dev` passes `.env` to the backend, and the tests never do.
  - Queries are SQLAlchemy Core, written once for both. On Postgres, all our tables are in the schema `undercover`, set as the connection's `search_path`.
  - `agent_service.py` calls the agent's service after a sign-off, at `UNDERCOVER_AGENT` or `http://127.0.0.1:8002`.
- `agent/`: two agents on OpenRouter. The claim agent is a hand-written LangGraph graph, and the queue agent is LangChain's `create_agent` with its middleware. No other agent framework.
  - The modules: `api.py` (the backend's API), `tools.py` (every tool), `harness.py` (the model and the two agents), `service.py` (the agent's web service) and `__main__.py` (the command).
  - The claim agent, `harness.claim_graph(model, checkpointer)`, works one claim on a thread of its own. Its nodes are `agent` (the model), `tools`, `check` (reads where the claim stands from the backend), `approval` (waits for a sign-off with `interrupt()`) and `pay`.
    - It saves its state after every step with LangGraph's `PostgresSaver`, in the same Supabase database, with `durability="sync"`. It is synchronous, because async Postgres connections don't work with Windows' default event loop.
    - Model calls are retried with LangChain's `with_retry`, and backend calls with a `RetryPolicy` on the nodes. `ToolNode` returns refusals to the model and records each result. A claim gets at most 30 model calls, restarts included.
  - The queue agent, `harness.run_queue(cap, model, claims)`, plans a run as a to-do list with LangChain's `TodoListMiddleware` and hands each claim to the claim agent. Its tools read the run's state through `context_schema=RunContext` and `ToolRuntime`. Its middleware retries model calls (`ModelRetryMiddleware`), saves each to-do list (`ShowProgress`) and checks for missed claims before it finishes (`MissedClaimsCheck`).
  - The service is FastAPI on port 8002, with one operation, `POST /claims/{claim_id}/resume`. `npm run dev` starts it.
  - The agents reach claims, the documents and their instructions only through the backend's API. The checkpointer's tables are the only ones they use themselves.
  - Every claim is traced in Langfuse, in a session named `<claim id>-<thread id>`, when Langfuse's keys are set.
  - They use `z-ai/glm-5.3-flash` with low reasoning effort by default, or the model in the environment variable `MODEL_NAME` if set, such as `openrouter/free`. They skip the OpenRouter providers listed in `OPENROUTER_IGNORE`, which is `wafer` when not set.
- Connections: Supabase's free plan allows 15 at once through the session pooler, across every process. The backend uses at most 4, and the service and a run 1 each.
- `dashboard/`: React, Vite and TypeScript, with `react-markdown` to show the agent's instructions.
- `e2e/`: Playwright tests.
- `data/`: the business data the backend starts from. The agent never sees `data/evals/`, which holds the answer key.

Python 3.12 with uv, all in the root `pyproject.toml`. Node 26. `.env` holds `OPENROUTER_API_KEY`, `DATABASE_URL` (Supabase's session pooler) and Langfuse's `LANGFUSE_SECRET_KEY`, `LANGFUSE_PUBLIC_KEY` and `LANGFUSE_BASE_URL`. `MODEL_NAME`, `OPENROUTER_IGNORE` and `UNDERCOVER_AGENT` can also go there.
