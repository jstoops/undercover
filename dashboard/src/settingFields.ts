/** How each setting is shown and typed: its unit, and the range the API takes. */
import type { Settings } from "./api";
import { gradeScore, money } from "./format";

interface Field {
  /** What follows the number in the form. */
  unit: string;
  /** How many of the unit make 1 as the API counts it. */
  scale: number;
  max: number;
  min?: number;
  step: number;
  show: (value: number) => string;
}

const dollars = { unit: "US dollars", scale: 1, step: 0.01, show: money };
const points = {
  unit: "%",
  scale: 100,
  step: 0.1,
  show: (value: number) => `${String(rounded(value * 100))}%`,
};
const grade = { unit: "of 3", scale: 1, max: 3, step: 0.01, show: gradeScore };

export const FIELDS: Record<keyof Settings, Field> = {
  approval_limit: { ...dollars, max: 1_000_000 },
  accuracy_floor: { ...points, max: 100 },
  grade_floor: grade,
  accuracy_noise: { ...points, max: 100 },
  grade_noise: grade,
  cost_noise: { ...points, max: 100 },
  seconds_noise: { ...points, max: 100 },
  accuracy_tolerance: { ...points, max: 100 },
  grade_tolerance: grade,
  cost_tolerance: { ...points, max: 1000 },
  seconds_tolerance: { ...points, max: 1000 },
  round_limit: { ...dollars, min: 0.01, max: 100 },
  evaluation_agents: {
    unit: "agents",
    scale: 1,
    min: 1,
    max: 25,
    step: 1,
    show: String,
  },
};

/** Drop the last digits that arithmetic adds, such as in 0.07 times 100. */
function rounded(value: number): number {
  return Number(value.toFixed(6));
}

/** A setting's value as the form shows it. */
export function typed(name: keyof Settings, value: number): string {
  return String(rounded(value * FIELDS[name].scale));
}

/** What a handler typed, as the API takes it. */
export function parsed(name: keyof Settings, text: string): number {
  return rounded(Number(text) / FIELDS[name].scale);
}
