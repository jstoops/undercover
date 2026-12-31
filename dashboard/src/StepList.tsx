import type { RefusedBy, Step } from "./api";
import { time } from "./format";
import { REFUSED_BY_LABELS, TOOL_LABELS } from "./labels";
import { documentName, field, parse, toolName } from "./steps";

/** A tool in plain words. */
function toolLabel(step: Step): string {
  const tool = toolName(step.name);
  return TOOL_LABELS[tool] ?? tool;
}

/** A tool call in plain words, naming what a lookup asked for. */
function callLabel(step: Step, value: unknown): string {
  const tool = toolName(step.name);
  if (tool === "search_documents")
    return `Searched the documents for '${String(field(value, "query"))}'`;
  if (tool === "read_section")
    return `Read the ${documentName(field(value, "document")).toLowerCase()}, section ${String(field(value, "number"))}`;
  return toolLabel(step);
}

/** Who refused what, and why. */
function Refusal({ step, value }: Readonly<{ step: Step; value: unknown }>) {
  const by = field(value, "refused_by") as RefusedBy;
  return (
    <div>
      <p className="step-error">
        Refused by {REFUSED_BY_LABELS[by]}: {toolLabel(step)}
      </p>
      <p className="step-reply">{String(field(value, "detail"))}</p>
    </div>
  );
}

/** What the security check found, with its reason when it found an instruction. */
function SecurityCheck({ found }: Readonly<{ found: unknown }>) {
  if (field(found, "instructions_found") !== true)
    return (
      <p className="step-label step-check">
        Security check: no instructions found
      </p>
    );
  return (
    <div>
      <p className="step-error">Security check: instructions found</p>
      <p className="step-reply">{String(field(found, "reason"))}</p>
    </div>
  );
}

function StepItem({ step }: Readonly<{ step: Step }>) {
  const value = parse(step.content);
  const shown =
    typeof value === "string" ? value : JSON.stringify(value, null, 2);

  return (
    <li className={`step step-${step.kind}`}>
      <span className="step-time mono">{time(step.created_at)}</span>
      {step.kind === "reply" && (
        <div>
          <span className="step-label">The agent said</span>
          <p className="step-reply">{step.content}</p>
        </div>
      )}
      {step.kind === "check" && <SecurityCheck found={value} />}
      {step.kind === "refusal" && <Refusal step={step} value={value} />}
      {step.kind === "error" && (
        <p className="step-error">Failed: {step.content}</p>
      )}
      {(step.kind === "tool_call" ||
        step.kind === "tool_result" ||
        step.kind === "lookup") && (
        <details>
          <summary>
            {step.kind === "tool_call"
              ? callLabel(step, value)
              : `Result: ${toolLabel(step)}`}
          </summary>
          <pre>{shown}</pre>
        </details>
      )}
    </li>
  );
}

export function StepList({ steps }: Readonly<{ steps: Step[] }>) {
  return (
    <section className="panel" aria-labelledby="steps-heading">
      <h2 id="steps-heading">The agent's steps</h2>
      {steps.length === 0 ? (
        <p>No steps yet.</p>
      ) : (
        <ol className="steps" aria-label="Steps">
          {steps.map((step) => (
            <StepItem key={step.step_id} step={step} />
          ))}
        </ol>
      )}
    </section>
  );
}
