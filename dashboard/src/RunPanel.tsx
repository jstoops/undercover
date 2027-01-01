import { Link } from "react-router";
import {
  paths,
  type Dispatch,
  type DispatchSummary,
  type RunClaim,
} from "./api";
import { DecisionBadge, RunBadge, StatusBadge } from "./Badges";
import { dateTime, duration, money, modelCost } from "./format";
import { StartRun } from "./StartRun";
import { WhyStopped } from "./WhyStopped";

function ClaimLink({ claimId }: Readonly<{ claimId: string }>) {
  return (
    <Link to={`/claims/${claimId}`} className="mono">
      {claimId}
    </Link>
  );
}

function ClaimList({
  title,
  claimIds,
}: Readonly<{ title: string; claimIds: string[] }>) {
  if (claimIds.length === 0) return null;
  return (
    <div>
      <dt>{title}</dt>
      <dd className="claim-links">
        {claimIds.map((claimId) => (
          <ClaimLink key={claimId} claimId={claimId} />
        ))}
      </dd>
    </div>
  );
}

function Summary({ summary }: Readonly<{ summary: DispatchSummary }>) {
  const held = summary.waiting_for_sign_off;
  return (
    <section className="run-summary" aria-labelledby="summary-heading">
      <h3 id="summary-heading">Summary</h3>
      <p>
        {summary.approved} approved, {summary.declined} declined and{" "}
        {summary.referred} referred.
      </p>
      <dl className="facts">
        {held.length > 0 && (
          <div>
            <dt>Payouts waiting for sign-off</dt>
            {held.map(({ claim_id, payout }) => (
              <dd key={claim_id}>
                <ClaimLink claimId={claim_id} />{" "}
                <span className="mono">{money(payout)}</span>
              </dd>
            ))}
          </div>
        )}
        <ClaimList
          title="Sent back to the agent"
          claimIds={summary.sent_back}
        />
        <ClaimList
          title="Left for a handler"
          claimIds={summary.left_for_handler}
        />
        <ClaimList title="Still in progress" claimIds={summary.in_progress} />
        <ClaimList title="Not started" claimIds={summary.waiting} />
      </dl>
    </section>
  );
}

function ClaimItem({ claim }: Readonly<{ claim: RunClaim }>) {
  return (
    <li>
      <ClaimLink claimId={claim.claim_id} />
      {claim.status === "decided" && claim.decision ? (
        <DecisionBadge decision={claim.decision} />
      ) : (
        <StatusBadge status={claim.status} />
      )}
    </li>
  );
}

function RunDetails({ run }: Readonly<{ run: Dispatch }>) {
  const settled = run.claims.filter(
    ({ status }) => !["waiting", "sent_back", "in_progress"].includes(status),
  );
  return (
    <>
      <p className="run-meta">
        Started <span className="mono">{dateTime(run.started_at)}</span>, up to{" "}
        {run.agents} at once, by version {run.version} of the claim agent
      </p>
      <WhyStopped run={run} />
      <dl className="facts">
        <div>
          <dt>Claims finished</dt>
          <dd className="mono">
            {settled.length} of {run.claims.length}
          </dd>
        </div>
        <div>
          <dt>Model cost</dt>
          <dd className="mono">{modelCost(run.cost)}</dd>
        </div>
        <div>
          <dt>Time</dt>
          <dd className="mono">{duration(run.seconds)}</dd>
        </div>
      </dl>
      <ol className="run-claims" aria-label="Claims in this dispatch">
        {run.claims.map((claim) => (
          <ClaimItem key={claim.claim_id} claim={claim} />
        ))}
      </ol>
      {run.summary && <Summary summary={run.summary} />}
    </>
  );
}

/** The latest dispatch, or null before the first, and the form for the next. */
export function RunPanel({
  run,
  reload,
}: Readonly<{ run: Dispatch | null | undefined; reload: () => void }>) {
  return (
    <section className="panel run" aria-labelledby="run-heading">
      <div className="run-header">
        <h2 id="run-heading">The latest dispatch</h2>
        {run && <RunBadge status={run.status} />}
      </div>
      <StartRun
        what="dispatch"
        path={paths.requestDispatch}
        onStarted={reload}
      />
      {run === null && (
        <p className="run-meta">
          The agent hasn't run yet. A dispatch works every claim that is
          waiting, sent back or in progress, oldest first.
        </p>
      )}
      {run && <RunDetails run={run} />}
    </section>
  );
}
