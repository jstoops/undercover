import {
  cleanup,
  fireEvent,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import { paths, type Round, type Stage } from "./api";
import { marcus, settings, versions } from "./fixtures";
import {
  before,
  finishedRound,
  openRound,
  proposed,
  recipes,
  scores,
} from "./roundFixtures";
import { renderAt, stubApi } from "./testing";
import { POLL_MS } from "./useApi";

const STEPS = [
  "First evaluations",
  "Improver proposes",
  "Change for approval",
  "New version tested",
  "Verdict",
  "Recipe for approval",
  "Finished",
];

let api: Record<string, unknown>;

beforeEach(() => {
  api = {
    "GET /api/rounds": [],
    "GET /api/settings": settings,
    "GET /api/versions": versions,
    "GET /api/scores": scores,
    "GET /api/recipes": recipes,
  };
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

function showRounds(...rounds: Round[]) {
  api["GET /api/rounds"] = rounds;
}

/** What the page last sent to a path. */
function sentTo(fetchMock: ReturnType<typeof stubApi>, path: string) {
  const call = fetchMock.mock.calls.findLast(
    ([asked, init]) => asked === path && init?.method === "POST",
  );
  return JSON.parse(call?.[1]?.body as string) as unknown;
}

describe("a round's stages", () => {
  const cases: [Partial<Round> & { stage: Stage }, string, string][] = [
    [
      { stage: "first_evaluations", evaluation: 1 },
      "First evaluations: 1 of 3",
      STEPS[0],
    ],
    [
      { stage: "first_evaluations", evaluation: 2 },
      "First evaluations: 2 of 3",
      STEPS[0],
    ],
    [
      { stage: "first_evaluations", evaluation: 3 },
      "First evaluations: 3 of 3",
      STEPS[0],
    ],
    [
      { stage: "improving", evaluation: null },
      "The improver is working",
      STEPS[1],
    ],
    [
      { ...proposed, stage: "change_waiting" },
      "A change waits for approval",
      STEPS[2],
    ],
    [
      { stage: "evaluations", evaluation: 1, version: 3 },
      "Evaluations: 1 of 3",
      STEPS[3],
    ],
    [
      { stage: "evaluations", evaluation: 2, version: 3 },
      "Evaluations: 2 of 3",
      STEPS[3],
    ],
    [
      { stage: "evaluations", evaluation: 3, version: 3 },
      "Evaluations: 3 of 3",
      STEPS[3],
    ],
    [
      { stage: "improving", evaluation: null, version: 3, kept: false },
      "The improver is working",
      STEPS[5],
    ],
    [
      { stage: "recipe_waiting", evaluation: null, version: 3, kept: true },
      "A recipe waits for approval",
      STEPS[5],
    ],
  ];

  test.each(cases)("%o reads %s", async (facts, words, step) => {
    showRounds({ ...openRound, ...facts });
    stubApi(api);
    renderAt("/improvement");
    const panel = await screen.findByRole("region", { name: "Round 2" });
    expect(within(panel).getByRole("status").textContent).toBe(words);
    const steps = within(panel).getAllByRole("listitem");
    const current = steps.find((one) => one.hasAttribute("aria-current"));
    expect(current?.textContent).toBe(`${step}, now`);
    expect(panel.textContent).toContain("$0.0210 of $0.50");
  });
});

describe("a proposal", () => {
  test("shows its reason and what it changes", async () => {
    showRounds(proposed);
    stubApi(api);
    renderAt("/improvement");
    const panel = await screen.findByRole("region", {
      name: "A new version waits for approval",
    });
    expect(panel.textContent).toContain("lacks a document");
    expect(panel.textContent).toContain("openai/gpt-6-luna at medium");
    const lines = within(panel).getByRole("list", {
      name: "Changes to the instructions",
    });
    expect(lines.textContent).toContain("Added: Say which document.");
  });

  test("is approved once the handler confirms it", async () => {
    showRounds(proposed);
    api["POST /api/agent/rounds/2/approval"] = {};
    const fetchMock = stubApi(api);
    renderAt("/improvement");
    fireEvent.click(await screen.findByText("Approve the change"));
    const dialog = screen.getByRole("dialog");
    expect(dialog.textContent).toContain("saved as a new version and tested");
    fireEvent.click(within(dialog).getByText("Approve"));
    await waitFor(() => {
      expect(screen.queryByRole("dialog")).toBeNull();
    });
    expect(sentTo(fetchMock, paths.requestApproval(2))).toEqual({
      proposal_id: 5,
    });
  });

  test("is rejected only with a reason, which a refresh doesn't lose", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    showRounds(proposed);
    api["POST /api/agent/rounds/2/rejection"] = {};
    const fetchMock = stubApi(api);
    renderAt("/improvement");
    fireEvent.click(await screen.findByText("Reject the change"));
    const dialog = screen.getByRole("dialog");
    fireEvent.click(within(dialog).getByText("Reject"));
    expect(within(dialog).getByRole("alert").textContent).toContain("reason");
    expect(fetchMock.mock.calls.some(([, init]) => init?.method)).toBe(false);

    const reason = within(dialog).getByLabelText<HTMLTextAreaElement>("Reason");
    fireEvent.change(reason, { target: { value: " Too strict. " } });
    showRounds({ ...proposed, cost: { ...proposed.cost, total: 0.3 } });
    await vi.advanceTimersByTimeAsync(POLL_MS);
    await screen.findByText(/\$0\.3000/);
    expect(reason.value).toBe(" Too strict. ");
    fireEvent.click(within(dialog).getByText("Reject"));
    await waitFor(() => {
      expect(screen.queryByRole("dialog")).toBeNull();
    });
    expect(sentTo(fetchMock, paths.requestRejection(2))).toEqual({
      proposal_id: 5,
      reason: "Too strict.",
    });
  });

  test("for the recipe shows no model, and a refusal is shown", async () => {
    showRounds({
      ...openRound,
      stage: "recipe_waiting",
      evaluation: null,
      waiting: {
        proposal_id: 6,
        kind: "recipe",
        reason: "Referrals go wrong most often.",
        change: {
          compared_with: 1,
          lines: [{ kind: "added", text: "Look at referrals first." }],
        },
      },
    });
    stubApi(api);
    renderAt("/improvement");
    fireEvent.click(await screen.findByText("Approve the recipe"));
    expect(screen.queryByText("Model and effort before")).toBeNull();
    const dialog = screen.getByRole("dialog");
    fireEvent.click(within(dialog).getByText("Approve"));
    const alert = await within(dialog).findByRole("alert");
    expect(alert.textContent).toContain("No route for POST");
    fireEvent.click(within(dialog).getByText("Cancel"));
    expect(screen.queryByRole("dialog")).toBeNull();
  });
});

describe("acting on a round", () => {
  test("starting asks first and says what it can spend", async () => {
    api["POST /api/agent/rounds"] = {};
    const fetchMock = stubApi(api);
    renderAt("/improvement");
    fireEvent.click(
      await screen.findByRole("button", { name: "Start a round" }),
    );
    const dialog = screen.getByRole("dialog");
    expect(dialog.textContent).toContain("up to $0.50");
    fireEvent.click(within(dialog).getByText("Cancel"));
    expect(screen.queryByRole("dialog")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Start a round" }));
    fireEvent.click(screen.getByText("Start the round"));
    await waitFor(() => {
      expect(screen.queryByRole("dialog")).toBeNull();
    });
    expect(sentTo(fetchMock, paths.requestRound)).toEqual({});
  });

  test.each([
    [null, "Version 2 stays the current version"],
    [true, "Version 3 was kept"],
  ])("stopping asks first, when kept is %s", async (kept, words) => {
    showRounds({ ...openRound, kept, version: kept ? 3 : null });
    api["POST /api/rounds/2/stop"] = {};
    const fetchMock = stubApi(api);
    renderAt("/improvement");
    fireEvent.click(await screen.findByText("Stop the round"));
    const dialog = screen.getByRole("dialog");
    expect(dialog.textContent).toContain(words);
    fireEvent.click(within(dialog).getByText("Stop the round"));
    await waitFor(() => {
      expect(screen.queryByRole("dialog")).toBeNull();
    });
    expect(sentTo(fetchMock, paths.stopRound(2))).toEqual({});
  });

  test("Marcus sees a round, and why he can't act on it", async () => {
    showRounds(proposed);
    stubApi(api);
    renderAt("/improvement", marcus);
    const panel = await screen.findByRole("region", { name: "Round 2" });
    expect(panel.textContent).toContain("your role doesn't cover payouts");
    expect(panel.textContent).toContain("lacks a document");
    expect(within(panel).queryByRole("button")).toBeNull();
  });

  test("Marcus is told why he can't start one", async () => {
    stubApi(api);
    renderAt("/improvement", marcus);
    await screen.findByText(/You can't start a round/);
    expect(screen.queryByRole("button", { name: "Start a round" })).toBeNull();
  });
});

describe("the record", () => {
  test("a round shows its verdict, scores, cost and who decided what", async () => {
    showRounds(finishedRound);
    stubApi(api);
    renderAt("/improvement");
    const round = await screen.findByRole("region", { name: "Round 1" });
    for (const words of [
      "Kept Accuracy rose from 72% to 88%",
      "Accuracy72%88%",
      "Average grade, of 31.601.90",
      "What it cost$0.1520",
      "Improver's cost$0.0300",
      "Change to the agent rejected by Dana Whitfield",
      "Quality comes first.",
      "Change to the recipe withdrawn",
    ])
      expect(round.textContent).toContain(words);
    expect(within(round).getByText("2").getAttribute("href")).toBe(
      "/scoreboard/2",
    );
  });

  test("a stopped round says why, and what it left untested", async () => {
    const ended = { ...finishedRound, stage: "stopped" as const, kept: null };
    showRounds(
      { ...ended, round_id: 3, why_stopped: "Stopped by Dana Whitfield" },
      {
        ...ended,
        kept: false,
        why: "Version 2 couldn't be tested in full",
        scores_before: { ...before, grade: null },
        scores_after: null,
      },
      {
        ...ended,
        round_id: 0,
        version: null,
        evaluations: [],
        proposals: [],
        why_stopped: "The agent stopped answering",
      },
    );
    stubApi(api);
    renderAt("/improvement");
    const stopped = await screen.findByRole("region", { name: "Round 3" });
    expect(stopped.textContent).toContain("Stopped by Dana Whitfield");
    const quiet = screen.getByRole("region", { name: "Round 0" });
    expect(quiet.textContent).toContain("The agent stopped answering");
    const untested = screen.getByRole("region", { name: "Round 1" });
    expect(untested.textContent).toContain("Rolled back Version 2 couldn't");
    expect(untested.textContent).toContain("Not gradedNot tested");
    const none = screen.getByRole("region", { name: "Round 0" });
    expect(none.textContent).toContain("No new version was tried.");
    expect(none.textContent).toContain("None needed");
  });

  test("the chart's values are there as text", async () => {
    stubApi(api);
    renderAt("/improvement");
    const table = await screen.findByRole("table", {
      name: "Held-out scores of each version tried",
    });
    const rows = within(table).getAllByRole("row");
    expect(rows.map((row) => row.textContent)).toEqual([
      "VersionStatusAccuracyAverage grade",
      "Version 1Kept72%1.60",
      "Version 2Kept88%1.90",
      "Version 3Not kept64%Not graded",
    ]);
  });

  test("with nothing tried, the page says what will show here", async () => {
    api["GET /api/scores"] = [];
    stubApi(api);
    renderAt("/improvement");
    expect(await screen.findByText("No rounds yet")).toBeDefined();
    expect(
      await screen.findByText(/shows how the current version scores/),
    ).toBeDefined();
  });

  test("a version of the recipe shows what it changed", async () => {
    api["GET /api/recipes/2/change"] = {
      compared_with: 1,
      lines: [{ kind: "added", text: "Look at referrals first." }],
    };
    api["GET /api/rounds"] = [];
    stubApi(api);
    renderAt("/improvement");
    fireEvent.click(await screen.findByText("Recipe version 2"));
    await screen.findByText("Recipe compared with version 1:");
    expect(screen.getByText("Referrals go wrong most often.")).toBeDefined();
  });

  test("a recipe that doesn't exist says so", async () => {
    stubApi(api);
    renderAt("/improvement/recipes/9");
    expect((await screen.findByRole("alert")).textContent).toContain(
      "There is no such recipe",
    );
  });
});
