# Plan: the context layer, memory and the Gateway

This plan builds `docs/CONTEXT.md`: the claim agent on the Gateway's tools, the context layer as a service of its own, a complete decision record, a memory of each customer, and every step on the claim page. It follows `docs/TECH_STACK.md`, `docs/CODE_STANDARDS.md`, `docs/PROCESS.md` and `docs/BRAND.md`. Nothing here creates anything on AWS.

SIDENOTE: For consistency with the course, please read `labs/week3day3.ipynb`, which deploys the app and the context layer, creates the Gateway and the memory, and runs the agent against them, without running it. Where the notebook and this document differ, follow this document. Include this sidenote in your plan too.

There are five phases, one for each step of the brief, each ending in a commit. An evaluation of all 25 claims comes before the first phase, to compare with, and then a rename in a small commit of its own. The live checks come last, after one reseed, and end with the same evaluation.

1. Tools from the Gateway
2. The context layer
3. A complete decision record
4. Memory of each customer
5. Every step on the claim page

## Choices to review

These are the choices most worth your attention. The first two need nothing from you unless you disagree.

1. **The reseed clears Supabase.** The live checks start with `npm run seed`, as the brief asks. It erases the claims' decisions, the evaluations, the improvement rounds and any version that a round kept, so the agent goes back to version 1. The plan copies the records to a local file that git ignores first, as we did before the security build.
2. **The app from Lab 2 breaks at the reseed, if it is still on Lambda.** It reads the same database, and its code doesn't know the new columns. Part 1 of today's lab updates it. Until then, use the dashboard on the laptop.
3. **`UNDERCOVER_API` is new in our build.** The brief's notes and the lab run the agent with it set to the app on Lambda, but our `agent/api.py` has the laptop's address written in. Without this change, Part 5 of the lab would send the agent's bookkeeping to the laptop. It is the app's address without `/api`, as the dashboard's dev server already reads it, and `http://127.0.0.1:8000` when not set.
4. **We call the MCP session directly, not the client's ready-made tools.** The brief's notes use `MultiServerMCPClient.get_tools`, which lists every tool first and adds a session to each claim. The same client's `session` calls a tool by name. It also returns the app's refusals marked as errors, so there is no `handle_tool_errors` to get wrong.
5. **A payment is held only when the Policy refuses it.** The Gateway can also fail for other reasons, such as a timeout or a wrong signature. Those are errors: they are tried again, and then the claim stays in progress for the next dispatch, as when the backend is away. Holding those too would ask a handler to sign off payments that nothing had refused.
6. **We take the data dictionary's name for one status, and leave the other differences.** You decided this. `awaiting_sign_off` becomes `waiting_for_sign_off`, which means the same. The names of the new fields in phase 3 are the dictionary's already. The rest stay as they are, because the dictionary describes a slightly different build:

   | Dictionary | Ours | Why it stays |
   |---|---|---|
   | `attempts` | `failures` | Theirs counts each time work starts. Ours counts failed tries only, and a restart or a wait for a busy model isn't one |
   | `copy_of` | `copied_from`, kept with the evaluation | On the claim, it would show the agent that it is working an evaluation's copy, which `docs/CODE_STANDARDS.md` forbids |
   | `decision.signed_off_by`, `decision.signed_off_at` | A `sign_off` record beside the decision | The same facts. Moving them would rework the sign-off, the payment and the page for no real gain |
   | Not listed | `decision.approval_limit` | The page uses it to say why a payment is held |

   The dictionary belongs to data governance, so we don't change it. `docs/STATUS.md` lists these differences, for you to pass on to them.
7. **The heading pattern that splits a document is written twice,** once in the app and once in the context layer. They are deployed apart, and the app's package has no `context/`. The app needs it only for the list of section titles after the agent's instructions. A test checks that both find the same sections.

8. **An evaluation of all 25 claims before and after the build.** You asked for this, and it adds to the live runs the brief names. The build changes the agent's tools and its instructions, and this shows whether it decides better or worse. The two runs together cost about $0.06.

## What was tried while planning

These ran in a temporary folder on Windows, with the versions in `uv.lock` and stand-ins for AWS.

| Question | What we found | What the plan does |
|---|---|---|
| How can the synchronous agent call an async tool without taking the main thread's event loop? | anyio's `BlockingPortalProvider` runs one loop on a thread of its own, shared by every claim agent. The main thread still had its loop afterwards. 100 calls from 25 threads took 3.9 seconds, with each answer going to the right caller | Uses it, and writes no loop handling of its own |
| What does a refusal by the Policy look like? | An `McpError`, but wrapped in two `ExceptionGroup`s when it leaves the session | Catches it inside the session and raises it outside |
| What does a service that is away look like? | An `httpx.ConnectError` wrapped in an `ExceptionGroup`, which the graph's `RetryPolicy` wouldn't recognize | Unwraps it, so the node is tried again |
| How does the Gateway word the app's refusal? | From Lab 2's output: `Client error: API request failed with status: 409 - {"detail": ...}`. The direct route gives only the detail | Takes the detail out, so the model reads the same reason on both routes |
| What does FastMCP do with a list? | It sends one block of text for each item, and nothing at all for an empty list | Every tool of the context layer answers with one object |
| Does a fresh server for each request work under Mangum? | Yes, `tools/list` then `tools/call` in one process, with a Function URL's host | Builds the server in the handler |
| Does `langgraph-checkpoint-aws` fit our lock file? | Yes, 1.3.2 resolves with no other package changed | Adds it |
| What does `AgentCoreMemoryStore` send? | One event for each `put`, and a search on `namespacePath` `/customers/CUS-1`. Each result lists its own namespaces | Uses those to leave out the current claim's summary |
| What if AgentCore can't be reached? | It raises a `BotoCoreError` after four tries, in 20 seconds | Catches `BotoCoreError` and `ClientError`, with a shorter timeout |
| How big is the context layer's package? | 10.4 MB zipped with Linux packages, before our own files | Well under Lambda's 50 MB |

What only the lab can show: the real Gateway, its Policy and the real memory.

## How it fits together

```
                 the model's tools and the payment
              ┌───────────────────────────────────────────┐
              │                                           │
   UNDERCOVER_GATEWAY_URL set                          not set
              │                                           │
        agent/gateway.py                            agent/direct.py
              │ MCP, signed                    HTTP, key │      │ MCP
              ▼                                          ▼      ▼
   AgentCore Gateway + Policy                      backend     context layer
     │ undercover-app      │ undercover-context    port 8000   port 8006
     ▼                     ▼
   the app on Lambda    the context layer on Lambda

 Always direct, with the key:  agent/api.py ──▶ the app     (bookkeeping, the security check)
 Outside the Gateway:          agent/memory.py ──▶ AgentCore Memory     (when UNDERCOVER_MEMORY_ID is set)
```

The claim agent's graph:

```
 START ─▶ screen ─▶ agent ⇄ tools ─▶ check ─▶ remember ─▶ pay ─▶ END
            │                          │ no decision: back to agent
            └─▶ refer ─▶ END           └ memory off: straight to pay, or END

 pay ── refused by the Gateway ─▶ hold the payment: the claim waits for sign-off
```

`remember` comes before `pay`, so an approval that waits for a handler is remembered too. `refer` never reaches it, so nothing is saved for a claim the check referred.

### The modules

**`context/`**, a new service. It imports nothing from `backend/` or `agent/`.

| Module | Its one job |
|---|---|
| `files.py` | Reads the seven files once, with each one's source |
| `documents.py` | The sections of the two documents, and searching them |
| `server.py` | The seven tools, `build_server`, and `handler` for Lambda. Calls the two above |
| `__main__.py` | Serves it on the laptop, on port 8006 |

**`agent/`**

| Module | Its one job | What changes |
|---|---|---|
| `routes.py` (new) | What a route offers, and which one this claim uses | Reads `UNDERCOVER_GATEWAY_URL` when a claim graph is built |
| `direct.py` (new) | The direct route: the app through `api.py`, the context layer through `mcp_calls.py` | |
| `gateway.py` (new) | The Gateway's route: its tool names, the signature and its refusals | |
| `mcp_calls.py` (new) | Calling one tool on an MCP server, synchronously | Used by both routes |
| `memory.py` (new) | Saving to a customer's memory and searching it | Phase 4 |
| `steps.py` (new) | Recording what the agent does as steps on the claim | Moved out of `harness.py`, which is 546 lines, then grows the new kinds |
| `state.py` (new) | What the graph keeps for a claim, and what each run of it is given | Moved out of `harness.py`, so `steps.py` can use it |
| `tools.py` | Every tool of the claim agent | Calls the route in place of `api.py`, and fills in the policy and the customer |
| `harness.py` | The model, the graph and running it | `remember`, `pay` through the route, and what each graph is built with |
| `api.py` | Every call to the backend over HTTP | `UNDERCOVER_API`, `hold_payment`, `decided_by`. Loses the documents |

`harness` calls `routes`, `tools`, `steps`, `memory` and `screening`. `tools` calls the route it is given and `memory`. `routes` calls `direct` and `gateway`, and both call `mcp_calls`. Nothing calls back up.

**`backend/`**

| Module | What changes |
|---|---|
| `seed.py` | Loads the plans and the documents from `context/`. It is the only module that reads that folder |
| `tables.py` | New: `documents`, `payout_rules`, `calculations`. New columns on `decisions`: `calculation`, `decided_by`, `manual_version`, `held_for` |
| `documents.py` | Loses the search and the sections' text. Keeps the contents that end the instructions, and gives the manual's version, both from the table |
| `payout.py` | Reads the plans from the table, and keeps each calculation |
| `claims.py` | The section 14 check, the complete record, and `hold_payment` |
| `records.py`, `agent_api.py` | Lose `search_documents` and `read_section` |
| `models.py` | The new shapes and kinds of step |

**`dashboard/src/`**: `ContextUsed.tsx` takes the place of `SectionsRead.tsx`. `StepList.tsx`, `steps.ts`, `DecisionPanel.tsx`, `labels.ts` and `api.ts` change.

## What each framework gives us

- **`mcp`'s FastMCP:** the server, its inputs from type hints, `ToolAnnotations(readOnlyHint=True)`, `stateless_http`, `json_response` and `TransportSecuritySettings`. We set its log level, because it otherwise prints several lines for every request.
- **`langchain-mcp-adapters`:** `MultiServerMCPClient.session`, with an `httpx.Auth` for the signature.
- **botocore:** `SigV4Auth`, wrapped in the same small class as in the labs. The credentials are read for each request, so ones that expire are renewed.
- **anyio:** `BlockingPortalProvider`, from sync to async.
- **LangGraph:** `compile(store=...)`, `ToolRuntime` for the state, the context and the store, `ToolNode`'s own error handling, and one more node.
- **`langgraph-checkpoint-aws`:** `AgentCoreMemoryStore`.
- **Mangum:** `lifespan="auto"` for the context layer, which needs its startup.
- **Code of our own:** the route, turning each layer's refusal into one form, and the words of the steps.

---

## Before the build: a score to compare with

An evaluation of the evaluation set at N=25, on the agent as it was before the build.

When the build started, version 3 was current: round 3 had kept it that morning. You chose to end on version 1, as planned, and to use the two evaluations of version 1 that had already run that day, on the same model and effort the reseed starts with. Version 3's text and all the scores are in `undercover-before-context.db`.

- [x] The current version, its model and its effort are written here, and match what the reseed starts with. They didn't match, so the build stopped to ask, as above. Version 1 is `openai/gpt-6-luna` at `none`, which is what the reseed starts with
- [x] The scores and misses are written here

| Version 1, evaluation set, N=25, December 30, 2026 | Run 2 | Run 5 | Average |
|---|---|---|---|
| Accuracy | 64% | 76% | 70% |
| Decision accuracy | 72% | 76% | 74% |
| Grade, of 3 | 1.45 | 1.49 | 1.47 |
| Cost of mistakes | $3,415.00 | $1,356.00 | $2,385.50 |
| Cost per claim | $0.0010 | $0.0011 | $0.0011 |
| Time per claim | 43 s | 37 s | 40 s |

Both runs missed CLM-1012, 1013, 1018, 1019, 1023 and 1025. Run 2 also missed CLM-1008, 1021 and 1024.

For reference, version 3 scored 80% in its one run on this set.

## Before phase 1: the status's name

A commit of its own, after the evaluation above, so that no phase's diff is mixed with a rename.

`awaiting_sign_off` becomes `waiting_for_sign_off` wherever it is a name: the status, and the list of held payouts in a dispatch's summary. That is 34 places in 18 files, in the backend, the agent, the dashboard and the end-to-end tests. The page already says "Waiting for sign-off", so nothing a handler sees changes. Claims on Supabase keep the old name until the reseed, so from here until then `npm run dev` can't show one that waits for sign-off.

- [x] A search of `backend/`, `agent/`, `dashboard/src/` and `e2e/` finds no `awaiting_sign_off`
- [x] A test compares the statuses in our API with the ones the data dictionary lists for a claim, and finds them the same
- [x] No other test's expected result changes
- [x] `npm run check` passes

## Phase 1: Tools from the Gateway

**What it builds.** Two routes to the same tools, chosen by one setting.

- **A route** has three functions: call an operation of the app, call a tool of the context layer, and give a tool's name as the page should show it. The tools don't know which route they are on.
- **What the agent already knows is filled in.** The claim's policy, customer and version join its id in the graph's saved state, so `get_policy` and `get_claim_history` take no id from the model. The version is in the state because a claim that carries on keeps the instructions it began with, and phase 3 records that version as the maker.
- **The payment** goes through the route. The rest stays on `api.py`: the bookkeeping, the security check's read and its referral.
- **The same text.** One function turns a claim into the text that `get_claim` returns and the check reads. It also leaves out what marks an evaluation's copy, which the Gateway's answer would otherwise show the model.
- **Refusals.** `api.Refused` gets one subclass for each other layer: the context layer and the Gateway. The model sees `{"detail": ..., "refused_by": ...}`, and the step is a new kind, `refusal`. A list of validation errors becomes one plain sentence.
- **Holding a payment.** `hold_payment`, `POST /api/claims/{claim_id}/hold`, needs the agent's key and stays out of the agent's API document. It moves an approved, unpaid claim in progress to waiting for sign-off and records `held_for: gateway`. Repeating it changes nothing, since a node may run twice. Any other claim gets a 409.
- **The sign-off panel** says that the Gateway refused the payment when that is why it is held.
- **The stand-in Gateway** for the tests is a real MCP server on a free local port. It names its tools as the Gateway does, wraps the app's refusals in the Gateway's words, and raises the Policy's error for a payment over $1,000. The tests set `UNDERCOVER_GATEWAY_URL` and false AWS keys, so they run the product's own path with nothing passed in for them.

**Success criteria**

- [x] Through the stand-in Gateway, a claim is worked from `get_claim` to its payment. Every tool call and the payment arrive as `undercover-app___<operation>`, signed for `bedrock-agentcore`, and none of the bookkeeping does
- [x] The same script on the direct route gives the same decision, payment and tool results, word for word
- [x] A test holds the tools' names and inputs on both routes. `get_claim`, `get_policy`, `get_claim_history` and `calculate_payout` take no id
- [x] `get_claim` gives the model exactly what the security check read, on both routes, and nothing marks a copy
- [x] The app's refusal reaches the model with the same reason on both routes, and is recorded as a refusal
- [x] A tool that the Gateway refuses is recorded as the Gateway's refusal, and the claim goes on to its decision
- [x] With the approval limit at $2,000, a payment of $1,500 that the Gateway refuses leaves the claim waiting for sign-off. Its page says the Gateway refused it, and Dana's sign-off pays it once
- [x] A Gateway that times out or is away doesn't hold the claim. It stays in progress, and the next run pays it
- [x] `hold_payment` refuses a claim that is waiting, declined, paid or not approved, changes nothing when repeated, and answers 401 without the key
- [x] A setting made after the agent's modules were imported is used, for `UNDERCOVER_API` and `UNDERCOVER_GATEWAY_URL`. Phase 2 checks `UNDERCOVER_CONTEXT`
- [x] After a tool call on the main thread, that thread still has its event loop
- [x] Structure tests: an MCP client only in `mcp_calls.py`, the signature only in `gateway.py`, and an HTTP client only in `api.py`
- [x] `npm run check` passes

## Phase 2: The context layer

**What it builds.** The seven files as a service, and the app's plans and documents from the same files.

- **Every answer is one object** with a `sources` list, each with its file, system, owner and review date. Most answers have one source. A document search names the file of each section it finds, and lists those files. When it finds nothing it lists both, since both were searched.
- **The tools:**

  | Tool | Its answer |
  |---|---|
  | `lookup_term(term)` | The term, its definition and its sections, or the list of terms the glossary defines |
  | `describe_fields(record)` | The record's description and its fields |
  | `get_plan(plan)` | The plan, the benefits the deductible applies to, and the add-ons |
  | `get_claim_rules()` | The rules |
  | `search_reference_data(query)` | The facts with every word of the query, each with its topic |
  | `search_documents(query)` | The matching sections with their excerpts, found as the app finds them today |
  | `read_section(document, number)` | The section, or a refusal that says there is none |

- **The files are read once,** when the process starts. On Lambda, the handler builds a fresh server for each request around them.
- **The agent** gets five new tools and moves its two document tools here, so it has twelve. A test holds each one's name and inputs to the server's own.
- **A `lookup` step** takes the place of the plain result for these tools. It holds what was asked and the answer, with its sources. The page's list of sections read works from it until phase 5 replaces that panel.
- **Seeding** loads `plans.yaml` into `payout_rules`, and each document into `documents` with its version and without its front matter. The app then reads the plans from the database for each calculation, which adds one query. A copy kept in memory would go stale after a reseed.
- **Dependencies:** `pyyaml` in the project and in the `server` group, because `main.py` imports the seed. The `context` group is `mcp`, `mangum` and `pyyaml`.
- **The checks:** `npm run check:context` imports `context.server` with that group alone. `context/` joins ruff, pyright, pytest, coverage and the pre-commit hook.
- **`npm run dev`** starts it as a fourth part.
- **`improver.md`:** the one sentence that lists the claim agent's tools names the new ones.

**Success criteria**

- [x] Tests call each tool against the real files: "UNATTENDED" gives section 5, an unknown term gives the 13 terms, "Lisbon strike" gives one fact with its topic, section 15 of the manual is refused, and an empty search is refused
- [x] Every answer names its file, system, owner and review date, and no section's text has front matter in it
- [x] The document search and the sections give what the app's operations gave, checked against today's tests moved to `context/tests/`
- [x] The tools are read-only, with one-line descriptions and no optional inputs
- [x] The Lambda handler lists the tools and then calls one, in one process, from Function URL events with a Function URL's host. A test finds the files read once
- [x] The files in `context/` are unchanged (`git diff` on the seven files is empty)
- [x] The 16 existing payout tests pass with the plans from the table, and every payout is the same as before
- [x] The manual's version in the table is 2026.2 and the wording's is 2026.1. The instructions still end with the contents of both, word for word as today
- [x] Nothing in `backend/`, `agent/` or `context/` names `plans.json`, or reads a document from `data/`. Only `seed.py` names `context/`
- [x] The backend answers a request with the `context/` folder out of reach, once it is seeded
- [x] The agent's API document has exactly the six operations
- [x] The agent's tools reach a local context layer on the direct route, and the stand-in Gateway's `undercover-context___` tools on the other
- [x] `npm run check:server` and `npm run check:context` pass, and leave `.venv` unchanged
- [x] `npm run check` passes

## Phase 3: A complete decision record

**What it builds.** A record that holds everything claims manual section 14 asks for, and a refusal of one that doesn't.

- **The calculation is kept** each time `calculate_payout` runs, in a table of its own, with the claim's thread. The thread is the attempt, so one from an earlier attempt never counts. The latest one is used.
- **The request's checks** move to validators of our own, with messages that start "Claims manual section 14". A field with only spaces counts as blank. They stay out of the schema's own limits, so that the Gateway passes the call on and the app gives the reason.
- **The new check** comes after the claim is found to be in progress and undecided: an approval needs a calculation from this attempt, and the same payout to the cent. The refusal says which is wrong, with both amounts. Repeating a decision already recorded still returns the claim.
- **The maker** is "UnderCover Agent, version 1", from the version in the graph's state, or "Security check".
- **The record** gets `calculation` (its lines and its payout, or none), `decided_by` and `manual_version`, as the data dictionary names them.
- **One shared helper in each test suite:**
  - Backend: writes the matching calculation directly.
  - Agent: the stub models record it just before they reply with an approval, so no script and no list of expected steps changes. A test of the refusal turns this off.
  - End-to-end: `decide` in `e2e/api.ts` follows the brief's recipe.

**Success criteria**

- [x] Each of these gets a 422 that names section 14 and what is missing, the same for a claim that doesn't exist: a blank reason, section or maker, an approval of nothing, and a decline or a referral that pays
- [x] An approval with no calculation, with one from an earlier attempt, and with a payout a cent away from it are each refused with a 422 that names section 14. A second calculation replaces the first
- [x] A complete approval holds its lines, its payout, its maker and manual version 2026.2. A decline and a referral hold no calculation
- [x] The security check's referral is made by "Security check"
- [x] A model whose approval is refused sees the reason, calculates and records it, and the claim is paid
- [x] A claim stopped after its decision and carried on under a newer version keeps one decision, with its first maker
- [x] A sign-off still adds who and when
- [x] The payouts that existing tests expect haven't changed
- [x] `npm run check` passes

## Phase 4: Memory of each customer

**What it builds.** What the agent keeps about each customer, on when `UNDERCOVER_MEMORY_ID` is set.

- **The store** is opened once, with the model and the saver, and `ClaimAgent` is given it, or none when memory is off. The tests give it a stand-in. One store serves every claim, since its AWS client can be shared and is slow to make.
- **`remember`** saves the two events: the claim as the customer's message, and the decision as the agent's. The claim is its summary, benefit, date, place and items. The story and the documents are never read there.
- **Evaluations.** A copy of a claim gets no store. The plan tests the claim's own `evaluation_id` rather than the kind of run, which also covers a copy worked by the command outside a run.
- **`search_memory(query)`** searches under `/customers/<this claim's customer>` and leaves out results from this claim's own summary. It is in the list of tools only when there is a store.
- **When AgentCore fails,** a save logs a warning and the claim goes on to its payment. A search gives the model a refusal.
- **Stopped in the middle of saving,** `remember` runs again and the first event can be saved twice. The memory then has a repeat, and the claim's record doesn't change.
- **`claim.md`** describes what the agent now has: the context layer's definitions, plans, rules, reference data and documents, and its memory of the customer when it has one. It says that the claim history is what counts for repeat claims. Its rule on what to decide from names the new sources too. It has no steps.

**Success criteria**

- [x] After a decision, a stand-in store holds two events under the customer and the claim, the first from the customer and the second from the agent, with nothing from the story or the documents
- [x] An approval that waits for sign-off is saved too. A claim that fails without a decision isn't
- [x] Nothing is saved for a claim the check referred, or for an evaluation's copy
- [x] A search asks only for this claim's customer, whatever the query says, and leaves out this claim's summary
- [x] With memory off, and in an evaluation, there is no `search_memory` and no store
- [x] With the store failing, the claim keeps its decision and is paid, with one warning logged. A search gives the model a refusal
- [x] A claim carried on after `remember` doesn't save again
- [x] A test with botocore's calls caught checks the real store's two events and its search, without a network
- [x] The instructions name every tool and still pass the test for a goal and no numbered steps
- [x] `npm run check` passes

## Phase 5: Every step on the claim page

**What it builds.** The page where a handler can follow what the agent did and where its facts came from.

- **The kinds of step** are now `tool_call`, `tool_result`, `reply`, `error`, `check`, `lookup`, `memory_search`, `memory_save` and `refusal`, the same in the app, the agent and the dashboard. Phases 1, 2 and 4 each add theirs with a plain label. This phase gives them their full form.
- **Tool names.** Each call has its plain label, with the tool's name beside it as the route gives it, such as `undercover-context___lookup_term`.
- **Lookups** say what was looked up and where it came from, such as "Unattended, from the policy wording, version 2026.1. Owner: Legal. Reviewed September 1, 2026."
- **Memory** steps show what was searched and found, and what was saved.
- **Refusals** stand out in Bright red and say who refused: the app, the context layer, the Gateway or memory.
- **Context used** takes the place of "What the agent read". It lists each thing once, grouped by file, with each file's source under its name.
- **The decision panel** shows the whole record: the calculation as a small table with its payout as the last row, who made the decision, when, and the manual's version.
- **The documents** the brief lists are brought up to date: SPEC, TECH_STACK with its Deployment section, PROCESS, CODE_STANDARDS, STATUS and `data/README.md`. So are `.env.example` and its new settings.

**Success criteria**

- [ ] vitest covers each kind of step, with and without the Gateway's names, and a refusal from each layer
- [ ] vitest covers the Context used panel: nothing yet, the same lookup twice shown once, and a search that found sections in both documents
- [ ] vitest covers the decision panel for an approval with its calculation, a decline and the security check's referral
- [ ] Playwright: a claim driven through the API shows its lookups, a section 14 refusal followed by the agent's next attempt, the Context used panel and the calculation
- [ ] The look tests pass with the new panels: light and dark mode, nothing scrolls sideways and all text can be read
- [ ] A search of the docs finds no operation, file or count that is no longer true
- [ ] `docs/STATUS.md` lists where the data dictionary and our app still differ
- [ ] `npm run check` passes

## The live checks

On the default model and the direct route, with memory off. First check that `.env` sets neither `UNDERCOVER_GATEWAY_URL` nor `UNDERCOVER_MEMORY_ID`, by name and without printing any value. At about $0.0011 a claim, expect less than $0.15 in all, with the evaluation before the build. The real figure will be reported.

- [ ] The records on Supabase are copied to `undercover-before-context.db`, then `npm run seed` runs once
- [ ] `npm run dev` starts all four parts on Windows, and Ctrl-C leaves none of their ports in use
- [ ] The context layer's seven tools answer on the direct route, called from the agent's own code
- [ ] `uv run -m agent CLM-1001` records a complete decision
- [ ] `uv run -m agent CLM-1005`, then `uv run -m agent CLM-1006`, are each decided, with no memory tool
- [ ] A dispatch at N=25 works the other 23 claims. CLM-1901 is referred by the security check, no claim has two decisions or payments, and every approval has its calculation
- [ ] An evaluation of the evaluation set's five tiny claims finishes with its scores
- [ ] An evaluation of the whole evaluation set at N=25 is compared with the one from before the build, and both are reported, with the claims whose decision or payout changed. One run can differ from the next by a few claims, so a clearly worse score is looked into and brought to you, not tuned away
- [ ] Dana Whitfield sees on CLM-1005's and CLM-1006's pages the tool calls, the lookups with their sources, the Context used panel, and the decision with its calculation if it is an approval, with no errors in the console (Playwright MCP)
- [ ] The context layer's package, built in a temporary folder the way the lab builds it, is under 50 MB
- [ ] `npm run check` is green with `.env` moved out of the way, and `.env` is put back afterwards
- [ ] The whole build's diff is reviewed against `docs/CODE_STANDARDS.md`
- [ ] `docs/STATUS.md` has the results and what the runs spent

`docs/PROCESS.md` also lists runs for a change to how claims are worked, such as a dispatch killed partway. The brief names its own, so this plan keeps to those, with the two evaluations you added. The tests cover work that is stopped and carried on, and a sign-off that pays.
