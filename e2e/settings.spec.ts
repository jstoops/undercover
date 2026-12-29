import { expect, test } from "@playwright/test";

// The only test that changes a setting. It changes none that another test reads.

test("a senior handler changes a setting through the dialog", async ({
  page,
}) => {
  await page.goto("/");
  await page.getByRole("link", { name: "Settings" }).click();
  await page.getByLabel("Tolerance on accuracy").fill("12");
  await page.getByRole("button", { name: "Save changes" }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toContainText("Tolerance on accuracy: 10% to 12%");
  await dialog.getByRole("button", { name: "Save changes" }).click();
  await expect(dialog).toBeHidden();
  const history = page.getByRole("region", { name: "Changes to the settings" });
  await expect(history).toContainText("Dana Whitfield");
  await page.reload();
  await expect(page.getByLabel("Tolerance on accuracy")).toHaveValue("12");
});

test("the appearance is remembered", async ({ page }) => {
  await page.goto("/settings");
  const background = () =>
    page.evaluate(() => getComputedStyle(document.body).backgroundColor);
  await page.getByLabel("Light").check();
  expect(await background()).toBe("rgb(248, 249, 250)");
  await page.getByLabel("Dark").check();
  expect(await background()).toBe("rgb(52, 58, 64)");
  await page.reload();
  await expect(page.getByLabel("Dark")).toBeChecked();
  expect(await background()).toBe("rgb(52, 58, 64)");
});

test("the configuration page shows the claim agent's instructions", async ({
  page,
}) => {
  await page.goto("/configuration");
  const current = page.getByRole("region", { name: "Version 1", exact: true });
  await expect(
    current.getByRole("heading", {
      name: "The UnderCover Agent: working a claim",
    }),
  ).toBeVisible();
  await expect(current).not.toContainText("#");
  await expect(current).toContainText("openai/gpt-6-luna at none");
  await expect(page.getByRole("textbox")).toHaveCount(0);
  await page.getByRole("link", { name: "Version 1" }).click();
  await expect(page.getByText("This is the first version")).toBeVisible();
});
