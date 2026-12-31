import { expect, test, type Page } from "@playwright/test";
import { CLAIMS, EVERY_PATH } from "./api";
import { faintText } from "./faint-text";

// How every page looks: it fits a laptop's screen, its text can be read in both
// modes, and nothing moves as it refreshes. These tests change nothing.

const PAGES = [
  "/",
  "/claims/CLM-1002",
  "/scoreboard",
  "/configuration",
  "/configuration/1",
  "/improvement",
  "/improvement/recipes/1",
  "/settings",
  "/nowhere",
];

/** Add a badge of every kind, since the data may not show them all. */
async function addBadges(page: Page) {
  await page.evaluate(() => {
    const kinds = [...document.styleSheets]
      .filter(({ href }) => !href)
      .flatMap((sheet) => [...sheet.cssRules])
      .filter((rule) => rule instanceof CSSStyleRule)
      .filter(({ style }) => style.getPropertyValue("--badge-ink"))
      .flatMap(({ selectorText }) => selectorText.split(","));
    for (const kind of kinds) {
      const badge = document.createElement("span");
      badge.className = `badge ${kind.trim().slice(1)}`;
      badge.style.fontWeight = "400";
      badge.textContent = kind;
      document.querySelector(".content")?.append(badge);
    }
  });
}

for (const colorScheme of ["light", "dark"] as const)
  test(`every page fits a laptop and can be read in ${colorScheme} mode`, async ({
    page,
  }) => {
    await page.emulateMedia({ colorScheme });
    await page.setViewportSize({ width: 1280, height: 720 });
    for (const path of PAGES) {
      await page.goto(path);
      await expect(page.locator(".page-header")).toBeVisible();
      await expect(page.locator("[aria-busy]")).toHaveCount(0);
      const width = await page.evaluate(
        () => document.documentElement.scrollWidth,
      );
      expect(width, path).toBeLessThanOrEqual(1280);
      expect(await page.evaluate(faintText), path).toEqual([]);
    }
    await addBadges(page);
    await expect(page.locator(".content > .badge").nth(20)).toBeVisible();
    expect(await page.evaluate(faintText)).toEqual([]);
  });

test("the queue doesn't move as the page refreshes", async ({ page }) => {
  // The other tests change the queue meanwhile, so each path keeps its first answer.
  const first = new Map<string, string>();
  let refreshes = 0;
  await page.route(EVERY_PATH, async (route) => {
    const url = route.request().url();
    const kept = first.get(url);
    if (url.endsWith(CLAIMS)) refreshes += 1;
    if (kept !== undefined)
      return route.fulfill({ body: kept, contentType: "application/json" });
    const body = await (await route.fetch()).text();
    first.set(url, body);
    return route.fulfill({ body, contentType: "application/json" });
  });
  await page.goto("/");
  const table = page.getByRole("table");
  await expect(table).toBeVisible();
  // The brand's fonts load once, on the first visit.
  await page.evaluate(async () => {
    await document.fonts.ready;
  });
  const before = await table.boundingBox();
  const seen = refreshes;
  await expect(() => {
    expect(refreshes).toBeGreaterThanOrEqual(seen + 3);
  }).toPass({ timeout: 10_000 });
  expect(await table.boundingBox()).toEqual(before);
});

test("a page's introduction is as wide as its panels", async ({ page }) => {
  await page.setViewportSize({ width: 1600, height: 900 });
  await page.goto("/improvement");
  await expect(page.locator(".panel").first()).toBeVisible();
  // Measured together, since a scrollbar may appear as the page loads.
  const [introduction, panel] = await page.evaluate(() =>
    [".lead", ".panel"].map(
      (part) => document.querySelector(part)?.getBoundingClientRect().width,
    ),
  );
  expect(introduction).toBe(panel);
});
