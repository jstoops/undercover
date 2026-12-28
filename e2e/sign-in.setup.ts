import { expect, test as setup } from "@playwright/test";
import { DANA, DANA_SIGNED_IN, signIn } from "./handlers";

setup("Dana signs in through the form", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible();
  await expect(page.getByRole("navigation")).toHaveCount(0);
  await signIn(page, DANA, "Dana Whitfield");
  await expect(
    page.getByRole("heading", { name: "Claims queue" }),
  ).toBeVisible();
  await page.context().storageState({ path: DANA_SIGNED_IN });
});
