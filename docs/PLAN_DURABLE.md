# Plan: durable state

This plan builds `docs/DURABLE.md`: the payout rules and tracing in the product, our records on Supabase, and a claim agent that waits for a handler's sign-off and carries on after a restart. It follows `docs/TECH_STACK.md`, `docs/CODE_STANDARDS.md` and `docs/PROCESS.md`. `docs/PLAN.md` and `docs/PLAN_HARNESS.md` are finished and stay as they are.

SIDENOTE: For consistency with the course, please read `labs/week2day3.ipynb` and build the solution in the same style as the lab. Where the lab and this brief differ, follow the brief.

There are six phases:

1. The payout rules and tracing
2. Our records on Supabase
3. The claim agent as a graph, which pays
4. Work that survives a restart
5. The agent's service, and a sign-off that picks the claim back up
6. The live run and the handover

## For your review

These are my readings of the brief where it leaves room. Please check them first, because changing one later means rework.

1. **An approval stays In progress until it is paid.** Today an approval up to $1,000 becomes Decided before it is paid. If the agent stopped between the two, nothing would show that a payment is still owed. With this change, "in progress" always means the agent has work left on the claim, whether it is undecided, approved or signed off. A handler sees a small approval as In progress for about a second longer.
2. **"A queue run that was stopped is finished by the next run."** The next run first carries on with every claim the stopped run left in progress, then works the waiting claims within its own cap. The stopped run's record is closed as Stopped, and the new run has its own record and to-do list. I don't reopen the old record, because the new run can have a different cap.
3. **What counts against the cap.** A stopped claim that still needs a decision counts, because it costs model calls. A claim that only needs paying doesn't. Every stopped claim is carried on, even if there are more of them than the cap.
4. **`uv run -m agent CLM-1001` carries on with that claim only.** It leaves other stopped claims for the next queue run, so naming one claim in a second terminal can't take over a claim that a live run is working.
5. **One queue run at a time, as today.** A new run takes over any claim in progress. If another run were really still going, both would work that claim. The backend would still record one decision and one payment, but the model calls would be wasted. I haven't added locks for this.

## How it fits together

```
 Dashboard (5173) ── sign-off ──▶ Backend (8000) ── 1. saves the sign-off, claim in progress
                                   ▲        │        2. answers the dashboard
                                   │        │        3. then calls the agent's service
                 every read and    │        ▼
                 write, over HTTP  │   Agent's service (8002)     uv run -m agent [--cap 5]
                                   │   carries on one claim       carries on stopped claims,
                                   │        │                     then the queue agent hands
                                   │        ▼                     out waiting ones
                                   └── The claim graph ◀──────────────────┘
                                            │ saves its state after every step
                                            ▼
 Supabase, schema "undercover": our records (backend only) and the checkpointer's tables (agent only)
 Langfuse: one session for each claim and thread
```

The claim graph, with the lab's node names where the job is the same:

```
START ─▶ agent ─▶ tools ─▶ check ─▶ approval ─▶ pay ─▶ END
           ▲  │     │        │ │ └────────────▶ pay
           │  │     │        │ └─ declined or referred ─▶ END
           │  │     └────────┴─ not decided yet ─▶ back to agent
           │  └─ no tool call ─▶ END (a failure: no decision)
```

A claim's states:

```
waiting ─start_claim─▶ in_progress ─decide_claim─▶ decided              (decline or refer)
   ▲                    │   ▲    │ └─decide_claim─▶ in_progress          (approve, up to the limit)
   │                    │   │    └───decide_claim─▶ awaiting_sign_off    (approve, over the limit)
   │                    │   └────────sign_off_claim──────────┘
   │                    └─pay_claim─▶ decided
   └─ fail_claim (only before a decision; the second time ─▶ left_for_handler)
```

## The code's layout

New modules are marked **new**. Modules that aren't listed stay as they are.

| Module | Its one job | Uses |
|---|---|---|
| `backend/payout.py` **new** | The payout rules, the approval limit from `data/company.json`, and `calculate_payout` | `db`, `records` (to read the policy), `models` |
| `backend/tables.py` **new** | The tables, as SQLAlchemy Core `Table`s | nothing |
| `backend/db.py` | The connection: which database, the engine, a connection for each request, and `one`/`found`/`now` | nothing |
| `backend/seed.py` | Reset the records from `data/` | `db`, `tables` |
| `backend/agent_service.py` **new** | The backend's one call to the agent's service | nothing |
| `backend/claims.py` | The rules for working a claim | `db`, `tables`, `payout`, `agent_service` |
| `backend/runs.py`, `backend/records.py` | As today, on SQLAlchemy Core. `runs.py` no longer fails claims | `db`, `tables` |
| `agent/api.py` | Every call to the backend, now with `calculate_payout` | nothing |
| `agent/tools.py` | Every tool: the claim agent gains `calculate_payout` and loses `pay_claim` | `api` |
| `agent/harness.py` | The model, the claim graph, the checkpointer, tracing, the queue agent and its middleware | `api`, `tools` |
| `agent/service.py` **new** | The agent's web service: `POST /claims/{claim_id}/resume` | `harness` |
| `agent/__main__.py` | The command | `api`, `harness` |
| `e2e/agent-service.ts` **new** | The stand-in for the agent's service on port 8003 | nothing |

`harness.py` loses `RecordSteps` and the claim agent's middleware and gains the graph's nodes. If it stops reading as one job, I'll say so in the phase's review rather than add a fifth module, because the brief sets the agent's parts.

## What the frameworks give us, and what we write

I read the installed versions' source and tried the behavior marked "tested" in a scratch script, with no model or network.

**LangGraph 1.2.12 and its Postgres checkpointer 3.1.2**

- `StateGraph`, `add_messages`, `interrupt()`, `Command(resume=...)` and `durability="sync"`, as in the lab.
- `graph.get_state(config)` says how to carry on (tested):
  - no saved state: the claim was started but its first step never ran, so invoke with the starting state
  - an interrupt: invoke with `Command(resume=<the sign-off>)`
  - anything else: invoke with `None`, which runs the unfinished step again
- A graph that pauses inside the queue agent's `work_claim` tool returns to the tool and doesn't pause the queue agent (tested).
- `ToolNode` runs the tools. Its `handle_tool_errors` returns backend refusals to the model, and has to name `ToolInvocationError` too, or a call with bad arguments would crash the claim (tested). Its `wrap_tool_call` records each result, as the middleware does today.
- `RetryPolicy` on the nodes retries backend calls that can't connect or time out. LangChain's `with_retry` on the model retries model calls, so a failed model call is retried without recording its steps twice.
- `PostgresSaver` runs one query at a time behind a lock, so a `ConnectionPool` of one connection is enough for each agent process. The pool replaces a dropped connection, which a long-running service needs.
- Ours: the nodes, the edges, and the 30-call limit, which counts the model's messages in the saved state so it holds across a restart.

**SQLAlchemy 2.1.3**

- `postgresql://` already means psycopg 3, so `DATABASE_URL` works as it is.
- `Numeric(12, 2)` for money (`REAL` in Postgres is only accurate to about six digits) and `JSON` for nested records, which replaces our own `json.loads`.
- `with_for_update()` locks a claim's row on Postgres and does nothing on SQLite.
- `pool_size=4, max_overflow=0, pool_pre_ping=True`.
- It is only in the `server` dependency group now, which `uv sync` doesn't install, so it moves to the main dependencies. `psycopg-pool` is added there too, since we'll import it directly.

**Langfuse 4.16.0**

- `CallbackHandler`, as in the lab. A `langfuse_session_id` in the run's metadata puts every trace of a claim in one session, even from different processes. It sends what is left when the process exits normally.

**FastAPI:** `BackgroundTasks`, in the backend (to call the service after answering the dashboard) and in the service (to work the claim after answering the backend).

## Key choices, and why

- **`decide_claim` stays a tool.** The lab has a `decide` node that calls the model once more for a structured decision. The brief wants refusals returned to the model, and our handlers see the decision among the steps, so the tool stays.
- **The `check` node reads the claim from the backend after a decision** and puts its status, decision and payout in the state. The edge that follows chooses the way from those. The graph therefore never compares a payout with the limit, and it follows the record, not the model's message. It runs only after a `decide_claim` call. A refused decision leaves the claim undecided, so the agent gets the refusal and tries again.
- **The agent has no closing reply.** The graph goes straight from the decision to the payment, so "When you finish" leaves the instructions. The one-line report has always come from the claim's record.
- **The instructions go into the saved state** as the first message when a claim starts. A claim that carries on days later uses the instructions it began with, and the service can start before the backend is up.
- **A thread belongs to one attempt, and the claim remembers it.** `start_claim` takes a new thread id and saves it on the claim, so any process can find the thread. A failed claim starts again on a new thread, which is what "starts afresh" means. The lab uses the claim id as the thread id, which would bring back the failed attempt's messages.
- **Being stopped is not a failure.** Ctrl-C or a kill runs no failure code, so the claim simply stays in progress. An error before the decision calls `fail_claim`, as now. An error after the decision leaves the claim in progress for the next run to finish, because a decision is final.
- **Repeats count as done, in the backend.** The same decision (all four fields) or the same payment returns the claim. A different one is refused with a 409. Each change locks the claim's row and checks and writes in one transaction, so two processes can't both pass the check.
- **A step can be recorded twice after a restart**, if the agent stops after posting a step and before saving its progress. The claim's steps then show that line twice. The decision and the payment are never doubled.
- **The payment records the sign-off itself.** `pay_claim` copies the handler and the time from the saved sign-off. The agent doesn't supply them.
- **The sign-off is committed before the service is called.** The call has a short timeout, and if it fails the backend logs a warning. That is the one place the backend catches an exception. The claim stays in progress and the next run pays it.
- **Reseeding replaces our tables and leaves the checkpointer's.** Old threads are never looked up again, since every attempt has a new id. This keeps the backend from knowing about the agent's tables, and lets you reseed while the service is running.
- **Only the queue agent's claims are traced, not its own planning,** because the brief asks for each claim's work. With no Langfuse keys in `.env`, tracing is off and the agent still works.
- **Connections:** the backend has at most 4, the service 1 and a run 1. With a reseed's own connection that is 7 at most, against the limit of 12 in the brief.
- **The tests can't reach anything live.** The fixtures clear `DATABASE_URL` and replace the backend's client for the agent's service. Playwright sets `DATABASE_URL` to empty for its backend, so a value exported in your terminal can't make the tests reseed Supabase.

## Changes to the API

Every operation still has an `operation_id`, a one-line docstring and no optional inputs.

| Operation | Change |
|---|---|
| `calculate_payout` **new** | `POST /api/policies/{policy_id}/payout`. Takes the benefit, the lines and what others have paid. Returns the calculation, the payout and whether it needs sign-off |
| `start_claim` | Takes the thread id and saves it on the claim |
| `get_claim` | Adds `thread_id`. A payment adds `signed_off_by` and `signed_off_at`, both null when no sign-off was needed |
| `decide_claim` | An approval up to the limit stays in progress. A repeat returns the claim |
| `pay_claim` | Marks the claim decided and records the sign-off. A repeat returns the claim |
| `sign_off_claim` | Records the sign-off, moves the claim to in progress and calls the agent's service. No longer pays |
| `fail_claim` | Refused with a 409 once the claim has a decision |
| `start_run` | Still closes an earlier run as stopped, but no longer fails its claims |

The agent's service has one operation, `resume_claim`: `POST /claims/{claim_id}/resume`. It answers 202 at once and then works the claim.

## Not in this build

- Rejecting a held payout, which the brief leaves for later.
- A dispatcher, claims worked in parallel, evaluations and sign-in, which belong to later builds.
- Scoring the payout tool against `data/evals/`. Nothing here opens that folder.
- Having the service pick up stopped claims when it starts. The brief gives that job to a run.

---

## Phase 1: The payout rules and tracing

**What it builds.** The two improvements our team has already proven, on the agent as it stands, so that later phases move code that works.

- `backend/payout.py`, from `labs/week2day1_payout.py`. The approval limit and the meal allowance come from `data/company.json`. `claims.py` uses its rule for what needs sign-off, so the limit is applied in one place.
- `calculate_payout` in the API, in `agent/api.py` and as a tool, with the lab's descriptions of each argument. The tool fills in the lab's defaults, such as a quantity of 1, and the API requires every field.
- The claim instructions say to work out an approval's payout with the tool and record the amount it returns.
- Tracing: `__main__.py` chooses the callbacks once and passes them in, as it does the model. Each claim's session is `<claim id>-<thread id>`.
- The dashboard's label for the new step: "Worked out the payout".

**Success criteria**

- [x] pytest covers each rule: an item's limit and quantity, Electronics Plus, the cash limit, hotel nights and rooms, meals without receipts, the deductible, the benefit's maximum, the trip cost cap, and a total below zero
- [x] The lab's example (`POL-2201` is in the lab's own data, so on an Economy policy from our queue) gives the lab function's result to the cent, and so does a sweep of every plan and benefit, compared once by script
- [x] API: a payout of $1,000.00 has `needs_sign_off` false and $1,000.01 has it true. An unknown policy gives 404, and a line with no `quantity` gives 422
- [x] The OpenAPI test also checks nested inputs for optional fields, and passes
- [x] A test checks that the agent's benefits and kinds of line match the backend's
- [x] pytest, stub model: the agent calls `calculate_payout`, the result comes back to it, and both are recorded as steps
- [x] pytest: a claim's run carries the callbacks it was given and the session `<claim id>-<thread id>`. With no Langfuse keys there are no callbacks
- [x] After a reseed, `uv run -m agent CLM-1011` on the default model calls the payout tool, and Langfuse's API returns its session with a trace (through the observations endpoint, because Langfuse removed its sessions endpoint on November 16, 2026)
- [x] `npm run check` passes

## Phase 2: Our records on Supabase

**What it builds.** The same backend on either database, with each query written once.

- `backend/tables.py`, and every query in `claims.py`, `runs.py`, `records.py` and `seed.py` rewritten in SQLAlchemy Core.
- `backend/db.py`: Postgres when `DATABASE_URL` is set, with `search_path` set to `undercover` on the connection. Otherwise SQLite, as today.
- A claim is read in one query instead of four, because each query now crosses the internet.
- The seed creates the `undercover` schema on Postgres, and replaces our tables in one transaction. The backend seeds at startup when there is no `claims` table, on either database.
- `npm run seed` reseeds the database in `.env`, and `npm run dev` passes `.env` to the backend. `uv run -m backend.seed` alone still resets the local SQLite file.
- The structure checks are rewritten for SQLAlchemy: the engine is created only in `db.py`, a claim's status is set only in `set_status`, and there is no raw SQL outside `db.py` and `seed.py`.

**Success criteria**

- [x] Every existing backend test passes on SQLite with its expectations unchanged. Only tests that open the database file directly change how they do it
- [x] pytest: with `DATABASE_URL` set, the engine is Postgres with the `undercover` search path, a pool of 4 and no overflow (checked without connecting). With it empty or unset, it is SQLite
- [x] `npm run seed` reports 25 claims, 50 policies, 49 customers and 3 handlers, names the database and doesn't print its password
- [x] Through the Supabase MCP server: the `undercover` schema has our tables with those counts, and `public` and `lab` are unchanged
- [x] `npm run seed` works a second time, including while `npm run dev` is running with the queue page open
- [x] With `npm run dev` running, `GET /api/claims/CLM-1001` returns the same JSON from Supabase as from SQLite, and the queue and claim pages work in the Playwright MCP browser with no console errors
- [x] `npm run check` passes with `.env` moved out of the way

## Phase 3: The claim agent as a graph, which pays

**What it builds.** The hand-written graph, with paying as a step and the pause before it.

- In `harness.py`: `ClaimState`, the nodes `agent`, `tools`, `check`, `approval` and `pay`, the edges, and `claim_graph(model, checkpointer)`. The checkpointer is `PostgresSaver` from the command and `InMemorySaver` from the tests.
- The backend's rules from "Changes to the API": thread ids, repeats, an approval in progress until paid, and a sign-off that no longer pays.
- `pay_claim` leaves the tools. The instructions say that UnderCover pays an approval once it is recorded, and lose "When you finish". The `pay` node records its call and result as steps, so the claim page still shows the payment.
- `uv run -m agent CLM-1003` pays a claim that has been signed off, by resuming its thread. Until Phase 5 this is how a signed-off claim gets paid.
- The dashboard: the button reads "Sign off", since signing off no longer pays. An approval in progress reads "The agent is paying this claim." The `pay_claim` step reads "Paid the claim".

**Success criteria**

- [x] API: repeating a decision returns 200 and the claim, with one decision. A different decision gives 409
- [x] API: repeating a payment returns 200 and the claim, with one payment and its first `paid_at`. A different amount gives 409
- [x] API: over the limit, paying before the sign-off gives 403. After it, the claim is in progress with no payment. Paying then gives `decided`, with the handler and the time on the payment
- [x] API: `fail_claim` on an approved, unpaid claim gives 409 and changes nothing
- [x] pytest, stub models and `InMemorySaver`:
  - an approval up to the limit is decided and paid with no pause, and its steps are recorded in order
  - an approval over the limit stops at `approval` with no payment, and the report says it is waiting for sign-off
  - after a sign-off, the claim is paid once on the same thread, with no more model calls
  - a refused decision goes back to the model, which then records a valid one
  - a tool call with bad arguments goes back to the model
  - a decline and a referral end with no payment
  - the 31st model call fails the claim
  - a model error is retried, and so is a backend call that times out
  - a claim that fails with an error starts again on a new thread, with none of the old messages
- [x] pytest: every existing queue agent test passes, with approvals now paid
- [x] A structure check: the graph and the checkpointer are built only in `harness.py`, and no module in `agent/` names the limit
- [x] vitest: the new button and the "is paying" text
- [x] Playwright: a sign-off shows In progress. After the test pays through the API, the page shows Paid and who signed off
- [x] After `npm run seed`, `uv run -m agent CLM-1003` on the default model stops for sign-off if it approves over the limit, and Supabase has its thread in `undercover.checkpoints`
- [x] `npm run check` passes

## Phase 4: Work that survives a restart

**What it builds.** The next run picks up whatever the last one left.

- `carry_on(claim_id)` in `harness.py`: finds the claim's thread, chooses how to carry on from its saved state, and reports in one line. Naming a claim and starting a run both use it.
- A queue run first pays the approved or signed-off claims left in progress, then carries on with the undecided ones, then hands over to the queue agent. The queue agent is told what was carried on, so its summary covers it.
- Claims carried on for a decision go into the run's started claims. That counts them against the cap, and allows a retry if one fails. `within_reach` must not go below zero when they fill or pass the cap: today a negative count would slice the list wrongly and offer claims beyond it.
- With only stopped claims and none waiting, `uv run -m agent` still carries on.
- `start_run` no longer fails the claims a stopped run left.

**Success criteria**

- [x] pytest, with a stub that raises `KeyboardInterrupt` partway:
  - after the first steps, the next run carries on with the same thread, `failures` unchanged and one decision, and the tools that had finished are not called again
  - stopped after the backend saved the decision but before the graph saved its step, it ends with one decision
  - stopped after the backend saved the payment but before the graph saved its step, it ends with one payment
  - stopped after `start_claim` but before the first step, it starts on the same thread
- [x] pytest: a claim signed off while the agent was away is paid by the next run, before any waiting claim is started
- [x] pytest: a run with a cap of 2 and one stopped claim works that claim and one waiting claim. With a cap of 1 and two stopped claims, it works both and starts no others
- [x] pytest: a claim that is carried on and then fails goes back in the queue with `failures` up by one, and its next try has a new thread
- [x] pytest: an error while paying leaves the claim in progress with its decision, and the next run pays it
- [x] pytest: starting a run after a stopped one closes the old run and leaves its claim in progress with no `error` step
- [x] pytest: `uv run -m agent CLM-1001` carries on with that claim and leaves another stopped claim alone
- [x] `npm run check` passes

## Phase 5: The agent's service, and a sign-off that picks the claim back up

**What it builds.** The link from the dashboard's button to the payment.

- `agent/service.py`: builds its app from the claim graph it is given, so the tests pass a stub. `uv run -m agent.service` opens the checkpointer, chooses the model and serves on port 8002.
- `backend/agent_service.py`: the address from `UNDERCOVER_AGENT`, or `http://127.0.0.1:8002`, and the one call. `sign_off_claim` makes it as a background task, after the commit.
- `npm run dev` starts the service beside the backend and the dashboard. It doesn't auto-reload, because a reload would stop a claim partway.
- The end-to-end tests' stand-in on port 8003 notes the claims it is asked to resume.

**Success criteria**

- [ ] pytest: signing off through the API, with the backend's call wired to the real service app and a stub model, ends with the claim paid once, with the handler and the time
- [ ] pytest: when the service is called, the sign-off is already saved, as seen from another connection
- [ ] pytest: with the service unreachable, the sign-off returns 200, is saved, and the claim is in progress. The next run pays it
- [ ] pytest: the service answers 202, and a second call for a paid claim changes nothing
- [ ] Playwright: signing off on the dashboard reaches the stand-in on port 8003 with the claim's id, and the claim shows In progress
- [ ] With `npm run dev` running, `npm run e2e` passes, and neither the queue on Supabase nor the service on port 8002 sees it
- [ ] On Windows, `npm run dev` starts all three, and Ctrl-C leaves nothing listening on 5173, 8000 or 8002
- [ ] `npm run check` passes

## Phase 6: The live run and the handover

**What it builds.** Nothing new. It runs the brief's acceptance tests on Supabase with the default model, reseeding first and capping each run at five claims, then updates the documents.

- `docs/SPEC.md`: "Running the queue" describes waiting for sign-off, carrying on after a restart and what counts as an attempt. Its Rules don't change.
- `docs/TECH_STACK.md`: Supabase and SQLAlchemy, the claim graph, the service, Langfuse, and the settings in `.env`.
- `docs/PROCESS.md`: what `npm run dev` starts, `npm run seed`, and plans that go in their own documents.
- `docs/CODE_STANDARDS.md`: the agent's fourth part, the graph's nodes in place of middleware, and the new structure checks.
- `docs/STATUS.md`: the product as it now is, how to run it, and what the live runs showed.

**Success criteria**

- [ ] After `npm run seed`, `uv run -m agent --cap 5` works five claims, and 20 stay waiting
- [ ] A claim over the limit waits for sign-off. Signed off in the Playwright MCP browser, it shows as paid within five seconds, with the handler and the time. If none of the five is over the limit, I'll use `uv run -m agent CLM-1003`
- [ ] A run killed after a claim's first steps carries on the next time with the same thread, `failures` unchanged and one decision, checked through the Supabase MCP server
- [ ] A claim signed off with the service stopped is paid by the next run
- [ ] During the live run, `pg_stat_activity` shows no more than 12 connections for the user `postgres`
- [ ] Langfuse's API shows traces from before and after the sign-off in the held claim's session
- [ ] The queue and claim pages read clearly in light and dark mode, with no console errors
- [ ] The five documents above describe the product as it now is
- [ ] `npm run check` passes in full with `.env` moved out of the way, and `.env` is put back
- [ ] `npm run seed` leaves 25 claims waiting and no runs

**Cost.** The live checks make about 13 claims' worth of model calls on the default model. If the time from sign-off to paid is over five seconds, I'll measure where it goes and report it, not loosen the check.
