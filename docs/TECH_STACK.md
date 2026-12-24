# Tech stack

- `backend/`: FastAPI, with a router for each part of the API. Every API operation has an `operation_id`, a one-line docstring and no optional inputs. Paying a claim is a separate operation that takes the amount. The policy wording and the claims manual are served by numbered section, never whole.
  - The database is Supabase (Postgres) when `DATABASE_URL` is in the backend's environment, and SQLite when it isn't. `npm run dev` passes `.env` to the backend, and the tests never do.
  - Queries are SQLAlchemy Core, written once for both. On Postgres, all our tables are in the schema `undercover`, set as the connection's `search_path`.
  - `agent_service.py` calls the agent's service, at `UNDERCOVER_AGENT` or `http://127.0.0.1:8002`: after a sign-off, and to start a dispatch or an evaluation.
  - `runs.py` keeps the dispatches, `work.py` the time and cost of each claim, and `evaluations.py` the evaluations, scored by the plain functions in `scoring.py`.
- `agent/`: the claim agent, on OpenRouter, and a dispatcher with no model. Both are hand-written LangGraph graphs. No other agent framework.
  - The modules: `api.py` (the backend's API), `tools.py` (every tool), `harness.py` (the model and the claim agent), `dispatcher.py` (working many claims at once), `service.py` (the agent's web service) and `__main__.py` (the command).
  - The claim agent, `harness.claim_graph`, works one claim on a thread of its own. Its nodes are `agent` (the model), `tools`, `check` (reads where the claim stands from the backend), `approval` (waits for a sign-off with `interrupt()`) and `pay`.
    - It saves its state after every step with LangGraph's `PostgresSaver`, in the same Supabase database, with `durability="sync"`. It is synchronous, because async Postgres connections don't work with Windows' default event loop.
    - Model calls are retried with LangChain's `with_retry`, and backend calls with a `RetryPolicy` on the nodes. `ToolNode` returns refusals to the model and records each result. A claim gets at most 30 model calls, restarts included.
  - The dispatcher, `dispatcher.work_run(run, claims)`, sends each claim to a worker with `Send`, and `max_concurrency` keeps to N. Its `RetryPolicy` waits out rate limits and timeouts, and its `error_handler` leaves a claim for the next dispatch when the waits run out. It needs LangGraph 1.2.21 or later. It works evaluations too.
  - The service is FastAPI on port 8002, with three operations: `POST /claims/{claim_id}/resume`, `POST /dispatches` and `POST /evaluations`. It works one dispatch or evaluation at a time. `npm run dev` starts it.
  - The agent reaches claims, the documents and its instructions only through the backend's API. The checkpointer's tables are the only ones it uses itself.
  - Every claim is traced in Langfuse, in a session named `<claim id>-<thread id>` and tagged with its run, such as `dispatch-3`, when Langfuse's keys are set.
  - It uses `openai/gpt-6-luna` with low reasoning effort by default, or the model in the environment variable `MODEL_NAME` if set, such as `openrouter/free`. It skips the OpenRouter providers listed in `OPENROUTER_IGNORE`, which is `wafer` when not set.
- Connections: Supabase's free plan allows 15 at once through the session pooler, across every process. Each process holds at most 4 and waits for a free one: the backend for our records, and the agent's service for the claim agents' saved progress. Each claim run has a `PostgresSaver` of its own on the service's pool, because a saver locks around every read and write.
- `dashboard/`: React, Vite and TypeScript, with `react-markdown` to show the agent's instructions. The Scoreboard page shows the evaluations.
- `e2e/`: Playwright tests.
- `data/`: the business data the backend starts from. The agent never sees `data/evals/`, which holds the answer key. Seeding loads it into tables that only `evaluations.py` reads.

Python 3.12 with uv, all in the root `pyproject.toml`. Node 26. `.env` holds `OPENROUTER_API_KEY`, `DATABASE_URL` (Supabase's session pooler) and Langfuse's `LANGFUSE_SECRET_KEY`, `LANGFUSE_PUBLIC_KEY` and `LANGFUSE_BASE_URL`. `MODEL_NAME`, `OPENROUTER_IGNORE` and `UNDERCOVER_AGENT` can also go there.
