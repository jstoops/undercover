# Code standards

1. Keep it simple, do not overcomplicate.
2. Comments only when necessary.
3. Be concise: a short README and no emojis.
4. IMPORTANT: avoid overly defensive code. Handle exceptions only when necessary.
5. Use uv: ALWAYS `uv run`, NEVER `python3`.
6. TypeScript: strict mode, never `any`.

## Structure

Code is written to be read and reviewed by a person, as a pull request. These rules hold for every change, however small:

7. **One home for each job.** Each module has one job, which its docstring names. A path, a URL, a constant or a rule is written once, in its home, and everything else uses it from there. If a change would mean editing the same string in two places, move it to its home first.
8. **One way to do each thing.** One way to call the backend, one way to answer 404, one way to change a claim's status. When you find a second way, fold it into the first in the same change.
9. **Organize by job, not by feature.** Split code by what it does, such as calling the API, the tools and the harness, not by which feature uses it, such as one module per agent. A module named `main` or `utils` that collects whatever is shared is a sign the split is wrong.
10. **No module reaches into another's internals.** A module uses another's public functions, never its client, its constants or its helpers. The dispatcher touches the claim agent in one place, `run_claim`, so the agent can move without the dispatcher changing. The dashboard touches Supabase's client only in `auth.ts`.
11. **Use the framework's own way first.** Before writing plumbing, read the docs for the version in `uv.lock` or `package-lock.json`, and use what the framework already has.
12. **No test seams in the product.** No parameter that only tests use, and no `value or default()`. Choose dependencies, such as the model, once at the entry point and pass them in, and tests pass stubs the same way.
13. **The answer key stays with the scoring.** Only `backend/evaluations.py` reads the handlers' decisions, and only `backend/seed.py` loads them. No claim operation returns them, and nothing the claim agent reads tells it that a claim is an evaluation's copy, or holds a score. The improver reads the evaluation set's decisions through a client of its own, `agent/improver_api.py`. Of the held-out set it gets the scores alone.

## The parts

- **The API is called from one module in each part that calls it:** `agent/api.py`, `dashboard/src/api.ts` and `e2e/api.ts`. Nothing else names a path or makes a request. `agent/mcp_calls.py` is the one place that calls an MCP server. The one exception for paths is `agent/improver_api.py`, which names the improver's paths and calls them through `agent/api.py`, so the claim agent has no way to a score.
- **The agent:**
  - `api.py`: every call to the backend.
  - `routes.py`: choosing the route a claim's tools and payment take. `direct.py` and `gateway.py` are the two, and nothing else knows which is used.
  - `mcp_calls.py`: calling a tool on an MCP server.
  - `tools.py`: every tool of the claim agent, each a thin layer over the route.
  - `memory.py`: what the agent remembers of each customer.
  - `state.py`: what the claim agent's graph keeps.
  - `steps.py`: recording what the claim agent does.
  - `screening.py`: the security check, which reads a claim for hidden instructions before the claim agent does.
  - `harness.py`: the model, the claim agent's graph, and building and running it on a claim.
  - `dispatcher.py`: working a run's claims, up to N at once, with no model.
  - `improver.py`: the improver, its tools and its middleware.
  - `improver_api.py`: the improver's calls to the backend.
  - `review.py`: what the model is told when a handler sends its decision back.
  - `entrypoint.py`: the agent's AgentCore app, which reads each payload, checks the caller and answers.
  - `operations.py`: what the app can ask for, each checked against the app's record first.
  - `background.py`: work that goes on after the answer, and telling the app that it still goes.
  - `startup.py`: getting ready on the first request, with the credentials Runtime keeps in AgentCore Identity. Importing the agent opens nothing.
  - `__main__.py`: the command.
- **The claim agent's graph (LangGraph 1.x):**
  - A node does one job, and may run again after a restart. Whatever it changes must be safe to repeat.
  - Edges choose the way from the state alone. The state's facts about a claim come from the backend, never from the model's words.
- **The dispatcher (LangGraph 1.x):**
  - It has no model and saves nothing: each claim saves its own progress, on its own thread.
  - Retries go to the worker's `RetryPolicy`, and its `error_handler` keeps one claim's error from stopping the others.
- **A call that AWS has no room for** (a 429) is not a refusal. Both ways to the app and the context layer on AWS, `api.call` and `Gateway.call`, raise `api.Busy` for it and make the call again through `api.ask_again`, the one place that sets the waits. It never counts as a claim's failure.
- **The improver (LangChain 1.x `create_agent`):**
  - It only ever proposes. Only `record_review` in `backend/rounds.py` makes a version, from the text a handler saw and approved.
  - What it is allowed to do is in the backend and its middleware, never only in its instructions or its recipe.
  - Its tools say what the backend answered. A tool that proposes waits for a handler through `HumanInTheLoopMiddleware`.
- **LangChain 1.x:** use its own errors, retries and `ToolNode` before writing any.
- **The backend:**
  - `main.py` only puts the app together, from the routers of each part: `claims.py`, `starts.py`, `runs.py`, `evaluations.py`, `records.py`, `payout.py`, `work.py`, `configuration.py`, `settings.py`, `rounds.py`, `screening.py`, `agent_api.py` and `auth.py`. `dashboard.py` serves the dashboard's build.
  - Every router says who may call it, with one of the three checks in `auth.py`: `agent_routes` need the agent's key, `handler_routes` a sign-in, and `shared_routes` either. Only `health` is open. `scoring.py` holds the measures and our rule as plain functions, `spending.py` a round's costs, and `judge.py` the only call to the judge.
  - An action a handler takes gets the handler from the token, through `auth.py`, never from the request.
  - A round's stage is worked out from its records each time it is read, never saved.
  - The rules for working a claim live in `claims.py`, and every change to a claim's status goes through `set_status`. Each change locks the claim, checks it and writes in one transaction.
  - The app creates the work and decides whether it may start, in `starts.py`, and the agent only does it. It commits the record before it asks the agent, holds no connection while it waits, and takes the record back if the agent didn't take the work. `agent_service.py` is the only way to the agent.
  - Queries are SQLAlchemy Core on the tables in `tables.py`, never SQL text, so each works on SQLite and Postgres.
- **The context layer:** the seven files are data governance's, so never change their content. A plan, a rule, a definition or a document is read from them and written nowhere else. `files.py` reads them, `documents.py` splits and searches the documents, and `server.py` has the tools. It uses nothing of the backend or the agent, and in the app only `seed.py` reads the folder.
- **The dashboard:** `api.ts` holds the API's types, paths and calls, `labels.ts` holds every word shown for a code the API returns, and `auth.ts` the sign-in. Every page starts with `PageHeader` and shows `PageState` until it has loaded, and an action that changes the agent or a setting asks first through `ConfirmDialog`.

## Agent instructions

- **Give the agent a goal, not a script.** Instructions say what the agent is for, what it has to work with and the rules it must keep, and leave the steps to the agent. No numbered steps: if the work is a fixed sequence, it belongs in code.
- **Point to the source, don't copy it.** When the claims manual or the wording sets out how something is done, the instructions send the agent there rather than restating it.
- **Enforce hard rules in code.** A rule that must never be broken, such as sign-off over $1,000, is enforced by the backend. The instructions say it so the agent understands, not to enforce it.
- **When a live run goes wrong, fix the cause.** Ask whether the agent's goal, tools or context are wrong before adding another rule to its instructions.

## Checked automatically

Some of these rules are checked on every commit. Add a check when a review finds a new kind of problem that a check could catch.

- `agent/tests/test_structure.py`: an HTTP client only in `api.py`, an MCP client only in `mcp_calls.py`, the Gateway's names and signature only in `gateway.py`, the memory only in `memory.py`, the API's paths only there and in `improver_api.py`, tools only in `tools.py` and `improver.py`, the claim agent's graph, the checkpointer and the model only in `harness.py`, the AgentCore app only in `entrypoint.py`, AgentCore Identity only in `startup.py`, the dispatcher using nothing of the harness but `run_claim`, the sign-off limit nowhere in the agent, and the answer key, the scores and the improver's client nowhere the claim agent can reach.
- `backend/tests/test_structure.py`: a claim's status changes in one place, the engine is made only in `db.py`, boto3 is only in `agent_service.py`, which only `starts.py` and `claims.py` call, the handlers' decisions are read only in `evaluations.py`, there is no SQL text, only seeding reads `context/`, and nothing comes from the agent's code.
- `backend/tests/test_dictionary.py`: a claim's statuses and the decision record's fields are the ones the data dictionary names.
- `context/tests/test_context.py`: every answer names its files with their own source, and the context layer uses nothing of the rest of the product. `agent/tests/test_claim_agent.py` holds the agent's lookups to the context layer's own tools.
- `test_instructions_give_a_goal_not_a_script` in `backend/tests/test_workflow.py`: each set of instructions has a goal and no numbered steps.
- `backend/tests/test_auth.py`: every operation but `health` refuses a request with neither the key nor a sign-in, and the key opens nothing that is a handler's.
- `npm run check:server`, `npm run check:context` and `npm run check:runtime`: the backend, the context layer and the agent on Runtime each import with their own packages alone.
- The ESLint rule in `eslint.config.js`: no API path outside `dashboard/src/api.ts` and `e2e/api.ts`.
- `dashboard/src/pages.test.tsx`: every route has a page header that says what it is for, and says what to do when it can't load.
- `e2e/look.spec.ts`: in light and dark mode, no page scrolls sideways and its text can be read, and the queue stays still as it refreshes.
