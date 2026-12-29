/** Where a round has got to, in words and as a row of steps. */
import type { Round } from "./api";
import { STAGE_LABELS } from "./labels";

const EVALUATIONS = 3;

export const STEPS = [
  "First evaluations",
  "Improver proposes",
  "Change for approval",
  "New version tested",
  "Verdict",
  "Recipe for approval",
  "Finished",
] as const;

export function isOpen(round: Round): boolean {
  return round.stage !== "finished" && round.stage !== "stopped";
}

/** The stage in words, such as "Evaluations: 2 of 3". */
export function stageText({ stage, evaluation }: Round): string {
  const label = STAGE_LABELS[stage];
  return evaluation === null
    ? label
    : `${label}: ${String(evaluation)} of ${String(EVALUATIONS)}`;
}

/** Which step an open round is on, counted from 0. */
export function currentStep({ stage, version, kept }: Round): number {
  if (stage === "first_evaluations") return 0;
  if (stage === "change_waiting") return 2;
  if (stage === "evaluations") return 3;
  if (stage === "improving" && version === null) return 1;
  if (stage === "improving" && kept === null) return 3;
  return stage === "finished" ? STEPS.length : 5;
}
