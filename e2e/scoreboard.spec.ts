import { expect, test } from "@playwright/test";
import {
  askedOfAgent,
  decide,
  finishEvaluation,
  startClaim,
  startEvaluation,
} from "./api";

// This test drives the API the way the agent's service does; it never runs a
// model. It is the only test that starts an evaluation.

test("a handler starts an evaluation and sees how the agent scored", async ({
  page,
  request,
}) => {
  await page.goto("/");
  await page.getByRole("link", { name: "Scoreboard" }).click();
  await expect(page.getByText("No evaluations yet")).toBeVisible();
  await page.getByLabel("Claims").selectOption({ label: "Held-out set" });
  await page
    .getByLabel("How many")
    .selectOption({ label: "The 5 tiny claims" });
  await page.getByLabel("Claim agents at once").fill("5");
  await page.getByRole("button", { name: "Start evaluation" }).click();
  await expect(page.getByRole("status")).toContainText("asked to start");
  expect(await askedOfAgent(request, "start_evaluation")).toEqual([
    {
      operation: "start_evaluation",
      agents: 5,
      claim_set: "held_out",
      tiny: true,
    },
  ]);

  const { runId, claims } = await startEvaluation(request, "held_out");
  const card = page.getByRole("region", {
    name: `Evaluation ${String(runId)}`,
  });
  await expect(card).toContainText("Running");
  const [missed] = claims.filter(
    (claim) => claim.handler_decision === "approve",
  );
  await startClaim(request, missed.claim_id);
  await decide(request, missed.claim_id, "decline", 0);
  for (const claim of claims.filter((other) => other !== missed)) {
    await startClaim(request, claim.claim_id);
    await decide(
      request,
      claim.claim_id,
      claim.handler_decision,
      claim.handler_payout,
    );
  }
  await finishEvaluation(request, runId);
  await expect(card).toContainText("Finished");
  await expect(card).toContainText("Accuracy80%");
  await expect(card).toContainText("Average grade1.90 of 3");
  await expect(card).toContainText("Cost of mistakes$1,500.00");

  await card.getByRole("link").click();
  await expect(page.getByRole("row")).toHaveCount(6);
  await page.getByRole("button", { name: "Show only the misses (1)" }).click();
  const miss = page.getByRole("row").nth(1);
  await expect(miss).toContainText("Miss");
  await expect(miss).toContainText("Declined");
  await expect(miss).toContainText("B1.90 of 3Same grounds: yes");
  await expect(miss).toContainText(missed.claim_id);

  await page.getByRole("link", { name: "Queue" }).click();
  await expect(page.getByRole("table").getByRole("row")).toHaveCount(27);
});
