import type { Scores } from "./api";
import { duration, gradeScore, modelCost, percent } from "./format";

const MEASURES: { title: string; show: (scores: Scores) => string }[] = [
  { title: "Accuracy", show: ({ accuracy }) => percent(accuracy) },
  {
    title: "Average grade, of 3",
    show: ({ grade }) => (grade === null ? "Not graded" : gradeScore(grade)),
  },
  {
    title: "Model cost per claim",
    show: ({ cost_per_claim }) => modelCost(cost_per_claim),
  },
  {
    title: "Time per claim",
    show: ({ seconds_per_claim }) => duration(seconds_per_claim),
  },
];

/** The held-out scores that decided a round, before and after its change. */
export function ScoreTable({
  before,
  after,
}: Readonly<{ before: Scores | null; after: Scores | null }>) {
  return (
    <div className="table-scroll">
      <table className="score-table">
        <caption>Held-out scores</caption>
        <thead>
          <tr>
            <th scope="col">Measure</th>
            <th scope="col" className="number">
              Before
            </th>
            <th scope="col" className="number">
              After
            </th>
          </tr>
        </thead>
        <tbody>
          {MEASURES.map(({ title, show }) => (
            <tr key={title}>
              <th scope="row">{title}</th>
              <td className="number">{before ? show(before) : "None"}</td>
              <td className="number">{after ? show(after) : "Not tested"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
