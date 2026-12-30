import { cleanup, fireEvent, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { evaluation, heldClaim } from "./fixtures";
import { renderAt, stubApi } from "./testing";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

/** The value under a title on the fourth evaluation's card. */
function fact(title: string) {
  const card = within(screen.getByRole("region", { name: "Evaluation 4" }));
  return card.getByText(title).nextElementSibling?.textContent;
}

function rows() {
  return screen.getAllByRole("row").slice(1);
}

it("lists the evaluations with their measures", async () => {
  const running = {
    ...evaluation,
    run_id: 6,
    status: "running",
    decided_count: 1,
    scores: null,
  };
  const stopped = {
    ...evaluation,
    run_id: 5,
    status: "stopped",
    why_stopped: "Round 3 has spent its limit of $0.50",
    claim_set: "held_out",
    tiny: true,
    model: "openrouter/free",
    effort: "default",
    scores: evaluation.scores && { ...evaluation.scores, grade: null },
  };
  stubApi({ "GET /api/evaluations": [running, stopped, evaluation] });
  renderAt("/scoreboard");
  const first = within(
    await screen.findByRole("region", { name: "Evaluation 6" }),
  );
  expect(first.getByText("Running")).toBeDefined();
  expect(first.getByText(/Decided 1 of 2 claims/)).toBeDefined();
  expect(first.queryByText("Accuracy")).toBeNull();
  const second = within(screen.getByRole("region", { name: "Evaluation 5" }));
  expect(second.getByText("Stopped")).toBeDefined();
  expect(second.getByText(/Round 3 has spent its limit/)).toBeDefined();
  expect(second.getByText("Not graded")).toBeDefined();
  expect(second.getByText("Held-out set, tiny claims")).toBeDefined();
  expect(second.getByText(/Reasoning effort: default/)).toBeDefined();
  const third = within(screen.getByRole("region", { name: "Evaluation 4" }));
  expect(third.getByText("Evaluation set")).toBeDefined();
  expect(third.getByText(/Reasoning effort: low/)).toBeDefined();
  expect(fact("Decision accuracy")).toBe("92%");
  expect(fact("Accuracy")).toBe("84%");
  expect(fact("Cost of mistakes")).toBe("$1,902.01");
  expect(fact("Straight through")).toBe("76%");
  expect(fact("Average grade")).toBe("1.85 of 3");
  expect(fact("Judge's cost")).toBe("$0.0004");
  expect(fact("Model cost per claim")).toBe("$0.0061");
  expect(fact("Time per claim")).toBe("38 s");
  expect(fact("Whole run")).toBe("1 min 10 s");
  expect(
    third.getByRole("link", { name: "Evaluation 4" }).getAttribute("href"),
  ).toBe("/scoreboard/4");
});

it("starts an evaluation on the claims chosen", async () => {
  const fetched = stubApi({
    "GET /api/evaluations": [],
    "POST /api/agent/evaluations": { agents: 5 },
  });
  renderAt("/scoreboard");
  expect(await screen.findByText("No evaluations yet")).toBeDefined();
  const set = (label: string, value: string) => {
    fireEvent.change(screen.getByLabelText(label), { target: { value } });
  };
  set("Claims", "held_out");
  set("How many", "tiny");
  set("Claim agents at once", "5");
  fireEvent.click(screen.getByRole("button", { name: "Start evaluation" }));
  expect(await screen.findByRole("status")).toBeDefined();
  const [, sent] = fetched.mock.calls.find(([, init]) => init?.method) ?? [];
  expect(sent?.body).toBe('{"claim_set":"held_out","tiny":true,"agents":5}');
});

it("says when the scoreboard can't be loaded", async () => {
  stubApi({});
  renderAt("/scoreboard");
  expect((await screen.findByRole("alert")).textContent).toContain(
    "The scoreboard could not be loaded",
  );
});

it("shows each claim beside the handler's decision, and the misses", async () => {
  stubApi({ "GET /api/evaluations/4": evaluation });
  renderAt("/scoreboard/4");
  expect(await screen.findByText("Miss")).toBeDefined();
  const [right, miss] = rows().map((row) => row.textContent);
  expect(right).toContain("Right");
  expect(right).toContain("Copy of CLM-1003");
  expect(right).toContain("Policy wording section 4");
  expect(right).toContain("B1.85 of 3Same grounds: yesSame section: no");
  expect(miss).toContain("Not graded");
  expect(miss).toContain("Declined");
  expect(miss).toContain("The delay was too short.");
  expect(miss).toContain("Approved$420.00");
  expect(miss).toContain("$1,500.00");
  expect(
    screen.getByRole("link", { name: "CLM-100402" }).getAttribute("href"),
  ).toBe("/claims/CLM-100402");
  const filter = screen.getByRole("button", {
    name: "Show only the misses (1)",
  });
  fireEvent.click(filter);
  expect(rows()).toHaveLength(1);
  expect(rows()[0].textContent).toContain("CLM-100402");
  fireEvent.click(filter);
  expect(rows()).toHaveLength(2);
});

it("counts an undecided claim as a miss only once the run ends", async () => {
  const [, claim] = evaluation.claims;
  const undecided = { ...claim, status: "in_progress", decision: null };
  const routes = {
    "GET /api/evaluations/4": {
      ...evaluation,
      status: "running",
      claims: [undecided],
    },
    "GET /api/evaluations/5": {
      ...evaluation,
      status: "stopped",
      claims: [undecided],
    },
  };
  stubApi(routes);
  renderAt("/scoreboard/4");
  expect(await screen.findByText("In progress")).toBeDefined();
  expect(screen.queryByText("Miss")).toBeNull();
  cleanup();
  renderAt("/scoreboard/5");
  expect(await screen.findByText("Miss")).toBeDefined();
});

it("says when an evaluation can't be loaded", async () => {
  stubApi({});
  renderAt("/scoreboard/9");
  expect((await screen.findByRole("alert")).textContent).toContain(
    "This evaluation could not be loaded",
  );
});

it("shows a held copy with no sign-off form", async () => {
  stubApi({
    "GET /api/claims/CLM-100401": {
      ...heldClaim,
      claim_id: "CLM-100401",
      evaluation_id: 4,
    },
    "GET /api/claims/CLM-100401/steps": [],
  });
  renderAt("/claims/CLM-100401");
  expect(await screen.findByText(/a copy made for evaluation 4/)).toBeDefined();
  expect(screen.queryByRole("button", { name: "Sign off and pay" })).toBeNull();
  expect(
    screen
      .getByRole("link", { name: "Back to evaluation 4" })
      .getAttribute("href"),
  ).toBe("/scoreboard/4");
});
