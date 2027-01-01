import { expect, test, type Locator } from "@playwright/test";
import {
  SCORES,
  answerProposal,
  askedOfAgent,
  propose,
  startRound,
} from "./api";

// This test drives the API the way the agent's service does; it never runs a
// model. It is the only test that starts a round, and it leaves none open.

/** How far a dialog's middle is from the middle of the window, in pixels. */
function offCenter(dialog: Locator): Promise<number> {
  return dialog.evaluate((shown) => {
    const { top, bottom, left, right } = shown.getBoundingClientRect();
    const { clientWidth, clientHeight } = document.documentElement;
    const across = Math.abs(left + right - clientWidth);
    return Math.max(across, Math.abs(top + bottom - clientHeight)) / 2;
  });
}

/** Where an element ends, in pixels from the top of the window. */
function bottomOf(element: Locator): Promise<number> {
  return element.evaluate((shown) => shown.getBoundingClientRect().bottom);
}

test("a senior handler runs a round, and answers what it proposes", async ({
  page,
  request,
}) => {
  await page.goto("/");
  await page.getByRole("link", { name: "Improvement" }).click();
  await expect(page.getByText("No rounds yet")).toBeVisible();
  await page.getByRole("button", { name: "Start a round" }).click();
  const dialog = page.getByRole("dialog");
  expect.soft(await offCenter(dialog)).toBeLessThan(2);
  await dialog.getByRole("button", { name: "Start the round" }).click();
  await expect(dialog).toBeHidden();
  expect(await askedOfAgent(request, "start_round")).toEqual([
    { operation: "start_round", handler_id: "HND-01" },
  ]);

  const roundId = await startRound(request);
  const round = page.getByRole("region", { name: `Round ${String(roundId)}` });
  await expect(round.getByRole("status")).toHaveText(
    "First evaluations: 1 of 3",
  );

  const first = await propose(request, roundId, "Be brief.");
  await expect(round.getByRole("status")).toHaveText(
    "A change waits for approval",
  );
  await expect(round).toContainText("Added: Be brief.");
  await round.getByRole("button", { name: "Reject the change" }).click();
  expect.soft(await offCenter(dialog)).toBeLessThan(2);
  await dialog.getByLabel("Reason").fill("Handlers need the full reason.");
  await dialog.getByRole("button", { name: "Reject" }).click();
  await expect(dialog).toBeHidden();
  const reason = "Handlers need the full reason.";
  const rejection = { proposal_id: first, handler_id: "HND-01", reason };
  expect(await askedOfAgent(request, "reject")).toEqual([
    { operation: "reject", round_id: roundId, ...rejection },
  ]);
  await answerProposal(request, roundId, {
    proposal_id: first,
    approved: false,
    reason,
  });

  const second = await propose(request, roundId, "Name the missing document.");
  await expect(round).toContainText("Added: Name the missing document.");
  await round.getByRole("button", { name: "Approve the change" }).click();
  expect.soft(await offCenter(dialog)).toBeLessThan(2);
  await dialog.getByRole("button", { name: "Approve" }).click();
  await expect(dialog).toBeHidden();
  expect(await askedOfAgent(request, "approve")).toEqual([
    {
      operation: "approve",
      round_id: roundId,
      proposal_id: second,
      handler_id: "HND-01",
    },
  ]);
  await answerProposal(request, roundId, {
    proposal_id: second,
    approved: true,
    reason: null,
  });
  await expect(round.getByRole("link", { name: "Version 2" })).toBeVisible();

  await round.getByRole("button", { name: "Stop the round" }).click();
  expect.soft(await offCenter(dialog)).toBeLessThan(2);
  await dialog.getByRole("button", { name: "Stop the round" }).click();
  await expect(round).toContainText("Stopped by Dana Whitfield");
  await expect(round).toContainText(
    "Change to the agent rejected by Dana Whitfield",
  );
  await expect(
    page.getByRole("button", { name: "Start a round" }),
  ).toBeVisible();
});

test("the chart's words stay inside its panel", async ({ page }) => {
  const held_out = { accuracy: 0.8, grade: 1.6 };
  await page.route(SCORES, (route) =>
    route.fulfill({ json: [{ version: 1, held_out }] }),
  );
  await page.goto("/improvement");
  const panel = page.getByRole("region", { name: "Each version tried" });
  const words = panel.getByText("Held-out scores of each version tried");
  await expect(words).toBeVisible();
  expect(await bottomOf(words)).toBeLessThan(await bottomOf(panel));
});
