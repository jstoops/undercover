import { cleanup, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { renderAt, stubApi } from "./testing";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it("has links to each part, and marks where you are", () => {
  stubApi({});
  renderAt("/configuration");
  const nav = screen.getByRole("navigation", { name: "Main" });
  expect(nav.textContent).toBe(
    "QueueScoreboardConfigurationImprovementSettings",
  );
  expect(screen.getByRole("link", { name: "Configuration" }).className).toBe(
    "active",
  );
});

it("says when there is no page", () => {
  stubApi({});
  renderAt("/nowhere");
  expect(screen.getByText("There is no page here.")).toBeDefined();
});

it("shows a claim's id on its page", () => {
  stubApi({});
  renderAt("/claims/CLM-1001");
  expect(screen.getByRole("heading", { name: "CLM-1001" })).toBeDefined();
});
