/** The words the dashboard shows for the codes the API returns. */
import type {
  ClaimSet,
  DecisionKind,
  Evaluation,
  RunStatus,
  Status,
} from "./api";

export const STATUS_LABELS: Record<Status, string> = {
  waiting: "Waiting",
  in_progress: "In progress",
  awaiting_sign_off: "Waiting for sign-off",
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
  "policy-wording": "Policy wording",
  "claims-manual": "Claims manual",
};

/** The agent's tools, by the name a step gives them. */
export const TOOL_LABELS: Partial<Record<string, string>> = {
  get_claim: "Read the claim",
  get_policy: "Read the policy",
  get_customer: "Read the customer's claim history",
  list_sections: "Looked up the contents",
  read_section: "Read a section",
  calculate_payout: "Worked out the payout",
  decide_claim: "Recorded the decision",
  pay_claim: "Paid the claim",
};
