import { cleanup, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { renderAt, stubApi } from "./testing";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it("shows the instructions as formatted text, read only", async () => {
  stubApi({
    "GET /api/instructions": {
      claim:
        "# A claim\n\n## Your goal\n\nUse `get_claim`.\n\n- Read it.\n- Decide it.",
    },
  });
  renderAt("/instructions");
  expect(
    screen.getByRole("heading", { name: "The agent's instructions" }),
  ).toBeDefined();
  const claim = within(
    await screen.findByRole("region", { name: "Working a claim" }),
  );
  expect(
    claim.getByRole("heading", { name: "A claim", level: 3 }),
  ).toBeDefined();
  expect(
    claim.getByRole("heading", { name: "Your goal", level: 4 }),
  ).toBeDefined();
  expect(claim.getByText("get_claim").tagName).toBe("CODE");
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
