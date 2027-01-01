/** The words the dashboard shows for the codes the API returns. */
import type {
  ClaimSet,
  DecisionKind,
  DiffLine,
  Evaluation,
  Letter,
  ProposalKind,
  ProposalStatus,
  RefusedBy,
  RunStatus,
  Settings,
  Stage,
  Status,
  VersionStatus,
} from "./api";
import type { Theme } from "./theme";

export const STATUS_LABELS: Record<Status, string> = {
  waiting: "Waiting",
  in_progress: "In progress",
  waiting_for_sign_off: "Waiting for sign-off",
  sent_back: "Sent back",
  decided: "Decided",
  left_for_handler: "Left for a handler",
};

export const DECISION_LABELS: Record<DecisionKind, string> = {
  approve: "Approved",
  decline: "Declined",
  refer: "Referred",
};

export const CLAIM_SET_LABELS: Record<ClaimSet, string> = {
  evaluation: "Evaluation set",
  held_out: "Held-out set",
};

/** What an evaluation worked, such as "Held-out set, tiny claims". */
export function claimsWorked(evaluation: Evaluation): string {
  const set = CLAIM_SET_LABELS[evaluation.claim_set];
  return evaluation.tiny ? `${set}, tiny claims` : set;
}

export const RUN_LABELS: Record<RunStatus, string> = {
  running: "Running",
  finished: "Finished",
  stopped: "Stopped",
};

/** The documents the agent looks up, by the name a step gives them. */
export const DOCUMENT_NAMES: Partial<Record<string, string>> = {
  policy_wording: "Policy wording",
  claims_manual: "Claims manual",
};

/** Data governance's files in the context layer, by the name a source gives them. */
export const FILE_LABELS: Partial<Record<string, string>> = {
  "data_dictionary.yaml": "Data dictionary",
  "glossary.yaml": "Glossary",
  "plans.yaml": "Plans",
  "claim_rules.yaml": "Claim rules",
  "reference_data.yaml": "Reference data",
  "policy_wording.md": "Policy wording",
  "claims_manual.md": "Claims manual",
};

/** The agent's tools, by the name a step gives them. */
export const TOOL_LABELS: Partial<Record<string, string>> = {
  get_claim: "Read the claim",
  get_policy: "Read the policy",
  get_claim_history: "Read the customer's claim history",
  lookup_term: "Looked up a term",
  describe_fields: "Read what a record's fields mean",
  get_plan: "Read a plan",
  get_claim_rules: "Read the claim rules",
  search_reference_data: "Searched the reference data",
  search_documents: "Searched the documents",
  read_section: "Read a section",
  search_memory: "Searched the memory of this customer",
  calculate_payout: "Worked out the payout",
  record_decision: "Recorded the decision",
  pay_claim: "Paid the claim",
};

/** Who refused something the agent asked for. */
export const REFUSED_BY_LABELS: Record<RefusedBy, string> = {
  app: "the app",
  context: "the context layer",
  gateway: "the Gateway",
  memory: "the memory",
  tools: "the agent's own tools",
};

/** Where a version stands once it isn't the current one. */
export const VERSION_LABELS: Record<VersionStatus, string> = {
  testing: "Being tested",
  kept: "Earlier version",
  rolled_back: "Rolled back",
  abandoned: "Not finished",
};

export const DIFF_LABELS: Record<DiffLine["kind"], string> = {
  added: "Added",
  removed: "Removed",
  same: "Unchanged",
};

export const SETTING_LABELS: Record<keyof Settings, string> = {
  approval_limit: "Approval limit",
  accuracy_floor: "Lowest accuracy",
  grade_floor: "Lowest grade",
  accuracy_noise: "Noise in accuracy",
  grade_noise: "Noise in the grade",
  cost_noise: "Noise in cost per claim",
  seconds_noise: "Noise in time per claim",
  accuracy_tolerance: "Tolerance on accuracy",
  grade_tolerance: "Tolerance on the grade",
  cost_tolerance: "Tolerance on cost per claim",
  seconds_tolerance: "Tolerance on time per claim",
  round_limit: "Spending limit for a round",
  evaluation_agents: "Claim agents at once",
};

export const THEME_LABELS: Record<Theme, string> = {
  system: "Same as the computer",
  light: "Light",
  dark: "Dark",
};

/** What each of the judge's letters means, beside the handler's reason. */
export const LETTER_LABELS: Record<Letter, string> = {
  A: "The handler's grounds and section, clearly better expressed",
  B: "The same grounds and section as the handler",
  C: "Partly the same as the handler",
  F: "Different grounds from the handler, or no decision",
};

export const STAGE_LABELS: Record<Stage, string> = {
  first_evaluations: "First evaluations",
  improving: "The improver is working",
  change_waiting: "A change waits for approval",
  evaluations: "Evaluations",
  recipe_waiting: "A recipe waits for approval",
  finished: "Finished",
  stopped: "Stopped",
};

export const PROPOSAL_LABELS: Record<ProposalKind, string> = {
  change: "Change to the agent",
  recipe: "Change to the recipe",
};

export const ANSWER_LABELS: Record<ProposalStatus, string> = {
  waiting: "Waiting",
  approved: "Approved",
  rejected: "Rejected",
  withdrawn: "Withdrawn",
};
