/** The backend's API: the shapes it returns, its paths, and calls to it. */
import { accessToken, signOut } from "./auth";

export const STATUSES = [
  "waiting",
  "in_progress",
  "awaiting_sign_off",
  "decided",
  "left_for_handler",
] as const;
export type Status = (typeof STATUSES)[number];
export type DecisionKind = "approve" | "decline" | "refer";
export type StepKind = "tool_call" | "tool_result" | "reply" | "error";

export interface ClaimSummary {
  claim_id: string;
  customer_name: string;
  claim_type: string;
  summary: string;
  submitted_on: string;
  amount_claimed: number;
  status: Status;
  failures: number;
  decision: DecisionKind | null;
  payout: number | null;
}

export interface Item {
  description: string;
  category: string;
  amount: number;
}

export interface ClaimDocument {
  name: string;
  type: string;
  content: string;
}

export interface Decision {
  decision: DecisionKind;
  payout: number;
  reason: string;
  policy_section: string;
  decided_at: string;
}

export interface SignOff {
  handler_id: string;
  handler_name: string;
  signed_off_at: string;
}

export interface Payment {
  amount: number;
  paid_at: string;
  signed_off_by: string | null;
  signed_off_at: string | null;
}

export interface Claim {
  claim_id: string;
  policy_id: string;
  customer_id: string;
  customer_name: string;
  claim_type: string;
  submitted_on: string;
  incident_date: string;
  incident_location: string;
  summary: string;
  story: string;
  items: Item[];
  amount_claimed: number;
  documents: ClaimDocument[];
  status: Status;
  failures: number;
  thread_id: string | null;
  evaluation_id: number | null;
  decision: Decision | null;
  sign_off: SignOff | null;
  payment: Payment | null;
}

export interface Policy {
  policy_id: string;
  customer_id: string;
  plan: string;
  add_ons: string[];
  purchased_on: string;
  sold_through: string;
  trip: {
    destination: string;
    departs_on: string;
    returns_on: string;
    trip_cost: number;
  };
  travelers: string[];
  status: string;
}

export interface PreviousClaim {
  claim_id: string;
  filed_on: string;
  incident_date: string;
  claim_type: string;
  summary: string;
  outcome: string;
  amount_paid: number;
}

export interface Customer {
  customer_id: string;
  name: string;
  customer_since: string;
  previous_claims: PreviousClaim[];
}

export interface Handler {
  handler_id: string;
  name: string;
  role: string;
  can_approve_over_limit: boolean;
}

export interface Step {
  step_id: number;
  claim_id: string;
  thread_id: string;
  kind: StepKind;
  name: string;
  content: string;
  created_at: string;
}

export interface Instructions {
  claim: string;
}

export type RunStatus = "running" | "finished" | "stopped";

/** A claim in a run, with the time and cost of that run's work on it. */
export interface RunClaim extends ClaimSummary {
  started_at: string | null;
  seconds: number;
  cost: number;
}

export interface RunFacts {
  run_id: number;
  agents: number;
  model: string;
  effort: string | null;
  status: RunStatus;
  started_at: string;
  finished_at: string | null;
  seconds: number;
  cost: number;
}

export interface DispatchSummary {
  approved: number;
  declined: number;
  referred: number;
  awaiting_sign_off: { claim_id: string; payout: number }[];
  left_for_handler: string[];
  in_progress: string[];
  waiting: string[];
}

export interface Dispatch extends RunFacts {
  claims: RunClaim[];
  summary: DispatchSummary | null;
}

export const CLAIM_SETS = ["evaluation", "held_out"] as const;
export type ClaimSet = (typeof CLAIM_SETS)[number];

export interface Scores {
  decision_accuracy: number;
  accuracy: number;
  cost_of_mistakes: number;
  straight_through: number;
  cost_per_claim: number;
  seconds_per_claim: number;
}

export interface Evaluation extends RunFacts {
  claim_set: ClaimSet;
  tiny: boolean;
  claim_count: number;
  decided_count: number;
  scores: Scores | null;
}

export interface EvaluatedClaim extends RunClaim {
  copied_from: string;
  reason: string | null;
  handler_decision: DecisionKind;
  handler_payout: number;
  handler_reason: string;
  right: boolean;
  mistake_cost: number;
}

export interface EvaluationDetails extends Evaluation {
  claims: EvaluatedClaim[];
}

/** A path in the API, tagged with the type of its response. */
export type ApiPath<T> = string & { readonly response?: T };

export const paths = {
  claims: "/api/claims" as ApiPath<ClaimSummary[]>,
  claim: (id: string) => `/api/claims/${id}` as ApiPath<Claim>,
  steps: (id: string) => `/api/claims/${id}/steps` as ApiPath<Step[]>,
  signOff: (id: string) => `/api/claims/${id}/sign-off` as ApiPath<Claim>,
  policy: (id: string) => `/api/policies/${id}` as ApiPath<Policy>,
  customer: (id: string) => `/api/customers/${id}` as ApiPath<Customer>,
  evaluations: "/api/evaluations" as ApiPath<Evaluation[]>,
  evaluation: (id: string) =>
    `/api/evaluations/${id}` as ApiPath<EvaluationDetails>,
  requestEvaluation: "/api/agent/evaluations" as ApiPath<{ agents: number }>,
  requestDispatch: "/api/agent/dispatches" as ApiPath<{ agents: number }>,
  me: "/api/me" as ApiPath<Handler>,
  instructions: "/api/instructions" as ApiPath<Instructions>,
  currentDispatch: "/api/dispatches/current" as ApiPath<Dispatch | null>,
};

async function request<T>(apiPath: ApiPath<T>, init?: RequestInit): Promise<T> {
  const headers = new Headers(init?.headers);
  const token = await accessToken();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  const response = await fetch(apiPath, { ...init, headers });
  // A sign-in that is no longer valid goes back to the form, on the same page.
  if (response.status === 401) await signOut();
  if (!response.ok) {
    const body = (await response.json().catch(() => ({}))) as {
      detail?: unknown;
    };
    throw new Error(
      typeof body.detail === "string"
        ? body.detail
        : `The backend answered ${String(response.status)}`,
    );
  }
  return (await response.json()) as T;
}

export function getJson<T>(apiPath: ApiPath<T>): Promise<T> {
  return request(apiPath);
}

export function postJson<T>(apiPath: ApiPath<T>, body: unknown): Promise<T> {
  return request(apiPath, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}
