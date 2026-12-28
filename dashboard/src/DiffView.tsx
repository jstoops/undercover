import type { DiffLine, ModelChoice, TextChange } from "./api";
import { DIFF_LABELS } from "./labels";

const SIGNS = { added: "+", removed: "−", same: " " } as const;

function Line({ line }: Readonly<{ line: DiffLine }>) {
  return (
    <li className={`diff-line diff-${line.kind}`}>
      <span className="diff-sign" aria-hidden="true">
        {SIGNS[line.kind]}
      </span>
      {line.kind !== "same" && (
        <span className="visually-hidden">{DIFF_LABELS[line.kind]}: </span>
      )}
      <span>{line.text}</span>
    </li>
  );
}

function count(lines: DiffLine[], kind: DiffLine["kind"]) {
  return lines.filter((line) => line.kind === kind).length;
}

/** What a version or a recipe changed, line by line, from the one before it. */
export function DiffView({
  change,
  what,
}: Readonly<{ change: TextChange; what: string }>) {
  const { lines } = change;
  return (
    <figure className="diff">
      <figcaption>
        {what} compared with version {change.compared_with}:{" "}
        <span className="diff-count diff-added">
          {count(lines, "added")} added
        </span>{" "}
        <span className="diff-count diff-removed">
          {count(lines, "removed")} removed
        </span>
      </figcaption>
      <ol aria-label={`Changes to the ${what.toLowerCase()}`}>
        {lines.map((line, index) => (
          <Line key={index} line={line} />
        ))}
      </ol>
    </figure>
  );
}

/** A choice of model, such as "openai/gpt-6-luna at low". */
export function ModelName({ choice }: Readonly<{ choice: ModelChoice }>) {
  return (
    <span className="mono">
      {choice.model} at {choice.effort}
    </span>
  );
}

/** The model and the effort before and after a change. */
export function ModelChange({
  before,
  after,
}: Readonly<{ before: ModelChoice; after: ModelChoice }>) {
  const same = before.model === after.model && before.effort === after.effort;
  return (
    <dl className="facts wide">
      <div>
        <dt>Model and effort before</dt>
        <dd>
          <ModelName choice={before} />
        </dd>
      </div>
      <div>
        <dt>Model and effort after</dt>
        <dd>
          <ModelName choice={after} />
          {same && " (no change)"}
        </dd>
      </div>
    </dl>
  );
}
