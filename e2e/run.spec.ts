import { expect, test } from "@playwright/test";
import { decide, finishRun, startClaim, startDispatch } from "./api";

// This test drives the API the way the dispatcher does; it never runs a model.
// It is the only test that starts a dispatch.

test("the queue page shows a dispatch's claims as they are worked", async ({
  page,
  request,
}) => {
  await page.goto("/");
  const panel = page.getByRole("region", { name: "The latest dispatch" });
  await expect(panel).toBeVisible();

  const runId = await startDispatch(request, 2);
  await expect(panel).toContainText("Running");
  await expect(panel).toContainText("up to 2 at once");
  const referred = panel.getByRole("listitem").filter({ hasText: "CLM-1015" });
  await expect(referred).toContainText("Waiting");

  await startClaim(request, "CLM-1015");
  await expect(referred).toContainText("In progress");
  await decide(request, "CLM-1015", "refer", 0);
  await expect(referred).toContainText("Decided");
  await expect(page.getByRole("row", { name: /CLM-1015/ })).toContainText(
    "Referred",
  );

  await finishRun(request, runId);
  await expect(panel).toContainText("Finished");
});
