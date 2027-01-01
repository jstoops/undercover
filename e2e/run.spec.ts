import { expect, test } from "@playwright/test";
import {
  askedOfAgent,
  currentDispatch,
  decide,
  finishRun,
  startClaim,
} from "./api";

// This test drives the API the way the agent does; it never runs a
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
  const runId = await currentDispatch(request);
  expect(await askedOfAgent(request, "work_run")).toContainEqual({
    operation: "work_run",
    run_id: runId,
  });
  await expect(panel).toContainText("Running");
  await expect(panel).toContainText("up to 7 at once");
  await panel.getByRole("button", { name: "Start dispatch" }).click();
  await expect(panel.getByRole("alert")).toContainText(
    `Dispatch ${String(runId)} is running. Try again once it ends`,
  );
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
