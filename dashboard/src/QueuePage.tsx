import { useState } from "react";
import { Link } from "react-router";
import { STATUSES, paths, type Status } from "./api";
import { DecisionBadge, StatusBadge } from "./Badges";
import { date, humanize, money } from "./format";
import { STATUS_LABELS } from "./labels";
import { PageHeader } from "./PageHeader";
import { PageState } from "./PageState";
import { RunPanel } from "./RunPanel";
import { useApi } from "./useApi";

export function QueuePage() {
  const { data: claims, error } = useApi(paths.claims);
  const dispatch = useApi(paths.currentDispatch);
  // The page appears whole, so the queue doesn't move as the dispatch loads.
  const loaded =
    claims !== undefined &&
    (dispatch.data !== undefined || dispatch.error !== undefined);
  const [filter, setFilter] = useState<Status | null>(null);
  const shown = (claims ?? []).filter(
    (claim) => filter === null || claim.status === filter,
  );

  return (
    <section>
      <PageHeader
        title="Claims queue"
        purpose="Every claim our customers have sent, where it stands and what the agent decided. Start a dispatch to have the agent work the claims that are waiting."
      />
      <PageState what="The queue" error={error} loaded={loaded} />
      {loaded && (
        <>
          <RunPanel run={dispatch.data} reload={dispatch.reload} />
          <div className="counts" role="group" aria-label="Claims by status">
            {STATUSES.map((status) => (
              <button
                key={status}
                type="button"
                className={`count status-${status}`}
                aria-pressed={filter === status}
                onClick={() => {
                  setFilter(filter === status ? null : status);
                }}
              >
                <span className="count-label">{STATUS_LABELS[status]}</span>{" "}
                <span className="count-number">
                  {claims.filter((claim) => claim.status === status).length}
                </span>
              </button>
            ))}
          </div>
          <div className="panel table-panel">
            <table>
              <thead>
                <tr>
                  <th scope="col">Claim</th>
                  <th scope="col">Customer</th>
                  <th scope="col">What happened</th>
                  <th scope="col" className="number">
                    Claimed
                  </th>
                  <th scope="col">Status and decision</th>
                </tr>
              </thead>
              <tbody>
                {shown.map((claim) => (
                  <tr key={claim.claim_id}>
                    <td className="nowrap">
                      <Link to={`/claims/${claim.claim_id}`} className="mono">
                        {claim.claim_id}
                      </Link>
                      <span className="secondary mono">
                        {date(claim.submitted_on)}
                      </span>
                    </td>
                    <td>{claim.customer_name}</td>
                    <td>
                      <span className="eyebrow">
                        {humanize(claim.claim_type)}
                      </span>
                      {claim.summary}
                    </td>
                    <td className="number">{money(claim.amount_claimed)}</td>
                    <td>
                      <div className="stack">
                        <StatusBadge status={claim.status} />
                        {claim.decision && (
                          <span className="nowrap">
                            <DecisionBadge decision={claim.decision} />
                            {claim.decision === "approve" &&
                              claim.payout !== null && (
                                <span className="mono payout">
                                  {money(claim.payout)}
                                </span>
                              )}
                          </span>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
                {shown.length === 0 && (
                  <tr>
                    <td colSpan={5}>
                      {filter === null
                        ? "There are no claims yet. A claim appears here once a customer sends it."
                        : "No claim is in this state. Click its count again to see them all."}
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </>
      )}
    </section>
  );
}
