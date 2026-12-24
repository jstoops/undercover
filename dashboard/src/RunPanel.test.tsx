import { act, cleanup, screen, within } from "@testing-library/react";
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
  expect(await screen.findByText("The agent hasn't run yet.")).toBeDefined();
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
    "WaitingCLM-1001",
    "In progressCLM-1002",
    "Waiting for sign-offCLM-1003",
  ]);
  routes[CURRENT] = {
    ...dispatch,
    status: "finished",
    claims: dispatch.claims.map((claim) => ({ ...claim, status: "decided" })),
  };
  await act(() => vi.advanceTimersByTimeAsync(POLL_MS));
  expect(panel().getByText("Finished")).toBeDefined();
  expect(shown()[0]).toBe("DecidedCLM-1001");
});

it("shows a dispatch that stopped", async () => {
  stubApi({
    "GET /api/claims": queue,
    [CURRENT]: { ...dispatch, status: "stopped" },
  });
  renderAt("/");
  expect(await screen.findByText("Stopped")).toBeDefined();
});
