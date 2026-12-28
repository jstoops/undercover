import { cleanup, fireEvent, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { marcus, models, settings } from "./fixtures";
import { parsed, typed } from "./settingFields";
import { savedTheme } from "./theme";
import { renderAt, stubApi } from "./testing";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  localStorage.clear();
});

const GET = "GET /api/settings";
const PUT = "PUT /api/settings";

function dialog() {
  return within(screen.getByRole("dialog", { name: "Change these settings?" }));
}

it("changes a setting once the handler confirms it", async () => {
  const saved = {
    values: { ...settings.values, accuracy_tolerance: 0.12 },
    changes: [
      {
        name: "accuracy_tolerance",
        before: 0.1,
        value: 0.12,
        changed_by: "Dana Whitfield",
        changed_at: "2026-12-28T10:00:00.000+00:00",
      },
    ],
  };
  const routes: Record<string, unknown> = {
    [GET]: settings,
    "GET /api/models": models,
    [PUT]: saved,
  };
  const fetched = stubApi(routes, (key) => {
    if (key === PUT) routes[GET] = saved;
  });
  renderAt("/settings");
  const field = await screen.findByLabelText<HTMLInputElement>(
    "Tolerance on accuracy",
  );
  expect(field.value).toBe("10");
  const save = screen.getByRole("button", { name: "Save changes" });
  expect(save.hasAttribute("disabled")).toBe(true);
  fireEvent.change(field, { target: { value: "12" } });
  expect(screen.getByRole("status").textContent).toBe("1 not saved yet");
  fireEvent.click(save);
  expect(dialog().getByRole("listitem").textContent).toBe(
    "Tolerance on accuracy: 10% to 12%",
  );
  expect(fetched.mock.calls.some(([, init]) => init?.method === "PUT")).toBe(
    false,
  );
  fireEvent.click(dialog().getByRole("button", { name: "Save changes" }));
  const history = within(
    await screen.findByRole("region", { name: "Changes to the settings" }),
  );
  expect(await history.findByText("Dana Whitfield")).toBeDefined();
  expect(screen.queryByRole("dialog")).toBeNull();
  const [, sent] =
    fetched.mock.calls.find(([, init]) => init?.method === "PUT") ?? [];
  expect(JSON.parse(sent?.body as string)).toEqual(saved.values);
});

it("keeps what was typed when the backend refuses, and can discard it", async () => {
  stubApi({ [GET]: settings });
  renderAt("/settings");
  const field =
    await screen.findByLabelText<HTMLInputElement>("Approval limit");
  fireEvent.change(field, { target: { value: "1500" } });
  fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
  fireEvent.click(dialog().getByRole("button", { name: "Save changes" }));
  expect((await dialog().findByRole("alert")).textContent).toContain(
    "No route for PUT",
  );
  fireEvent.click(dialog().getByRole("button", { name: "Cancel" }));
  expect(field.value).toBe("1500");
  fireEvent.click(screen.getByRole("button", { name: "Discard" }));
  expect(field.value).toBe("1000");
});

it("shows the settings to a handler who can't change them, and says why", async () => {
  stubApi({ [GET]: settings, "GET /api/models": models });
  renderAt("/settings", marcus);
  expect(await screen.findByText(/not change them, because/)).toBeDefined();
  expect(screen.getByText("$1,000.00")).toBeDefined();
  expect(screen.getByText("100%")).toBeDefined();
  expect(screen.queryByRole("spinbutton")).toBeNull();
  expect(screen.queryByRole("button", { name: "Save changes" })).toBeNull();
  const table = within(screen.getByRole("region", { name: "Models allowed" }));
  expect(table.getAllByRole("row")[1].textContent).toBe(
    "openai/gpt-6-lunanone, low, medium$0.10$0.50",
  );
});

it("remembers the appearance chosen in this browser", async () => {
  stubApi({ [GET]: settings });
  renderAt("/settings");
  const dark = await screen.findByLabelText<HTMLInputElement>("Dark");
  expect(
    screen.getByLabelText<HTMLInputElement>("Same as the computer").checked,
  ).toBe(true);
  fireEvent.click(dark);
  expect(document.documentElement.dataset.theme).toBe("dark");
  expect(savedTheme()).toBe("dark");
  cleanup();
  renderAt("/settings");
  expect(screen.getByLabelText<HTMLInputElement>("Dark").checked).toBe(true);
});

it("can try again when the settings can't be loaded", async () => {
  const routes: Record<string, unknown> = {};
  stubApi(routes);
  renderAt("/settings");
  expect((await screen.findByRole("alert")).textContent).toContain(
    "The settings could not be loaded",
  );
  routes[GET] = settings;
  fireEvent.click(screen.getByRole("button", { name: "Try again" }));
  expect(await screen.findByLabelText("Approval limit")).toBeDefined();
});

it("shows shares as percentages without stray digits", () => {
  expect(typed("accuracy_noise", 0.07)).toBe("7");
  expect(parsed("accuracy_noise", "7")).toBeCloseTo(0.07, 9);
  expect(parsed("approval_limit", "1250.5")).toBe(1250.5);
});
