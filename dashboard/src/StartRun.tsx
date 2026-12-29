import { useId, useState, type ReactNode } from "react";
import type { ApiPath } from "./api";
import { useSubmit } from "./useSubmit";

const MOST_AGENTS = 25;

interface Props {
  /** What the form starts, such as "dispatch". */
  what: string;
  path: ApiPath<unknown>;
  /** What the request holds besides the number of agents. */
  choices?: Record<string, unknown>;
  onStarted: () => void;
  children?: ReactNode;
}

/** The form that starts a run with a number of claim agents at once. */
export function StartRun({
  what,
  path,
  choices,
  onStarted,
  children,
}: Readonly<Props>) {
  const id = useId();
  const [agents, setAgents] = useState("3");
  const { busy, error, answer, submit } = useSubmit(path, onStarted);

  return (
    <form
      className="form"
      onSubmit={(event) => {
        event.preventDefault();
        void submit({ ...choices, agents: Number(agents) });
      }}
    >
      {children}
      <label htmlFor={id}>Claim agents at once</label>
      <input
        id={id}
        type="number"
        min={1}
        max={MOST_AGENTS}
        required
        value={agents}
        onChange={(event) => {
          setAgents(event.target.value);
        }}
      />
      <button type="submit" disabled={busy}>
        Start {what}
      </button>
      {answer !== undefined && (
        <p role="status">The agent has been asked to start.</p>
      )}
      {error && (
        <p role="alert" className="alert">
          {error}
        </p>
      )}
    </form>
  );
}
