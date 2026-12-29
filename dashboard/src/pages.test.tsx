import { cleanup, screen } from "@testing-library/react";
import { createRoutesFromElements } from "react-router";
import { afterEach, expect, it, vi } from "vitest";
import { AppRoutes } from "./App";
import { renderAt, stubApi } from "./testing";

// Every page meets one standard. The paths come from the routes themselves, so a
// new page is held to it too.
const [layout] = createRoutesFromElements(
  (AppRoutes().props as { children: React.ReactNode }).children,
);
const pages = (layout.children ?? []).map(({ path = "" }) =>
  `/${path}`.replace(/:\w+/, "1").replace("*", "nowhere"),
);
const loading = pages.filter((path) => path !== "/nowhere");

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it.each(pages)("%s says what the page is for", (path) => {
  stubApi({});
  renderAt(path);
  const title = screen.getByRole("heading", { level: 1 });
  const header = title.closest(".page-header");
  expect(header?.querySelector(".lead")?.textContent).toMatch(/\.$/);
});

it.each(loading)("%s says it is loading, then what to do", async (path) => {
  stubApi({});
  renderAt(path);
  expect(screen.getByText("Loading…")).toBeDefined();
  const alert = await screen.findByRole("alert");
  expect(alert.textContent).toContain("could not be loaded");
  expect(alert.parentElement?.className).toContain("page-state");
  expect(alert.nextElementSibling).not.toBeNull();
});

it.each([
  ["/claims/CLM-1001", "Queue"],
  ["/claims/CLM-100401", "Scoreboard"],
  ["/scoreboard/4", "Scoreboard"],
  ["/configuration/2", "Configuration"],
  ["/improvement/recipes/2", "Improvement"],
  ["/settings", "Settings"],
])("%s is marked in the menu as %s", (path, label) => {
  stubApi({});
  renderAt(path);
  const menu = screen.getByRole("navigation", { name: "Main" });
  const here = menu.querySelectorAll("[aria-current]");
  expect([...here].map((link) => link.textContent)).toEqual([label]);
});
