import { useState } from "react";
import { Link, useParams } from "react-router";
import {
  paths,
  type DecisionKind,
  type EvaluatedClaim,
  type EvaluationDetails,
} from "./api";
import { DecisionBadge, RunBadge, StatusBadge } from "./Badges";
import { EvaluationFacts } from "./EvaluationFacts";
import { duration, modelCost, money } from "./format";
import { GradeView } from "./GradeView";
import { claimsWorked } from "./labels";
import { PageHeader } from "./PageHeader";
import { PageState } from "./PageState";
import { useApi } from "./useApi";

function Answer({
  decision,
  payout,
  reason,
  section,
}: Readonly<{
  decision: DecisionKind;
  payout: number | null;
  reason: string | null;
  section: string | null;
}>) {
  return (
    <>
      <span className="nowrap">
        <DecisionBadge decision={decision} />
        {decision === "approve" && payout !== null && (
          <span className="mono payout">{money(payout)}</span>
        )}
      </span>
      <p className="reason">{reason}</p>
      {section && <p className="secondary">{section}</p>}
    </>
  );
}

function Result({ claim }: Readonly<{ claim: EvaluatedClaim }>) {
  if (claim.right) return <span className="badge result-right">Right</span>;
  return (
    <div className="stack">
      <span className="badge result-miss">Miss</span>
      <span className="secondary">Cost of mistake</span>
      <span className="mono">{money(claim.mistake_cost)}</span>
    </div>
  );
}

/** A claim counts once it is decided, and an undecided one once the run ends. */
function isScored(evaluation: EvaluationDetails, claim: EvaluatedClaim) {
  return claim.decision !== null || evaluation.status !== "running";
}

function ClaimRow({
  claim,
  scored,
}: Readonly<{ claim: EvaluatedClaim; scored: boolean }>) {
  return (
    <tr className={scored && !claim.right ? "miss" : undefined}>
      <td>
        <Link to={`/claims/${claim.claim_id}`} className="mono">
          {claim.claim_id}
        </Link>
        <span className="secondary nowrap">
          Copy of <span className="mono">{claim.copied_from}</span>
        </span>
        {claim.summary}
      </td>
      <td>{scored && <Result claim={claim} />}</td>
      <td>
        {claim.decision ? (
          <Answer
            decision={claim.decision}
            payout={claim.payout}
            reason={claim.reason}
            section={claim.policy_section}
          />
        ) : (
          <StatusBadge status={claim.status} />
        )}
      </td>
      <td>
        <Answer
          decision={claim.handler_decision}
          payout={claim.handler_payout}
          reason={claim.handler_reason}
          section={claim.handler_reference}
        />
      </td>
      <td>{scored && <GradeView grade={claim.grade} />}</td>
      <td className="number">{modelCost(claim.cost)}</td>
      <td className="number">{duration(claim.seconds)}</td>
    </tr>
  );
}

function ClaimTable({
  evaluation,
}: Readonly<{ evaluation: EvaluationDetails }>) {
  const [missesOnly, setMissesOnly] = useState(false);
  const misses = evaluation.claims.filter(
    (claim) => isScored(evaluation, claim) && !claim.right,
  );
  return (
    <>
      <button
        type="button"
        className="toggle"
        aria-pressed={missesOnly}
        onClick={() => {
          setMissesOnly(!missesOnly);
        }}
      >
        Show only the misses ({misses.length})
      </button>
      <div className="panel table-panel">
        <table className="evaluated">
          <thead>
            <tr>
              <th scope="col">Claim</th>
              <th scope="col">Result</th>
              <th scope="col">The agent</th>
              <th scope="col">The handler</th>
              <th scope="col">Grade</th>
              <th scope="col" className="number">
                Model cost
              </th>
              <th scope="col" className="number">
                Time
              </th>
            </tr>
          </thead>
          <tbody>
            {(missesOnly ? misses : evaluation.claims).map((claim) => (
              <ClaimRow
                key={claim.claim_id}
                claim={claim}
                scored={isScored(evaluation, claim)}
              />
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}

export function EvaluationPage() {
  const { runId = "" } = useParams();
  const { data: evaluation, error } = useApi(paths.evaluation(runId));
  return (
    <section>
      <PageHeader
        title={`Evaluation ${runId}`}
        back={{ to: "/scoreboard", label: "Back to the scoreboard" }}
        purpose="How the agent did on each claim, beside what our handler decided and why."
      >
        {evaluation && <RunBadge status={evaluation.status} />}
      </PageHeader>
      <PageState
        what="This evaluation"
        error={error}
        loaded={evaluation !== undefined}
      />
      {evaluation && (
        <>
          <p className="claim-summary">{claimsWorked(evaluation)}</p>
          <div className="panel">
            <EvaluationFacts evaluation={evaluation} />
          </div>
          <ClaimTable evaluation={evaluation} />
        </>
      )}
    </section>
  );
}
