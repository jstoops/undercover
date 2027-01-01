# Process

`uv sync` and `npm install` at the repo root install everything, including a git pre-commit hook. `npm run seed` resets the queue on Supabase, and is needed once before the first `npm run dev`. `npm run dev` starts the backend, the context layer, the agent and the dashboard, and needs `.env`. `npm run build` builds the dashboard for deployment (see `docs/TECH_STACK.md`).

`npm run check` runs every check:

- Python: ruff (lint and format), pyright, and pytest with 80% coverage
- The server's packages: the backend imports with the `server` dependency group alone, in an environment of its own, the context layer with the `context` group alone, and the agent on AgentCore Runtime with the `runtime` group alone
- TypeScript: ESLint, Prettier, tsc, and vitest with 80% coverage
- Playwright end-to-end tests

It needs no `.env`, and no network once uv has those three groups' packages in its cache: the tests use SQLite, stub models and stand-ins for the agent, AgentCore Runtime, Supabase Auth, the judge, the Gateway and AgentCore Memory.

The pre-commit hook runs the format, lint, type and unit test checks on every commit.

## Planning

When asked to plan, as in "Please plan the pilot", write the plan to `docs/PLAN.md`, or to a document of its own for a later build, such as `docs/PLAN_DURABLE.md`, and write no code.

- Split the work into phases, usually 5 or 6, each building on the last.
- Show the code's layout: every module the build adds or changes, the one job each does, and which module calls which. Check it against "Structure" and "The parts" in `docs/CODE_STANDARDS.md`, so the reviewer can catch a wrong split before any code exists.
- For each framework the build uses, read its docs for the version installed and say which of its own features the plan uses, such as LangChain's `context_schema` or its middleware, and where the plan needs code of its own.
- Write agent instructions as a goal, as `docs/CODE_STANDARDS.md` describes. A success criterion never asks the instructions to list steps.
- Give each phase detailed success criteria that you can verify yourself: tests that pass, commands and their output, API calls and their responses, and pages you check in the browser with the Playwright MCP server. Write each one as a checkbox.
- Then stop and wait until you are asked to implement the plan.

## Implementing

When asked to implement the plan, as in "Please implement the plan for the pilot", build every phase in order without stopping. For each phase:

1. Build it, with tests.
2. Check every success criterion and fix whatever fails.
3. Review the phase's diff as a reviewer would a pull request, against `docs/CODE_STANDARDS.md` (see "Reviewing" below), and fix what you find.
4. Tick off its criteria in the plan and update `docs/STATUS.md`.
5. Commit. The pre-commit hook runs the checks; if it fails, fix the problem and commit again.

When the last phase is done, review the whole build's diff the same way, run `npm run check` and report the results.

## Reviewing

The checks prove the code works. They don't prove it's well made, and a green run is not a review. Before each commit, read the diff and look for:

- the same path, URL, constant or rule written in more than one place
- a second way of doing something the code already does
- a module that has grown past its one job, or that reaches into another module
- a module organized by feature, or a `main` or `utils` that collects whatever is shared
- plumbing the framework already provides
- a parameter or default that only the tests use
- agent instructions that read as numbered steps

If a phase stretches a module past its job, refactor it in that phase rather than leaving it for later. When a review, yours or the student's, finds a kind of problem that a check could catch, add the check (see "Checked automatically" in `docs/CODE_STANDARDS.md`) and the rule that goes with it.

## Rules

- Add tests with each change. Tests never call a model or AWS; use a stub model, passed in the way the product passes its model.
- Outside a plan, commit each change once you have checked it.
- Run `npm run check` before you hand work over.
- For live runs with the real model, run `npm run seed` once first and keep to the runs the brief or the plan names. For a change to how claims are worked, those are:
  - a dispatch at N=3, killed partway, then, five minutes later, one at N=25 that carries on its claims
  - a sign-off in the browser, which pays the claim at once
  - an evaluation of the evaluation set at N=25, and one of the held-out set's `tiny` claims at N=5
- For a change to how the agent improves, they are a round with a proposal rejected and the next approved, then a second round. A round costs up to its limit in the settings, so check the limit first.
- Never use `git commit --no-verify`.
- Never lower a threshold, turn off a rule or exclude a file to get a green run. If a rule looks wrong, stop and ask.
- Keep `docs/STATUS.md` up to date.
- Never push.
- Never change the seven files in `context/`, which are data governance's. After they change, run `npm run seed`, since the app takes the plans and the documents from them.
- Don't open `data/evals/` unless you're asked to.
- Everything must work on Windows: write `package.json` scripts as `uv run` commands or `.mjs` files.
