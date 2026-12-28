import type { Evaluation, Scores } from "./api";
import {
  dateTime,
  duration,
  gradeScore,
  modelCost,
  money,
  percent,
} from "./format";
import { WhyStopped } from "./WhyStopped";

const MEASURES: { title: string; show: (scores: Scores) => string }[] = [
  {
    title: "Decision accuracy",
    show: (scores) => percent(scores.decision_accuracy),
  },
  { title: "Accuracy", show: (scores) => percent(scores.accuracy) },
  {
    title: "Cost of mistakes",
    show: (scores) => money(scores.cost_of_mistakes),
  },
  {
    title: "Straight through",
    show: (scores) => percent(scores.straight_through),
  },
  {
    title: "Average grade",
    show: ({ grade }) =>
      grade === null ? "Not graded" : `${gradeScore(grade)} of 3`,
  },
  {
    title: "Model cost per claim",
    show: (scores) => modelCost(scores.cost_per_claim),
  },
  {
    title: "Time per claim",
    show: (scores) => duration(scores.seconds_per_claim),
  },
];

function Fact({ title, value }: Readonly<{ title: string; value: string }>) {
  return (
    <div>
      <dt>{title}</dt>
      <dd className="mono">{value}</dd>
    </div>
  );
}

/** What an evaluation ran with, how far it got and its measures. */
export function EvaluationFacts({
  evaluation,
}: Readonly<{ evaluation: Evaluation }>) {
  const { scores } = evaluation;
  return (
    <>
      <p className="run-meta">
        Started <span className="mono">{dateTime(evaluation.started_at)}</span>,
        up to {evaluation.agents} at once, by version {evaluation.version} on{" "}
        <span className="mono">{evaluation.model}</span>. Reasoning effort:{" "}
        {evaluation.effort}. Decided {evaluation.decided_count} of{" "}
        {evaluation.claim_count} claims.
      </p>
      <WhyStopped run={evaluation} />
      <dl className="facts measures">
        {scores &&
          MEASURES.map(({ title, show }) => (
            <Fact key={title} title={title} value={show(scores)} />
          ))}
        {scores && (
          <Fact title="Judge's cost" value={modelCost(evaluation.judge_cost)} />
        )}
        <Fact title="Whole run" value={duration(evaluation.seconds)} />
      </dl>
    </>
  );
}
