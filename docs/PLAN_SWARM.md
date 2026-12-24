# Plan: a swarm of claim agents and a scoreboard

This plan builds `docs/SWARM.md`: a dispatcher with no model that works the queue with up to 25 claim agents at once, started from the dashboard, with the cost and time of every claim, and evaluations scored against our handlers' decisions. It follows `docs/TECH_STACK.md`, `docs/CODE_STANDARDS.md`, `docs/PROCESS.md` and `docs/BRAND.md`. The earlier plans are finished and stay as they are.

SIDENOTE: For consistency with the course, please read `labs/week2day4.ipynb` and build the dispatcher in the same style as the lab. Where the lab and this brief differ, follow the brief.

There are six phases:

1. GPT-6 Luna by default, and cost and time for every claim
2. The dispatcher, in place of the queue agent
3. Starting a dispatch from the dashboard
4. Evaluations, scored in the backend
5. The Scoreboard page
6. The live runs and the handover

## For your review

These are my readings where the brief leaves room, and two things I found while planning. Please check them first, because changing one later means rework.

1. **LangGraph has to go up to 1.2.25.** The brief relies on the worker's `error_handler` so that no error stops the dispatch. On our version, 1.2.12, the handler runs and the other claims finish, but `invoke()` then raises the error anyway whenever there is more than one claim. 1.2.17 still does this; 1.2.21 and 1.2.25 don't. 1.2.25 is the newest version LangChain 1.4.2 accepts. It brings small updates to three other LangGraph packages and one new package, `meteorjson`. The labs share this environment, so they get it too.
2. **The database may be the slow part at N=25.** A round trip to Supabase takes about 60 ms from this machine, and saving one step takes about five. With 4 connections that is roughly 13 steps a second for all 25 agents together. Phase 2 therefore saves a model reply's cost and steps in one call, and rehearses N=3 and N=25 on Supabase with a stub model before we spend anything. If claims are still slower at N=25, I'll report where the time goes and keep to 4 connections.
3. **Order.** Claims in progress and waiting claims go in one list, oldest submitted first. Today's agent finishes the claims in progress before it starts any others.
4. **A dispatch's list is fixed when it starts.** The backend picks the claims and saves the list in one transaction, so the panel shows them all from the first moment.
5. **The summary follows the records.** If a handler signs off a payout after the dispatch finishes, it leaves the "waiting for sign-off" list. The summary is built when it's read, not frozen as text.
6. **An evaluation's copies look like ordinary claims to the agent.** Their ids are like `CLM-100301`, and the agent's `get_claim` tool leaves out the field that marks a copy. If the agent could tell, it might behave differently, and the score would mean less. An id built from the original's, such as `CLM-1003-E3`, could also lead the agent to shorten it and act on the real claim.
7. **A stopped evaluation is scored too.** Its undecided claims count as referrals, as the brief says, so its measures look poor. It is labeled Stopped and shows how many claims were decided. A running evaluation shows its progress and no measures yet.
8. **Time per claim** adds up the stretches in which an agent worked on it. It leaves out sign-off waits and the dispatcher's waits between retries. It includes the short retries inside a model call and any wait for a database connection.
9. **The default model today is GLM 5.3 Flash,** not DeepSeek V4.1 Flash as the brief says. Either way, it becomes GPT-6 Luna.

## How it fits together

```
 Dashboard (5173)
   Queue page: start a dispatch with N          Scoreboard: start an evaluation with N
        │                                             │
        ▼                                             ▼
 Backend (8000) ── backend/agent_service.py ──▶ Agent's service (8002)
   ▲   503 if the service isn't running           202 at once, or 409 while a run is going
   │                                                  │ in the background
   │  1. start_dispatch / start_evaluation            ▼
   │◀──────────────────────────────────────── agent/dispatcher.py, no model
   │  2. the run's claims                       list_claims ─▶ fan_out: one Send per claim
   │◀────────────────────────────────────────         │
   │                                                  ▼  max_concurrency = N
   │                                            work_claim   work_claim   ...   work_claim
   │                                                  │ harness: ClaimAgent.run_claim(claim_id, run)
   │  3. steps, cost, time, decision, payment         ▼
   └◀──────────────────────────────────────── The claim graph, on the claim's own thread,
                                              with a PostgresSaver of its own
                                                      │ a pool of at most 4 connections
                                                      ▼
                                              Supabase: the checkpointer's tables
```

What happens to a claim in the worker:

```
run_claim ─▶ decided, paid or held ──────────────────────────────▶ done
   │  ▲
   │  ├── failed the first time, back to waiting ─▶ run_claim again, on a new thread
   │  │        failed the second time ─▶ left for a handler
   │  └── rate limit or timeout: RetryPolicy waits, then carries on, same thread and attempt
   │
   └── retries run out, or any other error escapes ─▶ error_handler: stays in progress
```

## The code's layout

New modules are marked **new**. Modules that aren't listed stay as they are.

| Module | Its one job | Uses |
|---|---|---|
| `agent/dispatcher.py` **new** | Work a run's claims, up to N at once, with no model | `api`, `harness` (one function, `run_claim`) |
| `agent/harness.py` | The model, the claim agent's graph, its checkpointers and tracing. Loses the queue agent and its middleware | `api`, `tools` |
| `agent/service.py` | The agent's web service: resume a claim, start a dispatch, start an evaluation, one run at a time | `api`, `harness`, `dispatcher` |
| `agent/api.py` | Every call to the backend | nothing |
| `agent/tools.py` | The claim agent's seven tools. Loses `RunContext` and the queue agent's two | `api` |
| `agent/__main__.py` | `uv run -m agent CLM-1001`, with the claim id now required | `harness` |
| `backend/runs.py` | A run's life: start a dispatch, finish, stop, and read it with its claims and totals | `db`, `tables`, `claims`, `agent_service` |
| `backend/evaluations.py` **new** | Start an evaluation on its own copies, and read evaluations with their scores. The only module that reads the handlers' decisions | `db`, `tables`, `claims`, `runs`, `scoring`, `agent_service` |
| `backend/scoring.py` **new** | The measures, as plain functions on an answer and the expected one | nothing |
| `backend/work.py` **new** | Record the agent's stretches of work and its model calls | `db`, `tables`, `claims` |
| `backend/claims.py` | The rules for working a claim. Gains `add_copies`, leaves copies out of the queue and refuses to sign one off | `db`, `tables`, `payout`, `agent_service` |
| `backend/agent_service.py` | The backend's calls to the agent's service, now three | nothing |
| `backend/tables.py`, `models.py`, `seed.py`, `records.py`, `main.py` | As today, with the new tables, shapes, records and routers | as today |
| `dashboard/src/StartRun.tsx` **new** | The form that starts a run with N, used by both pages | `api` |
| `dashboard/src/RunPanel.tsx` | The latest dispatch: its claims, cost, time and summary | `api`, `labels`, `StartRun` |
| `dashboard/src/ScoreboardPage.tsx` **new** | The list of evaluations and their measures | `api`, `labels`, `StartRun` |
| `dashboard/src/EvaluationPage.tsx` **new** | One evaluation, claim by claim | `api`, `labels` |
| `dashboard/src/api.ts`, `labels.ts`, `format.ts`, `App.tsx`, `Layout.tsx`, `ClaimPage.tsx`, `DecisionPanel.tsx`, `InstructionsPage.tsx` | As today, with the new paths, words, routes and the page for a copy | as today |
| `e2e/agent-service.ts`, `e2e/api.ts`, `e2e/scoreboard.spec.ts` **new** | The stand-in notes the runs it is asked to start; the new paths; the scoreboard test | as today |

**What goes:** `queue_agent`, `run_queue`, `pay_decided`, `ShowProgress`, `MissedClaimsCheck`, `model_retries` and `TODO_TOOL` in the harness; `RunContext`, `list_waiting_claims` and `work_claim` in the tools; `--cap`; `backend/instructions/queue.md`; the `todos` table, `save_todos` and its test in `e2e/run.spec.ts`; and `agent/tests/test_queue_agent.py`. Tests of behavior that stays, such as a second try or carrying on after a restart, move to the dispatcher's tests.

## The records

| Table | Holds |
|---|---|
| `runs` (changed) | A dispatch or an evaluation: its kind, N, model, reasoning effort (null for none), status, start and finish. An evaluation also has its set and whether it is just the `tiny` claims |
| `run_claims` **new** | A run's claims in order. For a copy, also the claim it was copied from |
| `work` **new** | One stretch of an agent working on a claim: the claim, its run or null, start, finish and seconds |
| `model_calls` **new** | One model reply: its stretch, tokens in and out, and cost. The stretch gives the claim and the run |
| `held_out_claims` **new** | The 25 held-out claims, apart from the queue |
| `handler_decisions` **new** | The answer key for both sets: the claim, its set, whether it is `tiny`, the decision, the payout and the reason |
| `claims` (changed) | Gains `evaluation_id`, null for a claim in the queue |

A run's totals are sums over its own stretches and model calls, so failed attempts count and a later run's work on the same claim doesn't.

## What the frameworks give us, and what we write

I read the source of the versions in `uv.lock` and tried the points marked "tested" in scratch scripts, with no model calls.

**LangGraph (1.2.25 after the upgrade)**

- `StateGraph`, a conditional edge that returns one `Send` per claim, and `max_concurrency` in the config, as in the lab. Claims start in list order and never more than N at once (tested).
- `RetryPolicy(retry_on=(ModelRateLimitError, ModelTimeoutError))` and `error_handler` on the worker. The handler receives the claim's id and the error, and also catches errors the policy doesn't retry (tested).
- `context_schema` and `Runtime` give the claim graph the id of the current stretch of work. The context belongs to one `invoke` and isn't saved, so a resumed claim records against its new stretch, not its old one (tested).
- `builder.compile(checkpointer=...)` takes 0.2 ms, so each claim run gets a graph with its own `PostgresSaver` on the shared pool (tested). On Supabase, 50 reads by 25 threads took 9.4 seconds with one shared saver and 2.3 seconds with one each.
- `delete_thread` clears a copy's saved progress (tested in memory).

**LangChain**

- `ChatOpenAI` raises errors that are also `ModelRateLimitError` and `ModelTimeoutError` (tested).
- It keeps OpenRouter's `usage.cost` in `response_metadata["token_usage"]["cost"]`, as the lab uses it (tested).
- `with_retry(retry_if_exception_type=...)` on the model will name only `ModelAPIError` and `ModelConnectionError`. Rate limits and timeouts then go to the worker's policy, instead of being multiplied by both.

**Others**

- `httpx.HTTPTransport(retries=...)` retries a connection that is refused. `npm run dev` starts the service and the backend together, so the service's first call may come too early.
- Langfuse's `CallbackHandler` reads `langfuse_tags` from the metadata, as it does the session id.
- `psycopg_pool` makes a caller wait for a free connection, for up to 30 seconds, and doesn't limit how many wait. SQLAlchemy's pool does the same.
- FastAPI's `BackgroundTasks` runs a dispatch after the service has answered, as it does a resume today.

**Ours:** `run_claim`, the lock on each claim, the one-run lock, and the scores.

## Key choices, and why

- **One graph for both kinds of run.** A dispatch and an evaluation differ only in how the backend chooses the claims. The dispatcher reads a run's claims and works them, whichever it is.
- **`run_claim(claim_id, run)` is the only thing the dispatcher calls.** It carries on a claim in progress, starts a waiting one, and does nothing for any other. It returns the claim's status, and the worker calls it again if the claim went back to waiting. The backend already allows only two tries, so this can't loop.
- **The second try happens in the same worker,** straight after the first. A second round after every claim had finished would make one early failure wait for the slowest claim.
- **A lock for each claim settles a dispatch and a sign-off at once.** If the service is already resuming a claim, a dispatch skips it. The other way around, a resume waits for the dispatch to let go and then pays only what is still owed. If it skipped too, a claim signed off at just the wrong moment would stay unpaid until the next dispatch.
- **The service holds the one-run rule,** with a lock it takes before answering and releases when the run ends. A second start gets a 409, and the backend passes the reason to the dashboard. A run that ends in an unexpected error is marked stopped.
- **When a run is stopped, its open stretches of work close at their last recorded step.** The time an agent spent before being killed still counts, without counting the hours it was off.
- **Retry waits of about 10, 20 and 40 seconds.** Together they outlast a limit that resets every minute. A waiting claim keeps its place among the N.
- **The answer key has one reader.** Only `evaluations.py` reads `handler_decisions`, only the seed writes it, and a structure check holds both. `start_evaluation` returns the run and its copies, never the decisions.
- **The model's name and effort are chosen once,** in the harness, and travel with the claim agent, so a run records exactly what it used.
- **The agent is otherwise unchanged:** its graph, tools and instructions stay the same, apart from what the brief allows and the hidden field on a copy.

## Changes to the API

Every operation still has an `operation_id`, a one-line docstring and no optional inputs. A value that can be empty, such as the reasoning effort, is still required and may be null.

| Operation | Route | Called by |
|---|---|---|
| `request_dispatch` **new** | `POST /api/agent/dispatches`: takes N, asks the service | dashboard |
| `request_evaluation` **new** | `POST /api/agent/evaluations`: takes N, the set and `tiny`, asks the service | dashboard |
| `start_dispatch` **new** | `POST /api/dispatches`: takes N, the model and the effort; picks the claims | service |
| `start_evaluation` **new** | `POST /api/evaluations`: the same with the set and `tiny`; makes the copies | service |
| `get_run` **new** | `GET /api/runs/{run_id}`: the run and its claims | dispatcher |
| `get_current_dispatch` **new** | `GET /api/dispatches/current`: the latest dispatch, its claims, totals and summary | dashboard |
| `finish_run` | `POST /api/runs/{run_id}/finish`: no longer takes an outcome or a summary | service |
| `stop_runs` **new** | `POST /api/runs/stop`: marks any run still running as stopped | service |
| `start_work`, `finish_work` **new** | `POST /api/claims/{claim_id}/work`, `POST /api/work/{work_id}/finish` | harness |
| `add_model_call` **new** | `POST /api/work/{work_id}/model-calls`: tokens, cost and the reply's steps, in one transaction | harness |
| `list_evaluations` **new** | `GET /api/evaluations`: newest first, with the measures | dashboard |
| `get_evaluation` **new** | `GET /api/evaluations/{run_id}`: each claim beside the handler's decision | dashboard |
| `list_claims` | Leaves copies out | |
| `get_claim` | Adds `evaluation_id` | |
| `sign_off_claim` | Refuses a copy with a 409 | |
| `get_instructions` | Returns the claim agent's instructions alone | |
| `start_run`, `get_current_run`, `save_todos` | Removed | |

The agent's service gains `POST /dispatches` and `POST /evaluations` beside `resume_claim`.

## The measures

From the lab, for each claim, where a claim the agent didn't decide counts as a referral with no payout:

| Measure | How it is worked out |
|---|---|
| `decision_accuracy` | Share of claims where the decision matches the handler's |
| `accuracy` | Share where the decision matches and the payout is within $1 |
| Cost of mistakes | Declined when the handler didn't: $1,500. Approved when the handler didn't: the payout. Referred when the handler didn't: $50. Right approval, wrong amount: the difference |
| Straight-through rate | Share of claims not referred |
| Model cost per claim, time per claim | The run's totals divided by its claims |
| Time for the run | From its start to its finish |

## Not in this build

- Changing the agent to score better, versions of its configuration, and sign-in. These belong to later builds.
- Stopping a dispatch from the dashboard, or a cap on the number of claims. The brief asks for neither.
- Sending the scores to Langfuse, as the lab does. The brief keeps them on our Scoreboard.
- The harder claim sets in `data/evals/`. The brief names two sets.
- Clearing the saved progress of an evaluation that was killed partway. Nothing looks it up again, as with old threads after a reseed.

---

## Phase 1: GPT-6 Luna by default, and cost and time for every claim

**What it builds.** The new default model, and the records every later phase adds up.

- `DEFAULT_MODEL` becomes `openai/gpt-6-luna` with low reasoning effort. `MODEL_NAME` runs with none.
- `work` and `model_calls`, `backend/work.py` and its three operations. Times are saved to the millisecond.
- The harness opens a stretch of work before it runs a claim's graph and closes it afterwards, whatever happens. The `agent` node records each reply's tokens, cost and steps in one call, straight after the reply.
- A stretch's run is null until Phase 2 passes one in.

**Success criteria**

- [x] pytest: with no `MODEL_NAME`, the request names `openai/gpt-6-luna` with effort `low`. With `MODEL_NAME`, it names that model with no effort
- [x] pytest: a claim worked by a stub model whose replies carry known costs has those tokens and costs recorded, one row per model call, with no run
- [x] pytest: a claim held for sign-off, with the clock moved on two days before it is signed off and paid, records two short stretches and none of the wait
- [x] pytest: a claim that fails and is tried again has the cost and time of both attempts
- [x] pytest: a claim resumed in a second stretch records its model calls against that stretch
- [x] pytest: a reply with text and two tool calls makes one call to the backend and gives the same steps, in the same order, as today
- [x] The OpenAPI test passes for the new operations
- [x] `npm run check` passes

## Phase 2: The dispatcher, in place of the queue agent

**What it builds.** The swarm, started by a call to the agent's service.

- LangGraph goes up to 1.2.25. `pyproject.toml` gains `langgraph>=1.2.21`, which we import but never listed.
- `agent/dispatcher.py`, with the lab's names: `Dispatch`, `list_claims`, `fan_out` and `work_claim`.
- In the harness: `run_claim`, a lock for each claim, a checkpointer for each claim run, a pool of at most 4, and rate limits and timeouts let through without settling the claim.
- The backend's `runs` and `run_claims`, and the operations for a dispatch.
- The service's `POST /dispatches`, the one-run lock, and `stop_runs` at startup.
- Each claim's trace is tagged `dispatch-<run id>`.
- The queue agent and everything under "What goes" is removed. The seed drops the old `todos` table by name before the rest, because it refers to `runs` and is no longer among our tables.
- The run panel shows the dispatch's claims and their status in its simplest form, so the dashboard works at the end of this phase.

**Success criteria**

- [x] pytest, stub models, through the real dispatcher and backend:
  - with 8 claims and N=3, there are never more than 3 at once, and 3 is reached; with N=1, never more than 1
  - claims start oldest submitted first, those in progress included
  - a claim that hits a rate limit, and one that hits a timeout, carries on with the same thread, no failure counted and one decision
  - when its retries run out, the claim stays in progress, every other claim is decided and the run finishes; the next dispatch then decides it on the same thread
  - a claim that fails is tried once more in the same dispatch on a new thread and can succeed; one that fails twice is left for a handler
  - a claim whose backend calls fail outright doesn't stop the others
  - a dispatch pays a claim that was signed off while the service was away
  - a dispatch skips a claim that is being resumed, and a resume that arrives while a dispatch has the claim pays it once
  - a dispatch with nothing to work finishes at once
- [x] pytest: a second start while a run is going gets a 409, and a start after it ends is accepted
- [x] pytest: when the service starts, a run left running becomes stopped, its claims stay in progress, and its open stretch closes at its last step
- [x] pytest: a run's cost and time are its own when two dispatches work the same claim
- [x] pytest: every claim's trace has its own session and its run's tag. A claim worked alone has no tag
- [x] pytest: each claim run gets its own saver, and the pool allows at most 4 connections (checked without connecting)
- [x] pytest: seeding a database that still has a `todos` table that refers to `runs` succeeds and leaves no `todos`
- [x] Structure checks: a graph is built only in `harness.py` and `dispatcher.py`, no module uses `create_agent`, and the dispatcher uses nothing else from the harness
- [x] `uv run -m agent CLM-1001` works as before. Without a claim id it exits with its usage message
- [x] Rehearsal on Supabase with a stub model that takes about as long as a real one and makes a typical claim's calls, in about a minute: the time per claim at N=3 and N=25, the longest wait for a connection, and no claim failing for want of one. The results go in `docs/STATUS.md`
- [x] `npm run check` passes

## Phase 3: Starting a dispatch from the dashboard

**What it builds.** The handlers' own way to start the agent and see how it went.

- `request_dispatch` and `backend/agent_service.py`: a 409 passes on the service's reason, and a service that can't be reached gives a 503 that says it isn't running.
- `StartRun`: N from 1 to 25, starting at 3.
- The run panel: the dispatch's status and N, each claim with a link and where it stands, the model cost and time, and, when it ends, the summary. The summary gives how many were approved, declined and referred, each payout waiting for a sign-off, and each claim left for a handler or still in progress.
- The instructions page shows the claim agent's instructions alone.

**Success criteria**

- [x] API: N of 0 or 26 gives 422. With the service away, `request_dispatch` gives 503 with "The agent's service isn't running" and creates no run
- [x] pytest: the summary matches a dispatch with one of each outcome: approved and paid, held, declined, referred, left for a handler and still in progress. It changes when the held payout is signed off and paid
- [x] pytest: the backend creates no run itself when a dispatch is requested
- [x] vitest: the form's default and limits, a refusal shown to the handler, the panel while running, the summary, and the empty state
- [x] Playwright: starting a dispatch with N=7 reaches the stand-in with 7. A dispatch the test plays out through the API fills in the panel without a reload and ends with its summary
- [x] Playwright: the instructions page shows one set of instructions, read only
- [x] With the service, backend and dashboard running on a stub model and SQLite, Ctrl-C during a dispatch leaves nothing listening on their ports, on Windows
- [x] Checked in the Playwright MCP browser, light and dark mode and at 390 pixels wide: the panel reads clearly with 25 claims, with no console errors
- [x] `npm run check` passes

## Phase 4: Evaluations, scored in the backend

**What it builds.** Evaluations through the same dispatcher, and their measures.

- The seed loads the held-out claims and both sets of decisions into tables of their own.
- `start_evaluation` copies each claim's record, never its status or decision, under a new id. A copy of a queue claim starts afresh even if the original is already decided.
- `scoring.py`, with the lab's `is_right`, `mistake_cost` and `run_scores`.
- `run_claim` clears a copy's saved progress when the agent has finished with it: decided, held or left.
- The service's `POST /evaluations` and the backend's `request_evaluation`. Traces are tagged `evaluation-<run id>`.

**Success criteria**

- [x] pytest: the seed reports 25 held-out claims and 50 decisions. The queue still has 25 claims, and none is held out
- [x] pytest: an evaluation leaves `list_claims` exactly as it was, and a dispatch started after a stopped evaluation works none of its copies
- [x] pytest: each set gives 25 claims whole and 5 with `tiny`
- [x] pytest: `get_claim` on a copy has its new id and nothing from the handlers' decisions, neither the values nor the original's id. The agent's tool doesn't show `evaluation_id`
- [x] pytest: a held copy counts as finished, its progress is cleared, and signing it off gives a 409. A held claim in a dispatch keeps its progress
- [x] pytest: the measures match ones worked out by hand on a set with each kind of mistake, a payout $1.00 out, one $1.01 out, and an undecided claim
- [x] pytest: an evaluation records its set, N, model and effort, and each claim's decision, payout, reason, cost and time. With `MODEL_NAME` set, the effort is none
- [x] pytest: an evaluation can't start during a dispatch, nor a dispatch during an evaluation
- [x] Structure checks: `handler_decisions` is used only in `tables.py`, `seed.py` and `evaluations.py`, and `agent/` never reads an evaluation's results or names `data/evals`
- [x] `npm run check` passes

## Phase 5: The Scoreboard page

**What it builds.** The page that says how well the agent is doing.

- Scoreboard in the menu, and `/scoreboard`: the start form with N, the set, and whole or the five `tiny` claims, then the evaluations, newest first, with every measure.
- `/scoreboard/:runId`: each claim with the handler's decision and payout beside the agent's, the reason, cost and time. Misses are marked with a badge and a word, not color alone, and can be shown on their own. Each claim links to its page.
- A copy's page has no sign-off form, says it belongs to an evaluation, and links back to it.

**Success criteria**

- [x] vitest: the list, a running evaluation without measures, a stopped one, effort shown as "None", the misses, the filter, and a held copy's page with no form
- [x] Playwright: starting an evaluation of the held-out set's `tiny` claims with N=5 reaches the stand-in with those values
- [x] Playwright: an evaluation the test plays out through the API appears with its measures, opens to its claims and marks the miss. The queue still shows 25 claims
- [x] Checked in the Playwright MCP browser, light and dark mode and at 390 pixels wide: both pages read clearly, with no console errors
- [x] `npm run check` passes

## Phase 6: The live runs and the handover

**What it builds.** Nothing new. It runs the brief's acceptance tests on Supabase with GPT-6 Luna, then updates the documents. There is one `npm run seed` first and no live runs beyond these.

**Success criteria**

- [x] After `npm run seed` and with `npm run dev` running, a dispatch at N=3 starts from the dashboard. Partway through, every process listening on port 8002 is killed, which stops `npm run dev`. On Windows: `Get-NetTCPConnection -LocalPort 8002 -State Listen | ForEach-Object { Stop-Process -Id $_.OwningProcess -Force }`
- [x] After `npm run dev` starts again, that dispatch shows as stopped. A dispatch at N=25 carries on its claims with the same threads and failure counts, and works the rest
- [x] The start times show the claims of the N=25 dispatch running at once, and the run takes well under the sum of its claims' times
- [x] For claims worked from the start, the time per claim is about the same as at N=3. If it is slower, the report says where the time goes
- [x] No claim fails for want of a connection, and `pg_stat_activity` shows no more than 12 connections for the user `postgres` during the dispatch, through the Supabase MCP server
- [x] Claims held for sign-off wait. One signed off in the browser shows as paid within five seconds
- [x] Each claim has one decision and at most one payment, checked through the Supabase MCP server
- [x] Langfuse's API finds the N=25 dispatch's claims together by its tag
- [x] An evaluation of the evaluation set at N=25, and one of the held-out set's `tiny` claims at N=5, appear on the scoreboard with every measure. The queue page's counts are the same before and after
- [x] The documents describe the product as it now is:
  - `docs/SPEC.md`: working the queue and what the team needs to see, with its Rules untouched
  - `docs/TECH_STACK.md`: the dispatcher, the default model, the pools and the new operations
  - `docs/PROCESS.md`: these runs in place of the five-claim cap
  - `docs/CODE_STANDARDS.md`: rules 10 and 13, the agent's fifth part, and the new structure checks
  - `docs/STATUS.md`: what's built, how to run it and what the live runs showed
- [x] `npm run check` passes in full with `.env` moved out of the way, and `.env` is put back

**Cost.** The live runs work about 55 claims. In the lab, 25 claims on GPT-6 Luna cost about a cent. The product's agent makes more calls per claim because it looks sections up, so I expect well under a dollar in all. The scoreboard will show the exact figure.
