import { Link } from "react-router";
import { paths, type Run } from "./api";
import { StatusBadge } from "./Badges";
import { dateTime } from "./format";
import { RUN_LABELS } from "./labels";
import { useApi } from "./useApi";

function RunDetails({ run }: Readonly<{ run: Run }>) {
  return (
    <>
      <p className="run-meta">
        Started <span className="mono">{dateTime(run.started_at)}</span>, up to{" "}
        {run.agents} at once
      </p>
      <ol className="run-claims" aria-label="Claims in this dispatch">
        {run.claims.map((claim) => (
          <li key={claim.claim_id}>
            <StatusBadge status={claim.status} />
            <Link to={`/claims/${claim.claim_id}`} className="mono">
              {claim.claim_id}
            </Link>
          </li>
        ))}
      </ol>
    </>
  );
}

export function RunPanel() {
  const { data: run } = useApi(paths.currentDispatch);
  return (
    <section className="panel run" aria-labelledby="run-heading">
      <div className="run-header">
        <h2 id="run-heading">The latest dispatch</h2>
        {run && (
          <span className={`badge run-${run.status}`}>
            {RUN_LABELS[run.status]}
          </span>
        )}
      </div>
      {run === null && <p>The agent hasn't run yet.</p>}
      {run && <RunDetails run={run} />}
    </section>
  );
}
