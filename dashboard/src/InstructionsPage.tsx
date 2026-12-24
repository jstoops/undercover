import Markdown from "react-markdown";
import { paths } from "./api";
import { useApi } from "./useApi";

/** The page has its own h1 and h2, so the instructions' headings start at h3. */
const HEADINGS = { h1: "h3", h2: "h4", h3: "h5" } as const;

function InstructionSet({
  id,
  title,
  text,
}: Readonly<{ id: string; title: string; text: string }>) {
  return (
    <section aria-labelledby={id}>
      <h2 id={id}>{title}</h2>
      <div className="panel instructions">
        <Markdown components={HEADINGS}>{text}</Markdown>
      </div>
    </section>
  );
}

export function InstructionsPage() {
  const { data, error } = useApi(paths.instructions, false);

  return (
    <section>
      <h1>The agent's instructions</h1>
      <p className="lead">
        What the UnderCover Agent is told, word for word. The queue agent runs
        the queue and hands each claim to a claim agent, which looks up the
        sections of the policy wording and the claims manual it needs. The
        instructions are read only.
      </p>
      {error && (
        <p role="alert" className="alert">
          The instructions could not be loaded: {error}
        </p>
      )}
      {data && (
        <>
          <InstructionSet
            id="queue-heading"
            title="Running the queue"
            text={data.queue}
          />
          <InstructionSet
            id="claim-heading"
            title="Working a claim"
            text={data.claim}
          />
        </>
      )}
    </section>
  );
}
