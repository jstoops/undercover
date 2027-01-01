# Plan: sending claims back and the agent on AgentCore Runtime

This plan builds `docs/RUNTIME.md`: a senior handler can send a large approval back to the agent with a note, the agent becomes an AgentCore app that runs the same way on a laptop and on AgentCore Runtime, and the app, not the agent, keeps one piece of work going at a time. It follows `docs/TECH_STACK.md`, `docs/CODE_STANDARDS.md`, `docs/PROCESS.md` and `docs/BRAND.md`. Nothing here creates anything on AWS, and `agentcore/` and `runtime/` stay as the platform team wrote them.

SIDENOTE: For consistency with the course, please read `labs/week3day4_lab2.ipynb`, which deploys the agent on AgentCore Runtime and points the app at it, without running it. Where the notebook and this document differ, follow this document. The pause in step 1 was in the course's build for self-improvement, before the security build took it out: `git show week2day5-end:agent/harness.py` has its `wait_for_sign_off` node, and `git show week2day5-end:agent/service.py` its `resume_claim` route. Lab 1's `agentcore dev` also serves on port 8080, so stop it before `npm run dev`. Include this sidenote in your plan too.

(In this repo those two files are on `upstream/week2day5-end`. Nothing else on Ed's branches was read for this plan.)

There are four phases, one for each step of the brief, each ending in a commit. The live checks come last, after one reseed.

1. The claim approval comes back
2. Sign off or send back
3. The agent as an AgentCore app
4. The app keeps one run at a time

## Choices to review

The first four matter most. None needs an answer from you unless you disagree.

1. **The data dictionary doesn't have the new status.** A test holds our claim statuses to exactly the ones in `context/data_dictionary.yaml`, which is data governance's file, so we can't add `sent_back` to it. The test will expect the dictionary's statuses plus `sent_back`, and `docs/STATUS.md` will list the difference for you to pass on to them.
2. **Memory is saved at the very end.** Today a claim is saved to memory before it is paid, or while it waits for sign-off. The brief wants it saved after the sign-off, and a decision that may be sent back shouldn't be remembered. So `remember` moves to the end of the graph, and each claim is saved once, with its final decision.
3. **We lock with an update, not with `SELECT ... FOR UPDATE`.** SQLite ignores `FOR UPDATE`. In a trial of our present lock, a sign-off and a send back at the same moment both went through, 15 times out of 15. With an update that changes nothing as the first statement, exactly one did, 15 times out of 15. It locks the row on Postgres too. `lock_claim` and `lock_open` change to this, so the fix covers every change to a claim or a round.
4. **Clearing a review deletes the version it made.** In our build an approval saves the new version at once, in the same transaction. When the agent didn't take the work, the app takes back that version or recipe along with the review. It does this only when it knows the agent didn't take the work. After a timeout it changes nothing.
5. **`bedrock-agentcore` stays at 1.24,** the version the platform team tested, with the bound `>=1.24.2,<1.25`. The latest, 1.30, moves boto3 from 1.43 to 1.45, and on Runtime it swaps the credentials that sign our requests to the Gateway and the memory. That is worth its own test on AWS.
6. **A note also reaches a second try.** If the agent fails on a sent-back claim, the claim goes back in the queue and starts again on a fresh thread, which would lose the note. So a fresh thread for such a claim starts with its latest note.
7. **The note stays out of the claim's text.** The security check reads that text for instructions, and a handler's note is one. It could refer the claim because of our own note. The agent gets the note only as the handler's message.
8. **The sign-in check gets a short database connection of its own.** Today it keeps the request's connection to the end, so four handlers waiting for the agent could hold all four connections the agent needs to answer. Waiting requests still hold no thread. On Lambda, a handler's request then opens two connections, one after the other, but no longer opens a transaction for the sign-in.
9. **Our timeout is 15 seconds, not the 10 the brief describes.** It becomes 10. A timeout also gets its own answer. Today it says the service isn't running.
10. **Langfuse is imported only when its keys are set,** so the `runtime` group can leave it out, as the brief leaves it off Runtime.
11. **The three end-to-end tests that start work run one after another.** They run at the same time today, and would now refuse each other. Playwright can limit a project to one worker. The tests finish what they start, so the stand-in doesn't need the agent's key, as the brief's notes suggest it might.

### The platform team's files

Nothing in `agentcore/` or `runtime/` stops the agent working. One thing to watch on the day: boto3 reads `AWS_DEFAULT_REGION` and ignores `AWS_REGION`. If Runtime sets only the second, the Gateway's signature would have no region. Getting ready on Runtime copies one to the other, so it works either way.

## What was tried while planning

These ran in a temporary folder on Windows, with LangGraph and the other packages at the versions in `uv.lock` unless it says otherwise.

| Question | What we found | What the plan does |
|---|---|---|
| Does `bedrock-agentcore` fit our lock file? | 1.24.2 adds one package and changes no other | Adds it |
| Does the AgentCore app behave as the notes say? | Yes, on 1.24.2 and 1.30: importing it starts no thread, the key's header arrives, `HTTPException(400)` answers `{"error": ...}`, and the ping is `HealthyBusy` only while a task is registered | Uses all of it |
| What does a payload that isn't an object do? | It reaches our function, and `payload.get` then fails with a 500 | Checks the payload first, and answers 400 |
| Can a paused thread resume, pause again and then end? | Yes, from a graph built afresh each time. Carrying on a paused thread without an answer just pauses it again | One pause node, used as often as needed |
| How does the agent get its full allowance of model calls again? | Counting the model's replies since the last message from a person gives 0 after a note | No new state for it |
| Does the agent's process leave when it's told to stop? | Not while claims are being worked: it took 12.7 seconds, as long as the work did. Leaving explicitly at shutdown took 2.4 | A shutdown hook that leaves at once if work is going. Without it, a reload or Ctrl-C would hang |
| Can a request let go of its connection while it calls the agent? | Yes. With a limit of 1 connection, 12 requests at once whose calls each called back all finished, in 0.4 seconds | `transaction()` in `db.py` |
| Do the Runtime packages exist for Linux on ARM? | Yes, all 75 have wheels for Python 3.12 | The `runtime` group below |

What only the lab can show: Identity, a real Runtime session, and the transaction pooler from Runtime.

## How it fits together

```
 Dashboard ─▶ the app (FastAPI) ── one short transaction: checks, creates the run or round,
                │                  or records the answer
                │ then one payload, such as {"operation": "work_run", "run_id": 7}
                ▼
        backend/agent_service.py
          │                                   │
  UNDERCOVER_AGENT (laptop)         UNDERCOVER_AGENT_RUNTIME (AWS)
  POST /invocations, with the key   invoke_agent_runtime, a new session each time
          │                                   │
          ▼                                   ▼
        agent/entrypoint.py: the same AgentCore app on both
          │ answers at once: accepted, or refused with the reason
          ▼
        a thread of its own, registered as an async task
          │ tells the app every minute that it's still working
          ▼
        dispatcher, improver, or one resumed claim
```

The claim agent's graph:

```
 START ─▶ screen ─▶ agent ⇄ tools ─▶ check ─┬─ paid by us ─────▶ pay ─▶ remember ─▶ END
            │          ▲                    │                     │ held by the Gateway
            │          │                    ├─ needs sign-off ─▶ wait_for_sign_off
            │          │                    │                     │            │
            │          └── sent back, with the handler's note ◀───┘            │ signed off
            └─▶ refer ─▶ END                └─ declined, referred ─▶ remember ◀┘
```

An evaluation's copy goes from `check` or `pay` to the end instead of waiting, as today.

A claim's status:

```
 waiting ─▶ in_progress ─▶ waiting_for_sign_off ─▶ decided
                 ▲                  │ send_back_claim
                 └── take_claim ── sent_back
```

### The modules

**`agent/`**

| Module | Its one job | What changes |
|---|---|---|
| `entrypoint.py` (new) | The agent's AgentCore app: who may call it, reading a payload, and answering | Replaces `service.py`, which goes |
| `operations.py` (new) | What each operation takes, checks and then does | |
| `background.py` (new) | Doing one piece of work on a thread: registered as a task, telling the app each minute, and recording a failure | |
| `startup.py` (new) | Getting ready once, on the first request | |
| `harness.py` | The model, the graph and running it | The pause, its two answers, `take_answer` and `resume`, and the pool without prepared statements |
| `state.py` | What the graph keeps, and what each run is given | `Work` says whether a claim may pause |
| `api.py`, `improver_api.py` | Calls to the backend | `take_claim`, the three minute-by-minute calls, `fail_run` and `fail_round`. They lose what creates or stops work |
| `dispatcher.py`, `improver.py` | Unchanged jobs | The improver reads a proposal's review from its brief |

`entrypoint` calls `startup` and `operations`. `operations` calls `background`, `harness`, `dispatcher` and `improver`. Nothing calls back up: `background` is given the AgentCore app.

**`backend/`**

| Module | Its one job | What changes |
|---|---|---|
| `starts.py` (new) | A handler's requests that start the agent's work, one at a time | The five `request_*` operations move here from `runs.py`, `evaluations.py` and `rounds.py`, which then never call the agent |
| `agent_service.py` | Calling the agent, by either route | One `ask(payload)` and three outcomes: taken, not taken, not known |
| `claims.py` | The queue and the rules for a claim | The send back, taking a sent-back claim, a resume's hold, and the lock |
| `runs.py`, `evaluations.py`, `rounds.py` | As now | Creating work becomes a plain function. New: the agent's word each minute, and failing one run or one round |
| `db.py` | The connection | `transaction()`, for a request that then calls the agent |
| `auth.py` | Who may call what | The sign-in check lets go of its connection |
| `tables.py`, `models.py`, `seed.py` | | `claims.sent_back` and `heard_at` on claims, runs and rounds, and a one-row table `turns` to lock |

`starts` calls `runs`, `evaluations`, `rounds` and `agent_service`. `claims` also calls `agent_service`, to resume a claim.

**`dashboard/src/`**: `SignOff.tsx` (new, out of `DecisionPanel.tsx`) has both buttons, and `SentBack.tsx` (new) shows each decision that was sent back. `api.ts`, `labels.ts`, `StepList.tsx`, `RunPanel.tsx` and `styles.css` change. **`e2e/`**: the stand-in moves to `/invocations` and `/ping`.

### Operations that change

| Goes | Comes |
|---|---|
| `start_dispatch`, `start_evaluation`, `start_round`, `decide_proposal`: the agent creating work | The same work, done by the app inside `request_dispatch`, `request_evaluation`, `request_round`, `request_approval` and `request_rejection` |
| `stop_runs`, `stop_rounds`: the agent stopping everything | `fail_run`, `fail_round`: the agent stopping only what failed |
| | `send_back_claim` (a senior handler), `take_claim` (the agent) |
| | `keep_run`, `keep_round`, `keep_claim`: the agent's word each minute |

The dashboard's paths for starting work don't change. The claim agent's API document keeps its six operations.

## What each framework gives us

- **LangGraph:** `interrupt()`, `Command(resume=...)`, `get_state(config).interrupts`, and conditional edges.
- **`bedrock-agentcore`:** `BedrockAgentCoreApp`, its async tasks, its ping, its lifespan, and `requires_api_key`.
- **Starlette:** `HTTPException` for a 400 or a 401, and `TestClient`.
- **Pydantic:** each operation's payload as a model, chosen by `operation`, whose errors become the 400's words.
- **boto3:** `invoke_agent_runtime`, with its own timeouts and a single attempt.
- **anyio:** acquiring our connection limit from a route's thread.
- **Code of our own:** the thread for each piece of work, the minute-by-minute word, getting ready once, and sorting a failed call into "not taken" or "not known".

---

## Phase 1: The claim approval comes back

**What it builds.** The pause, and its first answer: signed off.

- **`wait_for_sign_off`** has nothing before its `interrupt()`. A claim gets there from `check`, or from `pay` when the Gateway refused the payment or the limit fell.
- **The order of the graph's end** changes as in choice 2, and only a claim that is approved and still in progress is paid. A sign-off in the moment before `check` therefore goes to the end rather than to a payment the app would refuse.
- **`take_answer(claim_id)`** in `harness.py` reads the claim and its thread, and returns the handler's answer or raises the reason it can't. **`resume`** then works the claim. A claim is paused when its thread has an interrupt waiting, never by `next`.
- **`resume_claim`** is a route of today's service until phase 3 moves it. It runs beside a dispatch.
- **The sign-off** locks the claim (choice 3), commits, lets go of its connection and then asks the agent. Any failure of that call is logged as a warning.
- **`transaction()`** and the sign-in's own connection come in this phase, since the sign-off is the first operation to need them.

**Success criteria**

- [x] An approval over the limit pauses: its thread has one interrupt waiting, its status is waiting for sign-off, and its run counts it as handled
- [x] A payment the Gateway refuses pauses the same way, and so does one caught by a limit that fell
- [x] An evaluation's copy over the limit doesn't pause, and its saved progress is cleared
- [x] A resume after a sign-off, from a second claim agent on the same saver, ends the work and saves the claim once to a stand-in memory, with no model call and no payment by the agent
- [x] An approval within the limit is paid and then saved once. A failed save leaves the payment as it is
- [x] `resume_claim` refuses, with the reason, a claim that is waiting, decided without a pause, or paused with no answer yet
- [x] A sign-off answers with the paid claim when the agent is away, refuses, or times out, and logs one warning
- [x] Two sign-offs at the same moment pay once, and the second gets a 409
- [x] A test with a limit of one connection signs off while the agent's call reads from the app
- [x] `npm run check` passes

**As built:** the pause says nothing of the answer. `check` runs again after it, and after a payment, and reads where the claim stands, so every fact about a claim reaches the graph in one place. Whether a claim can pause is in the graph's state. The connection helper is `on_own_connection` in `db.py`.

## Phase 2: Sign off or send back

**What it builds.** The note, from the page to the agent and back.

- **`send_back_claim`**, `POST /api/claims/{claim_id}/send-back`, takes a note of 1 to 1,000 characters that isn't only spaces. In one transaction it moves the decision to the claim's `sent_back` list with the note, who and when, records the note as a step, and sets the status. Then it asks the agent, as the sign-off does. The list is one JSON column, so reading a claim stays one query.
- **`take_claim`**, for the agent's key only, moves a claim from sent back to in progress. It is told whether it's for a resume, and if so starts the resume's hold in the same transaction.
- **The hold** is `heard_at` on the claim. `keep_claim` renews it each minute. A dispatch leaves out a claim in progress that was heard from in the last five minutes. The claim's record says whether it is `held`, so a claim agent that reaches a claim a resume took first leaves it alone.
- **A dispatch** works waiting, in progress and sent-back claims. It resumes a thread that is still paused with the latest note.
- **The message with the note** is built in `harness.py`, so the improver can't change it. It names the handler and the decision, gives the note, and says to check it against the wording and the manual, and to refer the claim with the reason if the wording doesn't support it. The graph clears its own decision in the same step.
- **The calculation** from before the send back still counts for an approval, since the note may not be about the payout. A new one replaces it.
- **`claim.md`** changes only its sentence that a decision can't be changed.
- **The page:** Sign off and Send back side by side, with the note's box; each sent-back decision under the current one; the note among the steps; and, while the claim is sent back, that it waits for the agent or the next dispatch. The queue counts Sent back, and a dispatch's summary lists them.

**Success criteria**

- [x] `send_back_claim` refuses: no sign-in with a 401, Marcus with a 403, an empty, blank or 1,001-character note with a 422, and a copy or a claim that isn't waiting for sign-off with a 409
- [x] A sign-off and a send back at the same moment: one goes through, the other gets a 409, and the claim has either a payment or a sent-back decision, never both
- [x] The sent-back decision keeps its calculation, its maker, the note, who and when. The claim has no current decision, and can't be paid
- [x] When a resume and a dispatch both ask for a sent-back claim, one takes it
- [x] A dispatch started during a resume leaves its claim alone. Once the app hasn't heard from it for five minutes, a dispatch takes it
- [x] After a note, the model sees the message with the note, has its 30 calls again, and its new decision is paid within the limit, or waits for sign-off again over it
- [x] A claim sent back twice shows both decisions, in order
- [x] A send back the agent never received is worked by the next dispatch, with the note
- [x] An agent stopped after taking the claim and before reading the note carries on with the note
- [x] A claim that fails after a send back starts again with the note, and the security check's text doesn't hold it
- [x] The statuses are the dictionary's plus `sent_back`, and the claim agent's API document still has six operations
- [x] vitest covers both buttons, the note's limits, a refusal, a handler who can't sign off, and the sent-back decisions
- [x] Playwright: Dana sends a claim back, and the page shows the note, the old decision, and then a new one beside it. The look tests pass with the new status
- [x] `npm run check` passes

**As built.** The message with the note is in a file of its own, `agent/review.py`, since `harness.py` is near its 500 lines. It is still code, so the improver can't change it. The word that a resume is still going is `telling` in `agent/background.py`, which phases 3 and 4 use for the rest of the work.

## Phase 3: The agent as an AgentCore app

**What it builds.** One app for the laptop and Runtime, and the app's two ways to reach it.

- **`entrypoint.py`** checks the payload is an object, then the key unless it is a health check or on Runtime, then gets ready, then runs the operation. The key is compared in constant time.
- **The operations** in this phase are the service's: `start_dispatch`, `start_evaluation`, `start_round`, `approve`, `reject`, `resume_claim` and `health`. Phase 4 replaces the first five.
- **Getting ready** happens behind a lock, once. On Runtime it reseeds `random`, copies the region and fetches each credential. Then it checks for the key, opens the pool and, until phase 4, stops what was left running. If it fails, nothing is kept, and the next request tries again.
- **A missing key** raises an ordinary error. Today it raises `SystemExit`, which would end the server. `uv run -m agent` still prints the same sentence.
- **The shutdown hook** is the one addition to `BedrockAgentCoreApp()`. It does nothing as the app starts.
- **`npm run dev`** runs uvicorn on 127.0.0.1:8080 with reload. Saving a file in `agent/` during a dispatch ends that work, which the next dispatch carries on.
- **`agent_service.ask`** sorts what happened:

  | What happened | Taken? | The handler sees |
  |---|---|---|
  | `{"accepted": true}` | Yes | 202, as today |
  | `{"refused": ...}` | No | 409 with the reason |
  | Never connected | No | 503, the agent isn't running |
  | An error answer | No | 502, the agent couldn't start the work |
  | Timed out or cut off after it was sent | Not known | 504, reload the page to see whether it went through |

- **The dependencies:** `bedrock-agentcore` in the project, `boto3` in the `server` group, and the `runtime` group: `bedrock-agentcore`, `boto3`, `httpx`, `langchain`, `langchain-mcp-adapters`, `langchain-openai`, `langgraph`, `langgraph-checkpoint-aws`, `langgraph-checkpoint-postgres`, `mcp`, `psycopg[binary]` and `psycopg-pool`. `npm run check:runtime` imports `runtime.main` with that group alone, and `runtime/` joins ruff and pyright.

**Success criteria**

- [x] Importing `agent.entrypoint` starts no thread, opens no connection and reads no credential
- [x] On Runtime, with a stand-in Identity, the first request puts each credential in its setting, and the next request fetches nothing. Two first requests at once get ready once
- [x] When getting ready fails, the request answers with the error, and the next one gets ready
- [x] Each operation accepts its work, and refuses it where the service answers 409 today
- [x] An unknown operation, a missing or wrong input, and a payload that isn't an object each get a 400 that says what's wrong
- [x] The ping is `HealthyBusy` while work is going, and `Healthy` after it finished and after it failed
- [x] Off Runtime, a request with no key or a wrong one gets a 401, and a health check doesn't need it. On Runtime no request needs it
- [x] On the laptop route: the key, the payload and the 10-second limit. On the Runtime route: the payload, a new session id of at least 33 characters each time, one attempt, and 5 and 20 seconds
- [x] On both routes: an acceptance, and each row of the table above
- [x] The pool sets `prepare_threshold=None`
- [x] `npm run check:runtime`, `check:server` and `check:context` pass, and leave `.venv` unchanged
- [x] The `runtime` group installs for Linux on ARM and Python 3.12 from wheels alone, in a temporary folder
- [x] The app's package with boto3, built in a temporary folder the way the lab builds it, is under Lambda's 50 MB zipped
- [x] With `npm run dev` stopped, `uv run --env-file .env --isolated --only-group runtime python -m runtime.main` starts and serves `/ping` on port 8080. Its health check is one of the live checks: until phase 4, getting ready asks the app to stop what was left running, and the app isn't up
- [ ] Ctrl-C and a reload each end the agent within a few seconds while a stand-in dispatch is working, on Windows
- [x] `npm run check` passes

**As built.** Two things differ from the plan.

- **A reload on Windows.** Ctrl-C ends the agent in 0.3 seconds while claims are being worked. Saving a file doesn't: uvicorn's `--reload` signals its worker in a way this version of Windows (build 26300) doesn't deliver, so the old code keeps running. An idle app with nothing going does the same, so it isn't the agent's code, and the backend's reload works the same way. Once the signal does arrive, the agent leaves and comes back at once. `docs/STATUS.md` lists it as a known gap.
- **The package sizes.** The app's package with boto3 is 38.2 MB zipped. The 76 packages for Runtime install from wheels for Linux on ARM with glibc 2.28, since `psycopg-binary` has none for older ones.

## Phase 4: The app keeps one run at a time

**What it builds.** The app creates the work and decides whether it may start. The agent only does it.

- **`starts.py`** does the same for all five: lock the `turns` row, stop work that went quiet, refuse if something is going, create or record, commit, and only then ask the agent. If the agent didn't take it, a second short transaction undoes it.
- **What counts as going:** a dispatch or an evaluation that is running outside a round, or an open round with no proposal waiting. The refusal names it, such as "Dispatch 3 is running. Try again once it ends".
- **Undoing:** a run or a new round is stopped with the reason. A review goes back to waiting, without its version or recipe (choice 4). Each undo first checks that the record is still as the request left it.
- **The agent's operations** become `work_run`, `work_round`, `carry_round_on`, `resume_claim` and `health`. Each reads its record first, and refuses a run that isn't running, a round that isn't open, or a proposal with no review. The round's brief gains its status and its last review.
- **Every minute** the agent calls `keep_run`, `keep_round` or `keep_claim`. A call that fails is logged and tried again a minute later.
- **Gone quiet:** `heard_at` is set when the app creates the work or records a review, and by each call since. Five minutes after it, the next start stops the work with "The agent stopped answering". A round stops with its evaluation. A round's evaluation is never stopped on its own.
- **A failure** stops only that run or round, by its id. A round that already waits for a handler goes on waiting.
- **The dashboard** already shows why a run stopped and why a round did. Vitest checks both with the new reason.
- **The documents** are brought up to date: SPEC, TECH_STACK with its Deployment section, PROCESS, CODE_STANDARDS, STATUS and `.env.example`. STATUS gets a list of known gaps.

**Success criteria**

- [x] A second start of each kind gets a 409 that names what is going, while a dispatch, an evaluation or a working round is going. With a proposal waiting, a dispatch may start
- [x] Of two starts at the same moment, one goes through
- [x] A start goes ahead after five minutes of quiet, and the old work is stopped with its reason. At four minutes it is refused. A review restarts a round's five minutes
- [x] For each start the agent didn't take: the run or the round is stopped with the reason, the handler gets the answer in phase 3's table, and another start goes ahead
- [x] A review the agent didn't take waits for a review again, with no new version or recipe, and can be approved again
- [x] A timeout leaves the run running, the round open or the review recorded
- [x] A run that fails stops only itself, and a round that fails stops with its evaluation. Getting ready stops nothing
- [x] A resume works beside a dispatch, and a dispatch beside a resume
- [x] The agent refuses a finished run, a stopped round and a proposal that was never reviewed
- [x] The whole rounds in `test_improver.py` pass through the AgentCore app, with the app creating rounds and recording reviews
- [x] The app never holds a connection while it calls the agent, and a structure test holds that only `starts.py` and `claims.py` call `agent_service`
- [x] Structure tests: the AgentCore app only in `entrypoint.py`, Identity only in `startup.py`, and boto3 in the backend only in `agent_service.py`
- [x] Playwright: the app creates the dispatch, the evaluation, the round and the reviews, and a second dispatch is refused on the page
- [x] No test can call AWS: `UNDERCOVER_AGENT_RUNTIME` is blank in pytest's setup and in the end-to-end backend
- [x] A search of the docs finds no port 8002, `agent.service`, or operation that no longer exists
- [x] `npm run check` passes

**As built.** The live check through `runtime/main.py` found that choice 10 wasn't enough: with Langfuse's keys in `.env` and only the `runtime` group's packages, the agent couldn't get ready. Tracing is now off without the package too. A dispatch and a proposal's review can't overlap, in either order: approving or rejecting while a dispatch runs is refused like any other start. `docs/RISKS.md` still names `decide_proposal`, because it describes the code as it stood on December 28, 2026.

## The live checks

On the default model and the direct route, with memory off. First check that `.env` sets none of `UNDERCOVER_GATEWAY_URL`, `UNDERCOVER_MEMORY_ID`, `UNDERCOVER_AGENT` and `UNDERCOVER_AGENT_RUNTIME`, by name and without printing any value. At about $0.0014 a claim, expect about $0.05. The real figure will be reported.

**The reseed clears Supabase:** every decision, evaluation, round and version. The records are copied to a local file that git ignores first. From phase 2's commit until the reseed, `npm run dev` can't use the database, because the new columns aren't there. The app on Lambda, if it is still deployed, doesn't know the new status until Lab 2 updates it.

- [x] The records on Supabase are copied to `undercover-before-runtime.db`, then `npm run seed` runs once
- [x] `npm run dev` starts all four parts on Windows, with the agent on port 8080, and Ctrl-C frees their ports
- [x] Signed in as Dana Whitfield, a dispatch at N=25 works all 26 claims, and starting another while it runs is refused on the dashboard
- [x] One claim over the limit is sent back with a note and decided again. Its page shows both decisions, the note and the new steps, with no errors in the console (Playwright MCP)
- [x] Another claim over the limit is signed off. It is paid at once, and its thread has no interrupt left
- [x] An evaluation of the evaluation set's five tiny claims finishes with its scores
- [x] No claim has two payments, and every approval has its calculation
- [x] With `npm run dev` stopped, `uv run --env-file .env --isolated --only-group runtime python -m runtime.main` answers `{"operation": "health"}`, posted to `/invocations` on port 8080, with `{"healthy": true}`
- [x] `npm run check` is green with `.env` moved out of the way, and `.env` is put back afterwards
- [x] The whole build's diff is reviewed against `docs/CODE_STANDARDS.md`
- [x] `docs/STATUS.md` has the results and what the runs spent

`docs/PROCESS.md` also lists a dispatch killed partway and an evaluation of the whole set for a change like this. The brief names its own runs, so the plan keeps to those. After a kill, the next dispatch now waits out the five minutes, and the tests cover that.

**As run.** The evaluation was first started by mistake on all 25 claims, then on the five tiny ones, so the runs cost about $0.065 and not $0.05. The pages were checked with the repo's own Playwright rather than the Playwright MCP server, so that the handler's password stayed in `.env`. The parts of `npm run check` were run side by side.

## Known gaps this build leaves

These go into `docs/STATUS.md`.

- **A sign-off the agent never hears about** is paid, but the claim isn't saved to memory, as the brief accepts.
- **A sign-off in the moment before the graph pauses** has the same result: the agent refuses the resume, because the claim isn't paused yet.
- **An agent killed in the moment between the app recording a decision and the agent saving it** repeats that decision when it carries on. If a handler sent it back in between, the same decision comes back without the note having been read, and the handler has to send it back again.
- **An agent that loses touch for five minutes but is still alive**, such as on a laptop that slept, can go on working beside the next dispatch. The app still allows one decision and one payment for each claim.
- **A round that a handler stops** lets the claims in hand finish, as today, so a new dispatch can start beside them for a few seconds.
