# Plan: an improver for the claim agent, and handlers who sign in

This plan builds `docs/IMPROVE.md`: handlers who sign in, the claim agent's configuration in versions, a Settings page, a judge for the agent's explanations, an improver that proposes changes in rounds a handler approves, and a dashboard that looks like enterprise software. It follows `docs/TECH_STACK.md`, `docs/CODE_STANDARDS.md`, `docs/PROCESS.md` and `docs/BRAND.md`. The earlier plans are finished and stay as they are.

SIDENOTE: For consistency with the course, please read `labs/week2day5.ipynb` and build the judge, the configuration's versions and the improver in the same style as the lab. Where the lab and this brief differ, follow the brief.

There are seven phases, in the brief's order:

1. Handlers sign in
2. The configuration in versions, and the Settings page
3. The judge
4. The improver's rounds: the backend and the agent
5. The Improvement page
6. The look of the whole dashboard
7. The live runs and the handover

That is one more than usual. The improver is split in two so you can review its rules before its page.

## The review's answers

John reviewed this plan on December 28, 2026, and agreed with every point below. Three answers add to it:

- **Prices are today's, not the lab's.** `data/models.json` starts with OpenRouter's prices on December 28, 2026: Luna $0.10 in and $0.50 out, Gemini 3.5 Flash Lite $0.30 and $2.50, and DeepSeek V4.1 Flash $0.05 and $0.24.
- **The four live calls to the judge in Phase 3 are fine,** once.
- **OpenRouter can refuse a call itself,** because the key has a limit of $5 a day. OpenRouter answers 403 (or 402) and names the limit in `error.metadata.limit_source`. Retrying can't help, so:
  - a claim in hand stays in progress with no failure counted, for the next dispatch to carry on
  - the dispatch, evaluation or round stops, and the dashboard says why
  - a judge that is refused leaves its claims not graded
  - the one exception is `openrouter_in_flight_budget`, a passing limit on calls at once, which is waited out like a rate limit

## For your review

Please check these first, because changing one later means rework.

### Decisions I'd like you to confirm

1. **One small live check of the judge, beyond the brief's runs.** The brief gives the judge the agent's section as a field of its own, so the lab's questions need their field names changed. I'd like to repeat the lab's check in Phase 3: four explanations of CLM-1001 whose grades we know. That is four calls to Jev, well under a cent. If you'd rather not, the first live grades come in Phase 7.
2. **DeepSeek's price.** The lab lists DeepSeek V4.1 Flash at $0.30 in and $1.20 out. OpenRouter lists it today at $0.05 and $0.24. The other two models match. **Agreed: start with today's prices.**
3. **When a round is stopped, claims already being worked finish.** No new claim starts and the improver makes no more model calls, but the claims in hand (up to 25) run to their end, about half a minute. Their cost is still recorded, and so is that of an improver call already on its way. Otherwise the round's cost would be wrong.

### How I read the brief where it leaves room

4. **The approval limit is saved with each decision.** "A new limit applies to the decisions recorded after it" can't work if a payment is checked against today's limit. Raising the limit would let a payout already held go through unsigned. Lowering it would block one already approved. So each decision keeps the limit it was made under.
5. **A version's diff is against the version it was built from.** If version 2 is rolled back, version 3 is a change to version 1, and a diff against version 2 would mislead. The page says "Compared with version 1".
6. **One change and one recipe for each round.** A rejected proposal can be followed by another, but once a change is approved the round tries no second one.
7. **An approved version that is never evaluated is rolled back,** for example if the improver ends its turn early.
8. **The first evaluations count against the limit.** If it runs out during them, the round stops and says so. The next round runs only the evaluations still missing.
9. **A round that has spent its limit makes no more improver calls either,** so it may finish without a new recipe.
10. **Stopped evaluations aren't graded.** Grading them would spend more after a limit or a stop.
11. **A current version with no grade,** because the judge was down, is compared on the other three measures. The new version still needs a grade above the floor.
12. **Differences of exactly the noise or the tolerance don't count.** Python says `0.8 > 0.7 + 0.1` is true, so the rule rounds before it compares.
13. **A claim carried on by a later dispatch keeps the instructions it started with,** as today, and uses the model of the dispatch's version.
14. **Reading stays open.** The dashboard shows nothing until a handler signs in, and every action is checked. The backend's read operations are shared with the agent, which has no key until Week 3, so they don't ask for a sign-in yet.

### Where the brief's notes don't match our code

| The note | Our build | What I'll do |
|---|---|---|
| `start_dispatch` and `start_evaluation` need a signed-in handler | Here the agent's service calls those. The dashboard calls `request_dispatch` and `request_evaluation` | Protect the two `request_` operations and `sign_off_claim`. Protecting the others would lock the service out |
| `handler_decisions` lacks the reason and the reference | It already has the reason | Add the reference |
| No reasoning effort is recorded as `none` | It is recorded as null | Record it as `default`, never null |
| `test_the_agent_cant_read_the_scoreboard` | Ours is `test_the_agent_never_reads_the_answer_key_or_a_score` | Keep ours, and extend it to the improver's client |
| `agent/api.py` starts no runs | It starts them, but never returns a score | Leave it. Nothing in it can read a score or a handler's decision |

I haven't looked at Ed's branches.

### Before Phase 7

- **`npm run seed` wipes the queue on Supabase.** The new tables and columns need it, so the present dispatches and evaluations go. I won't touch Supabase's data until Phase 7. Until then the browser checks run on SQLite with stub models, apart from real sign-ins.
- **Your setup looks ready.** Sign-ups are off, the project signs with ES256, `.env` has the three new lines, and the OpenRouter key has a $5 limit with $4.90 left.

## How it fits together

```
 Supabase Auth ◀── email and password ── Dashboard (5173) ── access token with each action ─┐
      │ public keys                        Queue, Scoreboard, Configuration,                 │
      ▼                                    Improvement, Settings                             ▼
 ┌──────────────────────────────── Backend (8000) ───────────────────────────────────────────┐
 │ who the handler is · settings · versions and recipes · rounds, their limit and our rule   │
 │ evaluations ── finishing one ──▶ the judge: Jev, on OpenRouter's Decisions endpoint        │
 └──────▲──────────────────────────────────▲──────────────────────────────┬──────────────────┘
        │ agent/api.py                      │ agent/improver_api.py         │ start, approve, reject
        │ claims, no scores                 │ results, proposals, verdict   ▼
 ┌──────┴───────────────────────────────────┴───── Agent's service (8002) ───────────────────┐
 │ one thing at a time: a dispatch, an evaluation, or a stretch of the improver's work       │
 │ dispatcher ──▶ claim agents            improver ── run_evaluation ──▶ dispatcher           │
 └────────────────────────────── progress saved in Supabase ─────────────────────────────────┘
```

A round:

```
start ─▶ first evaluations ─▶ improver working ─▶ change waiting ─┬─ approve ─▶ evaluations ─▶ verdict
         (only those missing)       ▲                             │             (3)           kept or
                                    └──── reject, with a reason ──┘                          rolled back
                                                                                                │
       finished ◀─ approve ─ recipe waiting ◀─ improver working ◀───────────────────────────────┘

 stopped: by a handler at any point, or by a restart unless the round is waiting for a handler
```

## The code's layout

New modules are marked **new**. Modules not listed stay as they are.

### Backend

| Module | Its one job | Uses |
|---|---|---|
| `auth.py` **new** | Who is signed in: checks the token, finds the handler, and refuses one who can't sign off over the limit | `db`, `tables` |
| `settings.py` **new** | The platform's settings, their changes, and the models allowed | `auth`, `db`, `tables` |
| `configuration.py` **new** | The versions of the configuration and the recipe, which is current, and what each changed. No scores | `db`, `tables`, `settings` |
| `judge.py` **new** | The one call to Jev, and what its answer means | `models` |
| `spending.py` **new** | What a round has spent, what is left, and whether it may start another claim | `db`, `tables` |
| `rounds.py` **new** | A round's life: its stages, proposals, decisions and verdict | `auth`, `settings`, `configuration`, `evaluations`, `spending`, `scoring`, `agent_service` |
| `evaluations.py` | Also grades an evaluation as it finishes, averages a version's scores and gives the improver's view of its mistakes. Still the only reader of the handlers' decisions | also `judge`, `configuration`, `spending` |
| `scoring.py` | Also the average grade and the rule that keeps or rolls back a version, as plain functions | nothing |
| `claims.py` | Sign-off by the signed-in handler, the limit saved with each decision, and no new claim for a round that may not start one | also `auth`, `settings`, `spending` |
| `payout.py` | Takes the approval limit from the settings | also `settings` |
| `runs.py` | A run records its version, and a dispatch uses the current one | also `configuration`, `auth` |
| `agent_service.py` | Also starts a round and passes on an approval or a rejection | nothing |
| `records.py` | Loses the instructions, which are now a version | as today |
| `instructions/recipe.md`, `instructions/improver.md` **new** | The lab's first recipe, and the improver's instructions around it | |

No import goes in a circle: `auth` and `settings` come first, then `payout`, `spending` and `claims`, then `configuration` and `runs`, then `evaluations`, then `rounds`.

### Agent

| Module | Its one job | Uses |
|---|---|---|
| `improver.py` **new** | The improver: its four tools, its middleware and one stretch of its work | `improver_api`, `harness`, `dispatcher` |
| `improver_api.py` **new** | The improver's calls to the backend, sent through `api.call`, so there is still one HTTP client | `api` |
| `harness.py` | Builds the claim agent for a version, and any model from a name and an effort | `api`, `tools` |
| `service.py` | Also starts a round and takes approvals. Its one-run lock now knows what is running | also `improver`, `improver_api` |
| `api.py` | Reads a version. No scores and no decisions | nothing |

`dispatcher.py` hardly changes. `tools.py` stays the claim agent's own. If the improver's tools lived there, the claim agent's module would import the way to the scores, so they go in `improver.py`, and the structure check names both homes.

### Dashboard

| Module | Its one job |
|---|---|
| `auth.ts` **new** | The Supabase client: sign in, sign out and the access token. The only place that names it |
| `Session.tsx`, `SignInPage.tsx` **new** | Who is signed in, for every page, and the form |
| `ConfigurationPage.tsx`, `SettingsPage.tsx`, `ImprovementPage.tsx` **new** | The three new pages. Configuration replaces `InstructionsPage.tsx` |
| `RoundPanel.tsx`, `VersionChart.tsx` **new** | The open round with its proposal, and the chart in SVG |
| `DiffView.tsx`, `ConfirmDialog.tsx`, `PageHeader.tsx`, `PageState.tsx` **new** | One diff view, one dialog, one page header, and one way to show loading, empty and error |
| `theme.ts` **new** | Light, dark or the same as the computer, kept in the browser |
| `api.ts`, `labels.ts`, `format.ts`, `Layout.tsx`, the existing pages | As today, with the new shapes, words and look |

`e2e/` gains `auth-service.ts` and `judge.ts`, the two stand-ins, and specs for sign-in, settings and a round.

## The records

| Table | Holds |
|---|---|
| `handlers` (changed) | Gains the email |
| `setting_changes` **new** | Every value a setting has had, with who set it and when. The latest is in force |
| `versions` **new** | Number, instructions, model, effort, the version it was built from, the reason, who proposed it, who approved it, when, and where it stands |
| `recipes` **new** | The same for the recipe |
| `rounds` **new** | Recipe version, a copy of the settings and models allowed at the start, stage, version tried, scores before and after, verdict and why, thread id, who started and stopped it, and times |
| `proposals` **new** | Each change or recipe proposed in a round, with its reason, and who approved or rejected it, when and why |
| `improver_calls` **new** | One improver model call: its round, tokens and cost |
| `grades` **new** | A claim's score, letter, two probabilities and cost. No row means not graded |
| `runs` (changed) | Gains the version and the round. The effort is never null |
| `decisions` (changed) | Gains the approval limit in force |
| `handler_decisions` (changed) | Gains the reference |

`data/improvement.json` holds the starting settings, with the lab's values and 25 agents at once. `data/models.json` holds the models allowed, with efforts and prices as numbers.

## What the frameworks give us, and what we write

I read the source of the installed versions. Points marked "tested" I tried in scratch scripts with no model calls.

**LangChain 1.4.2**

- `create_agent` with `HumanInTheLoopMiddleware` on the two propose tools. A rejection reaches the model as an error result holding the handler's reason, and a new process with the same saver picks up a paused round (tested).
- Its `when` option lets a proposal outside the models allowed skip the pause. The tool then runs, and answers with the refusal (tested).
- **A trap.** `when` runs again on resume. If its answer has changed by then, a change the handler *rejected* still runs (tested). So `when` looks only at the call, the conversation and the round's own copy of the models allowed, none of which change while it waits. As a second guard, only the backend's record of a handler's approval can create a version. The tool itself saves nothing.
- `ModelCallLimitMiddleware(thread_limit=30)` caps a round. Its count is saved with the thread, so it covers every stretch (tested).
- `ToolErrorMiddleware` hands the backend's refusals to the model, and `ModelRetryMiddleware` retries a failed call.
- `parallel_tool_calls=False` goes in the request's model settings and reaches the model's tool binding (tested).

**LangGraph 1.2.25**

- `PostgresSaver` on the service's existing pool of 4, with `durability="sync"`. The round's thread id is new each time.
- Run inside a tool, the dispatcher's graph writes into the improver's saved thread. In a fresh `contextvars.Context` it doesn't (tested both ways).

**The `openrouter` SDK 1.2.26**

- An address set on the client is ignored and one passed on the call is used. `retries=None` turns retries off (tested).
- `timeout_ms` limits each phase of a call, not the whole call, so a slow one could pass 10 seconds. Grading therefore has a deadline of its own, 15 seconds. A claim still waiting then is not graded.

**Sign-in**

- PyJWT 2.15.1's `PyJWKClient` fetches and caches the public keys. We check the signature, the audience, the issuer and the expiry. PyJWT is installed only through other packages today, so it is added to `pyproject.toml`.
- FastAPI's `HTTPBearer` reads the token, as a dependency of each protected operation.
- SQLAlchemy refuses `db.begin()` once the connection has read anything (tested). The handler's lookup therefore runs in a transaction of its own, before the operation's.

**The dashboard**

- `@supabase/supabase-js` 2.121 keeps the session and renews its token.
- Vite's `envDir` can be turned off. It will point at the repo root only in `development` mode, which `npm run dev` uses. Vitest and the end-to-end tests use other modes, so they never read `.env`.
- The dialog is the browser's own `<dialog>`, which handles focus and Escape. jsdom doesn't have `showModal`, so the unit tests' setup supplies it.

**Ours:** the round's stages, the rule, the spending checks, the diff's display and the chart.

## Key choices, and why

- **The backend holds every rule and the improver only asks.** The backend picks which version an evaluation runs, checks the estimate, counts the spending and works out the verdict from its own records. The improver has no operation to change a setting, a model list or a verdict.
- **Approving is what creates a version.** The approval and the new version are saved in one transaction, with the text the handler saw. Nothing the improver sends afterwards can alter it.
- **The spending limit is enforced where a claim starts.** `start_claim` refuses a copy whose round has spent its limit or been stopped. The dispatcher already passes over a claim it can't start, so no new path is needed. An evaluation left with claims unstarted is marked stopped.
- **Before a version's three evaluations, the backend checks the estimate for all of them.** Claims already running can take the spending slightly over the limit, by at most the claims in hand and their grading.
- **An approval is recorded by the service, not the backend.** The service takes its lock first, so an approval while a dispatch runs is refused with nothing saved. Then it records the decision, answers, and resumes the improver.
- **Scores live apart from versions.** The claim agent reads its version from an operation with no scores. `list_version_scores` is separate, and only the dashboard calls it.
- **With `MODEL_NAME` set, every version runs on that model,** at `default` effort and a price of 0. This is applied in one place in the backend, so a student who sets it without reseeding can't spend by accident.
- **Finishing an evaluation is its own operation,** because it grades, and `runs.py` can't reach the handlers' reasons. No transaction is open while the judge works.
- **Two small charts, one above the other,** for accuracy and the grade. They have different scales, and one chart with two axes would invite false comparisons.
- **Added lines are Pelorous and removed lines Bright red,** each with a plus or minus sign, since the brand has no green. The brand also rules out a colored bar on one edge.

## Changes to the API

Every operation has an `operation_id`, a one-line docstring and no optional inputs. "Senior" means a handler who can sign off over the limit.

| Operation | Route | Who |
|---|---|---|
| `get_signed_in_handler` **new** | `GET /api/me` | any handler |
| `sign_off_claim` | Takes no handler: it is the one signed in | senior |
| `request_dispatch`, `request_evaluation` | As today | any handler |
| `get_settings`, `list_models` **new** | `GET /api/settings`, `GET /api/models` | read |
| `change_settings` **new** | `PUT /api/settings` | senior |
| `get_configuration`, `get_version` **new** | `GET /api/configuration`, `GET /api/versions/{version}`: no scores | claim agent, dashboard |
| `list_versions`, `get_version_change` **new** | `GET /api/versions`, `GET /api/versions/{version}/change` | dashboard |
| `list_version_scores` **new** | `GET /api/scores` | dashboard |
| `list_recipes`, `get_recipe_change` **new** | `GET /api/recipes`, `GET /api/recipes/{version}/change` | dashboard |
| `list_rounds` **new** | `GET /api/rounds`: newest first, with the open one's stage and proposal | dashboard |
| `request_round` **new** | `POST /api/agent/rounds` | senior |
| `request_approval`, `request_rejection` **new** | `POST /api/agent/rounds/{round_id}/approval`, `.../rejection`, which takes a reason | senior |
| `stop_round` **new** | `POST /api/rounds/{round_id}/stop` | senior |
| `start_dispatch`, `start_evaluation` | No longer take a model or an effort: the backend uses the current version | service |
| `finish_evaluation` **new** | `POST /api/evaluations/{run_id}/finish`: grades, then finishes. `finish_run` now ends dispatches only | service |
| `start_round`, `decide_proposal`, `stop_rounds` **new** | `POST /api/rounds`, `POST /api/rounds/{round_id}/decision`, `POST /api/rounds/stop` | service |
| `get_round_brief`, `read_results` **new** | `GET /api/rounds/{round_id}/brief`, `.../results` | improver |
| `add_improver_call`, `add_proposal`, `start_round_evaluation`, `settle_round`, `finish_round` **new** | `POST /api/rounds/{round_id}/...` | improver |
| `get_instructions`, `list_handlers` | Removed. Nothing uses them any more | |

The service gains `POST /rounds`, `POST /rounds/{round_id}/approval` and `POST /rounds/{round_id}/rejection`. Its own writes, and the improver's, stay open until Week 3 brings the API key.

## Not in this build

- An API key for the agent, or anything else on AWS. That is Week 3.
- Letting handlers edit the instructions by hand, or go back to an earlier version. The brief asks for neither.
- The short policy wording as something the improver can change, which is the lab's challenge.
- Sending grades to Langfuse.

---

## Phase 1: Handlers sign in

**What it builds.** Sign-in for every page and every action that exists today, so each later page is built signed in.

- `backend/auth.py`, the `email` column, and `can_approve_over_limit` set to `false` for Marcus Oyelaran and Priya Raman in `data/handlers.json`.
- `sign_off_claim`, `request_dispatch` and `request_evaluation` need a handler. The sign-off form loses its list.
- The dashboard's sign-in page, session and header with the handler's name and Sign out. A sign-in that expires goes back to the form, then to the page you were on.
- Marcus and Priya see on a held payout that they can't sign it off, and why.
- The Auth stand-in, and `.env` read only by `npm run dev`.

**Success criteria**

- [x] pytest, with a key pair of the test's own: no token, an expired one, one signed with another key, one for another audience and one from another issuer each give 401. A valid token for an email that isn't a handler's gives 403
- [x] pytest: every handler action is refused without a valid sign-in, checked from a list of the protected operations, so a new one left open fails the test
- [x] pytest: a sign-off by Marcus gives 403 with the reason and records nothing. One by Dana records Dana
- [x] pytest: the operations the agent uses still need no sign-in
- [x] vitest: the form, a wrong password, the header, signing out, no page shown without a session, and what Marcus sees on a held payout
- [x] Playwright: Dana signs in through the form against the stand-in, and signs off a held payout. Marcus is told why he can't. The existing specs pass signed in
- [x] `npm run check` passes with `.env` moved out of the way, and `.env` is put back
- [x] In a browser, from a Playwright script that reads the password from `.env` so it is never typed into a chat: Dana and Marcus sign in and out with real Supabase Auth, on a SQLite backend, with no console errors

## Phase 2: The configuration in versions, and the Settings page

**What it builds.** What the improver will change, and what it can't.

- `versions` and `recipes`, both seeded at version 1, and `configuration.py` with its diffs.
- `ClaimAgent.for_version`, which the service calls for each run. All versions share the claims' locks, so a sign-off and a dispatch still never work one claim at once.
- `settings.py`, the two data files, and the limit saved with each decision.
- The Configuration page, with the scores column empty until Phase 4, and the Settings page with the theme switch.
- The colors move to CSS's `light-dark()`, so each is written once and an attribute on the page chooses. It is set before the first paint, so the page doesn't flash.

**Success criteria**

- [x] pytest: the seed gives version 1 the text of `claim.md`, GPT-6 Luna and `low`, and recipe version 1 the lab's recipe. Reseeding goes back to both
- [x] pytest: a dispatch and an evaluation record the current version. With version 2 current, its claim agents get version 2's instructions, model and effort
- [x] pytest: `get_version` and `get_configuration` hold no scores
- [x] pytest: with `MODEL_NAME` set, that is the only model allowed, at `default` and a price of 0, and every version runs on it. An effort of `none` is sent to Luna as `none`, and `default` sends none
- [x] pytest: the diff between two texts marks added, removed and unchanged lines
- [x] pytest: a new approval limit applies to the next decision. A payout held under the old limit still needs its sign-off after the limit is raised, and one approved under it is still paid after the limit is lowered
- [x] pytest: a settings change by Marcus gives 403. One by Dana records who and when, for the values that changed. Values out of range give 422
- [x] vitest: both pages, the read-only settings with their reason for Marcus, and the theme remembered
- [x] Playwright: Dana changes a tolerance through the confirmation dialog, and switches the theme, which survives a reload
- [x] `npm run check` passes

## Phase 3: The judge

**What it builds.** A grade for each explanation, on the scoreboard and an evaluation's page.

- `judge.py`: the lab's rubric and three questions, with the agent's reason and section named as the brief gives them.
- `finish_evaluation`: read the answers, grade up to 25 at once with no transaction open, then save the grades and finish.
- The average grade and the judge's cost on the scoreboard. The letter, the score and the two checks for each claim.

**Success criteria**

- [x] pytest, on a stub endpoint: the state holds exactly the fields the brief names, each call has the 10-second timeout and no retries, and a 503 is tried once
- [x] pytest: probabilities of 0.40, 0.10, 0.20 and 0.30 for F, C, B and A give the letter F with a score of 1.4, not the C it would round to
- [x] pytest: an undecided claim gets an F with no call to the judge. An ungraded claim is left out of the average. An evaluation with no graded claims has no grade
- [x] pytest: a judge that never answers leaves its claims ungraded, and finishing takes under 20 seconds
- [x] pytest: the judge's cost is recorded apart from the claim agent's. With `MODEL_NAME` set the judge isn't called
- [x] pytest: a stopped evaluation isn't graded, and `finish_run` refuses an evaluation
- [x] Structure checks: the judge is called only in `judge.py`, and the handlers' decisions are still read only in `evaluations.py`
- [x] vitest and Playwright: the average grade, each claim's grade with its checks, and "Not graded"
- [x] If you agree to point 1 above: the lab's four explanations get grades in the lab's order, with the handler's own at B or better and another claim's at F
- [x] `npm run check` passes

## Phase 4: The improver's rounds

**What it builds.** The whole loop, driven through the API, with no page yet.

- In the backend: `rounds.py`, `spending.py`, the rule in `scoring.py`, a version's averages, and the improver's view of its results.
- In the agent: `improver.py`, `improver_api.py`, the service's three new operations, and a lock that names what is running, such as "A dispatch is running".
- The improver's instructions, written as a goal: what it improves, what the claim agent works from, and that a change never names a claim. The recipe follows as data.
- The improver's traces go in one session, "Improvement round 3". Its evaluations' claims are tagged `round-3` as well as `evaluation-7`.

**Success criteria**

- [x] pytest, the rule, worked out by hand with a test for each: kept on accuracy, on the grade, on cost and on time; rolled back for a missed objective, for a measure that got worse, for no improvement beyond the noise and for no grade. Cost and time compare as fractions, accuracy and the grade as differences. A difference of exactly the noise doesn't count
- [x] pytest: a version's scores ignore evaluations started on the Scoreboard, `tiny` ones, stopped ones and other versions' ones
- [x] pytest: a round first runs only the evaluations the current version lacks, and none when it has all three
- [x] pytest: the improver's view has the wrong claims and the five right ones with the lowest grades, with both sides' reasons, the grade and the two checks. No held-out claim id, summary, reason or decision appears anywhere in it
- [x] pytest, through the real service, improver and backend on stub models:
  - a round that keeps its version, and one that rolls it back, each recording everything point 3 of the brief lists
  - a proposal changes nothing until it is approved, and the saved version is the text the handler saw
  - a rejection's reason reaches the improver, which proposes again
  - a proposal outside the models allowed goes back to the improver, and no handler sees it
  - a rejected change never becomes a version, even if the list of models allowed changes while it waits
  - a second change in one round is refused
  - an approval while a dispatch runs is refused, naming the dispatch, with nothing recorded. A dispatch can run while a round waits
  - only one round is open at a time
  - a round in which the improver proposes nothing finishes with no version tried
  - a round waiting for approval is picked up by a new service on the same saver, and one that was working is stopped
  - a round stopped before its verdict leaves the current version, and one stopped after keeps it
  - a round keeps its settings when they change partway
  - the round stops at 30 improver model calls, counted across its stretches
- [x] pytest, spending: the estimate for a model with runs and for one without. An evaluation over what's left is refused and the version rolled back. One cut short shows as stopped, with no claim started after the limit. The round's cost is the sum of the improver, its evaluations and the judge
- [x] pytest: an approval by Marcus gives 403, as do his start, stop and rejection
- [x] pytest: after a stretch with an evaluation in it, the improver's saved thread holds nothing of the dispatcher's
- [x] pytest: the traces' session and tags
- [x] Structure checks: only `improver.py` uses `create_agent` or `improver_api`, apart from the service. `api.py`, `tools.py`, `harness.py` and `dispatcher.py` name no score, grade or handler's decision. The improver's instructions have a goal and no numbered steps
- [x] pytest, OpenRouter's own limit: a 403 or 402 naming the key's limit stops a dispatch, an evaluation and a round with the reason, and counts no failure on a claim. A 402 for the in-flight budget is waited out. A judge refused this way leaves its claims not graded
- [x] `npm run check` passes

## Phase 5: The Improvement page

**What it builds.** Where a senior handler runs the improver, and everyone sees how it is doing.

- The open round: its stage in words and as a row of steps, what it has spent of its limit, and Stop.
- A proposal: the reason, the diff, and the model and effort before and after, with Approve and Reject.
- The rounds so far, the chart, and the recipe's versions. The Configuration page now shows each version's held-out scores.
- What is being typed, such as a reason for a rejection, survives each refresh.

**Success criteria**

- [x] vitest: every stage, including 1, 2 and 3 of 3 for both sets of evaluations; the proposal and its diff; the dialogs before starting, approving and stopping; a rejection that needs a reason; a refusal shown to the handler; the chart's values as text for a screen reader; and the empty state
- [x] vitest: Marcus sees the round, and why he can't act on it
- [x] Playwright: Dana starts a round and the stand-in is asked. The test plays the round and its proposal through the API, and the page shows it without a reload. Dana approves it and the stand-in receives the approval with her handler id
- [x] Playwright: Dana rejects a proposal, and the stand-in receives the reason
- [x] Playwright MCP browser, on SQLite with stub models: a whole round shows each stage as it happens, in light and dark mode, with no console errors
- [x] `npm run check` passes

## Phase 6: The look of the whole dashboard

**What it builds.** One standard for every page, old and new, by point 8 of the brief. Nothing on the existing pages changes how it works.

- The same page header, with a line saying what the page is for, and the same spacing everywhere. Navigation that shows where you are, on a claim's and an evaluation's page too.
- Tables with numbers right-aligned and their units, one style for each kind of button, and a color and a word for every status.
- Loading, empty and error states that say what to do next. Space is held while a page loads, so nothing jumps.

**Success criteria**

- [x] Every page uses `PageHeader` and `PageState`, checked by a vitest test over the routes
- [x] Playwright: no page scrolls sideways at 1280 by 720, and the queue's table doesn't move across three refreshes
- [x] Text and background contrast is at least 4.5 to 1 for body text and badges in both modes, measured in the browser
- [x] The existing end-to-end tests pass with no change to what they do, only to the names of things that were renamed
- [x] Screenshots of every page in both modes, checked against `docs/BRAND.md` and point 8
- [x] `npm run check` passes

## Phase 7: The live runs and the handover

**What it builds.** Nothing new. It runs the brief's acceptance tests on Supabase with the default model, after one `npm run seed`, and then updates the documents.

**Success criteria**

- [x] Signed in as Dana, two rounds run from the Improvement page. The first proposal is rejected with a reason, the next approved, and the rest approved. Each stage shows as it happens
- [x] Afterwards the rounds show the scores before and after, the verdict and the cost, and the Configuration page shows the versions and their diffs
- [x] Langfuse's API finds each round's improver traces in one session, and its evaluations' claims by the round's tag
- [x] A report of how far version 1's two held-out runs differed on each measure, beside the noise and the tolerance. Time per claim matters most here: the tolerance was measured without a database, and our claims took 21 and 31 seconds in two runs at N=25
- [x] A dispatch at N=25 on the current version. As Marcus, a held payout can't be signed off and the settings can't be changed. As Dana, the same payout is signed off and paid
- [x] Grading a whole evaluation takes under 20 seconds, and no claim fails for want of a database connection
- [x] Screenshots of every page in light and dark mode are reviewed once by a fresh subagent, as a senior product designer would, and what it finds is fixed
- [x] The live checks' total cost is reported, and is under $1
- [x] The documents describe the product as it now is: `SPEC.md`, `TECH_STACK.md`, `PROCESS.md`, `CODE_STANDARDS.md` (rules 7 and 13, the parts and the new checks), `STATUS.md` and `data/README.md`
- [x] `npm run check` passes in full with `.env` moved out of the way, and `.env` is put back

**Cost and time.** A claim cost about $0.0010 in our last live runs, and an evaluation of 25 took about 43 seconds. The first round runs six evaluations and the second three, so with the dispatch that is about 250 claims, or $0.25. The improver and the judge add a few cents. The first round should use around $0.15 to $0.20 of its $0.50 limit.
