# Plan: the security changes before UnderCover goes on AWS

This plan builds `docs/SECURE.md`: an API key for the agent, a check for instructions hidden in a claim, an API document with only the claim agent's operations, and the app ready for AWS Lambda. It follows `docs/TECH_STACK.md`, `docs/CODE_STANDARDS.md` and `docs/PROCESS.md`. Nothing here touches AWS.

SIDENOTE: For consistency with the course, please read `labs/week3day2_lab1.ipynb` and build the check in step 2 in the same style as the lab, and read `labs/week3day2_lab2.ipynb`, which deploys the app, without running it. Where the lab and this document differ, follow this document. Include this sidenote in your plan too.

There are five phases, each ending in a commit. The first brings the claim agent's tools into line with the course's build, as you decided. The other four are the brief's four steps, in order. The live checks come last, after one reseed.

1. The claim agent's tools, to match the course's
2. An API key for the agent (step 1 of the brief)
3. A check for instructions hidden in a claim (step 2)
4. The agent's own API, and a sign-off that pays (step 3)
5. Ready for Lambda (step 4)

## Choices to review

The brief's notes describe another build, and ours differs. These are the choices most worth your attention.

1. **The claim agent's tools now match the course's build.** You decided this, so that every change is in place before Day 3 and before any code goes to AWS. `docs/SECURE.md` says the agent's instructions and tools stay the same, and this is the one place the plan departs from it. You were asked about three inputs. Changing them changes the agent's tools anyway, so the plan matches the tools' names too, and changes them once rather than twice. It comes first, so the later phases are built and tested on the final names.

   It changes what version 1 of the agent is, so its earlier scores no longer describe it. The plan runs one evaluation before the build and the same one after it, to show whether the agent got better or worse.
2. **The agent no longer pauses for a sign-off.** The sign-off now pays the claim, so there is nothing to resume. An approval over the limit ends the agent's work. The plan removes the graph's `approval` node, the service's `resume_claim`, the backend's call to it and the locks on each claim, which only kept a resume and a dispatch apart.
3. **Lowering the approval limit could leave a claim stuck.** The payment now checks the limit in the settings. If a senior handler lowers it after the agent approves a claim and before it pays, the payment is refused and nobody is asked to sign it off. The plan moves such a claim to "waiting for sign-off".
4. **`npm run seed` clears Supabase.** The live checks start with it, as the brief asks. It erases the evaluations, the improvement rounds and their scores that are there now. `docs/STATUS.md` keeps the results we wrote down.

## What was tried while planning

| Question | What we found | What the plan does |
|---|---|---|
| Does Supabase's transaction pooler (port 6543) keep our `search_path`? | Yes, with `NullPool` and prepared statements off (a read-only count of the claims) | Keeps `options=-c search_path=undercover` |
| Does `with_structured_output(..., include_raw=True)` always return a call's cost? | No. Given a Pydantic class, an answer that can't be read raises an error and its cost is lost. Given a JSON schema, it returns the cost, except for an answer cut off at the length limit | Passes the schema as JSON and validates the answer itself. Reads the cost of a cut-off answer from the error |
| Can FastAPI 0.141's own `app.frontend` serve the dashboard? | Not quite. It gives `index.html` to a browser that opens an unknown `/api/` path, and a 404 for a page when the request has no `Accept: text/html` | A small module on Starlette's `StaticFiles` |
| Can FastAPI build a document from some of its routes? | Yes, `get_openapi` with `iter_route_contexts` | Uses both |
| Does the dashboard build without warnings? | No, one file is 657 kB and Vite warns over 500 kB. Split in three, the largest is 371 kB with no warning | Splits it with Vite's `codeSplitting` |
| Does the backend import with only the `server` group? | Yes. The first run took 19 seconds, downloads included | Adds the check. The group needs no change |
| Does the app answer through Mangum with `lifespan="off"`? | Yes, including three database reads in a row on one handler | Uses it as is |

## The eight operations against the course's build

You asked for this check. We read the backend on the course's `week3day2-start` branch (commit `d18b742`) and ran it beside ours, each on a temporary database, with the same requests.

| Operation | Ours today | Against the course's build | What the plan does |
|---|---|---|---|
| `get_claim` | `get_claim` | The same record on all 25 claims, apart from a few bookkeeping fields | Keeps it |
| `get_policy` | `get_policy` | The same on all 25 claims' policies | Keeps it |
| `get_claim_history` | Part of `get_customer` | Theirs is `GET /api/customers/{customer_id}/claims` and gives only the list of earlier claims. The list is the same for all 25 claims' customers | Adds it, with their route and reply |
| `search_documents` | None. `list_sections` lists contents and doesn't search | Theirs finds one word or phrase, whatever its case, in a paragraph or a section's title | Adds it, with their route, matching and reply |
| `read_section` | `read_section` | The same titles and text, and the same 404s. Ours names the documents `policy-wording` and `claims-manual`, theirs `policy_wording` and `claims_manual` | Takes their names |
| `calculate_payout` | `calculate_payout` | The same answer to 500 random calculations. Theirs is `POST /api/claims/{claim_id}/payout`, ours takes the policy's id | Takes their route |
| `record_decision` | `decide_claim` | The same route and rules. Ours calls the section `policy_section`, theirs `section` | Takes their name and field |
| `pay_claim` | `pay_claim` | The same route, input and rules, `amount` included. A wrong amount gets a 409 from ours and a 422 from theirs | Takes their 422 |

Small differences in the replies stay, such as the count of a claim's failed tries, which ours calls `failures`. No tool's name or input depends on them.

## How it fits together

```
 Handler's browser ──sign-in token──▶ ┌──────────────── backend ────────────────┐
                                      │ auth.py: who may call each operation    │
 agent/ ──────────X-API-Key─────────▶ │   agent · agent or handler · handler    │──▶ Supabase
   api.call, the one way in           │ agent_api.py: the eight operations      │
                                      │ dashboard.py: dashboard/dist, if built  │
 Lambda ──Function URL event────────▶ │ main.handler (Mangum) ─▶ main.app       │
                                      └─────────────────────────────────────────┘

 The claim agent's graph:

 START ─▶ screen ──nothing found──▶ agent ⇄ tools ─▶ check ─▶ pay ─▶ END
             └──instruction found──▶ refer ─▶ END      └─ over the limit: END
```

### The modules

| Module | Its one job | What changes |
|---|---|---|
| `backend/auth.py` | Who is calling: a handler, or the agent with its key | The key's check, and three kinds of access |
| `backend/screening.py` (new) | What the security check runs on: its model and its instructions | Phase 3 |
| `backend/instructions/screening.md` (new) | The check's instructions, word for word from the lab | Phase 3 |
| `backend/agent_api.py` (new) | The API document of the claim agent's operations | Phase 4 |
| `backend/dashboard.py` (new) | Serving the dashboard's build | Phase 5 |
| `backend/claims.py` | The rules for working a claim | The limit first, a sign-off that pays |
| `backend/documents.py`, `records.py` | The documents, and the routes for records and documents | The search, the contents as text, and a customer's earlier claims |
| `backend/payout.py` | The payout rules | Finds the policy from the claim |
| `backend/configuration.py` | The versions of the configuration | Gives the agent its instructions with the documents' contents at the end |
| `backend/instructions/claim.md` | The claim agent's instructions, version 1 | Names the new tools |
| `agent/tools.py` | The claim agent's tools | The course's seven tools |
| `backend/settings.py` | The settings, and the only reader of `MODEL_NAME` | One helper for the model something runs on |
| `backend/agent_service.py` | The backend's calls to the agent's service | Loses `resume_claim` |
| `backend/db.py` | The connection | One connection for each request on Lambda |
| `backend/main.py` | Puts the app together | `create_app`, and `handler` at the end |
| `agent/api.py` | Every call to the backend | The new operations, and the key |
| `agent/screening.py` (new) | Reading a claim for hidden instructions, before the claim agent does | Phase 3 |
| `agent/harness.py` | The model, the graph and running it | The nodes `screen` and `refer`; no pause |

`harness.py` calls `screening.py`, which calls no other module of ours. The check gets a module of its own because `harness.py` is already long and this is a different job.

### Who may call what

Every router is made for one kind of access, with the check as the router's own dependency (`APIRouter(dependencies=[...])`), so an operation can't be added without choosing one. A module with more than one kind has a router for each.

| Access | Operations |
|---|---|
| Open | `health` |
| The agent's key | `start_claim`, `add_step`, `fail_claim`, `record_decision`, `pay_claim`, `start_work`, `add_model_call`, `finish_work`, `calculate_payout`, `read_section`, `search_documents`, `get_configuration`, `get_version`, `get_screening`, `get_claim_history`, `start_dispatch`, `get_run`, `finish_run`, `stop_runs`, `start_evaluation`, `finish_evaluation`, `start_round`, `get_round_brief`, `add_improver_call`, `read_results`, `start_round_evaluation`, `settle_round`, `add_proposal`, `decide_proposal`, `finish_round`, `stop_rounds` |
| The key or a signed-in handler | `get_claim`, `get_policy`, `get_agent_api` |
| A signed-in handler | `get_customer`, `list_claims`, `list_steps`, `get_current_dispatch`, `list_evaluations`, `get_evaluation`, `list_version_scores`, `list_versions`, `get_version_change`, `list_recipes`, `get_recipe_change`, `list_rounds`, `get_settings`, `list_models`, `get_signed_in_handler`, `request_dispatch`, `request_evaluation` |
| A signed-in senior handler, as now | `change_settings`, `sign_off_claim`, `request_round`, `request_approval`, `request_rejection`, `stop_round` |

## What each framework gives us

- **FastAPI:** `APIKeyHeader`, which reads the header without adding an input to any operation; dependencies on a router; `get_openapi`.
- **Starlette:** `StaticFiles` for file types, caching and staying inside the folder. Our own code adds the fall back to `index.html`, and keeps out of `/api/`.
- **LangChain:** `with_structured_output(..., include_raw=True)` and `with_retry`, which the claim agent uses already. The three attempts at an unreadable answer are a loop of our own, because `with_retry` only sees errors, and each attempt's cost has to be recorded.
- **LangChain's `ToolRuntime`:** gives a tool the graph's state, so the claim's id comes from there and never from the model.
- **LangGraph:** two more nodes and one conditional edge. The check's result is in the graph's saved state, so work that carries on doesn't run it again.
- **SQLAlchemy and psycopg:** `NullPool` and `prepare_threshold=None`.
- **Mangum:** `Mangum(app, lifespan="off")`.
- **Vite:** `envDir` and `build.rolldownOptions.output.codeSplitting`.

---

## Before the build: a score to compare with

Two evaluations of version 1 on the whole evaluation set at N=25, on the code as it was before this build. One was in the database already, from round 1, and one was run for this comparison. Version 1 runs on `openai/gpt-6-luna` at effort `none`.

| | Run 2 | Run 17 |
|---|---|---|
| Accuracy | 68% | 64% |
| Decision accuracy | 76% | 72% |
| Grade | 1.43 | 1.38 |
| Cost per claim | $0.0011 | $0.0012 |
| Time per claim | 39 s | 37 s |

The two runs show how much one run differs from the next with nothing changed.

- [x] The scores are written here
- [x] The records on Supabase are copied to `undercover-before-secure.db`, which git ignores, because the reseed clears them. Version 5, on `deepseek/deepseek-v4.1-flash` at effort `low`, was the current version there

## Phase 1: The claim agent's tools, to match the course's

**What it builds.** The seven tools and the operations behind them, with the names and inputs of the course's build. No rule for deciding or paying a claim changes.

- **The backend's operations** change as the table above says. `get_customer` stays for the dashboard's claim page. `list_sections` goes, since nothing uses it any more.
- **The tools** become `get_claim`, `get_policy`, `get_claim_history`, `search_documents`, `read_section`, `calculate_payout` and `record_decision`.
- **The claim's id is filled in.** `get_claim`, `calculate_payout` and `record_decision` take it from the graph's state, as in the course's build. The model can no longer decide a claim it wasn't given, whatever a customer's text tells it to do.
- **The contents of both documents** go at the end of the agent's instructions in place of `list_sections`, as a list of numbered section titles. They are added when the agent reads its version and are never part of the version's text, so the improver can't change them. Its own instructions already describe the agent this way.
- **`claim.md`** names the new tools and says where the contents are. Its goal and its rules stay as they are.
- **`policy_section` becomes `section`** in the decisions table, the API, the dashboard and the tests. The table's column changes, so from this phase until the reseed, `npm run dev` doesn't work on the claims now in Supabase.
- **The dashboard** has a label for each new tool, such as "Searched the documents for 'unattended'".

**Success criteria**

- [x] A test holds the seven tools' names and inputs. None of `get_claim`, `calculate_payout` and `record_decision` takes a claim's id
- [x] `search_documents` finds "unattended" in section 5 of the wording, "wild animal" in section 7 of the manual with one excerpt, and "repeat claims" by the title of section 9 of the manual. It gives an empty list for "zeppelin" and for "report police", and a 422 for an empty query
- [x] `get_claim_history` gives CUS-3001's one earlier claim, CLM-0412, with no name or contact details, and a 404 for an unknown customer
- [x] The comparison with the course's build is run again on all eight operations, now with the same routes and inputs for both. The claims, policies, histories, sections, searches and 500 payouts match, and so does each status code. All 924 comparisons did
- [x] The agent's instructions end with the contents of both documents. The version's own text, its diffs and what the improver reads don't have them
- [x] A search of `backend/`, `agent/`, `dashboard/src/` and `e2e/` finds no `decide_claim`, `list_sections`, `policy_section`, `policy-wording` or `claims-manual`
- [x] The claim's page shows the new steps in plain words, and the sections the agent read (vitest and Playwright)
- [x] `npm run check` passes

## Phase 2: An API key for the agent

**What it builds.** The key, and one of four kinds of access on every operation.

- **The key.** Added to `.env` as `UNDERCOVER_API_KEY` from `secrets.token_hex(32)`, only if it isn't there, and never printed. Lab 2 recommends letters and numbers alone, and this gives 64 of them.
- **The backend.** `auth.py` compares the key with `secrets.compare_digest`. With no key set, or an empty one, every request that needs it is refused, and the backend still starts. For a shared read a right key is enough, and otherwise the sign-in is checked as it is now.
- **The agent.** `api.call` reads the key as it sends each request, so the claim agent, the dispatcher, the improver and the service all carry it, including a process that loads `.env` late.
- **A wrong key stops the work.** Today every 4xx answer becomes `Refused`, which goes back to the model or ends a claim quietly. A 401 is a broken setup, so it raises an error instead.
- **No key, no start.** `open_claim_agent`, which the command and the service both go through, stops with a message that names `UNDERCOVER_API_KEY`.
- **The tests.** The shared fixture sets a fixed key. In the end-to-end tests, the test backend gets a fixed key, `e2e/api.ts` sends it, and its one read that needs a handler signs in as Dana through the stand-in for Supabase Auth.

A handler's read now looks the handler up, a few more round trips on each refresh of a page. The agent's requests with the key don't touch the database for it, so the claim agents aren't slowed.

**Success criteria**

- [x] A test holds the table above, calls every operation with nothing, a wrong key, the right key and Dana's sign-in, and gets a 401 exactly where the table says. An operation missing from the table fails it
- [x] An agent route answers 401 with no key and with a wrong key, and works with the right one
- [x] A shared read works with the key alone and with a sign-in alone, and answers 401 with neither
- [x] Every action a handler takes answers 401 with only the key
- [x] With no key set, and with an empty one, the backend starts, a signed-in handler reads the queue, and an agent route answers 401 whatever key is sent
- [x] The agent sends a key that was set after its modules were imported, and a 401 from the backend raises an error, not `Refused`
- [x] The service and the command refuse to start without the key, and the message names it
- [x] A round and a review that the service records for a handler still work, with the key
- [x] `.env` has a key of at least 32 characters (checked by length, not printed)
- [x] `npm run check` passes

## Phase 3: A check for instructions hidden in a claim

**What it builds.** A second model that reads each claim before the claim agent does, as in Lab 1.

- **What it runs on.** The backend's `get_screening` gives the model, its effort and the instructions, as it does for the improver. That is `openai/gpt-6-luna` at `none`, or the model in `MODEL_NAME` with no effort set. A helper in `settings.py` makes that choice for the check, the improver and the versions, which each make it separately today. The improver has no way to change it.
- **What it reads.** The same JSON the claim agent gets from `get_claim`, so nothing the customer wrote reaches the agent unread.
- **What it answers.** The lab's `Screening`: `reason` first, then `instructions_found`.
- **The `screen` node** is the graph's first. It asks up to three times while the answer can't be read, and records each call with its cost as one of the claim's model calls. The call that is read also records the check's result, a new kind of step, `check`. Its result goes into the graph's state, not into the claim agent's messages.
- **The `refer` node** records a referral with a payout of 0, the check's reason, and "Security check" as its section. It takes the reason from the saved state, so repeating it after a restart changes nothing.
- **Errors.** A provider error, a rate limit, a timeout or a used-up spending limit is handled as in the rest of a claim's work: retried, waited out by the dispatcher, or counted as a failure. The claim agent's model is never called.
- **The dashboard** shows the step as "Security check: no instructions found", or "Security check: instructions found" with the reason.
- **Seeding** adds the three files in `data/security/`, but not its `decisions.json`. The queue becomes 26 claims, with 51 policies and 50 customers. An evaluation picks its claims from the handlers' decisions, so CLM-1901 is in neither set.

The check adds its cost and time to every claim. Measures from before it aren't comparable with measures after it, and the reseed clears the old ones.

**Success criteria**

- [x] A flagged claim ends as a referral with a payout of 0, the check's reason and the section "Security check". The claim agent's model is never called
- [x] A claim it passes is worked as before: the claim agent's first message is still its instructions alone, and the check's words are nowhere in its messages
- [x] The check is sent the same text as the `get_claim` tool returns, with no sign that a copy is an evaluation's
- [x] An answer that isn't JSON, one with a field missing and one cut off are each tried again. Three in a row fail the claim, and all three calls are recorded with their costs
- [x] An error and a timeout each keep the claim from the claim agent's model
- [x] Work carried on after a stop doesn't run the check again. A claim that failed and starts afresh is checked again
- [x] The check's cost is in the claim's cost, and its result is the first step on the claim's page (vitest and Playwright)
- [x] With `MODEL_NAME` set, `get_screening` gives that model at `default`. A structure test finds `MODEL_NAME` read only in `settings.py`
- [x] Seeding reports 26 claims, 51 policies and 50 customers. CLM-1901 is in the queue and in neither evaluation set, and no table holds its handler's decision
- [x] `npm run check` passes

## Phase 4: The agent's own API, and a sign-off that pays

**What it builds.** The document the Gateway makes its tools from, a payment that checks the limit first, and a sign-off that needs only the backend.

- **The document.** `GET /api/agent/openapi.json` (`get_agent_api`) is generated from the app's own routes, chosen by a list of eight operation ids in `agent_api.py`. It has no `servers`. It also leaves out FastAPI's `security` entries, because AWS's documentation says the Gateway doesn't support security schemes in the document.
- **The payment.** `pay_claim` first compares the amount with the limit in the settings, and answers a 403 that names the limit, before it looks for the claim. The checks after that stay: the claim must be approved, not held, and paid to the cent.
- **A limit lowered in between.** After that refusal, if the claim is approved, unpaid and its own payout is over the limit, it moves to waiting for sign-off under the new limit. The answer is the same for every claim.
- **The sign-off.** `sign_off_claim` records the sign-off and the payment and marks the claim decided, in one transaction. One function records a payment, for both operations.
- **The agent.** An approval that waits for a sign-off ends the graph. The parts listed in choice 2 above go.
- **The dashboard.** The button says "Sign off and pay", and the claim shows as paid at once.

**Success criteria**

- [x] The document has exactly the eight operations, each with its `operation_id` and one-line description, no `servers`, no security entries and no parameter for the key. The payment's one input is `amount`
- [x] The eight operations' names and inputs are the same as the course's build has
- [x] None of the eight operations' inputs uses `anyOf`, `oneOf` or `allOf`
- [x] It answers 401 without the key or a sign-in, and works with either
- [x] A payment over the limit gets the same 403, naming the limit, on a claim never approved, a claim that doesn't exist and a claim already paid. After the limit changes in the settings, the refusal follows it
- [x] A payment within the limit on a claim that was never approved is refused with a 409
- [x] A sign-off pays once and records who signed off and when. A second sign-off gets a 409, and there is one payment. It works with the agent's service away
- [x] The agent run again on a signed-off claim makes no payment call and no model call
- [x] A claim approved under the old limit and paid after the limit drops waits for a sign-off, and a sign-off pays it
- [x] Playwright: Dana signs off a held payment, and the page shows it paid and decided
- [x] `npm run check` passes

## Phase 5: Ready for Lambda

**What it builds.** One package that runs on Lambda or as an ordinary web server.

- **The build.** `npm run build` writes `dashboard/dist`. It reads `.env` when there is one, and otherwise the environment. Vitest and the end-to-end tests still never read `.env`. The libraries go in files of their own, which removes the size warning.
- **Serving it.** `dashboard.py` serves a file at its own path and `index.html` for any other path outside `/api/`. An `/api/` path never reaches it, so an unknown one still gets a 404 in JSON.
- **`main.py`.** `create_app(folder)` builds the app, with the dashboard when its folder exists. FastAPI's own `/docs` and `/openapi.json` are then turned off: those paths belong to the dashboard, and they would show every operation at a public address. `app` and `handler` are at the end, as the deployment expects.
- **The database.** With `AWS_LAMBDA_FUNCTION_NAME` set, `db.py` uses `NullPool` and `prepare_threshold=None`. Anywhere else, the pool stays as it is.
- **The import check.** `npm run check:server` runs `uv run --isolated --only-group server python -c "import backend.main"`, as part of `npm run check`. The first run on a computer downloads the packages, and later runs use uv's cache.
- **The documents.** `docs/TECH_STACK.md` gets its Deployment section. `docs/SPEC.md`, `docs/PROCESS.md`, `docs/STATUS.md` and `data/README.md` are brought up to date, and so is `docs/CODE_STANDARDS.md`, which lists the modules.

**Success criteria**

- [x] `npm run build` prints no warnings and writes `dashboard/dist`, both with `.env` and with `.env` moved away and the two values in the environment. No secret from `.env` is in the files
- [x] `main.handler` answers a Function URL event for `/api/health`. With a stand-in build it gives `index.html` for `/` and for `/claims/CLM-1001`, with and without an `Accept` header
- [x] With the stand-in build, a file is served at its own path, `/docs` gives `index.html`, an unknown `/api/` path gets a 404 in JSON even from a browser, a wrong method on an `/api/` path still gets a 405, and no path reaches a file outside the folder
- [x] With no build, the app answers as it does today
- [x] With `AWS_LAMBDA_FUNCTION_NAME` set, a test finds a new connection for each request, none kept, and prepared statements off. Without it, the pool holds 4 as now
- [x] Two reads in a row through the handler work without the startup hook
- [x] A structure test finds nothing from `agent/` imported in `backend/`
- [x] With only `DATABASE_URL`, `VITE_SUPABASE_URL` and `UNDERCOVER_API_KEY` set, the backend starts and answers a read
- [x] `npm run check` passes, the server group check included, and the project's `.venv` is unchanged by it
- [x] The package, built in a temporary folder the way Lab 2 builds it, with Linux packages for Python 3.12, is under 50 MB zipped. Its size is reported

Lab 2 copies the whole of `data/` into the package, the handlers' decisions in `data/evals/` included. No operation serves those files, but they will be on AWS.

## The live checks

After one `npm run seed`, on the default model, with `npm run dev` running. Expect well under $0.25 in all, at about $0.001 a claim, with the evaluation before the build. The real figure will be reported.

- [x] `curl` to an agent route without the key gets a 401
- [x] Dana Whitfield signs in, and every page of the dashboard loads as before, with no errors in the console (Playwright MCP)
- [x] `uv run -m agent CLM-1001` decides CLM-1001
- [x] A dispatch then works the other 25 claims. CLM-1901 is referred with the check's reason, which its page shows first among its steps, and the other claims are decided as before
- [x] Dana signs off a held payout in the browser. It shows as paid, and the database has one payment for it
- [x] An evaluation of the evaluation set's tiny five flags none of them
- [x] An evaluation of the whole evaluation set at N=25 is compared with the one from before the build, and both are reported. One run can differ from the next by a few claims, so a clearly worse score is looked into and brought to you, not tuned away
- [x] The backend started with `AWS_LAMBDA_FUNCTION_NAME` set and `DATABASE_URL` on port 6543 serves the claims to a signed-in handler
- [x] With the dashboard built, `uv run --env-file .env -m uvicorn backend.main:app` serves it at `http://127.0.0.1:8000`, where Dana signs in, sees the claims and reloads a claim's page (Playwright MCP)
- [x] `npm run check` is green with `.env` moved out of the way, and `.env` is put back afterwards
- [x] The whole build's diff is reviewed against `docs/CODE_STANDARDS.md`

`docs/PROCESS.md` also lists runs for a change to how claims are worked, such as a dispatch killed partway. The brief names its own, so this plan keeps to those, with the one evaluation added for Phase 1. The tests cover work that is stopped and carried on.

**Results, December 29, 2026.** They are in `docs/STATUS.md`, under "With the security changes". The live runs cost $0.09 in all, with the evaluation before the build.

## Not settled until Lab 2

AWS's documentation says the Gateway doesn't support `anyOf`. It doesn't say whether that covers replies as well as inputs. Our inputs have none, but the replies of the claim's operations do, because a claim may have no decision or payment yet. If the Gateway refuses the document, look there first.
