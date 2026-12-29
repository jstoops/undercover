import { cleanup, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { change, versions } from "./fixtures";
import { scores } from "./roundFixtures";
import { renderAt, stubApi } from "./testing";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it("shows the current version and every version, read only", async () => {
  stubApi({ "GET /api/versions": versions, "GET /api/scores": scores });
  renderAt("/configuration");
  const current = within(
    await screen.findByRole("region", { name: "Version 2" }),
  );
  expect(current.getByText("openai/gpt-6-luna at medium")).toBeDefined();
  expect(
    current.getByRole("heading", { name: "A claim", level: 3 }),
  ).toBeDefined();
  expect(
    current.getByRole("heading", { name: "Your goal", level: 4 }),
  ).toBeDefined();
  expect(current.getByText("get_claim").tagName).toBe("CODE");
  const rows = screen.getAllByRole("row").slice(1);
  expect(rows.map((row) => row.textContent)).toEqual([
    expect.stringMatching(/^Version 3Rolled back.*64%Not graded$/),
    expect.stringMatching(
      /^Version 2Current.*approved by Dana Whitfield.*88%1\.90$/,
    ),
    expect.stringMatching(/^Version 1Earlier version/),
  ]);
  expect(screen.queryByRole("textbox")).toBeNull();
});

it("shows what a version changed, and the model before and after", async () => {
  stubApi({
    "GET /api/versions": versions,
    "GET /api/versions/2/change": change,
  });
  renderAt("/configuration/2");
  const changed = within(
    await screen.findByRole("region", { name: "What it changed" }),
  );
  expect(await changed.findByText("openai/gpt-6-luna at medium")).toBeDefined();
  expect(changed.getByText("2 added")).toBeDefined();
  expect(changed.getByText("1 removed")).toBeDefined();
  expect(changed.getByText(/compared with version 1/)).toBeDefined();
  const lines = changed.getAllByRole("listitem");
  expect(lines.map((line) => line.textContent.trim())).toEqual([
    "Decide the claim.",
    "−Removed: Approve it if you can.",
    "+Added: Refer it when a document is missing.",
    "+Added: Say which document.",
  ]);
  expect(screen.getByText("Current")).toBeDefined();
  expect(screen.getByText("Refer when a document is missing.")).toBeDefined();
});

it("says that the first version changed nothing", async () => {
  stubApi({
    "GET /api/versions": versions,
    "GET /api/versions/1/change": null,
  });
  renderAt("/configuration/1");
  expect(await screen.findByText(/This is the first version/)).toBeDefined();
  expect(screen.getByText("Not needed")).toBeDefined();
});

it("says when there is no such version, or nothing can be loaded", async () => {
  stubApi({ "GET /api/versions": versions });
  renderAt("/configuration/9");
  expect((await screen.findByRole("alert")).textContent).toContain(
    "There is no such version",
  );
  cleanup();
  stubApi({});
  renderAt("/configuration");
  expect((await screen.findByRole("alert")).textContent).toContain(
    "The configuration could not be loaded",
  );
});

it("folds away a long run of unchanged lines, and keeps the text", async () => {
  const same = (text: string) => ({ kind: "same" as const, text });
  const long = ["1", "2", "3", "4", "5"].map((n) => same(`Line ${n}`));
  stubApi({
    "GET /api/versions": versions,
    "GET /api/versions/2/change": {
      ...change,
      lines: [{ kind: "added", text: "New" }, ...long],
    },
  });
  renderAt("/configuration/2");
  const fold = (await screen.findByText("3 unchanged lines")).parentElement;
  expect(fold?.textContent).toContain("Line 3 Line 4 Line 5");
  expect(screen.getByText("Line 2").closest("details")).toBeNull();
});
