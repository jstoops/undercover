import { cleanup, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { renderAt, stubApi } from "./testing";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it("shows both sets of instructions as formatted text, read only", async () => {
  stubApi({
    "GET /api/instructions": {
      queue: "# The queue\n\n## Your goal\n\nUse `work_claim`.",
      claim: "# A claim\n\n- Read it.\n- Decide it.",
    },
  });
  renderAt("/instructions");
  expect(
    screen.getByRole("heading", { name: "The agent's instructions" }),
  ).toBeDefined();
  const queue = within(
    await screen.findByRole("region", { name: "Running the queue" }),
  );
  expect(
    queue.getByRole("heading", { name: "The queue", level: 3 }),
  ).toBeDefined();
  expect(
    queue.getByRole("heading", { name: "Your goal", level: 4 }),
  ).toBeDefined();
  expect(queue.getByText("work_claim").tagName).toBe("CODE");
  const claim = within(screen.getByRole("region", { name: "Working a claim" }));
  expect(
    claim.getAllByRole("listitem").map((item) => item.textContent),
  ).toEqual(["Read it.", "Decide it."]);
  expect(screen.queryByRole("textbox")).toBeNull();
});

it("says when the instructions can't be loaded", async () => {
  stubApi({});
  renderAt("/instructions");
  expect((await screen.findByRole("alert")).textContent).toContain(
    "The instructions could not be loaded",
  );
});
