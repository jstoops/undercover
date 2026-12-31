import type { Step } from "./api";
import { contextUsed, fileLabel, provenance } from "./steps";

/** What the agent looked up in the context layer, and where each file comes from. */
export function ContextUsed({ steps }: Readonly<{ steps: Step[] }>) {
  const used = contextUsed(steps);
  return (
    <section className="panel" aria-labelledby="context-heading">
      <h2 id="context-heading">Context used</h2>
      {used.length === 0 && <p>Nothing yet.</p>}
      {used.map(({ source, items }) => (
        <div key={source.file} className="context-file">
          <h3>{fileLabel(source)}</h3>
          <p className="source">{provenance(source)}</p>
          <ul aria-label={fileLabel(source)}>
            {items.map((item) => (
              <li key={item}>{item}</li>
            ))}
          </ul>
        </div>
      ))}
    </section>
  );
}
