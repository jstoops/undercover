import { expect, type Page } from "@playwright/test";

// The handlers the tests sign in as, and how. The stand-in for Supabase Auth takes
// this password for any of them.

export const PASSWORD = "an e2e password";
export const DANA = "dana.whitfield@undercover.example";
export const MARCUS = "marcus.oyelaran@undercover.example";

/** Where Dana's sign-in is saved for the other tests. */
export const DANA_SIGNED_IN = "e2e/.auth/dana.json";

export async function signIn(page: Page, email: string, name: string) {
  await page.getByLabel("Email address").fill(email);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("banner")).toContainText(name);
}
