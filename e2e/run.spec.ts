import { expect, test } from "@playwright/test";
import {
  askedOfAgent,
  decide,
  finishRun,
  startClaim,
  startDispatch,
} from "./api";

// This test drives the API the way the agent's service does; it never runs a
// model. It is the only test that starts a dispatch.

test("a handler starts a dispatch and watches it to its summary", async ({
  page,
  request,
}) => {
  await page.goto("/");
  const panel = page.getByRole("region", { name: "The latest dispatch" });
  await expect(panel).toContainText("The agent hasn't run yet.");
  const agents = panel.getByLabel("Claim agents at once");
  await expect(agents).toHaveValue("3");
  await agents.fill("7");
  await panel.getByRole("button", { name: "Start dispatch" }).click();
  await expect(panel.getByRole("status")).toContainText("asked to start");
  expect(await askedOfAgent(request, "start_dispatch")).toEqual([
    { operation: "start_dispatch", agents: 7 },
  ]);

  const runId = await startDispatch(request, 7);
  await expect(panel).toContainText("Running");
  await expect(panel).toContainText("up to 7 at once");
  const claims = panel.getByRole("list", { name: "Claims in this dispatch" });
  const referred = claims.getByRole("listitem").filter({ hasText: "CLM-1015" });
  await expect(referred).toContainText("Waiting");

  await startClaim(request, "CLM-1015");
  await expect(referred).toContainText("In progress");
  await decide(request, "CLM-1015", "refer", 0);
  await expect(referred).toContainText("Referred");
  await startClaim(request, "CLM-1016");
  await decide(request, "CLM-1016", "approve", 2300);

  await finishRun(request, runId);
  await expect(panel).toContainText("Finished");
  const summary = panel.getByRole("region", { name: "Summary" });
  await expect(summary).toContainText("referred.");
  await expect(summary).toContainText("CLM-1016 $2,300.00");
});
