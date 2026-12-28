import type { Recipe, Round, Scores, VersionScores } from "./api";
import { change, settings } from "./fixtures";

export const before: Scores = {
  decision_accuracy: 0.8,
  accuracy: 0.72,
  cost_of_mistakes: 3000,
  straight_through: 0.6,
  grade: 1.6,
  cost_per_claim: 0.001,
  seconds_per_claim: 12,
};
const after: Scores = { ...before, accuracy: 0.88, grade: 1.9 };

export const scores: VersionScores[] = [
  { version: 1, evaluation: before, held_out: before, held_out_runs: 2 },
  { version: 2, evaluation: after, held_out: after, held_out_runs: 2 },
  {
    version: 3,
    evaluation: before,
    held_out: { ...before, accuracy: 0.64, grade: null },
    held_out_runs: 2,
  },
];

/** A round as it starts: its first evaluations, with nothing proposed yet. */
export const openRound: Round = {
  round_id: 2,
  stage: "first_evaluations",
  evaluation: 1,
  recipe_version: 1,
  base_version: 2,
  settings: settings.values,
  version: null,
  reason: null,
  scores_before: null,
  scores_after: null,
  kept: null,
  why: null,
  proposals: [],
  waiting: null,
  evaluations: [{ run_id: 7 }],
  cost: { improver: 0, evaluations: 0.02, judge: 0.001, total: 0.021 },
  started_by: "Dana Whitfield",
  started_at: "2026-12-28T11:00:00.000+00:00",
  finished_at: null,
  why_stopped: null,
};

export const proposed: Round = {
  ...openRound,
  stage: "change_waiting",
  evaluation: null,
  waiting: {
    proposal_id: 5,
    kind: "change",
    reason: "Our handlers refer a claim that lacks a document.",
    change,
  },
};

export const finishedRound: Round = {
  ...openRound,
  round_id: 1,
  stage: "finished",
  evaluation: null,
  base_version: 1,
  version: 2,
  reason: "Refer when a document is missing.",
  scores_before: before,
  scores_after: after,
  kept: true,
  why: "Accuracy rose from 72% to 88%, and nothing else got worse",
  proposals: [
    {
      proposal_id: 3,
      kind: "change",
      reason: "Decide faster.",
      proposed_at: "2026-12-28T09:30:00.000+00:00",
      status: "rejected",
      decided_by: "Dana Whitfield",
      decided_at: "2026-12-28T09:40:00.000+00:00",
      answer: "Quality comes first.",
    },
    {
      proposal_id: 4,
      kind: "recipe",
      reason: "Look at referrals first.",
      proposed_at: "2026-12-28T10:30:00.000+00:00",
      status: "withdrawn",
      decided_by: null,
      decided_at: null,
      answer: null,
    },
  ],
  evaluations: [{ run_id: 1 }, { run_id: 2 }],
  cost: { improver: 0.03, evaluations: 0.12, judge: 0.002, total: 0.152 },
  finished_at: "2026-12-28T10:40:00.000+00:00",
};

export const recipes: Recipe[] = [
  {
    version: 2,
    recipe: "# How to improve\n\nLook at referrals first.",
    based_on: 1,
    reason: "Referrals go wrong most often.",
    proposed_by: "The improver",
    approved_by: "Dana Whitfield",
    created_at: "2026-12-28T10:30:00.000+00:00",
  },
];
