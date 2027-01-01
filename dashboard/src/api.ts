/** The backend's API: the shapes it returns, its paths, and calls to it. */
import { accessToken, signOut } from "./auth";

export const STATUSES = [
  "waiting",
  "in_progress",
  "waiting_for_sign_off",
  "sent_back",
  "decided",
  "left_for_handler",
] as const;
export type Status = (typeof STATUSES)[number];
export type DecisionKind = "approve" | "decline" | "refer";
export type StepKind =
  | "tool_call"
  | "tool_result"
  | "reply"
  | "error"
  | "check"
  | "lookup"
  | "memory_search"
  | "memory_save"
  | "refusal"
  | "sent_back";
/** What refused something the agent asked for. */
export type RefusedBy = "app" | "context" | "gateway" | "memory" | "tools";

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

/** How an approval's payout was worked out, line by line. */
export interface Calculation {
  lines: { step: string; amount: number }[];
  payout: number;
}

export interface Decision {
  decision: DecisionKind;
  payout: number;
  reason: string;
  section: string;
  approval_limit: number;
  held_for: "gateway" | null;
  decided_at: string;
  decided_by: string;
  manual_version: string;
  calculation: Calculation | null;
}

/** A decision that a handler sent back to the agent, with their note. */
export interface SentBack extends Decision {
  note: string;
  sent_back_by: string;
  sent_back_at: string;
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
  /** The decisions sent back before the current one, oldest first. */
  sent_back: SentBack[];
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

/** The platform's settings, by the names the API gives them. */
export interface Settings {
  approval_limit: number;
  accuracy_floor: number;
  grade_floor: number;
  accuracy_noise: number;
  grade_noise: number;
  cost_noise: number;
  seconds_noise: number;
  accuracy_tolerance: number;
  grade_tolerance: number;
  cost_tolerance: number;
  seconds_tolerance: number;
  round_limit: number;
  evaluation_agents: number;
}

export interface SettingChange {
  name: keyof Settings;
  before: number;
  value: number;
  changed_by: string;
  changed_at: string;
}

export interface PlatformSettings {
  values: Settings;
  changes: SettingChange[];
}

export interface AllowedModel {
  model: string;
  efforts: string[];
  price_in: number;
  price_out: number;
}

export interface ModelChoice {
  model: string;
  effort: string;
}

export type VersionStatus = "testing" | "kept" | "rolled_back" | "abandoned";

/** Who made a version of the configuration or of the recipe, and why. */
export interface VersionRecord {
  version: number;
  based_on: number | null;
  reason: string;
  proposed_by: string;
  approved_by: string | null;
  created_at: string;
}

export interface Version extends VersionRecord, ModelChoice {
  instructions: string;
  status: VersionStatus;
}

export interface DiffLine {
  kind: "added" | "removed" | "same";
  text: string;
}

export interface TextChange {
  compared_with: number;
  lines: DiffLine[];
}

export interface ConfigurationChange extends TextChange {
  before: ModelChoice;
  after: ModelChoice;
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
  version: number;
  model: string;
  effort: string;
  status: RunStatus;
  started_at: string;
  finished_at: string | null;
  /** Why it stopped before its claims did, or null. */
  why_stopped: string | null;
  seconds: number;
  cost: number;
}

export interface DispatchSummary {
  approved: number;
  declined: number;
  referred: number;
  waiting_for_sign_off: { claim_id: string; payout: number }[];
  sent_back: string[];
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

export type Letter = "F" | "C" | "B" | "A";

/** The judge's grade for how the agent explained one decision. */
export interface Grade {
  score: number;
  letter: Letter;
  /** How likely it is that the agent gave the handler's grounds. */
  same_grounds: number;
  /** How likely it is that the agent named the handler's section. */
  same_section: number;
  cost: number;
}

export interface Scores {
  decision_accuracy: number;
  accuracy: number;
  cost_of_mistakes: number;
  straight_through: number;
  /** The average grade, from 0 to 3, or null when no claim was graded. */
  grade: number | null;
  cost_per_claim: number;
  seconds_per_claim: number;
}

export interface Evaluation extends RunFacts {
  claim_set: ClaimSet;
  tiny: boolean;
  claim_count: number;
  decided_count: number;
  judge_cost: number;
  scores: Scores | null;
}

export interface EvaluatedClaim extends RunClaim {
  copied_from: string;
  section: string | null;
  reason: string | null;
  handler_decision: DecisionKind;
  handler_payout: number;
  handler_reason: string;
  handler_reference: string;
  grade: Grade | null;
  right: boolean;
  mistake_cost: number;
}

export interface EvaluationDetails extends Evaluation {
  claims: EvaluatedClaim[];
}

/** A version's average scores, over the evaluations its rounds ran. */
export interface VersionScores {
  version: number;
  evaluation: Scores | null;
  held_out: Scores | null;
  held_out_runs: number;
}

export type Stage =
  | "first_evaluations"
  | "improving"
  | "change_waiting"
  | "evaluations"
  | "recipe_waiting"
  | "finished"
  | "stopped";

export type ProposalKind = "change" | "recipe";
export type ProposalStatus = "waiting" | "approved" | "rejected" | "withdrawn";

export interface Proposal {
  proposal_id: number;
  kind: ProposalKind;
  reason: string;
  proposed_at: string;
  status: ProposalStatus;
  decided_by: string | null;
  decided_at: string | null;
  /** Why a handler rejected it, or null. */
  answer: string | null;
}

export interface WaitingProposal {
  proposal_id: number;
  kind: ProposalKind;
  reason: string;
  change: ConfigurationChange | TextChange;
}

export interface RoundCost {
  improver: number;
  evaluations: number;
  judge: number;
  total: number;
}

/** A round of improvement, with the settings as they were when it started. */
export interface Round {
  round_id: number;
  stage: Stage;
  /** Which of a version's three evaluations it is on, or null. */
  evaluation: number | null;
  recipe_version: number;
  base_version: number;
  settings: Settings;
  version: number | null;
  reason: string | null;
  scores_before: Scores | null;
  scores_after: Scores | null;
  kept: boolean | null;
  why: string | null;
  proposals: Proposal[];
  waiting: WaitingProposal | null;
  evaluations: { run_id: number }[];
  cost: RoundCost;
  started_by: string;
  started_at: string;
  finished_at: string | null;
  why_stopped: string | null;
}

/** A version of the recipe that the improver follows. */
export interface Recipe extends VersionRecord {
  recipe: string;
}

/** A path in the API, tagged with the type of its response. */
export type ApiPath<T> = string & { readonly response?: T };

export const paths = {
  claims: "/api/claims" as ApiPath<ClaimSummary[]>,
  claim: (id: string) => `/api/claims/${id}` as ApiPath<Claim>,
  steps: (id: string) => `/api/claims/${id}/steps` as ApiPath<Step[]>,
  signOff: (id: string) => `/api/claims/${id}/sign-off` as ApiPath<Claim>,
  sendBack: (id: string) => `/api/claims/${id}/send-back` as ApiPath<Claim>,
  policy: (id: string) => `/api/policies/${id}` as ApiPath<Policy>,
  customer: (id: string) => `/api/customers/${id}` as ApiPath<Customer>,
  evaluations: "/api/evaluations" as ApiPath<Evaluation[]>,
  evaluation: (id: string) =>
    `/api/evaluations/${id}` as ApiPath<EvaluationDetails>,
  requestEvaluation: "/api/agent/evaluations" as ApiPath<{ agents: number }>,
  requestDispatch: "/api/agent/dispatches" as ApiPath<{ agents: number }>,
  me: "/api/me" as ApiPath<Handler>,
  settings: "/api/settings" as ApiPath<PlatformSettings>,
  models: "/api/models" as ApiPath<AllowedModel[]>,
  versions: "/api/versions" as ApiPath<Version[]>,
  versionChange: (version: string) =>
    `/api/versions/${version}/change` as ApiPath<ConfigurationChange | null>,
  scores: "/api/scores" as ApiPath<VersionScores[]>,
  recipes: "/api/recipes" as ApiPath<Recipe[]>,
  recipeChange: (version: string) =>
    `/api/recipes/${version}/change` as ApiPath<TextChange | null>,
  rounds: "/api/rounds" as ApiPath<Round[]>,
  requestRound: "/api/agent/rounds" as ApiPath<unknown>,
  requestApproval: (id: number) =>
    `/api/agent/rounds/${String(id)}/approval` as ApiPath<unknown>,
  requestRejection: (id: number) =>
    `/api/agent/rounds/${String(id)}/rejection` as ApiPath<unknown>,
  stopRound: (id: number) =>
    `/api/rounds/${String(id)}/stop` as ApiPath<unknown>,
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

/** Send a handler's action: a POST for a new record, a PUT to change one. */
export function sendJson<T>(
  method: "POST" | "PUT",
  apiPath: ApiPath<T>,
  body: unknown,
): Promise<T> {
  return request(apiPath, {
    method,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}
