import type { Grade } from "./api";
import { gradeScore } from "./format";
import { LETTER_LABELS } from "./labels";

/** The judge gives each check a probability, shown as the likelier answer. */
function likely(probability: number) {
  return probability >= 0.5 ? "yes" : "no";
}

/** The judge's grade for one explanation: letter, score and the two checks. */
export function GradeView({ grade }: Readonly<{ grade: Grade | null }>) {
  if (!grade) return <span className="secondary">Not graded</span>;
  return (
    <div className="stack">
      <span
        className={`badge grade-${grade.letter}`}
        title={LETTER_LABELS[grade.letter]}
      >
        {grade.letter}
      </span>
      <span className="mono nowrap">{gradeScore(grade.score)} of 3</span>
      <span className="secondary nowrap">
        Same grounds: {likely(grade.same_grounds)}
      </span>
      <span className="secondary nowrap">
        Same section: {likely(grade.same_section)}
      </span>
    </div>
  );
}
