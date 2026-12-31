import {
  cleanup,
  fireEvent,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { Step } from "./api";
import {
  approvedClaim,
  claim,
  customer,
  heldClaim,
  marcus,
  paidClaim,
  policy,
} from "./fixtures";
import {
  checkStep,
  lookupSteps,
  memorySteps,
  refusalStep,
  steps,
} from "./stepFixtures";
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
  expect(decision.getByText("UnderCover Agent, version 1")).toBeDefined();
  expect(decision.getByText("2026.2")).toBeDefined();
  const table = decision.getByRole("table", {
    name: "How the payout was worked out",
  });
  const rows = within(table).getAllByRole("row");
  expect(rows.map((row) => row.textContent)).toEqual([
    "Airport hotel, one night$245.00",
    "Meals and taxis$175.00",
    "Payout$420.00",
  ]);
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

it.each([
  ["decline", "Declined", "UnderCover Agent, version 1"],
  ["refer", "Referred", "Security check"],
])("shows a %s with no payout", async (kind, label, maker) => {
  const decision = {
    ...approvedClaim.decision,
    decision: kind,
    payout: 0,
    decided_by: maker,
    calculation: null,
  };
  stubApi({
    ...records,
    "GET /api/claims/CLM-1001": { ...claim, status: "decided", decision },
    "GET /api/claims/CLM-1001/steps": [],
  });
  renderAt("/claims/CLM-1001");
  expect(await screen.findByText(label)).toBeDefined();
  const panel = region("The agent's decision");
  expect(panel.getByText(maker)).toBeDefined();
  expect(panel.queryByRole("table")).toBeNull();
  expect(panel.queryByText(/^Paid/)).toBeNull();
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
  const said = [
    "Read the claim get_claim",
    "Result: Read the claim get_claim",
    "Read the policy get_policy",
    "Read the customer's claim history get_claim_history",
    "Recorded the decision record_decision",
    "Paid the claim pay_claim",
    "Refused by the app: Paid the claim pay_claimClaim CLM-1001 is not approved",
    "search_web search_web",
    "Result: search_web search_webNot JSON at all",
    "The agent saidApproved $1,500.00; waiting for sign-off.",
  ];
  expect(labels).toHaveLength(said.length);
  for (const [index, words] of said.entries())
    expect(labels[index]).toContain(words);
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

/** The text of each step on the page, once it shows them. */
async function shownSteps(taken: Step[]) {
  stubApi({
    ...records,
    "GET /api/claims/CLM-1001": claim,
    "GET /api/claims/CLM-1001/steps": taken,
  });
  renderAt("/claims/CLM-1001");
  const list = await screen.findByRole("list", { name: "Steps" });
  return within(list)
    .getAllByRole("listitem")
    .map((item) => item.textContent);
}

it.each(["", "undercover-context___"])(
  "says what each lookup asked for, found and came from",
  async (target) => {
    const shown = await shownSteps(lookupSteps(target));
    const expected = [
      ["Looked up 'unattended'", "lookup_term", "Glossary, Unattended"],
      [
        "Looked up 'zeppelin'",
        "lookup_term",
        "Glossary, 'zeppelin': not defined",
      ],
      [
        "Read what the fields of a previous claim mean",
        "describe_fields",
        "Data dictionary, The fields of a previous claim",
      ],
      [
        "Read the Premium plan",
        "get_plan",
        "Plans, The Premium plan and the add-ons",
      ],
      [
        "Read the claim rules",
        "get_claim_rules",
        "Claim rules, All the claim rules",
      ],
      [
        "Searched the reference data for 'Lisbon strike'",
        "search_reference_data",
        "Reference data, 'Lisbon strike': 1 fact",
      ],
      [
        "Searched the reference data for 'monkeys'",
        "search_reference_data",
        "Reference data, 'monkeys': 0 facts",
      ],
      [
        "Searched the documents for 'deductible'",
        "search_documents",
        "Claims manual, 'deductible': section 6",
      ],
      [
        "Searched the documents for 'zeppelin'",
        "search_documents",
        "Claims manual, 'zeppelin': nothing found",
      ],
      [
        "Read the Claims manual, section 7",
        "read_section",
        "Claims manual, 7. Interpretation notes",
      ],
    ];
    for (const [index, [asked, tool, found]] of expected.entries()) {
      expect(shown[2 * index]).toContain(`${asked} ${target}${tool}`);
      expect(shown[2 * index + 1]).toContain(found);
    }
    expect(shown[1]).toContain(
      "The system behind glossary.yaml. Owner: Legal. Reviewed Sep 1, 2026.",
    );
  },
);

it("lists the context used once each, by file, with its source", async () => {
  await shownSteps(lookupSteps());
  const used = region("Context used");
  const files = used.getAllByRole("list").map((list) => [
    list.getAttribute("aria-label"),
    ...within(list)
      .getAllByRole("listitem")
      .map((item) => item.textContent),
  ]);
  expect(files).toEqual([
    ["Glossary", "Unattended", "'zeppelin': not defined"],
    ["Data dictionary", "The fields of a previous claim"],
    ["Plans", "The Premium plan and the add-ons"],
    ["Claim rules", "All the claim rules"],
    ["Reference data", "'Lisbon strike': 1 fact", "'monkeys': 0 facts"],
    [
      "Policy wording",
      "'deductible': sections 1, 10",
      "'zeppelin': nothing found",
    ],
    [
      "Claims manual",
      "'deductible': section 6",
      "'zeppelin': nothing found",
      "7. Interpretation notes",
    ],
  ]);
  expect(
    used.getByText(
      "The system behind plans.yaml. Owner: Legal. Reviewed Sep 1, 2026.",
    ),
  ).toBeDefined();
});

it("says when the agent hasn't used any context yet", async () => {
  await shownSteps(steps);
  expect(region("Context used").getByText("Nothing yet.")).toBeDefined();
});

it.each([
  [["An earlier delay was paid."], "Found in the memory of this customer"],
  [[], "Nothing found in the memory of this customer"],
])("shows what memory found and what was saved", async (memories, label) => {
  const [asked, found, saved] = await shownSteps(memorySteps(memories));
  expect(asked).toContain(
    "Searched the memory of this customer for 'earlier delays'",
  );
  expect(found).toContain(label + memories.join(""));
  expect(saved).toContain(
    "Saved to the memory of this customerClaim CLM-1001.It was paid.",
  );
});

it.each([
  ["app", "record_decision", "Refused by the app: Recorded the decision"],
  ["context", "read_section", "Refused by the context layer: Read a section"],
  [
    "gateway",
    "undercover-app___pay_claim",
    "Refused by the Gateway: Paid the claim",
  ],
  [
    "memory",
    "search_memory",
    "Refused by the memory: Searched the memory of this customer",
  ],
  ["tools", "get_plan", "Refused by the agent's own tools: Read a plan"],
])("says that the %s refused, and why", async (by, tool, label) => {
  const [refusal] = await shownSteps([refusalStep(tool, by, "Not allowed")]);
  expect(refusal).toContain(`${label} ${tool}Not allowed`);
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
  const refusal = refusalStep(
    "undercover-app___pay_claim",
    "gateway",
    "Tool Execution Denied: the payment is over $1,000",
  );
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
    screen.getByText(/^Refused by the Gateway: Paid the claim/),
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
