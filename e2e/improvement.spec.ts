import { expect, test, type Locator } from "@playwright/test";
import { answerProposal, askedOfAgent, propose, startRound } from "./api";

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
  expect(await askedOfAgent(request, "/rounds")).toEqual([
    { handler_id: "HND-01" },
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
  const path = `/rounds/${String(roundId)}`;
  const reason = "Handlers need the full reason.";
  const rejection = { proposal_id: first, handler_id: "HND-01", reason };
  expect(await askedOfAgent(request, `${path}/rejection`)).toEqual([rejection]);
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
  expect(await askedOfAgent(request, `${path}/approval`)).toEqual([
    { proposal_id: second, handler_id: "HND-01" },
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
