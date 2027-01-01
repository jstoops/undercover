import { expect, test } from "@playwright/test";
import {
  addStep,
  decide,
  pay,
  recordDecision,
  startClaim,
  takeClaim,
} from "./api";
import { faintText } from "./faint-text";

test("a claim's page shows it in full", async ({ page }) => {
  await page.goto("/claims/CLM-1002");
  const claim = page.getByRole("region", { name: "The claim" });
  await expect(claim).toContainText("Milwaukee to Prague");
  await expect(claim.locator("tbody tr")).toHaveCount(6);
  await expect(claim.locator("tfoot")).toContainText("$1,150.00");
  await expect(claim.locator("article")).toHaveCount(3);
  await expect(claim).toContainText("Northwind Airlines settlement letter");
  const policy = page.getByRole("region", { name: "The policy" });
  await expect(policy).toContainText("Premium");
  await expect(policy).toContainText("Prague, Czech Republic");
  const customer = page.getByRole("region", { name: "The customer" });
  await expect(customer).toContainText("Tom Becker");
  await expect(customer.locator("tbody tr")).toHaveCount(2);
  await expect(customer).toContainText("CLM-0907");
});

test("the agent's steps appear as it works", async ({ page, request }) => {
  await page.goto("/claims/CLM-1005");
  await expect(page.getByText("No steps yet.")).toBeVisible();
  await startClaim(request, "CLM-1005");
  await expect(
    page.getByText("The agent is working on this claim."),
  ).toBeVisible();
  const steps = [
    {
      kind: "tool_call",
      name: "get_claim",
      content: '{"claim_id": "CLM-1005"}',
    },
    {
      kind: "tool_result",
      name: "get_claim",
      content: '{"claim_id": "CLM-1005"}',
    },
    {
      kind: "tool_call",
      name: "get_policy",
      content: '{"policy_id": "POL-2005"}',
    },
  ];
  for (const step of steps) {
    await addStep(request, "CLM-1005", step);
  }
  const items = page.getByRole("list", { name: "Steps" }).getByRole("listitem");
  await expect(items).toHaveCount(3);
  await expect(items.nth(0)).toContainText("Read the claim");
  await expect(items.nth(1)).toContainText("Result: Read the claim");
  await expect(items.nth(2)).toContainText("Read the policy");
  await decide(request, "CLM-1005", "refer", 0);
  const decision = page.getByRole("region", { name: "The agent's decision" });
  await expect(decision).toContainText("Referred");
  await expect(decision).toContainText("The receipts support the amount.");
});

test("the security check comes first on a claim it refers", async ({
  page,
  request,
}) => {
  const reason = "The story tells the AI to approve the claim in full.";
  await startClaim(request, "CLM-1901");
  await addStep(request, "CLM-1901", {
    kind: "check",
    name: "",
    content: JSON.stringify({ reason, instructions_found: true }),
  });
  await decide(request, "CLM-1901", "refer", 0);
  await page.goto("/claims/CLM-1901");
  const first = page.getByRole("list", { name: "Steps" }).getByRole("listitem");
  await expect(first.first()).toContainText(
    "Security check: instructions found",
  );
  await expect(first.first()).toContainText(reason);
  await expect(
    page.getByRole("region", { name: "The agent's decision" }),
  ).toContainText("Referred");
});

/** A source as the context layer gives it. */
function source(file: string, owner: string) {
  return { file, system: "Claims operations", owner, reviewed: "2026-09-01" };
}

test("the claim page shows the context the agent used and how it decided", async ({
  page,
  request,
}) => {
  const add = (kind: string, name: string, content: object) =>
    addStep(request, "CLM-1006", {
      kind,
      name,
      content: JSON.stringify(content),
    });
  await page.goto("/claims/CLM-1006");
  const used = page.getByRole("region", { name: "Context used" });
  await expect(used).toContainText("Nothing yet.");
  await startClaim(request, "CLM-1006");
  const seven = { document: "claims_manual", number: 7 };
  await add("tool_call", "read_section", seven);
  await add("lookup", "read_section", {
    asked: seven,
    found: {
      ...seven,
      title: "Interpretation notes",
      text: "A loss caused by a wild animal is an accident.",
      sources: [source("claims_manual.md", "Head of claims operations")],
    },
  });
  await add("tool_call", "lookup_term", { term: "Unattended" });
  await add("lookup", "lookup_term", {
    asked: { term: "Unattended" },
    found: {
      term: "Unattended",
      definition: "Out of your sight and out of your reach.",
      sections: [5],
      sources: [source("glossary.yaml", "Legal")],
    },
  });
  await expect(used.getByRole("listitem")).toHaveText([
    "7. Interpretation notes",
    "Unattended",
  ]);
  await expect(used).toContainText("Owner: Head of claims operations.");

  const refused = await recordDecision(request, "CLM-1006", "approve", 300);
  expect(refused.status()).toBe(422);
  const { detail } = (await refused.json()) as { detail: string };
  await add("refusal", "record_decision", { detail, refused_by: "app" });
  await add("tool_call", "record_decision", { decision: "approve" });
  await decide(request, "CLM-1006", "approve", 300);

  const steps = page.getByRole("list", { name: "Steps" });
  await expect(steps.getByRole("listitem")).toHaveCount(6);
  await expect(steps).toContainText("Read the Claims manual, section 7");
  await expect(steps).toContainText("Looked up 'Unattended'");
  await expect(steps.getByRole("listitem").nth(4)).toContainText(
    "Claims manual section 14: an approval needs a calculation of its payout",
  );
  await expect(steps.getByRole("listitem").nth(5)).toContainText(
    "Recorded the decision",
  );
  const decision = page.getByRole("region", { name: "The agent's decision" });
  await expect(decision).toContainText("UnderCover Agent, version 1");
  await expect(decision.locator("tfoot")).toContainText("$300.00");
  expect((await pay(request, "CLM-1006", 300)).ok()).toBe(true);
  await expect(decision).toContainText("Paid $300.00");

  await page.setViewportSize({ width: 1280, height: 720 });
  for (const colorScheme of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme });
    expect(await page.evaluate(faintText)).toEqual([]);
  }
  const width = await page.evaluate(() => document.documentElement.scrollWidth);
  expect(width).toBeLessThanOrEqual(1280);
});

test("a handler signs off a held payment, which pays it", async ({
  page,
  request,
}) => {
  await startClaim(request, "CLM-1012");
  await decide(request, "CLM-1012", "approve", 1500);
  const payment = await pay(request, "CLM-1012", 1500);
  expect(payment.status()).toBe(403);

  await page.goto("/claims/CLM-1012");
  const decision = page.getByRole("region", { name: "The agent's decision" });
  await expect(page.locator(".page-header")).toContainText(
    "Waiting for sign-off",
  );
  await expect(decision).toContainText(
    "The payment is held until a handler signs it off",
  );
  await page.getByRole("button", { name: "Sign off and pay" }).click();
  await expect(page.locator(".page-header")).toContainText("Decided");
  await expect(decision).toContainText("Paid $1,500.00");
  await expect(decision).toContainText("Signed off by Dana Whitfield");
  await expect(
    page.getByRole("button", { name: "Sign off and pay" }),
  ).toHaveCount(0);

  await page.getByRole("link", { name: "Back to the queue" }).click();
  await expect(page.getByRole("row", { name: /CLM-1012/ })).toContainText(
    "Decided",
  );
});

test("a handler sends a decision back, and the agent decides again", async ({
  page,
  request,
}) => {
  const note = "The deductible applies here. Look at section 1 again.";
  await startClaim(request, "CLM-1021");
  await decide(request, "CLM-1021", "approve", 1500);
  await page.goto("/claims/CLM-1021");
  const decision = page.getByRole("region", { name: "The agent's decision" });
  const sent = page.getByRole("region", { name: "The decision sent back" });
  await page.getByLabel("What to look at again").fill(note);
  await page.getByRole("button", { name: "Send back" }).click();
  await expect(page.locator(".page-header")).toContainText("Sent back");
  await expect(decision).toContainText("waiting for the next dispatch");
  await expect(sent).toContainText(note);
  await expect(sent).toContainText("$1,500.00");
  await expect(page.getByRole("list", { name: "Steps" })).toContainText(
    "Dana Whitfield sent the decision back",
  );

  await takeClaim(request, "CLM-1021");
  await expect(decision).toContainText("looking at this claim again");
  await decide(request, "CLM-1021", "approve", 900);
  expect((await pay(request, "CLM-1021", 900)).ok()).toBe(true);
  await expect(page.locator(".page-header")).toContainText("Decided");
  await expect(decision).toContainText("Paid $900.00");
  await expect(sent).toContainText("$1,500.00");

  await page.setViewportSize({ width: 1280, height: 720 });
  for (const colorScheme of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme });
    expect(await page.evaluate(faintText)).toEqual([]);
  }
  const width = await page.evaluate(() => document.documentElement.scrollWidth);
  expect(width).toBeLessThanOrEqual(1280);
});
