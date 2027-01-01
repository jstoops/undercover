import {
  act,
  cleanup,
  fireEvent,
  screen,
  within,
} from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { dispatch, queue } from "./fixtures";
import { renderAt, stubApi } from "./testing";
import { POLL_MS } from "./useApi";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

const CURRENT = "GET /api/dispatches/current";

function panel() {
  return within(screen.getByRole("region", { name: "The latest dispatch" }));
}

it("says when the agent hasn't run yet", async () => {
  stubApi({ "GET /api/claims": queue, [CURRENT]: null });
  renderAt("/");
  expect(await screen.findByText(/The agent hasn't run yet\./)).toBeDefined();
});

it("starts a dispatch with the number of claim agents chosen", async () => {
  const fetched = stubApi({
    "GET /api/claims": queue,
    [CURRENT]: null,
    "POST /api/agent/dispatches": { agents: 7 },
  });
  renderAt("/");
  const agents = await screen.findByLabelText<HTMLInputElement>(
    "Claim agents at once",
  );
  expect([agents.value, agents.min, agents.max]).toEqual(["3", "1", "25"]);
  expect(agents.required).toBe(true);
  fireEvent.change(agents, { target: { value: "7" } });
  fireEvent.click(screen.getByRole("button", { name: "Start dispatch" }));
  expect((await screen.findByRole("status")).textContent).toBe(
    "The agent has been asked to start.",
  );
  const [, sent] = fetched.mock.calls.find(([, init]) => init?.method) ?? [];
  expect(sent?.body).toBe('{"agents":7}');
});

it("says why a dispatch can't start", async () => {
  const refusal = "A dispatch is running. Try again once it ends";
  const answer = stubApi({ "GET /api/claims": queue, [CURRENT]: dispatch });
  renderAt("/");
  await screen.findByText("Running");
  answer.mockResolvedValueOnce(
    Response.json({ detail: refusal }, { status: 409 }),
  );
  fireEvent.click(screen.getByRole("button", { name: "Start dispatch" }));
  expect((await screen.findByRole("alert")).textContent).toBe(refusal);
});

it("shows where each claim stands as the agents work", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const routes: Record<string, unknown> = {
    "GET /api/claims": queue,
    [CURRENT]: dispatch,
  };
  stubApi(routes);
  renderAt("/");
  expect(await screen.findByText("Running")).toBeDefined();
  expect(panel().getByText(/up to 3 at once/)).toBeDefined();
  const shown = () =>
    panel()
      .getAllByRole("listitem")
      .map((item) => item.textContent);
  expect(shown()).toEqual([
    "CLM-1001Waiting",
    "CLM-1002In progress",
    "CLM-1003Waiting for sign-off",
  ]);
  expect(panel().getByText("1 of 3")).toBeDefined();
  expect(panel().getByText("$0.0123")).toBeDefined();
  expect(panel().getByText("1 min 35 s")).toBeDefined();
  expect(panel().queryByText("Summary")).toBeNull();
  routes[CURRENT] = {
    ...dispatch,
    status: "finished",
    claims: dispatch.claims.map((claim) => ({
      ...claim,
      status: "decided",
      decision: "refer",
    })),
  };
  await act(() => vi.advanceTimersByTimeAsync(POLL_MS));
  expect(panel().getByText("Finished")).toBeDefined();
  expect(shown()[0]).toBe("CLM-1001Referred");
});

it("shows the summary when the dispatch ends", async () => {
  stubApi({
    "GET /api/claims": queue,
    [CURRENT]: {
      ...dispatch,
      status: "finished",
      summary: {
        approved: 2,
        declined: 1,
        referred: 0,
        waiting_for_sign_off: [{ claim_id: "CLM-1003", payout: 3750 }],
        sent_back: ["CLM-1011"],
        left_for_handler: ["CLM-1008", "CLM-1009"],
        in_progress: ["CLM-1002"],
        waiting: [],
      },
    },
  });
  renderAt("/");
  const summary = within(
    await screen.findByRole("region", { name: "Summary" }),
  );
  expect(
    summary.getByText("2 approved, 1 declined and 0 referred."),
  ).toBeDefined();
  const below = (term: string) =>
    summary.getByText(term).parentElement?.textContent;
  expect(below("Payouts waiting for sign-off")).toContain("CLM-1003 $3,750.00");
  expect(below("Sent back to the agent")).toContain("CLM-1011");
  expect(below("Left for a handler")).toContain("CLM-1008CLM-1009");
  expect(below("Still in progress")).toContain("CLM-1002");
  expect(summary.queryByText("Not started")).toBeNull();
  expect(
    summary.getByRole("link", { name: "CLM-1008" }).getAttribute("href"),
  ).toBe("/claims/CLM-1008");
});

it("shows a dispatch that stopped, and why", async () => {
  const why_stopped = "The agent stopped answering";
  stubApi({
    "GET /api/claims": queue,
    [CURRENT]: { ...dispatch, status: "stopped", why_stopped },
  });
  renderAt("/");
  expect(await screen.findByText("Stopped")).toBeDefined();
  expect(screen.getByText(`Stopped: ${why_stopped}`)).toBeDefined();
});
