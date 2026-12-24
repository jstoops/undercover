import Markdown from "react-markdown";
import { paths } from "./api";
import { useApi } from "./useApi";

/** The page has its own h1 and h2, so the instructions' headings start at h3. */
const HEADINGS = { h1: "h3", h2: "h4", h3: "h5" } as const;

export function InstructionsPage() {
  const { data, error } = useApi(paths.instructions, false);

  return (
    <section>
      <h1>The agent's instructions</h1>
      <p className="lead">
        What the UnderCover Agent is told about each claim, word for word. It
        looks up the sections of the policy wording and the claims manual it
        needs. The instructions are read only.
      </p>
      {error && (
        <p role="alert" className="alert">
          The instructions could not be loaded: {error}
        </p>
      )}
      {data && (
        <section aria-labelledby="claim-heading">
          <h2 id="claim-heading">Working a claim</h2>
          <div className="panel instructions">
            <Markdown components={HEADINGS}>{data.claim}</Markdown>
          </div>
        </section>
      )}
    </section>
  );
}
