import { useParams } from "react-router";
import { paths } from "./api";
import { StatusBadge } from "./Badges";
import { ClaimDetails, CustomerPanel, PolicyPanel } from "./ClaimDetails";
import { DecisionPanel } from "./DecisionPanel";
import { humanize } from "./format";
import { PageHeader } from "./PageHeader";
import { PageState } from "./PageState";
import { SectionsRead } from "./SectionsRead";
import { StepList } from "./StepList";
import { useApi } from "./useApi";

export function ClaimPage() {
  const { claimId = "" } = useParams();
  const { data: claim, error, reload } = useApi(paths.claim(claimId));
  const { data: steps, error: stepsError } = useApi(paths.steps(claimId));
  const { data: policy } = useApi(
    claim ? paths.policy(claim.policy_id) : null,
    false,
  );
  const { data: customer } = useApi(
    claim ? paths.customer(claim.customer_id) : null,
    false,
  );

  const loaded =
    claim !== undefined && (steps !== undefined || stepsError !== undefined);
  const evaluation = claim?.evaluation_id;

  return (
    <section>
      <PageHeader
        title={<span className="mono">{claimId}</span>}
        purpose="What the customer sent, what the agent decided and every step it took to get there."
        back={
          evaluation
            ? {
                to: `/scoreboard/${String(evaluation)}`,
                label: `Back to evaluation ${String(evaluation)}`,
              }
            : { to: "/", label: "Back to the queue" }
        }
      >
        {claim && <StatusBadge status={claim.status} />}
      </PageHeader>
      <PageState what="This claim" error={error} loaded={loaded} />
      {loaded && (
        <>
          <p className="claim-summary">
            <span className="eyebrow">{humanize(claim.claim_type)}</span>
            {claim.summary}
          </p>
          {claim.evaluation_id && (
            <p>
              This is a copy made for evaluation {claim.evaluation_id}. It isn't
              in the queue, and nobody signs it off.
            </p>
          )}
          <div className="claim-grid">
            <div className="claim-side">
              <DecisionPanel claim={claim} onSignedOff={reload} />
              <SectionsRead steps={steps ?? []} />
              <StepList steps={steps ?? []} />
            </div>
            <div className="claim-main">
              <ClaimDetails claim={claim} />
              {policy && <PolicyPanel policy={policy} />}
              {customer && <CustomerPanel customer={customer} />}
            </div>
          </div>
        </>
      )}
    </section>
  );
}
