import { expect, test } from "@playwright/test";
import {
  addStep,
  askedOfAgent,
  decide,
  pay,
  readSection,
  startClaim,
} from "./api";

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

test("the claim page shows what the agent read", async ({ page, request }) => {
  await page.goto("/claims/CLM-1006");
  const read = page.getByRole("region", { name: "What the agent read" });
  await expect(read).toContainText("Nothing yet.");
  for (const step of [
    {
      kind: "tool_call",
      name: "search_documents",
      content: '{"query": "wild animal"}',
    },
    {
      kind: "tool_call",
      name: "read_section",
      content: '{"document": "claims_manual", "number": 7}',
    },
    {
      kind: "tool_result",
      name: "read_section",
      content: await readSection(request, "claims_manual", 7),
    },
  ]) {
    await addStep(request, "CLM-1006", step);
  }
  await expect(read.getByRole("listitem")).toHaveText([
    "Claims manual, 7. Interpretation notes",
  ]);
  const taken = page.getByRole("list", { name: "Steps" });
  await expect(taken).toContainText("Searched the documents for 'wild animal'");
  await expect(taken).toContainText("Read the claims manual, section 7");
});

test("a handler signs off a held payment", async ({ page, request }) => {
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
    "The payment is held until a handler signs off",
  );
  await page.getByRole("button", { name: "Sign off" }).click();
  await expect(page.locator(".page-header")).toContainText("In progress");
  await expect(decision).toContainText("The agent is paying this claim");
  await expect
    .poll(() => askedOfAgent(request, "/claims/CLM-1012/resume"))
    .toHaveLength(1);
  expect((await pay(request, "CLM-1012", 1500)).ok()).toBe(true);
  await expect(page.locator(".page-header")).toContainText("Decided");
  await expect(decision).toContainText("Paid $1,500.00");
  await expect(decision).toContainText("Signed off by Dana Whitfield");
  await expect(page.getByRole("button", { name: "Sign off" })).toHaveCount(0);

  await page.getByRole("link", { name: "Back to the queue" }).click();
  await expect(page.getByRole("row", { name: /CLM-1012/ })).toContainText(
    "Decided",
  );
});
