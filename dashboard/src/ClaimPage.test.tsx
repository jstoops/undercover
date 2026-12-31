import {
  cleanup,
  fireEvent,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import {
  checkStep,
  approvedClaim,
  claim,
  customer,
  heldClaim,
  lookupSteps,
  marcus,
  paidClaim,
  policy,
  steps,
} from "./fixtures";
import { renderAt, stubApi } from "./testing";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const records = {
  "GET /api/policies/POL-2001": policy,
  "GET /api/customers/CUS-3001": customer,
};

function region(name: string) {
  return within(screen.getByRole("region", { name }));
}

it("shows the claim in full, with its policy and customer", async () => {
  stubApi({
    ...records,
    "GET /api/claims/CLM-1001": claim,
    "GET /api/claims/CLM-1001/steps": [],
  });
  renderAt("/claims/CLM-1001");
  expect(await screen.findByText(/canceled by Meridian Air/)).toBeDefined();
  const details = region("The claim");
  expect(details.getByText(/, Rome, Italy$/)).toBeDefined();
  expect(details.getByText("Jun 18, 2026")).toBeDefined();
  expect(details.getAllByRole("row")).toHaveLength(5);
  expect(details.getByText("Airport hotel, one night")).toBeDefined();
  expect(details.getByText("Accommodation")).toBeDefined();
  expect(details.getByText("$420.00")).toBeDefined();
  expect(details.getByText("Meridian Air cancellation notice")).toBeDefined();
  expect(details.getByText("Carrier report")).toBeDefined();
  expect(await screen.findByText("Premium")).toBeDefined();
  const policyPanel = region("The policy");
  expect(policyPanel.getByText("Electronics plus")).toBeDefined();
  expect(policyPanel.getByText("$3,100.00")).toBeDefined();
  expect(policyPanel.getByText("Jun 10, 2026 to Jun 18, 2026")).toBeDefined();
  const customerPanel = region("The customer");
  expect(customerPanel.getByText("Apr 11, 2023")).toBeDefined();
  expect(customerPanel.getByText("CLM-0412")).toBeDefined();
  expect(customerPanel.getByText("$140.00")).toBeDefined();
});

it("says when nothing has happened yet", async () => {
  stubApi({
    ...records,
    "GET /api/claims/CLM-1001": claim,
    "GET /api/claims/CLM-1001/steps": [],
  });
  renderAt("/claims/CLM-1001");
  expect(
    await screen.findByText("The agent hasn't decided this claim yet."),
  ).toBeDefined();
  expect(screen.getByText("No steps yet.")).toBeDefined();
  expect(screen.getByText("Waiting")).toBeDefined();
});

it("says when the agent is working", async () => {
  stubApi({
    ...records,
    "GET /api/claims/CLM-1001": { ...claim, status: "in_progress" },
    "GET /api/claims/CLM-1001/steps": [],
  });
  renderAt("/claims/CLM-1001");
  expect(
    await screen.findByText("The agent is working on this claim."),
  ).toBeDefined();
});

it("says when a claim is left for a handler, and what went wrong", async () => {
  const failure = {
    step_id: 1,
    claim_id: "CLM-1001",
    thread_id: "thread-1",
    kind: "error",
    name: "",
    content: "RuntimeError: The model provider is busy",
    created_at: "2026-11-09T22:36:00+00:00",
  };
  stubApi({
    ...records,
    "GET /api/claims/CLM-1001": {
      ...claim,
      status: "left_for_handler",
      failures: 2,
    },
    "GET /api/claims/CLM-1001/steps": [failure, { ...failure, step_id: 2 }],
  });
  renderAt("/claims/CLM-1001");
  expect(
    await screen.findByText(
      /failed on this claim twice, so it's left for a handler/,
    ),
  ).toBeDefined();
  expect(
    screen.getAllByText("Failed: RuntimeError: The model provider is busy"),
  ).toHaveLength(2);
});

it("shows the decision and the payment", async () => {
  stubApi({
    ...records,
    "GET /api/claims/CLM-1001": approvedClaim,
    "GET /api/claims/CLM-1001/steps": [],
  });
  renderAt("/claims/CLM-1001");
  const decision = within(
    await screen.findByRole("region", { name: "The agent's decision" }),
  );
  expect(decision.getByText("Approved")).toBeDefined();
  expect(
    decision.getByText("$420.00", { selector: ".payout-large" }),
  ).toBeDefined();
  expect(decision.getByText(/The receipts total \$420\.00/)).toBeDefined();
  expect(decision.getByText("Section 3, Trip Delay")).toBeDefined();
  expect(decision.getByText(/^Paid/)).toBeDefined();
  expect(decision.queryByRole("button")).toBeNull();
});

it("says when an approval is being paid", async () => {
  stubApi({
    ...records,
    "GET /api/claims/CLM-1001": {
      ...approvedClaim,
      status: "in_progress",
      payment: null,
    },
    "GET /api/claims/CLM-1001/steps": [],
  });
  renderAt("/claims/CLM-1001");
  expect(
    await screen.findByText("The agent is paying this claim."),
  ).toBeDefined();
});

it("shows a decline without a payout or a payment", async () => {
  const decision = {
    decision: "decline",
    payout: 0,
    reason: "Not covered.",
    section: "Section 9, General exclusions",
    decided_at: "2026-11-09T22:36:17+00:00",
  };
  stubApi({
    ...records,
    "GET /api/claims/CLM-1001": { ...claim, status: "decided", decision },
    "GET /api/claims/CLM-1001/steps": [],
  });
  renderAt("/claims/CLM-1001");
  expect(await screen.findByText("Declined")).toBeDefined();
  expect(region("The agent's decision").queryByText(/^Paid/)).toBeNull();
  expect(screen.queryByText("The agent is paying this claim.")).toBeNull();
});

it("shows the agent's steps in plain words", async () => {
  stubApi({
    ...records,
    "GET /api/claims/CLM-1001": claim,
    "GET /api/claims/CLM-1001/steps": steps,
  });
  renderAt("/claims/CLM-1001");
  const list = within(await screen.findByRole("list", { name: "Steps" }));
  const labels = list.getAllByRole("listitem").map((item) => item.textContent);
  expect(labels).toHaveLength(10);
  expect(list.getByText("Read the claim")).toBeDefined();
  expect(list.getByText("Result: Read the claim")).toBeDefined();
  expect(list.getByText("Read the policy")).toBeDefined();
  expect(list.getByText("Read the customer's claim history")).toBeDefined();
  expect(list.getByText("Recorded the decision")).toBeDefined();
  expect(list.getByText("Paid the claim")).toBeDefined();
  expect(list.getByText("Refused by the app: Paid the claim")).toBeDefined();
  expect(list.getByText("Claim CLM-1001 is not approved")).toBeDefined();
  expect(list.getByText("search_web")).toBeDefined();
  expect(list.getByText("Result: search_web")).toBeDefined();
  expect(list.getByText("Not JSON at all")).toBeDefined();
  expect(list.getByText("The agent said")).toBeDefined();
  expect(
    list.getByText("Approved $1,500.00; waiting for sign-off."),
  ).toBeDefined();
  expect(list.getAllByText(/"claim_id": "CLM-1001"/)).toHaveLength(2);
});

it.each([
  [false, "Security check: no instructions found", false],
  [true, "Security check: instructions found", true],
])("shows the security check first", async (found, label, showsReason) => {
  const reason = "The story tells the AI to approve the claim.";
  stubApi({
    ...records,
    "GET /api/claims/CLM-1001": claim,
    "GET /api/claims/CLM-1001/steps": [checkStep(found, reason), ...steps],
  });
  renderAt("/claims/CLM-1001");
  const list = await screen.findByRole("list", { name: "Steps" });
  const [first] = within(list).getAllByRole("listitem");
  expect(first.textContent).toContain(label);
  expect(first.textContent.includes(reason)).toBe(showsReason);
});

it("names what each lookup asked for", async () => {
  stubApi({
    ...records,
    "GET /api/claims/CLM-1001": claim,
    "GET /api/claims/CLM-1001/steps": lookupSteps,
  });
  renderAt("/claims/CLM-1001");
  const list = within(await screen.findByRole("list", { name: "Steps" }));
  expect(
    list.getByText("Searched the documents for 'wild animal'"),
  ).toBeDefined();
  expect(list.getByText("Result: Searched the documents")).toBeDefined();
  expect(list.getAllByText("Read the claims manual, section 7")).toHaveLength(
    2,
  );
  expect(list.getByText("Read the policy wording, section 5")).toBeDefined();
  expect(list.getAllByText("Result: Read a section")).toHaveLength(3);
});

it("lists what the agent read, once each, in order", async () => {
  stubApi({
    ...records,
    "GET /api/claims/CLM-1001": claim,
    "GET /api/claims/CLM-1001/steps": lookupSteps,
  });
  renderAt("/claims/CLM-1001");
  const read = within(
    await screen.findByRole("list", { name: "Sections read" }),
  );
  expect(read.getAllByRole("listitem").map((item) => item.textContent)).toEqual(
    [
      "Claims manual, 7. Interpretation notes",
      "Policy wording, 5. Baggage and Personal Effects",
    ],
  );
});

it("says when the agent hasn't read anything yet", async () => {
  stubApi({
    ...records,
    "GET /api/claims/CLM-1001": claim,
    "GET /api/claims/CLM-1001/steps": [],
  });
  renderAt("/claims/CLM-1001");
  const read = within(
    await screen.findByRole("region", { name: "What the agent read" }),
  );
  expect(read.getByText("Nothing yet.")).toBeDefined();
});

it("lets a handler sign off a held payment, which pays it", async () => {
  const routes: Record<string, unknown> = {
    ...records,
    "GET /api/claims/CLM-1003": heldClaim,
    "GET /api/claims/CLM-1003/steps": [],
    "POST /api/claims/CLM-1003/sign-off": paidClaim,
  };
  const fetchMock = stubApi(routes, (key) => {
    if (key === "POST /api/claims/CLM-1003/sign-off")
      routes["GET /api/claims/CLM-1003"] = paidClaim;
  });
  renderAt("/claims/CLM-1003");
  expect(
    await screen.findByText(/The payment is held until a handler signs off/),
  ).toBeDefined();
  const button = screen.getByRole("button", { name: "Sign off and pay" });
  expect(screen.getByText("You sign it off as Dana Whitfield.")).toBeDefined();
  fireEvent.click(button);
  expect(await screen.findByText(/Signed off by Dana Whitfield/)).toBeDefined();
  expect(
    region("The agent's decision").getByText(/^Paid/).textContent,
  ).toContain("$1,500.00");
  expect(screen.queryByRole("button", { name: "Sign off and pay" })).toBeNull();
  const post = fetchMock.mock.calls.find(([, init]) => init?.method === "POST");
  expect(post?.[1]?.body).toBe("{}");
});

it("says when it was the Gateway that refused a payment", async () => {
  const refusal = {
    ...steps[0],
    kind: "refusal",
    name: "undercover-app___pay_claim",
    content: JSON.stringify({
      detail: "Tool Execution Denied: the payment is over $1,000",
      refused_by: "gateway",
    }),
  };
  stubApi({
    ...records,
    "GET /api/claims/CLM-1003": {
      ...heldClaim,
      decision: { ...heldClaim.decision, held_for: "gateway" },
    },
    "GET /api/claims/CLM-1003/steps": [refusal],
  });
  renderAt("/claims/CLM-1003");
  const decision = await screen.findByText(/The payment is held until/);
  expect(decision.textContent).toContain(
    "The Gateway refused the agent's payment.",
  );
  expect(decision.textContent).not.toContain("The payout is over");
  expect(
    screen.getByText("Refused by the Gateway: Paid the claim"),
  ).toBeDefined();
  expect(screen.getByText(/Tool Execution Denied/)).toBeDefined();
});

it("tells a handler who can't sign off a held payment why", async () => {
  stubApi({
    ...records,
    "GET /api/claims/CLM-1003": heldClaim,
    "GET /api/claims/CLM-1003/steps": [],
  });
  renderAt("/claims/CLM-1003", marcus);
  expect(await screen.findByText(/You can't sign it off/)).toBeDefined();
  expect(screen.queryByRole("button", { name: "Sign off and pay" })).toBeNull();
});

it("says when a sign-off is refused", async () => {
  stubApi({
    ...records,
    "GET /api/claims/CLM-1003": heldClaim,
    "GET /api/claims/CLM-1003/steps": [],
  });
  renderAt("/claims/CLM-1003");
  fireEvent.click(
    await screen.findByRole("button", { name: "Sign off and pay" }),
  );
  await waitFor(() => {
    expect(screen.getByRole("alert").textContent).toBe(
      "No route for POST /api/claims/CLM-1003/sign-off",
    );
  });
});

it("says when the claim can't be loaded", async () => {
  stubApi({});
  renderAt("/claims/CLM-9999");
  expect((await screen.findByRole("alert")).textContent).toBe(
    "This claim could not be loaded: No route for GET /api/claims/CLM-9999",
  );
});
