import { expect, test, type Page } from "@playwright/test";
import { CLAIMS, EVERY_PATH } from "./api";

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

/** The text on a page whose contrast is below what WCAG AA asks for. */
function faintText() {
  type Color = [number, number, number, number];
  const canvas = document.createElement("canvas").getContext("2d", {
    willReadFrequently: true,
  });
  if (!canvas) throw new Error("no canvas");
  const read = (color: string): Color => {
    canvas.clearRect(0, 0, 1, 1);
    canvas.fillStyle = color;
    canvas.fillRect(0, 0, 1, 1);
    const [r, g, b, a] = canvas.getImageData(0, 0, 1, 1).data;
    return [r, g, b, a / 255];
  };
  const over = (top: Color, under: Color) =>
    top.map((part, i) =>
      i === 3 ? 1 : part * top[3] + under[i] * (1 - top[3]),
    ) as Color;
  const behind = (element: Element | null): Color => {
    if (!element) return [255, 255, 255, 1];
    const color = read(getComputedStyle(element).backgroundColor);
    return color[3] === 1 ? color : over(color, behind(element.parentElement));
  };
  const light = (color: Color) => {
    const [r, g, b] = color.map((part) => {
      const share = part / 255;
      return share <= 0.04045
        ? share / 12.92
        : ((share + 0.055) / 1.055) ** 2.4;
    });
    return 0.2126 * r + 0.7152 * g + 0.0722 * b;
  };
  const faint: string[] = [];
  for (const element of document.querySelectorAll("body *")) {
    const words = [...element.childNodes]
      .filter(({ nodeType }) => nodeType === Node.TEXT_NODE)
      .map(({ textContent }) => textContent?.trim())
      .join("");
    if (!words || element.closest("svg, :disabled, option")) continue;
    const style = getComputedStyle(element);
    const back = behind(element);
    const [dim, bright] = [
      light(over(read(style.color), back)),
      light(back),
    ].sort((a, b) => a - b);
    const size = parseFloat(style.fontSize);
    const large =
      size >= 24 || (size >= 18.66 && Number(style.fontWeight) >= 700);
    const contrast = (bright + 0.05) / (dim + 0.05);
    if (contrast < (large ? 3 : 4.5))
      faint.push(
        `${element.className} "${words.slice(0, 30)}" ${contrast.toFixed(2)}`,
      );
  }
  return faint;
}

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
