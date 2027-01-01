import type { RefusedBy, Step } from "./api";
import { time } from "./format";
import { REFUSED_BY_LABELS } from "./labels";
import {
  callLabel,
  field,
  fileLabel,
  lookups,
  parse,
  provenance,
  toolLabel,
} from "./steps";

/** A tool's name as the agent's route gives it, such as the Gateway's. */
function ToolName({ step }: Readonly<{ step: Step }>) {
  return <span className="mono tool-name">{step.name}</span>;
}

/** Who refused what, and why. */
function Refusal({ step, value }: Readonly<{ step: Step; value: unknown }>) {
  const by = field(value, "refused_by") as RefusedBy;
  return (
    <div>
      <p className="step-error">
        Refused by {REFUSED_BY_LABELS[by]}: {toolLabel(step.name)}{" "}
        <ToolName step={step} />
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

/** What a search of the customer's memory found. */
function Remembered({ value }: Readonly<{ value: unknown }>) {
  const memories = field(field(value, "found"), "memories") as string[];
  return (
    <div>
      <p className="step-label">
        {memories.length === 0
          ? "Nothing found in the memory of this customer"
          : "Found in the memory of this customer"}
      </p>
      {memories.map((memory) => (
        <p key={memory} className="step-reply">
          {memory}
        </p>
      ))}
    </div>
  );
}

/** What the agent saved to the customer's memory: the claim and its decision. */
function Saved({ value }: Readonly<{ value: unknown }>) {
  return (
    <div>
      <p className="step-label">Saved to the memory of this customer</p>
      <p className="step-reply">{String(field(value, "claim"))}</p>
      <p className="step-reply">{String(field(value, "decision"))}</p>
    </div>
  );
}

/** A tool call or its result, whose JSON opens beneath it. */
function ToolStep({ step, value }: Readonly<{ step: Step; value: unknown }>) {
  const shown =
    typeof value === "string" ? value : JSON.stringify(value, null, 2);
  return (
    <div>
      <details>
        <summary>
          {step.kind === "tool_call"
            ? callLabel(step)
            : `Result: ${toolLabel(step.name)}`}{" "}
          <ToolName step={step} />
        </summary>
        <pre>{shown}</pre>
      </details>
      {step.kind === "lookup" &&
        lookups(step).map(({ source, what }) => (
          <p key={source.file} className="source">
            <strong>
              {fileLabel(source)}, {what}
            </strong>
            <br />
            {provenance(source)}
          </p>
        ))}
    </div>
  );
}

/** What a handler asked the agent to look at again. */
function Note({ step }: Readonly<{ step: Step }>) {
  return (
    <div>
      <span className="step-label">{step.name} sent the decision back</span>
      <p className="step-reply">{step.content}</p>
    </div>
  );
}

function StepContent({ step }: Readonly<{ step: Step }>) {
  const value = parse(step.content);
  switch (step.kind) {
    case "reply":
      return (
        <div>
          <span className="step-label">The agent said</span>
          <p className="step-reply">{step.content}</p>
        </div>
      );
    case "sent_back":
      return <Note step={step} />;
    case "check":
      return <SecurityCheck found={value} />;
    case "refusal":
      return <Refusal step={step} value={value} />;
    case "error":
      return <p className="step-error">Failed: {step.content}</p>;
    case "memory_search":
      return <Remembered value={value} />;
    case "memory_save":
      return <Saved value={value} />;
    default:
      return <ToolStep step={step} value={value} />;
  }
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
            <li key={step.step_id} className={`step step-${step.kind}`}>
              <span className="step-time mono">{time(step.created_at)}</span>
              <StepContent step={step} />
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}
