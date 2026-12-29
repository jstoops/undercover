import { expect, test } from "@playwright/test";
import { decide, startClaim } from "./api";
import { MARCUS, signIn } from "./handlers";

test.use({ storageState: { cookies: [], origins: [] } });

test("a handler who can't sign off a held payout is told why", async ({
  page,
  request,
}) => {
  await startClaim(request, "CLM-1017");
  await decide(request, "CLM-1017", "approve", 1600);
  await page.goto("/claims/CLM-1017");
  await signIn(page, MARCUS, "Marcus Oyelaran");
  // The sign-in lands on the page the handler asked for.
  const decision = page.getByRole("region", { name: "The agent's decision" });
  await expect(decision).toContainText("You can't sign it off");
  await expect(page.getByRole("button", { name: "Sign off" })).toHaveCount(0);

  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page.getByLabel("Password")).toBeVisible();
  await page.reload();
  await expect(page.getByLabel("Password")).toBeVisible();
});

test("a wrong password is refused", async ({ page }) => {
  await page.goto("/");
  await page.getByLabel("Email address").fill(MARCUS);
  await page.getByLabel("Password").fill("not the password");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("alert")).toContainText("don't match");
});
