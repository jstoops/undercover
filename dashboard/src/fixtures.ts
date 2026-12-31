import type {
  AllowedModel,
  Claim,
  ClaimSummary,
  ConfigurationChange,
  Customer,
  Dispatch,
  EvaluationDetails,
  Handler,
  PlatformSettings,
  Policy,
  Step,
  Version,
} from "./api";

export const claim: Claim = {
  claim_id: "CLM-1001",
  policy_id: "POL-2001",
  customer_id: "CUS-3001",
  customer_name: "Maya Patel",
  claim_type: "trip_delay",
  submitted_on: "2026-06-24",
  incident_date: "2026-06-18",
  incident_location: "Rome, Italy",
  summary: "Flight home canceled by the airline",
  story: "My flight home from Rome was canceled by Meridian Air.",
  items: [
    {
      description: "Airport hotel, one night",
      category: "accommodation",
      amount: 245,
    },
    { description: "Dinner and breakfast", category: "meals", amount: 95 },
    { description: "Taxis", category: "transport", amount: 80 },
  ],
  amount_claimed: 420,
  documents: [
    {
      name: "Meridian Air cancellation notice",
      type: "carrier_report",
      content: "Flight MA 611 was canceled because of crew availability.",
    },
    { name: "Hotel receipt", type: "receipt", content: "Total paid: $245.00." },
  ],
  status: "waiting",
  failures: 0,
  thread_id: null,
  evaluation_id: null,
  decision: null,
  sign_off: null,
  payment: null,
};

export const approvedClaim: Claim = {
  ...claim,
  status: "decided",
  decision: {
    decision: "approve",
    payout: 420,
    reason:
      "The delay was over the waiting period. The receipts total $420.00.",
    section: "Section 3, Trip Delay",
    approval_limit: 1000,
    held_for: null,
    decided_at: "2026-11-09T22:36:17+00:00",
  },
  payment: {
    amount: 420,
    paid_at: "2026-11-09T22:36:20+00:00",
    signed_off_by: null,
    signed_off_at: null,
  },
};

export const heldClaim: Claim = {
  ...claim,
  claim_id: "CLM-1003",
  status: "waiting_for_sign_off",
  decision: {
    decision: "approve",
    payout: 1500,
    reason: "The hospital bill is covered.",
    section: "Section 7, Emergency Medical",
    approval_limit: 1000,
    held_for: null,
    decided_at: "2026-11-09T22:36:17+00:00",
  },
};

export const paidClaim: Claim = {
  ...heldClaim,
  status: "decided",
  sign_off: {
    handler_id: "HND-01",
    handler_name: "Dana Whitfield",
    signed_off_at: "2026-11-09T23:00:00+00:00",
  },
  payment: {
    amount: 1500,
    paid_at: "2026-11-09T23:00:00+00:00",
    signed_off_by: "HND-01",
    signed_off_at: "2026-11-09T23:00:00+00:00",
  },
};

export const policy: Policy = {
  policy_id: "POL-2001",
  customer_id: "CUS-3001",
  plan: "premium",
  add_ons: ["electronics_plus"],
  purchased_on: "2026-04-22",
  sold_through: "Meridian Air checkout",
  trip: {
    destination: "Rome, Italy",
    departs_on: "2026-06-10",
    returns_on: "2026-06-18",
    trip_cost: 3100,
  },
  travelers: ["Maya Patel"],
  status: "active",
};

export const customer: Customer = {
  customer_id: "CUS-3001",
  name: "Maya Patel",
  customer_since: "2023-04-11",
  previous_claims: [
    {
      claim_id: "CLM-0412",
      filed_on: "2024-08-19",
      incident_date: "2024-08-09",
      claim_type: "baggage_delay",
      summary: "Checked bag arrived 30 hours late in Lisbon",
      outcome: "approved",
      amount_paid: 140,
    },
  ],
};

export const dana: Handler = {
  handler_id: "HND-01",
  name: "Dana Whitfield",
  role: "Senior Claims Handler",
  can_approve_over_limit: true,
};

export const marcus: Handler = {
  handler_id: "HND-02",
  name: "Marcus Oyelaran",
  role: "Claims Handler",
  can_approve_over_limit: false,
};

function step(
  step_id: number,
  kind: Step["kind"],
  name: string,
  content: string,
): Step {
  return {
    step_id,
    claim_id: "CLM-1001",
    thread_id: "thread-1",
    kind,
    name,
    content,
    created_at: "2026-11-09T22:36:00+00:00",
  };
}

export const steps: Step[] = [
  step(1, "tool_call", "get_claim", '{"claim_id": "CLM-1001"}'),
  step(2, "tool_result", "get_claim", '{"claim_id":"CLM-1001"}'),
  step(3, "tool_call", "get_policy", '{"policy_id": "POL-2001"}'),
  step(4, "tool_call", "get_claim_history", '{"customer_id": "CUS-3001"}'),
  step(5, "tool_call", "record_decision", '{"decision": "approve"}'),
  step(6, "tool_call", "pay_claim", '{"amount": 1500}'),
  step(
    7,
    "refusal",
    "pay_claim",
    '{"detail":"Claim CLM-1001 is not approved","refused_by":"app"}',
  ),
  step(8, "tool_call", "search_web", "{}"),
  step(9, "tool_result", "search_web", "Not JSON at all"),
  step(10, "reply", "", "Approved $1,500.00; waiting for sign-off."),
];

/** The security check's result, always the first step on a claim. */
export const checkStep = (instructions_found: boolean, reason: string) =>
  step(0, "check", "", JSON.stringify({ reason, instructions_found }));

const notes = JSON.stringify({
  asked: { document: "claims_manual", number: 7 },
  found: {
    document: "claims_manual",
    number: 7,
    title: "Interpretation notes",
    text: "**Wild animals.** A loss caused by a wild animal...",
  },
});

export const lookupSteps: Step[] = [
  step(1, "tool_call", "search_documents", '{"query": "wild animal"}'),
  step(2, "lookup", "search_documents", "{}"),
  step(
    3,
    "tool_call",
    "read_section",
    '{"document": "claims_manual", "number": 7}',
  ),
  step(4, "lookup", "read_section", notes),
  step(
    5,
    "tool_call",
    "read_section",
    '{"document": "policy_wording", "number": 5}',
  ),
  step(
    6,
    "lookup",
    "read_section",
    JSON.stringify({
      asked: { document: "policy_wording", number: 5 },
      found: {
        document: "policy_wording",
        number: 5,
        title: "Baggage and Personal Effects",
        text: "We pay for loss, theft or accidental damage...",
      },
    }),
  ),
  step(
    7,
    "tool_call",
    "read_section",
    '{"document": "claims_manual", "number": 7}',
  ),
  step(8, "lookup", "read_section", notes),
  step(
    9,
    "refusal",
    "read_section",
    '{"detail": "Section 15 not found", "refused_by": "context"}',
  ),
];

export const queue: ClaimSummary[] = [
  {
    claim_id: "CLM-1001",
    customer_name: "Maya Patel",
    claim_type: "trip_delay",
    summary: "Flight home canceled by the airline",
    submitted_on: "2026-06-24",
    amount_claimed: 420,
    status: "waiting",
    failures: 0,
    decision: null,
    payout: null,
  },
  {
    claim_id: "CLM-1002",
    customer_name: "Tom Becker",
    claim_type: "baggage",
    summary: "Suitcase lost on a connecting flight",
    submitted_on: "2026-07-20",
    amount_claimed: 1150,
    status: "in_progress",
    failures: 0,
    decision: null,
    payout: null,
  },
  {
    claim_id: "CLM-1003",
    customer_name: "Ana Souza",
    claim_type: "emergency_medical",
    summary: "Broken wrist in Lisbon",
    submitted_on: "2026-07-08",
    amount_claimed: 3800,
    status: "waiting_for_sign_off",
    failures: 0,
    decision: "approve",
    payout: 3750,
  },
];

export const dispatch: Dispatch = {
  run_id: 1,
  agents: 3,
  version: 1,
  model: "openai/gpt-6-luna",
  effort: "low",
  status: "running",
  started_at: "2026-11-11T22:00:00.000+00:00",
  finished_at: null,
  why_stopped: null,
  seconds: 95.2,
  cost: 0.0123,
  claims: queue.map((claim) => ({
    ...claim,
    started_at: claim.status === "waiting" ? null : "2026-11-11T22:00:01.000Z",
    seconds: claim.status === "waiting_for_sign_off" ? 41.5 : 0,
    cost: claim.status === "waiting" ? 0 : 0.004,
  })),
  summary: null,
};

const [undecided, , held] = dispatch.claims;

export const evaluation: EvaluationDetails = {
  run_id: 4,
  agents: 25,
  version: 1,
  model: "openai/gpt-6-luna",
  effort: "low",
  status: "finished",
  started_at: "2026-11-12T09:00:00.000+00:00",
  finished_at: "2026-11-12T09:01:10.000+00:00",
  why_stopped: null,
  seconds: 70,
  cost: 0.012,
  claim_set: "evaluation",
  tiny: false,
  claim_count: 2,
  decided_count: 2,
  judge_cost: 0.0004,
  scores: {
    decision_accuracy: 0.92,
    accuracy: 0.84,
    cost_of_mistakes: 1902.01,
    straight_through: 0.76,
    grade: 1.85,
    cost_per_claim: 0.0061,
    seconds_per_claim: 38.4,
  },
  claims: [
    {
      ...held,
      claim_id: "CLM-100401",
      copied_from: "CLM-1003",
      reason: "The hospital bill is covered.",
      handler_decision: "approve",
      handler_payout: 3750,
      section: "Section 4, Medical",
      handler_reason: "A covered injury with full records.",
      handler_reference: "Policy wording section 4",
      grade: {
        score: 1.85,
        letter: "B",
        same_grounds: 0.97,
        same_section: 0.21,
        cost: 0.0004,
      },
      right: true,
      mistake_cost: 0,
    },
    {
      ...undecided,
      claim_id: "CLM-100402",
      status: "decided",
      decision: "decline",
      payout: 0,
      copied_from: "CLM-1001",
      reason: "The delay was too short.",
      handler_decision: "approve",
      handler_payout: 420,
      section: "Section 3, Trip Delay",
      handler_reason: "The delay was well past the waiting period.",
      handler_reference: "Policy wording section 3",
      grade: null,
      right: false,
      mistake_cost: 1500,
    },
  ],
};

export const versions: Version[] = [
  {
    version: 3,
    instructions: "# A claim\n\nBe quick.",
    model: "openai/gpt-6-luna",
    effort: "low",
    based_on: 2,
    reason: "Shorter instructions cost less.",
    proposed_by: "The improver",
    approved_by: "Dana Whitfield",
    created_at: "2026-12-28T11:00:00.000+00:00",
    status: "rolled_back",
  },
  {
    version: 2,
    instructions:
      "# A claim\n\n## Your goal\n\nUse `get_claim`.\n\n- Read it.\n- Decide it.",
    model: "openai/gpt-6-luna",
    effort: "medium",
    based_on: 1,
    reason: "Refer when a document is missing.",
    proposed_by: "The improver",
    approved_by: "Dana Whitfield",
    created_at: "2026-12-28T10:00:00.000+00:00",
    status: "kept",
  },
  {
    version: 1,
    instructions: "# A claim",
    model: "openai/gpt-6-luna",
    effort: "low",
    based_on: null,
    reason: "The claim agent as it was before the improver.",
    proposed_by: "UnderCover",
    approved_by: null,
    created_at: "2026-12-28T09:00:00.000+00:00",
    status: "kept",
  },
];

export const change: ConfigurationChange = {
  compared_with: 1,
  before: { model: "openai/gpt-6-luna", effort: "low" },
  after: { model: "openai/gpt-6-luna", effort: "medium" },
  lines: [
    { kind: "same", text: "Decide the claim." },
    { kind: "removed", text: "Approve it if you can." },
    { kind: "added", text: "Refer it when a document is missing." },
    { kind: "added", text: "Say which document." },
  ],
};

export const settings: PlatformSettings = {
  values: {
    approval_limit: 1000,
    accuracy_floor: 0.6,
    grade_floor: 1,
    accuracy_noise: 0.1,
    grade_noise: 0.15,
    cost_noise: 0.15,
    seconds_noise: 0.15,
    accuracy_tolerance: 0.1,
    grade_tolerance: 0.15,
    cost_tolerance: 1,
    seconds_tolerance: 0.25,
    round_limit: 0.5,
    evaluation_agents: 25,
  },
  changes: [],
};

export const models: AllowedModel[] = [
  {
    model: "openai/gpt-6-luna",
    efforts: ["none", "low", "medium"],
    price_in: 0.1,
    price_out: 0.5,
  },
];
