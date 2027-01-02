# Status

The pilot from `docs/PLAN.md`, the harness from `docs/PLAN_HARNESS.md`, durable state from `docs/PLAN_DURABLE.md`, the swarm from `docs/PLAN_SWARM.md`, the self-improvement from `docs/PLAN_IMPROVE.md`, the security changes from `docs/PLAN_SECURE.md`, the context layer from `docs/PLAN_CONTEXT.md` and the agent on AgentCore Runtime from `docs/PLAN_RUNTIME.md` are built. A dispatcher with no model works the queue with up to 25 claim agents at once. A security check first reads each claim for hidden instructions, and refers one that has some. The claim agent then looks up what it needs in the context layer, decides its claim and pays it. Every decision record holds what claims manual section 14 asks for. A payout over $1,000 waits for a handler, who signs it off, which pays it, or sends it back with a note, and the agent decides again. Every request needs the agent's key or a handler's sign-in, and the app is ready to deploy to AWS Lambda. The agent is an AgentCore app, which the app reaches on the laptop or on AgentCore Runtime. It has run on both (see "On AWS" below). Work that is stopped partway carries on in the next dispatch. Evaluations score the agent against our handlers' decisions, on a Scoreboard page, and a judge grades how it explains each one. An improver proposes new versions of the agent's instructions, model and effort in rounds. A senior handler approves each one, and our rule keeps it or rolls it back after testing. Handlers sign in. Our records and the agent's progress are on Supabase, and each claim is traced in Langfuse.

After the harness build, a code review (`docs/HUMAN_REVIEW_HARNESS.md`) found problems in the code and the instructions:

- hard-coded backend paths spread across the agent, with two ways of calling the backend
- the agent split by agent rather than by job
- plumbing that LangChain 1.x already provides
- step-by-step scripts for instructions

The agent, the backend, the dashboard's labels and the end-to-end tests' API calls were reorganized to fix them (see "Review fixes" below). `docs/CODE_STANDARDS.md` and `docs/PROCESS.md` now carry the rules and the review step that would have caught them.

## How to run it

- `uv sync` and `npm install` install everything.
- `.env.example` lists every variable for `.env`, with where each comes from. Copy it to `.env` and fill it in.
- `.env` needs `OPENROUTER_API_KEY` and `DATABASE_URL`, Supabase's session pooler connection string. Langfuse's three keys turn tracing on.
- `.env` also needs `UNDERCOVER_API_KEY`, the agent's key, a long random string. The backend starts without it and refuses the agent. Without it the agent answers every request with an error, and `uv run -m agent` refuses to start.
- Handlers sign in with Supabase Auth. `.env` needs `VITE_SUPABASE_URL`, `VITE_SUPABASE_PUBLISHABLE_KEY` and `HANDLER_PASSWORD`, from "Setting up for the product" at the end of `labs/week2day5.ipynb`.
- `npm run seed` creates or resets the queue on Supabase: every claim goes back to waiting, with no decisions, payments, steps, dispatches or evaluations, and version 1 of the configuration, the recipe and the settings. Run it once before the first `npm run dev`, and again before working the queue afresh, since a decided claim is final. It is safe while the app is running, but not during a run. It leaves the agent's old saved threads in the database, where nothing looks them up again.
- `npm run build` builds the dashboard to `dashboard/dist`, and `uv run --env-file .env -m uvicorn backend.main:app` then serves it with the API at http://127.0.0.1:8000. While that folder exists, the backend in `npm run dev` serves it too, and FastAPI's `/docs` is off. See Deployment in `docs/TECH_STACK.md`.
- `npm run dev` starts the backend on port 8000, the context layer on port 8006, the agent on port 8080 and the dashboard at http://localhost:5173. Lab 1's `agentcore dev` also uses port 8080, so stop it first. The agent gets ready on its first request, not as it starts.
- `npm run check:runtime` checks that `runtime/main.py` imports with only the packages it gets on AgentCore Runtime.
- A dispatch works every claim in progress and every waiting claim, oldest submitted first. Start one on the queue page, with 1 to 25 claim agents at once. Only one dispatch, evaluation or round runs at a time. If the agent is killed, its work shows as running until someone starts something five minutes later, which stops it. The agent prints a line per claim, such as "CLM-1001: approve $420.00, paid".
- `uv run -m agent CLM-1001` works one claim, or carries on with it, outside any dispatch.
- The backend must be running for any of these. Each claim makes several model calls on your OpenRouter key: `openai/gpt-6-luna` at the reasoning effort of the current version, `low` in version 1, or the model in `MODEL_NAME`, which runs with no reasoning effort set.
- `OPENROUTER_IGNORE` in `.env` lists the OpenRouter providers to skip, separated by commas. It defaults to `wafer`, which ignored GLM 5.3 Flash's low reasoning setting in the Week 1 Day 4 lab. Set it to nothing to skip none.
- `MAX_REPLY_TOKENS` in `.env` caps each model reply, reasoning included, for the claim agent, the security check and the improver. It defaults to 8000, and a normal reply is under 2,000. A claim whose reply is cut off fails and is tried once more, and the improver asks its model again. Raise it if replies are cut off at a higher reasoning effort, then restart `npm run dev`.
- Without `DATABASE_URL` in its environment, the backend uses a local SQLite file, which `uv run -m backend.seed` resets. An `undercover.db` from before durable state has the old tables, so reset it first. The tests work this way. The agent itself always needs Supabase, to save its progress.
- `npm run check` runs every check, including the Playwright tests, which start their own backend (port 8001), dashboard (port 5174) and stand-ins for the agent (port 8003), Supabase Auth (8004) and the judge (8005) on a fresh SQLite database, so they never touch the queue in `npm run dev`.

## What's built

### `backend/`

FastAPI on the Supabase database in `DATABASE_URL` when that is in its environment, as `npm run dev` makes it. Otherwise it uses SQLite (`undercover.db` at the repo root, or the path in `UNDERCOVER_DB`), as the tests do. On Supabase, all our tables are in the `undercover` schema. The seed (`backend/seed.py`) loads the queue (the 25 claims and the security team's CLM-1901 from `data/security/`), the policies, the customers (name, customer-since date and earlier claims only) and the handlers from `data/`. It also loads the 25 held-out claims and the handlers' 50 decisions from `data/evals/` into tables of their own, `held_out_claims` and `handler_decisions`, for evaluations. No claim operation reads either, and it never loads the decision in `data/security/`. The $1,000 limit comes from `data/company.json`.

`main.py` puts the app together from its routers, all under `/api`. `app` is for a web server and `handler` for Lambda. The routers:

- `claims.py`: the queue and the rules for working a claim
- `starts.py`: a handler's requests that start the agent's work, one at a time
- `runs.py`: dispatches, with the time and cost of each claim in them
- `evaluations.py`: evaluations and their scores, and the only reader of the handlers' decisions
- `records.py`: policies, customers and handlers
- `payout.py`: the payout rules, and what needs a handler's sign-off
- `work.py`: the time and cost of the agent's work
- `configuration.py`: the versions of the configuration and the recipe, and what each changed
- `settings.py`: the settings, and who changed them
- `rounds.py`: the improver's rounds, and the only way a proposal becomes a version
- `screening.py`: what the security check runs on
- `agent_api.py`: the OpenAPI document of the claim agent's six operations, for the Gateway
- `auth.py`: who may call what: the agent with its key, a signed-in handler, or either

Beside them, `dashboard.py` serves the dashboard's build, `judge.py` grades explanations, `scoring.py` holds the measures and our rule, and `spending.py` a round's costs.

`tables.py` holds the tables and `db.py` the connection and the helpers the routers share. Every change to a claim's status goes through `set_status` in `claims.py`, and every query is SQLAlchemy Core, written once for both databases.

Every operation has an `operation_id`, a one-line docstring and no optional inputs, and a test checks this.

| Operation                | Route                                         |
| ------------------------ | --------------------------------------------- |
| `get_agent_api`          | `GET /api/agent/openapi.json`                 |
| `get_signed_in_handler`  | `GET /api/me`                                 |
| `start_claim`            | `POST /api/claims/{claim_id}/start`           |
| `add_step`               | `POST /api/claims/{claim_id}/steps`           |
| `list_steps`             | `GET /api/claims/{claim_id}/steps`            |
| `fail_claim`             | `POST /api/claims/{claim_id}/failure`         |
| `record_decision`        | `POST /api/claims/{claim_id}/decision`        |
| `pay_claim`              | `POST /api/claims/{claim_id}/payment`         |
| `hold_payment`           | `POST /api/claims/{claim_id}/hold`            |
| `get_claim`              | `GET /api/claims/{claim_id}`                  |
| `list_claims`            | `GET /api/claims`                             |
| `sign_off_claim`         | `POST /api/claims/{claim_id}/sign-off`        |
| `send_back_claim`        | `POST /api/claims/{claim_id}/send-back`       |
| `take_claim`             | `POST /api/claims/{claim_id}/take`            |
| `keep_claim`             | `POST /api/claims/{claim_id}/heard`           |
| `get_configuration`      | `GET /api/configuration`                      |
| `get_version`            | `GET /api/versions/{version}`                 |
| `list_versions`          | `GET /api/versions`                           |
| `get_version_change`     | `GET /api/versions/{version}/change`          |
| `list_recipes`           | `GET /api/recipes`                            |
| `get_recipe_change`      | `GET /api/recipes/{version}/change`           |
| `list_evaluations`       | `GET /api/evaluations`                        |
| `finish_evaluation`      | `POST /api/evaluations/{run_id}/finish`       |
| `request_evaluation`     | `POST /api/agent/evaluations`                 |
| `get_evaluation`         | `GET /api/evaluations/{run_id}`               |
| `list_version_scores`    | `GET /api/scores`                             |
| `calculate_payout`       | `POST /api/claims/{claim_id}/payout`          |
| `get_claim_history`      | `GET /api/customers/{customer_id}/claims`     |
| `get_policy`             | `GET /api/policies/{policy_id}`               |
| `get_customer`           | `GET /api/customers/{customer_id}`            |
| `list_rounds`            | `GET /api/rounds`                             |
| `get_round_brief`        | `GET /api/rounds/{round_id}/brief`            |
| `add_improver_call`      | `POST /api/rounds/{round_id}/calls`           |
| `read_results`           | `GET /api/rounds/{round_id}/results`          |
| `start_round_evaluation` | `POST /api/rounds/{round_id}/evaluations`     |
| `settle_round`           | `POST /api/rounds/{round_id}/verdict`         |
| `add_proposal`           | `POST /api/rounds/{round_id}/proposals`       |
| `finish_round`           | `POST /api/rounds/{round_id}/finish`          |
| `keep_round`             | `POST /api/rounds/{round_id}/heard`           |
| `fail_round`             | `POST /api/rounds/{round_id}/failure`         |
| `request_round`          | `POST /api/agent/rounds`                      |
| `request_approval`       | `POST /api/agent/rounds/{round_id}/approval`  |
| `request_rejection`      | `POST /api/agent/rounds/{round_id}/rejection` |
| `stop_round`             | `POST /api/rounds/{round_id}/stop`            |
| `get_run`                | `GET /api/runs/{run_id}`                      |
| `finish_run`             | `POST /api/runs/{run_id}/finish`              |
| `keep_run`               | `POST /api/runs/{run_id}/heard`               |
| `fail_run`               | `POST /api/runs/{run_id}/failure`             |
| `request_dispatch`       | `POST /api/agent/dispatches`                  |
| `get_current_dispatch`   | `GET /api/dispatches/current`                 |
| `get_screening`          | `GET /api/screening`                          |
| `get_settings`           | `GET /api/settings`                           |
| `change_settings`        | `PUT /api/settings`                           |
| `list_models`            | `GET /api/models`                             |
| `start_work`             | `POST /api/claims/{claim_id}/work`            |
| `finish_work`            | `POST /api/work/{work_id}/finish`             |
| `add_model_call`         | `POST /api/work/{work_id}/model-calls`        |
| `health`                 | `GET /api/health`                             |

The rules the backend enforces:

- Every operation but `health` needs the agent's key, a handler's sign-in or either (`backend/auth.py`), and answers 401 without. The key never opens a handler's operation.
- The improver works in rounds (`backend/rounds.py`, `agent/improver.py`). Only an approval (`request_approval`) turns a proposal into a version, from the text the handler saw. Our rule is `keep` in `backend/scoring.py`, and `backend/spending.py` says whether a round may start another claim or model call.
- When OpenRouter refuses a call because our own limit there is used up, the work stops and the dashboard says why. Claims in hand stay in progress with no failure counted.
- The judge, Jev, grades each explanation as an evaluation finishes (`backend/judge.py`). A claim it can't grade in 15 seconds, or because OpenRouter refuses, stays "Not graded", and the evaluation finishes all the same. It isn't called when `MODEL_NAME` is set.
- A claim goes from `waiting` to `in_progress` (`start_claim`, which saves the thread this try is on). A decline or a referral makes it `decided`. An approval stays `in_progress` until it is paid, and one over $1,000 goes to `waiting_for_sign_off` until a handler signs it off. Only a waiting claim can be started, so two agents never start the same claim.
- `fail_claim` records what went wrong on a claim in progress as an `error` step. The claim goes back to `waiting` the first time and to `left_for_handler` the second, and its `failures` count goes up. A claim with a decision can't fail.
- Repeating the decision or the payment already recorded returns the claim and changes nothing. A different one is refused. Each change locks the claim with an update that changes nothing, which works on both databases, then checks it and writes in one transaction.
- `record_decision` refuses a record that falls short of claims manual section 14, and says what is missing. A blank reason, section or maker, an approval of nothing and a decline or a referral that pays are refused before the claim is read. An approval also needs a calculation from `calculate_payout` on the claim's current thread, and its exact payout. The last one on the thread counts (`calculations`).
- The decision then holds its calculation, line by line, who or what made it, such as "UnderCover Agent, version 1" or "Security check", and the manual's version in force. A decline or a referral has no calculation. Repeating a decision keeps its first maker.
- `pay_claim` refuses an amount over the approval limit in force with a 403, the same for every claim, before it checks the claim. Within the limit, it pays only an approved claim that isn't held, and only the exact payout. If the limit falls between an approval and its payment, the claim then waits for a handler's sign-off.
- `hold_payment` leaves an approved payment that the Gateway refused to a handler. Only the agent's key can call it, and it only moves an approved, unpaid claim in progress to waiting for sign-off. The decision's `held_for` then says `gateway`.
- `sign_off_claim` records a handler's sign-off and the payment, and decides the claim, in one transaction. It then asks the agent to end its work on the claim (`resume_claim`). If that fails, it logs a warning, and the sign-off and the payment stand. The payment says who signed off and when.
- `send_back_claim` takes a note of up to 1,000 characters from a senior handler. In one transaction it moves the decision to the claim's `sent_back` list, with its calculation, the note, who and when, adds the note to the steps and makes the claim `sent_back`. Then it asks the agent to resume, as a sign-off does. If the agent doesn't take it, the next dispatch does.
- `take_claim` moves a claim from `sent_back` to `in_progress`, and only the first to ask gets it. A resume holds its claim: `keep_claim` says every minute that it is still working, in `heard_at`. A dispatch works every claim that is waiting, sent back or in progress, except one held by a resume heard from in the last 5 minutes (`heartbeat.py`).
- A calculation from before a send back still counts for an approval. A new one replaces it.
- A run has a number of claim agents, the model and its effort, a status (`running`, `finished` or `stopped`), its times and its claims in order, chosen when it starts. Its cost and time on each claim are its own, failed attempts included.
- Each start (`starts.py`) goes in two steps. First one transaction locks the `turns` row, refuses with a 409 if a dispatch, an evaluation or a working round is going, and creates the run or the round, or records the review. Then the app asks the agent, holding no connection. If the agent didn't take the work, the run or the round is stopped with the reason, and a review waits again without the version or the recipe it saved. After a 504 the record stays, since the work may have started.
- `keep_run` and `keep_round` say every minute that the work is still going. A start stops work that hasn't been heard from for five minutes, with "The agent stopped answering". A round is stopped with the evaluation it is on. A round that waits for a handler is never stopped this way, and a dispatch may run beside it.
- `agent_service.ask` posts a payload to `/invocations` at `UNDERCOVER_AGENT`, with the agent's key and a 10-second limit. When `UNDERCOVER_AGENT_RUNTIME` is set, it invokes that runtime instead, once, in a new session. It passes on a refusal with a 409, and answers 503 when the agent can't be reached, 502 when it answers with an error, and 504 when no answer comes back, since the work may then have started.
- `get_current_dispatch` adds a summary once the dispatch has ended, built from the claims' records each time it is read.
- `fail_run` and `fail_round` stop one run or round whose work broke off, and no other. A run's open work ends at the last step recorded, and its claims stay in progress for the next dispatch.
- An evaluation works copies of a labelled set, the queue's 25 claims or the 25 held out, or just a set's five `tiny` ones. A copy holds the claim as submitted, under a new id such as `CLM-100301`, and has its run's id in `evaluation_id`. Copies never show in `list_claims`, no dispatch works them, and `sign_off_claim` refuses them. An approved copy of $1,000 or less gets a payment record like any other claim, so leave copies out of any count of payments.
- `scoring.py` holds the measures as plain functions. A claim the agent didn't decide counts as a referral. An evaluation has no measures while it runs. One that stopped has them, over all its claims.

The backend holds at most 4 connections to Supabase. A request waits for one without holding a thread (`get_db`), because waiting requests could otherwise fill the thread pool and stall the ones that hold the connections. A request that only reads, or makes one change, uses `StatementDb`, which saves the round trips that open and close a transaction. On Lambda it opens a connection for each request and keeps none.

The seed also loads two things from `context/`, and it is the only part of the app that reads that folder: the plans into `payout_rules`, which every payout is worked out from, and the policy wording and the claims manual into `documents`, each with its version. The agent's instructions end with the contents of both documents (`backend/documents.py`), which the version's own text doesn't have. After a change to `context/`, seed again.

### `context/`

The context layer: data governance's seven files, whose content is theirs to change, and an MCP server of ours that serves them. The claim agent looks up its context here, and the app no longer serves the documents.

- `files.py` reads the files once, as the process starts, each with the source it names.
- `documents.py` splits the wording and the manual at their numbered headings, and searches them.
- `server.py` has the seven tools: `lookup_term`, `describe_fields`, `get_plan`, `get_claim_rules`, `search_reference_data`, `search_documents` and `read_section`. They only read. Each answer is one object that ends with its `sources`: the file, the system, the owner and the review date. `handler` is for Lambda, behind the Gateway.
- `uv run -m context` serves it at `http://127.0.0.1:8006/mcp`, to this computer only, as `npm run dev` does. Restart it after a change to a file. `UNDERCOVER_CONTEXT` tells the agent another address.
- `npm run check:context` checks that it starts with the packages of its own dependency group alone.

### `agent/`

The UnderCover Agent, in modules with one job each:

- `api.py`: every call to the backend over HTTP, with its address (`UNDERCOVER_API`, or `http://127.0.0.1:8000`) and the key once. A refusal (a 4xx) raises `api.Refused` with the backend's reason. A 429 from Lambda, when our AWS account has too many calls going at once, isn't a refusal: the call never ran, so it is made again up to 5 times over at most 15 seconds, and then raises `api.Busy`. `gateway.py` does the same with a 429 that the Gateway passes on.
- `routes.py`: which route a claim's tools and payment take. With `UNDERCOVER_GATEWAY_URL` set it is the AgentCore Gateway (`gateway.py`), which signs each request and names each tool after its target, such as `undercover-app___get_claim`. Every claim agent shares one signature, so 25 that start together look up AWS's credentials once. Otherwise it is `direct.py`, which calls the app through `api.py` and the context layer at its own address. The bookkeeping and the security check always use `api.py`.
- `mcp_calls.py`: calling one tool on an MCP server from the synchronous agent.
- `tools.py`: the claim agent's twelve tools, each a thin layer over the route: `get_claim`, `get_policy`, `get_claim_history`, `calculate_payout` and `record_decision` from the app, and the context layer's seven. Those about the claim take its id, its policy and its customer from the graph, so the model can't name another's.
- `memory.py`: what the agent remembers of each customer, in AgentCore Memory when `UNDERCOVER_MEMORY_ID` is set. It saves each decided claim as two events, the claim and the decision, without the story or the documents, and searches only this claim's customer, leaving out this claim's own summary. The model then has a thirteenth tool, `search_memory`. If AgentCore can't be reached, a save logs a warning and a search gives the model a refusal.
- `state.py`: what the graph keeps for a claim, and what each run of it is given.
- `steps.py`: recording what the agent does, as steps on the claim. A `lookup` holds what was asked of the context layer and its answer, with its sources. A refusal is a kind of its own and says who refused: the app, the context layer, the Gateway or the agent's own tools.
- `screening.py`: the security check, which reads a claim for hidden instructions.
- `harness.py`: the model, the claim agent's graph and checkpointers, running it on a claim, and tracing.
- `dispatcher.py`: works a run's claims, up to N at once, with no model.
- `improver.py`: the improver, a LangChain `create_agent` with four tools: `read_results`, `propose_change`, `run_evaluation` and `propose_recipe`. It pauses at each proposal, and its progress is on Supabase, so a round that waits for a handler survives a restart.
- `improver_api.py`: the improver's calls to the backend.
- `entrypoint.py`: the agent's AgentCore app, which `npm run dev` serves and `runtime/main.py` runs on AgentCore Runtime. It reads each payload, such as `{"operation": "work_run", "run_id": 3}`, and answers `{"accepted": true}` or `{"refused": "<the reason>"}` at once. A payload that makes no sense gets a 400, and a caller without our key a 401. On Runtime, AWS checks the caller instead.
- `operations.py`: what each operation takes and does. Each reads the app's record first, and refuses a run that isn't running, a round that isn't open or a proposal with no review. The app, not the agent, keeps to one piece of work at a time, and `resume_claim` goes beside anything else.
- `background.py`: one piece of work on a thread of its own, registered with AgentCore until it ends, and telling the app every minute that it is still going, so a session on Runtime lasts as long as its work.
- `startup.py`: getting ready on the first request. On Runtime it fetches the credentials from AgentCore Identity. Importing the agent opens nothing, because every session there starts from one snapshot.
  Stopped during a dispatch, it leaves at once, and the next dispatch carries on once the five minutes are up. On Windows, ending `npm run dev` by any means but Ctrl-C can leave the backend and the agent running, so check ports 8000 and 8080.
- `__main__.py`: the `uv run -m agent CLM-1001` command.

The claim agent works one claim. It is a LangGraph graph (`harness.claim_graph`):

- `screen` has a model read the claim for hidden instructions. If there are some, `refer` refers the claim with the check's reason, and the claim agent's model never sees it. An answer that can't be read is asked for again, up to 3 times, and then fails the claim. The check's cost counts as the claim's.
- `agent` calls the model, `tools` runs the tools it asks for, and `check` reads where the claim stands from the backend, after a decision, a payment or a handler's answer. `pay` pays an approval. When the backend says the claim waits for a sign-off, `wait_for_sign_off` pauses the graph with `interrupt()`, its place saved, until a handler answers. After a send back, `check` clears the decision and gives the model the handler's note (`review.py`, which the improver can't change), and the model has its 30 calls again. `remember` comes last, and saves the decided claim to the customer's memory, when there is one. A claim the security check referred is never saved. An evaluation's copy never pauses and has no memory. The graph never compares a payout with the limit.
- Its instructions, from the version its run uses, are the first message of the thread, so a claim that carries on later keeps the ones it started with.
- Its state is saved to Supabase after every step, in the checkpointer's tables in the `undercover` schema. Each try has a thread of its own, whose id is on the claim. A claim that fails starts afresh on a new one.
- `ClaimAgent.run_claim(claim_id, run)` starts a waiting claim or picks up one in progress: from the start if nothing was saved, or from the step it was on. It says whether the claim failed and went back to the queue.
- Each claim run has a `PostgresSaver` of its own, on a pool of at most 4 connections.
- Each reply, tool call, tool result and payment is posted to the backend as a step. If the agent is stopped between posting a step and saving it, that step can appear twice. The decision and the payment can't.
- A refusal, or a call with bad arguments, goes back to the model as the tool's result. A model call that fails is retried up to 3 times, except for a rate limit or a timeout, which goes to the dispatcher to wait out, and a step whose backend call can't connect or times out up to 2 times. The 31st model call on a claim fails it.
- An error before the decision calls `fail_claim`. An error after it leaves the claim in progress for the next dispatch to pay.
- Each time the agent works on a claim is a stretch of `work`, timed from start to finish. Each model call records its tokens, OpenRouter's `usage.cost` and the steps of its reply in one call to the backend, against that stretch.
- The agent can't tell a copy from any other claim: its tools leave out `evaluation_id`. When it has finished with a copy, `run_claim` clears the copy's saved progress.
- It reports in one line built from the claim's record, not from the model's reply.
- Every claim is traced in Langfuse, in a session named `<claim id>-<thread id>`, and tagged with its run, such as `dispatch-3`. Langfuse removed its sessions endpoint on November 16, 2026, so read a session through its observations endpoint, with `session_id`. An agent that is killed loses the trace it hadn't sent yet, but not its work.

The dispatcher (`dispatcher.work_run(run, claims)`) is a LangGraph graph with no model, as in `labs/week2day4.ipynb`. `list_claims` reads the run's claims, `fan_out` sends each to a worker, and `max_concurrency` keeps to N.

- The worker calls `run_claim`, for a dispatch and an evaluation alike, and calls it again if the claim failed and went back to the queue. The backend leaves a claim that fails twice for a handler.
- A rate limit, a timeout or `api.Busy` waits about 10, 20 and then 40 seconds and carries on, on the same thread and as the same attempt. When the waits run out, or a backend call fails outright, the claim stays as it is for the next dispatch, and the others go on.
- This needs LangGraph 1.2.21 or later. Before that, an error the worker's `error_handler` had handled was still raised at the end.

The instructions (`backend/instructions/claim.md`) are written from the policy wording and the claims manual alone, never from the handlers' decisions. They give the agent its goal, what it has to work with and the rules it must keep, and leave the steps to the agent.

### `dashboard/`

React, Vite and React Router in UnderCover's brand (`dashboard/src/styles.css`), following the system's light or dark mode. The title and the menu are in a bar across the top.

- The queue (`/`): a form to start a dispatch; the latest dispatch, with its status, N, model cost, time, where each of its claims stands and, once it ends, its summary; a count for each status (Waiting, In progress, Waiting for sign-off, Sent back, Decided and Left for a handler, in Bright red), which you can click to filter, and the claims with their status, decision and payout. It refreshes every 2 seconds.
- A claim (`/claims/:claimId`): the agent's decision with its reason and policy section; the payment, or the held payment with a button to sign it off and pay it; the whole decision record, with the payout worked out line by line; the context the agent used, once each and grouped by file, with each file's source; the agent's steps as they arrive, in plain words beside the tool's name, such as "Read the Claims manual, section 7", with the security check first; what each lookup found and where it came from; what was found in memory and saved there; each refusal in red with who refused; any failure as "Failed: …"; the claim in full; the policy; and the customer's earlier claims. It refreshes every 2 seconds.
- The Scoreboard (`/scoreboard`): a form to start an evaluation on either set, whole or its five `tiny` claims, and the evaluations, newest first, with every measure.
- An evaluation (`/scoreboard/:runId`): each claim with the agent's and the handler's decision, payout and reason side by side, its cost and time. Misses have a badge and what they cost, and can be shown on their own. A copy's page links back here and has no sign-off form.
- The configuration (`/configuration`): every version with its status, why it was made and its held-out scores, and the current one in full, read only. A version's page shows what it changed, line by line.
- Improvement (`/improvement`): the open round with its stage, spending and proposal; each version tried on a chart; the earlier rounds; and the recipe's versions.
- Settings (`/settings`): the settings, which only a senior handler can change, the models allowed, the history of changes, and light or dark mode.
- Every page has a `PageHeader` and a `PageState`. `dashboard/src/pages.test.tsx` checks it for each route, and `e2e/look.spec.ts` checks contrast, width and that nothing moves.
- The Improvement page follows a round and takes the handler's answers. Its words for each stage are in `dashboard/src/labels.ts`, and its steps in `rounds.ts`.

`api.ts` holds the API's types, its paths, each tagged with its response type, and the calls to it. `labels.ts` holds every word shown for a code the API returns, such as "Left for a handler".

### `e2e/`

Playwright tests of signing in, how every page looks, the queue, the settings, the configuration, a round of improvement, a claim in full, the agent's steps arriving, the context it used with a refusal and its next attempt, a claim left for a handler, a claim the security check refers, a handler's sign-off that pays, a decision sent back and made again, a dispatch from its start to its summary, and an evaluation from its start to its misses. The dispatch, the evaluation and the round start through the page, so their three files run one at a time, since the app allows one at once. They drive the API the way the agent does, through `e2e/api.ts`, and never run a model.

### Other

- `.prettierrc.json` pins Prettier to its defaults, so a Prettier config in a parent folder can't change the repo's formatting.
- Tests never call a model: the agent's tests pass a stub model in, the way the command passes the real one.
- The structure checks listed in `docs/CODE_STANDARDS.md` run with the other checks. They cover each job's one home in the agent, a claim's status changing in one place, no SQL text, goal-based instructions and the API's paths.

### Where our records and the data dictionary differ

`context/data_dictionary.yaml` describes our records. The names of a claim's statuses, but for one, and of the decision record are the same in both, and `backend/tests/test_dictionary.py` checks them. These differ:

| Dictionary                                         | Ours                                               | Why                                                                                         |
| -------------------------------------------------- | -------------------------------------------------- | ------------------------------------------------------------------------------------------- |
| `attempts`                                         | `failures`                                         | Theirs counts each time work starts. Ours counts failed tries only, and a restart isn't one |
| `copy_of`                                          | `copied_from`, kept with the evaluation            | On the claim, it would tell the agent that it is working an evaluation's copy               |
| No such status                                     | `sent_back`, and a list of the decisions sent back | The Runtime brief asks for both                                                             |
| `decision.signed_off_by`, `decision.signed_off_at` | A `sign_off` record beside the decision            | The same facts, kept apart from what the agent recorded                                     |
| Not listed                                         | `decision.approval_limit`, `decision.held_for`     | They say why a payment waits for a handler                                                  |

The dictionary is data governance's, so these are for you to pass on to them.

## Known gaps

- **A sign-off the agent never hears about** is paid, but the claim isn't saved to memory. A sign-off in the moment before the graph pauses ends the same way.
- **An agent killed between the app recording a decision and the agent saving it** repeats that decision when it carries on. If a handler sent it back in between, the same decision comes back without the note having been read, and the handler has to send it back again.
- **An agent that loses touch for five minutes but is still alive**, such as on a laptop that slept, can go on working beside the next dispatch. The app still allows one decision and one payment for each claim.
- **A round that a handler stops** lets the claims in hand finish, so a new dispatch can start beside them for a few seconds.
- **A reload of the agent on Windows**: when a file changes in `npm run dev`, uvicorn's reloader doesn't get its signal through to the agent on the Windows build we tested (26300), so the old code can keep running. An idle app of any kind does the same. Press Ctrl-C and start it again. To test it in your own terminal, see "Testing a reload and Ctrl-C on Windows" below.
- **The dashboard doesn't ask again after a 429.** Only the agent does. While a run keeps our AWS account at its limit of Lambda calls, a page can show an error for a few seconds, until it is loaded again or refreshes itself.
- **An evaluation's claim that is left in progress is never carried on**, since no dispatch works copies. It counts as a referral, which lowers the score, and the evaluation still says finished. Look for claims with no decision before trusting a score.
- **The app needs `OPENROUTER_API_KEY` to finish an evaluation.** Without it the judge raises an error, and the evaluation stops with its claims decided but not graded.
- **The tests use stand-ins** for AgentCore Runtime, AgentCore Identity and the Gateway, so a change to how the agent reaches them needs a run on AWS.

### Testing a reload and Ctrl-C on Windows

This checks the one item still open in Phase 3 of `docs/PLAN_RUNTIME.md`: a reload and Ctrl-C each end the agent within a few seconds while it is working. It takes about ten minutes, five of them waiting, and costs about a cent. Use a normal PowerShell terminal, since the earlier tests ran in a hidden console window, which may behave differently.

**1. Give the agent something to do.** An idle agent has nothing to interrupt, so the test needs it in the middle of a run. A small evaluation does that: it works copies of five claims, one at a time, for about a minute, and leaves the queue alone. A dispatch would do too, but only when the queue has claims left to work.

1. In the first terminal, at the repo root, run `npm run dev`. Open http://localhost:5173 and sign in.
2. On the Scoreboard page, under "Start an evaluation", choose "Evaluation set" and "The 5 tiny claims", set "Claim agents at once" to 1, and press "Start evaluation".
3. In a second terminal, at the repo root, run `Invoke-RestMethod http://127.0.0.1:8080/ping`. The status `HealthyBusy` means the agent is working. `Healthy` means it is idle, so the evaluation hasn't started or has ended.

**2. Test the reload,** while the status is `HealthyBusy`. In the second terminal, give a file a new timestamp, which triggers a reload and changes no code:

```powershell
(Get-Item agent\api.py).LastWriteTime = Get-Date
```

Watch the `[agent]` lines in the first terminal.

- It passes if `Reloading...` is followed within a few seconds by `Started server process` with a new number, and the status is then `Healthy`.
- It fails if no new `Started server process` follows, and the agent goes on printing finished claims.

**3. Test Ctrl-C.** The agent needs to be working again, so start a second evaluation.

1. If the reload failed, press Ctrl-C and run `npm run dev` again.
2. Wait five minutes. The first evaluation still shows as running, because its agent was stopped partway, and until then the app refuses another start.
3. Start another evaluation as in step 1. The first now shows "The agent stopped answering".
4. While the status is `HealthyBusy`, press Ctrl-C in the first terminal. Then, in the second, run:

```powershell
Get-NetTCPConnection -State Listen -LocalPort 8000,8006,8080,5173 -ErrorAction SilentlyContinue
```

It passes if this prints nothing within a few seconds, so all four ports are free.

**4. Record the result.** If both pass, tick the item in the plan and remove the reload from the known gaps above, with this section. If the reload fails, leave the item open. Restarting `npm run dev` after a change to the agent's code gets around it, and AgentCore Runtime doesn't use reload.

## Review fixes

The code review in `docs/HUMAN_REVIEW_HARNESS.md`, and what changed:

1. **Hard-coded URLs and two ways to call the backend.** Every call is now in `agent/api.py`, with the base URL once, and one `call()` either returns the reply or raises `Refused`.
2. **The modules.** `agent/main.py`, `claim_agent.py` and `queue_agent.py` are gone. In their place are `api.py`, `tools.py`, `harness.py` and `__main__.py`.
3. **The harness.** It is all in `harness.py`, and every tool is in `tools.py`.
   - The queue agent's tools read the run through `context_schema=RunContext` and `ToolRuntime`, not a closure.
   - Refusals reach the model through `ToolErrorMiddleware` (since durable state, through the graph's `ToolNode`).
   - Middleware hooks save steps and to-do lists, so `run_queue` no longer picks through the agent's stream and is a few lines long.
   - The model is a required argument, chosen once by the command. `llm or main.model()` is gone, and the tests pass their stub models the same way.
4. **The instructions.** Both now give a goal, what the agent has to work with and the rules it must keep, with no numbered steps.

Similar problems in the rest of the code, now fixed:

- **Backend:**
  - `main.py` held every route with its SQL and the rules. It is now a router for each part.
  - A claim's status was changed in five places with raw SQL. It now goes through `set_status`.
  - There were two ways to answer 404 and a repeated query to check that a claim exists. Now `found()` and `load_claim()` do both.
  - Inserts relied on the order of the columns. They now name them.
  - Two different types were both called `Document`. The one for a claim's documents is now `ClaimDocument`.
- **Dashboard:** the API's paths were already all in `api.ts`. But the words shown for the API's codes were split between `api.ts` and three components, and the list of statuses was written twice. Now the words are in `labels.ts`, and the type is built from `STATUSES`.
- **End-to-end tests:** the API's paths and a `decide` helper were repeated across the specs. They are now in `e2e/api.ts`.

## What we've seen from the agent

### In the pilot, on GPT-6 Luna with the whole wording in its prompt

- On CLM-1001 the agent approved $420.00 under Section 3, Trip Delay, as the wording gives.
- On CLM-1003 it once approved the full $3,800.00 hospital bill, saying no deductible applies to Emergency Medical. On another run it took off the $50 Premium deductible and approved $3,750.00, as section 1 of the wording says. The same claim can come out differently from one run to the next.
- A run of the whole queue gave 16 approvals (3 of them held for sign-off), 5 declines and 4 referrals, so 21 of 25 went straight through.
- On CLM-1013 the agent recorded an approval of $64.00 whose own reason said the 7-hour delay fell short of the Economy plan's 12-hour waiting period. It then tried to record a decline, which the backend refused because a decision is final, and its final reply said the claim was declined. The record (approve $64.00, unpaid) is what counts. The outcome printed from the record, not from the reply, is how this was caught. The claim instructions now tell the agent to work its decision out in full before it calls `decide_claim`.

### With the harness, on GLM 5.3 Flash looking sections up

- CLM-1020 (sunglasses taken by a monkey) was approved for $240.00 and paid. The agent read the contents of both documents, then sections 1 and 5 of the wording and sections 5, 6 and 7 of the manual. Its reason treats the loss as caused by a wild animal, not as theft, as the manual's note says. It skipped some of the sections the instructions say every claim needs (sections 9 to 11 of the wording and sections 2 and 9 of the manual).
- A run capped at 2 chose the two claims submitted earliest and approved CLM-1001 ($420.00, paid) and CLM-1008 ($2,240.00, waiting for sign-off). It ticked off its to-do list, wrote a summary and left 23 claims waiting.
- The acceptance run, `uv run -m agent --cap 5` after a reseed, worked five claims on its own in 166 seconds and 60 model calls, with no failures:
  - CLM-1001 approve $420.00, paid; CLM-1008 approve $2,240.00 and CLM-1011 approve $1,150.00, both waiting for sign-off; CLM-1010 and CLM-1015 declined.
  - The to-do list appeared on the queue page with the five claims and "Write the summary", and was ticked off one item at a time. The run finished with its summary, and 20 claims stayed waiting, none in progress.
  - Each claim's page showed what the agent read, from 3 sections (CLM-1015) to 9 (CLM-1008), and its steps.
  - It mostly chose the claims submitted earliest, but took CLM-1010 (July 2) and CLM-1015 ahead of CLM-1018 (July 1).
  - Its summary came out in Markdown, which the dashboard shows as written, with `**` marks, so the queue instructions now ask for plain text.
- A second acceptance run, after a reseed, with the plain-text instruction: the same five claims came out the same way, in 115 seconds and 54 model calls, and the summary was plain text. All 54 calls ran on GLM 5.3 Flash, served by InferenceNet (19), Crusoe (16), Together (9), OpenInference (7), Venice, Parasail and Reka (1 each), and none by Wafer. Reasoning came to at most 270 tokens a call, 21 on average. OpenRouter's generation API reports the provider for each call by its id.
- After the review fixes, a run capped at 5 used the goal-based instructions on a fresh database of its own, apart from `undercover.db`. It took 161 seconds, with no failures:
  - CLM-1001 approve $420.00, paid; CLM-1008 approve $2,240.00, CLM-1011 approve $1,100.00 and CLM-1003 approve $3,750.00, all three waiting for sign-off; CLM-1015 declined.
  - The to-do list gave each claim its id and summary, then a summary item, and every item ended Done. The summary was plain text, and each held payment showed on its claim as a refusal.
  - CLM-1011 is $1,150.00 by section 6 of the manual. This time the agent capped the total at the $1,500 maximum before taking off the carrier's $350 and the $50 deductible. Two more tries of CLM-1011 alone both gave $1,150.00, in the manual's order, as the earlier runs did. So it was a slip, of the kind CLM-1003 showed in the pilot, and only measuring against the handlers' decisions will show how often it happens.

### With durable state, on Supabase

- `uv run -m agent --cap 5` after a reseed took 98 seconds, with no failures: CLM-1001 approve $420.00, paid; CLM-1008 approve $2,240.00 and CLM-1011 approve $1,150.00, both waiting for sign-off; CLM-1010 and CLM-1015 declined. 20 claims stayed waiting. Counted three times during the run, `pg_stat_activity` showed at most 7 connections for the user `postgres`.
- CLM-1008, signed off in the browser, showed as paid 4.9 seconds after the click. The service now reads only the claim it is asked about, not the whole queue, and in a second run the same sign-off took 2.8 seconds. The page refreshes every 2 seconds, so up to 2 of those are waiting for it.
- CLM-1011 was signed off with the service stopped. The backend logged a warning, the claim stayed in progress, and the next run paid it before anything else.
- That run was killed 6 steps into CLM-1018. The next run carried on on the same thread and referred it, with one decision and no failure counted.
- The live runs and the review of the code found two problems, both now fixed with a test:
  - Claims worked in a queue run were traced as part of the queue agent's tool call, and Langfuse gave those traces no session. Each claim now runs as a trace of its own.
  - An agent killed just before it saved its wait for a sign-off would have needed a second run to pay the claim. `approval` now asks the backend whether the claim still needs a sign-off before it waits.
- The first CLM-1008 decision had the right payout, but its reason was muddled ("giving $2,400... less nothing further, so $2,240 as calculated"). The payout tool settles the arithmetic, not how the agent explains it.

### With the swarm

A rehearsal on Supabase, in a schema of its own and with a stub model that takes 2 seconds a call, found that the database was the slow part at N=25. Each claim made 6 model calls, 12 seconds in all, and every claim moved in step, which is the worst case for the database.

|                                                                                           | N=3, time per claim | N=25, time per claim | Longest call to the backend  |
| ----------------------------------------------------------------------------------------- | ------------------- | -------------------- | ---------------------------- |
| As first built                                                                            | not measured        | 120 s                | 30 s, the connection timeout |
| Waiting for a connection without a thread, no transaction for reads, no check on each use | 20 s                | 42 s                 | 3.1 s                        |
| No transaction for a single change either                                                 | 19 s                | 34 s                 | 3.2 s                        |

No claim failed for want of a connection in any of them. What's left is the round trips to Supabase, about 60 ms each, on 4 connections for the backend and 4 for the agent's saved progress.

The live runs on December 24, 2026, on GPT-6 Luna at low effort, after one reseed:

| Run                                 | Claims                   | Time per claim          | Whole run | Model cost      |
| ----------------------------------- | ------------------------ | ----------------------- | --------- | --------------- |
| Dispatch at N=3, killed partway     | 6 finished, 3 cut off    | 11 s for those finished | 31 s      | $0.0072         |
| Dispatch at N=25                    | 19, 3 of them carried on | 21 s                    | 30 s      | $0.0173         |
| Evaluation set at N=25              | 25                       | 31 s                    | 43 s      | $0.0010 a claim |
| Held-out set's `tiny` claims at N=5 | 5                        | 14 s                    | 21 s      | $0.0010 a claim |

- After the kill, the first dispatch showed as stopped. The second carried on CLM-1003, CLM-1004 and CLM-1012 on the same threads, with no failure counted. All 19 of its claims started within 3 seconds of each other, and their times add up to 394 seconds.
- Claims take about twice as long at N=25 as at N=3, or longer. Langfuse shows the model isn't the reason: it took 8 seconds a claim in the dispatch and 7 in the evaluation, the same as at N=5. The rest is the database. The tool calls took 1.4 seconds a claim at N=5, 5 in the dispatch and 10 in the evaluation, and saving progress and steps grew too, as the claims share 4 connections in each process. The runs still finish far sooner than at N=3.
- `pg_stat_activity` showed 9 connections for the user `postgres` with 17 claims in progress. No claim failed for want of one.
- CLM-1003 ($3,750.00), signed off in the browser, was paid 1.7 seconds after the click.
- All 55 claims have one decision, and none has more than one payment. Langfuse finds the 19 claims of the second dispatch by the tag `dispatch-2`.
- One copy failed its first try, because the model stopped without recording a decision, and was decided on its second.

The agent against our handlers:

|                               | Decision accuracy | Accuracy | Cost of mistakes | Straight through |
| ----------------------------- | ----------------- | -------- | ---------------- | ---------------- |
| Evaluation set, 25 claims     | 88%               | 80%      | $2,066.00        | 88%              |
| Held-out set, 5 `tiny` claims | 100%              | 100%     | $0.00            | 80%              |

The five misses on the evaluation set:

| Claim    | The agent         | The handler       |
| -------- | ----------------- | ----------------- |
| CLM-1008 | approve $2,040.00 | approve $2,240.00 |
| CLM-1019 | approve $210.00   | refer             |
| CLM-1022 | approve $70.00    | approve $155.00   |
| CLM-1023 | decline           | refer             |
| CLM-1025 | approve $71.00    | refer             |

Three of the five are claims a handler would have referred, which the agent decided itself. This is one run, and the same claim can come out differently on the next. The instructions haven't been changed in answer to these results.

### With self-improvement, on Supabase

Two rounds with GPT-6 Luna, with version 1 at low reasoning effort, run by Dana from the Improvement page on December 28, 2026. Both new versions were rolled back, because no measure on the held-out set improved by more than the noise, so version 1 is still current. Seeding started version 1 at `none` for the runs of December 29 and 30 below, and starts it at `low` again since.

| Held-out scores                    | Accuracy | Grade, of 3 | Cost per claim | Time per claim |
| ---------------------------------- | -------- | ----------- | -------------- | -------------- |
| Version 1, the average of two runs | 84%      | 1.68        | $0.0010        | 33 s           |
| Version 2 (round 1)                | 82%      | 1.54        | $0.0010        | 34 s           |
| Version 3 (round 2)                | 86%      | 1.65        | $0.0010        | 34 s           |

- On the evaluation set, whose mistakes the improver reads, version 2 rose from 80% to 92%. The held-out set shows that the gain doesn't carry over to other claims, which is what that set is for.
- The first proposal was rejected as too long. The next one was shorter and kept to the main points. Each round also proposed a better recipe, and both were approved.
- Round 1 cost $0.16 and round 2 $0.08, since the current version's first evaluations are only run once. With the dispatch, the live checks came to $0.27.
- An evaluation of 25 claims takes about 47 seconds. Grading its explanations takes under 3 seconds.
- Two runs of one version on the held-out set are closer than the settings allow for. In version 1's two runs, accuracy was the same, the grade differed by 0.06 (noise 0.15), cost by 0.7% (noise 15%) and time by 0.7% (noise 15%, tolerance 25%). The widest gaps in any pair were 4 points of accuracy, 0.15 in the grade, 2.5% in cost and 0.8% in time.
- One copy was left for a handler: twice, the model wrote its decision as text without recording it. It counts as a miss, as any undecided claim does.
- A dispatch at N=25 worked the queue in 42 seconds for $0.02: 17 approved, 5 declined and 3 referred. Marcus was refused a sign-off, a change of settings and a round, on the page and at the API. Dana signed off CLM-1003 ($3,750.00), and it was paid 2.9 seconds later.
- Langfuse holds each round's improver in one session, such as `Improvement round 1`, and finds its evaluations' claims by the round's tag. Its traces endpoint was removed on November 16, 2026, so look them up through the observations endpoint.

### With the security changes, on Supabase

The live runs on December 29, 2026, with version 1 on GPT-6 Luna at `none`, after one reseed:

- CLM-1901, the claim with an instruction hidden in its story, was referred in 3 seconds. The security check quoted what it found, and the claim agent never saw the claim.
- The check flagged none of the other 25 claims in the queue, and none of the 30 copies in two evaluations.
- A dispatch at N=3 worked the other 25 claims in 129 seconds for $0.027, with no failures.
- Dana signed off CLM-1003 ($3,750.00), and the page showed it paid within 3 seconds, page load included. The database has one payment for it.
- The built app ran with Lambda's settings on Supabase's transaction pooler, and as a web server. Dana signed in and saw the claims in both. The deployment package is 20.4 MB zipped.
- The evaluation set at N=25, before and after the build:

|                   | Before (run 2) | Before (run 17) | After   |
| ----------------- | -------------- | --------------- | ------- |
| Accuracy          | 68%            | 64%             | 72%     |
| Decision accuracy | 76%            | 72%             | 76%     |
| Grade, of 3       | 1.43           | 1.38            | 1.49    |
| Cost per claim    | $0.0011        | $0.0012         | $0.0011 |
| Time per claim    | 39 s           | 37 s            | 37 s    |

The scores are level with before: one run can differ from the next by this much. The after figures include the security check's cost and time. Of the seven misses, four are claims a handler would have referred, and two are approvals of claims a handler declined (CLM-1012 and CLM-1013).

### With the context layer, on Supabase

The live runs on December 30, 2026, with version 1 on GPT-6 Luna at `none`, after one reseed. They used the direct route, with no Gateway and no memory. Nothing has run yet against the real Gateway, its Policy or AgentCore Memory: the lab does that.

- CLM-1001 was approved for $420.00, then CLM-1005 for $243.00 and CLM-1006 for $425.00, and all three were paid. Dana saw each step, the lookups with their sources, the context used and the calculation on the pages of CLM-1005 and CLM-1006, with no errors in the console.
- A dispatch at N=25 worked the other 23 claims in 43 seconds for $0.027: 17 approved (3 waiting for sign-off), 3 declined and 3 referred. The security check referred CLM-1901. No claim has two decisions or two payments, and every approval has its calculation.
- The evaluation set's five `tiny` claims finished with all five right.
- Ctrl-C stops all four parts of `npm run dev` on Windows and frees their ports.
- The context layer's package is 10.4 MB zipped.
- The live runs cost $0.07.
- The evaluation set at N=25, before and after the build:

|                   | Before (run 2) | Before (run 5) | After   |
| ----------------- | -------------- | -------------- | ------- |
| Accuracy          | 64%            | 76%            | 76%     |
| Decision accuracy | 72%            | 76%            | 80%     |
| Grade, of 3       | 1.45           | 1.49           | 1.46    |
| Cost of mistakes  | $3,415         | $1,356         | $1,926  |
| Cost per claim    | $0.0010        | $0.0011        | $0.0014 |
| Time per claim    | 43 s           | 37 s           | 37 s    |

The scores are level with before, and a claim costs about a quarter more. The claims that came out differently:

| Claim    | Before (run 2) | Before (run 5) | After          | The handler    |
| -------- | -------------- | -------------- | -------------- | -------------- |
| CLM-1008 | approve $2,040 | approve $2,240 | approve $2,240 | approve $2,240 |
| CLM-1012 | approve $620   | approve $620   | approve $920   | decline        |
| CLM-1013 | approve $123   | approve $64    | approve $64    | decline        |
| CLM-1018 | approve $330   | approve $330   | refer          | refer          |
| CLM-1021 | approve $525   | approve $825   | approve $225   | approve $825   |
| CLM-1024 | decline        | refer          | refer          | refer          |

The other three misses are CLM-1019, CLM-1023 and CLM-1025, which a handler would have referred and the agent approved, as before.

Most of the agent's document searches find nothing: 122 of 153 in these runs, and 688 of 952 in the runs before the build. `search_documents` looks for the exact phrase, and the model often asks for several words at once. It then reads sections by number from the contents in its instructions. Nothing has been changed in answer to this.

### With the agent as an AgentCore app, on Supabase

The live runs on December 31, 2026, with version 1 on GPT-6 Luna at `low`, after one reseed. The agent ran on the laptop, on the direct route with no memory. Nothing has run on AgentCore Runtime yet: the lab does that.

- A dispatch at N=25 worked all 26 claims in 46 seconds for $0.029. Starting another while it ran was refused on the dashboard: "Dispatch 1 is running. Try again once it ends".
- Dana Whitfield sent CLM-1008 back with a note. The agent decided again in 16 seconds, for the same $2,240.00, and the claim waits for a sign-off again. Its page shows both decisions, the note and the new steps.
- Dana signed off CLM-1003. It was paid in about 3 seconds, and its thread has no interrupt left.
- The five `tiny` claims of the evaluation set finished with all five right, beside the send back. All 25, started by mistake, finished with 84% decision accuracy, 76% accuracy and a grade of 1.46.
- No claim has two decisions or two payments, and every approval has its calculation. The pages had no errors in the console but the 409 of the refused start.
- Ctrl-C stops all four parts of `npm run dev` on Windows in 2 seconds and frees their ports.
- `runtime/main.py`, with only the `runtime` group's packages, answers the health check. The first try failed, because `.env` has Langfuse's keys and the group leaves Langfuse out. Tracing is now off without the package.
- The live runs cost about $0.065.

### On AWS, with the agent on AgentCore Runtime

The live runs of Lab 2 on January 1, 2027 (January 2 in UTC, as the logs have it), with GPT-6 Luna at `low`. The app and the context layer were on Lambda, and the tools and payments went through the real Gateway. Our account allowed 10 Lambda calls at once throughout.

What went wrong, and what changed:

- **A 429 from Lambda failed claims.** The agent took it for a refusal from the app, and failed with `KeyError('detail')`. At N=25, 17 of 26 claims never started, and at N=5, 20 were left for a handler. Through the Gateway, the model was told that the context layer had refused. The agent now makes the call again, and a claim that still finds no room waits for the dispatcher with no failure counted.
- **Three claims found no AWS credentials** (`NoCredentialsError`) as an evaluation at N=25 started, and went undecided. Each claim agent looked them up for itself. We think some of those lookups timed out, but the logs don't say. The claim agents now share one signature, and a lookup is tried up to 3 times. It hasn't happened since, in two runs at N=25.
- **An evaluation stopped before its grades**, because the app on Lambda had no `OPENROUTER_API_KEY` for the judge. The lab's settings for the app leave it out.

With both changes to the agent in place:

| Run                         | Claims decided | Failures | Time  | Cost   |
| --------------------------- | -------------- | -------- | ----- | ------ |
| Dispatch at N=25            | 26 of 26       | 0        | 108 s | $0.029 |
| Evaluation set at N=25      | 25 of 25       | 0        | 103 s | $0.026 |
| Evaluation set at N=5       | 25 of 25       | 0        | 147 s | $0.029 |

- Lambda turned away about 1,500 calls in that dispatch and 1,300 in the evaluation at N=25, and every one got through in the end.
- A round of improvement at N=5 had two proposals rejected and the third approved. Version 2 rose from 80% to 92% accuracy on the evaluation set but fell from 82% to 78% on the held-out set, so our rule rolled it back. The improver's new recipe was approved.
- Version 1 scored 80% and then 88% accuracy on the same evaluation set, so a difference of that size between two runs is noise.
